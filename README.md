# QUAKE-LAB

An open research project for earthquake activity analysis and forecast evaluation.

> Important: Earthquakes cannot currently be predicted reliably by exact time, location, and magnitude. QUAKE-LAB is an experimental research system, not an earthquake-warning service. Its outputs must never be used to make safety, evacuation, or travel decisions.

## Initial scope

The first implementation provides:
- Retrieval of GeoJSON events from the USGS FDSN Event Web Service.
- Configurable Japan-area or global queries.
- Normalized event records with UTC timestamps and source identifiers.
- Deduplicated local GeoJSON and CSV storage.
- Descriptive daily activity summaries.
- Network-independent unit tests.
- An hourly GitHub Actions collector that stores source data in the repository and attaches run outputs as artifacts.

The USGS catalog is a standardized starting point, but it is not a complete substitute for the Japan Meteorological Agency (JMA) catalog, particularly for small domestic earthquakes. QUAKE-LAB also archives unique JMA Atom-feed bulletins as original XML, preserving each message ID, source URL, retrieval time, and content hash. Supported JMA earthquake bulletins (VXSE52, VXSE53, VXSE61) are parsed into event observations linked by Head/EventID; cancellation bulletins are retained as cancellation observations. Other message types remain archived but are not coerced into earthquake records.

## Quick start

Requires Python 3.11 or newer. Runtime code uses only the Python standard library.

    python -m pip install -e ".[dev]"
    quake-lab collect --days 30 --region japan
    quake-lab collect --days 7 --region global
    quake-lab collect-jma --feed long-term
    python -m unittest discover -s tests -v

Default outputs:
- data/raw/usgs_events.geojson
- data/raw/jma/index.json and data/raw/jma/messages/*.xml
- data/raw/jma/event_observations.json
- data/processed/events.csv
- reports/latest_summary.json

Use --help to see all options. Local manual runs write to the same data paths. The scheduled GitHub workflow commits new or revised source records to the repository so the archive survives between clean runners; unchanged polls do not create data commits.

## Research principles

1. Separate observations, derived features, hypotheses, and forecasts.
2. Preserve source IDs, source URLs, retrieval times, and UTC event times.
3. Never treat a detected anomaly as proof of an impending earthquake.
4. Compare every proposed model against simple baselines.
5. Use chronological holdouts and prevent data leakage.
6. Report uncertainty, missing data, false alarms, and unsuccessful experiments.
7. Do not publish actionable earthquake alerts from experimental models.

## Documentation

- Research plan: docs/RESEARCH_PLAN.md
- Data sources and limitations: docs/DATA_SOURCES.md
- Development record: docs/WORK_LOG.md
- Change history: CHANGELOG.md

## Status

Early development. The current release collects USGS event records, archives JMA XML bulletins, and extracts a limited set of JMA hypocenter/magnitude observations. Historical catalog reconstruction, full JMA message coverage, and forecast evaluation remain under development.
