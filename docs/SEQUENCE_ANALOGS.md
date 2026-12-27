# Retrospective sequence analog analysis

## Purpose

The `sequence-analogs` command compares the latest seven-day USGS M4+ activity pattern with non-overlapping historical windows of the same duration. It then lists the earthquakes observed during the seven days after each selected historical window.

This is an exploratory analog study. It does not predict the time, epicenter, depth, or magnitude of an individual future earthquake. A similarity score is not a probability, confidence level, or calibrated forecast.

## Historical catalog

Create the reference snapshot with:

```sh
quake-lab collect-history --start-time 1973-01-01T00:00:00Z --min-magnitude 4.0
```

The default snapshot is `data/raw/usgs_historical_japan_m4.geojson`. It queries the broad rectangle 20–50°N and 120–155°E and retains USGS earthquake events with reported magnitude at least 4.0. The requested start date is the beginning of the reference period, not a claim that every earthquake since then is present. Small events, catalog gaps, magnitude-type changes, and historical reporting differences remain important limitations.

The metadata records when this historical snapshot was retrieved. That timestamp is not the original time when each historical event first became available. Consequently, this catalog is suitable for retrospective analog descriptions, not for claiming a leakage-free historical forecast backtest.

## Window construction

At issue time (t), the current activity window is ([t-L,t)), where (L) is `lookback_days` (default 7). Historical windows have the same duration. Each historical window is followed by a separate outcome window of `outcome_days` (default 7).

The default stride is (L + H), where (H) is the outcome horizon. This prevents a historical window from overlapping its own outcome window or another candidate's combined window. Candidate outcomes must end before the current activity window begins.

Only USGS events inside the Japan rectangle with reported magnitude M4.0+ are included. JMA events are not mixed in because source linkage and magnitude-scale comparability have not been validated.

## Similarity score

A transparent weighted score from 0 to 100 combines these descriptive components:

| Component | Weight | Comparison |
|---|---:|---|
| Event count | 15% | Log-ratio similarity of event counts |
| Daily pattern | 15% | Day-by-day normalized count pattern, preserving day order |
| Hour-of-day pattern (JST) | 5% | 24-bin histogram of observed local-hour counts |
| Epicenter centroid | 15% | Great-circle distance between mean coordinates |
| 1° spatial grid | 15% | Total-variation similarity of 1-degree latitude/longitude cells |
| Spatial spread | 10% | Ratio of RMS distance around each window's centroid |
| Magnitude distribution | 15% | Total-variation similarity of M4/M5/M6+ bins |
| Depth distribution | 5% | Total-variation similarity of depth bins |
| Magnitude-type distribution | 5% | Total-variation similarity of reported USGS magnitude types |

These weights are hand-selected research settings, not parameters learned or validated against held-out data. The hour-of-day feature converts the event origin times to Japan Standard Time (UTC+9) and compares the 24 hourly bins. It is a low-weight description of the sample's historical hour distribution, not an estimate of an upcoming event hour. The score only ranks descriptive resemblance. It must not be interpreted as the chance that the current period will repeat a historical sequence.

## What happened afterward

For each selected analog, the report includes the observed M4+, M5+, and M6+ counts in its following outcome window; the time to the first M4+ event; and details of the largest follow-up event, including its historical time, reported magnitude, coordinates, and depth. Up to 25 follow-up event records are retained per analog.

The summary over the top analogs reports empirical fractions and Wilson intervals for windows containing at least one M5+ or M6+ event, plus quantiles of follow-up event counts. The report also compares these fractions with the same outcome statistics across every eligible historical window. This provides context for whether the selected analogs differ from the catalog-wide baseline; it is still a descriptive, similarity-selected comparison, not a calibrated probability. These are descriptive proportions in a similarity-selected historical sample, not probabilities calibrated for the current sequence. A small selected sample is marked `insufficient_analogs`.

## Reproducibility and safeguards

The JSON report stores input-file SHA-256 values, current event coordinates and hourly JST counts, the historical candidate count, component weights, each selected analog's pre-event centroid/hour profile, and its observed follow-up events. Source event identifiers and reported magnitude types are preserved.

The report is not an official warning and must not be used for safety, evacuation, travel, or other protective decisions. In particular, historical follow-up epicenters are not estimates of where a future earthquake will occur.
