from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from quake_lab.analysis import daily_summary
from quake_lab.collectors.usgs import (
    build_query_url,
    fetch_geojson_pages,
    normalize_feature,
)
from quake_lab.storage import merge_geojson, read_csv, upsert_csv


def make_feature(event_id: str, time_ms: int) -> dict:
    return {
        "type": "Feature",
        "id": event_id,
        "properties": {"time": time_ms, "mag": 2.5},
        "geometry": {"type": "Point", "coordinates": [140.0, 35.0, 10.0]},
    }


class UsgsCollectorTests(unittest.TestCase):
    def test_build_japan_query_includes_region_and_utc_times(self) -> None:
        end = datetime(2026, 12, 26, tzinfo=timezone.utc)
        url = build_query_url(days=7, region="japan", end=end)
        self.assertIn("minlatitude=20", url)
        self.assertIn("maxlongitude=155", url)
        self.assertIn("2026-12-19T00%3A00%3A00Z", url)
        params = parse_qs(urlsplit(url).query)
        self.assertEqual(params["format"], ["geojson"])
        self.assertEqual(params["eventtype"], ["earthquake"])
        self.assertEqual(params["offset"], ["1"])
        self.assertEqual(params["limit"], ["20000"])

    def test_reject_invalid_query(self) -> None:
        with self.assertRaises(ValueError):
            build_query_url(days=0)
        with self.assertRaises(ValueError):
            build_query_url(region="mars")
        with self.assertRaises(ValueError):
            build_query_url(min_magnitude=float("nan"))

    def test_normalize_feature(self) -> None:
        feature = make_feature("test-event", 1798243200000)
        feature["properties"].update({
            "updated": 1798243260000,
            "magType": "mb",
            "place": "near Japan",
            "type": "earthquake",
            "status": "reviewed",
            "url": "https://example.test/event",
        })
        event = normalize_feature(feature)
        self.assertEqual(event["event_id"], "test-event")
        self.assertEqual(event["longitude"], 140.0)
        self.assertEqual(event["latitude"], 35.0)
        self.assertEqual(event["depth_km"], 10.0)
        self.assertTrue(event["time_utc"].endswith("Z"))
        self.assertEqual(event["source"], "USGS")

    def test_normalize_rejects_invalid_coordinates_and_magnitude(self) -> None:
        feature = make_feature("bad-lat", 1798243200000)
        feature["geometry"]["coordinates"][1] = 91
        with self.assertRaises(ValueError):
            normalize_feature(feature)

        feature = make_feature("bad-mag", 1798243200000)
        feature["properties"]["mag"] = float("nan")
        with self.assertRaises(ValueError):
            normalize_feature(feature)

    def test_pagination_uses_offset_and_combines_pages(self) -> None:
        base_url = build_query_url(days=1, region="global")
        first_page = {
            "type": "FeatureCollection",
            "metadata": {"count": 3},
            "features": [
                make_feature("event-1", 1000),
                make_feature("event-2", 2000),
            ],
        }
        second_page = {
            "type": "FeatureCollection",
            "metadata": {"count": 3},
            "features": [make_feature("event-3", 3000)],
        }
        seen_offsets: list[int] = []

        def fake_fetch(url: str, *, timeout: int) -> dict:
            offset = int(parse_qs(urlsplit(url).query)["offset"][0])
            seen_offsets.append(offset)
            return first_page if offset == 1 else second_page

        with patch("quake_lab.collectors.usgs.fetch_geojson", side_effect=fake_fetch):
            result = fetch_geojson_pages(base_url, page_size=2)

        self.assertEqual(seen_offsets, [1, 3])
        self.assertEqual(
            [item["id"] for item in result["features"]],
            ["event-1", "event-2", "event-3"],
        )
        self.assertEqual(result["metadata"]["quake_lab_pagination"]["pages_fetched"], 2)

    def test_pagination_stops_on_short_page_without_count(self) -> None:
        base_url = build_query_url(days=1, region="global")
        page = {"type": "FeatureCollection", "features": [make_feature("one", 1000)]}
        with patch("quake_lab.collectors.usgs.fetch_geojson", return_value=page) as fetch:
            result = fetch_geojson_pages(base_url, page_size=2)
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(len(result["features"]), 1)

    def test_pagination_does_not_stop_on_stale_catalog_count(self) -> None:
        base_url = build_query_url(days=1, region="global")
        pages = [
            {
                "type": "FeatureCollection",
                "metadata": {"count": 2},
                "features": [
                    make_feature("event-1", 1000),
                    make_feature("event-2", 2000),
                ],
            },
            {
                "type": "FeatureCollection",
                "metadata": {"count": 2},
                "features": [
                    make_feature("event-3", 3000),
                    make_feature("event-4", 4000),
                ],
            },
            {
                "type": "FeatureCollection",
                "metadata": {"count": 2},
                "features": [],
            },
        ]
        seen_offsets: list[int] = []

        def fake_fetch(url: str, *, timeout: int) -> dict:
            offset = int(parse_qs(urlsplit(url).query)["offset"][0])
            seen_offsets.append(offset)
            return pages[len(seen_offsets) - 1]

        with patch("quake_lab.collectors.usgs.fetch_geojson", side_effect=fake_fetch):
            result = fetch_geojson_pages(base_url, page_size=2)

        self.assertEqual(seen_offsets, [1, 3, 5])
        self.assertEqual(
            [item["id"] for item in result["features"]],
            ["event-1", "event-2", "event-3", "event-4"],
        )

    def test_pagination_validates_page_size(self) -> None:
        with self.assertRaises(ValueError):
            fetch_geojson_pages(build_query_url(), page_size=20001)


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


    def test_upsert_preserves_first_retrieval_time_for_unchanged_event(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.csv"
            record = {
                "event_id": "stable", "source": "USGS",
                "time_utc": "2026-01-01T00:00:00Z",
                "retrieved_at_utc": "2026-01-01T01:00:00Z",
                "latitude": 35.0, "longitude": 140.0, "depth_km": 10.0,
                "magnitude": 3.1, "updated_utc": "2026-01-01T00:05:00Z",
            }
            upsert_csv(path, [record])
            repeated = dict(record, retrieved_at_utc="2026-01-02T01:00:00Z")
            upsert_csv(path, [repeated])
            self.assertEqual(read_csv(path)[0]["retrieved_at_utc"], "2026-01-01T01:00:00Z")

    def test_upsert_refreshes_retrieval_time_when_source_record_changes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.csv"
            original = {
                "event_id": "revised", "source": "USGS",
                "time_utc": "2026-01-01T00:00:00Z",
                "retrieved_at_utc": "2026-01-01T01:00:00Z",
                "magnitude": 3.1, "updated_utc": "2026-01-01T00:05:00Z",
            }
            upsert_csv(path, [original])
            revised = dict(
                original,
                magnitude=3.2,
                updated_utc="2026-01-02T00:05:00Z",
                retrieved_at_utc="2026-01-02T01:00:00Z",
            )
            upsert_csv(path, [revised])
            row = read_csv(path)[0]
            self.assertEqual(row["magnitude"], "3.2")
            self.assertEqual(row["retrieved_at_utc"], "2026-01-02T01:00:00Z")

    def test_revision_log_records_first_known_time_and_poll_bounds(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            raw_path = Path(directory) / "events.geojson"
            revision_path = Path(directory) / "revisions.jsonl"
            first = make_feature("event-a", 1798243200000)
            second = make_feature("event-a", 1798243200000)
            second["properties"]["mag"] = 3.2

            merge_geojson(
                raw_path,
                {"type": "FeatureCollection", "features": [first]},
                observed_at_utc="2026-12-26T01:05:00Z",
                request_started_at_utc="2026-12-26T01:00:00Z",
                revision_path=revision_path,
            )
            merge_geojson(
                raw_path,
                {"type": "FeatureCollection", "features": [second]},
                observed_at_utc="2026-12-26T02:05:00Z",
                request_started_at_utc="2026-12-26T02:00:00Z",
                revision_path=revision_path,
            )

            revisions = [
                json.loads(line)
                for line in revision_path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(len(revisions), 2)
            self.assertEqual(revisions[0]["observed_at_utc"], "2026-12-26T01:05:00Z")
            self.assertEqual(revisions[0]["request_started_at_utc"], "2026-12-26T01:00:00Z")
            self.assertEqual(
                revisions[1]["first_known_observed_at_utc"],
                "2026-12-26T01:05:00Z",
            )
            self.assertEqual(revisions[1]["observed_at_utc"], "2026-12-26T02:05:00Z")
            self.assertEqual(
                revisions[1]["observation_time_basis"],
                "quake_lab_poll_completed",
            )

    def test_existing_snapshot_version_seen_in_live_response_gets_known_time(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            raw_path = Path(directory) / "events.geojson"
            revision_path = Path(directory) / "revisions.jsonl"
            feature = make_feature("event-a", 1798243200000)
            raw_path.write_text(
                json.dumps({
                    "type": "FeatureCollection",
                    "metadata": {},
                    "features": [feature],
                }),
                encoding="utf-8",
            )
            revision_path.write_text("", encoding="utf-8")

            merge_geojson(
                raw_path,
                {"type": "FeatureCollection", "features": [feature]},
                observed_at_utc="2026-12-26T01:05:00Z",
                request_started_at_utc="2026-12-26T01:00:00Z",
                revision_path=revision_path,
            )
            revisions = [
                json.loads(line)
                for line in revision_path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(len(revisions), 1)
            self.assertFalse(revisions[0]["observation_time_unknown"])
            self.assertEqual(
                revisions[0]["observed_at_utc"],
                "2026-12-26T01:05:00Z",
            )

    def test_geojson_metadata_does_not_change_on_noop_poll(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.geojson"
            feature = {
                "type": "Feature",
                "id": "event-a",
                "properties": {"time": 1000, "mag": 2.0},
                "geometry": {"type": "Point", "coordinates": [140.0, 35.0, 8.0]},
            }
            merge_geojson(path, {"metadata": {"url": "first-query"}, "features": [feature]})
            merge_geojson(path, {"metadata": {"url": "second-query"}, "features": [feature]})
            import json
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["metadata"]["url"], "first-query")
            self.assertEqual(len(saved["features"]), 1)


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
