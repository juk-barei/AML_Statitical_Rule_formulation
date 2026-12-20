# Seed-Cluster & Stratified Resampling (`before_resampling` vs. `after_resampling`)
<!-- Created: 2026-11-30 | Last updated: 2026-12-01 | Edit count: 3 -->

- **Scope:** Complete statistical foundation, literature audit, sampling design, and implementation specification for the `after_resampling` pipeline.
- **Primary references:** 
  - Textbooks: Lind et al. (*Basic Statistics for Business & Economics*, Ch 8 & 12), Bluman (*Elementary Statistics*, Ch 1 & 14), James et al. (*An Introduction to Statistical Learning - ISLR*, Ch 5).
  - Primary Literature: Bellei et al. (*Elliptic2: Subgraph Representation Learning for AML*, 2024), Meiklejohn et al. (*A Fistful of Bitcoins*, 2013).
  - Internal: `docs/dev/hypothesis_testing/general/workflow-and-hypothesis-boundary.md`, `docs/dev/hypothesis_testing/resampling/tripartite-matched-cohort.md`.

---

## 1. Literature & Theoretical Foundation

### A. Academic Textbooks
1. **Stratified Sampling vs. Simple Random Sampling (Lind et al. Ch 8; Bluman Ch 1 & 14):**
   * *The Theory:* Simple random sampling (SRS) from a highly skewed, multi-modal population yields extreme sampling error for low-frequency, high-variance sub-populations. Stratified random sampling divides the population into mutually exclusive, internally homogeneous strata ($L_1, \dots, L_k$) before sampling.
   * *Relevance to TRON Data:* The licit population is heavily bimodal (83.2% single-transaction dust vs. commercial trading accounts). Naive unstratified comparisons suffer from severe omitted variable bias and Simpson's Paradox.
2. **Cluster Dependence & the Effective Sample Size (Bluman Ch 1; Lecture 05):**
   * *The Theory:* When sampling units belong to natural clusters (e.g. addresses originating from the same illicit seed), observations are correlated. The Intraclass Correlation Coefficient (ICC) measures this intra-cluster similarity:
     $$\text{ICC} = \frac{\sigma_{\text{between}}^2}{\sigma_{\text{between}}^2 + \sigma_{\text{within}}^2}$$
   * *The Impact:* When cluster sizes reach $10^5$, standard errors calculated under i.i.d. assumptions are artificially deflated by a design effect of $\text{Deff} = 1 + (m - 1)\text{ICC} \gg 100$. Naive $t$-tests or $F$-tests generate massive false-positive rejections.
3. **Resampling Without Leakage (ISLR Ch 5):**
   * *The Theory:* Resampling methods (the Bootstrap, Cross-Validation) must preserve the data-generating dependency structure. If observations are clustered by seed, resampling must occur at the **cluster level**, not the individual unit level. Furthermore, matched sampling for hypothesis testing must stay decoupled from cross-validation folds in predictive modeling.

### B. Blockchain AML Literature
1. **Elliptic 2 (Bellei et al., 2024):**
   * Demonstrates that money laundering is inherently a **subgraph-level topological process**, not an isolated node-level anomaly.
   * Background blockchain transactions are 95%+ non-malicious noise. Evaluating detection models requires **activity-calibrated background matching**, ensuring that models distinguish illicit behavior from active trading rather than merely detecting transaction presence.
2. **Cryptocurrency Forensics & Confounding:**
   * Recent forensic literature on case-control matching identifies three universal confounders in blockchain address classification:
     1. **Activity Volume / Degree Confounding:** High-volume licit entities (OTC brokers, exchanges) share high degree with illicit hubs.
     2. **Token-Mix Disparity:** Native gas (TRX) transfers exhibit different temporal and volume dynamics than smart-contract token transfers (TRC-20 USDT).
     3. **Temporal Era Shifts:** Blockchain usage patterns evolve across calendar years; comparing 2023 accounts against 2025 accounts introduces regime bias.

