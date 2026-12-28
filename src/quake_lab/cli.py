"""Command-line interface for the QUAKE-LAB prototype."""

from __future__ import annotations

import argparse
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys

from quake_lab.analysis import daily_summary
from quake_lab.research.backtest import rolling_origin_backtest
from quake_lab.research.analog_backtest import walk_forward_analog_backtest
from quake_lab.research.availability import audit_revision_log, build_as_of_catalog, read_revision_log
from quake_lab.research.activity_scan import (
    load_geojson_feature_collection,
    merge_usgs_catalogs,
    scan_activity_rates,
)
from quake_lab.research.catalog_audit import audit_catalog_rows
from quake_lab.research.crossmatch import generate_crossmatch_candidates
from quake_lab.research.regional_forecast import regional_magnitude_forecast
from quake_lab.research.sequence_analogs import sequence_analog_search
from quake_lab.research.jma_catalog import normalize_jma_observations
from quake_lab.collectors.jma import collect_feed
from quake_lab.collectors.usgs import build_query_url, build_query_url_range, fetch_geojson_pages, normalize_features
from quake_lab.storage import merge_geojson, read_csv, replace_source_rows, upsert_csv, write_json


def _parse_aware_datetime(value: str) -> datetime:
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("datetime must be ISO 8601") from exc
    if result.tzinfo is None:
        raise argparse.ArgumentTypeError("datetime must include a UTC offset or Z")
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="quake-lab",
        description="Collect and summarize public earthquake catalog data.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    collect = subparsers.add_parser("collect", help="download USGS events and update local data")
    collect.add_argument("--days", type=int, default=30, help="look-back window in days (default: 30)")
    collect.add_argument("--region", choices=("japan", "global"), default="japan")
    collect.add_argument("--min-magnitude", type=float, default=None)
    collect.add_argument("--timeout", type=int, default=30)
    collect.add_argument("--raw-path", type=Path, default=Path("data/raw/usgs_events.geojson"))
    collect.add_argument("--revision-path", type=Path, default=Path("data/raw/usgs_event_revisions.jsonl"))
    collect.add_argument("--csv-path", type=Path, default=Path("data/processed/events.csv"))
    collect.add_argument("--summary-path", type=Path, default=Path("reports/latest_summary.json"))

    history = subparsers.add_parser(
        "collect-history",
        help="download a historical USGS Japan M4+ catalog snapshot for retrospective research",
    )
    history.add_argument("--start-time", type=_parse_aware_datetime, required=True)
    history.add_argument("--end-time", type=_parse_aware_datetime, default=None)
    history.add_argument("--min-magnitude", type=float, default=4.0)
    history.add_argument("--timeout", type=int, default=60)
    history.add_argument("--output", type=Path, default=Path("data/raw/usgs_historical_japan_m4.geojson"))

    jma = subparsers.add_parser(
        "collect-jma",
        help="archive new JMA earthquake/volcano XML bulletins without re-downloading old messages",
    )
    jma.add_argument("--feed", choices=("long-term", "high-frequency"), default="long-term")
    jma.add_argument("--timeout", type=int, default=30)
    jma.add_argument("--max-items", type=int, default=None)
    jma.add_argument("--data-dir", type=Path, default=Path("data/raw/jma"))

    sync_jma = subparsers.add_parser(
        "sync-jma-catalog",
        help="rebuild current JMA event rows from the archived bulletin observations",
    )
    sync_jma.add_argument(
        "--observations-path",
        type=Path,
        default=Path("data/raw/jma/event_observations.json"),
    )
    sync_jma.add_argument(
        "--csv-path",
        type=Path,
        default=Path("data/processed/events.csv"),
    )

    crossmatch = subparsers.add_parser(
        "crossmatch-candidates",
        help="generate manual-review candidates between JMA and USGS rows without merging them",
    )
    crossmatch.add_argument(
        "--csv-path", type=Path, default=Path("data/processed/events.csv")
    )
    crossmatch.add_argument(
        "--output", type=Path, default=Path("reports/crossmatch_candidates.json")
    )
    crossmatch.add_argument("--max-time-seconds", type=float, default=120.0)
    crossmatch.add_argument("--max-distance-km", type=float, default=75.0)

    backtest = subparsers.add_parser(
        "backtest",
        help="evaluate a stationary event-rate baseline using time-correct historical catalog snapshots",
    )
    backtest.add_argument("--revision-path", type=Path, default=Path("data/raw/usgs_event_revisions.jsonl"))
    backtest.add_argument("--start-date", type=date.fromisoformat, required=True, help="first forecast issue date (UTC)")
    backtest.add_argument("--end-date", type=date.fromisoformat, default=None, help="last forecast issue date (UTC); defaults to the latest completed horizon")
    backtest.add_argument("--data-through", type=date.fromisoformat, default=None, help="latest date with outcome data; defaults to current UTC date/time")
    backtest.add_argument("--lookback-days", type=int, default=365)
    backtest.add_argument("--horizon-days", type=int, default=7)
    backtest.add_argument("--step-days", type=int, default=None, help="spacing between issue dates; defaults to horizon-days")
    backtest.add_argument("--minimum-training-events", type=int, default=5)
    backtest.add_argument("--min-magnitude", type=float, default=4.0)
    backtest.add_argument("--min-latitude", type=float, default=20.0)
    backtest.add_argument("--max-latitude", type=float, default=50.0)
    backtest.add_argument("--min-longitude", type=float, default=120.0)
    backtest.add_argument("--max-longitude", type=float, default=155.0)
    backtest.add_argument("--prior-shape", type=float, default=0.5)
    backtest.add_argument("--prior-rate-days", type=float, default=30.0)
    backtest.add_argument("--output", type=Path, default=Path("reports/backtest.json"))

    regional = subparsers.add_parser(
        "regional-forecast",
        help="estimate aggregate USGS event counts by coarse region and magnitude bin",
    )
    regional.add_argument("--csv-path", type=Path, default=Path("data/processed/events.csv"))
    regional.add_argument("--lookback-days", type=int, default=7)
    regional.add_argument("--horizon-days", type=int, default=7)
    regional.add_argument("--output", type=Path, default=Path("reports/regional_forecast.json"))

    analogs = subparsers.add_parser(
        "sequence-analogs",
        help="compare the latest USGS activity window with historical windows and inspect what followed",
    )
    analogs.add_argument("--history-path", type=Path, default=Path("data/raw/usgs_historical_japan_m4.geojson"))
    analogs.add_argument("--current-csv", type=Path, default=Path("data/processed/events.csv"))
    analogs.add_argument("--lookback-days", type=int, default=7)
    analogs.add_argument("--outcome-days", type=int, default=7)
    analogs.add_argument("--top-k", type=int, default=20)
    analogs.add_argument("--output", type=Path, default=Path("reports/sequence_analogs.json"))

    analog_backtest = subparsers.add_parser(
        "backtest-analogs",
        help="evaluate similarity-weighted follow-up analysis on chronological held-out windows",
    )
    analog_backtest.add_argument("--history-path", type=Path, default=Path("data/raw/usgs_historical_japan_m4.geojson"))
    analog_backtest.add_argument("--start-date", type=date.fromisoformat, default=date(2000, 1, 1))
    analog_backtest.add_argument("--end-date", type=date.fromisoformat, default=None)
    analog_backtest.add_argument("--lookback-days", type=int, default=7)
    analog_backtest.add_argument("--outcome-days", type=int, default=7)
    analog_backtest.add_argument("--step-days", type=int, default=30)
    analog_backtest.add_argument("--top-k", type=int, default=20)
    analog_backtest.add_argument("--minimum-prior-windows", type=int, default=50)
    analog_backtest.add_argument("--bootstrap-block-length", type=int, default=12)
    analog_backtest.add_argument("--bootstrap-replicates", type=int, default=1000)
    analog_backtest.add_argument("--bootstrap-seed", type=int, default=192)
    analog_backtest.add_argument("--output", type=Path, default=Path("reports/analog_backtest.json"))

    audit = subparsers.add_parser(
        "audit",
        help="audit normalized catalog consistency and coverage indicators",
    )
    audit.add_argument("--csv-path", type=Path, default=Path("data/processed/events.csv"))
    audit.add_argument("--output", type=Path, default=Path("reports/catalog_audit.json"))

    revision_audit = subparsers.add_parser(
        "revision-audit",
        help="audit USGS revision observation times and optionally write a point-in-time catalog",
    )
    revision_audit.add_argument(
        "--revision-path",
        type=Path,
        default=Path("data/raw/usgs_event_revisions.jsonl"),
    )
    revision_audit.add_argument(
        "--as-of",
        type=_parse_aware_datetime,
        default=None,
        help="point-in-time cutoff (default: current UTC time)",
    )
    revision_audit.add_argument(
        "--snapshot-output",
        type=Path,
        default=Path("reports/usgs_asof_latest.geojson"),
    )
    revision_audit.add_argument(
        "--output",
        type=Path,
        default=Path("reports/revision_availability_audit.json"),
    )

    activity_scan = subparsers.add_parser(
        "activity-scan",
        help="screen retrospective USGS earthquake-rate changes by region, depth, and magnitude",
    )
    activity_scan.add_argument(
        "--history-path",
        type=Path,
        default=Path("data/raw/usgs_historical_japan_m4.geojson"),
    )
    activity_scan.add_argument(
        "--recent-path",
        type=Path,
        default=Path("data/raw/usgs_events.geojson"),
    )
    activity_scan.add_argument("--as-of", type=_parse_aware_datetime, default=None)
    activity_scan.add_argument("--recent-days", type=int, default=30)
    activity_scan.add_argument("--baseline-days", type=int, default=365)
    activity_scan.add_argument("--min-magnitude", type=float, default=4.0)
    activity_scan.add_argument("--grid-degrees", type=float, default=2.0)
    activity_scan.add_argument("--minimum-baseline-events", type=int, default=5)
    activity_scan.add_argument("--fdr-level", type=float, default=0.05)
    activity_scan.add_argument("--bootstrap-replicates", type=int, default=500)
    activity_scan.add_argument("--bootstrap-block-days", type=int, default=7)
    activity_scan.add_argument("--bootstrap-seed", type=int, default=192)
    activity_scan.add_argument(
        "--output",
        type=Path,
        default=Path("reports/activity_scan.json"),
    )
    return parser


