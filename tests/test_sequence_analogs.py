from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from quake_lab.research.sequence_analogs import WEIGHTS, _aligned_pattern_similarity, _hourly_pattern_jst, sequence_analog_search


def usgs_feature(event_id: str, when: str, magnitude: float, *,
                 lat: float = 35.0, lon: float = 140.0,
                 depth: float = 20.0, mag_type: str = "mb") -> dict:
    stamp = datetime.fromisoformat(when.replace("Z", "+00:00"))
    return {
        "type": "Feature",
        "id": event_id,
        "properties": {
            "time": stamp.timestamp() * 1000,
            "mag": magnitude,
            "magType": mag_type,
            "type": "earthquake",
        },
        "geometry": {"type": "Point", "coordinates": [lon, lat, depth]},
    }


class SequenceAnalogTests(unittest.TestCase):
    def test_hourly_pattern_uses_japan_standard_time(self) -> None:
        events = [
            {"time": datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)},
            {"time": datetime(2026, 1, 1, 15, 0, tzinfo=timezone.utc)},
        ]
        counts = _hourly_pattern_jst(events)
        self.assertEqual(counts[21], 1)
        self.assertEqual(counts[0], 1)
        self.assertEqual(sum(counts), 2)

    def test_daily_pattern_similarity_preserves_day_order(self) -> None:
        self.assertEqual(_aligned_pattern_similarity([1, 0, 0, 1], [1, 0, 0, 1]), 1.0)
        self.assertEqual(_aligned_pattern_similarity([1, 0, 0, 1], [0, 1, 1, 0]), 0.0)

    def test_identical_pre_event_window_reports_historical_followup(self) -> None:
        history = {
            "type": "FeatureCollection",
            "metadata": {
                "quake_lab_history": {
                    "start_time": "2026-01-01T00:00:00Z",
                    "end_time": "2026-01-22T00:00:00Z",
                    "min_magnitude": 4.0,
                }
            },
            "features": [
                usgs_feature("old-a", "2026-01-02T12:00:00Z", 4.2),
                usgs_feature("old-b", "2026-01-05T12:00:00Z", 4.5, lat=35.2),
                usgs_feature("after-m5", "2026-01-09T12:00:00Z", 5.1, lat=35.3),
                usgs_feature("current-history-copy", "2026-01-16T12:00:00Z", 4.2),
            ],
        }
        csv_text = (
            "event_id,source,time_utc,retrieved_at_utc,latitude,longitude,depth_km,"
            "magnitude,magnitude_type,place,event_type,status,updated_utc,event_url\n"
            "new-a,USGS,2026-01-16T12:00:00Z,,35,140,20,4.2,mb,x,earthquake,,,,\n"
            "new-b,USGS,2026-01-19T12:00:00Z,,35.2,140,20,4.5,mb,x,earthquake,,,,\n"
            "jma, JMA,2026-01-16T12:00:00Z,,35,140,20,4.2,Mj,x,earthquake,,,,\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            history_path = root / "history.geojson"
            current_path = root / "current.csv"
            history_path.write_text(json.dumps(history), encoding="utf-8")
            current_path.write_text(csv_text, encoding="utf-8")
            result = sequence_analog_search(
                history_geojson=history_path,
                current_csv=current_path,
                issue_time=datetime(2026, 1, 22, tzinfo=timezone.utc),
                lookback_days=7,
                outcome_days=7,
                top_k=5,
            )

        self.assertEqual(result["current_window"]["usgs_m4_plus_count"], 2)
        self.assertEqual(result["historical_catalog"]["candidate_window_count"], 1)
        self.assertEqual(result["selected_analog_count"], 1)
        analog = result["top_analogs"][0]
        self.assertEqual(analog["similarity_score"], 100.0)
        self.assertEqual(analog["afterward"]["count_m5_plus"], 1)
        self.assertEqual(analog["afterward"]["largest_event"]["event_id"], "after-m5")
        self.assertEqual(result["summary_of_afterward"]["sample_status"], "insufficient_analogs")
        self.assertEqual(result["all_historical_windows_baseline"]["sample_count"], 1)
        self.assertEqual(result["all_historical_windows_baseline"]["fraction_with_m5_plus"], 1.0)
        analog_view = result["analog_prediction_view"]
        self.assertEqual(analog_view["status"], "insufficient_analogs")
        self.assertEqual(analog_view["weighted_fraction_of_windows_with_m5_plus"], 1.0)
        self.assertEqual(analog_view["expected_counts_per_outcome_window"]["M5_plus"], 1.0)
        self.assertEqual(analog_view["time_to_first_event_hours"]["M5_plus"]["weighted_median"], 36.0)
        self.assertEqual(analog_view["most_common_followup_1deg_cells"][0]["cell"], "35:140")
        self.assertEqual(
            result["all_historical_windows_prediction_baseline"]["weighted_fraction_of_windows_with_m5_plus"],
            1.0,
        )

    def test_rejects_overlapping_stride_and_missing_current_window(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            history_path = root / "history.geojson"
            current_path = root / "current.csv"
            history_path.write_text(
                json.dumps({"type": "FeatureCollection", "metadata": {"quake_lab_history": {
                    "start_time": "2026-01-01T00:00:00Z"
                }}, "features": []}),
                encoding="utf-8",
            )
            current_path.write_text(
                "event_id,source,time_utc,latitude,longitude,depth_km,magnitude,magnitude_type,event_type\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                sequence_analog_search(
                    history_geojson=history_path,
                    current_csv=current_path,
                    issue_time=datetime(2026, 1, 22, tzinfo=timezone.utc),
                    lookback_days=7,
                    outcome_days=7,
                    stride_days=7,
                )
            with self.assertRaises(ValueError):
                sequence_analog_search(
                    history_geojson=history_path,
                    current_csv=current_path,
                    issue_time=datetime(2026, 1, 22, tzinfo=timezone.utc),
                )


if __name__ == "__main__":
    unittest.main()