---

## 2. Research Audit: Key Modifications to the Resampling Plan

Comparing our initial plan against the literature, textbooks, and empirical findings revealed **four mandatory upgrades**:

| Area | Initial Baseline Plan | Upgraded Resampling Specification | Why the Modification is Required |
| --- | --- | --- | --- |
| **1. Stratification Dimensions** | 1D: Activity band only (`tx_2_4`, `tx_5_19`, `tx_20_99`, `tx_100_plus`) | **2D: Activity Band $\times$ Token-Mix** (`tx_0_1`, `tx_2_4`, `tx_5_19`, `tx_20_99`, `tx_100_plus` $\times$ `has_usdt`) | `licit` is 80.1% TRX and 86.3% zero-USDT (active in 2023–2024), whereas `illicit` is 90.5% USDT (active in 2024–2025). Including `tx_0_1` preserves the exact 100% `illicit` census (`17,046`) while quarantining `licit` single-tx dust to its matching stratum. |
| **2. Cohort Sampling Strategy** | Uniform downsampling across all cohorts | **Tripartite Strategy:**<br>• `illicit`: 100% Census (`17,046`)<br>• `licit`: Coarsened Exact Matching (CEM, `17,046`)<br>• `suspicious`: Whole-Seed Cluster Draw (`500` seeds = `57,575` wallets) | Preserves all rare illicit cases ($n=17,046$), draws balanced matched controls for licit, and honors network dependence in suspicious ($ICC = 0.0441\text{--}0.2663$) within `max_cluster_size = 10,000`. |
| **3. Statistical Estimators** | Naive unweighted sample means | **Dual Reporting:**<br>1. Matched ATT (Average Treatment Effect on the Treated)<br>2. Post-Stratification Survey Weights ($w_h = \frac{N_h}{n_h}$) | Unweighted matched comparisons estimate treatment effect among comparable wallets; survey weights (`sampling_weight` column) record inverse-probability population weights. |
| **4. Architectural Boundary** | Ad-hoc Python scripts in notebooks | **Dedicated Resampling Engine & Artifact:**<br>`src/scripts/hypothesis_testing/resampling/` $\rightarrow$ `outputs/hypothesis_testing/after_resampling/shared/matched_cohort.parquet` | Reproducible source of truth for `after_resampling` hypothesis testing (`--sampler matched`). Phase 2 ML (`statistical_learning/`) must still split raw CV folds first and never fit scalers on a globally pre-matched slice. |

---

## 3. The Tripartite Resampling Design

```
                               MASTER DATASET (9,876,867 Wallets)
               ┌───────────────────────────────┼───────────────────────────────┐
               ▼                               ▼                               ▼
       ILLICIT (17,046)                 LICIT (5,180,495)             SUSPICIOUS (3,959,525)
       [Rare Cases]                     [Massive Control Pool]         [Network Neighborhood]
               │                               │                               │
       100% Complete Census             2D Stratified Quota             Seed-Cluster Sampling
       (No downsampling)                (CEM on Activity x USDT)        (Resample Whole Seeds)
               │                               │                               │
               ▼                               ▼                               ▼
       n = 17,046 Wallets              n = 17,046 to 34,092            n_clusters = 500 Seeds
       (All cases kept)                (1:1 or 1:2 Matched Controls)   (Preserves Intra-Seed ICC)
```

### Arm A: `illicit` Cohort — Complete Census ($n = 17,046$)
* As established in `AGENTS.md` and standard rare-event epidemiology, the minority target class is never downsampled during evaluation.
* **Sampling Rule:** Keep 100% of all blacklisted wallets.