def run_collect(args: argparse.Namespace) -> int:
    if args.days < 1:
        raise ValueError("--days must be at least 1")
    if args.timeout < 1:
        raise ValueError("--timeout must be at least 1")

    started = datetime.now(timezone.utc)
    url = build_query_url(
        days=args.days,
        region=args.region,
        min_magnitude=args.min_magnitude,
        end=started,
    )
    payload = fetch_geojson_pages(url, timeout=args.timeout)
    retrieved_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    records = normalize_features(payload)
    for record in records:
        record["retrieved_at_utc"] = retrieved_at

    raw_total = merge_geojson(
        args.raw_path,
        payload,
        observed_at_utc=retrieved_at,
        request_started_at_utc=started.isoformat().replace("+00:00", "Z"),
        revision_path=args.revision_path,
    )
    csv_total = upsert_csv(args.csv_path, records)
    summary = daily_summary(read_csv(args.csv_path))
    pagination = (payload.get("metadata") or {}).get("quake_lab_pagination", {})
    summary.update({
        "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "request_started_at_utc": started.isoformat().replace("+00:00", "Z"),
        "retrieved_at_utc": retrieved_at,
        "query_url": url,
        "revision_log": str(args.revision_path),
        "source": "USGS FDSN Event Web Service",
        "query_region": args.region,
        "query_days": args.days,
        "query_min_magnitude": args.min_magnitude,
        "received_this_run": len(records),
        "pages_fetched": pagination.get("pages_fetched", 1),
        "catalog_reported_total": pagination.get("reported_total"),
        "stored_raw_events": raw_total,
        "stored_normalized_events": csv_total,
    })
    write_json(args.summary_path, summary)

    print(f"Received: {len(records)} events")
    print(f"Pages:    {summary['pages_fetched']}")
    print(f"Stored:   {csv_total} normalized events")
    print(f"Summary:  {args.summary_path}")
    print("This report is descriptive only; it does not predict earthquakes.")
    return 0


