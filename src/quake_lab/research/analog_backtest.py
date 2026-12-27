"""Chronological walk-forward evaluation of historical sequence analogs.

Only historical windows whose pre-window and follow-up both end before an
evaluation issue time are eligible as analogs. The actual target window is
scored only after analog selection. Since historical USGS catalog snapshots
may contain later event revisions, this is an origin-time-only retrospective
test, not a strict first-publication-time backtest.
"""
from __future__ import annotations

import bisect
import json
import math
import random
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from quake_lab.research.sequence_analogs import (
    MAG_BINS,
    WEIGHTS,
    _aligned_pattern_similarity,
    _build_analog_prediction_view,
    _centroid,
    _count_similarity,
    _depth_bin,
    _haversine_km,
    _hourly_pattern_jst,
    _load_geojson,
    _magnitude_bin,
    _outcome,
    _spatial_cells,
    _spread,
)


def _interval(
    events: list[dict[str, Any]],
    event_times: list[datetime],
    start: datetime,
    end: datetime,
) -> list[dict[str, Any]]:
    left = bisect.bisect_left(event_times, start)
    right = bisect.bisect_left(event_times, end)
    return events[left:right]


def _signature(
    events: list[dict[str, Any]],
    start: datetime,
    days: int,
) -> dict[str, Any]:
    daily = [0] * days
    for event in events:
        day_index = (event["time"] - start).days
        if 0 <= day_index < days:
            daily[day_index] += 1
    return {
        "count": len(events),
        "daily": daily,
        "hourly": _hourly_pattern_jst(events),
        "centroid": _centroid(events),
        "spread": _spread(events),
        "magnitude": Counter(_magnitude_bin(event["magnitude"]) for event in events),
        "depth": Counter(_depth_bin(event["depth_km"]) for event in events),
        "magnitude_type": Counter(event["magnitude_type"] for event in events),
        "spatial_cells": Counter(_spatial_cells(events)),
    }


def _counter_similarity(left: Counter, right: Counter) -> float:
    left_total, right_total = sum(left.values()), sum(right.values())
    if left_total == 0 and right_total == 0:
        return 1.0
    if left_total == 0 or right_total == 0:
        return 0.0
    keys = set(left) | set(right)
    distance = 0.5 * sum(
        abs(left.get(key, 0) / left_total - right.get(key, 0) / right_total)
        for key in keys
    )
    return max(0.0, min(1.0, 1.0 - distance))

def _signature_similarity(left: dict[str, Any], right: dict[str, Any]) -> float:
    left_center, right_center = left["centroid"], right["centroid"]
    if left_center is None or right_center is None:
        centroid_score = 0.0
    else:
        distance = _haversine_km(*left_center, *right_center)
        centroid_score = math.exp(-distance / 500.0)

    left_spread, right_spread = left["spread"], right["spread"]
    if left_spread is None or right_spread is None:
        spread_score = 0.0
    else:
        spread_score = math.exp(
            -abs(math.log((left_spread + 25.0) / (right_spread + 25.0)))
        )

    components = {
        "event_count": _count_similarity(left["count"], right["count"]),
        "daily_pattern": _aligned_pattern_similarity(left["daily"], right["daily"]),
        "hour_of_day_pattern_jst": _aligned_pattern_similarity(left["hourly"], right["hourly"]),
        "centroid": centroid_score,
        "spatial_grid_distribution": _counter_similarity(
            left["spatial_cells"], right["spatial_cells"]
        ),
        "spatial_spread": spread_score,
        "magnitude_distribution": _counter_similarity(
            left["magnitude"], right["magnitude"]
        ),
        "depth_distribution": _counter_similarity(
            left["depth"], right["depth"]
        ),
        "magnitude_type_distribution": _counter_similarity(
            left["magnitude_type"], right["magnitude_type"]
        ),
    }
    return sum(components[key] * WEIGHTS[key] for key in WEIGHTS)


