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
- Append-only USGS event-revision archive for time-aware research.
- Catalog quality audit for normalized event records: missing fields, duplicate/conflicting IDs, invalid timestamps/coordinates, depth and magnitude distributions, and retrieval latency.
- Current-view JMA event catalog derived from bulletin revisions, with cancellations removed and original observations retained.
- Conservative JMA/USGS cross-agency candidate report for manual review; source rows are never automatically merged.
- Rolling-origin Gamma-Poisson evaluation with explicit leakage controls and a matched-mean Poisson plug-in benchmark.
- Network-independent unit tests.
- An hourly GitHub Actions collector that stores source data in the repository and attaches run outputs as artifacts.

The USGS catalog is a standardized starting point, but it is not a complete substitute for the Japan Meteorological Agency (JMA) catalog, particularly for small domestic earthquakes. QUAKE-LAB also archives unique JMA Atom-feed bulletins as original XML, preserving each message ID, source URL, retrieval time, and content hash. Supported JMA earthquake bulletins (VXSE52, VXSE53, VXSE61) are parsed into event observations linked by Head/EventID; cancellation bulletins are retained as cancellation observations. JMA's current XML puts the message-kind code in the filename, not necessarily in Head/InfoKind; the parser handles this and coordinate slash terminators. Other message types remain archived and classified by their filename code, but are not coerced into earthquake records.

## Quick start

Requires Python 3.11 or newer. Runtime code uses only the Python standard library.

    python -m pip install -e ".[dev]"
    quake-lab collect --days 30 --region japan
    quake-lab collect --days 7 --region global
    quake-lab collect-jma --feed long-term
    quake-lab sync-jma-catalog
    quake-lab crossmatch-candidates
    quake-lab audit
    quake-lab activity-scan
    quake-lab backtest --start-date 20XX-XX-XX --lookback-days 90 --horizon-days 7
    python -m unittest discover -s tests -v

