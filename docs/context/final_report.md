# Phase-1 Hypothesis Testing & Statistical Learning Final Report (H2, H4, H6)
<!-- Last updated: 2026-12-03 | Edit count: 3 -->

- **Frozen snapshot:** `phase1_transformed_transform_20261127T224625Z` (`9,876,867` wallets: `17,046` illicit, `3,959,525` suspicious, `5,180,495` licit, `719,801` unlabeled)
- **Official notebooks:**
  - `src/notebooks/before_resampling/1_EDA_H_2_4_6.ipynb` & `src/notebooks/before_resampling/2_HYPOTHESIS_TESTING_H_2_4_6.ipynb`
  - `src/notebooks/after_resampling/1_EDA_FULL_H_2_4_6.ipynb`, `src/notebooks/after_resampling/2_HYPOTHESIS_TESTING_AFTER_RESAMPLING_H_2_4_6.ipynb`, & `src/notebooks/after_resampling/3_STATISTICAL_LEARNING_H_2_4_6.ipynb`
- **Artifacts:** `outputs/hypothesis_testing/{before_resampling,after_resampling}/{h2,h4,h6}/` and `outputs/statistical_learning/{rule_based,ml}/`
- **Multiplicity control:** $\alpha = 0.05$; Holm–Bonferroni across the two confirmatory continuous omnibus tests (`H2` primary, `H6` secondary falsification) both yield `p_holm < 1e-300` (`before_resampling`) and `p < 1e-57` (`after_resampling`).

## Rule-Level Verdicts Summary (`illicit` vs. `licit` Clean Contrast)

| Hypothesis | Rule | Primary Metric / Test | Exact Clean Contrast (`illicit` vs. `licit`) | Effect Size | Binary Rule Pass Rate (`illicit` vs. `licit`) | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| **H2** | `S2`: lifetime $\le 7\text{d}$ AND burst $\ge 0.75$ | `log1p_tx_lifetime_days` (Welch ANOVA) | `F = 6389.63`, `df2 = 34855.9`, `p < 1e-300` (unstratified median `114.65d` vs. `15.91d`) | `ω² = 0.1495` (`large`), Cliff's `δ = +0.466` (`medium`), `d = +0.846` | `h2_pass_ge5`: `1.75%` vs. `7.98%` (`RD = -6.23pp`, Fisher `p = 2.96e-172`); `h2_pass_any_usdt`: `8.70%` vs. `75.91%` | **`contradict`** *(see Simpson's Paradox note below)* |
| **H4** | `S4`: Jaccard(TRX funders, USDT recipients) $\ge 0.50$ | Proportion / hurdle (Fisher exact + Wilson-Newcombe; no continuous ANOVA) | Baseline `RD = -6.32pp` (`p = 1.09e-300`); No-dust TRX `RD = -6.49pp` (`p = 4.53e-248`) | Conditional positive (`J > 0`) Cliff's `δ = -0.826` (`large`) | Baseline: `0.39%` (`52/13,417`) vs. `6.71%` (`9,096/135,588`); No-dust: `1.02%` vs. `7.50%` | **`contradict`** *(redesign around `P(J > 0)`)* |
| **H6** | `S6`: $\text{CV}(\Delta t) < 0.15$ ($N \ge 5$) | `log1p_cv_delta_t_all` (Welch falsification) + `log1p_cv_delta_t_out` | All-tx: `F = 8753.83`, `p < 1e-300` (median `3.551` vs. `1.436`); OUT-only: `F = 3.68`, `p = 0.055` | All-tx `ω² = 0.1890` (`large`), Cliff's `δ = +0.585` (`large`); OUT-only `δ = +0.165` (`small`) | `h6_pass_all`: `0.16%` (`24/15,218`) vs. `0.49%` (`611/124,258`); `h6_pass_out`: `0.25%` vs. `1.13%` | **`contradict`** *(full-history caveat)* |

## Key Analytical Insights & Redesign Recommendations

1. **H2 Simpson's Paradox (Activity-Band Confounding):** Unstratified `illicit` wallets live longer than `licit` (`δ = +0.466`) because `illicit` has `100` median tx vs. `1` median tx in `licit`. Within matched activity strata (`outputs/hypothesis_testing/before_resampling/h2/activity_stratified.csv`), the sign **reverses**: `illicit` lives **shorter** than `licit` in `tx_2_4` (`δ = -0.402`), `tx_5_19` (`δ = -0.170`), and `tx_100_plus` (`δ = -0.176`). Rule `S2` fails as an unconditioned `<= 7d` threshold, but **activity-conditioned lifetime** is a strong signal for Statistical Learning.
2. **H4 Hurdle vs. `>= 0.50` Cutoff:** Removing 1-SUN TRX dust does not rescue `Jaccard >= 0.50` (`1.02%` illicit vs. `7.50%` licit). However, `illicit` wallets have **2.5× higher non-zero overlap** `P(J > 0)` (`24.59%` vs. `9.58%` baseline; `25.03%` vs. `10.63%` no-dust) because high-degree illicit hubs dilute the Jaccard denominator. Redesign `S4` as a binary `any_gas_overlap` or asymmetric funder-overlap fraction.
3. **H6 Inverted Direction & Session Caveat:** Over full wallet history, `illicit` wallets are far **more bursty/irregular** (higher CV) than `licit`, contradicting the `< 0.15` robotic-regularity premise. Evaluating true bot cadence requires session-segmented inter-arrival CV from `clean_transactions.parquet`.

## After-Resampling (2D CEM + Seed-Cluster) & Statistical Learning Summary

- **Matched cohort (`outputs/hypothesis_testing/after_resampling/shared/`):** `91,667` wallets (`17,046` illicit census, `17,046` 2D-CEM `activity_band × has_usdt` licit controls, `57,575` suspicious across `500 / 15,598` whole seeds).
  - **H2:** 2D matching resolves Simpson's Paradox (`log1p_tx_lifetime_days` Welch `F = 890.10`, `p = 6.197e-193`, Cliff's `δ = -0.239`, shorter in `illicit`), while rigid `S2` remains `contradict` (`1.75%` vs. `7.98%`).
  - **H4:** `S4` (`>= 0.50`) remains `contradict` (`0.39%` vs. `6.71%`), while `P(J > 0)` is `24.59%` vs. `9.58%`.
  - **H6:** Under 2D matching, `log1p_cv_delta_t_all` Welch `F = 260.67`, `p = 2.325e-58`, OUT-only Cliff's `δ = -0.280`, while strict `< 0.15` remains `contradict` (`< 0.3%` pass rate).
- **Statistical Learning (`src/scripts/statistical_learning/`, 5-fold `StratifiedGroupKFold` on `illicit` vs. `licit` `1:304` full frame):**
  - **Phase 1 `rule_based/` (`full`):** `oof_overall_platt` PR-AUC = `0.0654`, ROC-AUC = `0.6450`, Recall@1%FPR = `29.85%`.
  - **Phase 2 `ml/` (`full`):** Tier-1 `WeightedLogisticRegression` (`oof_overall_platt`) PR-AUC = `0.6194`, ROC-AUC = `0.9725`, Recall@1%FPR = `85.74%`, ECE = `0.000217`; Tier-2 `WeightedGBDT` (`oof_gbdt`) PR-AUC = `0.1940`.
