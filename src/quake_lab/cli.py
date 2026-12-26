"""Command-line interface for the QUAKE-LAB prototype."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys

from quake_lab.analysis import daily_summary
from quake_lab.collectors.usgs import build_query_url, fetch_geojson, normalize_features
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
    collect.add_argument("--csv-path", type=Path, default=Path("data/processed/events.csv"))
    collect.add_argument("--summary-path", type=Path, default=Path("reports/latest_summary.json"))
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
    payload = fetch_geojson(url, timeout=args.timeout)
    retrieved_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    records = normalize_features(payload)
    for record in records:
        record["retrieved_at_utc"] = retrieved_at

    raw_total = merge_geojson(args.raw_path, payload)
    csv_total = upsert_csv(args.csv_path, records)
    summary = daily_summary(read_csv(args.csv_path))
    summary.update({
        "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "request_started_at_utc": started.isoformat().replace("+00:00", "Z"),
        "retrieved_at_utc": retrieved_at,
        "query_url": url,
        "source": "USGS FDSN Event Web Service",
        "query_region": args.region,
        "query_days": args.days,
        "query_min_magnitude": args.min_magnitude,
        "received_this_run": len(records),
        "stored_raw_events": raw_total,
        "stored_normalized_events": csv_total,
    })
    write_json(args.summary_path, summary)

    print(f"Received: {len(records)} events")
    print(f"Stored:   {csv_total} normalized events")
    print(f"Summary:  {args.summary_path}")
    if len(records) >= 20000:
        print("WARNING: API result reached the 20,000-event limit; this time window may be truncated.", file=sys.stderr)
    print("This report is descriptive only; it does not predict earthquakes.")
    return 0


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        if args.command == "collect":
            return run_collect(args)
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    parser.error("unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
