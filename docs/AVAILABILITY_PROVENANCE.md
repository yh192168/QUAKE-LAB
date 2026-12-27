# USGS revision availability and point-in-time catalogs

## Purpose

A historical catalog downloaded today is not the same as the catalog that was available to a forecaster years ago. Magnitude, location, depth, and status can be revised after an event. To avoid using those later revisions in a simulated historical forecast, QUAKE-LAB maintains an append-only, timestamped revision log.

This feature reconstructs what QUAKE-LAB had received by a selected cutoff. It does not reconstruct the exact USGS publication stream because the public feature payload does not give QUAKE-LAB the exact instant when each version first became available.

## Scheduled collection

The collection workflow polls the Japan rectangle hourly over a rolling 30-day origin-time window:

```sh
quake-lab collect --days 30 --region japan
```

The 30-day window is wider than the former 7-day workflow so that later revisions for recent events are more likely to be observed while the event remains in the query interval. It cannot capture revisions that first appear after an event has fallen outside that window; the archive must not be treated as complete for arbitrarily late revisions.

## Revision record semantics

Each distinct USGS GeoJSON feature version is identified by the pair `(event_id, feature_sha256)`. An unchanged version is not appended on every poll.

| Field | Meaning |
|---|---|
| `event_id` | Stable USGS event identifier |
| `feature_sha256` | SHA-256 of the complete normalized source feature JSON structure |
| `request_started_at_utc` | Time QUAKE-LAB began the poll that returned this version |
| `observed_at_utc` | Time the poll completed and QUAKE-LAB had received this exact feature version |
| `first_known_observed_at_utc` | Earliest timestamped poll completion recorded for any version of this event ID |
| `observation_time_unknown` | True for legacy/current-snapshot versions whose original poll time was not recorded |
| `observation_time_basis` | Explains whether the time came from a completed QUAKE-LAB poll or remains unknown |
| `feature` | Full original USGS GeoJSON feature for this version |

The true source publication time is no later than the poll completion time if that poll returned the version. It may have occurred anywhere between request start and response completion. QUAKE-LAB therefore uses `observed_at_utc` as a conservative availability time: never assume a feature was known before the project had completed a poll that returned it.

The USGS `properties.updated` time is preserved inside the feature but is not substituted for first publication or QUAKE-LAB observation time. It may describe a source update time, not the time the project actually received the version.

For legacy versions without a retrieval record, the timestamp remains unknown. If a later version is observed, only that later version receives a known observation time; the old version is not assigned the newer time.

## Audit and snapshot generation

Run:

```sh
quake-lab revision-audit
```

This validates JSONL records and feature hashes, then writes:
- `reports/revision_availability_audit.json` — version counts, known/unknown timestamp coverage, observation date range, revision depth, origin-to-first-timestamped-observation delay, and USGS-updated-to-project-capture delay. The `integrity` section reports a `clean` or `issues_detected` status, lists issue categories, and counts duplicate event-version keys, event-local observation-time regressions, conflicting first-known timestamps, and first-known timestamps that do not equal the earliest known observation for that event. It also flags USGS update-to-capture delays that are negative. The `provenance_field_coverage` section shows how many known records include request-start and first-known timestamps.
- `reports/usgs_asof_latest.geojson` — a point-in-time catalog at the current UTC cutoff, reconstructed from timestamped revisions.

Integrity findings are diagnostic and do not silently rewrite or reorder the append-only source log. Duplicate version records, timestamp regressions, or conflicting first-known values should be investigated before using the archive for strict historical evaluation.

Choose a historical cutoff explicitly:

```sh
quake-lab revision-audit \
  --as-of 2026-12-27T00:00:00Z \
  --snapshot-output reports/usgs_asof_20261227T000000Z.geojson \
  --output reports/revision_audit_20261227.json
```

For the snapshot, each event ID contributes its latest revision whose poll-completion time is no later than the cutoff. The snapshot excludes:
- versions marked with unknown observation time;
- versions observed after the cutoff;
- events with missing origin time;
- events whose origin time is later than the cutoff.

The snapshot metadata records the cutoff and the availability-time basis. It avoids including counts of later-observed revisions in the snapshot metadata.

## Current readiness and strict backtesting

The multi-decade USGS backfill in `data/raw/usgs_historical_japan_m4.geojson` has origin times and present-day feature values, but not original event-level availability timestamps. It cannot be made into a strict as-of archive by guessing dates from origin time or `properties.updated`.

The revision log begins only when QUAKE-LAB starts timestamped polling. It must accumulate sufficient continuous history before an as-observed walk-forward backtest can be run with useful training and held-out windows. Until then:
- keep the existing origin-time-only backtest clearly labelled as such;
- use the point-in-time snapshot as a provenance check and future data source;
- do not describe the current small timestamped sample as evidence of earthquake prediction skill.

The next strict backtest should reconstruct each issue-time input only from revisions observed by that issue, use only historically completed outcome windows that were already visible by the issue, and score the next target window separately against a frozen final outcome catalog. Unknown-time legacy records remain excluded from model inputs.