def run_collect_history(args: argparse.Namespace) -> int:
    if args.timeout < 1:
        raise ValueError("--timeout must be at least 1")
    end_time = args.end_time or datetime.now(timezone.utc)
    url = build_query_url_range(
        start=args.start_time,
        end=end_time,
        region="japan",
        min_magnitude=args.min_magnitude,
    )
    payload = fetch_geojson_pages(url, timeout=args.timeout)
    retrieved_at = datetime.now(timezone.utc)
    metadata = dict(payload.get("metadata") or {})
    metadata["quake_lab_history"] = {
        "start_time": args.start_time.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "end_time": end_time.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "region": "japan",
        "min_magnitude": args.min_magnitude,
        "retrieved_at_utc": retrieved_at.isoformat().replace("+00:00", "Z"),
        "record_count": len(payload.get("features", [])),
        "note": "Historical catalog retrieval time is not the original publication/availability time.",
    }
    payload["metadata"] = metadata
    write_json(args.output, payload)
    pagination = metadata.get("quake_lab_pagination", {})
    print(f"Historical USGS events: {len(payload['features'])}")
    print(f"Pages fetched: {pagination.get('pages_fetched', 1)}")
    print(f"Interval: {metadata['quake_lab_history']['start_time']} to {metadata['quake_lab_history']['end_time']}")
    print(f"Snapshot: {args.output}")
    print("This is a retrospective origin-time catalog, not a record of when each event first became known.")
    return 0


def run_collect_jma(args: argparse.Namespace) -> int:
    if args.timeout < 1:
        raise ValueError("--timeout must be at least 1")
    if args.max_items is not None and args.max_items < 1:
        raise ValueError("--max-items must be at least 1")

    result = collect_feed(
        feed=args.feed,
        data_dir=args.data_dir,
        timeout=args.timeout,
        max_items=args.max_items,
    )
    print(f"Feed entries: {result['feed_entries']}")
    print(f"New bulletins archived: {result['new_messages']}")
    print(f"Already archived: {result['already_archived']}")
    print(f"New event observations: {result['new_event_observations']}")
    print(f"Total event observations: {result['total_event_observations']}")
    print(f"Event table: {result['event_observations_path']}")
    print(f"Index: {result['index_path']}")
    if result["failures"]:
        print(f"Download/parsing failures: {len(result['failures'])}", file=sys.stderr)
        for failure in result["failures"]:
            print(f"- {failure['message_id']}: {failure['error']}", file=sys.stderr)
        return 2
    print("Supported JMA earthquake bulletins were parsed into source-linked event observations; unsupported message types remain archived only.")
    return 0


def run_sync_jma_catalog(args: argparse.Namespace) -> int:
    if not args.observations_path.is_file():
        raise FileNotFoundError(
            f"JMA observation archive does not exist: {args.observations_path}"
        )
    with args.observations_path.open("r", encoding="utf-8") as handle:
        archive = json.load(handle)
    if not isinstance(archive, dict) or not isinstance(archive.get("observations"), list):
        raise ValueError("JMA observation archive has an unsupported structure")

    result = normalize_jma_observations(archive["observations"])
    total = replace_source_rows(
        args.csv_path,
        source="JMA",
        records=result["records"],
    )
    print(f"JMA bulletin observations: {result['source_observation_count']}")
    print(f"Unique JMA EventIDs: {result['unique_event_count']}")
    print(f"Active JMA events: {result['active_event_count']}")
    print(f"Latest cancellations excluded: {result['cancelled_event_count']}")
    print(f"Missing origin times excluded: {result['missing_origin_time_count']}")
    print(f"Total normalized catalog rows: {total}")
    print(f"Normalized catalog: {args.csv_path}")
    print("USGS and JMA records remain separate source rows; cross-source matching is not inferred.")
    return 0


