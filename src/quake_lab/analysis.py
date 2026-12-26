"""Descriptive analyses; these metrics are not earthquake predictions."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Any


def daily_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize event counts by UTC day and basic magnitude statistics."""
    daily_counts: Counter[str] = Counter()
    magnitudes: list[float] = []

    for record in records:
        raw_time = record.get("time_utc")
        if not raw_time:
            continue
        try:
            timestamp = datetime.fromisoformat(str(raw_time).replace("Z", "+00:00"))
        except ValueError:
            continue
        if timestamp.tzinfo is None:
            continue
        day = timestamp.astimezone(timezone.utc).date().isoformat()
        daily_counts[day] += 1

        raw_magnitude = record.get("magnitude")
        if raw_magnitude not in (None, ""):
            try:
                magnitudes.append(float(raw_magnitude))
            except (TypeError, ValueError):
                pass

    count = len(magnitudes)
    return {
        "analysis_type": "descriptive_daily_activity",
        "prediction": False,
        "event_count": sum(daily_counts.values()),
        "days_with_events": len(daily_counts),
        "daily_event_counts": dict(sorted(daily_counts.items())),
        "magnitude_count": count,
        "magnitude_mean": (sum(magnitudes) / count) if count else None,
        "magnitude_max": max(magnitudes) if count else None,
        "notes": [
            "Counts describe the supplied catalog, not the complete physical earthquake population.",
            "Catalog coverage and detection thresholds can change over time.",
            "An activity change is not evidence that a larger earthquake will follow.",
        ],
    }
