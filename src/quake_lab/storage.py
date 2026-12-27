"""Local, deterministic storage for raw and normalized earthquake events."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import tempfile
from pathlib import Path
from datetime import datetime, timezone
from typing import Any, Iterable

CSV_FIELDS = [
    "event_id", "source", "time_utc", "retrieved_at_utc",
    "latitude", "longitude", "depth_km", "magnitude", "magnitude_type",
    "place", "event_type", "status", "updated_utc", "event_url",
]


def _feature_hash(feature: dict[str, Any]) -> str:
    canonical = json.dumps(
        feature, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _normalize_utc_timestamp(value: str | None) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _load_revision_hashes(
    path: Path,
    *,
    first_known_by_event: dict[str, str] | None = None,
) -> set[tuple[str, str]]:
    """Load event/version keys and known first observation timestamps."""
    if not path.exists():
        return set()

    with path.open("rb+") as handle:
        content = handle.read()
        if content and not content.endswith(b"\n"):
            final_newline = content.rfind(b"\n")
            valid_length = final_newline + 1
            handle.seek(valid_length)
            handle.truncate()
            content = content[:valid_length]

    known: set[tuple[str, str]] = set()
    for line_number, line in enumerate(content.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line.decode("utf-8"))
            event_id = str(record["event_id"])
            digest = str(record["feature_sha256"])
        except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ValueError(f"invalid revision log record at {path}:{line_number}") from exc
        known.add((event_id, digest))
        if first_known_by_event is not None and not record.get("observation_time_unknown", False):
            observed_at = _normalize_utc_timestamp(record.get("observed_at_utc"))
            if observed_at is not None:
                previous = first_known_by_event.get(event_id)
                if previous is None or observed_at < previous:
                    first_known_by_event[event_id] = observed_at
    return known


def _append_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not records:
        path.touch(exist_ok=True)
        return
    with path.open("ab") as handle:
        for record in records:
            line = json.dumps(
                record, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
            handle.write(line + b"\n")
        handle.flush()
        os.fsync(handle.fileno())


def merge_geojson(
    path: Path,
    incoming: dict[str, Any],
    *,
    observed_at_utc: str | None = None,
    request_started_at_utc: str | None = None,
    revision_path: Path | None = None,
) -> int:
    """Merge the latest feature per ID and append every newly observed version.

    Revision records make it possible to reconstruct which catalog version was
    visible at a historical forecast issue time. Existing catalogs without a
    revision log are seeded with observation_time_unknown=true instead of
    pretending their original retrieval time is known.
    """
    existing: dict[str, Any] = {}
    if path.exists():
        with path.open("r", encoding="utf-8") as handle:
            existing = json.load(handle)
        if existing.get("type") != "FeatureCollection":
            raise ValueError(f"{path} is not a GeoJSON FeatureCollection")

    if revision_path is None:
        revision_path = path.with_name("usgs_event_revisions.jsonl")

    existing_features = existing.get("features", [])
    old_by_id = {
        str(feature.get("id")): feature
        for feature in existing_features
        if feature.get("id")
    }
    first_known_by_event: dict[str, str] = {}
    known_versions = _load_revision_hashes(
        revision_path,
        first_known_by_event=first_known_by_event,
    )
    revisions: list[dict[str, Any]] = []
    observed_at = _normalize_utc_timestamp(observed_at_utc)
    request_started_at = _normalize_utc_timestamp(request_started_at_utc)
    incoming_by_id = {
        str(feature["id"]): feature
        for feature in incoming.get("features", [])
        if isinstance(feature, dict) and feature.get("id")
    }

    # Backfill any current-snapshot version that is missing from the log.
    # If the same version is present in this live response, record it with the
    # current poll-completion time rather than incorrectly marking it unknown.
    for event_id, feature in old_by_id.items():
        digest = _feature_hash(feature)
        key = (event_id, digest)
        if key in known_versions:
            continue
        current_feature = incoming_by_id.get(event_id)
        if current_feature is not None and _feature_hash(current_feature) == digest:
            continue
        revisions.append({
            "source": "USGS",
            "event_id": event_id,
            "observed_at_utc": None,
            "request_started_at_utc": None,
            "first_known_observed_at_utc": first_known_by_event.get(event_id),
            "observation_time_unknown": True,
            "observation_time_basis": "legacy_snapshot_without_poll_timestamp",
            "feature_sha256": digest,
            "feature": feature,
        })
        known_versions.add(key)

    merged = dict(old_by_id)
    changed = not existing
    for feature in incoming.get("features", []):
        feature_id = feature.get("id") if isinstance(feature, dict) else None
        if not feature_id:
            continue
        event_id = str(feature_id)
        digest = _feature_hash(feature)
        key = (event_id, digest)
        if key not in known_versions:
            first_known = first_known_by_event.get(event_id)
            if first_known is None and observed_at is not None:
                first_known = observed_at
                first_known_by_event[event_id] = observed_at
            revisions.append({
                "source": "USGS",
                "event_id": event_id,
                "observed_at_utc": observed_at,
                "request_started_at_utc": request_started_at,
                "first_known_observed_at_utc": first_known,
                "observation_time_unknown": observed_at is None,
                "observation_time_basis": (
                    "quake_lab_poll_completed" if observed_at is not None else "unknown"
                ),
                "feature_sha256": digest,
                "feature": feature,
            })
            known_versions.add(key)
        if merged.get(event_id) != feature:
            changed = True
        merged[event_id] = feature

    # Write history first. If the process stops before the current snapshot is
    # updated, the version hash makes the next run idempotent.
    _append_jsonl(revision_path, revisions)

    features = sorted(
        merged.values(),
        key=lambda item: (
            (item.get("properties") or {}).get("time") or 0,
            str(item.get("id") or ""),
        ),
    )
    # Keep source metadata from the last poll that changed event content.
    metadata = incoming.get("metadata", {}) if changed else existing.get("metadata", {})
    result = {
        "type": "FeatureCollection",
        "metadata": metadata,
        "features": features,
    }
    if result != existing:
        _atomic_write_text(path, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return len(features)


def upsert_csv(path: Path, records: Iterable[dict[str, Any]]) -> int:
    """Upsert rows by (source, event_id), preserving first-seen timestamps."""
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    if path.exists():
        with path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                rows[(row["source"], row["event_id"])] = row

    for record in records:
        key = (str(record["source"]), str(record["event_id"]))
        new_row = {
            field: "" if record.get(field) is None else str(record.get(field, ""))
            for field in CSV_FIELDS
        }
        previous = rows.get(key)
        if previous:
            unchanged_source_record = all(
                previous.get(field, "") == new_row[field]
                for field in CSV_FIELDS
                if field != "retrieved_at_utc"
            )
            if unchanged_source_record:
                new_row["retrieved_at_utc"] = previous.get("retrieved_at_utc", "")
        rows[key] = new_row

    ordered = sorted(rows.values(), key=lambda row: (row["time_utc"], row["source"], row["event_id"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent, text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(ordered)
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise
    return len(ordered)



def replace_source_rows(
    path: Path,
    *,
    source: str,
    records: Iterable[dict[str, Any]],
) -> int:
    """Replace one source's current-view rows while preserving all other sources.

    This is used for sources such as JMA where later bulletins can revise or
    cancel an event. It prevents stale source rows surviving a cancellation.
    """
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    if path.exists():
        with path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                if row.get("source") != source:
                    rows[(row["source"], row["event_id"])] = row

    for record in records:
        if str(record.get("source") or "") != source:
            raise ValueError(f"record source must be {source!r}")
        key = (source, str(record["event_id"]))
        rows[key] = {
            field: "" if record.get(field) is None else str(record.get(field, ""))
            for field in CSV_FIELDS
        }

    ordered = sorted(
        rows.values(),
        key=lambda row: (row["time_utc"], row["source"], row["event_id"]),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", dir=path.parent, text=True
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle, fieldnames=CSV_FIELDS, extrasaction="ignore"
            )
            writer.writeheader()
            writer.writerows(ordered)
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise
    return len(ordered)

def read_csv(path: Path) -> list[dict[str, str]]:
    """Read normalized event rows."""
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    """Atomically write a JSON report."""
    _atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent, text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise
