# Development work log

This file is append-only. Each development session records its date, objective, files changed, design decisions, commands/tests, outcomes, and unresolved work. Corrections must be added as a new entry rather than silently rewriting previous records.

## 2026-12-26 — Session 001: repository bootstrap

### Objective
Initialize QUAKE-LAB with a reproducible data-ingestion baseline and persistent development records.

### Repository state
- Repository: https://github.com/yh192168/QUAKE-LAB
- Default branch: main
- Initial state observed: empty repository.

### Files created
- README.md — project purpose, safety boundary, setup, and status.
- pyproject.toml — Python package metadata and CLI entry point.
- .gitignore — excludes local data outputs and Python artifacts.
- src/quake_lab/__init__.py — package initialization.
- src/quake_lab/collectors/usgs.py — USGS GeoJSON query, retrieval, and normalization.
- src/quake_lab/storage.py — deduplicated GeoJSON/CSV storage and atomic writes.
- src/quake_lab/analysis.py — descriptive UTC daily summaries.
- src/quake_lab/cli.py — collect command.
- tests/test_core.py — query, normalization, storage, and summary tests.
- docs/RESEARCH_PLAN.md — research questions and validation criteria.
- docs/DATA_SOURCES.md — source references and known limitations.
- docs/WORK_LOG.md — development log policy and this entry.
- CHANGELOG.md — initial change history.
- .github/workflows/collect.yml — scheduled/manual artifact collection.

### Design decisions
1. Use Python 3.11+ and the standard library for the first release to minimize installation complexity.
2. Start with the USGS FDSN GeoJSON service because it provides a documented, queryable event catalog with time and geographic filters.
3. Use a broad Japan bounding rectangle for the first query; it is explicitly not a tectonic boundary.
4. Preserve raw GeoJSON and normalized CSV separately; upsert by source and event identifier to avoid duplicate rows.
5. Normalize event timestamps to UTC.
6. Keep early analysis descriptive. No anomaly or statistical signal is labeled a precursor.
7. Plan JMA XML integration next. USGS coverage alone is not sufficient to claim completeness for small Japanese earthquakes.
8. GitHub Actions stores collection output as a workflow artifact; it does not commit generated data into the source repository.

### Verification
- Repository existence and write permission confirmed through GitHub.
- Official USGS FDSN API documentation reviewed for GeoJSON, time, geographic rectangle, magnitude, ordering, and request-limit parameters.
- Official JMA XML PULL documentation reviewed for feed cadence, temporary delays, and download-volume precautions.
- Unit tests are included but have not yet been executed in a local Python runtime during this bootstrap operation.

### Known limitations / next actions
- Execute the unit tests and fix any failures.
- Run one real USGS collection and inspect output and provenance.
- Add retrieval timestamps to each collection manifest.
- Implement JMA XML ingestion with message-ID caching.
- Add explicit catalog completeness and revision analysis before any candidate forecasting model.

## 2026-12-26 — Session 002: provenance and automated test gate

### Objective
Close a provenance gap found during review and make every scheduled/manual collection run execute the unit tests before querying the external catalog.

### Files changed
- src/quake_lab/storage.py — added retrieved_at_utc to the normalized CSV schema.
- src/quake_lab/cli.py — timestamps every newly retrieved record; summary now stores request start, retrieval time, and exact query URL.
- .github/workflows/collect.yml — added a unittest step before the collection step.
- docs/DATA_SOURCES.md — documented event-level and query-level provenance.

### Design decisions
1. Event origin time and data retrieval time are separate fields and must never be conflated.
2. Exact query URL and collection timestamps are stored in the summary so a run can be reconstructed.
3. CI tests run before any network collection; a test failure prevents that run from proceeding to collection.

### Verification and environment constraints
- Attempted to clone the public GitHub repository into the local execution container to run tests against the checked-in files.
- The clone did not start because the container could not resolve github.com (DNS/network unavailable). This is an environment/network limitation, not a test failure.
- The unit tests are committed and the workflow now runs them automatically. No successful test run has yet been observed; verification remains pending.

### Remaining work
- Inspect the first GitHub Actions run and repair any runtime or dependency issues it reports.
- Run one real collection and inspect the GeoJSON, CSV, and summary artifact.
- Add JMA XML ingestion with feed-ID caching and source-specific parsing tests.


## Commit audit — 2026-12-26

The following GitHub commits correspond to the implementation steps above. They are listed in creation order; all are on main.

### Session 001: initial files
- README.md — e61e834fd5a39653d9e900a3512846245798c2f4
- pyproject.toml — 22e050dfef67a97c69e9588d95030d2cc64b192c
- .gitignore — ec97a70fed4b1e4aa46a8e539cc6f77932bc5442
- src/quake_lab/__init__.py — 2df319d5e44a2782860c1f48a3fe5bb0fc211da2
- src/quake_lab/collectors/__init__.py — e26fd2cb51aa66624038cbb5befcd3e622391879
- src/quake_lab/collectors/usgs.py — 4aafb09a5f777e97288cb9212dff1dc3da4238a9
- src/quake_lab/storage.py — 22f3357709518e059ff4d3e35249ebd2a7bba799
- src/quake_lab/analysis.py — ebf64ad4a41ed51aa618e6dfef51eb762e07d5ab
- src/quake_lab/cli.py — 89703f802419201e7b402137d77a3aaed7559592
- tests/test_core.py — 4eb6922927bff58864dbeed232463d9412d85fd8
- docs/RESEARCH_PLAN.md — 0f214ca63d790df3cdd539d69b568f3925735aec
- docs/DATA_SOURCES.md — c2d0f7947cf0adfb729ed186771a1bd5706d5839
- docs/WORK_LOG.md (initial entry) — 7c76717fc43502e0eaa0a8d6eba0da364d7cac50
- CHANGELOG.md — 74e4df35ab8afbd82396db561a8ded76a3f2401a
- .github/workflows/collect.yml — 07180bc9565d1151fff2adf01a8e39f77323f3c1

### Session 002: provenance and test gate
- src/quake_lab/storage.py — 143afa4b86d98d80ba08d1d1255a63804dd2f3d2
- src/quake_lab/cli.py — 1ad3cde79c584ec1915ef03aace3a178d4f4f63c
- .github/workflows/collect.yml — bcbb0811a201f2de8e0d04e6caf1a81112e57d29
- docs/DATA_SOURCES.md — d2b62b9cdb0c07a88b1390a213ab8b0f6d92a4c4
- docs/WORK_LOG.md (Session 002 entry) — b7f87a7c0e1f604f72ac4b61a635d6da558439ee
- CHANGELOG.md — ffa59cab3096c6647617e9158c54a83049345ecf

### Actions status check
At the time of this audit, the GitHub connector returned no workflow run associated with the latest push commit. The workflow file is present and includes the unit-test step, but a successful Actions execution has not yet been verified.


## 2026-12-26 — Session 003: JMA XML bulletin archive

### Objective
Add the Japan Meteorological Agency's official PULL Atom feed as a second data source while avoiding repeated downloads and preserving original source documents.

### Files created
- src/quake_lab/collectors/jma.py — Atom feed parsing, JMA-host validation, bounded download, SHA-256 file naming, resumable XML archival, and append-only per-run indexing.
- tests/test_jma.py — offline tests for Atom parsing, invalid links, malformed feeds, deduplication, and resumability.

### Files changed
- src/quake_lab/cli.py — added collect-jma command with long-term/high-frequency feed selection, timeout and item-count controls.
- .github/workflows/collect.yml — changed schedule to hourly, added JMA long-term archival after tests and USGS collection, and uploads JMA raw messages as workflow artifacts.
- README.md — documented JMA archival and command usage.
- docs/DATA_SOURCES.md — documented official feed cadence, download policy, source-message/event distinction, and archive schema.
- docs/WORK_LOG.md — appended this session.

### Experiments and design decisions
1. Parsed Atom feeds by namespace-independent local tag names so namespace prefixes do not affect entry discovery.
2. Used the opaque Atom entry ID as the bulletin identity; filename is SHA-256 of that ID to avoid unsafe path characters.
3. Validated HTTPS and JMA-controlled hostnames before following bulletin links.
4. Applied hard response-size limits to feed and bulletin downloads.
5. Validated fetched XML before archiving it.
6. Persisted each bulletin and index entry immediately so interrupted runs can resume.
7. Kept JMA bulletins separate from earthquake events because multiple message types and revisions can refer to the same physical event.
8. Scheduled the long-term feed hourly, matching its documented update cycle and reducing unnecessary traffic.

### Verification
- Added offline unit tests with synthetic Atom and XML fixtures; no live JMA requests are required by the tests.
- Tests have not yet been executed in GitHub Actions or a local checkout. Do not mark the collector live-verified until the workflow passes.
- JMA PULL guide states the high-frequency feed updates each minute and retains at least ten minutes; long-term feed updates hourly and retains several days. It also warns about delayed feeds and access blocking at 10 GB/day or more.
- JMA technical materials page currently identifies XML format version 1.3 and shows updates through 2026-12-24. Parsing of individual message types remains deferred until sample/schema fixtures are incorporated.

### Remaining work
- Inspect actual JMA XML sample messages and implement type-aware event extraction.
- Test XML fixtures for earthquake information, hypocenter, origin time, magnitude, and intensity-only bulletins.
- Add event-to-bulletin provenance links without equating bulletin ID with earthquake ID.
- Run the complete test suite in GitHub Actions and inspect logs.


## 2026-12-26 — Session 004: USGS pagination and input validation

### Objective
Prevent silent catalog truncation when a query returns more than the USGS maximum of 20,000 records, and reject malformed numeric event data before it enters the normalized dataset.

### Files changed
- src/quake_lab/collectors/usgs.py — added 1-based offset pagination, response-size bounds, event-type filtering, pagination metadata, and coordinate/time/magnitude validation.
- src/quake_lab/cli.py — switched USGS collection to all-page retrieval and records page count/catalog total.
- tests/test_core.py — added pagination, query parameter, invalid coordinate, invalid magnitude, and API page-size tests.
- docs/DATA_SOURCES.md — documented the official page-size cap and offset behavior.
- docs/WORK_LOG.md — appended this session.

### Experiments and design decisions
1. Confirmed the official USGS API defines limit range 1–20,000 and a 1-based offset parameter.
2. Added sequential pages ordered by origin time ascending; the next offset advances by the actual number of records returned.
3. Stop conditions use a short page or the API-reported total count. A safety maximum of 10,000 pages prevents accidental unbounded loops.
4. De-duplicate by source event ID while combining pages.
5. Added eventtype=earthquake to exclude catalog entries that are not classified as earthquakes.
6. Validate coordinate ranges, finite numeric values, and timestamp range before normalization.

### Verification
- Added mocked pagination tests for two-page and short-page responses; tests are deterministic and do not require the USGS service.
- GitHub Actions remains the authoritative runtime test environment; no completed run is yet confirmed at the time of this log entry.

### Remaining work
- Add a spatial/time-bin representation with explicit completeness thresholds.
- Add forecast targets and proper scoring metrics before attempting machine-learning models.


## 2026-12-26 — Session 005: persistent archives across clean GitHub runners

### Objective
Fix a collection durability issue: GitHub-hosted runners start from a clean checkout, so files saved only as workflow artifacts are not automatically present on the next hourly run. Without persistence, JMA message-ID deduplication would reset and historical USGS data would not accumulate.

### Files changed
- src/quake_lab/storage.py — preserve the original retrieval timestamp for unchanged USGS records; preserve GeoJSON metadata on no-op polls and avoid rewriting unchanged raw data.
- src/quake_lab/collectors/jma.py — append a collection-run index entry only when new bulletins or failures occur; avoid modifying the index during a successful no-op poll.
- tests/test_core.py — added tests for retrieval-time stability, revision refresh, and stable GeoJSON metadata.
- tests/test_jma.py — adjusted the repeated-poll test to verify the archive index remains unchanged on a no-op poll.
- .github/workflows/collect.yml — granted contents write permission, serialized collection runs, and committed the raw USGS catalog, JMA XML archive/index, and normalized CSV after successful collection.
- .github/workflows/tests.yml — added push and pull-request test workflow with CLI smoke checks.
- README.md and docs/DATA_SOURCES.md — documented the durable archive behavior.
- CHANGELOG.md — recorded the persistence correction.

### Design decisions
1. Workflow artifacts are useful for downloading a run's outputs, but they are not the persistent source archive between fresh runners.
2. The workflow now commits only source datasets and normalized event tables; the dynamic summary remains a per-run artifact to avoid a no-op commit every hour.
3. JMA index run history is appended only when a run adds messages or encounters failures. A successful poll with no new messages does not change the index.
4. CSV retrieval time is stable for an unchanged catalog event. A revised source record receives a new retrieval timestamp.
5. GeoJSON metadata is updated only when event content changes, avoiding needless changes caused only by request timestamps and URLs.
6. A separate push-triggered workflow runs offline tests and CLI help checks. Collection and testing are separated so every code push does not create a network-data collection job.

### Verification
- Added deterministic tests for the no-op persistence behavior.
- The push-triggered workflow file is present. The GitHub Actions run lookup did not yet return a run for the workflow-creation commit; a completed run and its logs remain unverified.
- No statement of successful live collection is made until Actions output confirms it.

### Remaining work
- Add an append-only event revision archive to reconstruct catalog snapshots as they were observed at a past forecast issue time.
- Build forecast targets and chronological backtesting from source data versions rather than only the current catalog snapshot.


## 2026-12-26 — Session 006: JMA bulletin event extraction and USGS pagination hardening

### Objective
Convert selected JMA earthquake bulletins into source-linked event observations while preserving raw XML and cancellation semantics. Remove a potential USGS pagination early-stop condition that relied on the catalogue's reported count.

### Files created
- src/quake_lab/collectors/jma_events.py — message-type-aware JMA parser for VXSE52, VXSE53, and VXSE61; event-ID linkage; UTC time conversion; ISO 6709 coordinate and depth parsing; magnitude parsing; cancellation handling.
- tests/test_jma_events.py — offline parser tests for real schema-shaped XML fixtures, unknown depth, malformed coordinates, cancellation, unsupported codes, and DTD/entity rejection.

### Files changed
- src/quake_lab/collectors/jma.py — parses every newly archived or not-yet-parsed bulletin; stores idempotent records in data/raw/jma/event_observations.json; marks parser version/status in the bulletin index; can backfill already archived XML without re-downloading.
- src/quake_lab/collectors/usgs.py — changed pagination termination to rely only on a short/empty page; reported catalog count remains metadata, not a stop signal.
- src/quake_lab/cli.py — shows JMA event-observation counts and output path.
- tests/test_jma.py — collector integration fixture now verifies a JMA bulletin becomes an event observation and repeated polls do not duplicate it.
- tests/test_core.py — added a stale-count pagination test with three pages.
- README.md, docs/DATA_SOURCES.md, CHANGELOG.md, and .github/workflows/collect.yml — documented and exported the new observation archive.

### Research and design decisions
1. JMA Head/EventID is retained as a source-specific event linkage key; Atom entry ID remains a distinct bulletin identifier.
2. VXSE52, VXSE53, and VXSE61 are the initial supported bulletin types. Unsupported messages are archived and explicitly marked unsupported.
3. Head/InfoType=取消 becomes a cancellation observation, not a new event.
4. Depth is converted from the JMA coordinate's metre representation to kilometres. Missing or unparseable values remain null.
5. The parser version is stored per bulletin. A later parser upgrade can reprocess local archived XML without downloading it again.
6. Observation IDs are deterministic from bulletin ID and event position, making retries idempotent while preserving separate revisions.
7. For USGS pagination, metadata.count is recorded but no longer controls termination. A short/empty page prevents silent truncation if the count is stale.

### Verification
- Added offline unit tests for JMA parser and collector integration.
- Added a USGS pagination test where the reported count remains stale while full pages still contain more events.
- GitHub Actions push workflow is configured to run tests and CLI smoke checks. A successful remote run is not yet confirmed.

### Remaining work
- Execute the push-triggered Actions run and inspect the logs.
- Inspect actual JMA sample messages for all supported codes and add fixtures from the official sample set.
- Add a deterministic earthquake-event observation model that reconciles JMA and USGS only when evidence supports a match; otherwise keep source catalogs separate.
- Build a catalog-completeness audit before any forecast training.


## 2026-12-26 — Session 007: probabilistic baseline and rolling-origin backtest

### Objective
Implement a first statistical benchmark for aggregate earthquake counts while enforcing historical information cutoffs and a minimum training sample.

### Files created
- src/quake_lab/research/backtest.py — region/magnitude event counting, Gamma-Poisson posterior predictive distribution, negative-binomial count scoring, rolling-origin evaluation.
- tests/test_backtest.py — event window/region filters, forecast probability invariants, proper count score, post-issue catalog-revision leakage, incomplete target windows, and invalid parameter tests.

### Files changed
- src/quake_lab/cli.py — added backtest command, date range, lookback, horizon, region, magnitude, prior, minimum training-event, and output controls. The report records the exact input revision-log SHA-256.
- .github/workflows/collect.yml — added data/raw/usgs_event_revisions.jsonl to persistent commits and workflow artifacts.
- .github/workflows/tests.yml — added a CLI help smoke check for backtest.
- README.md — documented the backtest and the requirement for continuously collected history.
- docs/RESEARCH_PLAN.md — specified the baseline, issue/target windows, metrics, and leakage rules.
- docs/DATA_SOURCES.md — documented the revision archive's observed-at timestamps and legacy unknown-time records.
- CHANGELOG.md and pyproject.toml — recorded release 0.5.0.
- docs/WORK_LOG.md — appended this session.

### Model specification
- Forecast target: count of catalog earthquakes at or above a configured magnitude, inside a fixed geographic rectangle, over a fixed future horizon.
- Model: Gamma-Poisson stationary-rate baseline; posterior predictive event counts follow a negative-binomial distribution.
- Default prior: Gamma(shape=0.5, rate=30 days).
- Default training window: 365 days; default horizon and issue spacing: 7 days.
- Default minimum eligible training sample: 5 events.
- Metrics: Brier score for any event, negative log predictive probability for the realized count, and MAE of expected counts.

### Leakage controls
1. Model inputs are reconstructed separately at each issue timestamp using the append-only revision log.
2. Catalog versions observed after issue time cannot enter that issue's training snapshot.
3. Imported legacy event records without a trustworthy observation time are excluded from training by default.
4. Only fully elapsed target windows are scored.
5. The final report records the revision input SHA-256 so the experiment can be reproduced against the same data version.

### Verification
- Added deterministic synthetic tests, including a case where an event is revised above the magnitude threshold only after the forecast issue time; the old version must remain in the training input.
- GitHub Actions unit tests and CLI smoke checks are configured. The new backtest code's remote test run is pending and will be recorded after Actions completes.
- This model is a baseline only. No forecast skill has been demonstrated.

### Remaining work
- Run the updated CI suite and repair any test failures.
- Run a backtest against the real time-stamped revision archive only when a sufficient number of eligible snapshots and complete target windows exist.
- Compare the Gamma-Poisson baseline with a naive historical-average baseline and a time-varying model using identical issue windows.


## 2026-12-26 — Session 007 verification update

### GitHub Actions result
- Workflow: Tests, run #45.
- Head commit: e733d4d96373b4a20698526d0bc78d6fa26c15a3.
- Result: success.
- Python: 3.12.
- Unit tests: 37 passed.
- CLI smoke checks: quake-lab, collect, collect-jma, and backtest help commands all exited successfully.
- Package build/install: quake-lab 0.5.0 succeeded.

### Data availability check
- The repository did not yet contain data/raw/usgs_event_revisions.jsonl, data/raw/usgs_events.geojson, or data/processed/events.csv when checked after the implementation.
- The hourly collection workflow now commits the revision log alongside source catalogs. A real-data backtest cannot be claimed until that workflow has successfully run and accumulated sufficient time-known training history and complete target windows.
- The initial import of any pre-existing catalog must remain marked as observation-time-unknown; it must not be retroactively used as historical model input.

### Final verification note
- The synthetic tests verify issue-time snapshot filtering and count scoring, not real-world forecast skill.
- No real forecast result or skill claim has been produced.


## 2026-12-26 — Session 008: matched-mean forecast benchmark

### Objective
Compare the existing Gamma-Poisson posterior predictive against a simpler Poisson distribution without changing the estimated average event rate.

### Files changed
- src/quake_lab/research/backtest.py — added a Poisson plug-in negative log score, Brier score, per-window comparison metrics, aggregate model-comparison results, and stricter count/parameter validation.
- tests/test_backtest.py — added Poisson scoring validation and assertions that both models are evaluated on the same windows and share the same expected event count.
- src/quake_lab/cli.py — prints both models' Brier and count log scores and reports which has the lower value for each scoring rule.
- README.md — documents the matched-mean comparison and cautions that it does not establish forecast skill.
- docs/RESEARCH_PLAN.md — records the comparison design and why expected-count MAE is identical.
- CHANGELOG.md and pyproject.toml — prepared version 0.6.0.

### Experimental design
1. Gamma-Poisson uses its negative-binomial posterior predictive distribution.
2. The Poisson plug-in uses the exact same posterior-mean expected count as its fixed Poisson mean.
3. Both distributions are scored against the same realized event count for every eligible issue window.
4. Brier score compares the probability of one or more events; count negative-log score evaluates the full count distribution.
5. Expected-count MAE is mathematically identical because the predictive means are intentionally matched. It is reported as a calibration reference rather than a discriminator.

### Verification status
- Added an offline unit test for the Poisson plug-in log score, invalid zero mean, and boolean count rejection.
- Added a rolling-backtest assertion for shared means and presence of per-window comparator scores.
- GitHub Actions verification is pending at the time of this entry.
- The repository still has no persisted USGS revision archive or JMA observation table at the time of this check; no real-data forecast result is claimed.

### Next experiments
- Verify the complete test suite and CLI against the exact release commit.
- Once timestamped collection history accumulates, run the two baselines over the same completed issue windows.
- Then add a time-varying rate model only if the catalog-completeness audit supports it.


## 2026-12-26 — Session 008 verification update

### GitHub Actions result
- Workflow: Tests.
- Run ID: 51948832703.
- Tested commit: 0ce180f4553ba53b56fc44b3adab989e2a75b238.
- Result: success.
- Python: 3.12.16.
- Package build/install: quake-lab 0.6.0 succeeded.
- Unit tests: 38 passed.
- CLI smoke checks: quake-lab, collect, collect-jma, and backtest help commands all exited successfully.

### Interpretation
- The new Poisson plug-in score and same-window comparison passed the automated suite.
- The benchmark has not yet been scored against a real continuously collected catalog.
- No operational earthquake forecast or warning capability is claimed.


## 2026-12-26 — Session 009: normalized-catalog quality audit

### Objective
Add a reproducible data-quality report before attempting additional forecast models. The audit is designed to expose catalog inconsistencies and changes in the observed magnitude distribution, not to claim catalog completeness.

### Files created
- src/quake_lab/research/catalog_audit.py — deterministic audit engine for normalized event rows.
- tests/test_catalog_audit.py — empty input, source counts, time coverage, magnitude bins, duplicate/conflicting IDs, missing and invalid values, timestamp ordering, and depth-range tests.

### Files changed
- src/quake_lab/cli.py — added `quake-lab audit`, with CSV input and JSON report output.
- .github/workflows/tests.yml — added an audit CLI help smoke check.
- README.md — documented the audit command, report location, and its limits.
- docs/DATA_SOURCES.md — described data-quality checks and the distinction between internal consistency and external detection completeness.
- docs/RESEARCH_PLAN.md — integrated catalog audit into the quality-control phase.
- CHANGELOG.md and pyproject.toml — prepared version 0.7.0.

### Audit outputs
- Missing-value counts and percentages for timestamp, coordinate, depth, magnitude, magnitude type, place, and event URL fields.
- Duplicate and conflicting (source, event_id) keys.
- Coordinate bounds and invalid/incomplete coordinate rows.
- Depth and magnitude validity, depth outlier counts, magnitude bins, and magnitude-type distribution.
- Event-origin coverage by UTC year and year-by-magnitude-bin.
- Future-origin and impossible retrieval-before-origin timestamps.
- Event-to-retrieval latency median, 95th percentile, and maximum.
- Explicit `no_data` status when the normalized CSV contains no records.

### Interpretation limits
- An internally consistent catalog can still omit events; the audit cannot measure source detection completeness.
- USGS and JMA event observations are not automatically cross-matched.
- No forecast model or real-world skill claim is inferred from audit statistics.

### Verification
- GitHub Actions run 51949749713 succeeded against the audit engine and first 45-test suite.
- Package build/install succeeded as quake-lab 0.7.0; CLI help including `quake-lab audit --help` succeeded.
- An additional annual magnitude-bin cross-tab and matching assertion were added in commits 5b2461b and 839c5f8.
- GitHub Actions run 51949847132 completed successfully on the updated implementation and tests: 45 tests passed, quake-lab 0.7.0 built/installed, and all CLI help checks including audit passed.


## 2026-12-26 — Session 010: source-separated JMA current-view catalog

### Objective
Make JMA bulletin observations usable in the same normalized analysis table as USGS without equating cross-agency event IDs or losing the bulletin history.

### Files created
- src/quake_lab/research/jma_catalog.py — selects the latest JMA bulletin state per JMA EventID, applies cancellations to the current view, and normalizes active events to the common CSV schema.
- tests/test_jma_catalog.py — tests revision ordering, latest cancellation, later reinstatement, missing origin-time handling, and source-specific row replacement.

### Files changed
- src/quake_lab/storage.py — added atomic replacement of rows for one source while preserving all other source rows.
- src/quake_lab/cli.py — added `quake-lab sync-jma-catalog`.
- .github/workflows/collect.yml — rebuilds the current JMA view after every JMA collection and before the catalog audit.
- .github/workflows/tests.yml — added a CLI help smoke check.
- README.md, docs/DATA_SOURCES.md, docs/RESEARCH_PLAN.md — documented the source-separated combined catalog and its limits.
- CHANGELOG.md and pyproject.toml — prepared version 0.7.2.

### Design decisions
1. JMA EventID remains a JMA-only linkage key. No cross-source event matching is inferred.
2. Latest observation is selected by report time, then retrieval time, then archive order as a deterministic tie-breaker.
3. If the latest observation is a cancellation, the event is omitted from the current-view CSV. The original cancellation and all earlier reports remain in the raw archive.
4. A later valid report after a cancellation restores the event to the current view.
5. JMA rows are replaced as a source partition, so cancellations remove stale rows without deleting USGS data.
6. Missing origin-time observations remain in the raw archive and are counted, but are excluded from the event-time analysis table.

### Verification
- Six new offline tests cover revision selection, cancellation, reinstatement, missing origin time, preservation of USGS rows, and rejection of mixed-source replacement.
- Full CI and live collection verification are pending.

### Remaining work
- Inspect the first post-change collection artifact and compare JMA EventID counts with the normalized JMA row count.
- Verify repeated synchronization is idempotent and that the catalog audit reports separate USGS/JMA source counts.
- Keep cross-agency matching as a separate research task until a defensible matching method is validated.


## 2026-12-26 — Session 011: source-specific catalog quality metrics

### Objective
Prevent combined USGS/JMA totals from hiding agency-specific differences in missing fields, magnitude scales, and temporal coverage.

### Files changed
- src/quake_lab/research/catalog_audit.py — added a per-source quality section with missing-value counts, invalid origin/magnitude counts, coordinate-pair completeness, magnitude-type distributions, magnitude bins, annual counts, and annual-by-magnitude bins.
- tests/test_catalog_audit.py — verifies source-specific magnitude and coordinate summaries.
- README.md and docs/DATA_SOURCES.md — describe the new source-separated report.
- CHANGELOG.md and pyproject.toml — prepared version 0.7.3.

### Design decisions
- Do not compare raw magnitude values across agencies as though magnitude scales were interchangeable.
- Report magnitude-type counts and bins separately for each source.
- Keep source-specific quality indicators descriptive; they do not estimate missed events or establish that one catalog is more complete.

### Verification
- Verification of the source-specific audit addition is pending CI.

### Remaining work
- Inspect the first 0.7.3 audit artifact and compare per-source coverage on the current live catalog.


## 2026-12-26 — Session 012: per-source retrieval latency

### Objective
Measure source-specific reporting delay separately, rather than allowing a combined latency distribution to hide differences between agencies.

### Files changed
- src/quake_lab/research/catalog_audit.py — added per-source retrieval latency sample count, median, p95, maximum, and retrieval-before-origin count.
- tests/test_catalog_audit.py — verifies per-source latency metrics.
- docs/DATA_SOURCES.md — documented the source-specific latency section.
- CHANGELOG.md and pyproject.toml — prepared version 0.7.4.

### Design decisions
- Latency is computed as retrieval timestamp minus event origin time only when both timestamps are valid and timezone-aware.
- Negative latency is counted separately and excluded from percentile summaries.
- These values describe when each service made a record available to this collector; they are not measurements of earthquake detection time.

### Verification
- CI verification is pending.


### Verification addendum — Sessions 010–012
- GitHub Actions test run 51952978452 completed successfully on package version 0.7.4.
- The full suite reported 52 tests passed; package build/install and all CLI help smoke checks passed.
- Collection run 51952978545 completed successfully, including USGS collection, JMA archive parsing, JMA current-view synchronization, catalog audit, repository persistence, and artifact upload.
- The synchronized normalized CSV contains 45 source-separated rows: 11 USGS and 34 JMA. The JMA archive contains 38 bulletin observations across 34 JMA EventIDs; all 34 latest states were active, with no cancellation or missing-origin exclusions in this sample.
- The combined catalog audit reported 45 unique source/event keys, zero duplicate rows, zero conflicting duplicate rows, zero invalid identities, zero invalid origin timestamps, and zero invalid magnitudes.
- Current sample magnitude reporting differs by source: JMA rows use Mj and span the 1.0–6.0 bins; USGS rows use mb and span the 4.0–6.0 bins. These are agency-specific catalog samples and are not a completeness comparison or evidence that one source is more accurate.
- Cross-agency event matching remains intentionally unimplemented; the 45 rows are source records, not a claim of 45 distinct physical earthquakes.


## 2026-12-26 — Session 013: conservative cross-agency candidate review

### Objective
Investigate potential JMA/USGS correspondences without treating nearby events as identical or modifying source records.

### Files created
- src/quake_lab/research/crossmatch.py — creates candidate pairs using configurable time and epicentral-distance gates; reports descriptive magnitude/depth differences, review scores, and ambiguity flags.
- tests/test_crossmatch.py — tests candidate inclusion/exclusion, ambiguity, descriptive-only magnitude/depth differences, invalid records, and deterministic ordering.

### Files changed
- src/quake_lab/cli.py — added `quake-lab crossmatch-candidates`.
- .github/workflows/collect.yml — generates the candidate report on each collection and attaches it to the workflow artifact.
- .github/workflows/tests.yml — added CLI help smoke test.
- README.md and docs/DATA_SOURCES.md — documented candidate review and limitations.
- CHANGELOG.md and pyproject.toml — prepared version 0.8.0.

