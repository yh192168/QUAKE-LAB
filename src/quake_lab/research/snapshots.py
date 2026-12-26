"""Reconstruct event-catalog snapshots using when each version was observed."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _utc_datetime(value: datetime, *, name: str) -> datetime:
    if value.tzinfo is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc)


def load_event_features_as_of(
    revision_path: Path,
    as_of: datetime,
    *,
    include_unknown_observation_time: bool = False,
) -> list[dict[str, Any]]:
    """Return the latest known feature version for each event at an issue time.

    A source event may be revised after its origin time. Using the latest
    catalog directly for a historical forecast can leak future revisions into
    the model input. This function keeps only versions observed on or before
    the requested issue time. Legacy records with unknown observation time are
    excluded unless explicitly requested.
    """
    cutoff = _utc_datetime(as_of, name="as_of")
    if not revision_path.exists():
        raise FileNotFoundError(f"event revision log does not exist: {revision_path}")

    latest: dict[str, tuple[datetime | None, dict[str, Any]]] = {}
    with revision_path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
                event_id = str(record["event_id"])
                feature = record["feature"]
                if not isinstance(feature, dict):
                    raise TypeError("feature must be an object")
                observed_raw = record.get("observed_at_utc")
                unknown = bool(record.get("observation_time_unknown")) or not observed_raw
                if unknown:
                    if not include_unknown_observation_time:
                        continue
                    observed_at = None
                else:
                    observed_at = datetime.fromisoformat(
                        str(observed_raw).replace("Z", "+00:00")
                    )
                    observed_at = _utc_datetime(observed_at, name="observed_at_utc")
                    if observed_at > cutoff:
                        continue
            except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
                raise ValueError(
                    f"invalid event revision record at {revision_path}:{line_number}"
                ) from exc

            previous = latest.get(event_id)
            if previous is None:
                latest[event_id] = (observed_at, feature)
            else:
                previous_time = previous[0]
                if observed_at is None:
                    continue
                if previous_time is None or observed_at >= previous_time:
                    latest[event_id] = (observed_at, feature)

    def origin_time(feature: dict[str, Any]) -> float:
        value = (feature.get("properties") or {}).get("time")
        return float(value) if isinstance(value, (int, float)) else float("inf")

    return sorted(
        (item[1] for item in latest.values()),
        key=lambda feature: (origin_time(feature), str(feature.get("id") or "")),
    )


def load_event_features_latest(
    revision_path: Path,
    *,
    include_unknown_observation_time: bool = False,
) -> list[dict[str, Any]]:
    """Return the latest recorded catalog state, excluding unknown-time records by default."""
    return load_event_features_as_of(
        revision_path,
        datetime.max.replace(tzinfo=timezone.utc),
        include_unknown_observation_time=include_unknown_observation_time,
    )