Default outputs:
- data/raw/usgs_events.geojson
- data/raw/usgs_event_revisions.jsonl
- data/raw/jma/index.json and data/raw/jma/messages/*.xml
- data/raw/jma/event_observations.json
- data/processed/events.csv (USGS and JMA rows remain separate by source/event ID)
- reports/latest_summary.json
- reports/catalog_audit.json

Use --help to see all options. The audit command reads the normalized CSV and reports missingness, duplicate/conflicting event keys, malformed values, timestamp ordering, catalog time coverage, magnitude/depth distributions, and retrieval latency, with key completeness and magnitude/time summaries split by source. It measures internal consistency only: it cannot certify detection completeness or estimate how many earthquakes were missed. The backtest command forecasts aggregate event counts above a chosen magnitude within a fixed region and horizon; it is a statistical baseline, not a prediction of an individual earthquake. It uses only catalog versions observed by each historical issue time and excludes records whose observation time is unknown. Each eligible issue window compares a Gamma-Poisson posterior-predictive distribution with a Poisson plug-in using the exact same posterior-mean event count; this isolates the impact of rate uncertainty/overdispersion rather than changing the estimated average rate. Both are scored on identical windows with Brier and count negative-log scores. This comparison does not establish forecast skill. The initial historical import cannot be used as if it had been known years ago: meaningful rolling backtests require enough continuously collected, time-stamped history. The default minimum is five eligible training events per issue window. Local manual runs write to the same data paths. The scheduled GitHub workflow commits new or revised source records to the repository so the archive survives between clean runners; unchanged polls do not create data commits. Each collection run also executes the catalog audit and attaches reports/catalog_audit.json to that run's artifact, without committing a timestamp-changing report every hour.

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
- Activity-rate scan method: docs/ACTIVITY_RATE_SCAN.md
- Development record: docs/WORK_LOG.md
- Change history: CHANGELOG.md

## Status

Early development. The current release collects USGS event records, archives JMA XML bulletins, extracts selected JMA event observations, audits catalog and revision-log quality, and includes statistical baseline comparisons and a retrospective activity-rate screen. Forecast skill has not yet been demonstrated; continuous historical snapshots must accumulate before strict observed-as-of evaluation.

## Experimental regional and magnitude forecast

Run `quake-lab regional-forecast` to produce `reports/regional_forecast.json`. The report estimates aggregate counts over a configurable horizon, stratified by four coarse Japan-area boxes and USGS magnitude bins (M4.0–4.9, M5.0–5.9, M6.0+). It also provides a stationary expected count for each day in the horizon. The default lookback and horizon are both seven days.

This experimental mode deliberately uses USGS rows only: JMA rows are excluded to avoid unreviewed cross-agency double counting and mixing magnitude scales. A single explicit prior-shape budget is distributed across all 12 strata to avoid multiplying prior mass when the catalog is partitioned. The boxes are not epicenter predictions, daily buckets are not event-time predictions, and the report is not validated for safety decisions.

## Point-in-time USGS revision archive

The scheduled collector polls a rolling 30-day USGS Japan-area window hourly and appends each distinct event-feature version to `data/raw/usgs_event_revisions.jsonl`. Each new version records the poll start and completion times, content hash, and earliest known timestamped observation for the event.

Run `quake-lab revision-audit` to audit timestamp coverage and write a GeoJSON catalog containing only versions known by the current cutoff. The audit also checks duplicate event-version records, per-event observation-time ordering, conflicting or inaccurate first-known timestamps, negative update-to-capture delays, and coverage of request-start/first-known fields; its integrity section gives a clean/issues-detected status. Use `--as-of YYYY-MM-DDTHH:MM:SSZ` to reconstruct a historical QUAKE-LAB snapshot. Legacy records without retrieval times, records observed after the cutoff, missing origin times, and future-origin events are excluded.

The observation time is the completion of the first QUAKE-LAB poll that returned a version, not the exact instant USGS published it. The old multi-decade backfill has no event-level first-observation times and cannot be converted into a strict point-in-time history. See [the availability provenance methodology](docs/AVAILABILITY_PROVENANCE.md).

## Retrospective activity-rate scan

Run `quake-lab activity-scan` to compare recent USGS Japan-area M4.0+ event rates with the preceding baseline window. The default compares 30 recent days with the previous 365 days, stratified by the full Japan query rectangle, 2-degree grid cells, depth bands, and M4/M5/M6+ thresholds. Sparse strata are skipped rather than assigned unstable tests.

The test is an exact two-sided conditional binomial comparison of two Poisson-rate exposures. All tested strata receive Benjamini–Yekutieli q-values to account for multiple comparisons. Reports include input hashes, exact cutoff and windows, rate ratios, raw p-values, adjusted q-values, exclusions, significant increase/decrease counts, magnitude-type mix, magnitude-band distribution near the M4+ floor, per-stratum 24-hour dispersion (Fano factor), and a moving-block bootstrap 95% interval for the recent-minus-baseline daily-rate difference. The interval is a separate uncertainty diagnostic, not a replacement p-value or q-value. The default is 500 replicates with 7-day blocks and seed 192. The historical catalog is M4+, so the scan does not accept magnitude floors below 4.0. The report also compares overlapping event IDs between the historical and rolling-recent input files and summarizes differences in magnitude, magnitude type, depth, epicenter, origin time, and status. These are snapshot disagreements, not dated source revisions.

This is a retrospective comparison using the current-vintage USGS catalog; it is not a replay of what was available at past times. Earthquake clustering and catalog completeness can affect the test assumptions. A flagged rate difference is not a warning or evidence that a larger earthquake is imminent. See [the method and limitations](docs/ACTIVITY_RATE_SCAN.md).

## Walk-forward evaluation of the analog method

To check whether the historical follow-up patterns add value beyond an ordinary all-history baseline, run:

```sh
quake-lab backtest-analogs --start-date 2000-01-01 --step-days 30 --outcome-days 7 --top-k 20
```

The evaluation advances through historical issue dates. For every issue it only selects analog windows whose full historical follow-up ends before the current seven-day feature window begins, then scores the actual next seven days as held-out data. The report compares Brier scores for M5+/M6+, count MAE, conditional first-event timing error, and top-five spatial-cell coverage against an all-prior-window baseline. It also reports decade splits and top-10/20/50 sensitivity, so a result concentrated in one era or dependent on one neighbour count is visible. Paired moving-block bootstrap intervals (default 12 issue windows per block, 1,000 replicates) quantify uncertainty in analog-minus-baseline differences. See [the walk-forward method, first evaluation and limitations](docs/ANALOG_BACKTEST.md).

This is still an origin-time-only retrospective test: the historical USGS snapshot may include later catalog revisions because complete first-publication timestamps are unavailable for old records. It is not an operational forecast or safety warning.

## Historical sequence analog research

To build a retrospective USGS reference catalog for Japan (M4.0+, from 1973 onward):

```sh
quake-lab collect-history --start-time 1973-01-01T00:00:00Z --min-magnitude 4.0
```

Then compare the latest seven-day activity window with historical seven-day windows and inspect the events observed during the following seven days:

```sh
quake-lab sequence-analogs --lookback-days 7 --outcome-days 7 --top-k 20
```

The report is written to `reports/sequence_analogs.json`. It provides a 0–100 descriptive similarity score, a feature-level breakdown (including a 1-degree spatial grid and a 24-bin Japan Standard Time hour profile), observed pre-window centroids, and the actual historical follow-up events (times, reported magnitudes, coordinates, and depths). It also produces a separate similarity-weighted historical follow-up frequency view: M4+/M5+/M6+ count summaries, time-to-first-event distributions, daily/JST-hour profiles, and 1-degree cells where follow-up events were observed, compared with all eligible historical windows. The score is not a probability; the hourly profile does not predict an event hour, and historical locations/times are not predictions for the current sequence. This remains an exploratory prediction perspective, not a validated predictive model; it must be evaluated alongside other baselines and never treated as a stand-alone risk estimate. See [the method and limitations](docs/SEQUENCE_ANALOGS.md). The historical snapshot's retrieval time is not the original publication time of each earthquake, so it must not be used as a leakage-free forecast backtest.
