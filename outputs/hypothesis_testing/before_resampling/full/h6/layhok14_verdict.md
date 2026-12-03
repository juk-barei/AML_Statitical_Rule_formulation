# H6 Verdict — Interval Consistency (`S6: CV(delta_t) < 0.15, N >= 5`)
<!-- Last updated: 2026-12-01 | Edit count: 2 -->

- **Snapshot:** `phase1_transformed_transform_20261127T224625Z` (`wallet_features.parquet`)
- **Sample (Steps 4–7):** sampler `full` → `before_resampling`; all-tx Mode: full | Full-frame: 1,031,040 / 1,031,040 wallets (100% census); OUT-only Mode: full | Full-frame: 67,578 / 67,578 wallets (100% census). Pass-rate and ICC denominators are full-frame.
- **Primary clean contrast (`H0_L: μ_illicit = μ_licit` on `log1p_cv_delta_t_all`, falsification test):**
  - Full-frame eligible: `illicit = 15,218` (median raw CV `3.551`, mean log1p `1.559`), `licit = 124,258` (median raw CV `1.436`, mean log1p `1.048`).
  - **Welch ANOVA (all-tx):** `F = 16319.03`, `df2 = 21807.3`, `p = 0.000e+00`.
  - **Effect size (all-tx):** `ω² = 0.0740` (`medium`), Cliff's `δ = +0.584` (95% CI `[+0.571, +0.598]`, `large`), Welch `d = +0.989`.
  - **OUT-only directional sensitivity (`log1p_cv_delta_t_out`):** Welch `F = 17.05` (`p = 3.651e-05`), Cliff's `δ = +0.173` (`small`), median raw CV `illicit = 2.058` vs. `licit = 1.519`.
- **Binary rule pass-rate contrasts (`< 0.15`, full frame):**
  - `h6_pass_all`: `illicit = 24/15,218 (0.16%)` vs. `licit = 611/124,258 (0.49%)`, RD = `-0.33pp`, Fisher `p = 1.055e-10`.
  - `h6_pass_out`: `illicit = 31/12,244 (0.25%)` vs. `licit = 624/55,334 (1.13%)`, RD = `-0.87pp`, Fisher `p = 1.214e-24`.
- **Seed-cluster dependence (`suspicious`):** `n_seeds = 14,091`, `ICC = 0.0441`, `max_cluster = 235,353`; seed-cluster bootstrap `illicit − suspicious = +0.642` (95% CI `[+0.615, +0.661]`, `p = 0.0010`).
- **Caveat:** Computed over full observed wallet history (no operational session segmentation).
- **Rule Verdict:** **`contradict`** — `illicit` wallets exhibit **higher** (more bursty/irregular) inter-arrival CV than `licit` wallets on both all-tx and OUT-only series, and pass `CV < 0.15` at `<0.3%` (significantly *lower* than `licit`).
