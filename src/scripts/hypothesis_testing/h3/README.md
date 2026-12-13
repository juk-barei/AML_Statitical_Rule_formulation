# `hypothesis_testing/h3` — Spraying & Funneling (S3)

<!-- Created: 2026-12-13 | Edit count: 1 -->

Tests `H3` (`S3`): a wallet passes when **one** 1.5 h window has

- **fan-out:** `out-degree > 7` **and** amount `CV < 0.05`, or
- **fan-in:** `in-degree >= 7` **and** amount `CV < 0.05`.

USDT valid transactions only (`is_valid_for_features`, `token_symbol = 'USDT'`).
Candidate wallets: `out_degree_usdt >= 8 OR in_degree_usdt >= 7` from the
lifetime degrees in `wallet_features`.

## Data path

`wallet_features` has lifetime degrees/CV, not windowed ones. `data.py`:

1. draws candidate wallets with the injected sampler (`capped` or `matched`);
2. registers that wallet list in DuckDB and scans `clean_transactions` for USDT
   events touching those wallets (out and in);
3. per wallet and direction, scans forward windows `[t, t + 5400s)` with a
   two-pointer multiset (distinct counterparties, count, sum, sum of squares) so
   each window is O(1);
4. flags `s3_pass_out` (`degree > 7`), `s3_pass_in` (`degree >= 7`), and
   `s3_pass = out OR in`, plus `max_*_degree` and `min_cv_at_max_degree`.

**Critical:** degree and CV are evaluated **in the same window**. The EDA figure
07 (`eda/additional`) aggregated `MAX(window_degree)` and `MIN(window_amount_cv)`
independently, which can combine two different windows; that is not the rule and
overstates the trigger rate.

## Steps

- **Step 4:** candidate n-flow, suspicious seed-cluster ICC on `out_max_degree`.
- **Step 5:** two-proportion contrasts (Wilson CI, Newcombe RD, z/Fisher) for
  `s3_pass`, `s3_pass_out`, `s3_pass_in`, illicit vs licit.
- **Step 6:** (proportion path; no parametric post-hoc needed).
- **Step 7:** Cliff's δ on `out_max_degree` + seed-cluster bootstrap
  (illicit − suspicious); grouped-bar figure.
- **Step 8:** `verdict.md`.

## Run

```bash
# before_resampling (capped): illicit census + capped other arms
python -m src.scripts.hypothesis_testing.h3.main --sampler capped

# after_resampling (matched tripartite cohort)
python -m src.scripts.hypothesis_testing.h3.main --sampler matched

# reruns: mark prior rows overwritten instead of appending duplicates
python -m src.scripts.hypothesis_testing.h3.main --sampler capped --overwrite
```

## Outputs

- `outputs/hypothesis_testing/before_resampling/capped/h3/`
- `outputs/hypothesis_testing/after_resampling/h3/`

Files: `full_frame_context.csv` (lifetime naive counts), `nflow.csv`,
`seed_dependence.csv`, `proportions.csv`, `effects.csv`,
`h3_window_pass_contrast.png`, `verdict.md`, `manifest.json`.

## Expected result (snapshot 20261127)

`verdict = contradict`: illicit candidates pass the windowed S3 gate **less**
often than licit (capped: 0.56% vs 1.67%, RD −1.11pp; matched: 0.57% vs 1.90%,
RD −1.33pp). Windowed smurfing is rare (~0.5–2%). Illicit has a slightly higher
`out_max_degree` (Cliff's δ ≈ +0.18) but does not meet the CV conjunction more
often. The EDA figure-07 "illicit above licit" was driven by independent
max-degree/min-CV windows, not the rule.

## Limits

- USDT-only; all tokens are out of scope.
- CV over all transactions in the window; a per-counterparty dedupe sensitivity
  is not implemented.
- Fan-out is strict (`> 7`), fan-in inclusive (`>= 7`) per the rule text.
- Suspicious is seed-clustered; report the cluster bootstrap, not iid.
- Window computation is in Python over sampled-wallet events; it is not a
  full-frame denominator (the full-frame lifetime context is only a sanity check).

## Tests

```bash
python -m unittest src.scripts.hypothesis_testing.h3.tests.test_h3
```

Covers strict `>7` vs `>=7`, same-window degree+CV, CV boundary, window end
exclusivity, fan-in direction, and a DuckDB fixture for the loader.