### Method
- Default candidate gate: origin-time difference <= 120 seconds and epicentral distance <= 75 km.
- Magnitude and depth differences are reported but do not determine candidacy or review score.
- A mutual-best flag is only a ranking aid; it is not a match decision.
- No source rows are merged, deleted, or relabeled. Cross-agency matching remains a manual-review research task.

### Verification
- CI and live candidate report are pending.

### Remaining work
- Inspect the first candidate artifact; review each candidate against the original source records and assess ambiguity before considering any validated linkage dataset.


### Verification addendum — Session 013
- Package version 0.8.0 installed successfully in GitHub Actions.
- Test workflow run 51953289136 completed successfully: 60 unit tests passed and all CLI help smoke checks passed.
- Collection workflow run 51953289147 completed successfully, including the new cross-agency candidate report step and artifact upload.
- The live normalized sample contained 34 JMA rows and 11 USGS rows. The default 120-second / 75-km candidate gate produced 7 pairs, involving 7 JMA rows and 7 USGS rows; 27 JMA and 4 USGS rows had no candidates. No ambiguous candidate pairs were flagged.
- Candidate examples included close time/space pairs such as JMA 20261225080035 vs USGS us7000u8dl (23.005 seconds, 6.857 km), and less spatially close pairs such as JMA 20261221155403 vs USGS us7000u7k7 (6.166 seconds, 50.193 km). This illustrates why the report is for manual review only.
- All candidate pairs retain original source identifiers and URLs. No source records were merged. The normalized catalog audit remained at 45 unique source/event keys, with zero duplicates, invalid identities, invalid origin times, or invalid magnitudes.
- Artifact inspected: reports/crossmatch_candidates.json from the successful collection run. The report includes thresholds, all pairwise candidate metrics, mutual-best ranking flags, and ambiguity flags.


## 2026-12-27 — Session 014: regional and magnitude-stratified aggregate forecast

### Objective
Extend the experimental count baseline to coarse geographic regions, magnitude bands, and daily forecast horizons without claiming individual-event prediction.

### Files created
- `src/quake_lab/research/regional_forecast.py` — independent stationary Gamma-Poisson count distributions for four coarse Japan-area boxes and three USGS magnitude bins; includes daily expected-count buckets.
- `tests/test_regional_forecast.py` — verifies source/time/region/magnitude filtering, daily bucket count, and invalid inputs.

### Files changed
- `src/quake_lab/cli.py` — added `quake-lab regional-forecast`.
- `.github/workflows/tests.yml` — added CLI help smoke test.
- `README.md` and `CHANGELOG.md` — documented scope and limitations.

### Design decisions
1. Use USGS-only records so unreviewed JMA/USGS candidate pairs are not double-counted and magnitude scales are not mixed.
2. Use broad fixed rectangles and M4.0–4.9, M5.0–5.9, M6.0+ bins; do not report predicted epicenter coordinates.
3. Daily buckets distribute the stationary expected count evenly; they do not estimate a specific event hour or day-specific seismic trigger.
4. Each stratum is modeled independently with the existing explicit Gamma prior. Sparse strata are prior-sensitive and must be interpreted cautiously.
5. This remains an unvalidated research baseline, not an alert or safety tool.

### Verification
- Offline unit tests and GitHub Actions are pending for this session.
- No new forecast skill or individual earthquake prediction capability is claimed.

### Next work
- Inspect the first generated regional report and quantify how much each sparse bin is driven by the prior.
- Add a rolling-origin evaluation for the same region/magnitude strata only after sufficient time-stamped historical coverage exists.


### Verification addendum — Session 014
- GitHub Actions test run 52034276467 completed successfully on commit 62011a887b672a5be7f2dea06d869d83804a6bde.
- Package version 0.9.0 built and installed successfully; 62 unit tests passed; the `regional-forecast --help` CLI smoke test passed.
- Collection workflow run 52034276380 completed successfully and uploaded the `quake-lab-data` artifact, including `reports/regional_forecast.json`.
- The generated report used 10 USGS rows in the trailing seven-day window. The four predefined regional boxes contained 8 rows across the magnitude strata. The model's summed expected count was 2.6486 over the next seven days.
- This value is highly prior-sensitive: 12 independent strata each receive the explicit Gamma prior, including bins with zero observed events. It is not a calibrated Japan-wide forecast, not a probability of a specific earthquake, and not evidence of forecast skill.


### Model correction — shared prior allocation
- Review found that applying the full Gamma prior shape independently to each of 12 strata would multiply prior mass in the summed forecast.
- The implementation now divides one total prior-shape budget across the 12 region/magnitude strata. The aggregate expected count therefore uses the observed total plus one shared prior shape, rather than 12 copies of the prior.
- Added a regression test asserting the summed expected count under this allocation. The previous 2.6486 estimate belongs to the superseded prior allocation and must not be used as the current result.
- CI and a fresh collection forecast are pending.


### Shared-prior verification addendum
- GitHub Actions test run 52034374124 completed successfully: 62 tests passed, including the regression test for aggregate prior allocation.
- Collection run 52034366169 completed successfully and generated/uploaded the revised report. It again used 10 USGS rows in the trailing seven days.
- With one total prior shape of 0.5 distributed over 12 strata, the revised seven-day expected aggregate count is 1.6081 (not the superseded 2.6486). Nonzero observed bins: Hokkaido/Tohoku M4.0–4.9: 1; Kanto/Tokai M4.0–4.9: 2 and M5.0–5.9: 1; West Japan M4.0–4.9: 2; Ryukyu/South M4.0–4.9: 2.
- The estimate remains a stationary-rate experimental baseline. It is sensitive to the seven-day sampling window and is not a prediction of an individual event, exact time, or epicenter.


## 2026-12-27 — Session 015: retrospective sequence analog search

### Objective
Compare the current Japan-area USGS M4+ activity window with comparable historical windows, then inspect the earthquakes actually recorded in the subsequent period for each analog.

### Files created
- `src/quake_lab/research/sequence_analogs.py` — extracts current and historical windows, scores feature-level similarity, and reports observed follow-up events and cohort summaries.
- `tests/test_sequence_analogs.py` — checks identical-window ranking, historical follow-up extraction, source filtering, small-sample labeling, and day-order-sensitive temporal similarity.
- `tests/test_usgs_history_query.py` — verifies bounded historical query parameters and rejection of invalid time ranges.
- `docs/SEQUENCE_ANALOGS.md` — records scoring weights, window construction, historical data scope, and limitations.

### Files changed
- `src/quake_lab/collectors/usgs.py` — added explicit start/end time query construction while retaining the existing rolling query interface.
- `src/quake_lab/cli.py` — added `collect-history` and `sequence-analogs` commands.
- `.github/workflows/history-backfill.yml` — downloads a historical Japan M4+ USGS snapshot from 1973 onward, runs analog analysis, and stores the catalog and report as repository data/artifacts.
- `.github/workflows/collect.yml` — runs the analog report on regular collection cycles once the historical snapshot exists.
- `.github/workflows/tests.yml` — added CLI help smoke checks for both commands.
- `README.md`, `CHANGELOG.md`, `pyproject.toml` — documented and versioned release 0.10.0.

### Similarity features
- Event count: 20%.
- Day-by-day activity shape: 20%, with calendar position preserved.
- Epicenter centroid distance: 25%.
- Spatial spread: 10%.
- Magnitude-bin distribution: 15%.
- Depth-bin distribution: 5%.
- USGS magnitude-type distribution: 5%.

The 0–100 score is a hand-weighted descriptive similarity index, not a probability or calibrated forecast. Historical analog windows and their outcome windows are non-overlapping; each candidate outcome window must end before the current comparison window begins. Outcomes report actual M4+/M5+/M6+ counts, time to the first M4+ event, and the coordinates/time/magnitude/depth of the largest follow-up event.

### Data scope and limitations
- The backfill requests USGS Japan-rectangle earthquakes with reported magnitude M4.0+ from 1973-01-01 onward. This is not every earthquake ever recorded; smaller events, early historical coverage, source revisions, and magnitude-type changes remain limitations.
- Historical snapshot retrieval time is not the original first-publication time. This analog report is retrospective only and is not a leakage-free operational forecast/backtest.
- JMA rows are not mixed into this comparison because cross-source event matching and magnitude-scale normalization are not yet validated.
- Historical follow-up epicenters are observed examples, not estimates of where a future earthquake will occur.

### Verification
- CI and the first historical backfill run are pending.
- No individual event time/location/magnitude prediction or forecast-skill claim is made.


## 2026-12-27 — Session 016: finer spatial and local-time analog signatures

### Objective
Improve the descriptive comparison of current and historical activity patterns while keeping the output explicitly retrospective and non-predictive for individual earthquakes.

### Files changed
- `src/quake_lab/research/sequence_analogs.py` — added a 1-degree epicenter-cell distribution component and a 24-bin Japan Standard Time (UTC+9) hour-of-day component. The final weights are: event count 15%, day-by-day timing 15%, JST hour profile 5%, centroid distance 15%, 1-degree spatial cells 15%, spatial spread 10%, magnitude bins 15%, depth bins 5%, and magnitude-type distribution 5%.
- `src/quake_lab/cli.py` — prints the current observed centroid, the median historical delay to the first M4+ follow-up event, and each top analog's JST-hour similarity, pre-window centroid, first observed follow-up time, and largest follow-up event.
- `tests/test_sequence_analogs.py` — checks the JST UTC+9 hour conversion, the hour-profile score, and total similarity weights.
- `docs/SEQUENCE_ANALOGS.md`, `README.md`, `CHANGELOG.md`, `pyproject.toml` — document and version the expanded analysis as 0.12.0.

### First spatial-grid experiment (before adding the hourly component)
- Historical snapshot: 65,038 USGS Japan-rectangle M4.0+ events from the query interval beginning 1973-01-01; retrieved in four pages.
- Current recent window: 10 USGS M4+ events; reported epicenter centroid 31.775°N, 135.562°E.
- Candidate set: 1,407 non-overlapping 7-day pre-windows, each with a separate 7-day historical outcome window; 20 highest-similarity windows selected.
- Among the top 20 analog windows, 17/20 (85.0%) had at least one M5+ event in the following week. The all-window baseline was 1,265/1,407 (89.91%). The top-analog difference was -4.91 percentage points, not an increase.
- M6+ occurred in 4/20 top analog outcomes (20.0%) versus 286/1,407 (20.33%) across all candidate windows. No elevation was observed.
- Wilson 95% intervals: top-20 M5+ fraction 64.0–94.8%; all-window M5+ fraction 88.2–91.4%. These intervals are descriptive only; the top-20 sample is selected by similarity and is not a calibrated forecast cohort.
- Example analogs included windows beginning 1976-06-14 (similarity 75.5/100; later largest event M5.5 at 29.913°N, 138.582°E on 1976-06-25), 1987-01-26 (73.4/100; later M6.8 at 36.988°N, 141.689°E on 1987-02-06), and 1999-05-03 (72.6/100; later M6.2 at 43.032°N, 143.835°E on 1999-05-12). These are historical follow-up observations, not estimates for the present period.

