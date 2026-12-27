from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from quake_lab.research.regional_forecast import regional_magnitude_forecast


class RegionalForecastTests(unittest.TestCase):
    def test_counts_only_usgs_rows_in_region_and_magnitude_bin(self) -> None:
        csv_text = (
            "event_id,source,time_utc,retrieved_at_utc,latitude,longitude,depth_km,magnitude,magnitude_type,place,event_type,status,updated_utc,event_url\n"
            "a,USGS,2026-12-26T00:00:00Z,,40,143,20,4.5,mb,x,earthquake,,,,\n"
            "b,JMA,2026-12-26T01:00:00Z,,40,143,20,4.5,Mj,x,earthquake,,,,\n"
            "c,USGS,2026-12-26T02:00:00Z,,40,143,20,5.2,mb,x,earthquake,,,,\n"
            "d,USGS,2026-12-10T00:00:00Z,,40,143,20,4.5,mb,x,earthquake,,,,\n"
            "e,USGS,2026-12-26T03:00:00Z,,10,143,20,4.5,mb,x,earthquake,,,,\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.csv"
            path.write_text(csv_text, encoding="utf-8")
            result = regional_magnitude_forecast(
                csv_path=path,
                issue_time=datetime(2026, 12, 27, tzinfo=timezone.utc),
                lookback_days=7,
                horizon_days=2,
            )
        by_key = {(item["region"], item["magnitude_bin"]): item for item in result["strata"]}
        self.assertEqual(by_key[("hokkaido_tohoku", "M4.0-4.9")]["observed_count"], 1)
        self.assertEqual(by_key[("hokkaido_tohoku", "M5.0-5.9")]["observed_count"], 1)
        self.assertEqual(result["catalog_rows_in_lookback"], 3)
        self.assertEqual(len(result["daily_time_buckets"]), 2)
        self.assertAlmostEqual(result["expected_total_count"], (0.5 + 2) * 2 / (30 + 7), places=10)

    def test_rejects_naive_issue_time_and_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.csv"
            with self.assertRaises(ValueError):
                regional_magnitude_forecast(
                    csv_path=path,
                    issue_time=datetime(2026, 12, 27),
                )
            with self.assertRaises(FileNotFoundError):
                regional_magnitude_forecast(
                    csv_path=path,
                    issue_time=datetime(2026, 12, 27, tzinfo=timezone.utc),
                )


if __name__ == "__main__":
    unittest.main()
