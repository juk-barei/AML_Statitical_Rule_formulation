# Workflow and Hypothesis Testing Boundary Guide
<!-- Created: 2026-11-29 | Last updated: 2026-12-01 | Edit count: 3 -->

- **Scope:** Defines the updated analytical findings, data boundaries, and exact procedural stopping point for teammates working on hypothesis testing (`H1`–`H6`).
- **Key Directive:** Teammates must execute **only up to the 8-Step Hypothesis Testing workflow** (Steps 1–8). **DO NOT proceed to threshold fine-tuning (ROC/PR curve optimization) or weight estimation yet.**
- **Primary References:** [`all_hypothesis.md`](all_hypothesis.md), [`overall_flow.md`](../overall_flow.md), [`docs/context/final_report.md`](../../../context/final_report.md), [`docs/context/sampling_evaluation.md`](../../../context/sampling_evaluation.md), [`docs/dev/etl/load/handoff-ds-hypothesis-team.md`](../../etl/load/handoff-ds-hypothesis-team.md).

---

## 1. Background: Why the Original Literature Heuristics Failed

The initial AML heuristics in [`all_hypothesis.md`](all_hypothesis.md) were formulated from early Bitcoin literature (*e.g., Meiklejohn et al., 2013; Möser et al., 2014*). When tested against real-world TRON USDT mainnet data in [`final_report.md`](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/docs/context/final_report.md), empirical tests surfaced major domain realities:

```
┌─────────────────────────────────┐      ┌─────────────────────────────────┐      ┌─────────────────────────────────┐
│     H2: Ephemeral Burner?       │      │     H4: Gas Overlap J >= 0.50?  │      │     H6: Robotic Cadence?        │
│  Naive: Lifetime <= 7d & Burst  │      │  Naive: Jaccard >= 0.50         │      │  Naive: CV(Δt) < 0.15           │
│  Reality: Illicit lives 114d    │      │  Reality: Diluted to 0.39%      │      │  Reality: CV = 3.55 (erratic)   │
│  Fix: Stratify by Activity Band │      │  Fix: Two-Part Hurdle P(J > 0)  │      │  Fix: Intra-Sessionization      │
└─────────────────────────────────┘      └─────────────────────────────────┘      └─────────────────────────────────┘
```

