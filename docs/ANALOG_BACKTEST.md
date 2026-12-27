# Chronological analog backtest

## Goal

Evaluate whether matching a current seven-day Japan-area USGS M4+ activity window to historical analogs adds measurable information about the following seven days, compared with a simple baseline built from all eligible prior windows.

This is an origin-time-only retrospective walk-forward evaluation. It is not a strict reconstruction of what the catalog contained at the original issue time because historical first-publication timestamps and full revision histories are unavailable for the backfilled decades.

## Run

```sh
quake-lab backtest-analogs --start-date 2000-01-01 --step-days 30 --outcome-days 7 --top-k 20
```

The default report is `reports/analog_backtest.json`. The default issue spacing is 30 days so the seven-day target windows do not overlap. An explicit end date can be passed with `--end-date YYYY-MM-DD`; by default, the command evaluates all fully elapsed windows available in the historical snapshot.

## Chronological information boundary

For each issue time (t):

1. The current feature window is ([t-L,t)), where (L) is the configured lookback (default 7 days).
2. A historical candidate consists of a pre-window of length (L) plus a follow-up/outcome window of length (H) (default 7 days).
3. A historical candidate is eligible only when its follow-up window ends no later than the start of the current feature window, (t-L).
4. Similarity scoring uses only the historical pre-window and current feature window. The candidate's later follow-up is used only to form the analog evidence distribution.
5. The actual held-out outcome is ([t,t+H)). It is accessed only after the analog and all-prior baselines have been constructed.
6. The next issue time is advanced by `step_days`, which must be at least (H) to avoid overlapping evaluation targets.

This ensures that future origin-time events are not used to select analogs for a given issue. The eligible analog history grows chronologically as each evaluation issue advances.

## Compared estimates

The analog estimate uses the top-(k) prior windows ranked by the same fixed feature similarity and softmax weights as `sequence-analogs`. The reference estimate gives every eligible prior window equal weight. Both are recomputed separately at each issue using only candidate windows that passed the chronological cutoff.

## Evaluation metrics

| Target | Metric | Interpretation |
|---|---|---|
| At least one M5+ / M6+ | Brier score | Lower is better for binary event-frequency estimates |
| M4+ / M5+ / M6+ counts | Mean absolute error | Average absolute error in event count per seven-day target |
| First event delay by magnitude threshold | Conditional timing MAE | Absolute hour error, evaluated only when the actual event and a historical timing estimate both exist |
| Observed M4+ locations | Top-five 1-degree cell coverage | Fraction of held-out M4+ events that fall in the five most represented historical cells |

Brier skill is computed relative to the all-prior-window baseline as (1 - BS_{analog}/BS_{baseline}). Positive values mean the analog estimate scored better on the evaluated sample; negative values mean worse. A zero baseline Brier score makes skill undefined.

Top-five cell coverage is a coarse retrospective overlap measure, not geographic precision. It does not imply a predicted epicenter. Timing errors are conditional and must be interpreted together with the number of evaluated windows.

## First evaluation results

The first full run used the USGS Japan M4+ snapshot ending 2026-12-27T01:02:43Z. It evaluated 329 non-overlapping target windows at 30-day issue spacing, from 2000-01-01 through 2026-12-10, with a seven-day lookback and seven-day target. No issue was skipped for insufficient prior history.

| Metric | Similarity analogs | All-prior baseline | Result |
|---|---:|---:|---|
| M5+ Brier score | 0.10166 | 0.09786 | Analog worse (skill −3.89%) |
| M6+ Brier score | 0.16449 | 0.16494 | Nearly identical (+0.27% skill) |
| M4+ count MAE | 9.173 | 11.454 | Analog lower by 19.91% |
| M5+ count MAE | 2.075 | 2.211 | Analog lower by 6.15% |
| M6+ count MAE | 0.436 | 0.447 | Analog lower by 2.50% |
| M4+ first-event timing MAE | 6.15 h | 6.44 h | Slightly better |
| M5+ first-event timing MAE | 34.25 h | 32.29 h | Worse |
| M6+ first-event timing MAE | 56.85 h | 45.85 h | Worse |

