"""Build a current JMA event catalog from revision-like bulletin observations.

Bulletins are observations about earthquakes, not earthquakes themselves. This
module selects the latest observation per JMA EventID and excludes events whose
latest bulletin is a cancellation. The original bulletin archive remains intact.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any, Iterable


def _timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _finite_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def normalize_jma_observations(
    observations: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    """Select the latest usable bulletin state per physical JMA EventID.

    The sort key uses report time, then retrieval time, then archive order.
    Cancellation is applied only when it is the latest state for that EventID.
    """
    latest: dict[str, tuple[tuple[datetime, datetime, int], dict[str, Any]]] = {}
    total = 0
    for index, observation in enumerate(observations):
        total += 1
        event_id = str(observation.get("earthquake_id") or "").strip()
        if not event_id:
            continue
        report_time = _timestamp(observation.get("report_time_utc"))
        retrieved_time = _timestamp(observation.get("retrieved_at_utc"))
        rank = (
            report_time or retrieved_time or datetime.min.replace(tzinfo=timezone.utc),
            retrieved_time or datetime.min.replace(tzinfo=timezone.utc),
            index,
        )
        previous = latest.get(event_id)
        if previous is None or rank > previous[0]:
            latest[event_id] = (rank, observation)

    records: list[dict[str, Any]] = []
    cancelled = 0
    missing_origin = 0
    for event_id, (_, observation) in sorted(latest.items()):
        if str(observation.get("status") or "").lower() == "cancelled":
            cancelled += 1
            continue

        origin_time = _timestamp(observation.get("origin_time_utc"))
        if origin_time is None:
            missing_origin += 1
            continue

        latitude = _finite_number(observation.get("latitude"))
        longitude = _finite_number(observation.get("longitude"))
        depth = _finite_number(observation.get("depth_km"))
        magnitude = _finite_number(observation.get("magnitude"))
        if latitude is not None and not -90 <= latitude <= 90:
            latitude = None
        if longitude is not None and not -180 <= longitude <= 180:
            longitude = None
        if depth is not None and depth < 0:
            depth = None

        records.append({
            "event_id": event_id,
            "source": "JMA",
            "time_utc": origin_time.isoformat().replace("+00:00", "Z"),
            "retrieved_at_utc": observation.get("retrieved_at_utc") or "",
            "latitude": latitude,
            "longitude": longitude,
            "depth_km": depth,
            "magnitude": magnitude,
            "magnitude_type": observation.get("magnitude_type") or "",
            "place": observation.get("place") or "",
            "event_type": "earthquake",
            "status": "published",
            "updated_utc": observation.get("report_time_utc") or "",
            "event_url": observation.get("source_url") or "",
        })

    return {
        "records": records,
        "source_observation_count": total,
        "unique_event_count": len(latest),
        "active_event_count": len(records),
        "cancelled_event_count": cancelled,
        "missing_origin_time_count": missing_origin,
    }
