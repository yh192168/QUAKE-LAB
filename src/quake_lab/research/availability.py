"""Availability-time provenance and point-in-time USGS catalog reconstruction.

The poll completion timestamp is the conservative time at which QUAKE-LAB
knows a returned feature was available. The request start time is retained as
the left edge of the observation interval; the exact publication time inside
that interval is not known.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from quake_lab.storage import _feature_hash


def _parse_aware(value: Any, *, field: str, line_number: int) -> datetime | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ValueError(f"revision log line {line_number}: {field} must be an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(
            f"revision log line {line_number}: invalid {field} timestamp"
        ) from exc
    if parsed.tzinfo is None:
        raise ValueError(
            f"revision log line {line_number}: {field} must include a timezone"
        )
    return parsed.astimezone(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat().replace("+00:00", "Z") if value else None


def _percentile(values: list[float], probability: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    fraction = position - lower
    return ordered[lower] * (1 - fraction) + ordered[upper] * fraction


def _distribution(values: list[float]) -> dict[str, Any]:
    if not values:
        return {
            "count": 0,
            "median": None,
            "p90": None,
            "p95": None,
            "maximum": None,
        }
    return {
        "count": len(values),
        "median": _percentile(values, 0.5),
        "p90": _percentile(values, 0.9),
        "p95": _percentile(values, 0.95),
        "maximum": max(values),
    }


def read_revision_log(path: Path) -> list[dict[str, Any]]:
    """Read and validate append-only revision records without modifying them."""
    if not path.is_file():
        raise FileNotFoundError(f"USGS revision log does not exist: {path}")

    records: list[dict[str, Any]] = []
    with path.open("rb") as handle:
        for line_number, raw_line in enumerate(handle, start=1):
            if not raw_line.strip():
                continue
            if not raw_line.endswith(b"\n"):
                raise ValueError(
                    f"revision log has an incomplete final line at line {line_number}; "
                    "repair or recollect before auditing"
                )
            try:
                item = json.loads(raw_line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError(
                    f"invalid JSON in revision log at line {line_number}"
                ) from exc
            if not isinstance(item, dict):
                raise ValueError(f"revision log line {line_number} must be a JSON object")

            event_id = str(item.get("event_id") or "")
            feature = item.get("feature")
            digest = str(item.get("feature_sha256") or "")
            if not event_id or not isinstance(feature, dict):
                raise ValueError(
                    f"revision log line {line_number} is missing event_id or feature"
                )
            if str(feature.get("id") or "") != event_id:
                raise ValueError(
                    f"revision log line {line_number}: feature ID does not match event_id"
                )
            if not digest or _feature_hash(feature) != digest:
                raise ValueError(
                    f"revision log line {line_number}: feature SHA-256 mismatch"
                )

            observed_at = _parse_aware(
                item.get("observed_at_utc"),
                field="observed_at_utc",
                line_number=line_number,
            )
            request_started_at = _parse_aware(
                item.get("request_started_at_utc"),
                field="request_started_at_utc",
                line_number=line_number,
            )
            first_known_at = _parse_aware(
                item.get("first_known_observed_at_utc"),
                field="first_known_observed_at_utc",
                line_number=line_number,
            )
            observation_unknown = bool(item.get("observation_time_unknown", observed_at is None))
            if observation_unknown and observed_at is not None:
                raise ValueError(
                    f"revision log line {line_number}: timestamp exists but is marked unknown"
                )
            if not observation_unknown and observed_at is None:
                raise ValueError(
                    f"revision log line {line_number}: known observation time is missing"
                )
            if (
                request_started_at is not None
                and observed_at is not None
                and request_started_at > observed_at
            ):
                raise ValueError(
                    f"revision log line {line_number}: request start is after poll completion"
                )
            if first_known_at is not None and observed_at is not None and first_known_at > observed_at:
                raise ValueError(
                    f"revision log line {line_number}: first-known time is after this revision"
                )

            properties = feature.get("properties") or {}
            origin_ms = properties.get("time")
            updated_ms = properties.get("updated")
            try:
                origin_at = (
                    datetime.fromtimestamp(float(origin_ms) / 1000, tz=timezone.utc)
                    if origin_ms is not None else None
                )
            except (TypeError, ValueError, OverflowError, OSError):
                origin_at = None
            try:
                updated_at = (
                    datetime.fromtimestamp(float(updated_ms) / 1000, tz=timezone.utc)
                    if updated_ms is not None else None
                )
            except (TypeError, ValueError, OverflowError, OSError):
                updated_at = None

            records.append({
                **item,
                "event_id": event_id,
                "feature_sha256": digest,
                "feature": feature,
                "_line_number": line_number,
                "_observed_at": observed_at,
                "_request_started_at": request_started_at,
                "_first_known_at": first_known_at,
                "_observation_unknown": observation_unknown,
                "_origin_at": origin_at,
                "_updated_at": updated_at,
            })
    return records


def build_as_of_catalog(
    records: list[dict[str, Any]],
    *,
    as_of: datetime,
) -> dict[str, Any]:
    """Reconstruct the latest feature version known by QUAKE-LAB at a cutoff.

    Unknown-time legacy versions are excluded. Only events whose origin time
    is not later than the cutoff are retained.
    """
    if as_of.tzinfo is None:
        raise ValueError("as_of must be timezone-aware")
    cutoff = as_of.astimezone(timezone.utc)
    latest_by_id: dict[str, dict[str, Any]] = {}

    for record in records:
        observed_at = record["_observed_at"]
        if record["_observation_unknown"] or observed_at is None or observed_at > cutoff:
            continue
        current = latest_by_id.get(record["event_id"])
        if current is None or (
            observed_at,
            record["_line_number"],
        ) > (
            current["_observed_at"],
            current["_line_number"],
        ):
            latest_by_id[record["event_id"]] = record

    features: list[dict[str, Any]] = []
    excluded_future_origin = 0
    excluded_missing_origin_time = 0
    for record in latest_by_id.values():
        origin_at = record["_origin_at"]
        if origin_at is None:
            excluded_missing_origin_time += 1
            continue
        if origin_at > cutoff:
            excluded_future_origin += 1
            continue
        features.append(record["feature"])

    features.sort(
        key=lambda feature: (
            (feature.get("properties") or {}).get("time") or 0,
            str(feature.get("id") or ""),
        )
    )
    return {
        "type": "FeatureCollection",
        "metadata": {
            "quake_lab_as_of": {
                "as_of_utc": _iso(cutoff),
                "availability_basis": "first confirmed QUAKE-LAB poll completion",
                "unknown_time_revisions_excluded": True,
                "selected_event_versions": len(features),
                "excluded_future_origin_events": excluded_future_origin,
                "excluded_missing_origin_time_events": excluded_missing_origin_time,
                "eligible_known_revision_records": sum(
                    1 for item in records
                    if not item["_observation_unknown"]
                    and item["_observed_at"] is not None
                    and item["_observed_at"] <= cutoff
                ),
                "note": (
                    "This is an as-observed-by-this-project snapshot, not the exact "
                    "USGS publication-time catalog. A feature is treated as available "
                    "no earlier than the poll completion time."
                ),
            }
        },
        "features": features,
    }


def audit_revision_log(
    path: Path,
    *,
    as_of: datetime | None = None,
) -> dict[str, Any]:
    """Summarize observation-time completeness, revision depth, and capture lag."""
    records = read_revision_log(path)
    by_event: dict[str, list[dict[str, Any]]] = {}
    known = [record for record in records if not record["_observation_unknown"]]
    unknown = [record for record in records if record["_observation_unknown"]]

    for record in records:
        by_event.setdefault(record["event_id"], []).append(record)

    first_seen: dict[str, datetime] = {}
    origin_delay_hours: list[float] = []
    update_capture_delay_hours: list[float] = []
    poll_duration_seconds: list[float] = []
    first_known_record_by_event: dict[str, dict[str, Any]] = {}
    for record in known:
        observed_at = record["_observed_at"]
        if observed_at is None:
            continue
        previous = first_seen.get(record["event_id"])
        if previous is None or observed_at < previous:
            first_seen[record["event_id"]] = observed_at
            first_known_record_by_event[record["event_id"]] = record
        if record["_updated_at"] is not None:
            update_capture_delay_hours.append(
                (observed_at - record["_updated_at"]).total_seconds() / 3600
            )
        if record["_request_started_at"] is not None:
            poll_duration_seconds.append(
                (observed_at - record["_request_started_at"]).total_seconds()
            )

    for record in first_known_record_by_event.values():
        if record["_origin_at"] is not None:
            origin_delay_hours.append(
                (record["_observed_at"] - record["_origin_at"]).total_seconds() / 3600
            )

    observed_times = [record["_observed_at"] for record in known if record["_observed_at"]]
    version_counts = [len(items) for items in by_event.values()]
    latest_as_of = None
    if as_of is not None:
        latest_as_of = build_as_of_catalog(records, as_of=as_of)["metadata"]["quake_lab_as_of"]

    latest_observation = max(observed_times) if observed_times else None
    earliest_observation = min(observed_times) if observed_times else None
    return {
        "model": "quake_lab_usgs_revision_availability_audit",
        "revision_log_path": str(path),
        "revision_record_count": len(records),
        "unique_event_count": len(by_event),
        "known_observation_timestamp_records": len(known),
        "unknown_observation_timestamp_records": len(unknown),
        "known_timestamp_record_fraction": len(known) / len(records) if records else None,
        "events_with_multiple_recorded_versions": sum(count > 1 for count in version_counts),
        "events_with_unknown_time_versions": sum(
            any(record["_observation_unknown"] for record in items)
            for items in by_event.values()
        ),
        "events_with_known_and_unknown_versions": sum(
            any(record["_observation_unknown"] for record in items)
            and any(not record["_observation_unknown"] for record in items)
            for items in by_event.values()
        ),
        "maximum_versions_for_one_event": max(version_counts, default=0),
        "earliest_observed_at_utc": _iso(earliest_observation),
        "latest_observed_at_utc": _iso(latest_observation),
        "origin_to_first_timestamped_observation_delay_hours": _distribution(origin_delay_hours),
        "usgs_updated_to_project_capture_delay_hours": _distribution(update_capture_delay_hours),
        "request_start_to_poll_completion_seconds": _distribution(poll_duration_seconds),
        "as_of_snapshot": latest_as_of,
        "limitations": [
            "observed_at_utc is the time QUAKE-LAB completed a poll and received the feature, not the exact time USGS first published it.",
            "The request-start to poll-completion interval bounds the time of retrieval but does not reveal the exact instant the event entered the source catalog.",
            "Legacy revisions without a timestamp remain unknown and are excluded from as-of snapshots.",
            "The historical backfill snapshot has no original event-level availability timestamps and cannot be retroactively converted into a strict as-of archive.",
        ],
    }
