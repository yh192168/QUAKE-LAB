"""Retrospective analog search for pre-event earthquake activity windows.

Similarity scores are descriptive feature similarities, not probabilities.
The module reports what was observed after historical analog windows; it does
not predict an individual future earthquake.
"""
from __future__ import annotations

import csv
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

JAPAN_BOUNDS = (20.0, 50.0, 120.0, 155.0)
MAG_BINS = (("M4.0-4.9", 4.0, 5.0), ("M5.0-5.9", 5.0, 6.0), ("M6.0+", 6.0, math.inf))
DEPTH_BINS = (("0-30km", 0.0, 30.0), ("30-70km", 30.0, 70.0), ("70-300km", 70.0, 300.0), ("300km+", 300.0, math.inf))
WEIGHTS = {
    "event_count": 0.15,
    "daily_pattern": 0.15,
    "hour_of_day_pattern_jst": 0.05,
    "centroid": 0.15,
    "spatial_grid_distribution": 0.15,
    "spatial_spread": 0.10,
    "magnitude_distribution": 0.15,
    "depth_distribution": 0.05,
    "magnitude_type_distribution": 0.05,
}


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if result.tzinfo is None:
        return None
    return result.astimezone(timezone.utc)


def _valid_number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _inside_japan(lat: float, lon: float) -> bool:
    south, north, west, east = JAPAN_BOUNDS
    return south <= lat <= north and west <= lon <= east


def _event(
    *,
    event_id: str,
    time: datetime | None,
    latitude: Any,
    longitude: Any,
    depth: Any,
    magnitude: Any,
    magnitude_type: str = "",
) -> dict[str, Any] | None:
    lat, lon, dep, mag = (
        _valid_number(latitude), _valid_number(longitude),
        _valid_number(depth), _valid_number(magnitude),
    )
    if time is None or lat is None or lon is None or mag is None:
        return None
    if not _inside_japan(lat, lon) or mag < 4.0:
        return None
    return {
        "event_id": str(event_id),
        "time": time,
        "latitude": lat,
        "longitude": lon,
        "depth_km": dep,
        "magnitude": mag,
        "magnitude_type": str(magnitude_type or "unknown"),
    }


def _load_geojson(path: Path) -> tuple[list[dict[str, Any]], datetime | None]:
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
        raise ValueError("historical catalog must be a GeoJSON FeatureCollection")
    metadata = payload.get("metadata") or {}
    history_meta = metadata.get("quake_lab_history") or {}
    declared_start = _parse_time(history_meta.get("start_time"))
    events = []
    for feature in payload["features"]:
        if not isinstance(feature, dict):
            continue
        props = feature.get("properties") or {}
        geometry = feature.get("geometry") or {}
        coords = geometry.get("coordinates")
        if not isinstance(coords, list) or len(coords) < 2:
            continue
        raw_ms = props.get("time")
        timestamp = _valid_number(raw_ms)
        event_time = (
            datetime.fromtimestamp(timestamp / 1000.0, tz=timezone.utc)
            if timestamp is not None else None
        )
        item = _event(
            event_id=str(feature.get("id") or ""),
            time=event_time,
            latitude=coords[1],
            longitude=coords[0],
            depth=coords[2] if len(coords) > 2 else None,
            magnitude=props.get("mag"),
            magnitude_type=props.get("magType") or "",
        )
        if item is not None:
            events.append(item)
    return events, declared_start


def _load_current_csv(path: Path) -> list[dict[str, Any]]:
    events = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("source") != "USGS" or row.get("event_type") != "earthquake":
                continue
            item = _event(
                event_id=row.get("event_id", ""),
                time=_parse_time(row.get("time_utc")),
                latitude=row.get("latitude"),
                longitude=row.get("longitude"),
                depth=row.get("depth_km"),
                magnitude=row.get("magnitude"),
                magnitude_type=row.get("magnitude_type", ""),
            )
            if item is not None:
                events.append(item)
    return events


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlat = p2 - p1
    dlon = math.radians(lon2 - lon1)
    value = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
    return 2 * radius * math.asin(min(1.0, math.sqrt(value)))