### A. H2 & Simpson's Paradox (Temporal Burstiness / Lifetime)
* **The Failure:** Unstratified illicit wallets lived a median of **114.65 days**, whereas licit wallets lived a median of **15.91 days** ($F = 6389.63, p < 10^{-300}$, Cliff's $\delta = +0.466$). The $\le 7\text{d}$ pass rate was lower in illicit ($1.75\%$) than licit ($7.98\%$).
* **The Cause (Simpson's Paradox):** The licit sample was randomly crawled from on-chain addresses; **83.2%** of licit wallets have only 0 or 1 transaction (lifetime = 0 days). In contrast, the illicit cohort consists of high-volume laundering hubs (median 100 transactions; >50% have $\ge 100$ transactions).
* **The Solution:** **Stratify by activity band** (`tx_2_4`, `tx_5_19`, `tx_20_99`, `tx_100_plus`). Within matched activity strata, the sign reverses: illicit wallets live significantly *shorter* than licit wallets (*e.g., 0.09 days vs. 12.6 days in `tx_2_4`*).

### B. H4 & Denominator Dilution (TRON Gas Co-Occurrence)
* **The Failure:** The naive threshold $J \ge 0.50$ had an illicit pass rate of only **0.39%** (`52 / 13,417`), lower than licit (**6.71%**).
* **The Cause (Denominator Dilution):** Laundering hubs interact with thousands of distinct USDT counterparties. In the Jaccard formula $J = \frac{|A \cap B|}{|A \cup B|}$, the union denominator $|A \cup B|$ explodes, driving continuous $J$ near zero.
* **The Solution:** **Two-Part Hurdle Model.** The binary presence of gas overlap $P(J > 0)$ is **2.5× higher** in illicit ($24.59\%$) than in licit ($9.58\%$). Teammates must test the hurdle proportion $P(J > 0)$ rather than continuous $J \ge 0.50$.

### C. H6 & Operational Dormancy (Cadence Consistency)
* **The Failure:** Over full wallet lifespans, illicit wallets have much *higher* variance (median $CV = 3.551$ vs. $1.436$), and the $CV < 0.15$ pass rate was $< 0.25\%$.
* **The Cause (Operational Dormancy):** Laundering scripts fire in rapid bursts (e.g. 15 transfers in 20 minutes), followed by weeks of dormancy. Computing $CV = \frac{\sigma}{\mu}$ over the entire multi-month history treats multi-week pauses as single time deltas, causing variance to explode and masking bot periodicity.
* **The Solution:** Evaluate cadence within **operational sessions** (e.g., session break threshold $\tau = 1\text{ hour}$).

---

## 2. Data & Sampling Invariance Principle

A common misconception is that discovering sampling bias requires deleting data from the master ETL snapshot. **This is strictly prohibited.**

```
┌────────────────────────────────────────────────────────┐
│ 1. MASTER IMMUTABLE SNAPSHOT (4.19 GB)                 │
│    outputs/etl/load/phase1_transformed_transform_.../  │
│    • 9,876,867 wallets (100% census)                   │
│    • Full population truth; NEVER OVERWRITTEN          │
└──────────────────────────┬─────────────────────────────┘
                           │
                           ▼ (DuckDB Case-Control Slice)
┌────────────────────────────────────────────────────────┐
│ 2. MATCHED EVALUATION ARTIFACT (~6 MB ZSTD Parquet)    │
│    outputs/hypothesis_testing/after_resampling/shared/ │
│    • 2D Activity × USDT matched cases & controls       │
│    • Unbiased test bench (--sampler matched)           │
└────────────────────────────────────────────────────────┘
```

1. **The Master Snapshot is Immutable:** `phase1_transformed_transform_20261127T224625Z` represents the true population census of the TRON network. Never drop dormant wallets from the base Parquet files.
2. **Main EDA Reflects Population Reality:** Sections 1–4 of `outputs/eda/` must continue to display the full 9.88M universe so stakeholders see the true zero-inflation and natural blockchain distributions.
3. **Matched Cohort is an Analytical Slice:** For covariate-balanced inferential contrasts, build `matched_cohort.parquet` in `outputs/hypothesis_testing/after_resampling/shared/` via `src/scripts/hypothesis_testing/resampling/main.py` and pass `--sampler matched` to hypothesis runners.

---

## 3. Strict Teammate Scope Boundary: Stop at Hypothesis Testing

Teammates must complete **Phase 1 Hypothesis Testing (Steps 1–8)**, but **MUST NOT proceed to Threshold Fine-Tuning**.

```
  STEP 1-3: Setup & Explore        STEP 4-5: Assumptions & Test      STEP 6-8: Post-hoc & Verdict
┌───────────────────────────┐    ┌───────────────────────────┐    ┌───────────────────────────┐
│ • Factors & Groups        │───►│ • Normality & Variance    │───►│ • Games-Howell / Dunn     │
│ • State H0 / Ha (α=0.05)  │    │ • Seed Cluster ICC Check  │    │ • Cliff's δ & Effect Size │
│ • Univariate / Bivariate  │    │ • Welch ANOVA / Fisher    │    │ • Final Academic Verdict  │
└───────────────────────────┘    └───────────────────────────┘    └─────────────┬─────────────┘
                                                                                │
                                           ⛔ STOP HERE! DO NOT CROSS ──────────┘
                                                                                ▼
                                                                  ┌───────────────────────────┐
                                                                  │ ❌ THRESHOLD FINE-TUNING  │
                                                                  │ • ROC / PR Optimization   │
                                                                  │ • Youden's J Cutoffs      │
                                                                  │ • Weight Estimation (w_i) │
                                                                  └───────────────────────────┘
```

### A. What the Teammate MUST Do (The 8-Step ANOVA Workflow)
For each assigned hypothesis (`H1`–`H6`), follow [`docs/context/test_plan.md`](../../../context/test_plan.md):

1. **Step 1 (Response & Factor):** Define the continuous response metric (*e.g., `log1p_tx_lifetime_days`*) and factor `wallet_class` (`illicit` vs. `licit` clean contrast; `suspicious` nested).
2. **Step 2 (Hypotheses & $\alpha$):** State $H_0$ (no difference) and $H_a$ (directional difference); set $\alpha = 0.05$.
3. **Step 3 (Exploration):** Generate distribution plots, medians, IQRs, and activity-stratified breakdowns.
4. **Step 4 (Assumption Verification):**
   * Normality: Run Shapiro-Wilk and Anderson-Darling tests on raw and transformed responses.
   * Equal Variance: Run Brown-Forsythe / Levene tests.
   * Independence / Clustering: Compute seed-cluster Intraclass Correlation (ICC) on `primary_seed_address` for the `suspicious` cohort.
5. **Step 5 (Statistical Test):**
   * Use Welch’s One-Way ANOVA (continuous heteroscedastic responses).
   * Use Fisher's Exact Test / Wilson score CIs (binary hurdle proportions like $P(J > 0)$).
   * Use Kruskal–Wallis / Dunn's test for non-parametric verification.
6. **Step 6 (Post-Hoc Pairwise):** Run Games-Howell pairwise tests with Holm–Bonferroni multiplicity adjustments.
7. **Step 7 (Effect Size & n-flow):** Compute and report exact effect sizes: Cliff’s $\delta$, $\omega^2$ (bias-corrected), or rank-biserial $r$, alongside exact sample sizes $n$.
8. **Step 8 (Conclusion & Verdict):** Issue an academic verdict: `confirm`, `contradict`, or `inconclusive`. Document why the literature heuristic held or broke.

### B. What the Teammate MUST NOT Do (Do Not Run Threshold Fine-Tuning)
Teammates must **not** execute any of the following tasks yet:
* ❌ **Do NOT run ROC or Precision-Recall curve optimizations.**
* ❌ **Do NOT calculate Youden’s $J$ statistic or $F_\beta$ scores to find new numerical cutoffs.**
* ❌ **Do NOT assign or calibrate rule weights ($w_1, \dots, w_6$).**
* ❌ **Do NOT assemble the composite score $R(A) = \min(10, \sum w_i S_i)$.**
* ❌ **Do NOT write any code under `src/scripts/statistical_learning/` or `outputs/threshold_finetuning/`.**

---

## 4. Why Threshold Fine-Tuning is Gated

If a teammate runs an automated threshold optimizer (*e.g. Scikit-Learn ROC curve*) before hypothesis testing is finalized:

1. **It Optimizes for Confounders:** Running an ROC optimizer on unstratified lifetime data will select a cutoff that declares wallets with *longer lifespans* as illicit! The algorithm blindly latches onto transaction volume rather than AML behavior.
2. **It Requires Locked Metric Definitions:** We cannot tune a threshold for H4 until hypothesis testing formally decides whether the rule metric is $P(J > 0)$ or the Asymmetric Gas Dependency Ratio.
3. **Sequential Quality Gate:** In academic and regulatory data science, you **prove discriminatory separation first** (Hypothesis Testing). Only after the metric is proven statistically significant do you calibrate operational business cutoffs (Threshold Fine-Tuning).

---

## 5. Teammate Starter Queries & Commands

Teammates should query the frozen Parquet snapshot directly with DuckDB.

### A. Extracting an Activity-Stratified Slice for Testing
```python
import duckdb

con = duckdb.connect()
# Query the frozen L3 feature mart directly
df_h2 = con.execute("""
    SELECT 
        wallet_address,
        wallet_class,
        tx_lifetime_days,
        log1p_tx_lifetime_days,
        burst_ratio_usdt,
        CASE 
          WHEN total_tx_count BETWEEN 2 AND 4 THEN 'tx_2_4'
          WHEN total_tx_count BETWEEN 5 AND 19 THEN 'tx_5_19'
          WHEN total_tx_count BETWEEN 20 AND 99 THEN 'tx_20_99'
          ELSE 'tx_100_plus'
        END AS activity_band
    FROM read_parquet('outputs/etl/load/phase1_transformed_transform_20261127T224625Z/*__wallet_features.parquet')
    WHERE wallet_class IN ('illicit', 'licit')
      AND elig_h2_ge5 = TRUE
""").df()
```

### B. Running Assumption and Hypothesis Tests
Use the shared engine and resampling modules verified in `src/scripts/hypothesis_testing/{shared,resampling}/`:
* `src/scripts/hypothesis_testing/shared/assumptions.py` (`run_normality_and_variance_checks`, `audit_seed_cluster_dependence`, `plot_assumption_diagnostics`)
* `src/scripts/hypothesis_testing/shared/omnibus.py` (`welch_oneway_anova`, `kruskal_wallis_test`, `classic_oneway_anova`, `seed_cluster_bootstrap_diff`)
* `src/scripts/hypothesis_testing/shared/posthoc.py` (`games_howell_posthoc`, `dunn_posthoc`, `holm_adjust`)
* `src/scripts/hypothesis_testing/shared/effects.py` (`cliffs_delta`, `eta_and_omega_squared`, `cohens_d_welch`)
* `src/scripts/hypothesis_testing/shared/proportions.py` (`two_proportion_contrast`, `resolve_ht_output_dir`, `write_ht_manifest`)
* `src/scripts/hypothesis_testing/shared/sampling.py` & `resampling/draw.py` (`Sampler`, `capped_sampler`, `matched_sampler`)

---

## 6. Summary Checklist for Teammates

| Item | Action Required | Status |
| --- | --- | :---: |
| Data Source | Read only `outputs/etl/load/phase1_transformed_transform_20261127T224625Z/` | Mandatory |
| H2 Testing | Evaluate continuous `log1p_tx_lifetime_days` stratified by `activity_band` | Mandatory |
| H4 Testing | Evaluate proportion hurdle $P(J > 0)$ via Fisher's exact test | Mandatory |
| H6 Testing | Evaluate `log1p_cv_delta_t_all` with full-history dormancy caveat noted | Mandatory |
| 8-Step Report | Record test statistics ($F$, $p$, Cliff's $\delta$) in `outputs/hypothesis_testing/{before_resampling,after_resampling}/<hx>/verdict.md` | Mandatory |
| Threshold Tuning | **DO NOT RUN.** Leave for the subsequent project milestone. | ⛔ **GATED** |
| Model Weights | **DO NOT RUN.** Leave for Phase 2 (`statistical_learning/`). | ⛔ **GATED** |