### Arm B: `licit` Cohort — Coarsened Exact Matching (CEM)
* Licit controls are drawn from the 5,180,495 clean licit pool using 2D stratified quota matching (`src/scripts/hypothesis_testing/resampling/strata.py`):
  * **Dimension 1 (Activity Band):** `tx_0_1` (`0..1`), `tx_2_4` (`2..4`), `tx_5_19` (`5..19`), `tx_20_99` (`20..99`), `tx_100_plus` (`>= 100`). Keeping `tx_0_1` as an explicit stratum preserves the 100% `illicit` census (`675` zero-tx + `330` single-tx + `16,041` `tx >= 2` = `17,046`) without silently dropping rows, while isolating `licit`'s 83.2% single-tx dust inside `tx_0_1`.
  * **Dimension 2 (Token-Mix):** `has_usdt = TRUE` (wallets with $\ge 1$ clean USDT transfer) vs. `has_usdt = FALSE`.
* **Allocation Quota:** Within each of the 10 strata $(s_{\text{activity}}, s_{\text{usdt}})$, draw $\min(\text{round}(k \times n_{\text{illicit}, s}), N_{\text{licit}, s})$ licit controls (default $k = 1.0$ achieves exact `17,046` 1:1 controls with zero capped strata).
* **Selection:** Portable deterministic ordering using `md5(wallet_address || ':' || seed), wallet_address` (replacing DuckDB's version-dependent `hash()`).

### Arm C: `suspicious` Cohort — Whole-Seed Cluster Sampling
* Because `suspicious` violates i.i.d. assumptions ($ICC = 0.1048$ for H2, $0.2663$ for H4, $0.0441$ for H6; max universe cluster = `1,250,229` wallets across `15,617` seeds), individual wallets cannot be sampled independently.
* **Sampling Rule:** Gate extreme mega-hubs at `max_cluster_size = 10,000` (`19` seeds / `2,148,700` wallets logged in `nflow.csv`) so the sample stays within `MAX_WALLET_SAMPLE_ROWS = 100,000`, then draw $m = 500$ whole seeds from the `15,598` eligible seeds via `md5(primary_seed_address || ':' || seed)` (`57,575` wallets on `seed = 42`, cluster weight $w = 15,598 / 500 = 31.196$), asserting zero partial seeds. For inferential uncertainty (`omnibus.py:seed_cluster_bootstrap_diff`), seeds are resampled with replacement.

---

## 4. Mathematical Estimators & Survey Weighting

When reporting statistics from the resampled evaluation cohort, analysts must explicitly declare which estimator is being used:

### A. Average Treatment Effect on the Treated (ATT) — Unweighted Matched Contrast
Used to test: *"Among comparable active wallets, does being illicit alter the metric?"*
$$\hat{\tau}_{\text{ATT}} = \bar{Y}_{\text{illicit}} - \bar{Y}_{\text{licit, matched}}$$
Because the matched control group is forced to match the covariate distribution of the illicit cases, this estimator directly eliminates confounding by activity volume and token mix.

### B. Population Invariance (Post-Stratification Weighting)
Used to test: *"What is the expected value across the broader TRON blockchain?"*
Each sampled licit wallet in stratum $h$ receives a post-stratification weight:
$$w_{h} = \frac{N_{h, \text{population}}}{n_{h, \text{sample}}}$$
The weighted mean is:
$$\bar{Y}_{\text{weighted}} = \frac{\sum_{i=1}^{n} w_i Y_i}{\sum_{i=1}^{n} w_i}$$
The resampling manifest records `"estimand": "ATT (unweighted matched sample)"` alongside per-stratum `weight_licit` values for future population inference; shared hypothesis tests remain unweighted ATT contrasts (weighted Welch / Cliff's $\delta$ estimators are not yet implemented). Post-matching covariate balance (`log1p_total_tx_count`, `log1p_usdt_tx_count`, `era_days_since_epoch`) and before/after effect comparisons are written to `balance.csv`, `balance_love.png`, and `before_after_contrast.csv` under `outputs/hypothesis_testing/after_resampling/shared/`.

---

## 5. Artifact Contract: `before_resampling` vs. `after_resampling`

The hypothesis testing pipeline mirrors the exact same 8-step structure across two separate directories:

```
dev/data_analysis/outputs/hypothesis_testing/
├── before_resampling/              ◄── Raw Census Snapshot (9.88M Wallets)
│   ├── h2/ {omnibus.csv, verdict.md, ...}  (Shows population scale & Simpson's Paradox)
│   ├── h4/ {proportions.csv, verdict.md, ...}
│   └── h6/ {omnibus.csv, verdict.md, ...}
│
└── after_resampling/               ◄── Balanced Matched Evaluation Cohort
    ├── shared/
    │   ├── matched_cohort.parquet          (Exported 2D-matched analysis dataset)
    │   └── sampling_manifest.json          (Exact seed, strata counts, weights)
    ├── h2/ {omnibus.csv, effects.csv, verdict.md, ...}
    ├── h4/ {proportions.csv, hurdle.csv, verdict.md, ...}
    └── h6/ {omnibus.csv, sessions.csv, verdict.md, ...}
```

### Sampling Manifest Schema (`sampling_manifest.json`)
Every resampled run produces a verifiable provenance manifest alongside `nflow.csv`:
```json
{
  "source_snapshot": "phase1_transformed_transform_20261127T224625Z",
  "method": "Tripartite: illicit 100% census + licit 2D CEM (activity_band x has_usdt) + suspicious whole-seed cluster draw",
  "hash_ordering": "md5(entity_id || ':' || seed) ASC, entity_id ASC",
  "seed": 42,
  "matching_ratio": 1.0,
  "n_suspicious_seeds": 500,
  "max_cluster_size": 10000,
  "cohort_counts": {"illicit": 17046, "licit": 17046, "suspicious": 57575, "unlabeled": 0},
  "strata_counts": {
    "tx_2_4__usdt_true": {"n_illicit_pop": 787, "n_licit_sample": 787, "weight_licit": 273.34},
    "tx_5_19__usdt_true": {"n_illicit_pop": 2444, "n_licit_sample": 2444, "weight_licit": 19.09},
    "tx_100_plus__usdt_true": {"n_illicit_pop": 7852, "n_licit_sample": 7852, "weight_licit": 1.55}
  },
  "total_sample_size": 91667
}
```

---

## 6. Production Engine & Commands

The single-rule strata generator, CEM allocator, DuckDB shell, and pluggable `Sampler` live in [`src/scripts/hypothesis_testing/resampling/`](../../../../src/scripts/hypothesis_testing/resampling/README.md) (mechanism note: [`../resampling/tripartite-matched-cohort.md`](../resampling/tripartite-matched-cohort.md); sampler injection: [`../shared/pluggable-sampler.md`](../shared/pluggable-sampler.md)).

```bash
# 1. Materialize after_resampling/shared/{matched_cohort.parquet,sampling_manifest.json,nflow.csv}
.venv/bin/python3 -m src.scripts.hypothesis_testing.resampling.main

# 2. Run H2, H3, H4, H6 over the matched cohort (routes to outputs/hypothesis_testing/after_resampling/{h2,h3,h4,h6}/)
.venv/bin/python3 -m src.scripts.hypothesis_testing.h2.main --sampler matched
.venv/bin/python3 -m src.scripts.hypothesis_testing.h3.main --sampler matched
.venv/bin/python3 -m src.scripts.hypothesis_testing.h4.main --sampler matched
.venv/bin/python3 -m src.scripts.hypothesis_testing.h6.main --sampler matched
```

---

## 7. Verification

Verify both the shared statistical engine, pluggable sampler, and resampling suite:

```bash
.venv/bin/python3 -m unittest \
    src.scripts.hypothesis_testing.shared.tests.test_shared_ht \
    src.scripts.hypothesis_testing.shared.tests.test_sampling \
    src.scripts.hypothesis_testing.resampling.tests.test_resampling
```