def _distribution_similarity(left: list[Any], right: list[Any]) -> float:
    """Compare unordered category distributions using total variation distance."""
    if not left and not right:
        return 1.0
    if not left or not right:
        return 0.0
    keys = set(left) | set(right)
    left_total, right_total = len(left), len(right)
    total_variation = 0.5 * sum(
        abs(left.count(key) / left_total - right.count(key) / right_total)
        for key in keys
    )
    return max(0.0, min(1.0, 1.0 - total_variation))


def _aligned_pattern_similarity(left: list[int], right: list[int]) -> float:
    """Compare daily positions, preserving the order of days within each window."""
    if len(left) != len(right):
        raise ValueError("daily patterns must have the same number of bins")
    left_total, right_total = sum(left), sum(right)
    if left_total == 0 and right_total == 0:
        return 1.0
    if left_total == 0 or right_total == 0:
        return 0.0
    distance = 0.5 * sum(
        abs(a / left_total - b / right_total) for a, b in zip(left, right)
    )
    return max(0.0, min(1.0, 1.0 - distance))


def _magnitude_bin(magnitude: float) -> str:
    for name, low, high in MAG_BINS:
        if low <= magnitude < high:
            return name
    return "below_threshold"


def _depth_bin(depth: float | None) -> str:
    if depth is None or depth < 0:
        return "unknown"
    for name, low, high in DEPTH_BINS:
        if low <= depth < high:
            return name
    return "unknown"


def _spatial_cells(events: list[dict[str, Any]]) -> list[str]:
    """Return 1-degree latitude/longitude cells for a coarse spatial signature."""
    return [
        f"{math.floor(item['latitude'])}:{math.floor(item['longitude'])}"
        for item in events
    ]


def _centroid(events: list[dict[str, Any]]) -> tuple[float, float] | None:
    if not events:
        return None
    return (
        sum(item["latitude"] for item in events) / len(events),
        sum(item["longitude"] for item in events) / len(events),
    )


def _spread(events: list[dict[str, Any]]) -> float | None:
    center = _centroid(events)
    if center is None:
        return None
    distances = [
        _haversine_km(center[0], center[1], item["latitude"], item["longitude"])
        for item in events
    ]
    return math.sqrt(sum(value * value for value in distances) / len(distances))


def _hourly_pattern_jst(events: list[dict[str, Any]]) -> list[int]:
    """Count events by local Japan Standard Time hour (0 through 23)."""
    counts = [0] * 24
    japan_time = timezone(timedelta(hours=9))
    for item in events:
        counts[item["time"].astimezone(japan_time).hour] += 1
    return counts


def _daily_pattern(events: list[dict[str, Any]], start: datetime, days: int) -> list[int]:
    counts = [0] * days
    for item in events:
        index = (item["time"] - start).days
        if 0 <= index < days:
            counts[index] += 1
    return counts


def _count_similarity(left: int, right: int) -> float:
    return math.exp(-abs(math.log((left + 0.5) / (right + 0.5))))


