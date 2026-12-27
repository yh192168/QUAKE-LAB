from __future__ import annotations

import argparse
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

from quake_lab.cli import run_revision_audit
from quake_lab.research.availability import audit_revision_log, build_as_of_catalog, read_revision_log
from quake_lab.storage import _feature_hash


def make_feature(event_id: str, origin: str, magnitude: float, *, updated: str | None = None) -> dict:
    origin_dt = datetime.fromisoformat(origin.replace("Z", "+00:00"))
    properties = {
        "time": origin_dt.timestamp() * 1000,
        "mag": magnitude,
        "magType": "mb",
        "status": "reviewed",
    }
    if updated:
        updated_dt = datetime.fromisoformat(updated.replace("Z", "+00:00"))
        properties["updated"] = updated_dt.timestamp() * 1000
    return {
        "type": "Feature",
        "id": event_id,
        "properties": properties,
        "geometry": {"type": "Point", "coordinates": [140.0, 35.0, 20.0]},
    }


def revision(event_id: str, feature: dict, observed: str | None, *, request_started: str | None = None, unknown: bool = False) -> dict:
    return {
        "source": "USGS",
        "event_id": event_id,
        "observed_at_utc": observed,
        "request_started_at_utc": request_started,
        "first_known_observed_at_utc": observed,
        "observation_time_unknown": unknown,
        "observation_time_basis": "unknown" if unknown else "quake_lab_poll_completed",
        "feature_sha256": _feature_hash(feature),
        "feature": feature,
    }


