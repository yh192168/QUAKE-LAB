from __future__ import annotations

import argparse
import json
import math
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path

from quake_lab.cli import run_activity_scan
from quake_lab.research.activity_scan import (
    benjamini_yekutieli_adjust,
    binomial_two_sided_pvalue,
    load_geojson_feature_collection,
    merge_usgs_catalogs,
    scan_activity_rates,
)


def feature(
    event_id: str,
    when: datetime,
    magnitude: float,
    *,
    latitude: float = 35.0,
    longitude: float = 139.0,
    depth: float | None = 20.0,
    magnitude_type: str | None = None,
) -> dict:
    coordinates = [longitude, latitude]
    if depth is not None:
        coordinates.append(depth)
    properties = {
        "time": when.timestamp() * 1000,
        "mag": magnitude,
        "type": "earthquake",
    }
    if magnitude_type is not None:
        properties["magType"] = magnitude_type
    return {
        "type": "Feature",
        "id": event_id,
        "properties": properties,
        "geometry": {"type": "Point", "coordinates": coordinates},
    }


class ExactBinomialTests(unittest.TestCase):
    def test_two_sided_p_value_matches_small_exact_examples(self) -> None:
        self.assertAlmostEqual(binomial_two_sided_pvalue(4, 4, 0.5), 0.125)
        self.assertAlmostEqual(binomial_two_sided_pvalue(0, 4, 0.5), 0.125)
        self.assertAlmostEqual(binomial_two_sided_pvalue(2, 4, 0.5), 1.0)
        self.assertAlmostEqual(binomial_two_sided_pvalue(10, 10, 0.1), 2e-10)

    def test_two_sided_p_value_is_symmetric_for_symmetric_binomial(self) -> None:
        left = binomial_two_sided_pvalue(1, 8, 0.5)
        right = binomial_two_sided_pvalue(7, 8, 0.5)
        self.assertAlmostEqual(left, right)
        self.assertGreaterEqual(left, 0.0)
        self.assertLessEqual(left, 1.0)

    def test_rejects_invalid_binomial_parameters(self) -> None:
        for arguments in (
            (True, 2, 0.5),
            (1, True, 0.5),
            (3, 2, 0.5),
            (0, 2, 0.0),
            (0, 2, 1.0),
        ):
            with self.subTest(arguments=arguments):
                with self.assertRaises(ValueError):
                    binomial_two_sided_pvalue(*arguments)

    def test_benjamini_yekutieli_adjustment_preserves_order_and_bounds(self) -> None:
        adjusted = benjamini_yekutieli_adjust([0.01, 0.04, 0.03])
        self.assertAlmostEqual(adjusted[0], 0.055)
        self.assertAlmostEqual(adjusted[1], 0.07333333333333333)
        self.assertAlmostEqual(adjusted[2], 0.07333333333333333)
        self.assertTrue(all(0.0 <= value <= 1.0 for value in adjusted))
        self.assertEqual(benjamini_yekutieli_adjust([]), [])


