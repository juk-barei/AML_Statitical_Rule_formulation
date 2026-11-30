# Seed-Cluster & Stratified Resampling (`before_resampling` vs. `after_resampling`)
<!-- Created: 2026-11-30 | Last updated: 2026-11-30 | Edit count: 2 -->

- **Scope:** Complete statistical foundation, literature audit, sampling design, and implementation specification for the `after_resampling` pipeline.
- **Primary references:** 
  - Textbooks: Lind et al. (*Basic Statistics for Business & Economics*, Ch 8 & 12), Bluman (*Elementary Statistics*, Ch 1 & 14), James et al. (*An Introduction to Statistical Learning - ISLR*, Ch 5).
  - Primary Literature: Bellei et al. (*Elliptic2: Subgraph Representation Learning for AML*, 2024), Meiklejohn et al. (*A Fistful of Bitcoins*, 2013).
  - Internal: `docs/context/assumptions.md`, `docs/context/sampling_evaluation.md`, `docs/dev/hypothesis_testing/general/workflow-and-hypothesis-boundary.md`.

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
| **1. Stratification Dimensions** | 1D: Activity band only (`tx_2_4`, `tx_5_19`, `tx_20_99`, `tx_100_plus`) | **2D: Activity Band $\times$ Token-Mix** (`has_usdt` vs. `trx_only`) | `licit` is 80.1% TRX and 86.3% zero-USDT (active in 2023–2024), whereas `illicit` is 90.5% USDT (active in 2024–2025). 1D matching pairs a 2025 USDT laundering hub with a 2023 TRX dust account. |
| **2. Cohort Sampling Strategy** | Uniform downsampling across all cohorts | **Tripartite Strategy:**<br>• `illicit`: 100% Census<br>• `licit`: Coarsened Exact Matching (CEM)<br>• `suspicious`: Cluster Resampling by `primary_seed_address` | Preserves all rare illicit cases ($n=17,046$), draws balanced matched controls for licit, and honors network dependence in suspicious ($ICC = 0.1048\text{--}0.2663$). |
| **3. Statistical Estimators** | Naive unweighted sample means | **Dual Reporting:**<br>1. Matched ATT (Average Treatment Effect on the Treated)<br>2. Post-Stratification Survey Weights ($w_h = \frac{N_h}{n_h}$) | Unweighted matched comparisons estimate treatment effect among active wallets; survey weights recover population-level metrics without bias. |
| **4. Architectural Boundary** | Ad-hoc Python scripts in notebooks | **Dedicated Parquet Artifact:**<br>`outputs/hypothesis_testing/shared/matched_cohort.parquet` | Single reproducible source of truth for both `after_resampling` hypothesis testing and Phase 2 machine learning. |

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
* Licit controls are drawn from the 5,180,495 clean licit pool using 2D stratified quota matching:
  * **Dimension 1 (Activity Band):** `tx_2_4`, `tx_5_19`, `tx_20_99`, `tx_100_plus`.
  * **Dimension 2 (Token-Mix):** `has_usdt = TRUE` (wallets with $\ge 1$ clean USDT transfer) vs. `has_usdt = FALSE`.
* **Allocation Quota:** Within each of the 8 strata $(s_{\text{activity}}, s_{\text{usdt}})$, draw $k \times n_{\text{illicit}, s}$ licit controls (default $k = 1$ for balanced 1:1 matching; $k = 2$ for sensitivity).
* **Selection:** Deterministic pseudo-random draw using `hash(wallet_address || seed_salt)` to ensure 100% reproducibility.

