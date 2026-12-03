# H6 Verdict — Interval Consistency (`S6: CV(delta_t) < 0.15, N >= 5`)
<!-- Last updated: 2026-12-02 | Edit count: 3 -->

- **Snapshot:** `phase1_transformed_transform_20261127T224625Z` (`wallet_features.parquet`)
- **Sample (Steps 4–7):** sampler `matched` → `after_resampling`; all-tx Mode: capped | Sample: 45,220 / 1,031,040 wallets (seed=42, strata=activity_band_x_has_usdt_cem_seed_cluster, illicit=census, HT-weighted); OUT-only Mode: capped | Sample: 24,238 / 67,578 wallets (seed=42, strata=activity_band_x_has_usdt_cem_seed_cluster, illicit=census, HT-weighted). Pass-rate and ICC denominators are full-frame.
- **Primary clean contrast (`H0_L: μ_illicit = μ_licit` on `log1p_cv_delta_t_all`, falsification test):**
  - Full-frame eligible: `illicit = 15,218` (median raw CV `3.551`, mean log1p `1.559`), `licit = 124,258` (median raw CV `1.436`, mean log1p `1.048`).
  - **Welch ANOVA (all-tx):** `F = 260.67`, `df2 = 26648.1`, `p = 2.325e-58`.
  - **Effect size (all-tx):** `ω² = 0.0085` (`negligible`), Cliff's `δ = -0.091` (95% CI `[-0.104, -0.071]`, `negligible`), Welch `d = -0.185`.
  - **OUT-only directional sensitivity (`log1p_cv_delta_t_out`):** Welch `F = 2863.51` (`p = 0.000e+00`), Cliff's `δ = -0.280` (`small`), median raw CV `illicit = 2.058` vs. `licit = 1.519`.
- **Binary rule pass-rate contrasts (`< 0.15`, full frame):**
  - `h6_pass_all`: `illicit = 24/15,218 (0.16%)` vs. `licit = 611/124,258 (0.49%)`, RD = `-0.33pp`, Fisher `p = 1.055e-10`.
  - `h6_pass_out`: `illicit = 31/12,244 (0.25%)` vs. `licit = 624/55,334 (1.13%)`, RD = `-0.87pp`, Fisher `p = 1.214e-24`.
- **Seed-cluster dependence (`suspicious`):** `n_seeds = 14,091`, `ICC = 0.0441`, `max_cluster = 235,353`; seed-cluster bootstrap `illicit − suspicious = +0.610` (95% CI `[+0.593, +0.626]`, `p = 0.0010`).
- **Caveat:** Computed over full observed wallet history (no operational session segmentation).
- **Rule Verdict:** **`contradict`** — Under 2D (`activity_band × has_usdt`) matching, `illicit` sample log1p CV (`1.559`) is moderately **lower** than matched active `licit` controls (`1.665`, OUT-only Cliff's `δ = -0.280` [lower]), reversing the unstratified sign; however, the strict `S6` threshold `CV < 0.15` captures `<0.3%` of `illicit` wallets (significantly *lower* than `licit`) and fails as a standalone rule.