class AvailabilityAuditTests(unittest.TestCase):
    def test_as_of_catalog_uses_latest_revision_known_at_cutoff(self) -> None:
        first = make_feature(
            "event-a", "2026-01-10T11:00:00Z", 4.1,
            updated="2026-01-10T11:02:00Z",
        )
        second = make_feature(
            "event-a", "2026-01-10T11:00:00Z", 4.5,
            updated="2026-01-10T12:04:00Z",
        )
        legacy = make_feature("legacy", "2026-01-10T10:00:00Z", 4.2)
        future = make_feature("future-origin", "2026-01-10T13:00:00Z", 4.3)
        raw_records = [
            revision(
                "event-a", first, "2026-01-10T12:00:00Z",
                request_started="2026-01-10T11:59:00Z",
            ),
            revision(
                "event-a", second, "2026-01-10T12:05:00Z",
                request_started="2026-01-10T12:04:00Z",
            ),
            revision("legacy", legacy, None, unknown=True),
            revision(
                "future-origin", future, "2026-01-10T12:10:00Z",
                request_started="2026-01-10T12:09:00Z",
            ),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.jsonl"
            path.write_text(
                "".join(json.dumps(item, sort_keys=True) + "\n" for item in raw_records),
                encoding="utf-8",
            )
            records = read_revision_log(path)

        early = build_as_of_catalog(
            records,
            as_of=datetime(2026, 1, 10, 12, 3, tzinfo=timezone.utc),
        )
        later = build_as_of_catalog(
            records,
            as_of=datetime(2026, 1, 10, 12, 20, tzinfo=timezone.utc),
        )

        self.assertEqual([item["id"] for item in early["features"]], ["event-a"])
        self.assertEqual(early["features"][0]["properties"]["mag"], 4.1)
        self.assertEqual([item["id"] for item in later["features"]], ["event-a"])
        self.assertEqual(later["features"][0]["properties"]["mag"], 4.5)
        self.assertEqual(later["metadata"]["quake_lab_as_of"]["excluded_future_origin_events"], 1)
        self.assertTrue(later["metadata"]["quake_lab_as_of"]["unknown_time_revisions_excluded"])

    def test_audit_reports_timestamp_coverage_and_capture_delays(self) -> None:
        first = make_feature(
            "event-a", "2026-01-10T11:00:00Z", 4.1,
            updated="2026-01-10T11:02:00Z",
        )
        second = make_feature(
            "event-a", "2026-01-10T11:00:00Z", 4.5,
            updated="2026-01-10T12:04:00Z",
        )
        legacy = make_feature("legacy", "2026-01-10T10:00:00Z", 4.2)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.jsonl"
            rows = [
                revision("event-a", first, "2026-01-10T12:00:00Z", request_started="2026-01-10T11:59:00Z"),
                revision("event-a", second, "2026-01-10T12:05:00Z", request_started="2026-01-10T12:04:00Z"),
                revision("legacy", legacy, None, unknown=True),
            ]
            path.write_text(
                "".join(json.dumps(item, sort_keys=True) + "\n" for item in rows),
                encoding="utf-8",
            )
            result = audit_revision_log(
                path,
                as_of=datetime(2026, 1, 10, 12, 10, tzinfo=timezone.utc),
            )

        self.assertEqual(result["revision_record_count"], 3)
        self.assertEqual(result["unique_event_count"], 2)
        self.assertEqual(result["known_observation_timestamp_records"], 2)
        self.assertEqual(result["unknown_observation_timestamp_records"], 1)
        self.assertEqual(result["events_with_multiple_recorded_versions"], 1)
        self.assertEqual(result["as_of_snapshot"]["selected_event_versions"], 1)
        self.assertEqual(result["request_start_to_poll_completion_seconds"]["median"], 60.0)
        self.assertEqual(result["origin_to_first_timestamped_observation_delay_hours"]["count"], 1)

    def test_audit_reports_append_only_integrity_and_provenance_coverage(self) -> None:
        a1 = make_feature("event-a", "2026-01-10T10:00:00Z", 4.1)
        a2 = make_feature("event-a", "2026-01-10T10:00:00Z", 4.2)
        b1 = make_feature("event-b", "2026-01-10T10:00:00Z", 4.3)
        b2 = make_feature("event-b", "2026-01-10T10:00:00Z", 4.4)
        c1 = make_feature("event-c", "2026-01-10T10:00:00Z", 4.5)
        c2 = make_feature("event-c", "2026-01-10T10:00:00Z", 4.6)
        d1 = make_feature("event-d", "2026-01-10T10:00:00Z", 4.7)
        d2 = make_feature("event-d", "2026-01-10T10:00:00Z", 4.8)

        rows = [
            revision("event-a", a1, "2026-01-10T12:00:00Z", request_started="2026-01-10T11:59:00Z"),
            revision("event-a", a2, "2026-01-10T12:05:00Z", request_started="2026-01-10T12:04:00Z"),
            revision("event-a", a2, "2026-01-10T12:05:00Z", request_started="2026-01-10T12:04:00Z"),
            revision("event-b", b1, "2026-01-10T12:30:00Z", request_started="2026-01-10T12:29:00Z"),
            revision("event-b", b2, "2026-01-10T12:20:00Z", request_started="2026-01-10T12:19:00Z"),
            revision("event-c", c1, "2026-01-10T12:10:00Z", request_started="2026-01-10T12:09:00Z"),
            revision("event-c", c2, "2026-01-10T12:15:00Z", request_started="2026-01-10T12:14:00Z"),
            revision("event-d", d1, "2026-01-10T12:40:00Z", request_started="2026-01-10T12:39:00Z"),
            revision("event-d", d2, "2026-01-10T12:50:00Z", request_started="2026-01-10T12:49:00Z"),
        ]
        # first_known is an event-level property and should stay stable across versions.
        rows[1]["first_known_observed_at_utc"] = "2026-01-10T12:00:00Z"
        rows[2]["first_known_observed_at_utc"] = "2026-01-10T12:00:00Z"
        rows[3]["first_known_observed_at_utc"] = "2026-01-10T12:20:00Z"
        rows[4]["first_known_observed_at_utc"] = "2026-01-10T12:20:00Z"
        rows[5]["first_known_observed_at_utc"] = "2026-01-10T12:00:00Z"
        rows[6]["first_known_observed_at_utc"] = "2026-01-10T12:05:00Z"
        # Event D has a consistent but inaccurate first-known value: the first
        # observed version predates the first record that carries that field.
        rows[7]["first_known_observed_at_utc"] = None
        rows[8]["first_known_observed_at_utc"] = "2026-01-10T12:50:00Z"

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.jsonl"
            path.write_text(
                "".join(json.dumps(item, sort_keys=True) + "\n" for item in rows),
                encoding="utf-8",
            )
            result = audit_revision_log(
                path,
                as_of=datetime(2026, 1, 10, 13, 0, tzinfo=timezone.utc),
            )

        self.assertEqual(result["integrity"]["distinct_event_versions"], 8)
        self.assertEqual(result["integrity"]["duplicate_event_version_groups"], 1)
        self.assertEqual(result["integrity"]["duplicate_event_version_records"], 1)
        self.assertEqual(result["integrity"]["events_with_duplicate_version_records"], 1)
        self.assertEqual(result["integrity"]["observation_time_order_regressions"], 1)
        self.assertEqual(result["integrity"]["events_with_conflicting_first_known_timestamps"], 1)
        self.assertEqual(result["integrity"]["events_with_first_known_not_matching_earliest_observation"], 2)
        self.assertEqual(result["integrity"]["status"], "issues_detected")
        self.assertIn(
            "first_known_timestamp_not_equal_to_earliest_observation",
            result["integrity"]["issue_categories"],
        )
        self.assertEqual(result["provenance_field_coverage"]["known_records_with_request_start_timestamp"], 9)
        self.assertEqual(result["provenance_field_coverage"]["known_records_missing_first_known_timestamp"], 1)

    def test_revision_audit_cli_prints_integrity_and_writes_outputs(self) -> None:
        event = make_feature("cli-event", "2026-01-10T11:00:00Z", 4.4)
        record = revision(
            "cli-event",
            event,
            "2026-01-10T12:00:00Z",
            request_started="2026-01-10T11:59:00Z",
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            revision_path = root / "revisions.jsonl"
            report_path = root / "audit.json"
            snapshot_path = root / "snapshot.geojson"
            revision_path.write_text(
                json.dumps(record, sort_keys=True) + "\\n",
                encoding="utf-8",
            )
            args = argparse.Namespace(
                revision_path=revision_path,
                as_of=datetime(2026, 1, 10, 13, 0, tzinfo=timezone.utc),
                snapshot_output=snapshot_path,
                output=report_path,
            )
            output = StringIO()
            with redirect_stdout(output):
                exit_code = run_revision_audit(args)

            self.assertEqual(exit_code, 0)
            self.assertTrue(report_path.is_file())
            self.assertTrue(snapshot_path.is_file())
            report = json.loads(report_path.read_text(encoding="utf-8"))
            snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))

        self.assertEqual(report["integrity"]["status"], "clean")
        self.assertEqual(report["integrity"]["issue_category_count"], 0)
        self.assertEqual(report["provenance_field_coverage"]["known_records_with_request_start_timestamp"], 1)
        self.assertEqual(snapshot["metadata"]["quake_lab_as_of"]["selected_event_versions"], 1)
        self.assertIn("Revision-log integrity: clean", output.getvalue())
        self.assertIn("Request-start timestamp coverage: 1 / 1", output.getvalue())
        self.assertIn("First-known timestamp coverage: 1 / 1", output.getvalue())

    def test_read_revision_log_rejects_malformed_properties_and_unknown_flag(self) -> None:
        feature = make_feature("event-a", "2026-01-10T11:00:00Z", 4.1)
        record = revision("event-a", feature, "2026-01-10T12:00:00Z")
        malformed_feature = dict(feature, properties=["not", "an", "object"])
        malformed_properties = revision(
            "event-a", malformed_feature, "2026-01-10T12:00:00Z"
        )
        malformed_flag = dict(record, observation_time_unknown="false")

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.jsonl"
            path.write_text(
                json.dumps(malformed_properties) + "\n", encoding="utf-8"
            )
            with self.assertRaisesRegex(ValueError, "properties must be an object"):
                read_revision_log(path)
            path.write_text(json.dumps(malformed_flag) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "must be a boolean"):
                read_revision_log(path)

    def test_read_revision_log_rejects_hash_mismatch_and_partial_line(self) -> None:
        feature = make_feature("event-a", "2026-01-10T11:00:00Z", 4.1)
        record = revision("event-a", feature, "2026-01-10T12:00:00Z")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.jsonl"
            bad_hash = dict(record, feature_sha256="0" * 64)
            path.write_text(json.dumps(bad_hash) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                read_revision_log(path)
            path.write_text(json.dumps(record), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "incomplete final line"):
                read_revision_log(path)


if __name__ == "__main__":
    unittest.main()
