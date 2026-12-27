"""Retrospective screening for changes in earthquake-catalog event rates.

The scan compares two disjoint observation windows with an exact conditional
Poisson-rate test, then applies Benjamini-Yekutieli correction across every
tested region/depth/magnitude stratum. It is descriptive research, not an
earthquake forecast or an operational anomaly-warning system.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

JAPAN_BOUNDS = {
    "min_latitude": 20.0,
    "max_latitude": 50.0,
    "min_longitude": 120.0,
    "max_longitude": 155.0,
}
DEPTH_BANDS = (
    ("shallow_0_70_km", 0.0, 70.0),
    ("intermediate_70_300_km", 70.0, 300.0),
    ("deep_300_plus_km", 300.0, 700.0),
)


def load_geojson_feature_collection(path: Path) -> dict[str, Any]:
    """Read one USGS GeoJSON FeatureCollection."""
    if not path.is_file():
        raise FileNotFoundError(f"GeoJSON catalog does not exist: {path}")
    try:
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read GeoJSON catalog {path}: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection":
        raise ValueError(f"{path} is not a GeoJSON FeatureCollection")
    if not isinstance(payload.get("features"), list):
        raise ValueError(f"{path} has no valid features array")
    return payload


def _haversine_km(
    latitude_a: float,
    longitude_a: float,
    latitude_b: float,
    longitude_b: float,
) -> float:
    """Calculate great-circle distance between two coordinates in kilometres."""
    earth_radius_km = 6371.0088
    lat_a = math.radians(latitude_a)
    lat_b = math.radians(latitude_b)
    delta_lat = math.radians(latitude_b - latitude_a)
    delta_lon = math.radians(longitude_b - longitude_a)
    hav = (
        math.sin(delta_lat / 2.0) ** 2
        + math.cos(lat_a) * math.cos(lat_b) * math.sin(delta_lon / 2.0) ** 2
    )
    return 2.0 * earth_radius_km * math.asin(math.sqrt(min(1.0, hav)))


def _numeric_summary(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"count": 0, "mean": None, "median": None, "maximum": None}
    ordered = sorted(values)
    middle = len(ordered) // 2
    median = (
        ordered[middle]
        if len(ordered) % 2
        else (ordered[middle - 1] + ordered[middle]) / 2.0
    )
    return {
        "count": len(ordered),
        "mean": sum(ordered) / len(ordered),
        "median": median,
        "maximum": ordered[-1],
    }


def audit_overlapping_snapshot_features(
    historical_features: dict[str, dict[str, Any]],
    recent_features: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Describe field differences between overlapping catalog snapshots.

    These are snapshot disagreements only. Without source-side publication
    timestamps, they cannot be labelled or dated as confirmed revisions.
    """
    overlap = sorted(historical_features.keys() & recent_features.keys())
    magnitude_deltas: list[float] = []
    depth_deltas: list[float] = []
    epicenter_shifts_km: list[float] = []
    magnitude_changed = 0
    magnitude_ge_0_1 = 0
    magnitude_ge_0_5 = 0
    magnitude_ge_1_0 = 0
    magnitude_type_changed = 0
    depth_changed = 0
    epicenter_changed = 0
    status_changed = 0
    origin_time_changed = 0
    any_feature_changed = 0
    uncomparable_magnitude = 0
    uncomparable_depth = 0
    uncomparable_epicenter = 0
    magnitude_band_changed = 0
    property_field_differences: Counter[str] = Counter()
    top_level_field_differences: Counter[str] = Counter()
    property_difference_events = 0
    top_level_difference_events = 0
    geometry_difference_events = 0
    events_with_only_other_field_differences = 0
    tracked_difference_fields = {"mag", "magType", "depth", "time", "status"}

    for event_id in overlap:
        historical = historical_features[event_id]
        recent = recent_features[event_id]
        feature_changed = historical != recent
        if feature_changed:
            any_feature_changed += 1

        historical_properties = historical.get("properties")
        recent_properties = recent.get("properties")
        historical_properties = historical_properties if isinstance(historical_properties, dict) else {}
        recent_properties = recent_properties if isinstance(recent_properties, dict) else {}

        missing = object()
        changed_property_names = [
            key
            for key in set(historical_properties) | set(recent_properties)
            if historical_properties.get(key, missing) != recent_properties.get(key, missing)
        ]
        if changed_property_names:
            property_difference_events += 1
            for key in changed_property_names:
                property_field_differences[str(key)] += 1

        top_level_keys = (
            set(historical)
            | set(recent)
        ) - {"properties", "geometry"}
        changed_top_level_names = [
            key
            for key in top_level_keys
            if historical.get(key, missing) != recent.get(key, missing)
        ]
        if changed_top_level_names:
            top_level_difference_events += 1
            for key in changed_top_level_names:
                top_level_field_differences[str(key)] += 1

        geometry_changed = historical.get("geometry") != recent.get("geometry")
        geometry_difference_events += geometry_changed

        historical_magnitude = _finite_number(historical_properties.get("mag"))
        recent_magnitude = _finite_number(recent_properties.get("mag"))
        if historical_magnitude is None or recent_magnitude is None:
            uncomparable_magnitude += 1
        else:
            delta = recent_magnitude - historical_magnitude
            magnitude_deltas.append(delta)
            if abs(delta) > 1e-9:
                magnitude_changed += 1
                if _magnitude_band(historical_magnitude) != _magnitude_band(recent_magnitude):
                    magnitude_band_changed += 1
            magnitude_ge_0_1 += abs(delta) >= 0.1
            magnitude_ge_0_5 += abs(delta) >= 0.5
            magnitude_ge_1_0 += abs(delta) >= 1.0

        historical_mag_type = str(historical_properties.get("magType") or "").strip().lower()
        recent_mag_type = str(recent_properties.get("magType") or "").strip().lower()
        if historical_mag_type != recent_mag_type:
            magnitude_type_changed += 1

        historical_status = str(historical_properties.get("status") or "").strip().lower()
        recent_status = str(recent_properties.get("status") or "").strip().lower()
        if historical_status != recent_status:
            status_changed += 1

        historical_time = _finite_number(historical_properties.get("time"))
        recent_time = _finite_number(recent_properties.get("time"))
        if (
            historical_time is not None
            and recent_time is not None
            and abs(recent_time - historical_time) > 1e-6
        ):
            origin_time_changed += 1

        historical_geometry = historical.get("geometry")
        recent_geometry = recent.get("geometry")
        historical_coordinates = (
            historical_geometry.get("coordinates")
            if isinstance(historical_geometry, dict)
            else None
        )
        recent_coordinates = (
            recent_geometry.get("coordinates")
            if isinstance(recent_geometry, dict)
            else None
        )

        if (
            not isinstance(historical_coordinates, list)
            or not isinstance(recent_coordinates, list)
            or len(historical_coordinates) < 2
            or len(recent_coordinates) < 2
        ):
            uncomparable_epicenter += 1
        else:
            hist_lon = _finite_number(historical_coordinates[0])
            hist_lat = _finite_number(historical_coordinates[1])
            recent_lon = _finite_number(recent_coordinates[0])
            recent_lat = _finite_number(recent_coordinates[1])
            if None in (hist_lon, hist_lat, recent_lon, recent_lat):
                uncomparable_epicenter += 1
            else:
                shift = _haversine_km(hist_lat, hist_lon, recent_lat, recent_lon)
                epicenter_shifts_km.append(shift)
                epicenter_changed += shift > 0.001

        hist_depth = (
            _finite_number(historical_coordinates[2])
            if isinstance(historical_coordinates, list) and len(historical_coordinates) >= 3
            else None
        )
        recent_depth = (
            _finite_number(recent_coordinates[2])
            if isinstance(recent_coordinates, list) and len(recent_coordinates) >= 3
            else None
        )
        tracked_field_changed = (
            magnitude_changed > 0
            or magnitude_type_changed > 0
            or depth_changed > 0
            or epicenter_changed > 0
            or status_changed > 0
            or origin_time_changed > 0
        )
        if feature_changed and not changed_property_names and not changed_top_level_names and not geometry_changed:
            events_with_only_other_field_differences += 1
        if hist_depth is None or recent_depth is None:
            uncomparable_depth += 1
        else:
            depth_delta = recent_depth - hist_depth
            depth_deltas.append(depth_delta)
            depth_changed += abs(depth_delta) > 0.001

    return {
        "comparison_basis": "historical-file feature versus rolling-recent-response feature for the same USGS event ID",
        "not_a_revision_timeline": True,
        "overlapping_event_ids_compared": len(overlap),
        "events_with_any_feature_difference": any_feature_changed,
        "property_difference_event_count": property_difference_events,
        "property_field_difference_counts": dict(sorted(property_field_differences.items())),
        "top_level_difference_event_count": top_level_difference_events,
        "top_level_field_difference_counts": dict(sorted(top_level_field_differences.items())),
        "geometry_difference_event_count": geometry_difference_events,
        "unclassified_difference_event_count": (
            events_with_only_other_field_differences
        ),
        "magnitude": {
            "comparable_event_count": len(magnitude_deltas),
            "changed_event_count": magnitude_changed,
            "changed_by_at_least_0_1": magnitude_ge_0_1,
            "changed_by_at_least_0_5": magnitude_ge_0_5,
            "changed_by_at_least_1_0": magnitude_ge_1_0,
            "crossed_magnitude_band_boundary": magnitude_band_changed,
            "uncomparable_event_count": uncomparable_magnitude,
            "signed_delta_recent_minus_historical": _numeric_summary(magnitude_deltas),
            "absolute_delta": _numeric_summary([abs(value) for value in magnitude_deltas]),
        },
        "magnitude_type_changed_event_count": magnitude_type_changed,
        "depth": {
            "changed_event_count": depth_changed,
            "uncomparable_event_count": uncomparable_depth,
            "signed_delta_recent_minus_historical_km": _numeric_summary(depth_deltas),
            "absolute_delta_km": _numeric_summary([abs(value) for value in depth_deltas]),
        },
        "epicenter": {
            "changed_event_count": epicenter_changed,
            "uncomparable_event_count": uncomparable_epicenter,
            "shift_distance_km": _numeric_summary(epicenter_shifts_km),
        },
        "status_changed_event_count": status_changed,
        "origin_time_changed_event_count": origin_time_changed,
        "limitations": [
            "The two files may have been retrieved at different times and with different query parameters; a difference is not proof of a source revision after the historical file was retrieved.",
            "No exact source publication or feature-version publication time is inferred from these comparisons.",
            "Small numerical changes may reflect source precision or representation changes rather than a materially different event solution.",
        ],
    }


