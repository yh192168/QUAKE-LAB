# Changelog

All notable project changes are recorded here. Detailed implementation notes and test outcomes are kept in docs/WORK_LOG.md.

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
