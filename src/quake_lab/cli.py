"""Command-line interface for the QUAKE-LAB prototype."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys

from quake_lab.analysis import daily_summary
from quake_lab.collectors.jma import collect_feed
from quake_lab.collectors.usgs import build_query_url, fetch_geojson_pages, normalize_features
from quake_lab.storage import merge_geojson, read_csv, upsert_csv, write_json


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

    jma = subparsers.add_parser(
        "collect-jma",
        help="archive new JMA earthquake/volcano XML bulletins without re-downloading old messages",
    )
    jma.add_argument("--feed", choices=("long-term", "high-frequency"), default="long-term")
    jma.add_argument("--timeout", type=int, default=30)
    jma.add_argument("--max-items", type=int, default=None)
    jma.add_argument("--data-dir", type=Path, default=Path("data/raw/jma"))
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


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        if args.command == "collect":
            return run_collect(args)
        if args.command == "collect-jma":
            return run_collect_jma(args)
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    parser.error("unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
