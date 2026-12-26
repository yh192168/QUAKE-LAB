from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from quake_lab.research.snapshots import (
    load_event_features_as_of,
    load_event_features_latest,
)


class SnapshotTests(unittest.TestCase):
    def test_as_of_snapshot_selects_latest_version_known_at_issue_time(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.jsonl"
            records = [
                {
                    "event_id": "event-a",
                    "observed_at_utc": "2026-01-01T00:00:00Z",
                    "observation_time_unknown": False,
                    "feature": {
                        "id": "event-a",
                        "properties": {"time": 1000, "mag": 3.1},
                    },
                },
                {
                    "event_id": "event-a",
                    "observed_at_utc": "2026-01-03T00:00:00Z",
                    "observation_time_unknown": False,
                    "feature": {
                        "id": "event-a",
                        "properties": {"time": 1000, "mag": 3.5},
                    },
                },
                {
                    "event_id": "event-b",
                    "observed_at_utc": "2026-01-04T00:00:00Z",
                    "observation_time_unknown": False,
                    "feature": {
                        "id": "event-b",
                        "properties": {"time": 2000, "mag": 2.0},
                    },
                },
            ]
            path.write_text(
                "".join(json.dumps(item) + "\n" for item in records),
                encoding="utf-8",
            )

            before_revision = load_event_features_as_of(
                path, datetime(2026, 1, 2, tzinfo=timezone.utc)
            )
            after_revision = load_event_features_as_of(
                path, datetime(2026, 1, 3, tzinfo=timezone.utc)
            )
            self.assertEqual(before_revision[0]["properties"]["mag"], 3.1)
            self.assertEqual(after_revision[0]["properties"]["mag"], 3.5)
            self.assertEqual(len(before_revision), 1)
            self.assertEqual(len(after_revision), 1)

    def test_unknown_observation_time_is_excluded_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.jsonl"
            record = {
                "event_id": "legacy",
                "observed_at_utc": None,
                "observation_time_unknown": True,
                "feature": {"id": "legacy", "properties": {"time": 1000}},
            }
            path.write_text(json.dumps(record) + "\n", encoding="utf-8")
            cutoff = datetime(2026, 1, 2, tzinfo=timezone.utc)

            self.assertEqual(load_event_features_as_of(path, cutoff), [])
            included = load_event_features_as_of(
                path, cutoff, include_unknown_observation_time=True
            )
            self.assertEqual(len(included), 1)

    def test_latest_snapshot_and_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.jsonl"
            path.write_text(
                json.dumps({
                    "event_id": "event-a",
                    "observed_at_utc": "2026-01-01T00:00:00Z",
                    "observation_time_unknown": False,
                    "feature": {"id": "event-a", "properties": {"time": 1000}},
                }) + "\n",
                encoding="utf-8",
            )
            self.assertEqual(len(load_event_features_latest(path)), 1)
            with self.assertRaises(FileNotFoundError):
                load_event_features_latest(Path(directory) / "missing.jsonl")

    def test_as_of_time_must_be_timezone_aware(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.jsonl"
            path.write_text("", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_event_features_as_of(path, datetime(2026, 1, 1))


if __name__ == "__main__":
    unittest.main()
