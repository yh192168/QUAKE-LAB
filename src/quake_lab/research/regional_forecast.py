"""Coarse regional/magnitude aggregate forecasts from the USGS catalog.

This is a stationary Gamma-Poisson research baseline. It estimates counts in
predefined geographic and magnitude bins; it does not locate or time individual
future earthquakes.
"""
from __future__ import annotations

import csv
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from quake_lab.research.backtest import gamma_poisson_forecast

REGIONS = {
    "hokkaido_tohoku": {"min_latitude": 38.0, "max_latitude": 46.0, "min_longitude": 139.0, "max_longitude": 147.0},
    "kanto_tokai": {"min_latitude": 33.0, "max_latitude": 38.0, "min_longitude": 135.0, "max_longitude": 142.0},
    "west_japan": {"min_latitude": 30.0, "max_latitude": 36.0, "min_longitude": 128.0, "max_longitude": 136.0},
    "ryukyu_south": {"min_latitude": 20.0, "max_latitude": 30.0, "min_longitude": 122.0, "max_longitude": 132.0},
}
MAGNITUDE_BINS = (
    ("M4.0-4.9", 4.0, 5.0),
    ("M5.0-5.9", 5.0, 6.0),
    ("M6.0+", 6.0, math.inf),
)


def _number(row: dict[str, str], key: str) -> float | None:
    try:
        value = float(row[key])
    except (KeyError, TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def regional_magnitude_forecast(
    *,
    csv_path: Path,
    issue_time: datetime,
    lookback_days: int = 7,
    horizon_days: int = 7,
    prior_shape: float = 0.5,
    prior_rate_days: float = 30.0,
) -> dict[str, Any]:
    """Forecast aggregate counts by coarse region and USGS magnitude bin."""
    if issue_time.tzinfo is None:
        raise ValueError("issue_time must be timezone-aware")
    issue = issue_time.astimezone(timezone.utc)
    if lookback_days < 1 or horizon_days < 1:
        raise ValueError("lookback-days and horizon-days must be at least 1")
    if not csv_path.exists():
        raise FileNotFoundError(f"catalog CSV not found: {csv_path}")

    start = issue - timedelta(days=lookback_days)
    counts = {(region, mag[0]): 0 for region in REGIONS for mag in MAGNITUDE_BINS}
    valid_usgs_rows = 0
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("source") != "USGS" or row.get("event_type") != "earthquake":
                continue
            try:
                event_time = datetime.fromisoformat(row["time_utc"].replace("Z", "+00:00"))
            except (KeyError, TypeError, ValueError):
                continue
            if event_time.tzinfo is None or not start <= event_time.astimezone(timezone.utc) < issue:
                continue
            lat, lon, magnitude = (_number(row, key) for key in ("latitude", "longitude", "magnitude"))
            if lat is None or lon is None or magnitude is None:
                continue
            valid_usgs_rows += 1
            mag_bin = next((name for name, lower, upper in MAGNITUDE_BINS if lower <= magnitude < upper), None)
            if mag_bin is None:
                continue
            for region, bounds in REGIONS.items():
                if (bounds["min_latitude"] <= lat < bounds["max_latitude"]
                    and bounds["min_longitude"] <= lon < bounds["max_longitude"]):
                    counts[(region, mag_bin)] += 1
                    break

    strata = []
    # Allocate one shared prior-shape budget across all strata; do not replicate
    # the full prior independently 12 times and inflate the aggregate forecast.
    stratum_prior_shape = prior_shape / len(counts)
    for region in REGIONS:
        for mag_name, _, _ in MAGNITUDE_BINS:
            observed = counts[(region, mag_name)]
            result = gamma_poisson_forecast(
                observed_count=observed,
                exposure_days=float(lookback_days),
                horizon_days=float(horizon_days),
                prior_shape=stratum_prior_shape,
                prior_rate_days=prior_rate_days,
            )
            strata.append({
                "region": region,
                "magnitude_bin": mag_name,
                "observed_count": observed,
                **result,
            })

    daily_expected = sum(item["expected_event_count"] for item in strata) / horizon_days
    daily = []
    for day in range(horizon_days):
        day_start = issue + timedelta(days=day)
        day_end = day_start + timedelta(days=1)
        daily.append({
            "start_utc": day_start.isoformat().replace("+00:00", "Z"),
            "end_utc": day_end.isoformat().replace("+00:00", "Z"),
            "expected_count": daily_expected,
        })

    return {
        "model": "independent_stationary_gamma_poisson_by_region_and_magnitude",
        "is_exact_earthquake_prediction": False,
        "forecast_type": "experimental_aggregate_count_distribution",
        "issue_time_utc": issue.isoformat().replace("+00:00", "Z"),
        "forecast_end_utc": (issue + timedelta(days=horizon_days)).isoformat().replace("+00:00", "Z"),
        "lookback_days": lookback_days,
        "horizon_days": horizon_days,
        "source_filter": "USGS only; JMA excluded to avoid unreviewed cross-agency double counting and magnitude-scale mixing",
        "catalog_rows_in_lookback": valid_usgs_rows,
        "regions": REGIONS,
        "strata": strata,
        "expected_total_count": sum(item["expected_event_count"] for item in strata),
        "daily_time_buckets": daily,
        "warnings": [
            "Regional boxes are coarse statistical bins, not epicenter predictions.",
            "Each region/magnitude stratum uses an independent stationary-rate baseline.",
            "The catalog window may be short or incomplete; this output is not validated.",
            "No exact event time, epicenter, magnitude, or earthquake occurrence is predicted.",
            "Not an official warning; do not use for safety, evacuation, or preparedness decisions.",
        ],
    }