def run_crossmatch_candidates(args: argparse.Namespace) -> int:
    if not args.csv_path.is_file():
        raise FileNotFoundError(f"normalized catalog CSV does not exist: {args.csv_path}")
    result = generate_crossmatch_candidates(
        read_csv(args.csv_path),
        max_time_difference_seconds=args.max_time_seconds,
        max_distance_km=args.max_distance_km,
    )
    result["input_file"] = str(args.csv_path)
    result["output_file"] = str(args.output)
    result["generated_at_utc"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    write_json(args.output, result)
    print(f"JMA rows with valid time/coordinates: {result['jma_records_with_valid_time_and_coordinates']}")
    print(f"USGS rows with valid time/coordinates: {result['usgs_records_with_valid_time_and_coordinates']}")
    print(f"Candidate pairs: {result['candidate_pair_count']}")
    print(f"Ambiguous candidate pairs: {result['ambiguous_candidate_pair_count']}")
    print(f"JMA rows without candidates: {result['jma_records_without_candidates']}")
    print(f"USGS rows without candidates: {result['usgs_records_without_candidates']}")
    print(f"Report: {args.output}")
    print("Manual review only: no source records were merged or changed.")
    return 0


def run_backtest(args: argparse.Namespace) -> int:
    if args.lookback_days < 1 or args.horizon_days < 1:
        raise ValueError("lookback and horizon must be at least 1 day")
    step_days = args.horizon_days if args.step_days is None else args.step_days
    if step_days < 1:
        raise ValueError("--step-days must be at least 1")

    now = datetime.now(timezone.utc)
    if args.data_through is None:
        data_through = now
    else:
        data_through = datetime.combine(
            args.data_through,
            time.max,
            tzinfo=timezone.utc,
        )
    end_date = args.end_date or (data_through.date() - timedelta(days=args.horizon_days))
    result = rolling_origin_backtest(
        revision_path=args.revision_path,
        start_date=args.start_date,
        end_date=end_date,
        lookback_days=args.lookback_days,
        horizon_days=args.horizon_days,
        step_days=step_days,
        min_magnitude=args.min_magnitude,
        min_latitude=args.min_latitude,
        max_latitude=args.max_latitude,
        min_longitude=args.min_longitude,
        max_longitude=args.max_longitude,
        minimum_training_events=args.minimum_training_events,
        data_through=data_through,
        prior_shape=args.prior_shape,
        prior_rate_days=args.prior_rate_days,
    )

    digest = hashlib.sha256(args.revision_path.read_bytes()).hexdigest()
    result["source_revision_file"] = str(args.revision_path)
    result["source_revision_sha256"] = digest
    result["generated_at_utc"] = now.isoformat().replace("+00:00", "Z")
    result["output_file"] = str(args.output)
    write_json(args.output, result)

    print(f"Forecast windows: {result['forecast_count']}")
    print(f"Skipped incomplete windows: {result['skipped_incomplete_windows']}")
    print(f"Skipped insufficient-training windows: {result['skipped_insufficient_training_windows']}")
    print(f"Mean Brier score (Gamma-Poisson): {result['mean_brier_score_any_event']:.6f}")
    print(f"Mean count NLL (Gamma-Poisson): {result['mean_negative_log_predictive_probability']:.6f}")
    comparison = result["model_comparison"]
    poisson = comparison["poisson_plugin"]
    print(f"Mean Brier score (Poisson plug-in): {poisson['mean_brier_score_any_event']:.6f}")
    print(f"Mean count NLL (Poisson plug-in): {poisson['mean_count_negative_log_score']:.6f}")
    print(f"Lower Brier score: {comparison['lower_brier_score']}")
    print(f"Lower count log score: {comparison['lower_count_log_score']}")
    print(f"Report: {args.output}")
    print("This is an experimental aggregate-rate baseline, not an earthquake warning or exact prediction.")
    return 0


def run_regional_forecast(args: argparse.Namespace) -> int:
    if not args.csv_path.is_file():
        raise FileNotFoundError(f"normalized catalog CSV does not exist: {args.csv_path}")
    now = datetime.now(timezone.utc)
    result = regional_magnitude_forecast(
        csv_path=args.csv_path,
        issue_time=now,
        lookback_days=args.lookback_days,
        horizon_days=args.horizon_days,
    )
    result["input_file"] = str(args.csv_path)
    result["output_file"] = str(args.output)
    result["generated_at_utc"] = now.isoformat().replace("+00:00", "Z")
    write_json(args.output, result)
    print(f"USGS rows in lookback: {result['catalog_rows_in_lookback']}")
    print(f"Expected aggregate count: {result['expected_total_count']:.4f}")
    for item in result["strata"]:
        if item["observed_count"] or item["expected_event_count"] >= 0.05:
            print(
                f"{item['region']} / {item['magnitude_bin']}: "
                f"observed={item['observed_count']}, "
                f"expected={item['expected_event_count']:.4f}, "
                f"P(1+)={item['probability_one_or_more_events']:.3f}"
            )
    print(f"Report: {args.output}")
    print("Experimental aggregate statistics only; not an exact prediction or warning.")
    return 0


def run_sequence_analogs(args: argparse.Namespace) -> int:
    if not args.history_path.is_file():
        raise FileNotFoundError(
            f"historical USGS catalog does not exist: {args.history_path}; run collect-history first"
        )
    if not args.current_csv.is_file():
        raise FileNotFoundError(f"normalized current catalog does not exist: {args.current_csv}")
    now = datetime.now(timezone.utc)
    result = sequence_analog_search(
        history_geojson=args.history_path,
        current_csv=args.current_csv,
        issue_time=now,
        lookback_days=args.lookback_days,
        outcome_days=args.outcome_days,
        top_k=args.top_k,
    )
    result["history_sha256"] = hashlib.sha256(args.history_path.read_bytes()).hexdigest()
    result["current_catalog_sha256"] = hashlib.sha256(args.current_csv.read_bytes()).hexdigest()
    result["generated_at_utc"] = now.isoformat().replace("+00:00", "Z")
    result["output_file"] = str(args.output)
    write_json(args.output, result)
    print(f"Current USGS M4+ events: {result['current_window']['usgs_m4_plus_count']}")
    print(f"Historical candidate windows: {result['historical_catalog']['candidate_window_count']}")
    print(f"Selected analogs: {result['selected_analog_count']}")
    center = result["current_window"]["centroid"]
    print(f"Current-window observed centroid: {center['latitude']:.3f}, {center['longitude']:.3f}")
    summary = result["summary_of_afterward"]
    print(f"Sample status: {summary['sample_status']}")
    print(f"After-window median M4+ count: {summary['median_followup_m4_plus_count']}")
    print(f"After-window empirical fraction with M5+: {summary['fraction_with_m5_plus']}")
    print(f"Median hours to first follow-up M4+: {summary['median_hours_to_first_followup_m4_plus']}")
    baseline = result["all_historical_windows_baseline"]
    print(f"All-window baseline fraction with M5+: {baseline['fraction_with_m5_plus']}")
    analog_view = result["analog_prediction_view"]
    analog_baseline = result["all_historical_windows_prediction_baseline"]
    print(f"Analog evidence status: {analog_view['status']}")
    print(f"Similarity-weighted historical M5+ follow-up fraction in next {result['outcome_days']}d: {analog_view['weighted_fraction_of_windows_with_m5_plus']}")
    print(f"All-window historical M5+ follow-up fraction: {analog_baseline['weighted_fraction_of_windows_with_m5_plus']}")
    print(f"Analog effective sample size: {analog_view['effective_sample_size']}")
    expected = analog_view["expected_counts_per_outcome_window"]
    print(f"Analog expected counts: M4+={expected['M4_plus']}, M5+={expected['M5_plus']}, M6+={expected['M6_plus']}")
    first = analog_view["time_to_first_event_hours"]
    print("Historical analog weighted delay to first event (hours):")
    for threshold in ("M4_plus", "M5_plus", "M6_plus"):
        timing = first[threshold]
        print(
            f"  {threshold}: median={timing['weighted_median']}, "
            f"p10-p90={timing['weighted_p10_p90']}, "
            f"windows_with_event={timing['windows_with_event']}"
        )
    print("Historical analog expected M4+ counts by follow-up day:")
    print("  " + ", ".join(
        f"day {index + 1}: {value}"
        for index, value in enumerate(analog_view["expected_count_by_day_after_window"])
    ))
    hour_profile = analog_view["expected_count_by_jst_hour"]
    top_hours = sorted(enumerate(hour_profile), key=lambda item: (-item[1], item[0]))[:3]
    print("Most represented follow-up hours (JST; historical only):")
    print("  " + ", ".join(f"{hour:02d}:00={value}" for hour, value in top_hours))
    print("Most common historical follow-up 1-degree cells:")
    for cell in analog_view["most_common_followup_1deg_cells"][:5]:
        print(
            f"  {cell['cell']} (center {cell['center_latitude']:.1f}, {cell['center_longitude']:.1f}): "
            f"expected={cell['expected_events_per_horizon']}, share={cell['share_of_weighted_followup_events']}"
        )
    unweighted_delta = result["baseline_comparison"]["top_analogs_minus_all_windows_m5_plus_fraction"]
    print(f"Unweighted top-k minus all-history M5+ fraction: {unweighted_delta}")
    weighted_delta = analog_view["difference_vs_all_historical_windows"]["weighted_fraction_of_windows_with_m5_plus"]
    print(f"Similarity-weighted minus all-history M5+ fraction: {weighted_delta}")
    print(f"Similarity-weighted M6+ historical fraction: {analog_view['weighted_fraction_of_windows_with_m6_plus']}")
    print(f"All-history M6+ fraction: {analog_baseline['weighted_fraction_of_windows_with_m6_plus']}")
    weighted_first = analog_view["time_to_first_event_hours"]
    print(f"Weighted median hours to first M5+: {weighted_first['M5_plus']['weighted_median']}")
    for analog in result["top_analogs"][:5]:
        largest = analog["afterward"]["largest_event"]
        largest_text = (
            f"M{largest['magnitude']:.1f} at {largest['time_utc']} "
            f"({largest['latitude']:.3f}, {largest['longitude']:.3f})"
            if largest else "no M4+ event in follow-up"
        )
        analog_center = analog["pre_event_centroid"]
        center_text = (
            f"pre-event centroid=({analog_center['latitude']:.3f}, {analog_center['longitude']:.3f}); "
            if analog_center else "pre-event centroid=unavailable; "
        )
        hour_score = analog["similarity_components"]["hour_of_day_pattern_jst"]
        first_followup = analog["afterward"]["events"][0] if analog["afterward"]["events"] else None
        first_text = (
            f"first follow-up M4+={first_followup['time_utc']}; "
            if first_followup else "no follow-up M4+; "
        )
        print(
            f"{analog['window_start_utc']} similarity={analog['similarity_score']:.1f}/100; "
            f"JST-hour-similarity={hour_score:.1f}; {center_text}{first_text}"
            f"largest afterward: {largest_text}"
        )
    print(f"Report: {args.output}")
    print("Historical analogs are not predictions; similarity scores are not probabilities.")
    return 0


def run_analog_backtest(args: argparse.Namespace) -> int:
    if not args.history_path.is_file():
        raise FileNotFoundError(
            f"historical USGS catalog does not exist: {args.history_path}; run collect-history first"
        )
    start_issue = datetime.combine(args.start_date, time.min, tzinfo=timezone.utc)
    end_issue = (
        datetime.combine(args.end_date, time.min, tzinfo=timezone.utc)
        if args.end_date else None
    )
    result = walk_forward_analog_backtest(
        history_geojson=args.history_path,
        start_issue=start_issue,
        end_issue=end_issue,
        lookback_days=args.lookback_days,
        outcome_days=args.outcome_days,
        step_days=args.step_days,
        top_k=args.top_k,
        minimum_prior_windows=args.minimum_prior_windows,
        bootstrap_block_length=args.bootstrap_block_length,
        bootstrap_replicates=args.bootstrap_replicates,
        bootstrap_seed=args.bootstrap_seed,
    )
    result["history_sha256"] = hashlib.sha256(args.history_path.read_bytes()).hexdigest()
    result["generated_at_utc"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    result["output_file"] = str(args.output)
    write_json(args.output, result)
    summary = result["summary"]
    print(f"Evaluation windows: {summary['evaluation_window_count']}")
    print(f"Skipped for insufficient history: {summary['skipped_for_insufficient_prior_windows']}")
    for threshold, scores in summary["binary_event_scores"].items():
        print(
            f"{threshold}: analog Brier={scores['analog_brier_score']}, "
            f"all-prior Brier={scores['all_prior_windows_brier_score']}, "
            f"skill={scores['analog_brier_skill_vs_baseline']}"
        )
    for threshold, scores in summary["count_error"].items():
        print(
            f"{threshold} count MAE: analog={scores['analog_mae']}, "
            f"all-prior={scores['all_prior_windows_mae']}"
        )
    for threshold, scores in summary["timing_error"].items():
        analog_timing = scores["analog"]
        baseline_timing = scores["all_prior_windows"]
        print(
            f"{threshold} first-event timing MAE: "
            f"analog={analog_timing['mean_absolute_error_hours']}h "
            f"(n={analog_timing['evaluated_windows']}), "
            f"all-prior={baseline_timing['mean_absolute_error_hours']}h "
            f"(n={baseline_timing['evaluated_windows']})"
        )
    for model, scores in summary["location_coverage"].items():
        print(
            f"{model} top-5 cell coverage: "
            f"{scores['fraction_of_observed_events_in_top_5_cells']} "
            f"(events={scores['observed_m4_plus_events_total']})"
        )
        print(
            f"{model} top-5 cell precision: {scores['cell_precision']} "
            f"(cell slots={scores['predicted_cell_slots']})"
        )
    print("Period split results:")
    for period, metrics in result["period_splits"].items():
        m5 = metrics["binary_event_scores"]["M5_plus"]
        m4_count = metrics["count_error"]["M4_plus"]
        print(
            f"  {period} (n={metrics['evaluation_window_count']}): "
            f"M5+ Brier analog={m5['analog_brier_score']}, "
            f"baseline={m5['all_prior_windows_brier_score']}; "
            f"M4+ count MAE analog={m4_count['analog_mae']}, "
            f"baseline={m4_count['all_prior_windows_mae']}"
        )
    print("Top-k sensitivity:")
    for k, metrics in result["top_k_sensitivity"].items():
        m5 = metrics["binary_event_scores"]["M5_plus"]
        m4_count = metrics["count_error"]["M4_plus"]
        print(
            f"  top-{k}: M5+ Brier analog={m5['analog_brier_score']}, "
            f"baseline={m5['all_prior_windows_brier_score']}; "
            f"M4+ count MAE analog={m4_count['analog_mae']}, "
            f"baseline={m4_count['all_prior_windows_mae']}"
        )
    print("Paired moving-block bootstrap: analog minus all-prior (negative favors analog for error/Brier; positive for coverage):")
    for metric, interval in summary["block_bootstrap_uncertainty"].items():
        print(
            f"  {metric}: mean={interval['mean_difference']}, "
            f"95%CI={interval['ci_95']}, paired={interval['windows_with_paired_value']}, "
            f"block={interval['block_length']}"
        )
    print(f"Report: {args.output}")
    print("Retrospective origin-time evaluation only; not a strict first-publication-time or operational forecast.")
    return 0


def run_activity_scan(args: argparse.Namespace) -> int:
    if not args.history_path.is_file():
        raise FileNotFoundError(
            f"historical USGS catalog does not exist: {args.history_path}; run collect-history first"
        )
    if not args.recent_path.is_file():
        raise FileNotFoundError(
            f"recent USGS catalog does not exist: {args.recent_path}; run collect first"
        )

    historical = load_geojson_feature_collection(args.history_path)
    recent = load_geojson_feature_collection(args.recent_path)
    features, merge_stats = merge_usgs_catalogs(historical, recent)

    generated_ms = (recent.get("metadata") or {}).get("generated")
    source_generated_at = None
    try:
        if generated_ms is not None and not isinstance(generated_ms, bool):
            source_generated_at = datetime.fromtimestamp(
                float(generated_ms) / 1000.0,
                tz=timezone.utc,
            )
    except (TypeError, ValueError, OverflowError, OSError):
        source_generated_at = None

    if args.as_of is not None:
        as_of = args.as_of.astimezone(timezone.utc)
        as_of_basis = "explicit --as-of cutoff"
    elif source_generated_at is not None:
        as_of = source_generated_at
        as_of_basis = "USGS recent-response metadata.generated"
    else:
        as_of = datetime.now(timezone.utc)
        as_of_basis = "local execution time; response metadata.generated unavailable"

    result = scan_activity_rates(
        features,
        as_of=as_of,
        recent_days=args.recent_days,
        baseline_days=args.baseline_days,
        minimum_magnitude=args.min_magnitude,
        grid_degrees=args.grid_degrees,
        minimum_baseline_events=args.minimum_baseline_events,
        fdr_level=args.fdr_level,
        bootstrap_replicates=args.bootstrap_replicates,
        bootstrap_block_days=args.bootstrap_block_days,
        bootstrap_seed=args.bootstrap_seed,
    )
    result["inputs"] = {
        "historical_catalog": {
            "path": str(args.history_path),
            "sha256": hashlib.sha256(args.history_path.read_bytes()).hexdigest(),
        },
        "recent_catalog": {
            "path": str(args.recent_path),
            "sha256": hashlib.sha256(args.recent_path.read_bytes()).hexdigest(),
            "usgs_metadata_generated_utc": (
                source_generated_at.isoformat().replace("+00:00", "Z")
                if source_generated_at else None
            ),
        },
        "merge": merge_stats,
        "as_of_basis": as_of_basis,
    }
    result["generated_at_utc"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    result["output_file"] = str(args.output)
    write_json(args.output, result)

    summary = result["summary"]
    quality = result["data_quality"]
    print(f"Activity scan status: {result['status']}")
    print(f"Analysis cutoff: {result['as_of_utc']} ({as_of_basis})")
    print(
        f"Recent / baseline events (M{args.min_magnitude:.1f}+): "
        f"{quality['recent_event_count']} / {quality['baseline_event_count']}"
    )
    snapshot_audit = merge_stats["snapshot_difference_audit"]
    magnitude_audit = snapshot_audit["magnitude"]
    print(
        "Historical/recent snapshot differences: "
        f"{snapshot_audit['events_with_any_feature_difference']} / "
        f"{snapshot_audit['overlapping_event_ids_compared']} overlapping IDs"
    )
    print(
        "  Magnitude values changed: "
        f"{magnitude_audit['changed_event_count']} "
        f"(>=0.1: {magnitude_audit['changed_by_at_least_0_1']}, "
        f">=0.5: {magnitude_audit['changed_by_at_least_0_5']}, "
        f">=1.0: {magnitude_audit['changed_by_at_least_1_0']})"
    )
    print(
        "  Magnitude type / depth / epicenter / status changes: "
        f"{snapshot_audit['magnitude_type_changed_event_count']} / "
        f"{snapshot_audit['depth']['changed_event_count']} / "
        f"{snapshot_audit['epicenter']['changed_event_count']} / "
        f"{snapshot_audit['status_changed_event_count']}"
    )
    property_differences = snapshot_audit["property_field_difference_counts"]
    if property_differences:
        print(
            "  Changed property names: "
            + ", ".join(f"{name}={count}" for name, count in sorted(property_differences.items()))
        )
    print(
        "  Geometry / top-level feature differences: "
        f"{snapshot_audit['geometry_difference_event_count']} / "
        f"{snapshot_audit['top_level_difference_event_count']}"
    )
    print(
        "  Events with untracked property changes: "
        f"{snapshot_audit['events_with_untracked_property_differences']}"
    )
    print(
        f"Strata tested: {quality['strata_tested']}; "
        f"skipped for sparse baseline: {quality['strata_skipped_for_low_baseline_count']}"
    )
    type_shift = quality["magnitude_type_total_variation_distance"]
    if type_shift is not None:
        print(f"Magnitude-type mix difference (total variation, 0-1): {type_shift:.3f}")
        for window in ("baseline", "recent"):
            mix = quality["magnitude_type_fractions_by_window"][window]
            print(
                f"  {window} magnitude types: "
                + ", ".join(f"{kind}={fraction:.1%}" for kind, fraction in sorted(mix.items()))
            )
    magnitude_shift = quality["magnitude_band_total_variation_distance"]
    if magnitude_shift is not None:
        print(f"Magnitude-bin mix difference (total variation, 0-1): {magnitude_shift:.3f}")
        for window in ("baseline", "recent"):
            distribution = quality["magnitude_band_fractions_by_window"][window]
            print(
                f"  {window} magnitude bins: "
                + ", ".join(f"{band}={fraction:.1%}" for band, fraction in distribution.items())
            )
    print(
        f"Significant after Benjamini-Yekutieli FDR {args.fdr_level:.3f}: "
        f"{summary['significant_strata']} "
        f"(increases={summary['significant_increase_strata']}, "
        f"decreases={summary['significant_decrease_strata']})"
    )
    flagged = [item for item in result["strata"] if item["significant_after_fdr"]]
    if not flagged:
        print("No tested stratum passed the selected FDR threshold; this is not proof of no unusual activity.")
    for item in flagged[:15]:
        ratio = item["rate_ratio_recent_vs_baseline"]
        ratio_text = f"{ratio:.2f}x" if ratio is not None else "undefined"
        baseline_fano = item["baseline_24h_dispersion"]["fano_factor"]
        recent_fano = item["recent_24h_dispersion"]["fano_factor"]
        dispersion_text = (
            f"Fano24h={baseline_fano:.2f}->{recent_fano:.2f}"
            if baseline_fano is not None and recent_fano is not None
            else "Fano24h=n/a"
        )
        interval = item["moving_block_bootstrap_rate_difference_ci_95_per_day"]
        print(
            f"- {item['scope_label']} / {item['depth_band']} / {item['magnitude_label']}: "
            f"{item['direction']}, rate ratio={ratio_text}, "
            f"counts={item['recent_count']}/{item['baseline_count']}, "
            f"q={item['fdr_q_value']:.4g}, {dispersion_text}, "
            f"rate-difference 95% block CI=[{interval[0]:.3f}, {interval[1]:.3f}]/day"
        )
    print(f"Report: {args.output}")
    print(
        "Fano24h is a descriptive sample-variance/mean ratio over 24-hour bins; "
        "it is not a significance test or a correction."
    )
    print(
        "The moving-block 95% interval is a separate uncertainty diagnostic; it "
        "does not replace the exact test or FDR-adjusted q-value."
    )
    print(
        "Snapshot differences are comparisons between two input files, not a dated revision history."
    )
    print(
        "Retrospective statistical screening only. Seismic clustering and catalog "
        "completeness can affect results; this is not an earthquake warning or prediction."
    )
    return 0


def run_revision_audit(args: argparse.Namespace) -> int:
    if not args.revision_path.is_file():
        raise FileNotFoundError(
            f"USGS revision log does not exist: {args.revision_path}; run collect first"
        )
    as_of = args.as_of or datetime.now(timezone.utc)
    result = audit_revision_log(args.revision_path, as_of=as_of)
    records = read_revision_log(args.revision_path)
    snapshot = build_as_of_catalog(records, as_of=as_of)
    write_json(args.snapshot_output, snapshot)
    result["snapshot_output"] = str(args.snapshot_output)
    result["report_generated_at_utc"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    result["as_of_snapshot_file_sha256"] = hashlib.sha256(
        args.snapshot_output.read_bytes()
    ).hexdigest()
    write_json(args.output, result)

    availability = result["as_of_snapshot"] or {}
    integrity = result["integrity"]
    provenance = result["provenance_field_coverage"]
    known_record_count = result["known_observation_timestamp_records"]
    print(f"Revision records: {result['revision_record_count']}")
    print(f"Unique event IDs: {result['unique_event_count']}")
    print(
        f"Known observation timestamps: {result['known_observation_timestamp_records']} "
        f"/ {result['revision_record_count']}"
    )
    print(f"Unknown-time legacy records: {result['unknown_observation_timestamp_records']}")
    print(f"Events with multiple versions: {result['events_with_multiple_recorded_versions']}")
    print(f"Revision-log integrity: {integrity['status']}")
    print(f"Integrity issue categories: {integrity['issue_category_count']}")
    for category in integrity["issue_categories"]:
        print(f"- {category}")
    print(
        "Duplicate event-version records: "
        f"{integrity['duplicate_event_version_records']}"
    )
    print(
        "Observation-time order regressions: "
        f"{integrity['observation_time_order_regressions']}"
    )
    print(
        "First-known timestamps not matching earliest observation: "
        f"{integrity['events_with_first_known_not_matching_earliest_observation']}"
    )
    print(
        "Request-start timestamp coverage: "
        f"{provenance['known_records_with_request_start_timestamp']} / {known_record_count}"
    )
    print(
        "First-known timestamp coverage: "
        f"{provenance['known_records_with_first_known_timestamp']} / {known_record_count}"
    )
    print(
        "Observation period: "
        f"{result['earliest_observed_at_utc']} to {result['latest_observed_at_utc']}"
    )
    print(f"Events in as-of snapshot: {availability.get('selected_event_versions', 0)}")
    print(f"As-of cutoff: {availability.get('as_of_utc')}")
    print(f"Snapshot: {args.snapshot_output}")
    print(f"Audit: {args.output}")
    print(
        "Availability means the first completed QUAKE-LAB poll that returned a feature; "
        "it is not the exact USGS publication time."
    )
    return 0


def run_audit(args: argparse.Namespace) -> int:
    if not args.csv_path.is_file():
        raise FileNotFoundError(f"normalized catalog CSV does not exist: {args.csv_path}")

    now = datetime.now(timezone.utc)
    result = audit_catalog_rows(
        read_csv(args.csv_path),
        generated_at=now,
    )
    result["input_file"] = str(args.csv_path)
    result["output_file"] = str(args.output)
    write_json(args.output, result)

    print(f"Catalog records: {result['record_count']}")
    print(f"Unique event keys: {result['unique_event_key_count']}")
    print(f"Duplicate rows: {result['duplicate_row_count']}")
    print(f"Conflicting duplicate rows: {result['conflicting_duplicate_row_count']}")
    print(f"Invalid identities: {result['invalid_identity_row_count']}")
    print(f"Invalid origin times: {result['validation']['invalid_origin_time_row_count']}")
    print(f"Invalid magnitudes: {result['validation']['invalid_magnitude_row_count']}")
    print(f"Audit report: {args.output}")
    print("This audit does not certify catalog detection completeness.")
    return 0


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        if args.command == "collect":
            return run_collect(args)
        if args.command == "collect-history":
            return run_collect_history(args)
        if args.command == "collect-jma":
            return run_collect_jma(args)
        if args.command == "sync-jma-catalog":
            return run_sync_jma_catalog(args)
        if args.command == "crossmatch-candidates":
            return run_crossmatch_candidates(args)
        if args.command == "backtest":
            return run_backtest(args)
        if args.command == "regional-forecast":
            return run_regional_forecast(args)
        if args.command == "sequence-analogs":
            return run_sequence_analogs(args)
        if args.command == "backtest-analogs":
            return run_analog_backtest(args)
        if args.command == "audit":
            return run_audit(args)
        if args.command == "revision-audit":
            return run_revision_audit(args)
        if args.command == "activity-scan":
            return run_activity_scan(args)
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    parser.error("unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
