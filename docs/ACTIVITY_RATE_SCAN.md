# Retrospective earthquake activity rate scan

## Purpose

The activity scan compares the observed rate of USGS Japan-area M4.0+ earthquakes in two completed catalog-origin-time windows:

- Recent window: the most recent 30 days by default.
- Baseline window: the 365 days immediately before the recent window by default.

The scan describes whether counts in fixed geographic, depth, and magnitude strata differ from the baseline rate. It does not forecast future earthquakes, detect an impending mainshock, or produce an official warning.

## Reproducible inputs

The default inputs are:

- \`data/raw/usgs_historical_japan_m4.geojson\`: the historical USGS Japan rectangle catalog, whose intended magnitude floor is M4.0.
- \`data/raw/usgs_events.geojson\`: the rolling recent USGS Japan rectangle catalog.

The two files are merged by USGS event ID. If an ID occurs in both files, the recent catalog version is preferred. This avoids counting an overlapping event twice and uses the latest recent feature value where available. The JSON report records SHA-256 for both input files and the merge counts.

For overlapping IDs, the report compares historical-file and rolling-recent feature values: magnitude, magnitude type, depth, epicenter, origin time, and status. It also lists property names with differing values, names of changed top-level fields (such as `bbox`), geometry-change counts, and events with property changes outside the tracked scientific fields, so an unclassified JSON change is not hidden behind a single aggregate count. Magnitude deltas, depth deltas, and epicenter displacement are summarized. These are **snapshot differences**, not a dated revision timeline: the files may have been retrieved at different times and with different query parameters, so the comparison cannot establish when or why a source value changed.

The scan enforces a minimum magnitude of M4.0. It does not attempt to compare recent M3 events with a historical catalog whose lower-magnitude events were never collected. JMA observations are excluded; their detection thresholds and magnitude scales are not mixed into the USGS analysis.

By default, the analysis cutoff is the recent GeoJSON \`metadata.generated\` timestamp. This ties the cutoff to the source snapshot rather than to the later time the command happens to run. Use \`--as-of\` to provide an explicit UTC/offset-aware cutoff.

The historical catalog is a current-vintage snapshot. Its event magnitudes, depths, and locations may include revisions made after the origin times. The rate scan is therefore a retrospective comparison of the catalog as currently stored, not a reconstruction of what was known to an analyst at each historical date.

## Time windows and strata

Both time windows are half-open intervals \`[start, end)\`; the event at the recent-window boundary belongs to the recent window, and an event at the cutoff is excluded.

The scan creates strata for:

- The full Japan query rectangle and 2-degree latitude/longitude cells.
- All eligible depths, plus shallow \`[0, 70)\` km, intermediate \`[70, 300)\` km, and deep \`[300, 700]\` km groups.
- Magnitude thresholds beginning at the configured floor and including M5.0+ and M6.0+ where those thresholds are above the floor.

Unknown or out-of-range depth values remain in all-depth counts but do not enter a depth-specific group. Invalid time/magnitude/coordinates and records outside the Japan query rectangle are excluded and counted in the report.

A stratum is tested only when its baseline window contains at least the configured minimum number of events (five by default). Sparse strata are reported as skipped instead of receiving an unstable rate comparison.

The report also includes the magnitude-type mix (`magType`) in each time window and the total-variation distance between the two distributions. This is a catalog-composition diagnostic only: it does not convert magnitude scales or correct magnitudes across types. A large composition change is a reason to interpret the threshold-count comparison more cautiously.

It also summarizes observed magnitudes in fixed, machine-readable bands (`M4.0–4.4`, `M4.5–4.9`, `M5.0–5.4`, `M5.5–5.9`, and `M6.0+`) and reports the total-variation distance between recent and baseline magnitude-band proportions. This can reveal a shift near the historical M4.0 catalog floor or in the relative size distribution. It does not estimate a formal completeness magnitude, correct scale differences, or prove that lower-magnitude events were equally detectable in both periods.

For every tested stratum, the report computes descriptive event-count dispersion over equal 24-hour elapsed-time bins in both windows: active-bin count/fraction, maximum events in one bin, and the Fano factor (sample variance divided by mean daily count). A Fano factor substantially above one is consistent with clustering or rate heterogeneity; it is not a formal test and does not correct the exact binomial p-value.

The scan also reports a 95% percentile interval for the recent-minus-baseline daily-rate difference using a moving-block bootstrap. Contiguous blocks of seven 24-hour bins are resampled independently within each window, preserving short runs of active and quiet days better than an independent-day bootstrap. The default uses 500 replicates and a deterministic seed; the accepted replicate range is 100–10,000. The report records the requested and effective block lengths (the latter is capped by the shorter window). The interval is an additional uncertainty summary, not a replacement p-value, not an FDR-adjusted result, and not proof that the underlying event process is stationary. Block length is a modeling choice; longer-lasting sequences may not be captured by seven-day blocks.

## Statistical method

For a stratum, let \(B\) be its baseline count and \(R\) its recent count. Under equal Poisson event rates across the two windows, conditioning on the total \(B+R\) gives:

\[
R \mid (B+R) \sim \operatorname{Binomial}\left(B+R,\frac{T_R}{T_B+T_R}\right)
\]

where \(T_R\) and \(T_B\) are the recent and baseline exposure durations in days. The scan uses the exact two-sided doubled-tail binomial p-value, rather than comparing raw counts from windows of unequal length.

The report also gives the observed recent-to-baseline rate ratio:

\[
\frac{R/T_R}{B/T_B}
\]

All tested strata are adjusted together with the Benjamini–Yekutieli procedure. This multiple-testing correction is conservative and controls false-discovery rate under arbitrary dependence among valid p-values. The report lists both raw p-values and adjusted q-values; a stratum is flagged only when its q-value is no greater than the configured FDR level.

A flagged increase means only that the observed count rate in that retrospective catalog stratum is unusual under the specified test assumptions. It does not imply that an earthquake of larger magnitude is likely or imminent.

## Usage

Run the default Japan scan:

\`\`\`sh
quake-lab activity-scan
\`\`\`

Specify the time windows and spatial grid:

\`\`\`sh
quake-lab activity-scan \\
  --recent-days 30 \\
  --baseline-days 365 \\
  --min-magnitude 4.0 \\
  --grid-degrees 2.0 \\
  --minimum-baseline-events 5 \\
  --fdr-level 0.05 \
  --bootstrap-replicates 500 \
  --bootstrap-block-days 7 \
  --bootstrap-seed 192
\`\`\`

Use a fixed cutoff for a reproducible rerun:

\`\`\`sh
quake-lab activity-scan --as-of 2026-12-27T00:00:00Z
\`\`\`

The output is \`reports/activity_scan.json\`. It includes the exact windows, configuration, input hashes, merge statistics, data exclusions, skipped strata, every tested stratum, and the significant increase/decrease counts.

The scheduled collector generates this report when the historical catalog is present and attaches it to the workflow run as an artifact.

## Assumptions and limitations

1. The conditional test assumes independent Poisson counts and a constant rate within each compared window. Earthquakes are temporally clustered; aftershock sequences violate simple independence and can make unadjusted p-values optimistic. The per-stratum Fano factor is descriptive context only; it is not a clustering correction. The moving-block interval reflects short-range temporal dependence within each window but cannot repair catalog incompleteness, magnitude revisions, long-memory sequences, or nonstationarity.
2. Benjamini–Yekutieli addresses multiplicity across tested strata. It cannot fix event clustering, catalog incompleteness, network changes, magnitude-scale changes, or model misspecification.
3. A fixed 2-degree grid is a descriptive partition, not a tectonic boundary. Results depend on window lengths, grid size, magnitude thresholds, and the minimum baseline count. These settings should be predeclared for comparisons and should not be tuned to produce a desired signal.
4. USGS reporting and historical coverage vary over time. A clean statistical comparison cannot prove that a source detected every earthquake or that all periods are equally complete. Magnitude-band proportions are only a warning signal for changed catalog composition; they are not a completeness correction.
5. The report is retrospective and is not a validated real-time detector. It must never be used for safety, evacuation, travel, or preparedness decisions.
