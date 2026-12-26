from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from quake_lab.research.jma_catalog import normalize_jma_observations
from quake_lab.storage import read_csv, replace_source_rows, upsert_csv


def observation(
    event_id: str,
    *,
    report: str,
    status: str = "published",
    origin: str | None = "2026-12-26T11:35:00Z",
    magnitude: float | None = 4.2,
) -> dict:
    return {
        "earthquake_id": event_id,
        "report_time_utc": report,
        "retrieved_at_utc": report,
        "origin_time_utc": origin,
        "status": status,
        "latitude": 35.0,
        "longitude": 139.0,
        "depth_km": 10.0,
        "magnitude": magnitude,
        "magnitude_type": "Mj",
        "place": "Suruga Bay",
        "source_url": "https://www.data.jma.go.jp/example.xml",
    }


class JmaCatalogTests(unittest.TestCase):
    def test_latest_revision_per_event_is_selected(self) -> None:
        result = normalize_jma_observations([
            observation("event-1", report="2026-12-26T11:40:00Z", magnitude=4.1),
            observation("event-1", report="2026-12-26T11:45:00Z", magnitude=4.3),
            observation("event-2", report="2026-12-26T11:42:00Z"),
        ])
        self.assertEqual(result["source_observation_count"], 3)
        self.assertEqual(result["unique_event_count"], 2)
        self.assertEqual(result["active_event_count"], 2)
        by_id = {row["event_id"]: row for row in result["records"]}
        self.assertEqual(by_id["event-1"]["magnitude"], 4.3)
        self.assertEqual(by_id["event-1"]["source"], "JMA")

    def test_latest_cancellation_removes_event_from_current_view(self) -> None:
        result = normalize_jma_observations([
            observation("event-1", report="2026-12-26T11:40:00Z"),
            observation(
                "event-1",
                report="2026-12-26T11:50:00Z",
                status="cancelled",
                origin=None,
                magnitude=None,
            ),
        ])
        self.assertEqual(result["cancelled_event_count"], 1)
        self.assertEqual(result["records"], [])

    def test_later_publication_after_cancellation_restores_event(self) -> None:
        result = normalize_jma_observations([
            observation("event-1", report="2026-12-26T11:40:00Z"),
            observation(
                "event-1",
                report="2026-12-26T11:45:00Z",
                status="cancelled",
                origin=None,
                magnitude=None,
            ),
            observation("event-1", report="2026-12-26T11:55:00Z", magnitude=4.4),
        ])
        self.assertEqual(result["cancelled_event_count"], 0)
        self.assertEqual(len(result["records"]), 1)
        self.assertEqual(result["records"][0]["magnitude"], 4.4)

    def test_missing_origin_time_is_excluded_and_counted(self) -> None:
        result = normalize_jma_observations([
            observation("event-1", report="2026-12-26T11:40:00Z", origin=None)
        ])
        self.assertEqual(result["missing_origin_time_count"], 1)
        self.assertEqual(result["records"], [])

    def test_replace_source_rows_preserves_other_sources_and_removes_stale_jma(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.csv"
            upsert_csv(path, [
                {
                    "source": "USGS", "event_id": "usgs-1",
                    "time_utc": "2026-12-26T11:00:00Z",
                    "retrieved_at_utc": "2026-12-26T12:00:00Z",
                },
                {
                    "source": "JMA", "event_id": "cancelled-jma",
                    "time_utc": "2026-12-26T10:00:00Z",
                    "retrieved_at_utc": "2026-12-26T12:00:00Z",
                },
            ])
            count = replace_source_rows(
                path,
                source="JMA",
                records=[{
                    "source": "JMA", "event_id": "active-jma",
                    "time_utc": "2026-12-26T11:30:00Z",
                    "retrieved_at_utc": "2026-12-26T12:00:00Z",
                }],
            )
            rows = read_csv(path)
            self.assertEqual(count, 2)
            self.assertEqual(
                {(row["source"], row["event_id"]) for row in rows},
                {("USGS", "usgs-1"), ("JMA", "active-jma")},
            )

    def test_replacement_rejects_mixed_source_records(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.csv"
            with self.assertRaises(ValueError):
                replace_source_rows(
                    path,
                    source="JMA",
                    records=[{"source": "USGS", "event_id": "wrong"}],
                )


if __name__ == "__main__":
    unittest.main()
