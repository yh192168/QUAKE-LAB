# Research plan

## Objective

Study whether public earthquake catalog data supports reproducible descriptions of seismic activity and whether carefully specified statistical models can improve probabilistic forecasts over transparent baselines.

The project does not claim that exact earthquake prediction is currently possible. No experimental output is an official warning, and no output should guide evacuation or other safety decisions.

## Research questions

1. How do event counts and magnitude distributions vary across time and geographic cells?
2. How much of an apparent change is explained by catalog completeness, sensor coverage, or revisions?
3. Do candidate rate models outperform a stationary-rate baseline on strictly future, held-out periods?
4. How stable are results across regions, magnitude thresholds, and time windows?
5. What false-alarm rates and calibration errors accompany any apparent forecast skill?

## Phases

### Phase 1 — ingestion and provenance
- Collect catalog records with stable source event IDs.
- Build a current-view JMA event table from successive bulletin observations, applying cancellations without discarding the raw archive.
- Keep source-specific event IDs separate until cross-catalog matching has been independently validated.
- Keep raw source responses separate from normalized records.
- Record retrieval time, event time, source URL, and data-source version where available.
- Detect duplicates, malformed records, and revisions.

### Phase 2 — quality control and descriptive analysis
- Run the normalized-catalog audit for missing values, duplicate/conflicting IDs, malformed timestamps and coordinates, magnitude-type changes, and retrieval latency.
- Review source-specific detection thresholds and catalog revisions; do not treat an internally clean file as proof of completeness.
- Compare catalog event counts under multiple magnitude thresholds.
- Produce daily/weekly counts and spatial summaries.
- Check catalog completeness before interpreting trends.

### Phase 3 — baseline models
- Establish stationary Poisson-rate and seasonal/count baselines where assumptions are defensible.
- Use explicit space/time bins and pre-specified target definitions.
- Report uncertainty intervals, not only point estimates.

### Phase 4 — candidate models and backtesting
- Add one model at a time.
- Split data chronologically; never randomly mix future events into training data.
- Tune parameters only on training/validation periods.
- Score untouched test periods with proper probabilistic metrics.
- Compare every candidate with the baselines and report all tested variants.

### Phase 5 — monitoring and reproducibility
- Automate collection only at a reasonable cadence.
- Preserve exact source responses and code version for each run.
- Track pipeline failures and catalog revisions.
- Keep a full work log and changelog.

## Evaluation requirements

A result is not evidence of forecast skill unless it:
- defines the forecast target, region, magnitude threshold, and time horizon in advance;
- uses only information available at the forecast issue time;
- is evaluated on data not used to select or tune the model;
- is compared with a baseline;
- reports calibration, uncertainty, false alarms, and missed events;
- is replicated on another period or region.

## Initial limitations

- The current collector uses the USGS global catalog filtered to a broad Japan rectangle.
- USGS coverage and magnitude reporting do not necessarily capture all small earthquakes in Japan.
- The first analysis is descriptive and is not a forecast model.
- JMA catalog/XML integration and source reconciliation remain open work.


## Phase 6 — time-aware statistical baseline

The initial benchmark is a stationary Gamma-Poisson event-rate model. For each historical issue date, the model is trained only on event versions observed by that issue time and whose origin times fall in the preceding lookback window. It estimates the probability distribution of the event count in a fixed, later horizon, for a predeclared geographic rectangle and magnitude threshold.

The report includes issue and target time windows, lookback length, magnitude threshold, geographic bounds, eligible training-event count, posterior expected event count, probability of at least one event, realized event count, Brier score for the binary any-event outcome, negative log predictive probability for the realized count, mean absolute error of expected counts, and SHA-256 of the exact event-revision input file.

A minimum training sample is required before a forecast window is scored. Target windows that have not fully elapsed are excluded. Source revisions observed after an issue date cannot enter that issue's model inputs. Legacy events imported before revision logging began have unknown observation times and remain excluded from historical model inputs.

This is only a baseline for aggregate catalog counts. It does not estimate the exact time, location, or magnitude of a future earthquake, and no operational warning should be derived from it. It must be compared with alternative baselines and evaluated on sufficient time-stamped data before any claim of skill.