### Interpretation
- The first similarity experiment did not show that the current pattern is followed by more M5+ or M6+ events than ordinary historical windows.
- Matching centroids describe where the earlier sequence's earthquakes were observed; the subsequent larger earthquakes in the examples occurred at different coordinates. The analog method therefore does not establish a reliable future epicenter or event time.
- The new 24-bin JST feature is a descriptive signature only. It is low-weight because the current seven-day sample has only 10 M4+ events and hourly distributions are sparse.
- The 1973-onward source is not literally every earthquake ever recorded: it is USGS-only, within a broad Japan rectangle, and filtered at reported M4.0+. JMA and smaller events are excluded pending separate source reconciliation and magnitude-scale handling.

### Verification status
- The 0.11.0 implementation passed 68 unit tests and collection workflow run 52035359788 generated the spatial-grid analog report successfully.
- The 0.12.0 hourly-component test and collection runs are pending at the time of this entry; their exact results must be recorded after Actions completes.
- No exact future location, time, or magnitude prediction is claimed.


## 2026-12-27 — Session 017: similarity-weighted follow-up as a forecast perspective

### Objective
Use the actual earthquakes observed after similar historical activity windows as one separate input to the research forecast, including historical magnitude, time, and spatial distributions. Do not equate similarity with a probability.

### Files changed
- `src/quake_lab/research/sequence_analogs.py` — expanded each follow-up window with full-window histograms for M4/M5/M6 magnitude bins, 1-degree location cells, elapsed-day bins, and JST hour bins; added first-event delays by magnitude threshold.
- The same module now derives a similarity-softmax-weighted analog outcome view, an equal-weight all-historical-window comparison, effective sample size, expected follow-up event counts, event-occurrence fractions, weighted timing quantiles, and top historical follow-up cells.
- `src/quake_lab/cli.py` — prints the analog evidence view separately from the all-history baseline.
- `tests/test_sequence_analogs.py` — checks weighted follow-up counts, delay-to-first-event, location cells, and baseline behavior.
- `docs/SEQUENCE_ANALOGS.md`, `README.md`, `CHANGELOG.md`, `pyproject.toml` — document and version the work as 0.13.0.

### Method
- Selected windows are weighted with a softmax over similarity scores, using a 10-point temperature; their normalized weights are not probabilities that a new event will occur.
- Outcome summaries use the complete event set in each follow-up window, not just the top-25 display list.
- Location is represented as the frequency of observed 1-degree cells in historical follow-up events. Timing is represented by elapsed-day, JST-hour, and delay-to-first-event distributions.
- The same quantities are also calculated over all eligible historical windows with equal weights. Differences are descriptive deltas, not calibrated risk multipliers.
- The analog evidence remains separate from the stationary-rate regional baseline. It is not yet blended into one headline probability.

### Rationale from the first analog experiment
- The previous top-20 unweighted sample had at least one M5+ in 17/20 (85.0%) follow-up windows, while the equal-weight all-window baseline was approximately 89.91%.
- The corresponding M6+ fractions were 20.0% versus approximately 20.33%.
- Those comparisons did not show an increase for the current analog cohort. The new weighted view preserves that negative/neutral evidence rather than assuming a high similarity score implies heightened activity.

### Verification status
- CI and a new live report for version 0.13.0 are pending.
- The view is an additional exploratory perspective only. No calibrated individual-event location, time, or magnitude prediction is claimed.


### Verification addendum — Session 017 / release 0.14.0
- GitHub Actions test run 52037536955 completed successfully: package 0.14.0 installed, 69 unit tests passed, and the `sequence-analogs --help` smoke test passed.
- Collection run 52037507064 completed successfully with the new separate analog evidence view and uploaded the report artifact.
- Current sample: 10 recent USGS M4+ events; 1,407 eligible historical windows; 20 selected analog windows; similarity-weight effective sample size 19.227.
- Similarity-weighted historical fraction of analog follow-up windows with at least one M5+ was 0.81897. The equal-weight all-window historical fraction was 0.89908. Difference: -0.08011 (about -8.0 percentage points). This does not indicate an increase relative to the background historical sample.
- Similarity-weighted expected follow-up counts per seven-day window: M4+ 10.94942, M5+ 2.10171, M6+ 0.30655. These are averages over the analog windows, not counts expected from a calibrated forecast model.
- Weighted median delay to the first M5+ follow-up event: 74.68 hours, conditional on historical analog windows where that threshold occurred.
- Most represented 1-degree follow-up cells were 36:141 (center 36.5°N, 141.5°E; expected 0.41566 events/window; 3.80% of weighted follow-up event mass), 24:122 (24.5°N, 122.5°E; 0.41114; 3.76%), and 23:121 (23.5°N, 121.5°E; 0.30755; 2.81%). No single cell dominates; the spatial result is diffuse rather than a precise location signal.
- The collection run preceding the final CLI-only timing display was run 52037507064. The subsequent CLI timing-display change is covered by test run 52037536955; its collection run 52037536917 is still pending at the time of this addendum.


### Timing and spatial detail from collection run 52037536917
- The latest seven-day analog outcome profile gave a weighted median delay to first M4+ of 20.08 hours (weighted p10–p90: 2.54–52.46 hours; all 20 analog windows contained M4+). For M5+, the weighted median was 74.68 hours (13.10–112.31 hours; 16 windows contained M5+). For M6+, it was 108.40 hours (65.99–163.08 hours; only 4 windows contained M6+).
- Similarity-weighted expected M4+ counts by day of the historical follow-up window were 1.02693, 1.43533, 1.58030, 1.38345, 1.95080, 1.99250, and 1.58011. They sum to the same 10.94942 seven-day average and do not imply that any of these dates are upcoming event dates.
- Most represented historical JST hours were 19:00 (1.0483 expected events/window), 02:00 (0.89227), and 03:00 (0.60065). These are broad historical histogram values, not predictions of an event hour.
- The most represented 1-degree cell held only 3.80% of weighted follow-up event mass; the next four cells held 3.76%, 2.81%, 2.68%, and 2.46%. There is no concentrated location signal from this analog sample.
- The full collection workflow run 52037536917 completed successfully, including analog report generation and artifact upload. Test run 52037536955 passed all 69 tests on package 0.14.0. A final CLI label-only cleanup was committed separately; its checks are pending.


### Final comparison addendum — collection run 52037672588
- The final CLI and analog report completed successfully. The observed centroid of the 10 current-window USGS M4+ events was 31.775°N, 135.562°E; this is only the centroid of already-observed events.
- Similarity-weighted M6+ historical follow-up fraction was 0.23678 versus 0.20327 across all historical windows. Only 4 of the 20 selected windows contained an M6+ follow-up, so this small apparent difference is too sample-limited to support an elevated-risk interpretation.
- Final collection run 52037672588 succeeded and uploaded the analog report; test run 52037691502 succeeded with 69 tests.


## 2026-12-27 — Session 018: chronological walk-forward analog evaluation

### Objective
Test whether similarity-selected historical follow-up patterns improve held-out estimates of event frequency, event count, first-event timing, or broad spatial-cell coverage compared with using all eligible prior historical windows equally.

### Files created
- `src/quake_lab/research/analog_backtest.py` — sequential origin-time walk-forward construction, strict historical-window cutoff, held-out scoring, and baseline comparisons.
- `tests/test_analog_backtest.py` — checks outcome isolation, analog and baseline estimates, timing error, non-overlapping target windows, and metadata validation.
- `docs/ANALOG_BACKTEST.md` — methodology, metrics, and catalog-revision caveats.
- `.github/workflows/analog-backtest.yml` — daily scheduled report from 2000 onward, with a retained artifact.

### Files changed
- `src/quake_lab/cli.py` — added `quake-lab backtest-analogs`.
- `.github/workflows/tests.yml` — added CLI help smoke test.
- `docs/RESEARCH_PLAN.md`, `README.md`, and `CHANGELOG.md` — explain the chronological evaluation and its limitations.
- `pyproject.toml` — version bumped to 0.15.0.

### Evaluation design
- Default issue dates begin 2000-01-01 and advance every 30 days; target horizon is 7 days.
- For each issue, candidate historical pre-windows and their full follow-up windows must finish before the current seven-day feature window starts.
- The actual following seven-day outcome is excluded from similarity selection and scored afterward.
- Compare analog-weighted historical frequencies against the equal-weight all-prior-window baseline at each issue.
- Metrics: M5+/M6+ Brier score and skill versus baseline; M4+/M5+/M6+ count MAE; conditional first-event timing MAE for analog and baseline; and held-out M4+ event coverage by the five most represented 1-degree cells.
- Issue spacing must be at least the target horizon to prevent overlapping test targets.

### Limitations
- This is origin-time-only replay over a current historical catalog snapshot. Since complete first-publication timestamps for old events are not available, it is not a strict reconstruction of which catalog revisions were known at each historical issue time.
- Catalog completeness, network coverage, and magnitude reporting change over the decades.
- Similarity weights and softmax temperature are fixed hand-selected values. No model tuning on held-out evaluation outcomes is allowed.
- A single evaluation sample cannot establish general predictive skill or operational usefulness.

### Verification
- Initial CI exposed two test expectation errors in the new backtest contract. They were corrected: timing MAE is now separately compared for analog and all-prior estimates, and the missing metadata test now uses a fixture without an end time.
- Final test run and the first full chronological backtest are pending.

### Verification addendum — Session 018
- GitHub Actions test run 52038198327 completed successfully on package 0.15.0: all 71 unit tests passed, including the synthetic walk-forward test and the `backtest-analogs --help` smoke test.
- The first full historical walk-forward evaluation (run 52038159111) is still executing; no performance metric is reported until the report artifact is generated and inspected.


