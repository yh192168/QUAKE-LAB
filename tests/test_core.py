from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from quake_lab.analysis import daily_summary
from quake_lab.collectors.usgs import build_query_url, normalize_feature
from quake_lab.storage import read_csv, upsert_csv


class UsgsCollectorTests(unittest.TestCase):
    def test_build_japan_query_includes_region_and_utc_times(self) -> None:
        end = datetime(2026, 12, 26, tzinfo=timezone.utc)
        url = build_query_url(days=7, region="japan", end=end)
        self.assertIn("minlatitude=20", url)
        self.assertIn("maxlongitude=155", url)
        self.assertIn("2026-12-19T00%3A00%3A00Z", url)
        self.assertIn("format=geojson", url)

    def test_reject_invalid_query(self) -> None:
        with self.assertRaises(ValueError):
            build_query_url(days=0)
        with self.assertRaises(ValueError):
            build_query_url(region="mars")

    def test_normalize_feature(self) -> None:
        feature = {
            "id": "test-event",
            "properties": {
                "time": 1798243200000,
                "updated": 1798243260000,
                "mag": 4.2,
                "magType": "mb",
                "place": "near Japan",
                "type": "earthquake",
                "status": "reviewed",
                "url": "https://example.test/event",
            },
            "geometry": {"type": "Point", "coordinates": [140.0, 35.0, 25.0]},
        }
        event = normalize_feature(feature)
        self.assertEqual(event["event_id"], "test-event")
        self.assertEqual(event["longitude"], 140.0)
        self.assertEqual(event["latitude"], 35.0)
        self.assertEqual(event["depth_km"], 25.0)
        self.assertTrue(event["time_utc"].endswith("Z"))
        self.assertEqual(event["source"], "USGS")


class StorageTests(unittest.TestCase):
    def test_upsert_replaces_duplicate_and_sorts_rows(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.csv"
            first = {
                "event_id": "a", "source": "USGS", "time_utc": "2026-01-02T00:00:00Z",
                "magnitude": 2.0, "place": "A",
            }
            second = {
                "event_id": "a", "source": "USGS", "time_utc": "2026-01-02T00:00:00Z",
                "magnitude": 2.5, "place": "A revised",
            }
            earlier = {
                "event_id": "b", "source": "USGS", "time_utc": "2026-01-01T00:00:00Z",
                "magnitude": 1.0, "place": "B",
            }
            self.assertEqual(upsert_csv(path, [first]), 1)
            self.assertEqual(upsert_csv(path, [second, earlier]), 2)
            rows = read_csv(path)
            self.assertEqual([row["event_id"] for row in rows], ["b", "a"])
            self.assertEqual(rows[1]["magnitude"], "2.5")
            self.assertEqual(rows[1]["place"], "A revised")


class AnalysisTests(unittest.TestCase):
    def test_daily_summary_uses_utc_dates(self) -> None:
        records = [
            {"time_utc": "2026-12-25T23:30:00Z", "magnitude": "3.0"},
            {"time_utc": "2026-12-26T00:30:00+01:00", "magnitude": "5.0"},
            {"time_utc": "invalid", "magnitude": "9.0"},
        ]
        result = daily_summary(records)
        self.assertEqual(result["event_count"], 2)
        self.assertEqual(result["days_with_events"], 1)
        self.assertEqual(result["daily_event_counts"], {"2026-12-25": 2})
        self.assertEqual(result["magnitude_mean"], 4.0)
        self.assertEqual(result["magnitude_max"], 5.0)
        self.assertFalse(result["prediction"])


if __name__ == "__main__":
    unittest.main()
