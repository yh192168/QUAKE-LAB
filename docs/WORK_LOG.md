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
