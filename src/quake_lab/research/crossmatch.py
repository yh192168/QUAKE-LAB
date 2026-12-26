"""Conservative cross-agency candidate generation (never automatic event merging).

JMA and USGS event identifiers are source-specific. This module only proposes
pairs for human review using origin-time and epicentral-distance gates. It
never rewrites the normalized catalog or claims that a pair is identical.
Magnitude and depth differences are descriptive because agency methods and
rounding can differ.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any, Iterable


EARTH_RADIUS_KM = 6371.0088


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(min(1.0, max(0.0, a))))


def generate_crossmatch_candidates(
    records: Iterable[dict[str, Any]],
    *,
    max_time_difference_seconds: float = 120.0,
    max_distance_km: float = 75.0,
) -> dict[str, Any]:
    """Generate review candidates without merging or deleting source rows."""
    if not math.isfinite(max_time_difference_seconds) or max_time_difference_seconds <= 0:
        raise ValueError("max_time_difference_seconds must be positive and finite")
    if not math.isfinite(max_distance_km) or max_distance_km <= 0 or max_distance_km > math.pi * EARTH_RADIUS_KM:
        raise ValueError("max_distance_km must be positive, finite, and no greater than half Earth's circumference")

    jma: list[dict[str, Any]] = []
    usgs: list[dict[str, Any]] = []
    skipped: dict[str, int] = {
        "unknown_source": 0, "invalid_identity": 0,
        "invalid_time": 0, "invalid_coordinates": 0,
    }
    total = 0

    for row in records:
        total += 1
        source = str(row.get("source") or "").strip().upper()
        if source not in {"JMA", "USGS"}:
            skipped["unknown_source"] += 1
            continue
        event_id = str(row.get("event_id") or "").strip()
        if not event_id:
            skipped["invalid_identity"] += 1
            continue
        origin = _time(row.get("time_utc"))
        lat, lon = _number(row.get("latitude")), _number(row.get("longitude"))
        if origin is None:
            skipped["invalid_time"] += 1
            continue
        if lat is None or lon is None or not -90 <= lat <= 90 or not -180 <= lon <= 180:
            skipped["invalid_coordinates"] += 1
            continue
        normalized = {
            "source": source,
            "event_id": event_id,
            "time": origin,
            "latitude": lat,
            "longitude": lon,
            "depth_km": _number(row.get("depth_km")),
            "magnitude": _number(row.get("magnitude")),
            "magnitude_type": str(row.get("magnitude_type") or ""),
            "place": str(row.get("place") or ""),
            "event_url": str(row.get("event_url") or ""),
        }
        (jma if source == "JMA" else usgs).append(normalized)

    candidates: list[dict[str, Any]] = []
    for j in jma:
        for u in usgs:
            dt = abs((j["time"] - u["time"]).total_seconds())
            if dt > max_time_difference_seconds:
                continue
            distance = _distance_km(j["latitude"], j["longitude"], u["latitude"], u["longitude"])
            if distance > max_distance_km:
                continue
            # Lower score means closer in time and space. Magnitude/depth are
            # deliberately excluded from the score and from the acceptance gate.
            score = (dt / max_time_difference_seconds) + (distance / max_distance_km)
            candidates.append({
                "jma_event_id": j["event_id"],
                "usgs_event_id": u["event_id"],
                "time_difference_seconds": round(dt, 3),
                "epicentral_distance_km": round(distance, 3),
                "jma_magnitude": j["magnitude"],
                "jma_magnitude_type": j["magnitude_type"],
                "usgs_magnitude": u["magnitude"],
                "usgs_magnitude_type": u["magnitude_type"],
                "magnitude_difference": (
                    round(abs(j["magnitude"] - u["magnitude"]), 3)
                    if j["magnitude"] is not None and u["magnitude"] is not None
                    else None
                ),
                "depth_difference_km": (
                    round(abs(j["depth_km"] - u["depth_km"]), 3)
                    if j["depth_km"] is not None and u["depth_km"] is not None
                    else None
                ),
                "jma_place": j["place"],
                "usgs_place": u["place"],
                "jma_url": j["event_url"],
                "usgs_url": u["event_url"],
                "review_score": round(score, 6),
                "review_only": True,
            })

    candidates.sort(key=lambda x: (
        x["review_score"], x["time_difference_seconds"],
        x["epicentral_distance_km"], x["jma_event_id"], x["usgs_event_id"],
    ))
    jma_degree: dict[str, int] = {}
    usgs_degree: dict[str, int] = {}
    for pair in candidates:
        jma_degree[pair["jma_event_id"]] = jma_degree.get(pair["jma_event_id"], 0) + 1
        usgs_degree[pair["usgs_event_id"]] = usgs_degree.get(pair["usgs_event_id"], 0) + 1

    best_jma: dict[str, dict[str, Any]] = {}
    best_usgs: dict[str, dict[str, Any]] = {}
    for pair in candidates:
        best_jma.setdefault(pair["jma_event_id"], pair)
        best_usgs.setdefault(pair["usgs_event_id"], pair)
    for pair in candidates:
        pair["mutual_best_candidate"] = (
            best_jma[pair["jma_event_id"]] is pair
            and best_usgs[pair["usgs_event_id"]] is pair
        )
        pair["ambiguous_jma"] = jma_degree[pair["jma_event_id"]] > 1
        pair["ambiguous_usgs"] = usgs_degree[pair["usgs_event_id"]] > 1

    return {
        "status": "candidates_generated",
        "record_count": total,
        "jma_records_with_valid_time_and_coordinates": len(jma),
        "usgs_records_with_valid_time_and_coordinates": len(usgs),
        "candidate_pair_count": len(candidates),
        "jma_records_with_candidates": len(jma_degree),
        "usgs_records_with_candidates": len(usgs_degree),
        "jma_records_without_candidates": len(jma) - len(jma_degree),
        "usgs_records_without_candidates": len(usgs) - len(usgs_degree),
        "ambiguous_candidate_pair_count": sum(
            1 for pair in candidates if pair["ambiguous_jma"] or pair["ambiguous_usgs"]
        ),
        "thresholds": {
            "max_time_difference_seconds": max_time_difference_seconds,
            "max_epicentral_distance_km": max_distance_km,
        },
        "skipped_rows": skipped,
        "candidates": candidates,
        "automatic_merges_performed": 0,
        "warning": (
            "Candidates are for manual review only. Time and epicentral proximity "
            "do not prove event identity; source rows and identifiers remain separate."
        ),
    }
