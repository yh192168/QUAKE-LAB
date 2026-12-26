"""Leakage-aware rolling-origin evaluation of an earthquake-rate baseline.

This module evaluates aggregate event counts in a predefined region and
magnitude range. It does not attempt to predict exact earthquake times,
coordinates, or individual large events.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import math
from typing import Any, Callable

from quake_lab.research.snapshots import load_event_features_latest


def _utc_datetime(value: datetime, *, name: str) -> datetime:
    if value.tzinfo is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc)


def _event_datetime(feature: dict[str, Any]) -> datetime | None:
    properties = feature.get("properties") or {}
    raw_time = properties.get("time")
    if isinstance(raw_time, bool) or not isinstance(raw_time, (int, float)):
        return None
    if not math.isfinite(raw_time):
        return None
    try:
        return datetime.fromtimestamp(raw_time / 1000.0, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _inside_region(
    feature: dict[str, Any],
    *,
    min_latitude: float,
    max_latitude: float,
    min_longitude: float,
    max_longitude: float,
    min_magnitude: float,
) -> bool:
    properties = feature.get("properties") or {}
    magnitude = properties.get("mag")
    if (
        isinstance(magnitude, bool)
        or not isinstance(magnitude, (int, float))
        or not math.isfinite(magnitude)
        or magnitude < min_magnitude
    ):
        return False

    geometry = feature.get("geometry") or {}
    coordinates = geometry.get("coordinates")
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        return False
    longitude, latitude = coordinates[:2]
    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        for value in (longitude, latitude)
    ):
        return False

    return (
        min_latitude <= latitude <= max_latitude
        and min_longitude <= longitude <= max_longitude
    )


def count_events(
    features: list[dict[str, Any]],
    *,
    start: datetime,
    end: datetime,
    min_magnitude: float,
    min_latitude: float,
    max_latitude: float,
    min_longitude: float,
    max_longitude: float,
) -> int:
    """Count events in the half-open interval [start, end) and fixed region."""
    start_utc = _utc_datetime(start, name="start")
    end_utc = _utc_datetime(end, name="end")
    if end_utc <= start_utc:
        raise ValueError("end must be after start")

    count = 0
    for feature in features:
        event_time = _event_datetime(feature)
        if event_time is None or not start_utc <= event_time < end_utc:
            continue
        if _inside_region(
            feature,
            min_latitude=min_latitude,
            max_latitude=max_latitude,
            min_longitude=min_longitude,
            max_longitude=max_longitude,
            min_magnitude=min_magnitude,
        ):
            count += 1
    return count


def gamma_poisson_forecast(
    *,
    observed_count: int,
    exposure_days: float,
    horizon_days: float,
    prior_shape: float = 0.5,
    prior_rate_days: float = 30.0,
) -> dict[str, float]:
    """Return the Gamma-Poisson posterior predictive count distribution.

    A Gamma(shape, rate) prior is conjugate to a Poisson event-rate model.
    The posterior predictive count is negative-binomial. The weak, explicit
    default prior is retained in outputs so experiments are reproducible.
    """
    if isinstance(observed_count, bool) or observed_count < 0:
        raise ValueError("observed_count must be a non-negative integer")
    if int(observed_count) != observed_count:
        raise ValueError("observed_count must be an integer")
    for name, value in (
        ("exposure_days", exposure_days),
        ("horizon_days", horizon_days),
        ("prior_shape", prior_shape),
        ("prior_rate_days", prior_rate_days),
    ):
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"{name} must be finite and greater than zero")

    shape = prior_shape + observed_count
    rate_days = prior_rate_days + exposure_days
    probability = rate_days / (rate_days + horizon_days)
    expected_count = horizon_days * shape / rate_days
    probability_zero = math.exp(shape * math.log(probability))
    probability_any = -math.expm1(shape * math.log(probability))

    return {
        "posterior_shape": shape,
        "posterior_rate_days": rate_days,
        "predictive_probability_parameter": probability,
        "expected_event_count": expected_count,
        "probability_zero_events": probability_zero,
        "probability_one_or_more_events": probability_any,
    }


def negative_binomial_nll(
    *,
    observed_count: int,
    shape: float,
    probability: float,
) -> float:
    """Negative log probability of an observed count under a NB distribution."""
    if (
        isinstance(observed_count, bool)
        or not isinstance(observed_count, (int, float))
        or not math.isfinite(observed_count)
        or observed_count < 0
        or int(observed_count) != observed_count
    ):
        raise ValueError("observed_count must be a non-negative integer")
    if isinstance(shape, bool) or not math.isfinite(shape) or shape <= 0:
        raise ValueError("shape must be finite and greater than zero")
    if (
        isinstance(probability, bool)
        or not math.isfinite(probability)
        or not 0 < probability < 1
    ):
        raise ValueError("probability must be strictly between zero and one")

    count = int(observed_count)
    log_probability = (
        math.lgamma(count + shape)
        - math.lgamma(shape)
        - math.lgamma(count + 1)
        + shape * math.log(probability)
        + count * math.log1p(-probability)
    )
    return -log_probability


def poisson_plugin_nll(*, observed_count: int, expected_count: float) -> float:
    """Negative log score for a Poisson plug-in forecast with a fixed mean.

    The backtest supplies the Gamma-Poisson posterior mean as the fixed Poisson
    mean. This isolates the effect of parameter uncertainty/overdispersion from
    the same estimated average event rate.
    """
    if (
        isinstance(observed_count, bool)
        or not isinstance(observed_count, (int, float))
        or not math.isfinite(observed_count)
        or observed_count < 0
        or int(observed_count) != observed_count
    ):
        raise ValueError("observed_count must be a non-negative integer")
    if (
        isinstance(expected_count, bool)
        or not isinstance(expected_count, (int, float))
        or not math.isfinite(expected_count)
        or expected_count <= 0
    ):
        raise ValueError("expected_count must be finite and greater than zero")

    count = int(observed_count)
    mean = float(expected_count)
    return mean - count * math.log(mean) + math.lgamma(count + 1)


def rolling_origin_backtest(
    *,
    revision_path: Any,
    start_date: date,
    end_date: date,
    lookback_days: int = 365,
    horizon_days: int = 7,
    step_days: int = 7,
    min_magnitude: float = 4.0,
    min_latitude: float = 20.0,
    max_latitude: float = 50.0,
    min_longitude: float = 120.0,
    max_longitude: float = 155.0,
    minimum_training_events: int = 5,
    data_through: datetime | None = None,
    snapshot_loader: Callable[[Any, datetime], list[dict[str, Any]]] | None = None,
    actual_features: list[dict[str, Any]] | None = None,
    prior_shape: float = 0.5,
    prior_rate_days: float = 30.0,
) -> dict[str, Any]:
    """Evaluate rolling rate forecasts with time-correct historical snapshots.

    For each issue date, model inputs come only from catalog revisions observed
    on or before that issue time. Outcomes are counted from the latest catalog
    state over a completed, later interval. Historical records whose original
    observation time is unknown are excluded from model inputs by the snapshot
    loader, but may be included when counting realized outcomes.
    """
    if end_date < start_date:
        raise ValueError("end_date must be on or after start_date")
    for name, value in (
        ("lookback_days", lookback_days),
        ("horizon_days", horizon_days),
        ("step_days", step_days),
    ):
        if value < 1:
            raise ValueError(f"{name} must be at least 1")
    if min_magnitude < -2 or not math.isfinite(min_magnitude):
        raise ValueError("min_magnitude must be finite and at least -2")
    if minimum_training_events < 0:
        raise ValueError("minimum_training_events must be non-negative")
    if not (
        -90 <= min_latitude < max_latitude <= 90
        and -180 <= min_longitude < max_longitude <= 180
    ):
        raise ValueError("invalid latitude/longitude bounds")

    through = _utc_datetime(
        data_through or datetime.now(timezone.utc),
        name="data_through",
    )
    if snapshot_loader is None:
        from quake_lab.research.snapshots import load_event_features_as_of
        snapshot_loader = load_event_features_as_of
    if actual_features is None:
        actual_features = load_event_features_latest(
            revision_path,
            include_unknown_observation_time=True,
        )

    forecasts: list[dict[str, Any]] = []
    skipped_incomplete = 0
    skipped_insufficient_training = 0
    issue_day = start_date
    while issue_day <= end_date:
        issue_time = datetime.combine(issue_day, time.min, tzinfo=timezone.utc)
        target_end = issue_time + timedelta(days=horizon_days)
        if target_end > through:
            skipped_incomplete += 1
            issue_day += timedelta(days=step_days)
            continue

        training_start = issue_time - timedelta(days=lookback_days)
        training_features = snapshot_loader(revision_path, issue_time)
        training_count = count_events(
            training_features,
            start=training_start,
            end=issue_time,
            min_magnitude=min_magnitude,
            min_latitude=min_latitude,
            max_latitude=max_latitude,
            min_longitude=min_longitude,
            max_longitude=max_longitude,
        )
        if training_count < minimum_training_events:
            skipped_insufficient_training += 1
            issue_day += timedelta(days=step_days)
            continue

        actual_count = count_events(
            actual_features,
            start=issue_time,
            end=target_end,
            min_magnitude=min_magnitude,
            min_latitude=min_latitude,
            max_latitude=max_latitude,
            min_longitude=min_longitude,
            max_longitude=max_longitude,
        )
        predictive = gamma_poisson_forecast(
            observed_count=training_count,
            exposure_days=float(lookback_days),
            horizon_days=float(horizon_days),
            prior_shape=prior_shape,
            prior_rate_days=prior_rate_days,
        )
        probability = predictive["probability_one_or_more_events"]
        brier = (probability - (1.0 if actual_count > 0 else 0.0)) ** 2
        nll = negative_binomial_nll(
            observed_count=actual_count,
            shape=predictive["posterior_shape"],
            probability=predictive["predictive_probability_parameter"],
        )

        # Compare the full posterior-predictive distribution with a Poisson
        # plug-in that uses the exact same posterior-mean event count. This
        # keeps the rate estimate fixed while testing the effect of rate
        # uncertainty (negative-binomial overdispersion).
        poisson_mean = predictive["expected_event_count"]
        poisson_probability = -math.expm1(-poisson_mean)
        poisson_brier = (
            poisson_probability - (1.0 if actual_count > 0 else 0.0)
        ) ** 2
        poisson_nll = poisson_plugin_nll(
            observed_count=actual_count,
            expected_count=poisson_mean,
        )
        forecasts.append({
            "issue_time_utc": issue_time.isoformat().replace("+00:00", "Z"),
            "target_start_utc": issue_time.isoformat().replace("+00:00", "Z"),
            "target_end_exclusive_utc": target_end.isoformat().replace("+00:00", "Z"),
            "training_start_utc": training_start.isoformat().replace("+00:00", "Z"),
            "training_end_exclusive_utc": issue_time.isoformat().replace("+00:00", "Z"),
            "training_event_count": training_count,
            "actual_event_count": actual_count,
            "actual_any_event": actual_count > 0,
            **predictive,
            "brier_score_any_event": brier,
            "negative_log_predictive_probability": nll,
            "poisson_plugin_expected_event_count": poisson_mean,
            "poisson_plugin_probability_one_or_more_events": poisson_probability,
            "poisson_plugin_negative_log_predictive_probability": poisson_nll,
            "poisson_plugin_brier_score_any_event": poisson_brier,
        })
        issue_day += timedelta(days=step_days)

    if not forecasts:
        raise ValueError(
            "no eligible forecast windows; check the completed target range and minimum training-event threshold"
        )

    count = len(forecasts)
    gamma_brier = sum(item["brier_score_any_event"] for item in forecasts) / count
    gamma_nll = sum(
        item["negative_log_predictive_probability"] for item in forecasts
    ) / count
    gamma_mae = sum(
        abs(item["expected_event_count"] - item["actual_event_count"])
        for item in forecasts
    ) / count
    poisson_brier = sum(
        item["poisson_plugin_brier_score_any_event"] for item in forecasts
    ) / count
    poisson_nll = sum(
        item["poisson_plugin_negative_log_predictive_probability"]
        for item in forecasts
    ) / count
    poisson_mae = gamma_mae  # Both forecasts intentionally share the same mean.

    comparison = {
        "scoring_rule_direction": "lower_is_better",
        "gamma_poisson": {
            "mean_brier_score_any_event": gamma_brier,
            "mean_count_negative_log_score": gamma_nll,
            "mean_absolute_error_expected_count": gamma_mae,
        },
        "poisson_plugin": {
            "mean_brier_score_any_event": poisson_brier,
            "mean_count_negative_log_score": poisson_nll,
            "mean_absolute_error_expected_count": poisson_mae,
        },
        "lower_brier_score": (
            "gamma_poisson" if gamma_brier < poisson_brier
            else "poisson_plugin" if poisson_brier < gamma_brier
            else "tie"
        ),
        "lower_count_log_score": (
            "gamma_poisson" if gamma_nll < poisson_nll
            else "poisson_plugin" if poisson_nll < gamma_nll
            else "tie"
        ),
    }
    summary = {
        "model": "gamma_poisson_stationary_rate_baseline",
        "is_probabilistic_forecast": True,
        "is_exact_earthquake_prediction": False,
        "forecast_type": "experimental_aggregate_event_count_probability",
        "issue_start_date": start_date.isoformat(),
        "issue_end_date": end_date.isoformat(),
        "data_through_utc": through.isoformat().replace("+00:00", "Z"),
        "lookback_days": lookback_days,
        "horizon_days": horizon_days,
        "step_days": step_days,
        "min_magnitude": min_magnitude,
        "region": {
            "min_latitude": min_latitude,
            "max_latitude": max_latitude,
            "min_longitude": min_longitude,
            "max_longitude": max_longitude,
        },
        "minimum_training_events": minimum_training_events,
        "prior": {"shape": prior_shape, "rate_days": prior_rate_days},
        "forecast_count": count,
        "skipped_incomplete_windows": skipped_incomplete,
        "skipped_insufficient_training_windows": skipped_insufficient_training,
        "mean_brier_score_any_event": gamma_brier,
        "mean_negative_log_predictive_probability": gamma_nll,
        "mean_absolute_error_expected_count": gamma_mae,
        "model_comparison": comparison,
        "warnings": [
            "This is a stationary-rate statistical baseline, not a validated earthquake prediction system.",
            "Probabilities describe event counts above the configured magnitude threshold in the fixed region and time window only.",
            "Forecast inputs exclude catalog versions whose observation time is unknown or later than the issue time.",
            "Realized outcomes use the latest available catalog; completeness and detection thresholds may vary.",
            "This output is not an official warning and must not guide safety or evacuation decisions.",
        ],
        "forecasts": forecasts,
    }
    return summary
