from __future__ import annotations

import unittest
from datetime import datetime, timezone

from quake_lab.research.catalog_audit import audit_catalog_rows


def row(
    event_id: str,
    *,
    source: str = "USGS",
    time_utc: str = "2026-01-02T00:00:00Z",
    retrieved_at_utc: str = "2026-01-02T00:01:00Z",
    latitude: str = "35.0",
    longitude: str = "140.0",
    depth_km: str = "10.0",
    magnitude: str = "4.5",
    magnitude_type: str = "mb",
    place: str = "Japan",
    event_url: str = "https://example.test/event",
) -> dict[str, str]:
    return {
        "event_id": event_id,
        "source": source,
        "time_utc": time_utc,
        "retrieved_at_utc": retrieved_at_utc,
        "latitude": latitude,
        "longitude": longitude,
        "depth_km": depth_km,
        "magnitude": magnitude,
        "magnitude_type": magnitude_type,
        "place": place,
        "event_url": event_url,
    }


class CatalogAuditTests(unittest.TestCase):
    def test_empty_catalog_is_explicitly_reported(self) -> None:
        report = audit_catalog_rows(
            [],
            generated_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
        )
        self.assertEqual(report["status"], "no_data")
        self.assertEqual(report["record_count"], 0)
        self.assertIsNone(report["catalog_coverage"]["first_origin_time_utc"])
        self.assertTrue(report["warnings"])

    def test_valid_rows_produce_coverage_and_distributions(self) -> None:
        rows = [
            row("a", magnitude="4.2", magnitude_type="mb"),
            row(
                "b",
                time_utc="2026-02-02T00:00:00+00:00",
                retrieved_at_utc="2026-02-02T00:03:00Z",
                magnitude="5.8",
                magnitude_type="Mw",
            ),
            row("c", source="JMA", magnitude="-0.1", magnitude_type="Mj"),
        ]
        report = audit_catalog_rows(
            rows,
            generated_at=datetime(2026, 3, 1, tzinfo=timezone.utc),
        )
        self.assertEqual(report["status"], "audited")
        self.assertEqual(report["record_count"], 3)
        self.assertEqual(report["source_counts"], {"JMA": 1, "USGS": 2})
        self.assertEqual(
            report["source_quality"]["JMA"]["magnitude_type_counts"],
            {"Mj": 1},
        )
        self.assertEqual(
            report["source_quality"]["USGS"]["magnitude_bins"],
            {"4.0–5.0": 1, "5.0–6.0": 1},
        )
        self.assertEqual(
            report["source_quality"]["JMA"]["event_counts_by_utc_year_and_magnitude_bin"],
            {"2026": {"<0": 1}},
        )
        self.assertEqual(
            report["source_quality"]["USGS"]["valid_coordinate_pair_count"],
            2,
        )
        self.assertEqual(
            report["source_quality"]["JMA"]["retrieval_latency_seconds"]["median"],
            60.0,
        )
        self.assertEqual(
            report["source_quality"]["USGS"]["retrieval_latency_seconds"]["valid_pair_count"],
            2,
        )
        self.assertEqual(report["catalog_coverage"]["event_counts_by_utc_year"], {"2026": 3})
        self.assertEqual(
            report["catalog_coverage"]["event_counts_by_utc_year_and_magnitude_bin"],
            {"2026": {"<0": 1, "4.0–5.0": 1, "5.0–6.0": 1}},
        )
        self.assertEqual(report["catalog_coverage"]["origin_time_span_days"], 31.0)
        self.assertEqual(report["magnitude"]["magnitude_type_counts"], {
            "Mj": 1, "Mw": 1, "mb": 1,
        })
        self.assertEqual(report["magnitude"]["bins"], {
            "<0": 1, "4.0–5.0": 1, "5.0–6.0": 1,
        })
        self.assertEqual(report["coordinates"]["valid_pair_count"], 3)
        self.assertEqual(report["retrieval_latency_seconds"]["valid_pair_count"], 3)
        self.assertEqual(report["retrieval_latency_seconds"]["median"], 60.0)
        self.assertEqual(report["missing_value_percentages"]["depth_km"], 0.0)

    def test_duplicate_keys_and_conflicting_versions_are_counted(self) -> None:
        first = row("same")
        duplicate = row("same")
        conflicting = row("same", magnitude="5.2")
        report = audit_catalog_rows([first, duplicate, conflicting])
        self.assertEqual(report["duplicate_event_key_count"], 1)
        self.assertEqual(report["duplicate_row_count"], 2)
        self.assertEqual(report["conflicting_duplicate_row_count"], 1)
        self.assertEqual(report["unique_event_key_count"], 1)

    def test_missing_and_invalid_fields_are_separated(self) -> None:
        invalid = row(
            "bad",
            latitude="91",
            longitude="not-a-number",
            depth_km="NaN",
            magnitude="inf",
            time_utc="2026-01-02T00:00:00",
            retrieved_at_utc="not-a-time",
            magnitude_type="",
            place="",
            event_url="",
        )
        report = audit_catalog_rows([invalid])
        self.assertEqual(report["missing_value_counts"]["magnitude_type"], 1)
        self.assertEqual(report["validation"]["invalid_latitude_row_count"], 1)
        self.assertEqual(report["validation"]["invalid_longitude_row_count"], 1)
        self.assertEqual(report["validation"]["incomplete_coordinate_row_count"], 1)
        self.assertEqual(report["validation"]["invalid_depth_row_count"], 1)
        self.assertEqual(report["validation"]["invalid_magnitude_row_count"], 1)
        self.assertEqual(report["validation"]["invalid_origin_time_row_count"], 1)
        self.assertEqual(report["validation"]["invalid_retrieval_time_row_count"], 1)
        self.assertEqual(report["coordinates"]["valid_pair_count"], 0)

    def test_invalid_identity_and_timestamp_order_are_flagged(self) -> None:
        missing_identity = row("")
        missing_identity["source"] = ""
        impossible_order = row(
            "future",
            time_utc="2027-01-01T00:00:00Z",
            retrieved_at_utc="2026-12-31T23:59:00Z",
        )
        report = audit_catalog_rows(
            [missing_identity, impossible_order],
            generated_at=datetime(2026, 12, 26, tzinfo=timezone.utc),
        )
        self.assertEqual(report["invalid_identity_row_count"], 1)
        self.assertEqual(report["validation"]["future_origin_time_row_count"], 1)
        self.assertEqual(report["validation"]["retrieval_before_origin_row_count"], 1)
        self.assertEqual(report["retrieval_latency_seconds"]["valid_pair_count"], 1)

    def test_depth_outliers_are_reported_without_silent_rejection(self) -> None:
        report = audit_catalog_rows([
            row("negative-depth", depth_km="-1"),
            row("deep", depth_km="710"),
        ])
        self.assertEqual(report["depth_km"]["valid_value_count"], 2)
        self.assertEqual(report["validation"]["negative_depth_row_count"], 1)
        self.assertEqual(report["validation"]["depth_over_700_km_row_count"], 1)

    def test_generated_at_must_have_timezone(self) -> None:
        with self.assertRaises(ValueError):
            audit_catalog_rows([], generated_at=datetime(2026, 1, 1))


if __name__ == "__main__":
    unittest.main()