For held-out M4+ event locations, the five highest-ranked 1-degree cells covered 996 of 9,452 observed events (10.54%) under the analog view, compared with 688 of 9,452 (7.28%) under the all-prior baseline. This is a coarse hit-coverage measure only; it does not measure how close the cells are to the actual epicenter or how often high-ranked cells contain no event.

The results are mixed. Analog matching improved average event-count errors and top-five cell coverage, but it did not improve the M5+ occurrence Brier score and did not improve M5+/M6+ timing errors. The M6+ Brier difference is very small. This single retrospective experiment is not evidence of operational earthquake prediction skill; catalog-revision and completeness limitations below still apply.

## Stability checks: decade splits and top-k sensitivity

The walk-forward report also divides the evaluated issue dates into calendar-decade groups (for example, 2000–2009, 2010–2019, and 2020–2026). Each period is scored independently with the same chronological cutoff and the same all-prior-window baseline. This helps reveal whether an overall result is concentrated in one era. Periods with few evaluation windows must be interpreted cautiously.

The report also repeats the analog evaluation with different numbers of selected historical windows: top 10, top 20, top 50, and the configured `--top-k` value, where supported by the available prior history. The all-prior baseline remains unchanged for each issue. This is a sensitivity check, not permission to choose whichever top-k value looks best after seeing the held-out results. The default top-k remains fixed at 20.

Spatial evaluation reports three distinct quantities: event coverage (fraction of observed events that fall in the selected five cells), cell precision (fraction of predicted cell slots that contained at least one event), and window hit rate (fraction of evaluation windows with at least one event in the selected cells). These are coarse one-degree-grid retrospective metrics; none measures a precise epicenter error.

## Robustness results: decade and top-k

The 329-window evaluation was also split into issue-date groups. The analog model's Brier skill for M5+ was positive only in the 2000s and negative in the two later periods:

| Issue period | Windows | M5+ Brier skill vs all-prior baseline | M6+ Brier skill vs baseline | M4+ count MAE (analog / baseline) |
|---|---:|---:|---:|---:|
| 2000–2009 | 122 | +1.03% | +0.83% | 9.13 / 11.22 |
| 2010–2019 | 122 | −10.65% | +6.24% | 8.48 / 11.53 |
| 2020–2026 | 85 | −3.24% | −7.58% | 10.23 / 11.69 |

M4+ count MAE was lower than the all-prior baseline in every period. M5+ and M6+ count MAE were also lower in all periods; M6+ count MAE was marginally worse in the 2000s (0.533 vs 0.532). However, M5+ first-event timing MAE was worse in all three periods, and M6+ timing MAE was also worse in every period. The M5+/M6+ occurrence scores vary materially by period, so the full-sample averages should not be treated as stable future probabilities.

Top-k sensitivity, using the same 329 evaluation windows and a fixed all-prior reference, was:

| Selected historical windows | M5+ Brier skill vs baseline | M6+ Brier skill vs baseline | M4+ count MAE | Top-five event coverage |
|---:|---:|---:|---:|---:|
| 10 | −8.34% | −6.09% | 9.49 | 10.62% |
| 20 | −3.89% | +0.27% | 9.17 | 10.54% |
| 50 | +1.21% | +1.52% | 9.13 | 10.14% |

The top-50 setting scored better than the baseline on M5+/M6+ Brier scores in this one evaluation, while top-10 did worse. Count MAE improved as more analog windows were included. This sensitivity means the result depends on the selected cohort size. The default remains top-20; top-50 was not selected as the new default based on these held-out results.

The location metrics show why “coverage” should not be confused with precision. At top-20, the analog view covered 10.54% of observed M4+ events in its five cells versus 7.28% for the all-prior baseline, but cell precision was 24.01% versus 24.56%, and the share of issue windows with at least one hit was 69.60% versus 76.29%. Thus the analog view covered more events in total, but its selected cells were not more likely to contain an event, and fewer windows had any hit. This does not establish more accurate epicenter localization.

These subgroup and sensitivity analyses are exploratory. The decade groups are not independent because historical target windows and training pools are chronologically related; changes in catalog completeness and reporting practice can also affect period comparisons.

## Uncertainty of analog-versus-baseline differences

The evaluation report now includes paired moving-block bootstrap intervals for differences between the analog and all-prior estimates. For every issue date, it first calculates a paired per-window difference, then resamples contiguous blocks of issue dates with replacement. The default block length is 12 evaluation windows (about one year with 30-day issue spacing), with 1,000 replicates and a fixed seed of 192.