class CatalogMergeTests(unittest.TestCase):
    def test_recent_feature_version_overrides_historical_version(self) -> None:
        historical = {
            "type": "FeatureCollection",
            "features": [
                feature(
                    "event-a",
                    datetime(2026, 12, 1, tzinfo=timezone.utc),
                    4.1,
                ),
                feature(
                    "event-b",
                    datetime(2026, 12, 2, tzinfo=timezone.utc),
                    4.2,
                ),
            ],
        }
        recent = {
            "type": "FeatureCollection",
            "features": [
                feature(
                    "event-a",
                    datetime(2026, 12, 1, tzinfo=timezone.utc),
                    4.6,
                ),
                feature(
                    "event-c",
                    datetime(2026, 12, 3, tzinfo=timezone.utc),
                    4.3,
                ),
            ],
        }
        historical["features"][0]["properties"]["title"] = "Historical title"
        recent["features"][0]["properties"]["title"] = "Recent title"
        historical["features"][0]["bbox"] = [139.0, 35.0, 0.0]
        recent["features"][0]["bbox"] = [139.0, 35.0, 1.0]
        merged, stats = merge_usgs_catalogs(historical, recent)
        by_id = {item["id"]: item for item in merged}
        self.assertEqual(len(merged), 3)
        self.assertEqual(by_id["event-a"]["properties"]["mag"], 4.6)
        self.assertEqual(stats["overlapping_event_ids"], 1)
        self.assertEqual(stats["recent_versions_preferred"], 1)
        self.assertEqual(stats["merged_unique_event_count"], 3)
        difference = stats["snapshot_difference_audit"]
        self.assertEqual(difference["overlapping_event_ids_compared"], 1)
        self.assertEqual(difference["events_with_any_feature_difference"], 1)
        self.assertEqual(difference["property_field_difference_counts"], {"mag": 1, "title": 1})
        self.assertEqual(difference["events_with_untracked_property_differences"], 1)
        self.assertEqual(difference["top_level_field_difference_counts"], {"bbox": 1})
        self.assertEqual(difference["top_level_difference_event_count"], 1)
        self.assertEqual(difference["geometry_difference_event_count"], 0)
        self.assertEqual(difference["magnitude"]["changed_event_count"], 1)
        self.assertEqual(difference["magnitude"]["changed_by_at_least_0_5"], 1)
        self.assertEqual(difference["magnitude"]["crossed_magnitude_band_boundary"], 1)
        self.assertEqual(difference["magnitude_type_changed_event_count"], 0)
        self.assertEqual(difference["depth"]["changed_event_count"], 0)
        self.assertEqual(difference["epicenter"]["changed_event_count"], 0)
        self.assertTrue(difference["not_a_revision_timeline"])

    def test_snapshot_difference_audit_reports_magnitude_depth_and_location_changes(self) -> None:
        historical = feature(
            "event-a",
            datetime(2026, 12, 1, tzinfo=timezone.utc),
            4.4,
            latitude=35.0,
            longitude=139.0,
            depth=10.0,
            magnitude_type="mb",
        )
        recent = feature(
            "event-a",
            datetime(2026, 12, 1, tzinfo=timezone.utc),
            5.0,
            latitude=35.1,
            longitude=139.2,
            depth=15.0,
            magnitude_type="mww",
        )
        historical["properties"]["status"] = "automatic"
        recent["properties"]["status"] = "reviewed"

        _, stats = merge_usgs_catalogs(
            {"type": "FeatureCollection", "features": [historical]},
            {"type": "FeatureCollection", "features": [recent]},
        )
        audit = stats["snapshot_difference_audit"]

        self.assertEqual(audit["overlapping_event_ids_compared"], 1)
        self.assertEqual(audit["magnitude"]["changed_event_count"], 1)
        self.assertEqual(audit["magnitude"]["changed_by_at_least_0_5"], 1)
        self.assertEqual(audit["magnitude"]["crossed_magnitude_band_boundary"], 1)
        self.assertAlmostEqual(
            audit["magnitude"]["signed_delta_recent_minus_historical"]["mean"],
            0.6,
        )
        self.assertEqual(audit["magnitude_type_changed_event_count"], 1)
        self.assertEqual(audit["depth"]["changed_event_count"], 1)
        self.assertAlmostEqual(
            audit["depth"]["signed_delta_recent_minus_historical_km"]["mean"],
            5.0,
        )
        self.assertEqual(audit["epicenter"]["changed_event_count"], 1)
        self.assertGreater(
            audit["epicenter"]["shift_distance_km"]["maximum"],
            10.0,
        )
        self.assertEqual(audit["status_changed_event_count"], 1)
        self.assertEqual(audit["origin_time_changed_event_count"], 0)
        self.assertEqual(
            audit["property_field_difference_counts"],
            {"mag": 1, "magType": 1, "status": 1},
        )
        self.assertEqual(audit["events_with_untracked_property_differences"], 0)
        self.assertEqual(audit["geometry_difference_event_count"], 1)
        self.assertEqual(audit["top_level_field_difference_counts"], {})

    def test_snapshot_difference_audit_does_not_flag_identical_features(self) -> None:
        event = feature(
            "identical",
            datetime(2026, 12, 1, tzinfo=timezone.utc),
            4.5,
            magnitude_type="mb",
        )
        _, stats = merge_usgs_catalogs(
            {"type": "FeatureCollection", "features": [event]},
            {"type": "FeatureCollection", "features": [event]},
        )
        audit = stats["snapshot_difference_audit"]
        self.assertEqual(audit["events_with_any_feature_difference"], 0)
        self.assertEqual(audit["property_field_difference_counts"], {})
        self.assertEqual(audit["events_with_untracked_property_differences"], 0)
        self.assertEqual(audit["top_level_field_difference_counts"], {})
        self.assertEqual(audit["geometry_difference_event_count"], 0)
        self.assertEqual(audit["magnitude"]["changed_event_count"], 0)
        self.assertEqual(audit["magnitude_type_changed_event_count"], 0)
        self.assertEqual(audit["depth"]["changed_event_count"], 0)
        self.assertEqual(audit["epicenter"]["changed_event_count"], 0)
        self.assertEqual(audit["status_changed_event_count"], 0)

    def test_geojson_loader_rejects_wrong_structure(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.json"
            path.write_text('{"type":"Feature","features":[]}', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_geojson_feature_collection(path)


class ActivityRateScanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.as_of = datetime(2026, 12, 27, tzinfo=timezone.utc)
        self.recent_start = self.as_of - timedelta(days=30)
        self.baseline_start = self.recent_start - timedelta(days=365)

    def test_compares_equal_length_independent_windows_and_stratifies(self) -> None:
        events = []
        # Six baseline events in one shallow cell: four M4+ and two M5+.
        for index in range(6):
            magnitude = 5.4 if index < 2 else 4.4
            events.append(
                feature(
                    f"base-{index}",
                    self.baseline_start + timedelta(days=30 + index),
                    magnitude,
                    latitude=35.0,
                    longitude=139.0,
                    depth=20.0,
                    magnitude_type="mb",
                )
            )

        # Ten shallow recent events and one intermediate-depth M6+ event.
        for index in range(8):
            events.append(
                feature(
                    f"recent-m5-{index}",
                    self.recent_start + timedelta(days=2 + index),
                    5.2,
                    latitude=35.1,
                    longitude=139.1,
                    depth=25.0,
                    magnitude_type="mww",
                )
            )
        for index in range(2):
            events.append(
                feature(
                    f"recent-m4-{index}",
                    self.recent_start + timedelta(days=15 + index),
                    4.3,
                    latitude=35.2,
                    longitude=139.2,
                    depth=30.0,
                    magnitude_type="mb",
                )
            )
        events.append(
            feature(
                "recent-m6-deep",
                self.recent_start + timedelta(days=20),
                6.1,
                latitude=35.2,
                longitude=139.2,
                depth=150.0,
                magnitude_type="mww",
            )
        )
        # A missing depth remains in all-depth counts, but not a depth band.
        events.append(
            feature(
                "recent-unknown-depth",
                self.recent_start + timedelta(days=21),
                4.5,
                latitude=35.2,
                longitude=139.2,
                depth=None,
                magnitude_type=None,
            )
        )
        # The baseline end belongs to recent; the as-of instant is excluded.
        events.append(
            feature(
                "at-recent-start",
                self.recent_start,
                4.4,
                latitude=35.2,
                longitude=139.2,
                depth=20.0,
                magnitude_type="mb",
            )
        )
        events.append(
            feature(
                "at-cutoff",
                self.as_of,
                8.0,
                latitude=35.2,
                longitude=139.2,
                depth=20.0,
            )
        )
        events.append(
            feature(
                "outside-japan",
                self.recent_start + timedelta(days=5),
                6.0,
                latitude=10.0,
                longitude=139.0,
            )
        )
        events.append(
            feature(
                "below-history-floor",
                self.recent_start + timedelta(days=5),
                3.5,
            )
        )
        events.append(
            feature(
                "before-baseline",
                self.baseline_start - timedelta(seconds=1),
                7.0,
            )
        )

        result = scan_activity_rates(
            events,
            as_of=self.as_of,
            recent_days=30,
            baseline_days=365,
            minimum_baseline_events=1,
            fdr_level=0.05,
        )
        strata = {
            (
                item["scope_type"],
                item["scope_id"],
                item["depth_band"],
                item["magnitude_threshold"],
            ): item
            for item in result["strata"]
        }
        region_all_m4 = strata[
            ("region", "japan_rectangle", "all_depths", 4.0)
        ]
        region_shallow_m5 = strata[
            ("region", "japan_rectangle", "shallow_0_70_km", 5.0)
        ]
        cell_all_m4 = strata[
            (
                "grid_cell",
                "cell_34.00_36.00N_138.00_140.00E",
                "all_depths",
                4.0,
            )
        ]

        self.assertEqual(region_all_m4["baseline_count"], 6)
        self.assertEqual(region_all_m4["recent_count"], 13)
        self.assertAlmostEqual(
            region_all_m4["rate_ratio_recent_vs_baseline"],
            (13 / 30) / (6 / 365),
        )
        self.assertEqual(region_shallow_m5["baseline_count"], 2)
        self.assertEqual(region_shallow_m5["recent_count"], 8)
        self.assertEqual(cell_all_m4["recent_count"], 13)
        self.assertEqual(result["recent_window"]["interval_convention"], "[start, end)")
        self.assertEqual(result["baseline_window"]["interval_convention"], "[start, end)")
        self.assertEqual(result["data_quality"]["recent_event_count"], 13)
        self.assertEqual(result["data_quality"]["baseline_event_count"], 6)
        self.assertEqual(
            result["data_quality"]["magnitude_type_counts_by_window"]["baseline"],
            {"mb": 6},
        )
        self.assertEqual(
            result["data_quality"]["magnitude_type_counts_by_window"]["recent"],
            {"mb": 3, "mww": 9, "unknown": 1},
        )
        self.assertAlmostEqual(
            result["data_quality"]["magnitude_type_total_variation_distance"],
            10 / 13,
        )
        self.assertEqual(
            result["configuration"]["magnitude_distribution_bins"],
            ["M4.0-4.4", "M4.5-4.9", "M5.0-5.4", "M5.5-5.9", "M6.0+"],
        )
        self.assertEqual(
            result["data_quality"]["magnitude_band_counts_by_window"]["baseline"],
            {
                "M4.0-4.4": 4,
                "M4.5-4.9": 0,
                "M5.0-5.4": 2,
                "M5.5-5.9": 0,
                "M6.0+": 0,
            },
        )
        self.assertEqual(
            result["data_quality"]["magnitude_band_counts_by_window"]["recent"],
            {
                "M4.0-4.4": 3,
                "M4.5-4.9": 1,
                "M5.0-5.4": 8,
                "M5.5-5.9": 0,
                "M6.0+": 1,
            },
        )
        self.assertAlmostEqual(
            result["data_quality"]["magnitude_band_total_variation_distance"],
            17 / 39,
        )
        self.assertEqual(
            result["data_quality"]["excluded_counts"]["outside_japan_rectangle"],
            1,
        )
        self.assertEqual(
            result["data_quality"]["excluded_counts"]["below_minimum_magnitude"],
            1,
        )
        self.assertEqual(result["summary"]["fdr_level"], 0.05)
        self.assertEqual(
            result["configuration"]["multiple_testing"],
            "Benjamini-Yekutieli",
        )
        self.assertTrue(
            all(0.0 <= item["fdr_q_value"] <= 1.0 for item in result["strata"])
        )

    def test_24h_fano_factor_exposes_clustered_counts_without_changing_p_value(self) -> None:
        baseline = [
            feature(
                f"baseline-{index}",
                self.baseline_start + timedelta(days=day),
                4.5,
            )
            for index, day in enumerate((10, 80, 150, 220, 300))
        ]
        recent = [
            feature(
                f"recent-cluster-{index}",
                self.recent_start + timedelta(days=10, hours=index),
                4.5,
            )
            for index in range(5)
        ]
        result = scan_activity_rates(
            baseline + recent,
            as_of=self.as_of,
            minimum_baseline_events=1,
        )
        regional = next(
            item for item in result["strata"]
            if item["scope_type"] == "region"
            and item["depth_band"] == "all_depths"
            and item["magnitude_threshold"] == 4.0
        )

        self.assertEqual(regional["baseline_count"], 5)
        self.assertEqual(regional["recent_count"], 5)
        self.assertEqual(result["configuration"]["dispersion_bin_hours"], 24)
        self.assertEqual(result["configuration"]["moving_block_bootstrap"]["effective_block_days"]["recent"], 7)
        self.assertIn("sample variance divided by mean", result["configuration"]["dispersion_definition"])
        self.assertEqual(
            regional["raw_p_value"],
            binomial_two_sided_pvalue(5, 10, 30 / 395),
        )
        self.assertEqual(regional["baseline_24h_dispersion"]["active_24h_bins"], 5)
        self.assertEqual(regional["recent_24h_dispersion"]["active_24h_bins"], 1)
        self.assertEqual(regional["baseline_24h_dispersion"]["maximum_events_in_24h_bin"], 1)
        self.assertEqual(regional["recent_24h_dispersion"]["maximum_events_in_24h_bin"], 5)
        self.assertGreater(
            regional["recent_24h_dispersion"]["fano_factor"],
            regional["baseline_24h_dispersion"]["fano_factor"],
        )
        self.assertEqual(
            len(regional["moving_block_bootstrap_rate_difference_ci_95_per_day"]),
            2,
        )
        self.assertLessEqual(
            regional["moving_block_bootstrap_rate_difference_ci_95_per_day"][0],
            regional["moving_block_bootstrap_rate_difference_ci_95_per_day"][1],
        )

        repeated = scan_activity_rates(
            baseline + recent,
            as_of=self.as_of,
            minimum_baseline_events=1,
        )
        repeated_regional = next(
            item for item in repeated["strata"]
            if item["scope_type"] == "region"
            and item["depth_band"] == "all_depths"
            and item["magnitude_threshold"] == 4.0
        )
        self.assertEqual(
            regional["moving_block_bootstrap_rate_difference_ci_95_per_day"],
            repeated_regional["moving_block_bootstrap_rate_difference_ci_95_per_day"],
        )

    def test_unknown_depth_only_contributes_to_all_depth_strata(self) -> None:
        baseline = [
            feature(
                f"base-{index}",
                self.baseline_start + timedelta(days=index + 1),
                4.5,
                depth=None,
            )
            for index in range(3)
        ]
        recent = [
            feature(
                f"recent-{index}",
                self.recent_start + timedelta(days=index + 1),
                4.5,
                depth=None,
            )
            for index in range(4)
        ]
        result = scan_activity_rates(
            baseline + recent,
            as_of=self.as_of,
            minimum_baseline_events=1,
        )
        region_strata = [
            item for item in result["strata"]
            if item["scope_type"] == "region"
        ]
        self.assertTrue(region_strata)
        self.assertTrue(all(item["depth_band"] == "all_depths" for item in region_strata))
        self.assertEqual(
            result["data_quality"]["events_with_unknown_or_outlier_depth"],
            7,
        )

    def test_low_baseline_strata_are_skipped_not_given_zero_p_values(self) -> None:
        events = [
            feature(
                "one-baseline",
                self.baseline_start + timedelta(days=1),
                4.5,
            ),
            feature(
                "recent",
                self.recent_start + timedelta(days=1),
                4.5,
            ),
        ]
        result = scan_activity_rates(
            events,
            as_of=self.as_of,
            minimum_baseline_events=5,
        )
        self.assertEqual(result["strata"], [])
        self.assertGreater(result["data_quality"]["strata_skipped_for_low_baseline_count"], 0)

    def test_cli_reads_catalogs_writes_report_and_uses_usgs_generated_cutoff(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            history_path = root / "history.geojson"
            recent_path = root / "recent.geojson"
            output_path = root / "activity.json"
            history_events = [
                feature(
                    f"baseline-{index}",
                    self.baseline_start + timedelta(days=index + 1),
                    4.5,
                )
                for index in range(5)
            ]
            recent_events = [
                feature(
                    f"recent-{index}",
                    self.recent_start + timedelta(days=index + 1),
                    4.5,
                )
                for index in range(4)
            ]
            history_path.write_text(
                json.dumps({"type": "FeatureCollection", "features": history_events}),
                encoding="utf-8",
            )
            recent_path.write_text(
                json.dumps({
                    "type": "FeatureCollection",
                    "metadata": {"generated": self.as_of.timestamp() * 1000},
                    "features": recent_events,
                }),
                encoding="utf-8",
            )
            args = argparse.Namespace(
                history_path=history_path,
                recent_path=recent_path,
                as_of=None,
                recent_days=30,
                baseline_days=365,
                min_magnitude=4.0,
                grid_degrees=2.0,
                minimum_baseline_events=1,
                fdr_level=0.05,
                bootstrap_replicates=500,
                bootstrap_block_days=7,
                bootstrap_seed=192,
                output=output_path,
            )
            console = StringIO()
            with redirect_stdout(console):
                exit_code = run_activity_scan(args)

            self.assertEqual(exit_code, 0)
            report = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(report["as_of_utc"], "2026-12-27T00:00:00Z")
        self.assertEqual(
            report["inputs"]["as_of_basis"],
            "USGS recent-response metadata.generated",
        )
        self.assertEqual(report["inputs"]["merge"]["merged_unique_event_count"], 9)
        self.assertEqual(report["data_quality"]["baseline_event_count"], 5)
        self.assertEqual(report["data_quality"]["recent_event_count"], 4)
        self.assertEqual(
            report["data_quality"]["magnitude_band_counts_by_window"]["baseline"]["M4.5-4.9"],
            5,
        )
        self.assertEqual(
            report["data_quality"]["magnitude_band_total_variation_distance"],
            0.0,
        )
        self.assertIn("Magnitude-bin mix difference (total variation, 0-1): 0.000", console.getvalue())
        self.assertIn("Activity scan status:", console.getvalue())
        self.assertIn("Retrospective statistical screening only", console.getvalue())

    def test_rejects_naive_time_invalid_windows_and_incompatible_magnitude_floor(self) -> None:
        with self.assertRaises(ValueError):
            scan_activity_rates([], as_of=datetime(2026, 12, 27))
        with self.assertRaises(ValueError):
            scan_activity_rates([], as_of=self.as_of, recent_days=0)
        with self.assertRaises(ValueError):
            scan_activity_rates([], as_of=self.as_of, minimum_magnitude=3.9)
        with self.assertRaises(ValueError):
            scan_activity_rates([], as_of=self.as_of, fdr_level=1.0)
        with self.assertRaises(ValueError):
            scan_activity_rates([], as_of=self.as_of, bootstrap_replicates=99)
        with self.assertRaises(ValueError):
            scan_activity_rates([], as_of=self.as_of, bootstrap_replicates=10001)
        with self.assertRaises(ValueError):
            scan_activity_rates([], as_of=self.as_of, bootstrap_block_days=0)
        with self.assertRaises(ValueError):
            scan_activity_rates([], as_of=self.as_of, bootstrap_seed=-1)


if __name__ == "__main__":
    unittest.main()
