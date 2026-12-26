"""Local, deterministic storage for raw and normalized earthquake events."""

from __future__ import annotations

import csv
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Iterable

CSV_FIELDS = [
    "event_id", "source", "time_utc", "retrieved_at_utc",
    "latitude", "longitude", "depth_km", "magnitude", "magnitude_type",
    "place", "event_type", "status", "updated_utc", "event_url",
]


def merge_geojson(path: Path, incoming: dict[str, Any]) -> int:
    """Merge events by source ID without changing metadata on unchanged polls."""
    existing: dict[str, Any] = {}
    if path.exists():
        with path.open("r", encoding="utf-8") as handle:
            existing = json.load(handle)
        if existing.get("type") != "FeatureCollection":
            raise ValueError(f"{path} is not a GeoJSON FeatureCollection")

    existing_features = existing.get("features", [])
    old_by_id = {feature.get("id"): feature for feature in existing_features if feature.get("id")}
    merged = dict(old_by_id)
    changed = not existing
    for feature in incoming.get("features", []):
        feature_id = feature.get("id")
        if not feature_id:
            continue
        if merged.get(feature_id) != feature:
            changed = True
        merged[feature_id] = feature

    features = sorted(
        merged.values(),
        key=lambda item: (
            (item.get("properties") or {}).get("time") or 0,
            str(item.get("id") or ""),
        ),
    )
    # Keep the source metadata from the last poll that changed event content.
    # The full request URL and each poll's retrieval time are recorded in the
    # collection summary artifact rather than forcing a repository data commit
    # every time an unchanged seven-day window is checked.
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