A difference is always reported as analog minus all-prior baseline:
- For Brier score, count MAE, and timing MAE, a negative difference favours the analog method.
- For top-five spatial event coverage, a positive difference favours the analog method.

Each interval is a percentile 95% interval over the moving-block bootstrap replicates. Missing paired timing/location values remain missing in their original issue positions; a replicate's mean is computed from the valid paired values it sampled. Results should be treated cautiously when the interval spans zero. Block resampling partly preserves serial dependence between adjacent issue dates, but it does not fix the historical catalog's first-publication/revision-time limitation or guarantee independent training/outcome samples.

The controls are configurable with `--bootstrap-block-length`, `--bootstrap-replicates`, and `--bootstrap-seed`. The default CLI output and JSON include these settings and the paired mean differences/intervals for the full sample, decade splits, and top-k sensitivity cohorts.

## Moving-block bootstrap results

For the top-20 analog configuration, paired moving-block bootstrap used 1,000 replicates, 12 consecutive issue windows per block (approximately one year), and seed 192. The reported differences are analog minus all-prior baseline. Negative values favour analogs for Brier/count/timing errors; positive values favour analogs for spatial event coverage.

| Metric difference | Mean difference | 95% block-bootstrap interval | Interpretation |
|---|---:|---:|---|
| M5+ Brier | +0.00380 | −0.00110 to +0.00872 | Interval spans zero; no clear difference |
| M6+ Brier | −0.00045 | −0.01348 to +0.00899 | Interval spans zero; no clear difference |
| M4+ count MAE | −2.281 | −4.360 to −0.932 | Lower analog error in this sample |
| M5+ count MAE | −0.136 | −0.287 to −0.002 | Small lower analog error in this sample |
| M6+ count MAE | −0.011 | −0.038 to +0.013 | Interval spans zero |
| M4+ timing MAE | −0.286 h | −0.719 to +0.169 h | Interval spans zero |
| M5+ timing MAE | +1.962 h | +0.597 to +3.162 h | Analog timing error higher |
| M6+ timing MAE | +11.000 h | +4.126 to +17.099 h | Analog timing error higher |
| Top-five cell event coverage | +0.00709 | −0.00900 to +0.02355 | Interval spans zero |

The bootstrap interval supports a more cautious conclusion than the raw point estimates: count-error reductions, especially for M4+, are the clearest positive result. M5+/M6+ occurrence Brier differences and the spatial coverage increase are uncertain under this block-resampling scheme; M5+/M6+ timing errors are worse. These intervals are conditional on this fixed historical snapshot, model weights, and issue schedule. They are not probabilities of future earthquakes.

Top-k bootstrap intervals show the same sensitivity. At top-10, the M5+ Brier difference was +0.00817 (95% interval +0.00261 to +0.01429), favouring the all-prior baseline. At top-20 it was +0.00380 (−0.00110 to +0.00872), while at top-50 it was −0.00119 (−0.00474 to +0.00199); the top-20 and top-50 intervals both span zero. Thus the apparent M5+ Brier advantage at top-50 is not cleanly separated from no difference by this bootstrap. For M4+ count MAE, the analog-minus-baseline differences were −1.96 (top-10), −2.28 (top-20), and −2.32 (top-50); all three corresponding 95% intervals were below zero. This supports a more stable count-error reduction than event-occurrence or timing improvement.


## Data limitations

- The historical source is USGS-only, within 20–50°N and 120–155°E, and restricted to reported magnitude M4.0+.
- The backfilled catalog is a current retrospective snapshot. It may contain magnitude, location, or other revisions published after a historical issue time. The original first-publication availability time for every old event is not known.
- Earthquake detection thresholds, network coverage, magnitude types, and catalog completeness change substantially over decades.
- The hand-selected similarity weights and softmax temperature are fixed for this experiment. They are not tuned on the held-out evaluation outcomes.
- Results describe this particular retrospective sample and must not be treated as an operational probability, warning, or safety decision.

A positive score on this one snapshot would be preliminary evidence only. Stronger validation requires genuinely archived catalog versions with first-seen timestamps, frozen model parameters, additional time periods, and independent source comparisons.
