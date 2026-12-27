from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from quake_lab.research.analog_backtest import _block_bootstrap_mean_difference, walk_forward_analog_backtest


def feature(event_id: str, when: str, magnitude: float, *, lat: float = 35.0, lon: float = 140.0) -> dict:
    stamp = datetime.fromisoformat(when.replace("Z", "+00:00"))
    return {
        "type": "Feature",
        "id": event_id,
        "properties": {"time": stamp.timestamp() * 1000, "mag": magnitude, "magType": "mb", "type": "earthquake"},
        "geometry": {"type": "Point", "coordinates": [lon, lat, 20.0]},
    }


class AnalogBacktestTests(unittest.TestCase):
    def test_walk_forward_uses_only_prior_windows_and_scores_future_outcome(self) -> None:
        history = {
            "type": "FeatureCollection",
            "metadata": {
                "quake_lab_history": {
                    "start_time": "2026-01-01T00:00:00Z",
                    "end_time": "2026-02-22T00:00:00Z",
                    "min_magnitude": 4.0,
                }
            },
            "features": [
                feature("pre-a1", "2026-01-02T12:00:00Z", 4.2),
                feature("pre-a2", "2026-01-05T12:00:00Z", 4.5, lat=35.1),
                feature("out-a", "2026-01-09T12:00:00Z", 5.1, lat=35.2),
                feature("pre-b1", "2026-01-16T12:00:00Z", 4.2),
                feature("pre-b2", "2026-01-19T12:00:00Z", 4.5, lat=35.1),
                feature("out-b", "2026-01-23T12:00:00Z", 4.8, lat=35.2),
                feature("current-a", "2026-02-09T12:00:00Z", 4.2),
                feature("current-b", "2026-02-12T12:00:00Z", 4.5, lat=35.1),
                feature("actual-m5", "2026-02-17T12:00:00Z", 5.2, lat=35.2),
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.geojson"
            path.write_text(json.dumps(history), encoding="utf-8")
            result = walk_forward_analog_backtest(
                history_geojson=path,
                start_issue=datetime(2026, 2, 15, tzinfo=timezone.utc),
                end_issue=datetime(2026, 2, 15, tzinfo=timezone.utc),
                lookback_days=7,
                outcome_days=7,
                step_days=7,
                top_k=2,
                minimum_prior_windows=2,
            )

        self.assertEqual(result["summary"]["evaluation_window_count"], 1)
        self.assertIn("M5_plus_brier", result["summary"]["block_bootstrap_uncertainty"])
        self.assertEqual(result["summary"]["block_bootstrap_uncertainty"]["M5_plus_brier"]["block_length"], 1)
        self.assertIn("block_bootstrap_uncertainty", result["period_splits"]["2020-2026"])
        row = result["evaluation_rows"][0]
        self.assertEqual(row["eligible_prior_windows"], 2)
        self.assertEqual(row["actual_outcome"]["count_m5_plus"], 1)
        self.assertEqual(row["analog_forecast"]["weighted_fraction_of_windows_with_m5_plus"], 0.5)
        self.assertEqual(row["all_prior_windows_baseline"]["weighted_fraction_of_windows_with_m5_plus"], 0.5)
        self.assertEqual(row["analog_forecast"]["time_to_first_event_hours"]["M5_plus"]["weighted_median"], 36.0)
        self.assertEqual(result["summary"]["timing_error"]["M5_plus"]["analog"]["mean_absolute_error_hours"], 24.0)
        self.assertEqual(result["period_splits"]["2020-2026"]["evaluation_window_count"], 1)
        self.assertIn("2", result["top_k_sensitivity"])
        self.assertEqual(result["top_k_sensitivity"]["2"]["evaluation_window_count"], 1)
        self.assertEqual(
            result["top_k_sensitivity"]["2"]["binary_event_scores"]["M5_plus"]["analog_brier_score"],
            result["summary"]["binary_event_scores"]["M5_plus"]["analog_brier_score"],
        )
        self.assertEqual(
            result["summary"]["location_coverage"]["analog_top_5_cells"]["predicted_cells_containing_at_least_one_event"],
            1,
        )
        for analog in row["selected_analogs"]:
            self.assertLessEqual(
                datetime.fromisoformat(analog["outcome_end_utc"].replace("Z", "+00:00")),
                datetime.fromisoformat(row["latest_eligible_prior_outcome_end_utc"].replace("Z", "+00:00")),
            )

    def test_moving_block_bootstrap_is_deterministic_and_paired(self) -> None:
        differences = [1.0] * 6 + [-1.0] * 6
        first = _block_bootstrap_mean_difference(
            differences,
            block_length=3,
            replicates=200,
            seed=1234,
        )
        second = _block_bootstrap_mean_difference(
            differences,
            block_length=3,
            replicates=200,
            seed=1234,
        )
        self.assertEqual(first, second)
        self.assertEqual(first["mean_difference"], 0.0)
        self.assertEqual(first["block_length"], 3)
        self.assertEqual(first["bootstrap_replicates"], 200)
        self.assertLessEqual(first["ci_95"][0], first["ci_95"][1])

    def test_moving_block_bootstrap_handles_missing_paired_values(self) -> None:
        result = _block_bootstrap_mean_difference(
            [1.0, None, -1.0, None],
            block_length=2,
            replicates=200,
            seed=9,
        )
        self.assertEqual(result["windows"], 4)
        self.assertEqual(result["windows_with_paired_value"], 2)
        self.assertEqual(result["mean_difference"], 0.0)
        self.assertEqual(result["bootstrap_replicates"], 200)

    def test_rejects_overlapping_test_windows_and_missing_history_end(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.geojson"
            path.write_text(json.dumps({
                "type": "FeatureCollection",
                "metadata": {"quake_lab_history": {
                    "start_time": "2026-01-01T00:00:00Z",
                    "end_time": "2026-02-22T00:00:00Z",
                }},
                "features": [],
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                walk_forward_analog_backtest(
                    history_geojson=path,
                    start_issue=datetime(2026, 2, 15, tzinfo=timezone.utc),
                    end_issue=datetime(2026, 2, 15, tzinfo=timezone.utc),
                    step_days=6,
                    outcome_days=7,
                    minimum_prior_windows=1,
                )
            invalid_history_path = Path(directory) / "missing-end.geojson"
            invalid_history_path.write_text(json.dumps({
                "type": "FeatureCollection",
                "metadata": {"quake_lab_history": {
                    "start_time": "2026-01-01T00:00:00Z",
                }},
                "features": [],
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                walk_forward_analog_backtest(
                    history_geojson=invalid_history_path,
                    start_issue=datetime(2026, 2, 15, tzinfo=timezone.utc),
                    end_issue=datetime(2026, 2, 15, tzinfo=timezone.utc),
                    minimum_prior_windows=1,
                )


if __name__ == "__main__":
    unittest.main()
