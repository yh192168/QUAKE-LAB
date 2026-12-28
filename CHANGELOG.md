# Changelog

## [0.19.6] - 2026-12-27
- Report exact property names, top-level feature fields, and geometry changes between overlapping historical/recent catalog snapshots.
- Count property changes outside tracked scientific fields to avoid hiding unclassified snapshot differences.

## [0.19.5] - 2026-12-27
- Audit field-level differences between overlapping historical and rolling-recent USGS catalog features.
- Summarize magnitude, magnitude type, depth, epicenter, origin-time, and status differences without inferring a dated revision timeline.

## [0.19.4] - 2026-12-27
- Add recent/baseline magnitude-band counts, proportions, and total-variation distance to expose distribution shifts near the M4+ catalog floor.
- Add CLI output and synthetic tests; make no completeness correction or magnitude-scale conversion.

## [0.19.3] - 2026-12-27
- Add deterministic moving-block bootstrap 95% intervals for recent-minus-baseline daily event-rate differences.
- Expose bootstrap replicate count, block length, and seed; keep these intervals separate from exact-test p-values and FDR-adjusted q-values.

## [0.19.2] - 2026-12-27
- Add per-stratum 24-hour event-count dispersion diagnostics (active bins, maximum bin count, and Fano factor) for recent and baseline windows.
- Show the descriptive Fano comparison in flagged CLI rows without changing statistical p-values or q-values.

## [0.19.1] - 2026-12-27
- Report recent and baseline USGS magnitude-type composition, including total-variation distance, to expose catalog mix changes that can affect threshold comparisons.
- Print magnitude-type composition diagnostics in the activity-scan CLI; no magnitude-scale conversion is applied.

## [0.19.0] - 2026-12-27
- Add a retrospective USGS M4+ activity-rate scan across Japan-area grid cells, depth bands, and magnitude thresholds.
- Compare unequal recent/baseline windows using an exact conditional binomial test and Benjamini–Yekutieli q-value adjustment.
- Record input hashes, source merge statistics, window definitions, exclusions, and scan artifacts in the hourly collection workflow.

## [0.18.1] - 2026-12-27
- Extend revision-audit reports with duplicate-version, observation-order, and first-known timestamp integrity diagnostics.
- Report request-start and first-known timestamp field coverage to track provenance maturity.
- Reject malformed GeoJSON properties and non-boolean observation-time flags with clear validation errors.

## [0.18.0] - 2026-12-27
- Record USGS request-start, poll-completion, and first-known timestamped observation times for each distinct feature revision.
- Add revision-log hash/coverage audit and point-in-time catalog reconstruction that excludes unknown-time and post-cutoff versions.
- Extend scheduled USGS polling from 7 to 30 days to improve capture of later revisions; add audit/snapshot artifacts to collection runs.

## [0.17.0] - 2026-12-27
- Add paired moving-block bootstrap intervals for analog-minus-baseline Brier, count, timing, and spatial-coverage differences.
- Expose block length, replicate count, and deterministic seed in the walk-forward analog backtest CLI.

## [0.16.0] - 2026-12-27
- Add chronological walk-forward performance splits by decade.
- Add analog top-k sensitivity evaluations for 10, 20, and 50 historical windows where available.
- Extend spatial evaluation with top-five cell precision and evaluation-window hit rate.

## [0.15.0] - 2026-12-27
- Add chronological walk-forward evaluation for similarity-weighted historical sequence analogs.
- Compare analog evidence with an equal-weight all-prior-window baseline using Brier scores, count MAE, conditional timing MAE, and held-out spatial-cell coverage.
- Add a scheduled GitHub Actions workflow and documented first-publication-time/catalog-revision limitations.


## [0.14.0] - 2026-12-27
- Add similarity-weighted historical follow-up summaries with expected magnitude counts, time-to-first-event distributions, daily/JST-hour profiles, and 1-degree spatial cells.
- Compare the analog cohort with an equal-weight all-history reference and report effective sample size.
- Label weighted historical frequencies explicitly as descriptive fractions, not calibrated future-event probabilities.