def _brier(predicted: list[float], observed: list[int]) -> float | None:
    if not predicted:
        return None
    return sum((p - y) ** 2 for p, y in zip(predicted, observed)) / len(predicted)


def _mae(predicted: list[float], observed: list[float]) -> float | None:
    if not predicted:
        return None
    return sum(abs(p - y) for p, y in zip(predicted, observed)) / len(predicted)


def _skill(model_score: float | None, baseline_score: float | None) -> float | None:
    if model_score is None or baseline_score is None or baseline_score <= 0:
        return None
    return 1.0 - model_score / baseline_score


def _forecast_view(row: dict[str, Any], top_k: int | None) -> dict[str, Any]:
    if top_k is None or top_k == row["evaluated_top_k"]:
        return row["analog_forecast"]
    return row["analog_forecasts_by_top_k"][str(top_k)]


def _timing_errors(
    rows: list[dict[str, Any]],
    threshold: str,
    *,
    top_k: int | None = None,
    forecast_key: str = "all_prior_windows_baseline",
) -> dict[str, Any]:
    errors = []
    actual_key = threshold.removesuffix("_plus").lower()
    for row in rows:
        forecast = _forecast_view(row, top_k) if forecast_key == "analog_forecast" else row[forecast_key]
        predicted = forecast["time_to_first_event_hours"][threshold]["weighted_median"]
        actual = row["actual_outcome"]["hours_to_first_by_magnitude"][actual_key]
        if predicted is not None and actual is not None:
            errors.append(abs(float(predicted) - float(actual)))
    return {
        "evaluated_windows": len(errors),
        "mean_absolute_error_hours": sum(errors) / len(errors) if errors else None,
    }


def _spatial_coverage(
    rows: list[dict[str, Any]],
    *,
    top_k: int | None = None,
    forecast_key: str = "all_prior_windows_baseline",
) -> dict[str, Any]:
    covered = 0
    total = 0
    evaluated_windows = 0
    hit_cells = 0
    predicted_cells = 0
    any_hit_windows = 0
    for row in rows:
        actual_cells = row["actual_outcome"]["spatial_cell_counts"]
        actual_total = sum(actual_cells.values())
        if actual_total <= 0:
            continue
        forecast = _forecast_view(row, top_k) if forecast_key == "analog_forecast" else row[forecast_key]
        forecast_cells = forecast["most_common_followup_1deg_cells"]
        top_cells = {item["cell"] for item in forecast_cells[:5]}
        covered += sum(count for cell, count in actual_cells.items() if cell in top_cells)
        total += actual_total
        predicted_cells += len(top_cells)
        hits = len(top_cells & set(actual_cells))
        hit_cells += hits
        any_hit_windows += int(hits > 0)
        evaluated_windows += 1
    return {
        "evaluated_windows": evaluated_windows,
        "observed_m4_plus_events_covered_by_top_5_cells": covered,
        "observed_m4_plus_events_total": total,
        "fraction_of_observed_events_in_top_5_cells": covered / total if total else None,
        "predicted_cell_slots": predicted_cells,
        "predicted_cells_containing_at_least_one_event": hit_cells,
        "cell_precision": hit_cells / predicted_cells if predicted_cells else None,
        "windows_with_at_least_one_top_5_cell_hit": any_hit_windows,
        "window_hit_rate": any_hit_windows / evaluated_windows if evaluated_windows else None,
        "note": "Retrospective hit coverage/precision only; neither measures epicenter distance or establishes a future epicenter.",
    }


def _compact_forecast(view: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": view["status"],
        "sample_count": view["sample_count"],
        "effective_sample_size": view["effective_sample_size"],
        "weighted_fraction_of_windows_with_m5_plus": view["weighted_fraction_of_windows_with_m5_plus"],
        "weighted_fraction_of_windows_with_m6_plus": view["weighted_fraction_of_windows_with_m6_plus"],
        "expected_counts_per_outcome_window": view["expected_counts_per_outcome_window"],
        "time_to_first_event_hours": view["time_to_first_event_hours"],
        "most_common_followup_1deg_cells": view["most_common_followup_1deg_cells"],
    }