def _compare_windows(
    current: list[dict[str, Any]],
    analog: list[dict[str, Any]],
    current_start: datetime,
    analog_start: datetime,
    days: int,
) -> dict[str, float]:
    current_center, analog_center = _centroid(current), _centroid(analog)
    if current_center is None or analog_center is None:
        center_score = 0.0
    else:
        center_distance = _haversine_km(*current_center, *analog_center)
        center_score = math.exp(-center_distance / 500.0)

    current_spread, analog_spread = _spread(current), _spread(analog)
    if current_spread is None or analog_spread is None:
        spread_score = 0.0
    else:
        spread_score = math.exp(-abs(math.log((current_spread + 25.0) / (analog_spread + 25.0))))

    current_mags = [_magnitude_bin(item["magnitude"]) for item in current]
    analog_mags = [_magnitude_bin(item["magnitude"]) for item in analog]
    current_depths = [_depth_bin(item["depth_km"]) for item in current]
    analog_depths = [_depth_bin(item["depth_km"]) for item in analog]
    current_types = [item["magnitude_type"] for item in current]
    analog_types = [item["magnitude_type"] for item in analog]

    component = {
        "event_count": _count_similarity(len(current), len(analog)),
        "daily_pattern": _aligned_pattern_similarity(
            _daily_pattern(current, current_start, days),
            _daily_pattern(analog, analog_start, days),
        ),
        "hour_of_day_pattern_jst": _aligned_pattern_similarity(
            _hourly_pattern_jst(current),
            _hourly_pattern_jst(analog),
        ),
        "centroid": center_score,
        "spatial_grid_distribution": _distribution_similarity(
            _spatial_cells(current), _spatial_cells(analog)
        ),
        "spatial_spread": spread_score,
        "magnitude_distribution": _distribution_similarity(current_mags, analog_mags),
        "depth_distribution": _distribution_similarity(current_depths, analog_depths),
        "magnitude_type_distribution": _distribution_similarity(current_types, analog_types),
    }
    return {key: round(value * 100.0, 3) for key, value in component.items()}


def _quantile(values: list[float], probability: float) -> float | None:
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


def _wilson_interval(successes: int, total: int) -> tuple[float, float]:
    if total == 0:
        return (0.0, 1.0)
    z = 1.96
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * total)) / total) / denominator
    return max(0.0, center - margin), min(1.0, center + margin)


def _public_event(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "event_id": item["event_id"],
        "time_utc": item["time"].isoformat().replace("+00:00", "Z"),
        "magnitude": item["magnitude"],
        "magnitude_type": item["magnitude_type"],
        "latitude": item["latitude"],
        "longitude": item["longitude"],
        "depth_km": item["depth_km"],
    }


