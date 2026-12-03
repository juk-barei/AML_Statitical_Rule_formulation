# H2 Verdict — Temporal Burstiness (`S2: lifetime <= 7d AND burst >= 0.75`)
<!-- Last updated: 2026-12-01 | Edit count: 2 -->

- **Snapshot:** `phase1_transformed_transform_20261127T224625Z` (`wallet_features.parquet`)
- **Sample (Steps 4–7):** sampler `full` → `before_resampling`; Mode: full | Full-frame: 3,403,158 / 3,403,158 wallets (100% census). Pass-rate and ICC denominators are full-frame.
- **Primary clean contrast (`H0_L: μ_illicit = μ_licit` on `log1p_tx_lifetime_days`):**
  - Full-frame eligible: `illicit = 16,041` (median `114.65d`, mean log1p `4.331`), `licit = 871,241` (median `15.91d`, mean log1p `2.701`).
  - **Welch ANOVA (primary):** `F = 11414.19`, `df2 = 16683.6`, `p = 0.000e+00`.
  - **Effect size:** `ω² = 0.0118` (`small`), Cliff's `δ = +0.461` (95% CI `[+0.450, +0.477]`, `medium`), Welch `d = +0.836`.
  - **Direction:** **Opposite the short-lived premise** — `illicit` wallets live substantially **longer** than `licit` wallets, even after controlling for activity band in `activity_stratified.csv`.
- **Binary conjunction rule pass-rate contrasts (full frame):**
  - `h2_pass_ge5` (`≥5` USDT tx): `illicit = 223/12,764 (1.75%)` vs. `licit = 3,028/37,965 (7.98%)`, RD = `-6.23pp`, Fisher `p = 2.959e-172`.
  - `h2_pass_any_usdt` (`≥1` USDT tx floor sensitivity): `illicit = 1,342/15,426 (8.70%)` vs. `licit = 537,918/708,582 (75.91%)`, RD = `-67.22pp`.
- **Seed-cluster dependence (`suspicious`):** `n_seeds = 15,293`, `ICC = 0.1048`, `max_cluster = 766,661` (`iid_valid = False`); seed-cluster bootstrap `illicit − suspicious = +0.464` (95% CI `[+0.227, +0.609]`, `p = 0.0010`).
- **Rule Verdict:** **`contradict`** — `H0_L` is rejected on mean log lifetime, but in the **opposite** direction of `S2` (illicit wallets have *longer* lifetimes and *lower* `S2` pass rates than licit wallets under both `ge5` and `any_usdt` gates).