### Arm C: `suspicious` Cohort — Seed-Cluster Resampling
* Because `suspicious` violates i.i.d. assumptions ($ICC = 0.1048$ for H2, $0.2663$ for H4; max cluster size = 766,661), individual wallets cannot be sampled independently.
* **Sampling Rule:** Resample at the **cluster level** (`primary_seed_address`). Draw $m$ seed clusters at random with replacement (or cluster bootstrap), taking all wallets belonging to the selected seeds. This preserves the exact intra-cluster correlation structure.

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
The resampling manifest records both unweighted and weighted effect sizes.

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
Every resampled run must produce a verifiable provenance manifest:
```json
{
  "source_snapshot": "phase1_transformed_transform_20261127T224625Z",
  "method": "2D Coarsened Exact Matching (Activity Band x Token Mix) + Seed-Cluster Sampling",
  "seed": 42,
  "matching_ratio": 1.0,
  "strata_counts": {
    "tx_2_4__usdt_true": {"n_illicit": 612, "n_licit_sample": 612, "weight_licit": 182.4},
    "tx_5_19__usdt_true": {"n_illicit": 2180, "n_licit_sample": 2180, "weight_licit": 34.1},
    "tx_100_plus__usdt_true": {"n_illicit": 8104, "n_licit_sample": 8104, "weight_licit": 3.6}
  },
  "total_sample_size": 34092,
  "created_at_utc": "2026-11-30T23:00:00Z"
}
```

---

## 6. Implementation Starter Query (DuckDB 2D Matching)

This query extracts the balanced evaluation slice directly from the frozen Parquet files in `< 2 seconds`:

```sql
-- 2D Stratified Matching (Activity Band x USDT Presence)
WITH illicit_strata AS (
    SELECT 
        wallet_address, wallet_class, total_tx_count,
        CASE 
          WHEN total_tx_count BETWEEN 2 AND 4 THEN 'tx_2_4'
          WHEN total_tx_count BETWEEN 5 AND 19 THEN 'tx_5_19'
          WHEN total_tx_count BETWEEN 20 AND 99 THEN 'tx_20_99'
          ELSE 'tx_100_plus'
        END AS activity_band,
        (usdt_tx_count > 0) AS has_usdt
    FROM read_parquet('outputs/etl/load/phase1_transformed_transform_20261127T224625Z/*__wallet_features.parquet')
    WHERE wallet_class = 'illicit' AND total_tx_count >= 2
),
licit_strata AS (
    SELECT 
        wallet_address, wallet_class, total_tx_count,
        CASE 
          WHEN total_tx_count BETWEEN 2 AND 4 THEN 'tx_2_4'
          WHEN total_tx_count BETWEEN 5 AND 19 THEN 'tx_5_19'
          WHEN total_tx_count BETWEEN 20 AND 99 THEN 'tx_20_99'
          ELSE 'tx_100_plus'
        END AS activity_band,
        (usdt_tx_count > 0) AS has_usdt,
        ROW_NUMBER() OVER (
            PARTITION BY 
              CASE 
                WHEN total_tx_count BETWEEN 2 AND 4 THEN 'tx_2_4'
                WHEN total_tx_count BETWEEN 5 AND 19 THEN 'tx_5_19'
                WHEN total_tx_count BETWEEN 20 AND 99 THEN 'tx_20_99'
                ELSE 'tx_100_plus'
              END,
              (usdt_tx_count > 0)
            ORDER BY hash(wallet_address || 'seed_42')
        ) AS rank_in_stratum
    FROM read_parquet('outputs/etl/load/phase1_transformed_transform_20261127T224625Z/*__wallet_features.parquet')
    WHERE wallet_class = 'licit' AND total_tx_count >= 2
),
quotas AS (
    SELECT activity_band, has_usdt, COUNT(*) AS target_k
    FROM illicit_strata
    GROUP BY activity_band, has_usdt
)
SELECT wallet_address, wallet_class, activity_band, has_usdt FROM illicit_strata
UNION ALL
SELECT l.wallet_address, l.wallet_class, l.activity_band, l.has_usdt
FROM licit_strata l
JOIN quotas q ON l.activity_band = q.activity_band AND l.has_usdt = q.has_usdt
WHERE l.rank_in_stratum <= q.target_k;
```

---

## 7. Verification

Verify that the shared statistical test suite passes and handles cluster dependence properly:

```bash
.venv/bin/python3 -m unittest src.scripts.hypothesis_testing.shared.tests.test_shared_ht
```