def _percentile(values: list[float], probability: float) -> float | None:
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


def _block_bootstrap_mean_difference(
    differences: list[float | None],
    *,
    block_length: int,
    replicates: int,
    seed: int,
) -> dict[str, Any]:
    """Paired moving-block bootstrap preserving chronological dependence."""
    valid = [value for value in differences if value is not None]
    if not valid:
        return {
            "status": "insufficient_data",
            "windows": len(differences),
            "windows_with_paired_value": 0,
            "mean_difference": None,
            "ci_95": [None, None],
            "bootstrap_replicates": 0,
            "block_length": min(block_length, len(differences)) if differences else 0,
        }

    n = len(differences)
    actual_block_length = min(block_length, n)
    rng = random.Random(seed)
    bootstrap_means = []
    for _ in range(replicates):
        sample: list[float | None] = []
        while len(sample) < n:
            start = rng.randrange(0, n - actual_block_length + 1)
            sample.extend(differences[start:start + actual_block_length])
        sample_values = [value for value in sample[:n] if value is not None]
        if sample_values:
            bootstrap_means.append(sum(sample_values) / len(sample_values))

    return {
        "status": "estimated" if len(bootstrap_means) >= max(100, replicates // 2) else "low_resample_count",
        "windows": n,
        "windows_with_paired_value": len(valid),
        "mean_difference": sum(valid) / len(valid),
        "ci_95": [
            _percentile(bootstrap_means, 0.025),
            _percentile(bootstrap_means, 0.975),
        ],
        "bootstrap_replicates": len(bootstrap_means),
        "block_length": actual_block_length,
        "interpretation": "Paired moving-block bootstrap CI for analog minus all-prior baseline; temporal dependence is partially preserved, but this is not a forecast probability.",
    }


def _paired_metric_differences(
    rows: list[dict[str, Any]],
    *,
    analog_top_k: int | None,
) -> dict[str, list[float | None]]:
    differences: dict[str, list[float | None]] = {
        "M5_plus_brier": [],
        "M6_plus_brier": [],
        "M4_plus_count_mae": [],
        "M5_plus_count_mae": [],
        "M6_plus_count_mae": [],
        "M4_plus_timing_mae_hours": [],
        "M5_plus_timing_mae_hours": [],
        "M6_plus_timing_mae_hours": [],
        "top5_cell_event_coverage": [],
    }
    for row in rows:
        analog = _forecast_view(row, analog_top_k)
        baseline = row["all_prior_windows_baseline"]
        actual = row["actual_outcome"]

        for threshold, actual_key in (("M5_plus", "count_m5_plus"), ("M6_plus", "count_m6_plus")):
            observed = int(actual[actual_key] > 0)
            analog_p = float(analog[f"weighted_fraction_of_windows_with_{threshold.lower()}"])
            baseline_p = float(baseline[f"weighted_fraction_of_windows_with_{threshold.lower()}"])
            differences[f"{threshold}_brier"].append(
                (analog_p - observed) ** 2 - (baseline_p - observed) ** 2
            )

        for threshold in ("M4_plus", "M5_plus", "M6_plus"):
            actual_count = float(actual[f"count_{threshold.lower()}"])
            analog_count = float(analog["expected_counts_per_outcome_window"][threshold])
            baseline_count = float(baseline["expected_counts_per_outcome_window"][threshold])
            differences[f"{threshold}_count_mae"].append(
                abs(analog_count - actual_count) - abs(baseline_count - actual_count)
            )

            actual_delay = actual["hours_to_first_by_magnitude"][threshold.removesuffix("_plus").lower()]
            analog_delay = analog["time_to_first_event_hours"][threshold]["weighted_median"]
            baseline_delay = baseline["time_to_first_event_hours"][threshold]["weighted_median"]
            differences[f"{threshold}_timing_mae_hours"].append(
                abs(float(analog_delay) - float(actual_delay))
                - abs(float(baseline_delay) - float(actual_delay))
                if actual_delay is not None and analog_delay is not None and baseline_delay is not None
                else None
            )

        actual_cells = actual["spatial_cell_counts"]
        actual_total = sum(actual_cells.values())
        if actual_total:
            analog_cells = {item["cell"] for item in analog["most_common_followup_1deg_cells"][:5]}
            baseline_cells = {item["cell"] for item in baseline["most_common_followup_1deg_cells"][:5]}
            analog_coverage = sum(count for cell, count in actual_cells.items() if cell in analog_cells) / actual_total
            baseline_coverage = sum(count for cell, count in actual_cells.items() if cell in baseline_cells) / actual_total
            differences["top5_cell_event_coverage"].append(analog_coverage - baseline_coverage)
        else:
            differences["top5_cell_event_coverage"].append(None)
    return differences


def _bootstrap_uncertainty(
    rows: list[dict[str, Any]],
    *,
    analog_top_k: int | None,
    block_length: int,
    replicates: int,
    seed: int,
) -> dict[str, Any]:
    differences = _paired_metric_differences(rows, analog_top_k=analog_top_k)
    return {
        metric: _block_bootstrap_mean_difference(
            values,
            block_length=block_length,
            replicates=replicates,
            seed=seed + index,
        )
        for index, (metric, values) in enumerate(differences.items())
    }


def _evaluate_rows(
    rows: list[dict[str, Any]],
    *,
    analog_top_k: int | None,
    bootstrap_block_length: int = 12,
    bootstrap_replicates: int = 1000,
    bootstrap_seed: int = 192,
) -> dict[str, Any]:
    def analog_view(row: dict[str, Any]) -> dict[str, Any]:
        return _forecast_view(row, analog_top_k)

    observed_m5 = [int(row["actual_outcome"]["count_m5_plus"] > 0) for row in rows]
    observed_m6 = [int(row["actual_outcome"]["count_m6_plus"] > 0) for row in rows]
    analog_m5 = [float(analog_view(row)["weighted_fraction_of_windows_with_m5_plus"]) for row in rows]
    baseline_m5 = [float(row["all_prior_windows_baseline"]["weighted_fraction_of_windows_with_m5_plus"]) for row in rows]
    analog_m6 = [float(analog_view(row)["weighted_fraction_of_windows_with_m6_plus"]) for row in rows]
    baseline_m6 = [float(row["all_prior_windows_baseline"]["weighted_fraction_of_windows_with_m6_plus"]) for row in rows]

    actual_counts = {
        threshold: [float(row["actual_outcome"][f"count_{threshold.lower()}"]) for row in rows]
        for threshold in ("M4_plus", "M5_plus", "M6_plus")
    }
    expected_counts = {
        threshold: {
            "analog": [
                float(analog_view(row)["expected_counts_per_outcome_window"][threshold])
                for row in rows
            ],
            "baseline": [
                float(row["all_prior_windows_baseline"]["expected_counts_per_outcome_window"][threshold])
                for row in rows
            ],
        }
        for threshold in ("M4_plus", "M5_plus", "M6_plus")
    }
    score_m5_analog, score_m5_baseline = _brier(analog_m5, observed_m5), _brier(baseline_m5, observed_m5)
    score_m6_analog, score_m6_baseline = _brier(analog_m6, observed_m6), _brier(baseline_m6, observed_m6)

    return {
        "evaluation_window_count": len(rows),
        "binary_event_scores": {
            "M5_plus": {
                "analog_brier_score": score_m5_analog,
                "all_prior_windows_brier_score": score_m5_baseline,
                "analog_brier_skill_vs_baseline": _skill(score_m5_analog, score_m5_baseline),
            },
            "M6_plus": {
                "analog_brier_score": score_m6_analog,
                "all_prior_windows_brier_score": score_m6_baseline,
                "analog_brier_skill_vs_baseline": _skill(score_m6_analog, score_m6_baseline),
            },
        },
        "count_error": {
            threshold: {
                "analog_mae": _mae(expected_counts[threshold]["analog"], actual_counts[threshold]),
                "all_prior_windows_mae": _mae(expected_counts[threshold]["baseline"], actual_counts[threshold]),
            }
            for threshold in ("M4_plus", "M5_plus", "M6_plus")
        },
        "timing_error": {
            threshold: {
                "analog": _timing_errors(rows, threshold, top_k=analog_top_k, forecast_key="analog_forecast"),
                "all_prior_windows": _timing_errors(rows, threshold),
            }
            for threshold in ("M4_plus", "M5_plus", "M6_plus")
        },
        "location_coverage": {
            "analog_top_5_cells": _spatial_coverage(rows, top_k=analog_top_k, forecast_key="analog_forecast"),
            "all_prior_top_5_cells": _spatial_coverage(rows),
        },
        "block_bootstrap_uncertainty": _bootstrap_uncertainty(
            rows,
            analog_top_k=analog_top_k,
            block_length=bootstrap_block_length,
            replicates=bootstrap_replicates,
            seed=bootstrap_seed,
        ),
    }


def walk_forward_analog_backtest(
    *,
    history_geojson: Path,
    start_issue: datetime,
    end_issue: datetime | None = None,
    lookback_days: int = 7,
    outcome_days: int = 7,
    step_days: int = 30,
    top_k: int = 20,
    minimum_prior_windows: int = 50,
    stride_days: int | None = None,
    bootstrap_block_length: int = 12,
    bootstrap_replicates: int = 1000,
    bootstrap_seed: int = 192,
) -> dict[str, Any]:
    """Evaluate analog evidence on sequential held-out issue windows."""
    if start_issue.tzinfo is None:
        raise ValueError("start_issue must be timezone-aware")
    if end_issue is not None and end_issue.tzinfo is None:
        raise ValueError("end_issue must be timezone-aware")
    if min(lookback_days, outcome_days, step_days, top_k, minimum_prior_windows) < 1:
        raise ValueError("all day, top-k, and minimum-window arguments must be at least 1")
    if step_days < outcome_days:
        raise ValueError("step_days must be at least outcome_days so evaluation windows do not overlap")
    if bootstrap_block_length < 1 or bootstrap_replicates < 1:
        raise ValueError("bootstrap block length and replicate count must be at least 1")
    stride = stride_days if stride_days is not None else lookback_days + outcome_days
    if stride < lookback_days + outcome_days:
        raise ValueError("stride_days must be at least lookback_days + outcome_days")

    with history_geojson.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    metadata = payload.get("metadata") or {}
    history_meta = metadata.get("quake_lab_history") or {}
    raw_end = history_meta.get("end_time")
    if not raw_end:
        raise ValueError("historical catalog metadata must include end_time")
    data_end = datetime.fromisoformat(str(raw_end).replace("Z", "+00:00"))
    if data_end.tzinfo is None:
        raise ValueError("historical catalog end_time must be timezone-aware")
    data_end = data_end.astimezone(timezone.utc)

    events, declared_start = _load_geojson(history_geojson)
    if declared_start is None:
        raise ValueError("historical catalog metadata must include start_time")
    history_start = declared_start.astimezone(timezone.utc)
    events.sort(key=lambda item: (item["time"], item["event_id"]))
    event_times = [item["time"] for item in events]

    first_issue = start_issue.astimezone(timezone.utc)
    last_complete_issue = data_end - timedelta(days=outcome_days)
    requested_last_issue = end_issue.astimezone(timezone.utc) if end_issue else last_complete_issue
    if requested_last_issue > last_complete_issue:
        raise ValueError("end_issue is later than the last issue with a fully observed outcome window")
    if requested_last_issue < first_issue:
        raise ValueError("end_issue must not be earlier than start_issue")

    lookback = timedelta(days=lookback_days)
    horizon = timedelta(days=outcome_days)
    candidate_stride = timedelta(days=stride)
    issue_step = timedelta(days=step_days)

    # Precompute every historical pre-window signature and its later outcome
    # exactly once. Per-issue filtering below still enforces the strict cutoff.
    historical_windows: list[dict[str, Any]] = []
    candidate_start = history_start
    latest_candidate_start = requested_last_issue - lookback - lookback - horizon
    while candidate_start <= latest_candidate_start:
        candidate_end = candidate_start + lookback
        outcome_end = candidate_end + horizon
        pre_events = _interval(events, event_times, candidate_start, candidate_end)
        followup_events = _interval(events, event_times, candidate_end, outcome_end)
        historical_windows.append({
            "start": candidate_start,
            "end": candidate_end,
            "outcome_end": outcome_end,
            "signature": _signature(pre_events, candidate_start, lookback_days),
            "afterward": _outcome(followup_events, candidate_end, outcome_end),
        })
        candidate_start += candidate_stride

    rows: list[dict[str, Any]] = []
    skipped = 0
    issue = first_issue
    while issue <= requested_last_issue:
        current_start = issue - lookback
        current_events = _interval(events, event_times, current_start, issue)
        current_signature = _signature(current_events, current_start, lookback_days)

        candidates = []
        for history_window in historical_windows:
            # Never allow the candidate's follow-up to touch the current
            # feature window or the held-out target window.
            if history_window["outcome_end"] > current_start:
                continue
            score = _signature_similarity(current_signature, history_window["signature"])
            candidates.append({
                "window_start_utc": history_window["start"].isoformat().replace("+00:00", "Z"),
                "window_end_utc": history_window["end"].isoformat().replace("+00:00", "Z"),
                "outcome_end_utc": history_window["outcome_end"].isoformat().replace("+00:00", "Z"),
                "similarity_score": round(score * 100.0, 3),
                "afterward": history_window["afterward"],
            })

        if len(candidates) < minimum_prior_windows:
            skipped += 1
            issue += issue_step
            continue

        candidates.sort(
            key=lambda item: (-item["similarity_score"], item["window_start_utc"])
        )
        # Every retained issue has at least minimum_prior_windows candidates.
        # Cap K choices at that common lower bound so sensitivity cohorts are
        # comparable across every issue and decade split.
        effective_top_k = min(top_k, minimum_prior_windows)
        k_values = sorted({
            min(requested_k, minimum_prior_windows)
            for requested_k in (10, 20, 50, effective_top_k)
        })
        forecasts_by_k = {
            k: _build_analog_prediction_view(
                candidates[:k], similarity_weighted=True
            )
            for k in k_values
        }
        analog_forecast = forecasts_by_k[effective_top_k]
        analog_forecasts_by_top_k = {
            str(k): _compact_forecast(view)
            for k, view in forecasts_by_k.items()
            if k != effective_top_k
        }
        historical_baseline = _build_analog_prediction_view(
            candidates, similarity_weighted=False
        )
        actual_events = _interval(events, event_times, issue, issue + horizon)
        actual = _outcome(actual_events, issue, issue + horizon)

        rows.append({
            "issue_time_utc": issue.isoformat().replace("+00:00", "Z"),
            "current_window_start_utc": current_start.isoformat().replace("+00:00", "Z"),
            "latest_eligible_prior_outcome_end_utc": current_start.isoformat().replace("+00:00", "Z"),
            "current_m4_plus_count": len(current_events),
            "eligible_prior_windows": len(candidates),
            "evaluated_top_k": effective_top_k,
            "selected_analogs": [
                {
                    "window_start_utc": item["window_start_utc"],
                    "window_end_utc": item["window_end_utc"],
                    "outcome_end_utc": item["outcome_end_utc"],
                    "similarity_score": item["similarity_score"],
                }
                for item in candidates[:effective_top_k][:5]
            ],
            "analog_forecast": analog_forecast,
            "analog_forecasts_by_top_k": analog_forecasts_by_top_k,
            "all_prior_windows_baseline": historical_baseline,
            "actual_outcome": actual,
        })
        issue += issue_step

    if not rows:
        raise ValueError(
            "no evaluation windows met the minimum prior-history requirement; "
            "move start_issue later or lower minimum_prior_windows"
        )

    effective_top_k = min(top_k, minimum_prior_windows)
    summary = _evaluate_rows(
        rows,
        analog_top_k=effective_top_k,
        bootstrap_block_length=bootstrap_block_length,
        bootstrap_replicates=bootstrap_replicates,
        bootstrap_seed=bootstrap_seed,
    )
    summary.update({
        "skipped_for_insufficient_prior_windows": skipped,
        "issue_step_days": step_days,
        "lookback_days": lookback_days,
        "outcome_days": outcome_days,
        "candidate_stride_days": stride,
        "analog_top_k": effective_top_k,
        "minimum_prior_windows": minimum_prior_windows,
        "bootstrap_block_length": bootstrap_block_length,
        "bootstrap_replicates": bootstrap_replicates,
        "bootstrap_seed": bootstrap_seed,
    })

    top_k_values = sorted({
        int(key)
        for row in rows
        for key in row["analog_forecasts_by_top_k"]
    } | {effective_top_k})
    top_k_sensitivity = {
        str(k): _evaluate_rows(
            rows,
            analog_top_k=k,
            bootstrap_block_length=bootstrap_block_length,
            bootstrap_replicates=bootstrap_replicates,
            bootstrap_seed=bootstrap_seed,
        )
        for k in top_k_values
    }

    period_groups: dict[str, list[dict[str, Any]]] = {}
    all_years = [
        datetime.fromisoformat(row["issue_time_utc"].replace("Z", "+00:00")).year
        for row in rows
    ]
    last_year = max(all_years)
    for row, year in zip(rows, all_years):
        decade_start = (year // 10) * 10
        label = f"{decade_start}-{min(decade_start + 9, last_year)}"
        period_groups.setdefault(label, []).append(row)
    period_splits = {
        label: _evaluate_rows(
            group,
            analog_top_k=effective_top_k,
            bootstrap_block_length=bootstrap_block_length,
            bootstrap_replicates=bootstrap_replicates,
            bootstrap_seed=bootstrap_seed,
        )
        for label, group in period_groups.items()
    }

    return {
        "model": "origin_time_only_walk_forward_sequence_analog_backtest",
        "is_strict_first_publication_time_backtest": False,
        "is_operational_forecast": False,
        "data_scope": "USGS Japan rectangle, reported magnitude M4.0+",
        "history_path": str(history_geojson),
        "history_start_time_utc": history_start.isoformat().replace("+00:00", "Z"),
        "history_data_end_time_utc": data_end.isoformat().replace("+00:00", "Z"),
        "evaluation_start_issue_utc": first_issue.isoformat().replace("+00:00", "Z"),
        "evaluation_end_issue_utc": rows[-1]["issue_time_utc"],
        "historical_windows_precomputed": len(historical_windows),
        "summary": summary,
        "period_splits": period_splits,
        "top_k_sensitivity": top_k_sensitivity,
        "evaluation_rows": rows,
        "warnings": [
            "Candidate analog windows and their follow-up both end before each held-out issue time; the evaluated outcome window is not used for analog selection.",
            "The historical USGS snapshot may include later magnitude/location revisions because original first-publication timestamps are unavailable.",
            "Historical catalog completeness and magnitude reporting vary by year; results may reflect catalog changes as well as seismicity.",
            "Similarity weights are hand-selected. Positive skill on this dataset alone would not establish general predictive skill.",
            "Location-cell coverage measures retrospective overlap only; it is not a predicted epicenter or an operational risk map.",
            "Research evaluation only; not an official warning and not for safety or evacuation decisions.",
        ],
    }
