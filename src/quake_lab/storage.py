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
    """Merge incoming features by feature id and atomically write the result."""
    existing_features: list[dict[str, Any]] = []
    if path.exists():
        with path.open("r", encoding="utf-8") as handle:
            existing = json.load(handle)
        if existing.get("type") != "FeatureCollection":
            raise ValueError(f"{path} is not a GeoJSON FeatureCollection")
        existing_features = existing.get("features", [])

    merged = {
        feature.get("id"): feature
        for feature in [*existing_features, *incoming.get("features", [])]
        if feature.get("id")
    }
    features = sorted(
        merged.values(),
        key=lambda item: (item.get("properties") or {}).get("time") or 0,
    )
    result = {
        "type": "FeatureCollection",
        "metadata": incoming.get("metadata", {}),
        "features": features,
    }
    _atomic_write_text(path, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return len(features)


def upsert_csv(path: Path, records: Iterable[dict[str, Any]]) -> int:
    """Upsert rows by (source, event_id), then sort by event time."""
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    if path.exists():
        with path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                rows[(row["source"], row["event_id"])] = row

    for record in records:
        key = (str(record["source"]), str(record["event_id"]))
        rows[key] = {field: record.get(field, "") for field in CSV_FIELDS}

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
