# H4 Verdict — TRX Gas Co-Occurrence (`S4: Jaccard >= 0.50`)
<!-- Last updated: 2026-12-02 | Edit count: 2 -->

- **Snapshot:** `phase1_transformed_transform_20261127T224625Z` (`wallet_features.parquet` + `clean_transactions.parquet`)
- **Sample (conditional `jaccard_index > 0`):** sampler `matched` → `after_resampling`; Mode: capped | Sample: 4,829 / 16,294 wallets (seed=42, strata=activity_band_x_has_usdt_cem_seed_cluster, illicit=census, HT-weighted). Baseline/no-dust pass rates and ICC denominators are full-frame.
- **Test path:** Proportion / hurdle path only (`continuous mean ANOVA skipped` because `75.4%–98.6%` of eligible values are exact `0.0`).
- **Baseline pass-rate contrast (`h4_pass >= 0.50`):**
  - `illicit = 52/13,417 (0.39%, 95% CI [0.30%, 0.51%])`
  - `licit = 9,096/135,588 (6.71%, 95% CI [6.58%, 6.84%])`
  - **Risk difference (`illicit − licit`):** `-6.32pp` (95% CI `[-6.48pp, -6.14pp]`), Fisher `p = 1.089e-300`.
- **No-dust TRX sensitivity (`is_1sun_dust = FALSE` from `clean_transactions.parquet`):**
  - `h4_pass_nodust`: `illicit = 132/12,993 (1.02%)` vs. `licit = 8,639/115,143 (7.50%)`, RD = `-6.49pp`, Fisher `p = 4.532e-248`.
  - Non-zero overlap rate `P(J > 0)`: baseline `24.59%` illicit vs. `9.58%` licit; no-dust `25.03%` illicit vs. `10.63%` licit.
- **Conditional positive-only effect size (`jaccard_index > 0`):** Cliff's `δ = -0.186` (95% CI `[-0.223, -0.150]`, `small`).
- **Seed-cluster dependence (`suspicious`):** `n_seeds = 10,979`, `ICC = 0.2663`, `max_cluster = 110,982`.
- **Rule Verdict:** **`contradict`** — `S4` (`Jaccard >= 0.50`) is **not supported as written** (illicit pass rate is significantly *lower* than licit under both baseline and no-dust TRX definitions, even though illicit wallets have a higher *any-overlap* `P(J > 0)` rate). Redesign around low-threshold / non-zero gas-funder overlap rather than `>= 0.50`.
