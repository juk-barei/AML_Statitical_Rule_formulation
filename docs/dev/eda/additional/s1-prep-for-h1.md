# S1 preparation for H1 (`additional/14`–`16`)
<!-- Created: 2026-12-09 | Edit count: 1 -->

## Purpose

Descriptive EDA that closes the H1 design gaps before hypothesis testing. No
inferential tests except a 2×2 independence diagnostic. Three figures:
hold-time variants/censoring (`14`), analytic frames + conjunction (`15`), and
design preview (`16`).

All metrics join the cached wallet-level hold-time artifact
(`*_s1_hold_time_wallet.parquet`, see `s1-hold-time.md`) to eligible
`wallet_features` rows (both USDT directions > 0) by `wallet_address`. The join
runs in DuckDB (the hold frame is registered as `hold_frame`); pandas only sees
small aggregates, so the 100k-row query guard is never hit.

## Figure 14 — variants, n_out, censoring

- **A.** Boxplot of `log10(avg_hold_time_prop)` per cohort (positive holds only;
  zero-hold noted in the footer). Shows the reversal: illicit/suspicious medians
  are higher (slower) than licit.
- **B.** `%≤3m` and `%≤15m` (prop mean) per cohort — licit has the highest short-hold
  share, opposite the rule premise.
- **C.** `n_out` distribution (share by bin `1,2,3-4,5-9,10-49,50+`). MIN is noisier
  when `n_out` is small.
- **D.** Unspent inflow at cutoff (`pct_vol_unspent_at_cutoff`): mean and `%>50%`.
  Higher unspent = more likely censored/left-censored.

CSV is long-format (`section, wallet_class, key, value`) covering all six
variants (`prop/fifo × mean/median/min`) + n_out + unspent. The `min` variants
require the `min_hold_time_*` artifact columns added alongside this phase;
`median_over_min_median` is the per-wallet spread (median/min) that explains the
MIN-vs-average flip (one fast out + many slow outs ⇒ MIN small, average large).

## Figure 15 — analytic frames + conjunction

- **A.** Three frames as `% of eligible`: `continuous` (positive hold & ratio),
  `S1 pass (avg hold)` = `avg_hold_time_prop ≤ 900 AND ratio ≥ 0.95`, and
  `S1 pass (MIN proxy)` = `h1_pass_15m = 1 AND ratio ≥ 0.95`.
- **B.** The 2×2 `{hold≤15m} × {ratio≥0.95}`: observed joint rate vs the rate
  expected if the two components were independent. `lift = observed/expected > 1`
  means they co-occur more than chance (the conjunction carries some information),
  but the absolute levels still show licit > illicit under the faithful average.

CSV carries `frames` and `conjunction` sections (counts, probabilities, lift,
χ² with df=1).

## Figure 16 — design preview

- **A.** Suspicious seed-cluster size distribution (`log10`), singleton share, and
  the one-way random-effects **ICC of `log1p(avg hold)`**. ICC > 0 means the
  suspicious arm is not iid → H1 must use a seed-cluster bootstrap (Step 4/5).
- **B.** **MDE** at actual n (illicit vs licit, α=0.05, power=0.80, two-sided):
  Cohen's d and risk-difference MDE. Large n ⇒ tiny detectable d, so "no
  significant difference" would be uninformative.
- **C.** Median days since each cohort's **last valid transaction** (from
  `clean_transactions` max timestamp vs the ledger cutoff). Illicit is less
  recently active than licit → asymmetric censoring risk H1 must report/exclude.

CSV carries `cluster`, `mde`, and `recency` sections.

## Key readings (snapshot `phase1_transformed_transform_20261127T224625Z`)

- Hold reversal confirmed across variants: illicit slower than licit on prop mean;
  licit `%≤15m ≈ 28%` vs illicit `≈ 8%`.
- S1 pass (avg) illicit `≈7.3%` vs licit `≈26.5%`; MIN proxy flips (illicit up).
- Conjunction lift `1.2–1.4` (components positively associated, modest).
- Suspicious ICC(`log hold`) `≈0.10` (dependent); MDE d `≈0.03`, RD `≈0.8pp`.
- Illicit median days-since-last `≈105` vs licit `≈20` → censoring asymmetry.

## Limits

- Descriptive only; cohorts are differently selected, so these are not
  inferential claims.
- `last_active` is derived from `clean_transactions` max timestamp per wallet; it
  scans the ledger (one aggregate pass), not a stored ETL column.
- The ICC is a preview on `suspicious`; the formal Step-4 test lives in the H1
  pipeline.

## Verify

```bash
python -m unittest src.scripts.eda.additional.tests.test_s1_prep
python -m src.scripts.eda.additional.main --mode full
```