def _outcome(
    events: list[dict[str, Any]],
    start: datetime,
    end: datetime,
) -> dict[str, Any]:
    selected = sorted(
        (item for item in events if start <= item["time"] < end),
        key=lambda item: (item["time"], item["event_id"]),
    )
    first = selected[0] if selected else None
    largest = max(selected, key=lambda item: item["magnitude"]) if selected else None
    first_by_magnitude = {}
    for threshold in (4.0, 5.0, 6.0):
        qualifying = next((item for item in selected if item["magnitude"] >= threshold), None)
        first_by_magnitude[f"m{int(threshold)}"] = (
            round((qualifying["time"] - start).total_seconds() / 3600.0, 2)
            if qualifying else None
        )
    duration_days = max(1, math.ceil((end - start).total_seconds() / 86400.0))
    day_counts = [0] * duration_days
    hourly_jst_counts = [0] * 24
    magnitude_counts = {name: 0 for name, _, _ in MAG_BINS}
    spatial_counts: dict[str, int] = {}
    jst = timezone(timedelta(hours=9))
    for item in selected:
        elapsed_hours = (item["time"] - start).total_seconds() / 3600.0
        day_index = min(duration_days - 1, max(0, int(elapsed_hours // 24)))
        day_counts[day_index] += 1
        hourly_jst_counts[item["time"].astimezone(jst).hour] += 1
        magnitude_counts[_magnitude_bin(item["magnitude"])] += 1
        cell = f"{math.floor(item['latitude'])}:{math.floor(item['longitude'])}"
        spatial_counts[cell] = spatial_counts.get(cell, 0) + 1
    return {
        "count_m4_plus": len(selected),
        "count_m5_plus": sum(item["magnitude"] >= 5.0 for item in selected),
        "count_m6_plus": sum(item["magnitude"] >= 6.0 for item in selected),
        "hours_to_first_m4_plus": (
            round((first["time"] - start).total_seconds() / 3600.0, 2) if first else None
        ),
        "hours_to_first_by_magnitude": first_by_magnitude,
        "day_index_counts": day_counts,
        "hourly_jst_counts": hourly_jst_counts,
        "magnitude_bin_counts": magnitude_counts,
        "spatial_cell_counts": spatial_counts,
        "largest_event": _public_event(largest) if largest else None,
        "events": [_public_event(item) for item in selected[:25]],
    }


def _summarize_outcomes(outcomes: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(outcomes)
    m5_successes = sum(item["count_m5_plus"] > 0 for item in outcomes)
    m6_successes = sum(item["count_m6_plus"] > 0 for item in outcomes)
    m4_counts = [float(item["count_m4_plus"]) for item in outcomes]
    m5_counts = [float(item["count_m5_plus"]) for item in outcomes]
    m6_counts = [float(item["count_m6_plus"]) for item in outcomes]
    first_times = [
        float(item["hours_to_first_m4_plus"])
        for item in outcomes if item["hours_to_first_m4_plus"] is not None
    ]
    m5_interval = _wilson_interval(m5_successes, total)
    m6_interval = _wilson_interval(m6_successes, total)
    return {
        "sample_status": "exploratory_only" if total >= 10 else "insufficient_analogs",
        "sample_count": total,
        "windows_with_m5_plus": m5_successes,
        "fraction_with_m5_plus": m5_successes / total if total else None,
        "fraction_with_m5_plus_wilson_95": list(m5_interval) if total else None,
        "windows_with_m6_plus": m6_successes,
        "fraction_with_m6_plus": m6_successes / total if total else None,
        "fraction_with_m6_plus_wilson_95": list(m6_interval) if total else None,
        "median_followup_m4_plus_count": _quantile(m4_counts, 0.5),
        "p10_p90_followup_m4_plus_count": [_quantile(m4_counts, 0.1), _quantile(m4_counts, 0.9)],
        "median_followup_m5_plus_count": _quantile(m5_counts, 0.5),
        "median_followup_m6_plus_count": _quantile(m6_counts, 0.5),
        "median_hours_to_first_followup_m4_plus": _quantile(first_times, 0.5),
    }


def _weighted_quantile(values: list[tuple[float, float]], probability: float) -> float | None:
    usable = [(value, weight) for value, weight in values if weight > 0 and math.isfinite(value)]
    if not usable:
        return None
    usable.sort(key=lambda pair: pair[0])
    total_weight = sum(weight for _, weight in usable)
    target = probability * total_weight
    cumulative = 0.0
    for value, weight in usable:
        cumulative += weight
        if cumulative >= target:
            return value
    return usable[-1][0]


def _build_analog_prediction_view(
    windows: list[dict[str, Any]],
    *,
    similarity_weighted: bool,
    temperature: float = 10.0,
) -> dict[str, Any]:
    """Aggregate historical follow-up outcomes as a separate research input."""
    if not windows:
        return {
            "status": "insufficient_analogs",
            "sample_count": 0,
            "effective_sample_size": 0.0,
        }
    if similarity_weighted:
        maximum = max(item["similarity_score"] for item in windows)
        raw_weights = [
            math.exp((item["similarity_score"] - maximum) / temperature)
            for item in windows
        ]
        weighting = "softmax_similarity"
    else:
        raw_weights = [1.0] * len(windows)
        weighting = "equal_weight_all_historical_windows"
    weight_total = sum(raw_weights)
    weights = [value / weight_total for value in raw_weights]
    effective_n = 1.0 / sum(value * value for value in weights)

    def expected_count(key: str) -> float:
        return sum(
            weight * float(window["afterward"].get(key, 0))
            for weight, window in zip(weights, windows)
        )

    def weighted_probability(predicate) -> float:
        return sum(
            weight for weight, window in zip(weights, windows)
            if predicate(window["afterward"])
        )

    first_m4 = [
        (float(window["afterward"]["hours_to_first_m4_plus"]), weight)
        for weight, window in zip(weights, windows)
        if window["afterward"]["hours_to_first_m4_plus"] is not None
    ]
    first_m5 = [
        (float(window["afterward"]["hours_to_first_by_magnitude"]["m5"]), weight)
        for weight, window in zip(weights, windows)
        if window["afterward"]["hours_to_first_by_magnitude"]["m5"] is not None
    ]
    first_m6 = [
        (float(window["afterward"]["hours_to_first_by_magnitude"]["m6"]), weight)
        for weight, window in zip(weights, windows)
        if window["afterward"]["hours_to_first_by_magnitude"]["m6"] is not None
    ]

    magnitude_counts = {name: 0.0 for name, _, _ in MAG_BINS}
    spatial_counts: dict[str, float] = {}
    day_count_size = max(
        (len(window["afterward"]["day_index_counts"]) for window in windows),
        default=0,
    )
    daily_counts = [0.0] * day_count_size
    hourly_counts = [0.0] * 24
    for weight, window in zip(weights, windows):
        outcome = window["afterward"]
        for name in magnitude_counts:
            magnitude_counts[name] += weight * outcome["magnitude_bin_counts"].get(name, 0)
        for cell, count in outcome["spatial_cell_counts"].items():
            spatial_counts[cell] = spatial_counts.get(cell, 0.0) + weight * count
        for index, count in enumerate(outcome["day_index_counts"]):
            daily_counts[index] += weight * count
        for index, count in enumerate(outcome["hourly_jst_counts"]):
            hourly_counts[index] += weight * count

    total_spatial_mass = sum(spatial_counts.values())
    spatial_distribution = [
        {
            "cell": cell,
            "center_latitude": int(cell.split(":")[0]) + 0.5,
            "center_longitude": int(cell.split(":")[1]) + 0.5,
            "expected_events_per_horizon": round(count, 5),
            "share_of_weighted_followup_events": round(
                count / total_spatial_mass, 5
            ) if total_spatial_mass else 0.0,
        }
        for cell, count in sorted(
            spatial_counts.items(), key=lambda item: (-item[1], item[0])
        )[:20]
    ]
    return {
        "status": "exploratory_only" if len(windows) >= 10 and effective_n >= 5 else "insufficient_analogs",
        "sample_count": len(windows),
        "effective_sample_size": round(effective_n, 3),
        "weighting": weighting,
        "similarity_weight_temperature_points": temperature if similarity_weighted else None,
        "weighted_fraction_of_windows_with_m5_plus": round(
            weighted_probability(lambda outcome: outcome["count_m5_plus"] > 0), 5
        ),
        "weighted_fraction_of_windows_with_m6_plus": round(
            weighted_probability(lambda outcome: outcome["count_m6_plus"] > 0), 5
        ),
        "expected_counts_per_outcome_window": {
            "M4_plus": round(expected_count("count_m4_plus"), 5),
            "M5_plus": round(expected_count("count_m5_plus"), 5),
            "M6_plus": round(expected_count("count_m6_plus"), 5),
        },
        "time_to_first_event_hours": {
            "M4_plus": {
                "weighted_median": _weighted_quantile(first_m4, 0.5),
                "weighted_p10_p90": [_weighted_quantile(first_m4, 0.1), _weighted_quantile(first_m4, 0.9)],
                "windows_with_event": len(first_m4),
            },
            "M5_plus": {
                "weighted_median": _weighted_quantile(first_m5, 0.5),
                "weighted_p10_p90": [_weighted_quantile(first_m5, 0.1), _weighted_quantile(first_m5, 0.9)],
                "windows_with_event": len(first_m5),
            },
            "M6_plus": {
                "weighted_median": _weighted_quantile(first_m6, 0.5),
                "weighted_p10_p90": [_weighted_quantile(first_m6, 0.1), _weighted_quantile(first_m6, 0.9)],
                "windows_with_event": len(first_m6),
            },
        },
        "expected_count_by_day_after_window": [round(value, 5) for value in daily_counts],
        "expected_count_by_jst_hour": [round(value, 5) for value in hourly_counts],
        "expected_counts_by_magnitude_bin": {
            key: round(value, 5) for key, value in magnitude_counts.items()
        },
        "most_common_followup_1deg_cells": spatial_distribution,
        "interpretation": (
            "A similarity-weighted summary of observed historical follow-up sequences. "
            "It is one experimental evidence stream, not an individually located or timed earthquake forecast."
        ),
    }


def sequence_analog_search(
    *,
    history_geojson: Path,
    current_csv: Path,
    issue_time: datetime,
    lookback_days: int = 7,
    outcome_days: int = 7,
    top_k: int = 20,
    stride_days: int | None = None,
) -> dict[str, Any]:
    """Compare the current pre-issue window with non-overlapping historical windows."""
    if issue_time.tzinfo is None:
        raise ValueError("issue_time must be timezone-aware")
    if lookback_days < 1 or outcome_days < 1 or top_k < 1:
        raise ValueError("lookback-days, outcome-days, and top-k must be at least 1")
    stride = stride_days if stride_days is not None else lookback_days + outcome_days
    if stride < lookback_days + outcome_days:
        raise ValueError("stride-days must be at least lookback-days + outcome-days to avoid overlap")

    issue = issue_time.astimezone(timezone.utc)
    current_start = issue - timedelta(days=lookback_days)
    candidate_duration = timedelta(days=lookback_days)
    outcome_duration = timedelta(days=outcome_days)
    history, declared_start = _load_geojson(history_geojson)
    current = [
        item for item in _load_current_csv(current_csv)
        if current_start <= item["time"] < issue
    ]
    if not current:
        raise ValueError("no eligible USGS M4+ events in the current lookback window")
    if declared_start is None:
        if not history:
            raise ValueError("historical catalog has no eligible events and no declared start time")
        history_start = min(item["time"] for item in history).replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        history_start = declared_start

    current.sort(key=lambda item: (item["time"], item["event_id"]))
    history.sort(key=lambda item: (item["time"], item["event_id"]))
    candidates = []
    candidate_start = history_start
    while candidate_start + candidate_duration + outcome_duration <= current_start:
        candidate_end = candidate_start + candidate_duration
        outcome_end = candidate_end + outcome_duration
        analog_events = [
            item for item in history
            if candidate_start <= item["time"] < candidate_end
        ]
        followup = _outcome(history, candidate_end, outcome_end)
        components = _compare_windows(
            current, analog_events, current_start, candidate_start, lookback_days
        )
        score = sum(components[key] * WEIGHTS[key] for key in WEIGHTS)
        center = _centroid(analog_events)
        candidates.append({
            "window_start_utc": candidate_start.isoformat().replace("+00:00", "Z"),
            "window_end_utc": candidate_end.isoformat().replace("+00:00", "Z"),
            "similarity_score": round(score, 3),
            "similarity_components": components,
            "pre_event_record_count": len(analog_events),
            "pre_event_centroid": (
                {"latitude": center[0], "longitude": center[1]} if center else None
            ),
            "pre_event_spatial_spread_km": _spread(analog_events),
            "pre_event_events": [_public_event(item) for item in analog_events[:25]],
            "afterward": followup,
        })
        candidate_start += timedelta(days=stride)

    candidates.sort(
        key=lambda item: (-item["similarity_score"], item["window_start_utc"])
    )
    selected = candidates[:top_k]
    sample_count = len(selected)
    top_summary = _summarize_outcomes([item["afterward"] for item in selected])
    baseline_summary = _summarize_outcomes([item["afterward"] for item in candidates])
    analog_prediction_view = _build_analog_prediction_view(
        selected, similarity_weighted=True
    )
    historical_prediction_baseline = _build_analog_prediction_view(
        candidates, similarity_weighted=False
    )
    analog_prediction_view["difference_vs_all_historical_windows"] = {
        "weighted_fraction_of_windows_with_m5_plus": round(
            analog_prediction_view["weighted_fraction_of_windows_with_m5_plus"]
            - historical_prediction_baseline["weighted_fraction_of_windows_with_m5_plus"], 5
        ),
        "weighted_fraction_of_windows_with_m6_plus": round(
            analog_prediction_view["weighted_fraction_of_windows_with_m6_plus"]
            - historical_prediction_baseline["weighted_fraction_of_windows_with_m6_plus"], 5
        ),
        "expected_m4_plus_count": round(
            analog_prediction_view["expected_counts_per_outcome_window"]["M4_plus"]
            - historical_prediction_baseline["expected_counts_per_outcome_window"]["M4_plus"], 5
        ),
        "expected_m5_plus_count": round(
            analog_prediction_view["expected_counts_per_outcome_window"]["M5_plus"]
            - historical_prediction_baseline["expected_counts_per_outcome_window"]["M5_plus"], 5
        ),
        "expected_m6_plus_count": round(
            analog_prediction_view["expected_counts_per_outcome_window"]["M6_plus"]
            - historical_prediction_baseline["expected_counts_per_outcome_window"]["M6_plus"], 5
        ),
        "interpretation": "difference from the empirical all-window baseline; not a calibrated risk multiplier",
    }
    score_values = [item["similarity_score"] for item in selected]

    return {
        "model": "retrospective_sequence_analog_search",
        "is_exact_earthquake_prediction": False,
        "similarity_score_is_probability": False,
        "issue_time_utc": issue.isoformat().replace("+00:00", "Z"),
        "current_window_start_utc": current_start.isoformat().replace("+00:00", "Z"),
        "current_window_end_utc": issue.isoformat().replace("+00:00", "Z"),
        "lookback_days": lookback_days,
        "outcome_days": outcome_days,
        "current_window": {
            "usgs_m4_plus_count": len(current),
            "magnitude_bins": {
                name: sum(low <= item["magnitude"] < high for item in current)
                for name, low, high in MAG_BINS
            },
            "centroid": {
                "latitude": _centroid(current)[0],
                "longitude": _centroid(current)[1],
            },
            "spatial_spread_km": _spread(current),
            "spatial_cells": _spatial_cells(current),
            "hourly_jst_counts": _hourly_pattern_jst(current),
            "events": [_public_event(item) for item in current],
        },
        "historical_catalog": {
            "path": str(history_geojson),
            "eligible_m4_plus_events": len(history),
            "declared_start_time_utc": history_start.isoformat().replace("+00:00", "Z"),
            "candidate_window_count": len(candidates),
            "stride_days": stride,
            "source_scope": "USGS Japan rectangle, reported magnitude M4.0+",
        },
        "weights": WEIGHTS,
        "selected_analog_count": sample_count,
        "selected_similarity_score_range": [
            min(score_values) if score_values else None,
            max(score_values) if score_values else None,
        ],
        "summary_of_afterward": top_summary,
        "all_historical_windows_baseline": baseline_summary,
        "analog_prediction_view": analog_prediction_view,
        "all_historical_windows_prediction_baseline": historical_prediction_baseline,

        "baseline_comparison": {
            "top_analogs_minus_all_windows_m5_plus_fraction": (
                top_summary["fraction_with_m5_plus"] - baseline_summary["fraction_with_m5_plus"]
                if top_summary["fraction_with_m5_plus"] is not None
                and baseline_summary["fraction_with_m5_plus"] is not None else None
            ),
            "top_analogs_minus_all_windows_m6_plus_fraction": (
                top_summary["fraction_with_m6_plus"] - baseline_summary["fraction_with_m6_plus"]
                if top_summary["fraction_with_m6_plus"] is not None
                and baseline_summary["fraction_with_m6_plus"] is not None else None
            ),
            "interpretation": "descriptive comparison only; the selected top-k sample is not a calibrated forecast",
        },
        "top_analogs": selected,
        "warnings": [
            "Similarity is a hand-weighted description of past event-window features, not a probability or validated predictive score.",
            "The listed afterward events are historical observations from comparable windows, not predicted future epicenters or times.",
            "The catalog is USGS-only; reporting thresholds and magnitude types vary over time and may be incomplete.",
            "Analog outcomes do not establish causation or that the current sequence will repeat them.",
            "This report is not an official warning and must not guide safety, evacuation, or travel decisions.",
        ],
    }