### Final verification and first full evaluation — Session 018
- GitHub Actions unit test run 52038523013 passed all 71 tests on the optimized 0.15.0 implementation.
- The optimized historical walk-forward run 52038523010 completed successfully, and its report artifact `quake-lab-analog-backtest` (artifact ID 17947042384) was uploaded.
- Data snapshot end time: 2026-12-27T01:02:43Z. Evaluation issues: 329, from 2000-01-01 through 2026-12-10, every 30 days; 7-day lookback and 7-day target; 1,407 historical candidate windows precomputed; no issue skipped for insufficient history.
- M5+ Brier score: analog 0.101662 vs all-prior baseline 0.097859; Brier skill -3.89% (analog worse).
- M6+ Brier score: analog 0.164494 vs all-prior baseline 0.164941; Brier skill +0.27% (effectively no improvement).
- Count MAE per seven-day target: M4+ analog 9.173 vs baseline 11.454 (19.91% lower); M5+ 2.075 vs 2.211 (6.15% lower); M6+ 0.4362 vs 0.4474 (2.50% lower).
- First-event timing MAE: M4+ analog 6.15h vs baseline 6.44h; M5+ 34.25h vs 32.29h; M6+ 56.85h vs 45.85h. Analog timing is not consistently better, with M5/M6 timing worse.
- Top-five 1-degree cell hit coverage: analog 996/9,452 observed M4+ events (10.54%) vs all-prior baseline 688/9,452 (7.28%), a +3.26 percentage-point descriptive gain. This is a recall-like coverage measure, not location precision.
- The optimized implementation precomputes each historical window's signature and outcome once. Its metrics matched the earlier correct but slower implementation to reported precision, confirming the optimization did not change results.
- Interpretation: historical analog matching appears to improve count estimates and broad-cell coverage on this origin-time replay sample, but it does not improve M5+ occurrence Brier score or M5+/M6+ timing error. It is not yet a validated earthquake prediction method.


### Final optimized implementation confirmation — run 52038523010
- The cached-signature/counter implementation passed 71 tests (test run 52038523013) and completed the full 329-window evaluation successfully (run 52038523010).
- Its metrics are identical to the earlier correct implementation at the displayed precision: M5+ Brier 0.101662 vs 0.097859 baseline; M6+ Brier 0.164494 vs 0.164941; count MAE M4+ 9.173 vs 11.454, M5+ 2.075 vs 2.211, M6+ 0.4362 vs 0.4474; top-five location-cell hit coverage 10.54% vs 7.28%.
- Final artifact ID: 17947042384, retained through 2027-03-27. The workflow is linked from the repository Actions tab and is scheduled daily.


## 2026-12-27 — Session 019: decade splits and top-k sensitivity

### Objective
Check whether walk-forward analog performance is stable across historical eras and whether conclusions depend on the number of analog windows selected.

### Files changed
- `src/quake_lab/research/analog_backtest.py` — added decade-based evaluation groups, top-10/20/50 sensitivity metrics, and spatial-cell precision/window-hit metrics alongside event coverage.
- `tests/test_analog_backtest.py` — verifies period split labels, top-k sensitivity result creation, and spatial-cell precision output.
- `src/quake_lab/cli.py` — prints decade-level Brier/count metrics, top-k sensitivity, and spatial cell precision.
- `docs/ANALOG_BACKTEST.md`, `README.md`, `CHANGELOG.md`, `pyproject.toml` — document and version release 0.16.0.

### Verification
- GitHub Actions test run 52039047936 completed successfully: package 0.16.0 installed, 71 unit tests passed, and the `backtest-analogs --help` smoke test passed.
- Walk-forward run 52039033162 completed successfully on the updated period/top-k evaluation code, with 329 held-out issues and 0 skipped for insufficient history. Artifact ID 17947427584 (`quake-lab-analog-backtest`) was uploaded and inspected.

### Decade results (top-20 analogs)
- 2000–2009 (n=122): M5+ Brier skill +1.03%; M6+ +0.83%; M4+ count MAE 9.13 vs baseline 11.22.
- 2010–2019 (n=122): M5+ Brier skill -10.65%; M6+ +6.24%; M4+ count MAE 8.48 vs baseline 11.53.
- 2020–2026 (n=85): M5+ Brier skill -3.24%; M6+ -7.58%; M4+ count MAE 10.23 vs baseline 11.69.
- M5+ timing MAE was worse than baseline in all three periods. M6+ timing MAE was also worse in every period.

### Top-k sensitivity (all 329 issues)
- Top-10: M5+ Brier skill -8.34%; M6+ -6.09%; M4+ count MAE 9.49; event coverage 10.62%.
- Top-20: M5+ Brier skill -3.89%; M6+ +0.27%; M4+ count MAE 9.17; event coverage 10.54%.
- Top-50: M5+ Brier skill +1.21%; M6+ +1.52%; M4+ count MAE 9.13; event coverage 10.14%.
- The Brier result changes with the cohort size: top-50 was slightly better than the all-prior baseline on M5+/M6+, while top-10 was worse. The default remains top-20; we do not select top-50 as a new default based on this same held-out sample.

### Spatial interpretation
- At top-20, analog top-five cells covered 996/9,452 observed M4+ events (10.54%), compared with 688/9,452 (7.28%) for the all-prior baseline.
- However, analog top-five cell precision was 24.01% vs baseline 24.56%, and window hit rate was 69.60% vs 76.29%. The analog view covers more events overall but has lower precision and hits fewer issue windows. It does not provide a more accurate epicenter location.

### Conclusion
The analog method improves event-count MAE across the full sample and all decade groups, and its top-five cells cover a larger fraction of observed events. But M5+ occurrence Brier skill is negative in the 2010s and 2020s; M5+/M6+ timing errors are worse; and spatial precision/window hit rate are not better. Performance varies with the number of analogs selected. This is mixed retrospective evidence, not a validated method for predicting individual earthquake time, magnitude, or epicenter.


### Verification addendum — Session 019 / release 0.16.0
- GitHub Actions test run 52039247558 completed successfully: package 0.16.0 installed, all 71 tests passed, and the `backtest-analogs --help` smoke test passed.
- Backtest run 52039214410 completed successfully using the period/top-k reporting code. It evaluated the same 329 chronological issue windows, emitted all three decade groups and top-10/20/50 sensitivity results, and uploaded artifact 17947536575.
- The robustness report ZIP is `quake-lab-analog-backtest-0.16.zip`; the workflow report remains available as artifact 17947536575 through 2027-03-27.


## 2026-12-27 — Session 020: paired moving-block bootstrap uncertainty

### Objective
Quantify uncertainty in the analog-minus-baseline performance differences while partially preserving serial dependence between successive 30-day evaluation issues.

### Files changed
- `src/quake_lab/research/analog_backtest.py` — added deterministic moving-block resampling for paired per-issue differences in M5+/M6+ Brier score, M4+/M5+/M6+ count MAE, conditional first-event timing MAE, and per-window top-five-cell event coverage.
- `src/quake_lab/cli.py` — added `--bootstrap-block-length` (default 12 issue windows), `--bootstrap-replicates` (default 1,000), and `--bootstrap-seed` (default 192); prints the paired mean difference and 95% bootstrap interval.
- `tests/test_analog_backtest.py` — added deterministic-seed and missing-paired-value tests; the synthetic walk-forward test also verifies bootstrap output.
- `docs/ANALOG_BACKTEST.md`, `README.md`, `CHANGELOG.md`, `pyproject.toml` — documented the method and versioned it as 0.17.0.

### Bootstrap configuration and sign convention
- Resampling unit: contiguous blocks of 12 evaluation issue windows (about one year at the default 30-day issue step).
- Replicates: 1,000; deterministic seed: 192.
- Difference is analog minus all-prior baseline. Negative is better for Brier/count/timing errors; positive is better for location event coverage.
- Timing and location metrics preserve missing values at their original issue positions; each replicate computes the paired mean over valid sampled values.

### First full-sample bootstrap results
The 329-issue historical evaluation produced:
- M5+ Brier difference +0.00380, 95% interval -0.00110 to +0.00872 (includes zero).
- M6+ Brier difference -0.00045, interval -0.01348 to +0.00899 (includes zero).
- M4+ count MAE difference -2.281, interval -4.360 to -0.932 (lower error for analogs across this interval).
- M5+ count MAE difference -0.136, interval -0.287 to -0.002 (small reduction; interval narrowly below zero).
- M6+ count MAE difference -0.011, interval -0.038 to +0.013 (includes zero).
- M4+ first-event timing MAE difference -0.286 hours, interval -0.719 to +0.169 (includes zero).
- M5+ timing MAE difference +1.962 hours, interval +0.597 to +3.162 (analog timing error higher).
- M6+ timing MAE difference +11.000 hours, interval +4.126 to +17.099 (analog timing error higher).
- Per-window top-five-cell event coverage difference +0.00709, interval -0.00900 to +0.02355 (includes zero).

### Verification
- GitHub Actions test run 52039511050 passed 73 tests, including deterministic bootstrap and missing-paired-value coverage.
- Full walk-forward run 52039510983 completed successfully on the new bootstrap implementation with 329 issue windows and uploaded artifact 17947472167.
- Verified JSON artifact `quake-lab-analog-backtest-0.17.zip` contains all 1,000-replicate bootstrap intervals and the expected configuration.
- A duplicate CLI print block was removed after the run; this changes only console formatting, not the analysis values. Final 0.17.0 CI checks are pending.

### Interpretation
The bootstrap intervals reinforce the mixed result: M4+ count error is the clearest reduction; M5+ count MAE is only narrowly below zero; M5+/M6+ occurrence-score differences are uncertain; M5+/M6+ timing errors are higher for analogs; and spatial event-coverage gain is not clearly separated from zero. This remains origin-time retrospective research over a revised USGS snapshot, not a calibrated earthquake prediction system.


### Final verification — Session 020 / release 0.17.0
- GitHub Actions test run 52039751804 completed successfully: package 0.17.0 installed, all 73 unit tests passed, and the `backtest-analogs --help` smoke test passed.
- Walk-forward run 52039510983 completed successfully on the bootstrap-enabled implementation and uploaded artifact 17947472167. It evaluated 329 chronological issue windows and produced all nine paired moving-block bootstrap comparisons.
- The final CLI cleanup removed a duplicate bootstrap-summary print block without changing calculations. A subsequent walk-forward run 52039663895 also completed successfully with the same numerical results and artifact 17948175641.
- The final 0.17.0 artifact is `quake-lab-analog-backtest-0.17-final.zip`, containing the 329-window JSON report and the full bootstrap intervals.