def merge_usgs_catalogs(
    historical: dict[str, Any],
    recent: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Merge historical and recent USGS catalogs; recent versions take precedence."""
    sources = (
        ("historical", historical.get("features", [])),
        ("recent", recent.get("features", [])),
    )
    by_id: dict[str, dict[str, Any]] = {}
    source_by_id: dict[str, dict[str, dict[str, Any]]] = {
        "historical": {},
        "recent": {},
    }
    seen_history: set[str] = set()
    seen_recent: set[str] = set()
    duplicate_ids = 0
    missing_ids = 0
    recent_overrides: set[str] = set()

    for source_name, features in sources:
        for feature in features:
            if not isinstance(feature, dict):
                missing_ids += 1
                continue
            raw_id = feature.get("id")
            if raw_id in (None, ""):
                missing_ids += 1
                continue
            event_id = str(raw_id)
            seen = seen_history if source_name == "historical" else seen_recent
            if event_id in seen:
                duplicate_ids += 1
            seen.add(event_id)
            source_by_id[source_name][event_id] = feature
            if source_name == "recent" and event_id in seen_history:
                recent_overrides.add(event_id)
            by_id[event_id] = feature

    snapshot_difference_audit = audit_overlapping_snapshot_features(
        source_by_id["historical"],
        source_by_id["recent"],
    )
    merged = [by_id[event_id] for event_id in sorted(by_id)]
    return merged, {
        "historical_feature_count": len(sources[0][1]),
        "recent_feature_count": len(sources[1][1]),
        "historical_unique_event_count": len(seen_history),
        "recent_unique_event_count": len(seen_recent),
        "overlapping_event_ids": len(seen_history & seen_recent),
        "recent_versions_preferred": len(recent_overrides),
        "duplicate_ids_within_source": duplicate_ids,
        "features_missing_event_id": missing_ids,
        "merged_unique_event_count": len(merged),
        "snapshot_difference_audit": snapshot_difference_audit,
    }


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _event_time(value: Any) -> datetime | None:
    milliseconds = _finite_number(value)
    if milliseconds is None:
        return None
    try:
        return datetime.fromtimestamp(milliseconds / 1000.0, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _depth_band(depth_km: float | None) -> str | None:
    if depth_km is None or not 0.0 <= depth_km <= 700.0:
        return None
    for name, lower, upper in DEPTH_BANDS:
        if lower <= depth_km < upper or (name == "deep_300_plus_km" and depth_km == upper):
            return name
    return None


def _magnitude_band(magnitude: float) -> str:
    """Return one fixed-width descriptive magnitude band."""
    if magnitude < 4.5:
        return "M4.0-4.4"
    if magnitude < 5.0:
        return "M4.5-4.9"
    if magnitude < 5.5:
        return "M5.0-5.4"
    if magnitude < 6.0:
        return "M5.5-5.9"
    return "M6.0+"


def _cell_id(latitude: float, longitude: float, grid_degrees: float) -> str:
    """Return a stable grid cell ID inside the fixed Japan query rectangle."""
    lat_min = JAPAN_BOUNDS["min_latitude"]
    lat_max = JAPAN_BOUNDS["max_latitude"]
    lon_min = JAPAN_BOUNDS["min_longitude"]
    lon_max = JAPAN_BOUNDS["max_longitude"]

    lat_index = min(
        int(math.floor((latitude - lat_min) / grid_degrees)),
        int(math.ceil((lat_max - lat_min) / grid_degrees)) - 1,
    )
    lon_index = min(
        int(math.floor((longitude - lon_min) / grid_degrees)),
        int(math.ceil((lon_max - lon_min) / grid_degrees)) - 1,
    )
    lat_lower = lat_min + lat_index * grid_degrees
    lon_lower = lon_min + lon_index * grid_degrees
    lat_upper = min(lat_lower + grid_degrees, lat_max)
    lon_upper = min(lon_lower + grid_degrees, lon_max)
    return (
        f"cell_{lat_lower:.2f}_{lat_upper:.2f}N_"
        f"{lon_lower:.2f}_{lon_upper:.2f}E"
    )


def _log_binomial_pmf(value: int, trials: int, probability: float) -> float:
    return (
        math.lgamma(trials + 1)
        - math.lgamma(value + 1)
        - math.lgamma(trials - value + 1)
        + value * math.log(probability)
        + (trials - value) * math.log1p(-probability)
    )


def _exp_probability(log_probability: float) -> float:
    if log_probability < -745.0:
        return 0.0
    return math.exp(log_probability)


def _binomial_lower_tail(value: int, trials: int, probability: float) -> float:
    """Compute P[X <= value], summing from the low-probability tail."""
    if value < 0:
        return 0.0
    if value >= trials:
        return 1.0
    if value >= trials * probability:
        return max(
            0.0,
            1.0 - _binomial_upper_tail(value + 1, trials, probability),
        )

    term = _exp_probability(_log_binomial_pmf(value, trials, probability))
    total = term
    current = value
    while current > 0 and term > 0.0:
        term *= (
            current
            / (trials - current + 1)
            * ((1.0 - probability) / probability)
        )
        total += term
        current -= 1
        if term <= total * 1e-15:
            break
    return min(1.0, total)


def _binomial_upper_tail(value: int, trials: int, probability: float) -> float:
    """Compute P[X >= value], summing from the high-probability tail."""
    if value <= 0:
        return 1.0
    if value > trials:
        return 0.0
    if value <= trials * probability:
        return max(
            0.0,
            1.0 - _binomial_lower_tail(value - 1, trials, probability),
        )

    term = _exp_probability(_log_binomial_pmf(value, trials, probability))
    total = term
    current = value
    while current < trials and term > 0.0:
        term *= (
            (trials - current)
            / (current + 1)
            * (probability / (1.0 - probability))
        )
        total += term
        current += 1
        if term <= total * 1e-15:
            break
    return min(1.0, total)


def binomial_two_sided_pvalue(
    observed: int,
    trials: int,
    probability: float,
) -> float:
    """Exact doubled-tail two-sided binomial p-value.

    For two independent Poisson counts under equal event rates, conditioning on
    their sum gives a binomial distribution with p equal to the recent-window
    exposure fraction.
    """
    if isinstance(observed, bool) or not isinstance(observed, int):
        raise ValueError("observed must be an integer")
    if isinstance(trials, bool) or not isinstance(trials, int):
        raise ValueError("trials must be an integer")
    if trials < 0 or not 0 <= observed <= trials:
        raise ValueError("require trials >= 0 and 0 <= observed <= trials")
    if (
        isinstance(probability, bool)
        or not isinstance(probability, (int, float))
        or not math.isfinite(probability)
        or not 0.0 < probability < 1.0
    ):
        raise ValueError("probability must be finite and strictly between 0 and 1")
    if trials == 0:
        return 1.0
    lower = _binomial_lower_tail(observed, trials, probability)
    upper = _binomial_upper_tail(observed, trials, probability)
    return min(1.0, 2.0 * min(lower, upper))


def benjamini_yekutieli_adjust(p_values: list[float]) -> list[float]:
    """Adjust p-values with Benjamini-Yekutieli for arbitrary test dependence."""
    if not p_values:
        return []
    if any(not math.isfinite(p) or not 0.0 <= p <= 1.0 for p in p_values):
        raise ValueError("all p-values must be finite and between 0 and 1")

    count = len(p_values)
    harmonic = sum(1.0 / rank for rank in range(1, count + 1))
    ordered = sorted(enumerate(p_values), key=lambda item: (item[1], item[0]))
    adjusted = [1.0] * count
    running = 1.0
    for index in range(count - 1, -1, -1):
        original_index, p_value = ordered[index]
        rank = index + 1
        candidate = p_value * count * harmonic / rank
        running = min(running, candidate, 1.0)
        adjusted[original_index] = running
    return adjusted


def _daily_count_dispersion(
    daily_counts: Counter[tuple[str, str, float, str, int]],
    *,
    scope_id: str,
    depth_band: str,
    magnitude_threshold: float,
    window: str,
    window_days: int,
) -> dict[str, Any]:
    """Describe clustering over equal 24-hour elapsed-time bins.

    The Fano factor is sample variance divided by the mean daily count. Values
    above one indicate overdispersion relative to a homogeneous Poisson count
    process, but this is descriptive and is not a hypothesis test.
    """
    values = [
        daily_counts[(scope_id, depth_band, magnitude_threshold, window, day_index)]
        for day_index in range(window_days)
    ]
    total = sum(values)
    mean = total / window_days
    if mean > 0.0 and window_days > 1:
        sample_variance = sum((value - mean) ** 2 for value in values) / (window_days - 1)
        fano_factor: float | None = sample_variance / mean
    else:
        fano_factor = None
    return {
        "active_24h_bins": sum(value > 0 for value in values),
        "active_24h_bin_fraction": sum(value > 0 for value in values) / window_days,
        "maximum_events_in_24h_bin": max(values, default=0),
        "fano_factor": fano_factor,
    }


def _percentile(sorted_values: list[float], probability: float) -> float:
    if not sorted_values:
        raise ValueError("cannot calculate a percentile of an empty sample")
    position = (len(sorted_values) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sorted_values[lower]
    fraction = position - lower
    return (
        sorted_values[lower] * (1.0 - fraction)
        + sorted_values[upper] * fraction
    )


def _moving_block_resampled_total(
    daily_counts: list[int],
    *,
    block_days: int,
    generator: random.Random,
) -> int:
    """Resample contiguous day-count blocks to the original window length."""
    if not daily_counts:
        return 0
    block_length = min(block_days, len(daily_counts))
    total = 0
    produced = 0
    while produced < len(daily_counts):
        start = generator.randrange(0, len(daily_counts) - block_length + 1)
        take = min(block_length, len(daily_counts) - produced)
        total += sum(daily_counts[start : start + take])
        produced += take
    return total


def _moving_block_rate_difference_interval(
    baseline_daily_counts: list[int],
    recent_daily_counts: list[int],
    *,
    baseline_days: int,
    recent_days: int,
    replicates: int,
    block_days: int,
    seed: int,
) -> list[float]:
    """Percentile interval for recent-minus-baseline rate using moving blocks."""
    generator = random.Random(seed)
    differences: list[float] = []
    for _ in range(replicates):
        baseline_total = _moving_block_resampled_total(
            baseline_daily_counts,
            block_days=block_days,
            generator=generator,
        )
        recent_total = _moving_block_resampled_total(
            recent_daily_counts,
            block_days=block_days,
            generator=generator,
        )
        differences.append(
            recent_total / recent_days - baseline_total / baseline_days
        )
    differences.sort()
    return [
        _percentile(differences, 0.025),
        _percentile(differences, 0.975),
    ]


def scan_activity_rates(
    features: list[dict[str, Any]],
    *,
    as_of: datetime,
    recent_days: int = 30,
    baseline_days: int = 365,
    minimum_magnitude: float = 4.0,
    grid_degrees: float = 2.0,
    minimum_baseline_events: int = 5,
    fdr_level: float = 0.05,
    bootstrap_replicates: int = 500,
    bootstrap_block_days: int = 7,
    bootstrap_seed: int = 192,
) -> dict[str, Any]:
    """Compare recent and baseline event rates in regional/depth/magnitude strata."""
    if as_of.tzinfo is None:
        raise ValueError("as_of must be timezone-aware")
    if isinstance(recent_days, bool) or not isinstance(recent_days, int) or recent_days < 1:
        raise ValueError("recent_days must be an integer >= 1")
    if isinstance(baseline_days, bool) or not isinstance(baseline_days, int) or baseline_days < 1:
        raise ValueError("baseline_days must be an integer >= 1")
    if (
        isinstance(minimum_magnitude, bool)
        or not isinstance(minimum_magnitude, (int, float))
        or not math.isfinite(minimum_magnitude)
        or not 4.0 <= minimum_magnitude <= 9.9
    ):
        raise ValueError("minimum_magnitude must be between 4.0 and 9.9 to match the historical catalog floor")
    if (
        isinstance(grid_degrees, bool)
        or not isinstance(grid_degrees, (int, float))
        or not math.isfinite(grid_degrees)
        or not 0.5 <= grid_degrees <= 10.0
    ):
        raise ValueError("grid_degrees must be between 0.5 and 10.0")
    if (
        isinstance(minimum_baseline_events, bool)
        or not isinstance(minimum_baseline_events, int)
        or minimum_baseline_events < 1
    ):
        raise ValueError("minimum_baseline_events must be an integer >= 1")
    if (
        isinstance(fdr_level, bool)
        or not isinstance(fdr_level, (int, float))
        or not math.isfinite(fdr_level)
        or not 0.0 < fdr_level < 1.0
    ):
        raise ValueError("fdr_level must be strictly between 0 and 1")
    if (
        isinstance(bootstrap_replicates, bool)
        or not isinstance(bootstrap_replicates, int)
        or not 100 <= bootstrap_replicates <= 10000
    ):
        raise ValueError("bootstrap_replicates must be an integer between 100 and 10000")
    if (
        isinstance(bootstrap_block_days, bool)
        or not isinstance(bootstrap_block_days, int)
        or bootstrap_block_days < 1
    ):
        raise ValueError("bootstrap_block_days must be an integer >= 1")
    if (
        isinstance(bootstrap_seed, bool)
        or not isinstance(bootstrap_seed, int)
        or bootstrap_seed < 0
    ):
        raise ValueError("bootstrap_seed must be a non-negative integer")

    cutoff = as_of.astimezone(timezone.utc)
    recent_start = cutoff - timedelta(days=recent_days)
    baseline_start = recent_start - timedelta(days=baseline_days)
    thresholds = sorted({minimum_magnitude, 5.0, 6.0})
    thresholds = [threshold for threshold in thresholds if threshold >= minimum_magnitude]

    counters: Counter[str] = Counter()
    counts: Counter[tuple[str, str, float, str]] = Counter()
    daily_counts: Counter[tuple[str, str, float, str, int]] = Counter()
    magnitude_type_counts: Counter[tuple[str, str]] = Counter()
    magnitude_band_counts: Counter[tuple[str, str]] = Counter()
    group_metadata: dict[tuple[str, str], dict[str, str]] = {}

    for feature in features:
        counters["input_feature_count"] += 1
        if not isinstance(feature, dict) or not feature.get("id"):
            counters["excluded_missing_event_id"] += 1
            continue
        properties = feature.get("properties")
        if not isinstance(properties, dict):
            counters["excluded_invalid_properties"] += 1
            continue
        event_type = properties.get("type")
        if event_type not in (None, "", "earthquake"):
            counters["excluded_non_earthquake_event_type"] += 1
            continue

        origin_time = _event_time(properties.get("time"))
        if origin_time is None:
            counters["excluded_invalid_origin_time"] += 1
            continue
        if origin_time < baseline_start or origin_time >= cutoff:
            counters["excluded_outside_time_windows"] += 1
            continue

        magnitude = _finite_number(properties.get("mag"))
        if magnitude is None:
            counters["excluded_invalid_magnitude"] += 1
            continue
        if magnitude < minimum_magnitude:
            counters["excluded_below_minimum_magnitude"] += 1
            continue

        geometry = feature.get("geometry")
        coordinates = geometry.get("coordinates") if isinstance(geometry, dict) else None
        if not isinstance(coordinates, list) or len(coordinates) < 2:
            counters["excluded_invalid_coordinates"] += 1
            continue
        longitude = _finite_number(coordinates[0])
        latitude = _finite_number(coordinates[1])
        if longitude is None or latitude is None:
            counters["excluded_invalid_coordinates"] += 1
            continue
        if not (
            JAPAN_BOUNDS["min_latitude"] <= latitude <= JAPAN_BOUNDS["max_latitude"]
            and JAPAN_BOUNDS["min_longitude"] <= longitude <= JAPAN_BOUNDS["max_longitude"]
        ):
            counters["excluded_outside_japan_rectangle"] += 1
            continue

        depth = _finite_number(coordinates[2]) if len(coordinates) >= 3 else None
        depth_name = _depth_band(depth)
        if depth_name is None:
            counters["events_with_unknown_or_outlier_depth"] += 1

        window = "recent" if origin_time >= recent_start else "baseline"
        window_start = recent_start if window == "recent" else baseline_start
        window_day_index = int((origin_time - window_start).total_seconds() // 86400)
        counters[f"{window}_events"] += 1
        counters["eligible_events"] += 1
        raw_magnitude_type = properties.get("magType")
        magnitude_type = (
            str(raw_magnitude_type).strip().lower()
            if raw_magnitude_type not in (None, "")
            else "unknown"
        )
        if not magnitude_type:
            magnitude_type = "unknown"
        magnitude_type_counts[(window, magnitude_type)] += 1
        magnitude_band_counts[(window, _magnitude_band(magnitude))] += 1

        cell = _cell_id(latitude, longitude, grid_degrees)
        scopes = [
            ("japan_rectangle", "region", "Japan query rectangle"),
            (cell, "grid_cell", cell),
        ]
        for scope_id, scope_type, scope_label in scopes:
            depth_names = ["all_depths"]
            if depth_name is not None:
                depth_names.append(depth_name)
            for depth_label in depth_names:
                group_key = (scope_id, depth_label)
                group_metadata[group_key] = {
                    "scope_id": scope_id,
                    "scope_type": scope_type,
                    "scope_label": scope_label,
                    "depth_band": depth_label,
                }
                for threshold in thresholds:
                    if magnitude >= threshold:
                        counts[(scope_id, depth_label, threshold, window)] += 1
                        daily_counts[
                            (
                                scope_id,
                                depth_label,
                                threshold,
                                window,
                                window_day_index,
                            )
                        ] += 1

    candidates: list[dict[str, Any]] = []
    excluded_low_baseline = 0
    for (scope_id, depth_label), metadata in sorted(group_metadata.items()):
        for threshold in thresholds:
            baseline_count = counts[(scope_id, depth_label, threshold, "baseline")]
            recent_count = counts[(scope_id, depth_label, threshold, "recent")]
            if baseline_count < minimum_baseline_events:
                excluded_low_baseline += 1
                continue

            total_count = baseline_count + recent_count
            exposure_probability = recent_days / (baseline_days + recent_days)
            p_value = binomial_two_sided_pvalue(
                recent_count,
                total_count,
                exposure_probability,
            )
            baseline_rate = baseline_count / baseline_days
            recent_rate = recent_count / recent_days
            if baseline_rate > 0.0:
                rate_ratio: float | None = recent_rate / baseline_rate
            else:
                rate_ratio = None
            direction = (
                "increase" if recent_rate > baseline_rate
                else "decrease" if recent_rate < baseline_rate
                else "unchanged"
            )
            baseline_dispersion = _daily_count_dispersion(
                daily_counts,
                scope_id=scope_id,
                depth_band=depth_label,
                magnitude_threshold=threshold,
                window="baseline",
                window_days=baseline_days,
            )
            recent_dispersion = _daily_count_dispersion(
                daily_counts,
                scope_id=scope_id,
                depth_band=depth_label,
                magnitude_threshold=threshold,
                window="recent",
                window_days=recent_days,
            )
            baseline_daily_values = [
                daily_counts[(scope_id, depth_label, threshold, "baseline", day_index)]
                for day_index in range(baseline_days)
            ]
            recent_daily_values = [
                daily_counts[(scope_id, depth_label, threshold, "recent", day_index)]
                for day_index in range(recent_days)
            ]
            stratum_seed_text = (
                f"{bootstrap_seed}:{scope_id}:{depth_label}:{threshold:.1f}"
            ).encode("utf-8")
            stratum_seed = int.from_bytes(
                hashlib.sha256(stratum_seed_text).digest()[:8],
                "big",
            )
            rate_difference_ci = _moving_block_rate_difference_interval(
                baseline_daily_values,
                recent_daily_values,
                baseline_days=baseline_days,
                recent_days=recent_days,
                replicates=bootstrap_replicates,
                block_days=bootstrap_block_days,
                seed=stratum_seed,
            )
            candidates.append({
                **metadata,
                "magnitude_threshold": threshold,
                "magnitude_label": f"M>={threshold:.1f}",
                "baseline_count": baseline_count,
                "recent_count": recent_count,
                "baseline_rate_per_day": baseline_rate,
                "recent_rate_per_day": recent_rate,
                "rate_ratio_recent_vs_baseline": rate_ratio,
                "rate_difference_recent_minus_baseline_per_day": (
                    recent_rate - baseline_rate
                ),
                "moving_block_bootstrap_rate_difference_ci_95_per_day": (
                    rate_difference_ci
                ),
                "direction": direction,
                "baseline_24h_dispersion": baseline_dispersion,
                "recent_24h_dispersion": recent_dispersion,
                "raw_p_value": p_value,
                "fdr_q_value": None,
                "significant_after_fdr": False,
            })

    q_values = benjamini_yekutieli_adjust(
        [item["raw_p_value"] for item in candidates]
    )
    for item, q_value in zip(candidates, q_values):
        item["fdr_q_value"] = q_value
        item["significant_after_fdr"] = q_value <= fdr_level

    candidates.sort(
        key=lambda item: (
            item["fdr_q_value"],
            item["raw_p_value"],
            item["scope_type"],
            item["scope_id"],
            item["depth_band"],
            item["magnitude_threshold"],
        )
    )
    significant = [item for item in candidates if item["significant_after_fdr"]]
    increased = [item for item in significant if item["direction"] == "increase"]
    decreased = [item for item in significant if item["direction"] == "decrease"]

    magnitude_type_counts_by_window = {
        window: {
            magnitude_type: magnitude_type_counts[(window, magnitude_type)]
            for magnitude_type in sorted({
                kind for seen_window, kind in magnitude_type_counts
                if seen_window == window
            })
        }
        for window in ("baseline", "recent")
    }
    magnitude_type_fractions_by_window = {}
    for window in ("baseline", "recent"):
        window_total = counters[f"{window}_events"]
        magnitude_type_fractions_by_window[window] = {
            kind: count / window_total
            for kind, count in magnitude_type_counts_by_window[window].items()
        }
    if counters["baseline_events"] and counters["recent_events"]:
        magnitude_types = sorted({kind for _, kind in magnitude_type_counts})
        magnitude_type_total_variation_distance: float | None = 0.5 * sum(
            abs(
                magnitude_type_fractions_by_window["baseline"].get(kind, 0.0)
                - magnitude_type_fractions_by_window["recent"].get(kind, 0.0)
            )
            for kind in magnitude_types
        )
    else:
        magnitude_type_total_variation_distance = None

    magnitude_bands = [
        "M4.0-4.4",
        "M4.5-4.9",
        "M5.0-5.4",
        "M5.5-5.9",
        "M6.0+",
    ]
    magnitude_band_counts_by_window = {
        window: {
            band: magnitude_band_counts[(window, band)]
            for band in magnitude_bands
        }
        for window in ("baseline", "recent")
    }
    magnitude_band_fractions_by_window = {}
    for window in ("baseline", "recent"):
        window_total = counters[f"{window}_events"]
        magnitude_band_fractions_by_window[window] = {
            band: count / window_total
            for band, count in magnitude_band_counts_by_window[window].items()
        }
    if counters["baseline_events"] and counters["recent_events"]:
        magnitude_band_total_variation_distance: float | None = 0.5 * sum(
            abs(
                magnitude_band_fractions_by_window["baseline"][band]
                - magnitude_band_fractions_by_window["recent"][band]
            )
            for band in magnitude_bands
        )
    else:
        magnitude_band_total_variation_distance = None

    return {
        "status": "screen_complete" if candidates else "insufficient_baseline_data",
        "model": "usgs_exact_conditional_poisson_rate_scan_with_benjamini_yekutieli",
        "analysis_type": "retrospective_catalog_rate_change_screen",
        "is_earthquake_prediction": False,
        "source": "USGS only",
        "magnitude_floor": minimum_magnitude,
        "region_bounds": JAPAN_BOUNDS,
        "as_of_utc": cutoff.isoformat().replace("+00:00", "Z"),
        "recent_window": {
            "start_utc": recent_start.isoformat().replace("+00:00", "Z"),
            "end_utc": cutoff.isoformat().replace("+00:00", "Z"),
            "exposure_days": recent_days,
            "interval_convention": "[start, end)",
        },
        "baseline_window": {
            "start_utc": baseline_start.isoformat().replace("+00:00", "Z"),
            "end_utc": recent_start.isoformat().replace("+00:00", "Z"),
            "exposure_days": baseline_days,
            "interval_convention": "[start, end)",
        },
        "configuration": {
            "grid_degrees": grid_degrees,
            "minimum_baseline_events_per_stratum": minimum_baseline_events,
            "magnitude_thresholds": thresholds,
            "magnitude_distribution_bins": [
                "M4.0-4.4",
                "M4.5-4.9",
                "M5.0-5.4",
                "M5.5-5.9",
                "M6.0+",
            ],
            "magnitude_distribution_metric": "total-variation distance between baseline and recent magnitude-bin proportions",
            "depth_bands_km": {
                "shallow_0_70_km": "[0, 70)",
                "intermediate_70_300_km": "[70, 300)",
                "deep_300_plus_km": "[300, 700]",
                "all_depths": "all eligible depths, including unknown depth",
            },
            "test": "two-sided exact conditional binomial test for equal Poisson rates",
            "multiple_testing": "Benjamini-Yekutieli",
            "dispersion_bin_hours": 24,
            "dispersion_definition": (
                "sample variance divided by mean of equal 24-hour elapsed-time bin counts; descriptive only"
            ),
            "moving_block_bootstrap": {
                "replicates": bootstrap_replicates,
                "block_days": bootstrap_block_days,
                "effective_block_days": {
                    "baseline": min(bootstrap_block_days, baseline_days),
                    "recent": min(bootstrap_block_days, recent_days),
                },
                "seed": bootstrap_seed,
                "interval": "percentile 95% interval for recent-minus-baseline rate difference per day",
                "scope_seed": "stable SHA-256-derived seed per stratum",
            },
            "fdr_level": fdr_level,
        },
        "data_quality": {
            "input_feature_count": counters["input_feature_count"],
            "eligible_event_count": counters["eligible_events"],
            "baseline_event_count": counters["baseline_events"],
            "recent_event_count": counters["recent_events"],
            "events_with_unknown_or_outlier_depth": counters[
                "events_with_unknown_or_outlier_depth"
            ],
            "magnitude_type_counts_by_window": magnitude_type_counts_by_window,
            "magnitude_type_fractions_by_window": magnitude_type_fractions_by_window,
            "magnitude_type_total_variation_distance": (
                magnitude_type_total_variation_distance
            ),
            "magnitude_band_counts_by_window": magnitude_band_counts_by_window,
            "magnitude_band_fractions_by_window": magnitude_band_fractions_by_window,
            "magnitude_band_total_variation_distance": (
                magnitude_band_total_variation_distance
            ),
            "excluded_counts": {
                key.removeprefix("excluded_"): value
                for key, value in sorted(counters.items())
                if key.startswith("excluded_")
            },
            "strata_tested": len(candidates),
            "strata_skipped_for_low_baseline_count": excluded_low_baseline,
        },
        "summary": {
            "significant_strata": len(significant),
            "significant_increase_strata": len(increased),
            "significant_decrease_strata": len(decreased),
            "fdr_level": fdr_level,
        },
        "strata": candidates,
        "limitations": [
            "This is a retrospective comparison of event rates in a current-vintage USGS catalog; it does not reconstruct the exact catalog available at each historical date.",
            "The historical input is M4+; the scan enforces a minimum magnitude of M4.0 so the recent and historical windows use a comparable catalog floor.",
            "The Japan rectangle is a broad query filter, not a tectonic province or administrative boundary. Grid cells are descriptive partitions, not predicted epicenters.",
            "The exact conditional test assumes independent Poisson event counts with a constant rate within each compared window. Earthquake sequences are clustered and aftershocks can violate this assumption; resulting p-values may be optimistic.",
            "Benjamini-Yekutieli adjustment accounts for dependence among tested strata, but does not correct event clustering, catalog incompleteness, network changes, or model misspecification.",
            "A statistically unusual rate is not evidence that a larger earthquake is imminent. This report is not an earthquake early-warning system and must not guide safety, evacuation, travel, or preparedness decisions.",
        ],
    }
