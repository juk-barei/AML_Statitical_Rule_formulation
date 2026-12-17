# S1 out/in USDT volume ratio (`additional/13`)
<!-- Created: 2026-12-08 | Edit count: 1 -->

## Purpose

S1 has two conjuncts (`docs/dev/hypothesis_testing/general/all_hypothesis.md`):
**average holding time < 15 min** AND **out/in USDT volume ratio ≥ 0.95**.
The hold-time half is figures 10–12 (`s1-hold-time.md`). This note covers the
second half, `in_out_vol_ratio_usdt`, and figure 13.

## Definition and denominator

`wallet_features.in_out_vol_ratio_usdt = usdt_out_volume / usdt_in_volume`
(`05_wallet_features.sql:62-66`), and it is **NULL unless both directions are
> 0**. The denominator for every share/quantile in figure 13 is therefore the
cohort's **eligible** count (both directions positive), never the whole cohort.
On snapshot `phase1_transformed_transform_20261127T224625Z` that is **300,671**
wallets.

The common `AVG(CASE WHEN ratio >= 0.95 ...)` over *all* wallets silently
divides by the whole cohort (including both-directions failures). The metric
filters to eligible rows first, then averages, so the share is over eligible.

## Why this feature is descriptive, not discriminative

The ratio gate does **not** separate illicit from licit; if anything it leans the
wrong way. Eligible-only, snapshot `20261127`:

| cohort | n eligible | median | %≥0.95 | %==1.0 |
| --- | --- | --- | --- | --- |
| illicit | 13,900 | 1.0 | 74.5% | 15.2% |
| licit | 51,677 | 1.0 | **78.3%** | 31.7% |
| suspicious | 225,970 | 1.0 | 60.1% | 7.0% |
| unlabeled | 9,124 | 1.0 | 53.7% | 6.8% |

- The median is exactly `1.0` in every cohort: most wallets spend roughly what
  they receive, which legitimate operational wallets also do.
- The `≥0.95` gate passes **more licit than illicit**. The ratio is a
  **conjunction term**, not a ranking signal; the rule's separation (if any)
  lives on the hold-time side, not here.

## The point mass at 1.0

Spending exactly the received amount (`out == in`) puts a large atom at ratio
`1.0` — 15% (illicit) to 32% (licit). This is why the histogram shows a spike at
1.0, and why a naive KDE would look pathological. The summary CSV reports
`share_eq_1` explicitly.

## Figure 13 — histogram + ECDF

A 2×4 grid (two rows × four cohorts), one column per cohort:

- **Top row:** histogram of the ratio on a **log x-axis**; y = share of that
  cohort's eligible wallets per bin (%). Markers: `0.95` (S1 gate, solid black)
  and `1.0` (break-even, dashed navy); box annotates median, `%≥0.95`, `%==1.0`.
- **Bottom row:** ECDF of the ratio; the curve height at `0.95` is exactly the
  share clearing the gate, read directly.

Display is clipped to `[0.01, 100]` on the log x-axis because the raw ratio
spans ~`1e-9` to ~`1e12`. Out-of-window mass is reported in the summary CSV as
`share_below_window` / `share_above_window`; the bins cover the window only, so
bar shares need not sum to 100%.

## Summary CSV (`kimhong_13_s1_out_in_ratio.csv`)

Per cohort: `n_eligible`, `min_val`, `p05`, `p25`, `p50`, `p75`, `p95`, `p99`,
`max_val`, `mean`, `share_ge_threshold` (≥0.95), `share_ge_1`, `share_eq_1`,
`share_lt_05`, `share_gt_2`, `share_below_window`, `share_above_window`.

## Limits

- Descriptive only: cohorts are differently selected (eligibility rate illicit
  81.5% vs licit 1.0%), so the panels are not comparable samples and this is not
  a hypothesis test.
- No sample-size normalisation beyond share-y; medians are read per group and
  are not weighted across cohorts.
- The `0.95` gate is a made-up Phase-1 cutoff; the raw ratio is unchanged.

## Verify

```bash
python -m unittest src.scripts.eda.additional.tests.test_s1_ratio
python -m src.scripts.eda.additional.main --mode full
```