### Top-k bootstrap interval addendum — Session 020
- Top-10 M5+ Brier difference was +0.00817 with 95% interval +0.00261 to +0.01429, favouring the all-prior baseline.
- Top-20 M5+ Brier difference was +0.00380 with interval -0.00110 to +0.00872; top-50 was -0.00119 with interval -0.00474 to +0.00199. The top-50 point estimate was better, but its interval spans zero.
- Top-10/20/50 M4+ count-MAE differences were -1.96, -2.28, and -2.32 respectively; all three block-bootstrap intervals were below zero.
- This supports count estimation as the clearest benefit; it does not support better M5+/M6+ timing or precise location prediction. The default remains top-20.


### Final 0.17.0 rerun with corrected CLI sign label
- Walk-forward run 52039895286 completed successfully using package 0.17.0, ran 73 tests, evaluated 329 issues, and uploaded artifact 17947303103.
- The CLI now explicitly states the sign convention: negative analog-minus-baseline favours analogs for Brier/count/timing error, while positive favours analogs for spatial event coverage.
- The final verified JSON artifact was downloaded as `quake-lab-analog-backtest-0.17-verified.zip`; its content includes 329 evaluation rows and the 1,000-replicate, 12-issue-block bootstrap intervals.


## 2026-12-27 — Session 021: observed-availability provenance and as-of snapshots

### Objective
Separate earthquake origin time, USGS feature update time, QUAKE-LAB request time, and QUAKE-LAB poll-completion time. Build a point-in-time catalog that excludes any feature version not confirmed by the selected cutoff.

### Files created
- `src/quake_lab/research/availability.py` — revision JSONL validation, SHA-256 verification, observation-time audit, and as-of FeatureCollection reconstruction.
- `tests/test_availability.py` — tests for version selection at a cutoff, unknown legacy exclusion, future-origin filtering, capture-delay metrics, hash mismatch, and incomplete JSONL lines.
- `docs/AVAILABILITY_PROVENANCE.md` — timestamp semantics, polling limits, audit usage, and strict-backtest readiness.

### Files changed
- `src/quake_lab/storage.py` — revision records now retain poll request start, conservative poll-completion time, earliest known timestamped observation by event ID, and explicit availability-time basis. Missing versions in an existing snapshot are seeded as unknown unless the same feature is present in the live response.
- `src/quake_lab/cli.py` — new `revision-audit` command writes an availability audit and a point-in-time GeoJSON snapshot, with optional `--as-of`.
- `tests/test_core.py` — tests first-known timestamps, request bounds, and correct treatment of a current snapshot version seen in the live response.
- `.github/workflows/collect.yml` — rolling USGS collection changed from 7 to 30 days; added the revision audit/snapshot and uploads their report artifacts.
- `.github/workflows/tests.yml` — added `revision-audit --help` smoke test.
- `docs/DATA_SOURCES.md`, `docs/RESEARCH_PLAN.md`, `README.md` — clarified point-in-time source provenance and added Phase 8.
- `pyproject.toml`, `CHANGELOG.md` — versioned as 0.18.0.

### Timestamp semantics
- `request_started_at_utc` is the start of the query/poll.
- `observed_at_utc` is when the poll completed and the exact feature version had been received. The feature may have been published at any time between request start and poll completion; exact source publication time is not inferred.
- `first_known_observed_at_utc` is the earliest timestamped poll completion observed for the event ID. It is not fabricated for legacy versions.
- `properties.updated` remains a source-supplied update field and is never treated as first publication.
- Unknown-time legacy versions remain excluded from as-of snapshots. As-of selection uses only the latest version observed by the cutoff and excludes missing/future origin times.

### Actual revision-log baseline before the new 30-day poll
- 12 recorded versions across 11 distinct USGS event IDs.
- All 12 current records had observation timestamps, from 2026-12-26T12:49:29Z to 2026-12-26T21:51:52Z.
- One event ID had two recorded versions.
- This is only about nine hours of timestamped history, not a sufficient sample for a chronological forecast backtest. The 1973-onward historical catalog still has unknown event-level availability times.

### Verification
- The first CI test attempts exposed a test-fixture escaping error (literal backslash-n instead of JSONL newline) and a test calling the internal as-of function without passing records through the validated JSONL reader. Both were fixed.
- CI run 52040786498 completed successfully on the fixed test fixture: 78 unit tests passed and `revision-audit --help` passed.
- Final 0.18.0 package tests and the first live 30-day collection/audit are pending.

### Limitations and next step
- The 30-day rolling query improves the chance of seeing revisions while an event remains in the query window, but cannot guarantee capture of changes published after that event leaves the window.
- A point-in-time catalog is an as-observed-by-QUAKE-LAB reconstruction, not an exact USGS publication-time archive.
- Accumulate a sufficiently long timestamped history before starting a strict observed-as-of walk-forward backtest. Do not retrofit timestamps onto the multi-decade backfill.

## 2026-12-27 — Session 022: revision-log integrity diagnostics

### Objective
Make the timestamped USGS revision archive auditable for append-only integrity and provenance-field completeness before using it in future point-in-time evaluations.

### Files changed
- `src/quake_lab/research/availability.py` — audit repeated `(event_id, feature_sha256)` keys, per-event observation-time regressions, conflicting first-known timestamps, and negative USGS-update-to-capture delays. Report distinct version counts and request-start/first-known field coverage.
- `tests/test_availability.py` — add synthetic duplicate-version, out-of-order timestamp, conflicting first-known, metadata-coverage, malformed-properties, and invalid-boolean cases.
- `docs/AVAILABILITY_PROVENANCE.md`, `README.md` — document the integrity and provenance-coverage report sections.
- `CHANGELOG.md`, `pyproject.toml` — prepare version 0.18.1.

### Existing archive inspection
- The committed `data/raw/usgs_event_revisions.jsonl` contains 65 records across 64 distinct event IDs; one event has two recorded versions.
- No duplicate `(event_id, feature_sha256)` pairs were present in this snapshot.
- The existing 65 records contain observation timestamps but predate the request-start and first-known fields. The new coverage metrics expose this gap rather than fabricating missing timestamps.
- The archive is left unchanged; all new integrity findings are diagnostic and never reorder or repair source records.

### Verification
- Added tests exercise intentionally malformed synthetic histories for each new diagnostic.
- Pull request #1 opened from `development/revision-log-integrity-audit`; GitHub Actions run 52045426008 was queued at the time of this entry. Record the final result after completion.

### Verification addendum — Session 022
- GitHub Actions test run 52045426008 completed successfully: package installation, all unit tests, and CLI help smoke tests passed on the implementation commit.
- After the work-log update, test run 52045456565 also completed successfully on the latest branch head.
- Pull request #1 was marked ready after CI succeeded and squash-merged into `main` as commit `5845cf6331bf647123c20271e8b193fdf0dbe6db`.

### Session 022 extension — first-known semantic validation
- Added a consistency check that compares every recorded first-known timestamp with the earliest timestamped observation for that event. This catches a consistently wrong value as well as conflicts between revisions.
- Added an explicit integrity status and issue-category list, including negative USGS-update-to-capture delays.
- Added synthetic coverage for an event whose first revision predates the first record carrying a first-known field.

### Session 022 extension — CLI audit summary
- `revision-audit` now prints the integrity status, detected issue categories, duplicate/order/first-known mismatch counts, and request-start/first-known timestamp coverage to the terminal as well as saving them in JSON.
- Integrity anomalies remain visible diagnostics and do not change the command's exit status or modify the append-only log.

## 2026-12-27 — Session 023: retrospective activity-rate scan

### Objective
Add a reproducible, non-operational statistical screen for differences between recent and baseline USGS Japan-area M4+ event rates, stratified by region, depth, and magnitude.

### Implementation
- `src/quake_lab/research/activity_scan.py` — merges historical and recent USGS features by event ID, preferring recent versions; filters to the common M4+ magnitude floor; constructs exact non-overlapping recent/baseline windows; stratifies by the Japan rectangle, 2-degree cells, all-depth totals and three depth bands; tests equal Poisson rates with an exact conditional two-sided binomial test; applies Benjamini–Yekutieli adjustment across all tested strata.
- `src/quake_lab/cli.py` — adds `quake-lab activity-scan` with reproducible cutoff selection, input hashes, merge counts, output report, and terminal summary.
- `tests/test_activity_scan.py` — covers exact p-values, multiple-testing adjustment, source-version precedence, half-open windows, spatial/depth/magnitude strata, sparse-baseline skipping, validation, and CLI output generation.
- `docs/ACTIVITY_RATE_SCAN.md`, `docs/RESEARCH_PLAN.md`, `docs/DATA_SOURCES.md`, `README.md` — document the research method and limitations.
- `.github/workflows/tests.yml`, `.github/workflows/collect.yml` — add CLI smoke coverage and scheduled report artifact generation.
- `CHANGELOG.md`, `pyproject.toml` — prepare version 0.19.0.

### Method and safeguards
- Historical catalog floor is M4.0, so the scan rejects lower thresholds rather than comparing an incomplete historical lower-magnitude catalog with recent lower-magnitude events.
- The recent cutoff defaults to the source response `metadata.generated` time, not command runtime, and both input-file SHA-256 hashes are retained.
- The exact conditional binomial test conditions on the combined count, with the recent-window exposure fraction handling unequal durations.
- Benjamini–Yekutieli q-values are used across tested strata. A minimum baseline count prevents sparse strata from receiving unstable tests.
- This is a current-vintage retrospective catalog screen, not a strict as-of replay. Earthquake clustering/aftershocks, catalog completeness changes, and source revisions can invalidate the simple Poisson assumptions. It is not a warning or an impending-event predictor.

### Verification status
- Synthetic statistical and CLI integration tests have been added. GitHub Actions verification is pending on this branch; record the exact run and result after completion.

### Session 023 extension — magnitude-type composition audit
- Added per-window USGS `magType` counts and fractions to the activity scan output.
- Added total-variation distance between recent and baseline magnitude-type distributions as a descriptive catalog-composition diagnostic; it does not normalize or cross-calibrate magnitude scales.
- Added synthetic regression coverage for a deliberate change in magnitude-type mix, and printed the composition summary in CLI output.

### Verification addendum — first scheduled activity-rate scan

