# Step 4 Assumption Diagnostics & Pre-Test Branch Gate
<!-- Last updated: 2026-11-30 | Edit count: 2 -->

- **Frozen snapshot:** `phase1_transformed_transform_20261127T224625Z` (`9,876,867` wallets)
- **Produced by:** `src/scripts/hypothesis_testing/{shared,h2,h4,h6}/`
- **Artifacts:** `outputs/hypothesis_testing/before_resampling/{h2,h4,h6}/{assumptions_*.{png,csv},seed_dependence.csv}`

## 1. Independence & Seed-Cluster Dependence (`primary_seed_address`)

| Hypothesis | Response | `n_suspicious_eligible` | `n_seeds` | Max Cluster Size | One-Way ICC | i.i.d. Valid? |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| **H2** | `log1p_tx_lifetime_days` | `2,515,876` | `15,293` | `766,661` | `0.1048` | **No** |
| **H4** | `jaccard_index` (`elig_h4`) | `386,981` | `10,979` | `110,982` | `0.2663` | **No** |
| **H6** | `log1p_cv_delta_t_all` | `891,564` | `14,091` | `235,353` | `0.0441` | **No** |

**Decision:** Primary confirmatory inference uses the clean independent contrast **`illicit` vs. `licit`** (`H0_L`/`Ha_L`). `suspicious` is evaluated via `primary_seed_address` cluster bootstrap and nested descriptive reporting — never naive i.i.d. F-tests.

## 2. Normality, Equal Variance & Transform Decision (`04_transform_decision`)

- **H2 (`log1p_tx_lifetime_days`):** `log1p` compresses raw skewness (`2.25–5.50` → `-0.72` to `+0.25`); Brown–Forsythe rejects homoscedasticity (`p < 1e-10`). **Selected path:** Welch ANOVA + Games–Howell (primary), Kruskal–Wallis + Dunn (distributional sensitivity), seed-cluster bootstrap + activity-band stratification.
- **H4 (`jaccard_index`):** `75.4%–98.6%` exact zeros collapse continuous location tests. **Selected path:** Proportion / hurdle path only (`two_proportion_contrast` Fisher/Wilson-Newcombe + no-dust TRX sensitivity + conditional positive Cliff's $\delta$); **continuous mean ANOVA skipped**.
- **H6 (`log1p_cv_delta_t_all`, `log1p_cv_delta_t_out`):** `log1p` compresses raw CV skewness (`2.25–6.70` → `0.10–1.57`); Brown–Forsythe rejects homoscedasticity. **Selected path:** Welch ANOVA + Games–Howell (secondary falsification test), Kruskal–Wallis + Dunn sensitivity, OUT-only directional sensitivity, and Fisher/Wilson binary pass-rate contrasts.