## [0.13.0] - 2026-12-27
- Add similarity-weighted historical follow-up outcome distributions as a separate analog evidence stream.
- Report weighted M4+/M5+/M6+ counts, time-to-first-event ranges, daily/JST-hour timing profiles, and historical 1-degree follow-up cells.
- Compare the analog-weighted outcomes with an equal-weight all-history baseline and report effective sample size.

## [0.12.0] - 2026-12-27
- Add 24-bin Japan Standard Time hour-of-day signature to retrospective sequence analog scoring.
- Report the median delay to the first follow-up event and each analog's first observed follow-up time.

## [0.11.0] - 2026-12-27
- Improve historical analog similarity with a 1-degree epicenter grid distribution.
- Include current and matched-window epicenter centroids and observed event coordinates.
- Compare post-window outcomes for the selected analogs against all eligible historical windows.

## [0.10.0] - 2026-12-27
- Add historical USGS Japan M4+ catalog backfill from 1973 onward.
- Add retrospective sequence analog search with explicit feature similarity, top historical matches, and observed post-window event records.
- Add command-line tools and GitHub Actions workflows for historical data acquisition, recurring analog reports, and tests.


## [0.9.0] - 2026-12-27
- Add experimental USGS-only regional and magnitude-stratified aggregate count forecasts, including daily horizon buckets.
- Add regional-forecast CLI and offline tests. Outputs remain explicitly non-operational and non-predictive for individual events.


All notable project changes are recorded here. Detailed implementation notes and test outcomes are kept in docs/WORK_LOG.md.

## [0.8.0] - 2026-12-26

### Added
- Conservative JMA/USGS cross-agency candidate generation using configurable origin-time and epicentral-distance gates.
- Candidate reports include source IDs/URLs, time and distance differences, descriptive magnitude/depth differences, review scores, and ambiguity flags.
- Explicitly prohibit automatic event merging; collection attaches the review report as a workflow artifact.
- Add offline tests for candidate gates, ambiguity, ordering, invalid records, and source-preserving behavior.

## [0.7.4] - 2026-12-26

### Added
- Per-source retrieval-latency sample count, median, 95th percentile, maximum, and retrieval-before-origin count.

## [0.7.3] - 2026-12-26

### Added
- Per-source audit summaries for missing values, invalid time/magnitude values, coordinate completeness, magnitude-type distributions, magnitude bins, and annual event counts.
- Year-by-magnitude breakdowns split by source to avoid masking agency-specific catalog differences.

## [0.7.2] - 2026-12-26

### Added
- Build a current-view JMA event catalog by selecting the latest bulletin state per JMA EventID.
- Apply latest cancellations to the current view while preserving the full append-only observation archive.
- Synchronize JMA rows into the normalized catalog while preserving USGS rows as separate source records.
- Add offline tests for JMA revisions, cancellation/reinstatement, missing origin times, and source-row replacement.

## [0.7.1] - 2026-12-26

### Fixed
- Parse current JMA data-kind codes from official XML filenames when Head/InfoKind is descriptive text.
- Accept slash-terminated ISO 6709 coordinates used by current JMA XML.
- Preserve codes for unsupported JMA products and bump the parser version to reprocess archived messages without re-downloading them.

### Added
- Collection workflow now runs the normalized-catalog audit and attaches its JSON report to each collection artifact.

## [0.7.0] - 2026-12-26

### Added
- Normalized-catalog audit covering required fields, duplicate and conflicting source/event keys, numeric and timestamp validity, coordinate ranges, and retrieval latency.
- Catalog coverage summaries by UTC year and year-by-magnitude bin, alongside magnitude-type and depth distributions.
- Catalog origin-time coverage, yearly counts, magnitude-type counts, magnitude bins, and depth summary statistics.
- `quake-lab audit` command with JSON report output and CI help smoke check.
- Explicit no-data result and warnings that internal quality checks do not establish catalog detection completeness.
- Offline tests for valid catalogs, empty inputs, duplicates, missing values, malformed timestamps, coordinate errors, future event times, retrieval ordering, and depth outliers.


## [0.6.0] - 2026-12-26

