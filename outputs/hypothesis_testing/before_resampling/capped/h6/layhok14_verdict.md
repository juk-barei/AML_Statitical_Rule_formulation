# H6 Verdict — Interval Consistency (`S6: CV(delta_t) < 0.15, N >= 5`)
<!-- Last updated: 2026-11-29 | Edit count: 1 -->

- **Snapshot:** `phase1_transformed_transform_20261127T224625Z` (`wallet_features.parquet`)
- **Primary clean contrast (`H0_L: μ_illicit = μ_licit` on `log1p_cv_delta_t_all`, falsification test):**
  - Full-frame eligible: `illicit = 15,218` (median raw CV `3.551`, mean log1p `1.559`), `licit = 124,258` (median raw CV `1.436`, mean log1p `1.048`).
  - **Welch ANOVA (all-tx):** `F = 8753.83`, `df2 = 35180.0`, `p = 0.000e+00`.
  - **Effect size (all-tx):** `ω² = 0.1890` (`large`), Cliff's `δ = +0.585` (95% CI `[+0.576, +0.602]`, `large`), Welch `d = +0.990`.
  - **OUT-only directional sensitivity (`log1p_cv_delta_t_out`):** Welch `F = 3.68` (`p = 5.498e-02`), Cliff's `δ = +0.165` (`small`), median raw CV `illicit = 2.058` vs. `licit = 1.519`.
- **Binary rule pass-rate contrasts (`< 0.15`, full frame):**
  - `h6_pass_all`: `illicit = 24/15,218 (0.16%)` vs. `licit = 611/124,258 (0.49%)`, RD = `-0.33pp`, Fisher `p = 1.055e-10`.
  - `h6_pass_out`: `illicit = 31/12,244 (0.25%)` vs. `licit = 624/55,334 (1.13%)`, RD = `-0.87pp`, Fisher `p = 1.214e-24`.
- **Seed-cluster dependence (`suspicious`):** `n_seeds = 14,091`, `ICC = 0.0441`, `max_cluster = 235,353`; seed-cluster bootstrap `illicit − suspicious = +0.638` (95% CI `[+0.611, +0.657]`, `p = 0.0033`).
- **Caveat:** Computed over full observed wallet history (no operational session segmentation).
- **Rule Verdict:** **`contradict`** — `illicit` wallets exhibit **higher** (more bursty/irregular) inter-arrival CV than `licit` wallets on both all-tx and OUT-only series, and pass `CV < 0.15` at `<0.3%` (significantly *lower* than `licit`).
