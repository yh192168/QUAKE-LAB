# Changelog

All notable project changes are recorded here. Detailed implementation notes and test outcomes are kept in docs/WORK_LOG.md.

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

### Important limitation
- JMA XML bulletins are archived as source documents; they are not yet parsed into physical earthquake events. No earthquake prediction model is included.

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
- No earthquake prediction model.
- No official warning or alert capability.
- No JMA XML parser yet.