### Added
- Matched-mean Poisson plug-in benchmark for every eligible Gamma-Poisson forecast window.
- Side-by-side Brier and count negative-log scores on identical issue windows.
- CLI output and JSON report identify which baseline scored lower for each proper scoring rule.
- Explicit statement that the comparison isolates rate uncertainty/overdispersion and does not demonstrate forecast skill.

### Fixed
- Stricter validation of observed counts and distribution parameters in the negative-binomial and Poisson scoring functions.

## [0.5.0] - 2026-12-26

### Added
- Rolling-origin Gamma-Poisson baseline for aggregate event-count probabilities.
- Time-aware input snapshots that exclude post-issue catalog revisions and legacy records with unknown observation time.
- Configurable issue schedule, lookback, forecast horizon, event magnitude threshold, region bounds, prior, and minimum training-event threshold.
- Proper probabilistic scoring with Brier score and negative log predictive probability, plus expected-count MAE.
- Backtest report records the SHA-256 of its source revision archive.
- Offline tests for event filters, probability calculations, incomplete windows, and revision leakage.

### Fixed
- Collection workflow now commits and uploads the append-only USGS event-revision log, so time-aware backtests can use persistent source-observation history.
- CI checks the backtest CLI help command.

## [0.4.0] - 2026-12-26

### Added
- JMA event-observation extraction for data-kind codes VXSE52, VXSE53, and VXSE61.
- Separate earthquake linkage key (Head/EventID) and bulletin provenance (Atom entry ID).
- UTC-normalized origin/report times, hypocenter place, ISO 6709 coordinate parsing, depth conversion, and magnitude extraction.
- Cancellation observations for Head/InfoType=取消.
- Versioned, idempotent event-observation archive that can reprocess existing raw XML when the parser version changes.
- Offline tests for supported message parsing, unknown values, cancellation semantics, and collector integration.

### Fixed
- USGS pagination now uses a short or empty final page as the termination signal instead of trusting the mutable catalog-reported count.

## [0.3.1] - 2026-12-26

### Fixed
- Persisted USGS and JMA source archives across clean GitHub Actions runners.
- Prevented no-op USGS and JMA polls from producing unnecessary data changes.
- Kept first retrieval timestamps stable for unchanged catalog events.
- Added a push-triggered offline test workflow and CLI smoke checks.
- Serialized scheduled collection runs and enabled the workflow to commit its research data.

## [0.3.0] - 2026-12-26

### Added
- Complete USGS offset pagination for queries returning more than 20,000 events.
- Event-type filtering to earthquake records.
- Validation of event coordinates, origin times, and magnitudes before normalization.
- Response-size and pagination safety limits.
- Offline tests for paginated result assembly and malformed catalog records.

### Changed
- Collection summaries now include pages fetched and catalog-reported totals.

## [0.2.0] - 2026-12-26

### Added
- JMA high-frequency and long-term Atom feed reader.
- Deduplicated archival of original JMA XML bulletins with content hashes and retrieval timestamps.
- Resumable per-message index and collection-run history.
- quake-lab collect-jma CLI command.
- Offline tests for Atom parsing, URL validation, malformed feeds, and archive deduplication.
- Hourly GitHub Actions collection of JMA long-term bulletins.

### Changed
- GitHub Actions now runs tests, collects USGS events, archives JMA messages, and uploads all raw artifacts.

## [0.1.1] - 2026-12-26

### Added
- Event-level retrieval timestamp in normalized CSV output.
- Request start time, retrieval time, and exact query URL in collection summaries.
- Automated unit-test step before scheduled or manually triggered catalog collection.

## [0.1.0] - 2026-12-26

### Added
- Initial Python package and command-line collector.
- USGS FDSN GeoJSON ingestion for Japan-area and global queries.
- Event normalization to a stable UTC schema.
- Deduplicated raw GeoJSON and normalized CSV storage.
- Descriptive daily activity summary.
- Unit tests for query construction, normalization, storage, and summary logic.
- Research plan, source limitations, and append-only work-log policy.
- Scheduled and manually triggered GitHub Actions workflow with run artifacts.

### Not included
- No official warning or safety decision capability.