- The activity-scan implementation in PR #2 passed GitHub Actions test run #285 (run ID 52046437321): all unit tests and CLI help checks succeeded.
- PR #2 was squash-merged into `main` as `d0b184c76767c0de95cb580db29316f57a0f8d74`.
- Main-branch CI run #286 (52046620474), walk-forward run #28 (52046620456), and collection run #83 (52046620482) all completed successfully. The collection workflow executed the activity-scan step and uploaded `quake-lab-activity-rate-scan` (artifact ID 17949809034).
- First report cutoff: 2026-12-27T01:55:07Z. Recent window: 2026-11-27T01:55:07Z to 2026-12-27T01:55:07Z (30 days); baseline: 2025-11-27T01:55:07Z to 2026-11-27T01:55:07Z (365 days).
- Source merge: 65,038 historical features plus 64 recent features; all 64 recent IDs overlapped the historical catalog and the recent versions were preferred. The merged unique catalog contained 65,038 event IDs.
- Eligible events in the two windows: 1,763 baseline and 64 recent, all M4.0+. There were 175 tested strata; 611 sparse strata were skipped for not meeting the minimum baseline count.
- Four strata passed Benjamini–Yekutieli FDR 0.05; all four were decreases, and no increase passed:
  - Japan rectangle, all depths, M4+: rate ratio 0.4417; q=1.9463e-10.
  - Japan rectangle, shallow 0–70 km, M4+: rate ratio 0.3757; q=1.9463e-10.
  - 40–42°N, 142–144°E cell, all depths, M4+: rate ratio 0.2135; q=0.04764.
  - Same cell, shallow 0–70 km, M4+: rate ratio 0.2173; q=0.04764.
- These values are a single retrospective current-vintage USGS catalog comparison. The test assumes independent Poisson counts; earthquake clustering/aftershocks and catalog completeness changes can make p-values optimistic. The result is not a prediction, alert, or evidence about the likelihood of a future large earthquake.

## 2026-12-27 — Session 024: 24-hour event clustering diagnostics

### Objective
Expose how concentrated event counts are within each tested stratum, so the independent-Poisson assumption behind the exact conditional rate test can be inspected rather than accepted implicitly.

### Files changed
- `src/quake_lab/research/activity_scan.py` — aggregate each tested stratum into equal 24-hour elapsed-time bins and report active-bin count/fraction, maximum bin count, and Fano factor (sample variance / mean) for both time windows.
- `tests/test_activity_scan.py` — add a synthetic example with equal total counts but different temporal concentration; verify that the rate test p-value is unchanged while the recent Fano factor reflects clustering.
- `src/quake_lab/cli.py` — print baseline-to-recent Fano factors on significant strata and explicitly label them descriptive, not a correction.
- `docs/ACTIVITY_RATE_SCAN.md`, `README.md` — explain interpretation and limitations.

### Safeguards
- The Fano factor is descriptive only; it does not alter raw p-values, BY q-values, or significance decisions.
- A high value is consistent with temporal clustering or rate heterogeneity, not proof of aftershock dependence.

### Verification addendum — magnitude-type composition on scheduled catalog

- After PR #3 was merged, main test run #289 (52047011470), walk-forward run #29 (52047011520), and collection run #84 (52047011454) completed successfully.
- Collection run #84 uploaded activity report artifact 17950053685 using package 0.19.1.
- For the 365-day baseline window, magnitude-type counts were `mb=1,478`, `mwr=80`, and `mww=205`. For the 30-day recent window they were `mb=56`, `mwr=1`, and `mww=7`.
- The recent-versus-baseline magnitude-type total-variation distance was 0.03666. This is a descriptive difference in catalog composition only; it does not establish that reported magnitude scales are interchangeable or remove scale-dependent detection effects.
- The rate-screen summary remained four Benjamini–Yekutieli-significant decreases and no significant increases. These results retain the current-vintage catalog, event-clustering, and independent-Poisson limitations recorded above.

## 2026-12-27 — Session 025: moving-block bootstrap rate uncertainty

### Objective
Add an uncertainty interval for the difference between recent and baseline daily event rates while partially preserving serial dependence within each comparison window.

### Implementation
- `src/quake_lab/research/activity_scan.py` — add deterministic moving-block resampling of per-stratum 24-hour count sequences, reporting a 95% percentile interval for recent-minus-baseline rate difference per day.
- `src/quake_lab/cli.py` — expose replicate count, block length, and seed; print the interval with flagged strata.
- `tests/test_activity_scan.py` — verify interval shape/order and deterministic output for the same seed; reject invalid bootstrap configuration.
- `docs/ACTIVITY_RATE_SCAN.md`, `README.md` — document the resampling method and its limitations.
- `CHANGELOG.md`, `pyproject.toml` — prepare version 0.19.3.

### Safeguards
- Default: 500 replicates, 7-day blocks, deterministic seed 192.
- The interval is an additional descriptive uncertainty result and does not replace raw p-values, Benjamini–Yekutieli q-values, or their decisions.
- Block bootstrap only partially captures short-range dependence; it does not correct catalog incompleteness, nonstationarity, long sequences, or model misspecification.

### Verification addendum — moving-block bootstrap release 0.19.3

- PR #5 was merged into `main` as `a1de42f51b07a5bcbdd9052bbff9eb235721845b`.
- PR CI run #293 (52047637343) passed all unit tests and CLI help smoke tests. Main CI run #294 (52047754911), collection run #86 (52047754927), and analog backtest run #31 (52047755063) all completed successfully.
- Main collection run #86 uploaded `quake-lab-activity-rate-scan` artifact ID 17951540999. The artifact was inspected from the actual ZIP output.
- The analysis cutoff and time windows are unchanged from the 0.19.1/0.19.2 run: cutoff 2026-12-27T01:55:07Z, recent 30 days, preceding baseline 365 days.
- Bootstrap configuration: 500 replicates, 7-day moving blocks, seed 192; effective block lengths are seven days in both windows. The report includes a deterministic SHA-256-derived seed per stratum.
- The four Benjamini–Yekutieli-significant decreases had these 95% moving-block intervals for recent-minus-baseline rate difference per day:
  - Japan rectangle, all depths, M4+: [-3.4551, -2.0484].
  - Japan rectangle, shallow 0–70 km, M4+: [-2.9741, -1.6395].
  - Cell 40–42°N, 142–144°E, all depths, M4+: [-0.8260, -0.2517].
  - Same cell, shallow 0–70 km, M4+: [-0.8546, -0.2245].
- Each interval is below zero for these four selected strata. This is supplementary uncertainty evidence on the same retrospective catalog comparison, not an independent validation period. The overlapping regional/cell/depth strata are correlated, and the bootstrap does not repair catalog incompleteness, later source revisions, or long-duration dependence.
- The exact-test/BY summary remains four decreases and zero increases. The bootstrap interval does not modify p-values, q-values, or significance decisions.

## 2026-12-27 — Session 026: magnitude-distribution completeness diagnostic

### Objective
Expose changes in observed magnitude-band proportions between the recent and baseline windows, particularly near the historical M4.0 catalog floor, without claiming to estimate or correct catalog completeness.

### Implementation
- `src/quake_lab/research/activity_scan.py` — aggregate eligible events into fixed M4.0–4.4, M4.5–4.9, M5.0–5.4, M5.5–5.9, and M6.0+ bins; report per-window counts/proportions and total-variation distance.
- `src/quake_lab/cli.py` — print the magnitude-band distribution and composition distance.
- `tests/test_activity_scan.py` — verify expected per-window bin counts and total-variation distance on a synthetic fixture.
- `docs/ACTIVITY_RATE_SCAN.md`, `README.md` — clarify that this is a catalog-composition warning only.
- `CHANGELOG.md`, `pyproject.toml` — prepare version 0.19.4.

### Safeguards
- Does not change event inclusion, rate counts, p-values, q-values, bootstrap intervals, or significance decisions.
- Does not infer a formal completeness magnitude, cross-calibrate magnitude scales, or claim equal detection completeness across periods.

### Verification addendum — magnitude-band composition release 0.19.4

- PR #6 was squash-merged into `main` as `fee2c33e278af67d76bbe5fc39af112df1c7a335`.
- PR CI run #297 (52048154362) passed. Main CI run #298 (52048249307), collection run #87 (52048249302), and analog backtest run #32 (52048249276) all completed successfully.
- Collection run #87 uploaded the `quake-lab-activity-rate-scan` artifact ID 17951525841; the generated JSON report was downloaded and inspected.
- The analysis cutoff remained 2026-12-27T01:55:07Z; event counts remained 1,763 baseline and 64 recent.
- Magnitude-band counts (baseline / recent):
  - M4.0–4.4: 990 / 29
  - M4.5–4.9: 589 / 25
  - M5.0–5.4: 121 / 8
  - M5.5–5.9: 40 / 1
  - M6.0+: 23 / 1
- Total-variation distance between magnitude-band proportions: 0.11548. This is a descriptive catalog-composition difference, not an estimate of completeness or a magnitude-scale correction.
- Magnitude-type total-variation distance remained 0.03666.
- The BY summary remained four significant decreases and no significant increases. The same four moving-block 95% intervals as in the 0.19.3 verification were present, since the magnitude-band diagnostic does not alter the inference calculations.

## 2026-12-27 — Session 027: overlapping catalog snapshot difference audit

### Objective
Quantify how much the rolling recent USGS response differs from the historical catalog file for event IDs present in both inputs, without pretending that file-to-file differences form a dated revision history.

### Implementation
- `src/quake_lab/research/activity_scan.py` — compare magnitude, magnitude type, depth, epicenter, origin time, and status for every overlapping event ID; summarize magnitude deltas, depth deltas, and epicenter displacement.
- `src/quake_lab/cli.py` — print the overlapping-ID comparison summary.
- `tests/test_activity_scan.py` — cover magnitude/type/depth/location/status changes and identical-feature behavior.
- `docs/ACTIVITY_RATE_SCAN.md`, `README.md` — explicitly distinguish snapshot disagreement from a confirmed, timestamped source revision.
- `CHANGELOG.md`, `pyproject.toml` — prepare version 0.19.5.

### Safeguards
- Recent features remain preferred for the merged analytic catalog; the difference audit does not modify source features or forecast calculations.
- No exact publication time or revision sequence is inferred. Differences may reflect different retrieval times, query windows, source changes, or representation precision.

### Session 027 extension — exact property-name difference reporting
- Added per-property difference counts, geometry and top-level field difference counts, and a count of feature differences outside the tracked scientific fields.
- Added synthetic checks ensuring the audit names only changed properties and reports empty differences for identical features.
- CLI now prints changed property names, not only the aggregate count.

### Session 027 extension — property-name and top-level-field details
- Added exact per-property difference counts, geometry-change event count, and top-level field difference counts.
- Added an explicit count of events with property changes outside the tracked scientific fields.
- Expanded synthetic coverage to include an untracked `title` property and a top-level `bbox` field.
- Package version advanced to 0.19.6.