### Benchmark comparison rule

The first backtest compares two predictive distributions using the same posterior-mean expected event count: (1) the Gamma-Poisson negative-binomial posterior predictive, which retains uncertainty in the event rate; and (2) a Poisson plug-in distribution that fixes the rate at that same posterior mean. This matched-mean design isolates the effect of rate uncertainty/overdispersion. Brier scores for at least one event and negative log scores for realized counts are computed on identical forecast windows. The expected-count MAE is necessarily identical between these two distributions because their means are matched; it is retained as a calibration reference, not as a model-selection criterion. Lower scores only identify which of these two baselines performed better on the evaluated sample and do not establish out-of-sample skill.


## Phase 7 — chronological analog evaluation

Evaluate whether similarity-weighted post-window outcomes add information beyond the equal-weight distribution from all eligible prior windows. At each issue time, historical analog pre-windows and their complete follow-up windows must both end before the current feature window begins. The target window begins at the issue time and is scored only after analog selection. Evaluation issue spacing must be at least the target horizon to avoid overlapping targets.

Report Brier scores for binary M5+/M6+ outcomes, mean absolute error for M4+/M5+/M6+ event counts, conditional first-event timing error by magnitude threshold, and top-five 1-degree-cell coverage for held-out M4+ locations. Compare every metric with the all-prior-window baseline computed at the same issue time. Retain per-issue rows and input hashes.

The present multi-decade USGS snapshot supports an origin-time-only retrospective evaluation, not strict first-publication-time replay. Historical magnitude and location revisions may have become available after the issue times being simulated. A positive score is preliminary only until archived first-seen event versions, independent periods, and external source comparisons are available.


## Phase 8 — event availability and point-in-time snapshots

- Preserve the beginning and completion time of each USGS polling request.
- Record each distinct source-feature version once, identified by the event ID and canonical SHA-256.
- Treat poll completion as the conservative project-observed availability time; do not substitute the USGS `updated` property for first publication.
- Keep legacy versions without a poll timestamp explicitly unknown.
- Reconstruct point-in-time catalogs by selecting the latest version observed no later than the issue time; exclude unknown-time versions, missing origin times, and origin times later than the cutoff.
- Audit the fraction of timestamped revisions, per-event version counts, origin-to-first-timestamped-observation lag, and USGS-updated-to-project-capture lag.
- Extend the rolling collection window to 30 days to observe more late revisions; track the coverage boundary and do not assume changes after the window are captured.
- Do not run or interpret a strict as-of backtest until the observed event history spans enough time to construct training and held-out windows. The current multi-decade historical backfill is not suitable for this test because its original observation times are unknown.

A point-in-time QUAKE-LAB catalog is still not a precise replay of the USGS publication stream. The request-start/completion interval bounds when the project retrieved a version; exact publication timestamps require a source-provided creation time or a continuous external archive.

## Phase 9 — retrospective activity-rate screening

- Compare two non-overlapping origin-time windows: a recent window and the immediately preceding baseline window.
- Keep the analysis on USGS M4.0+ events so the recent window is comparable with the historical M4+ reference catalog.
- Stratify by the Japan query rectangle, fixed spatial grid cells, all-depth totals, depth bands, and predeclared magnitude thresholds.
- Use an exact conditional binomial comparison of Poisson count exposures; account for unequal window duration rather than comparing raw counts.
- Require a minimum baseline count and report skipped strata.
- Apply Benjamini–Yekutieli adjustment across all tested strata; retain raw p-values, adjusted q-values, effect direction, and rate ratios.
- Record input-file hashes, cutoff semantics, catalog merge statistics, and all exclusion counts.
- Label the analysis as retrospective current-vintage catalog screening. Do not treat flags as earthquake warnings, exact-event predictions, or evidence of an impending larger event.

The exact conditional test assumes independent Poisson counts and a constant rate within each window. Earthquake sequences are clustered; aftershock dependence, catalog completeness changes, reporting practices, and later source revisions can invalidate simple-test assumptions. Multiple-testing correction does not repair those model limitations. Predeclare window lengths, grid size, magnitude thresholds, and the minimum sample before comparing runs.
