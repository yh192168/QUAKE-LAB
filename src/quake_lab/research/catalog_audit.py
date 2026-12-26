"""Data-quality and catalog-coverage audit for normalized event rows.

The audit describes the supplied catalog only. It does not estimate whether
small earthquakes are missing and cannot certify catalog completeness.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import math
import statistics
from typing import Any, Iterable


MISSING_FIELDS = (
    "time_utc",
    "retrieved_at_utc",
    "latitude",
    "longitude",
    "depth_km",
    "magnitude",
    "magnitude_type",
    "place",
    "event_url",
)


def _missing(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _number(value: Any) -> float | None:
    if _missing(value) or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if math.isfinite(parsed) else None


def _timestamp(value: Any) -> datetime | None:
    if _missing(value):
        return None
    try:
        parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _percent(count: int, total: int) -> float:
    return round(100.0 * count / total, 3) if total else 0.0


def _magnitude_bin(magnitude: float) -> str:
    if magnitude < 0:
        return "<0"
    if magnitude >= 8:
        return "8+"
    lower = int(math.floor(magnitude))
    return f"{lower}.0–{lower + 1}.0"


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(fraction * len(ordered)) - 1)
    return round(ordered[index], 3)


def _source_breakdown(
    records: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Summarize completeness and magnitude/time distributions per agency."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in records:
        source = str(row.get("source") or "").strip() or "unknown"
        grouped.setdefault(source, []).append(row)

    result: dict[str, dict[str, Any]] = {}
    for source, source_rows in sorted(grouped.items()):
        missing = {
            field: sum(1 for row in source_rows if _missing(row.get(field)))
            for field in MISSING_FIELDS
        }
        magnitude_types: Counter[str] = Counter()
        magnitude_bins: Counter[str] = Counter()
        year_counts: Counter[str] = Counter()
        year_magnitude_bins: dict[str, Counter[str]] = {}
        invalid_origin_times = 0
        invalid_magnitudes = 0
        valid_coordinate_pairs = 0
        retrieval_lags: list[float] = []
        retrieval_before_origin = 0

        for row in source_rows:
            magnitude_type = str(row.get("magnitude_type") or "").strip()
            magnitude_types[magnitude_type or "unknown"] += 1
            magnitude = _number(row.get("magnitude"))
            if not _missing(row.get("magnitude")) and magnitude is None:
                invalid_magnitudes += 1
            elif magnitude is not None:
                bin_name = _magnitude_bin(magnitude)
                magnitude_bins[bin_name] += 1

            origin = _timestamp(row.get("time_utc"))
            retrieved = _timestamp(row.get("retrieved_at_utc"))
            if origin is not None and retrieved is not None:
                lag = (retrieved - origin).total_seconds()
                if lag < 0:
                    retrieval_before_origin += 1
                else:
                    retrieval_lags.append(lag)
            if origin is None:
                if not _missing(row.get("time_utc")):
                    invalid_origin_times += 1
            else:
                year = str(origin.year)
                year_counts[year] += 1
                if magnitude is not None:
                    year_magnitude_bins.setdefault(year, Counter())[
                        _magnitude_bin(magnitude)
                    ] += 1

            latitude = _number(row.get("latitude"))
            longitude = _number(row.get("longitude"))
            if (
                latitude is not None and -90 <= latitude <= 90
                and longitude is not None and -180 <= longitude <= 180
            ):
                valid_coordinate_pairs += 1

        result[source] = {
            "record_count": len(source_rows),
            "missing_value_counts": missing,
            "invalid_origin_time_row_count": invalid_origin_times,
            "invalid_magnitude_row_count": invalid_magnitudes,
            "valid_coordinate_pair_count": valid_coordinate_pairs,
            "retrieval_latency_seconds": {
                "valid_pair_count": len(retrieval_lags),
                "retrieval_before_origin_count": retrieval_before_origin,
                "median": round(statistics.median(retrieval_lags), 3)
                    if retrieval_lags else None,
                "p95": _percentile(retrieval_lags, 0.95),
                "maximum": round(max(retrieval_lags), 3)
                    if retrieval_lags else None,
            },
            "magnitude_type_counts": dict(sorted(magnitude_types.items())),
            "magnitude_bins": dict(sorted(magnitude_bins.items())),
            "event_counts_by_utc_year": dict(sorted(year_counts.items())),
            "event_counts_by_utc_year_and_magnitude_bin": {
                year: dict(sorted(bins.items()))
                for year, bins in sorted(year_magnitude_bins.items())
            },
        }
    return result


def audit_catalog_rows(
    rows: Iterable[dict[str, Any]],
    *,
    generated_at: datetime | None = None,
) -> dict[str, Any]:
    """Audit normalized CSV-like event rows and return a JSON-safe report."""
    now = generated_at or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("generated_at must be timezone-aware")
    now = now.astimezone(timezone.utc)

    records = list(rows)
    total = len(records)
    missing_counts = {field: 0 for field in MISSING_FIELDS}
    source_counts: Counter[str] = Counter()
    magnitude_type_counts: Counter[str] = Counter()
    year_counts: Counter[str] = Counter()
    magnitude_bins: Counter[str] = Counter()
    year_magnitude_counts: dict[str, Counter[str]] = {}
    identity_counts: Counter[tuple[str, str]] = Counter()
    first_signature: dict[tuple[str, str], tuple[Any, ...]] = {}
    conflicting_duplicate_rows = 0

    invalid_identity_rows = 0
    invalid_latitude_rows = 0
    invalid_longitude_rows = 0
    incomplete_coordinate_rows = 0
    valid_coordinate_pair_count = 0
    invalid_depth_rows = 0
    negative_depth_rows = 0
    deep_event_rows = 0
    invalid_magnitude_rows = 0
    invalid_origin_time_rows = 0
    invalid_retrieval_time_rows = 0
    future_origin_time_rows = 0
    retrieval_before_origin_rows = 0

    origin_times: list[datetime] = []
    retrieval_lags_seconds: list[float] = []
    magnitudes: list[float] = []
    depths: list[float] = []
    latitudes: list[float] = []
    longitudes: list[float] = []

    for row in records:
        for field in MISSING_FIELDS:
            if _missing(row.get(field)):
                missing_counts[field] += 1

        source = str(row.get("source") or "").strip()
        event_id = str(row.get("event_id") or "").strip()
        if source:
            source_counts[source] += 1
        if not source or not event_id:
            invalid_identity_rows += 1
        else:
            key = (source, event_id)
            identity_counts[key] += 1
            signature = tuple(
                str(row.get(field) or "")
                for field in (
                    "time_utc", "latitude", "longitude", "depth_km",
                    "magnitude", "magnitude_type", "place",
                )
            )
            if key in first_signature and signature != first_signature[key]:
                conflicting_duplicate_rows += 1
            else:
                first_signature.setdefault(key, signature)
        magnitude_type = str(row.get("magnitude_type") or "").strip()
        magnitude_type_counts[magnitude_type or "unknown"] += 1

        latitude = _number(row.get("latitude"))
        longitude = _number(row.get("longitude"))
        if latitude is None or longitude is None:
            incomplete_coordinate_rows += 1
        if latitude is None or not -90 <= latitude <= 90:
            invalid_latitude_rows += 1
        else:
            latitudes.append(latitude)
        if longitude is None or not -180 <= longitude <= 180:
            invalid_longitude_rows += 1
        else:
            longitudes.append(longitude)
        if (
            latitude is not None and -90 <= latitude <= 90
            and longitude is not None and -180 <= longitude <= 180
        ):
            valid_coordinate_pair_count += 1

        depth = _number(row.get("depth_km"))
        if not _missing(row.get("depth_km")) and depth is None:
            invalid_depth_rows += 1
        elif depth is not None:
            depths.append(depth)
            if depth < 0:
                negative_depth_rows += 1
            if depth > 700:
                deep_event_rows += 1

        magnitude = _number(row.get("magnitude"))
        if not _missing(row.get("magnitude")) and magnitude is None:
            invalid_magnitude_rows += 1
        elif magnitude is not None:
            magnitudes.append(magnitude)
            magnitude_bins[_magnitude_bin(magnitude)] += 1

        origin_time = _timestamp(row.get("time_utc"))
        if origin_time is None:
            if not _missing(row.get("time_utc")):
                invalid_origin_time_rows += 1
        else:
            origin_times.append(origin_time)
            year_key = str(origin_time.year)
            year_counts[year_key] += 1
            if magnitude is not None:
                year_magnitude_counts.setdefault(year_key, Counter())[
                    _magnitude_bin(magnitude)
                ] += 1
            if origin_time > now:
                future_origin_time_rows += 1

        retrieved_at = _timestamp(row.get("retrieved_at_utc"))
        if retrieved_at is None:
            if not _missing(row.get("retrieved_at_utc")):
                invalid_retrieval_time_rows += 1
        elif origin_time is not None:
            lag = (retrieved_at - origin_time).total_seconds()
            if lag < 0:
                retrieval_before_origin_rows += 1
            else:
                retrieval_lags_seconds.append(lag)

    duplicate_event_keys = sum(1 for count in identity_counts.values() if count > 1)
    duplicate_rows = sum(count - 1 for count in identity_counts.values() if count > 1)
    sorted_lags = sorted(retrieval_lags_seconds)

    def percentile(values: list[float], fraction: float) -> float | None:
        if not values:
            return None
        index = max(0, math.ceil(fraction * len(values)) - 1)
        return round(values[index], 3)

    warnings: list[str] = []
    if not records:
        warnings.append("No records were supplied; catalog quality could not be assessed.")
    if duplicate_rows:
        warnings.append("Duplicate (source, event_id) rows were found.")
    if conflicting_duplicate_rows:
        warnings.append("Some duplicate event keys contain conflicting event attributes.")
    if invalid_identity_rows:
        warnings.append("Some rows have a missing source or event identifier.")
    if invalid_origin_time_rows:
        warnings.append("Some non-empty origin timestamps are invalid or lack a timezone.")
    if invalid_magnitude_rows:
        warnings.append("Some non-empty magnitude values are not finite numbers.")
    if invalid_latitude_rows or invalid_longitude_rows or incomplete_coordinate_rows:
        warnings.append("Some rows have missing, malformed, or out-of-range coordinates.")
    if invalid_depth_rows or negative_depth_rows or deep_event_rows:
        warnings.append("Some depth values are malformed or outside the usual review range.")
    if (
        invalid_origin_time_rows
        or invalid_retrieval_time_rows
        or future_origin_time_rows
        or retrieval_before_origin_rows
    ):
        warnings.append("Some event/retrieval timestamps are invalid or chronologically inconsistent.")
    if not retrieval_lags_seconds:
        warnings.append("No valid event/retrieval timestamp pairs were available for latency analysis.")
    warnings.append(
        "This audit measures internal data quality only; it does not estimate detection completeness "
        "or prove that earthquakes are absent from the catalog."
    )

    valid_origin_times = sorted(origin_times)
    time_coverage_days = (
        round((valid_origin_times[-1] - valid_origin_times[0]).total_seconds() / 86400, 3)
        if len(valid_origin_times) >= 2 else 0.0
    )

    return {
        "schema_version": 1,
        "generated_at_utc": now.isoformat().replace("+00:00", "Z"),
        "status": "audited" if total else "no_data",
        "record_count": total,
        "unique_event_key_count": len(identity_counts),
        "source_counts": dict(sorted(source_counts.items())),
        "source_quality": _source_breakdown(records),
        "duplicate_event_key_count": duplicate_event_keys,
        "duplicate_row_count": duplicate_rows,
        "conflicting_duplicate_row_count": conflicting_duplicate_rows,
        "invalid_identity_row_count": invalid_identity_rows,
        "missing_value_counts": missing_counts,
        "missing_value_percentages": {
            field: _percent(count, total) for field, count in missing_counts.items()
        },
        "validation": {
            "invalid_latitude_row_count": invalid_latitude_rows,
            "invalid_longitude_row_count": invalid_longitude_rows,
            "incomplete_coordinate_row_count": incomplete_coordinate_rows,
            "invalid_depth_row_count": invalid_depth_rows,
            "negative_depth_row_count": negative_depth_rows,
            "depth_over_700_km_row_count": deep_event_rows,
            "invalid_magnitude_row_count": invalid_magnitude_rows,
            "invalid_origin_time_row_count": invalid_origin_time_rows,
            "invalid_retrieval_time_row_count": invalid_retrieval_time_rows,
            "future_origin_time_row_count": future_origin_time_rows,
            "retrieval_before_origin_row_count": retrieval_before_origin_rows,
        },
        "catalog_coverage": {
            "first_origin_time_utc": (
                valid_origin_times[0].isoformat().replace("+00:00", "Z")
                if valid_origin_times else None
            ),
            "last_origin_time_utc": (
                valid_origin_times[-1].isoformat().replace("+00:00", "Z")
                if valid_origin_times else None
            ),
            "origin_time_span_days": time_coverage_days,
            "event_counts_by_utc_year": dict(sorted(year_counts.items())),
            "event_counts_by_utc_year_and_magnitude_bin": {
                year: dict(sorted(counts.items()))
                for year, counts in sorted(year_magnitude_counts.items())
            },
        },
        "magnitude": {
            "valid_value_count": len(magnitudes),
            "minimum": min(magnitudes) if magnitudes else None,
            "median": statistics.median(magnitudes) if magnitudes else None,
            "maximum": max(magnitudes) if magnitudes else None,
            "magnitude_type_counts": dict(sorted(magnitude_type_counts.items())),
            "bins": dict(sorted(magnitude_bins.items())),
        },
        "depth_km": {
            "valid_value_count": len(depths),
            "minimum": min(depths) if depths else None,
            "median": statistics.median(depths) if depths else None,
            "maximum": max(depths) if depths else None,
        },
        "coordinates": {
            "valid_pair_count": valid_coordinate_pair_count,
            "latitude_minimum": min(latitudes) if latitudes else None,
            "latitude_maximum": max(latitudes) if latitudes else None,
            "longitude_minimum": min(longitudes) if longitudes else None,
            "longitude_maximum": max(longitudes) if longitudes else None,
        },
        "retrieval_latency_seconds": {
            "valid_pair_count": len(retrieval_lags_seconds),
            "median": round(statistics.median(retrieval_lags_seconds), 3)
                if retrieval_lags_seconds else None,
            "p95": percentile(sorted_lags, 0.95),
            "maximum": round(max(retrieval_lags_seconds), 3)
                if retrieval_lags_seconds else None,
        },
        "warnings": warnings,
    }
