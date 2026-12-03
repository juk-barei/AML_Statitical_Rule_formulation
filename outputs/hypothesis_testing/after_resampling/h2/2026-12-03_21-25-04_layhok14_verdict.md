# H2 Verdict — Temporal Burstiness (`S2: lifetime <= 7d AND burst >= 0.75`)
<!-- Last updated: 2026-12-02 | Edit count: 3 -->

- **Snapshot:** `phase1_transformed_transform_20261127T224625Z` (`wallet_features.parquet`)
- **Sample (Steps 4–7):** sampler `matched` → `after_resampling`; Mode: capped | Sample: 68,800 / 3,403,158 wallets (seed=42, strata=activity_band_x_has_usdt_cem_seed_cluster, illicit=census, HT-weighted). Pass-rate and ICC denominators are full-frame.
- **Primary clean contrast (`H0_L: μ_illicit = μ_licit` on `log1p_tx_lifetime_days`):**
  - Full-frame eligible: `illicit = 16,041` (median `114.65d`, mean log1p `4.331`), `licit = 871,241` (median `15.91d`, mean log1p `2.701`).
  - **Welch ANOVA (primary):** `F = 890.10`, `df2 = 31967.8`, `p = 6.197e-193`.
  - **Effect size:** `ω² = 0.0270` (`small`), Cliff's `δ = -0.239` (95% CI `[-0.249, -0.218]`, `small`), Welch `d = -0.333`.
  - **Direction:** **Simpson's Paradox resolved on continuous lifetime (`sample mean log1p`: `illicit = 4.331` vs. matched `licit = 4.989`)** — once matched on `activity_band × has_usdt`, `illicit` wallets live **shorter** than comparable active USDT `licit` controls across every activity band (`activity_stratified.csv`), reversing the dust-confounded unstratified sign.
- **Binary conjunction rule pass-rate contrasts (full frame):**
  - `h2_pass_ge5` (`≥5` USDT tx): `illicit = 223/12,764 (1.75%)` vs. `licit = 3,028/37,965 (7.98%)`, RD = `-6.23pp`, Fisher `p = 2.959e-172`.
  - `h2_pass_any_usdt` (`≥1` USDT tx floor sensitivity): `illicit = 1,342/15,426 (8.70%)` vs. `licit = 537,918/708,582 (75.91%)`, RD = `-67.22pp`.
- **Seed-cluster dependence (`suspicious`):** `n_seeds = 15,293`, `ICC = 0.1048`, `max_cluster = 766,661` (`iid_valid = False`); seed-cluster bootstrap `illicit − suspicious = +0.108` (95% CI `[-0.004, +0.203]`, `p = 0.0420`).
- **Rule Verdict:** **`contradict`** — Although 2D (`activity_band × has_usdt`) matching confirms **shorter** continuous lifetimes in `illicit` vs. matched active `licit` controls (`δ < 0`), the rigid `S2` conjunction gate (`<= 7d AND burst >= 0.75`) remains miscalibrated (`1.75%` `illicit` pass rate; lower than `licit` under both `ge5` and `any_usdt` gates).
