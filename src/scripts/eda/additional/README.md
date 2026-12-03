# `eda/additional` — Threshold Sweeps, Sensitivities, n-Flow & Critic Empirical Updates
<!-- Last updated: 2026-11-30 | Edit count: 2 -->

Analytics outside Lecture 02 Steps 1–7 required to audit Phase-1 rules (`S2`,
`S4`, `S6`), data-frame asymmetries, and empirical feedback from critics/reflection
(`outputs/reflection/problem_with_initial_hypothesis_and_real_data.txt`).

## Commands

```bash
python -m src.scripts.eda.additional.main
```

## Outputs (`outputs/eda/additional/`)

1. `01_rule_threshold_sweeps.{png,csv}` — Full-frame pass-rate curves across candidate cutoffs for S2 lifetime/burst, S4 Jaccard, and S6 CV.
2. `02_artifact_and_dust_sensitivities.{png,csv}` — TRX `4444.444444` & 1-SUN dust eligibility sensitivity + H4 baseline vs. no-dust TRX Jaccard comparison.
3. `03_activity_band_stratification.{png,csv}` — H2 lifetime and H6 CV medians within matched total-tx activity bands.
4. `04_phase1_nflow_reconciliation.{png,csv}` — Exact `wallet_class × filter` n-flow retention matrix reconciled against `wallet_features.parquet`.
5. `05_h2_simpson_paradox.{png,csv}` — **[Critic Update 1: Simpson's Paradox for H2]** Activity-stratified interaction lines with IQR shading and Num–Num volume vs. lifetime lower boundary ephemerality scatter.
6. `06_h6_sessionization.{png,csv}` — **[Critic Update 2: Sessionization for H6]** Univariate bimodal $\log_{10}(\Delta t)$ inter-arrival gap distribution (micro-gap bursts vs. macro-dormancy), operational session break $\tau$ sensitivity curve, and session-level vs. lifetime CV migration scatter.
7. `07_h3_rolling_windowing.{png,csv}` — **[Critic Update 3: Rolling Windowing for H3]** Degree velocity (lifetime degree vs. max 90-min rolling degree), bivariate smurfing motif scatter ($\text{degree} \ge 7 \land \text{CV} < 0.05$), and 90-min event sequence timeline of real illicit peeling hub vs. licit merchant.

## Tests

```bash
python -m unittest src.scripts.eda.additional.tests.test_eda_additional
```
