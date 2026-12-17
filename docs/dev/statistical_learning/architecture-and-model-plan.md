# Statistical Learning — Two-Track Architecture (Phase 1 Rule-Based & Phase 2 ML) and Math Audit
<!-- Created: 2026-12-02 | Last updated: 2026-12-16 | Edit count: 8 -->

- **Scope:** Two-track statistical learning design (`src/scripts/statistical_learning/`) organized into `shared/` (common splitting, train-fold-only preprocessing, and evaluation), `rule_based/` (**Phase 1:** interpretable, activity-stratified rule formulation & weighted score $R(w)$ for backend/SQL deployment), and `ml/` (**Phase 2:** Tier-1 linear+interaction GLM & Tier-2 GBDT). Grounded in `after_resampling` hypothesis-testing verdicts, *An Introduction to Statistical Learning* (ISLR Ch. 4–8), and *Elliptic2* (Bellei et al., 2024).
- **Primary references:**
  - [`train-fold-scaling-and-model-gate.md`](train-fold-scaling-and-model-gate.md)
  - [`docs/context/final_report.md`](../../context/final_report.md)
  - [`docs/context/current_progress_and_gaps.md`](../../context/current_progress_and_gaps.md)
  - [`docs/dev/hypothesis_testing/general/seed-cluster-resampling.md`](../hypothesis_testing/general/seed-cluster-resampling.md)
  - [`docs/dev/hypothesis_testing/general/workflow-and-hypothesis-boundary.md`](../hypothesis_testing/general/workflow-and-hypothesis-boundary.md)

> **Hong H1/H3/H5 arm (2026-12-13, provisional):** H1/H3/H5 are a **separate,
> standalone arm**, not part of this H2/H4/H6 two-track score. H3 is a
> banded **lifetime topology proxy**, not the 1.5 h S3 rule; H5 is a separate
> `d ≤ 2` graph rule, never a model feature. The decision, artifact schema,
> serving contract, and web-app recipe (§6.1) are in
> [`hong-score-h1-h3-h5.md`](hong-score-h1-h3-h5.md). H2/H4/H6 artifacts and
> behavior remain unchanged.
>
> **Combined Phase-1 all-rule score (2026-12-16, provisional):** the web-app
> serving score combines H1/H3 (Hong) with the H2/H4/H6 rule indicators
> (Hok `rule_config.json` thresholds) in one Phase-1 logistic/Platt artifact;
> H5 remains separate `d ≤ 2`. Hok's Phase-2 ML track is not included. Contract
> and recipe: [`combined-all-rules-score.md`](combined-all-rules-score.md); output
> `outputs/statistical_learning/combined/{capped,full}/`.

---

## 1. Gate Status & What `after_resampling` Proved

The `after_resampling` evaluation (`outputs/hypothesis_testing/after_resampling/{h2,h4,h6}/verdict.md`, frozen snapshot `phase1_transformed_transform_20261127T224625Z`, `9,876,867` wallets) completed Steps 1–8 for `H2`, `H4`, and `H6`. While the rigid literature binary rules (`S2`, `S4`, `S6`) returned `contradict`, the matched contrasts established **four empirical laws** that dictate how `statistical_learning/` must be built:

| Finding | Observed Evidence (`after_resampling`) | Architectural Consequence for STL |
| --- | --- | --- |
| **1. Simpson's Paradox & Band-Dependent Magnitude (`H2`)** | Unstratified `illicit` lives longer (`δ = +0.466`), but 2D-matched `illicit` lives **shorter** (`δ = -0.239`, `p = 6.2e-193`), strengthening from `tx_5_19` (`δ = -0.109`) to `tx_100_plus` (`δ = -0.484`). | Models **must** condition lifetime features on `activity_band` / `total_tx_count` rather than applying a global cutoff. |
| **2. Non-Monotonic Sign Flip (`H6`)** | In `after_resampling/h6/activity_stratified.csv`, `log1p_cv_delta_t_all` is **higher** in `illicit` for `tx_5_19` (`δ = +0.574`) and `tx_20_99` (`δ = +0.204`), but **lower** for `tx_100_plus` (`δ = -0.411`). | A single linear slope across all activity levels cancels out opposite effects. Linear baselines require **interaction terms** (`activity_band × cv_delta_t`), and tree-based models are needed as a non-linear benchmark. |
| **3. Zero-Inflated Hurdle Structure (`H4`)** | `jaccard_index` is `0.0` for `75.4%–98.6%` of eligible wallets (`≥ 0.50` diluted by hub degree), yet `P(J > 0)` is **2.5× higher** in `illicit` (`24.59%` vs. `9.58%`). | Encode `jaccard_index` as a **two-part hurdle** (`has_gas_overlap = (jaccard_index > 0)` + conditional magnitude), never as a raw linear regressor alone. |
| **4. Seed Dependence & Frame Asymmetry** | `suspicious` has `ICC = 0.0441–0.2663` across `15,617` seeds; population `illicit` (`17,046`) vs. clean `licit` (`5,180,495`) is **1 : 304**, with `83.2%` of `licit` being `0–1` tx dust. | Cross-validation must be **seed-grouped** (`primary_seed_address`) and **2D-stratified**; training may use matched/weighted strata, but validation must score against realistic base rates using **PR-AUC** and **calibrated probabilities**. |

> [!IMPORTANT]
> **Gate boundary:** Production rule-weight calibration and threshold optimization (`Phase 5`) remain gated until redesigned metrics (e.g., session-segmented `H6` CV, asymmetric `H4` funder overlap, and `H1`/`H3`/`H5` teammate verdicts) are finalized. Infrastructure (`split/`, `features/`) can be built and unit-tested first without leaking into premature threshold tuning.

---

## 2. Data Access, Splitting, and Leakage Prevention

### 2.1 Source of Truth: Frozen Parquet, Not `matched_cohort.parquet`
Models read directly from `outputs/etl/load/<snapshot>/*__wallet_features.parquet` (and `*__cohort_wallet.parquet` if needed) via DuckDB, **never** from the live PostgreSQL mirror and **never** by training/evaluating on `outputs/hypothesis_testing/after_resampling/shared/matched_cohort.parquet` as a single pre-sampled pool.

**Why not train/test directly on `matched_cohort.parquet`?**
`matched_cohort.parquet` (`91,667` rows) was built for *inferential hypothesis testing* (`ATT` estimation). If you run k-fold CV inside `matched_cohort.parquet`:
1. Your validation fold has a fake 50/50 `illicit:licit` prior instead of the real 1:304 network prior, inflating precision and distorting probability calibration.
2. `licit` controls (`17,046`) were selected using `illicit` stratum counts across the *entire* dataset, which leaks global stratum proportions into validation folds.

**Scenario:** Think of `matched_cohort.parquet` as a balanced clinical case-control trial, whereas `wallet_features.parquet` is the hospital's full patient registry. You can downsample/weight controls *inside* a training fold to help the model learn subtle differences, but you **must** evaluate on an untouched validation fold drawn from the true registry distribution (or with exact inverse-probability post-stratification weights) to know how many false alarms an investigator will actually see.

### 2.2 Cluster-Aware, 2D-Stratified Cross-Validation (`split/`)
We use `StratifiedGroupKFold` (`n_splits=5`, deterministic `random_state=42`):
- **Grouping key (`group_id`):**
  - For wallets with a non-null `primary_seed_address` (`illicit` hop-0 seeds and `suspicious` hop 1–5): `group_id = primary_seed_address`.
  - For `licit` (and any unseeded wallet): `group_id = wallet_address` (each independent wallet is its own singleton cluster).
  - **Invariant:** `assert set(train_seeds).isdisjoint(set(val_seeds))` for every fold. No laundering cluster ever spans train and validation.
- **Stratification target (`strata_key`):**
  - Composite key `(wallet_class, activity_band, has_usdt)` using the exact partition in `src/scripts/hypothesis_testing/resampling/strata.py` (`tx_0_1`, `tx_2_4`, `tx_5_19`, `tx_20_99`, `tx_100_plus` × `usdt_tx_count > 0`).
  - Guarantees every fold receives proportional `illicit` cases across all 10 activity × token-mix strata.
- **Cohort arm separation:**
  - **Primary binary task (`illicit` vs. `clean licit`):** Trains and evaluates on `wallet_class IN ('illicit', 'licit')` (`17,046` vs. `5,180,495`).
  - **`suspicious` (`3,959,525`) & `unlabeled` (`719,801`):** Excluded from binary ground-truth training by default (because `suspicious` is hop-derived and `unlabeled` has unknown labels). Evaluated **out-of-sample** post-fit to verify risk-score monotonicity across `min_hop_level` (`1..5`) and flag high-risk unlabeled hubs for manual audit.
- **Optional Holdout Test Set:** Reserve 1 outer fold (20% of seeds/wallets, locked before any hyperparameter search) for final unbiased reporting; run 4-fold inner `StratifiedGroupKFold` on the remaining 80% for model selection.

### 2.3 Training-Fold-Only Imbalance Handling
Inside each training fold **only** (never before splitting):
- **Option A (Class-Weighted Loss):** Keep all training `licit` wallets (or a large stratified subset) and set `class_weight="balanced"` (or exact inverse-prevalence weights) in Logistic Regression / `scale_pos_weight` in GBDT.
- **Option B (In-Fold 2D-CEM Subsampling):** Apply 2D `activity_band × has_usdt` matching *exclusively* to `X_train, y_train` to match `1:1` or `1:5` `illicit:licit` ratios, speeding up training while keeping `X_val, y_val` at the full unadjusted distribution.

---

## 3. Feature & Stateful Scaling Architecture (`features/`)

### 3.1 Stateless (ETL) vs. Stateful (STL) Boundary
ETL (`wallet_features.parquet`) already ships stateless `log1p_*` columns (`log1p_tx_lifetime_days`, `log1p_cv_delta_t_all`, `log1p_cv_delta_t_out`, `log1p_usdt_volume`, `log1p_trx_volume`, `log1p_total_tx_count`, `log1p_min_passthrough_sec_usdt`). All **data-dependent** transforms live in `src/scripts/statistical_learning/features/` inside a `sklearn.pipeline.Pipeline`:

1. **`QuantileWinsorizer` (Custom `BaseEstimator, TransformerMixin`):**
   - Learns `[p_low, p_high]` (default `0.005` / `0.995`) on `X_train` continuous columns only, clipping extreme whale/exchange outliers in `X_val` to the training caps.
2. **Scaling (`RobustScaler` / `StandardScaler`):**
   - `RobustScaler` (median/IQR) for heavy-tailed continuous features (`usdt_volume`, `tx_lifetime_days`, `amount_cv_usdt`) in linear models; `StandardScaler` after `log1p` + Winsorization for L1/L2 regularization comparability. Tree models bypass scaling.
3. **Eligibility & Missingness Indicators:**
   - Features like `cv_delta_t_out` or `min_passthrough_sec_usdt` are `NULL` when `elig_h6_out = FALSE` or `elig_h1 = FALSE`.
   - **Rule:** Never drop ineligible rows silently (violates n-flow hygiene) and never impute `0.0` without an indicator. Use `SimpleImputer(strategy="median")` fit on `X_train` **paired with** explicit binary flags (`elig_h1`, `elig_h2_ge5`, `elig_h4`, `elig_h6_all`, `elig_h6_out`).

### 3.2 Candidate Feature Matrix (Grounded in `DATA_DICTIONARY.md` + Redesigned Signals)
| Group | Features in `wallet_features.parquet` | Encoding / Redesign Notes |
| --- | --- | --- |
| **Activity & Token Mix** | `log1p_total_tx_count`, `usdt_tx_count`, `trx_tx_count_nodust`, `has_usdt`, `activity_band` | One-hot `activity_band` (`tx_0_1`..`tx_100_plus`) used both directly and in interaction terms. |
| **H1 (Pass-Through)** | `log1p_min_passthrough_sec_usdt`, `in_out_vol_ratio_usdt`, `elig_h1` | Continuous `log1p` + `elig_h1` flag (replaces binary `h1_pass_15m`). |
| **H2 (Temporal Burstiness)** | `log1p_tx_lifetime_days`, `burst_ratio_usdt`, `burst_ratio_usdt_any`, `elig_h2_ge5` | Interaction `activity_band × log1p_tx_lifetime_days` captures band-specific magnitude. |
| **H3 (Topology)** | `in_degree_usdt`, `out_degree_usdt`, `fan_out_in_ratio_usdt`, `amount_cv_usdt`, `elig_h3` | `log1p` on degrees/ratios + Winsorization. |
| **H4 (Gas Co-Occurrence)** | `jaccard_index`, `elig_h4` | **Hurdle encoding:** `has_gas_overlap = (jaccard_index > 0)` + `log1p(jaccard_index)`; Phase-2 addition: asymmetric funder-overlap fraction & no-dust flag. |
| **H6 (Cadence)** | `log1p_cv_delta_t_all`, `log1p_cv_delta_t_out`, `elig_h6_all`, `elig_h6_out` | **Interaction:** `activity_band × log1p_cv_delta_t_all` captures the `tx_5_19` (`+`) vs. `tx_100_plus` (`-`) sign flip; Phase-2 addition: intra-session CV (`τ = 1h`). |
| **Volume** | `log1p_usdt_volume`, `log1p_trx_volume`, `usdt_in_volume`, `usdt_out_volume` | `log1p` + `RobustScaler` for Tier-1; raw/log for Tier-2. |

> [!WARNING]
> **Leakage check on cohort metadata:** Columns `min_hop_level`, `max_hop_level`, `seed_count`, `hop_row_count`, `primary_seed_address`, `in_illicit_accounts`, and `in_licit_accounts` are **label-construction / graph-crawl artifacts**, not behavioral features. They **must be excluded** from `X` (used only for grouping, stratification, and post-hoc evaluation).

---

## 4. Two-Track Progression (`rule_based/` vs. `ml/`)

We separate **Phase 1 (Rule-Based Formulation)** from **Phase 2 (Machine Learning)** while evaluating both on the **exact same `shared/` CV folds** and true `1:304` population prior:

### 4.1 Track 1 — Phase 1: Rule-Based Formulation (`rule_based/`)
Naive global binary rules (`S2`, `S4`, `S6`) returned `contradict` because `83.2%` of `licit` wallets are `0–1` tx dust and cadence flips sign across activity bands. A mathematically valid Phase-1 rule system requires:
1. **Dust / Eligibility Gate:** Condition rules on `total_tx_count >= 2` (or `>= 5` for burst/cadence) and `has_usdt` so retail dust never triggers hub rules.
2. **Activity-Stratified & Hurdle Sub-Rules ($S_i \in [0, 1]$ or $\{0, 1\}$, strictly H2, H4, H6 scope):**
   - `H2` (`rule_h2_burst`, `rule_h2_short_lifetime_ge5`): `burst_ratio_usdt >= τ_{2b}` and `elig_h2_ge5 AND log1p_tx_lifetime_days <= τ_{2,ge5}` (band-conditioned)
   - `H4` (`rule_h4_gas_overlap`): `jaccard_index > τ_4` (hurdle indicator; `P(J > 0)` is 2.5× higher in `illicit`, whereas `>= 0.50` is diluted by hub degree)
   - `H6` (`rule_h6_band_cv_delta_t`): finite `log1p_cv_delta_t_all` conditioned on `activity_band` (elevated CV in `tx_2_4`/`tx_5_19`, depressed/robotic CV in `tx_20_plus`; `NULL` never triggers; Phase-2 intra-session CV `τ = 1h`).
3. **Train-Fold-Only Calibration & Threshold Selection:** Fit rule weights $w_i \in [0, 3]$ (non-negative constrained logistic regression or $F_\beta$ sweep) **inside training folds only**—never tune thresholds on the full `9.88M` frame (threshold leakage). Export $R(w) = \min(10, \sum w_i S_i(w))$ and tier cutoffs (`Low / Medium / High`) for O(1) SQL/backend execution.

### 4.2 Track 2 — Phase 2: Machine Learning (`ml/`)
We pair an **interpretable parametric baseline** with a **non-linear tree benchmark** (ISLR Ch. 4, 7, 8):

- **Tier 1 (Interpretable Linear + Interaction GLM):** Regularized Logistic Regression (`WeightedLogisticRegression` / ElasticNet) with `activity_band × log1p_tx_lifetime_days`, `activity_band × log1p_cv_delta_t_all`, and `has_gas_overlap` hurdle. Produces a closed-form log-odds equation $\text{logit}(P(\text{illicit})) = \beta_0 + \sum \beta_j x_j$ directly deployable in the backend without an ML runtime.
- **Tier 2 (Non-Linear Benchmark — `HistGradientBoostingClassifier` / LightGBM):** Native `NULL` eligibility handling and automatic discovery of higher-order interactions. Quantifies the **interpretability–performance gap** ($\Delta \text{PR-AUC}$) over Phase 1 `rule_based/` and Phase 2 Tier 1.

*(Optional Tier 1.5: Generalized Additive Model / spline logistic regression if smooth non-linear curves per feature are needed while retaining additivity.)*

---

## 4.5 Mathematical Audit & Implemented Fixes (`shared/` and `ml/`)

1. **Seed-Grouped CV & Stratified Holdout:** Replaced plain stratified folding with `stratified_group_kfold_indices` (grouped by `COALESCE(primary_seed_address, wallet_address)`, 2D-stratified by `y × activity_band × has_usdt`) and stratified `outer_holdout_split(..., y=y)` so both classes populate the 20% cluster holdout for both GLM and GBDT.
2. **Temporal Forward Validation (`attach_first_tx_ts`):** Reads `first_tx_ts` from `wallet_features.parquet` when materialized, and falls back to computing `MIN(EPOCH(block_timestamp))` from `clean_transactions.parquet` via DuckDB so `temporal_era_split` runs even against older frozen snapshots.
3. **Collinearity & Predictor Standardization (`FoldPreprocessor`):** Dropped the empty/collinear `band_tx_2_4_x_log1p_cv_delta_t_all` term (since `log1p_cv_delta_t_all` is `NULL` for all `tx_2_4` wallets) and standardized weighted moments across continuous features, eligibility flags, and derived interaction terms inside training folds (`_weighted_mean_std`).
4. **Scale-Invariant L2 Penalty & Depth-3 GBDT (`ml/model.py`):** Removed `/ n_samples` from L2 regularization on unit-normalized weighted mean BCE (`l2_reg = 1e-3` default, invariant across `capped` and `full` sample sizes/HT weights). Upgraded `WeightedGBDT` from stumps to `max_depth=3` regression trees using weighted quantile candidate bins (up to `q = 0.995`), active-weight normalization, and out-of-fold / exported `PlattCalibrator` scaling for GBDT alongside GLM.
5. **Memory-Safe Full-Mode Execution (`shared/preprocessing.py`, `ml/model.py`, `ml/main.py`):**
   - **Sequential large-frame CV guard:** `ml/main.py` removes eager 5-fold `df.loc[...]` pre-slicing (`fold_tasks`) and runs folds sequentially when `len(df) > _LARGE_FRAME_SEQUENTIAL_THRESHOLD` (`250,000`), even if `--n-jobs max` is passed, preventing 5 concurrent `ProcessPoolExecutor` workers from duplicating `4.16M`-row DataFrames and `~889 MB` design matrices on 23 GB hosts.
   - **Histogram-binned `WeightedGBDT`:** Pre-bins each feature once (`uint8` via `np.searchsorted`, sorting once per feature for `_weighted_quantiles_batch`) and grows trees over `int32` row indices via `np.bincount`, eliminating recursive `X[best_left]` / `g[left]` / `h[left]` array copies during training and prediction (`_TreeNode._predict_into`).
   - **Vectorized group k-fold & shallow-copy preprocessing:** `stratified_group_kfold_indices` encodes strata as integers, assigns multi-row seed groups greedily, and distributes singleton wallets per stratum in NumPy slices (avoiding a 5.2M-entry Python string/dict heap). `FoldPreprocessor` writes standardized blocks directly into a preallocated array, and `attach_first_tx_ts` sets DuckDB `preserve_insertion_order = false` and maps `first_tx_ts` onto a shallow DataFrame copy before `ml/main.py` frees `df` prior to loading `3.96M` `suspicious` rows.

---

## 5. Evaluation Metrics, Calibration, and Phase-2 Score Assembly (`calibration/`)

### 5.1 Why Accuracy & Uncalibrated ROC-AUC Are Insufficient
At a 1:304 `illicit:licit` ratio, a trivial all-zero classifier has `99.67%` accuracy, and ROC-AUC weights false positives against 5.18M `licit` wallets uniformly across irrelevant high-FPR regions.

**Mandatory Evaluation Suite (reported with snapshot ID, n-flow, and fold mean ± SD):**
1. **PR-AUC (Average Precision):** Primary ranking metric under extreme class imbalance.
2. **Recall @ Fixed FPR (`1%`, `5%`) & Precision @ Top-K (`K = 1,000`, `5,000`):** Measures operational utility for AML investigators with finite alert review capacity.
3. **Activity-Stratified Performance:** Report PR-AUC and Recall@1%FPR *per `activity_band`* (`tx_2_4`, `tx_5_19`, `tx_20_99`, `tx_100_plus`) so a model cannot hide poor performance on low-tx illicit wallets behind high-volume hubs.
4. **Calibration Metrics:** Brier score and Expected Calibration Error (ECE) / reliability diagram.

### 5.2 Probability Calibration & Prior-Odds Correction
If a model is trained on in-fold 2D-CEM matched data (1:1 prior, $\pi_{\text{train}} = 0.5$) or balanced class weights, its raw predicted probability $\hat{p}_{\text{train}}$ is systematically overconfident relative to the population prior $\pi_{\text{pop}} \approx 0.00328$ (`17,046 / 5,197,541`).
- **Correction:** Apply out-of-fold **Platt scaling / Isotonic regression** on unadjusted validation folds, or analytic **prior-odds offset**:
  $$\text{logit}(\hat{p}_{\text{pop}}) = \text{logit}(\hat{p}_{\text{train}}) + \ln\left(\frac{\pi_{\text{pop}}}{1 - \pi_{\text{pop}}}\right) - \ln\left(\frac{\pi_{\text{train}}}{1 - \pi_{\text{train}}}\right)$$
- **Phase-2 Rule Weights & Thresholds:** Derive `w_1 ... w_6` (bounded `[1, 3]` or normalized `[0, 1]`) from standardized Tier-1 coefficients or permutation PR-AUC drop, and select operational cutoffs for `R(A) = min(10, sum(w_i * S_i))` by maximizing `F_beta` (`beta = 0.5` for precision-priority or `beta = 2.0` for recall-priority) on calibrated out-of-fold probabilities.

---

## 6. Hedgehog-Aligned Layout & Implementation Roadmap

Following `AGENTS.md` (Hedgehog mode: mirror `src/scripts/`, `outputs/`, `docs/dev/`, and `tasks/`):

```text
dev/data_analysis/
├── src/scripts/statistical_learning/
│   ├── shared/         # DuckDB loader, StratifiedGroupKFold, weighted FoldPreprocessor, metrics/calibration
│   ├── rule_based/     # Phase 1: activity-stratified & hurdle rules, calibrated R(w) scorer & SQL/JSON export
│   ├── ml/             # Phase 2: Tier-1 Linear+Interaction GLM & Tier-2 HistGB/LightGBM runners
│   └── tests/          # Unit & leakage tests across shared/, rule_based/, and ml/
├── outputs/statistical_learning/
│   ├── shared/         # Shared split manifests / diagnostics
│   ├── rule_based/     # {capped,full}/ rule thresholds, weights, cv_metrics.csv, manifest.json
│   └── ml/             # {capped,full}/ cv_metrics.csv, coefficients.csv, pr_and_calibration.png, manifest.json
├── docs/dev/statistical_learning/
│   ├── train-fold-scaling-and-model-gate.md
│   └── architecture-and-model-plan.md
└── tasks/statistical_learning/
    ├── README.md
    └── main.md
```

### Dependencies to Add (`dev/data_analysis/pyproject.toml`)
- Core ML: `scikit-learn>=1.6` (provides `StratifiedGroupKFold`, `ColumnTransformer`, `LogisticRegression`, `HistGradientBoostingClassifier`, `CalibratedClassifierCV`, `average_precision_score`).
- Optional / Phase 4: `lightgbm>=4.5` (if faster histogram GBDT or native categorical/missing handling outperforms `HistGradientBoostingClassifier`).

### Phased Execution Plan (One Subcategory per Branch)
| Phase | Branch | Commit Label | Scope & Verification |
| --- | --- | --- | --- |
| **1. Architecture & Task Plan** | `layhok/STL-general` | `[DOC-general]` | This doc + `tasks/statistical_learning/{README,main}.md`. Verify links and `AGENTS.md` compliance. |
| **2. Seed-Grouped CV Splitter** | `layhok/STL-split` | `[FEAT-split]` | Add `scikit-learn` to `pyproject.toml`; build `split/` DuckDB loader + `StratifiedGroupKFold` + `pytest` asserting zero seed overlap and exact stratum counts. |
| **3. Stateful Feature Pipeline** | `layhok/STL-features` | `[FEAT-features]` | Build `QuantileWinsorizer`, `ColumnTransformer`, hurdle + interaction encoders, and `pytest` leakage tests (fit on fold A, verify fold B extremes do not alter fold A caps). |
| **4. Tier-1 & Tier-2 Models** | `layhok/STL-models` | `[FEAT-models]` | Implement Tier-1 ElasticNet Logistic Regression + Tier-2 GBDT runner; output `cv_metrics.csv`, activity-stratified PR-AUC, feature importance, and `manifest.json`. |
| **5. Calibration & Rule Weights** | `layhok/STL-calibration` | `[FEAT-calibration]` | Implement OOF Platt/Isotonic calibration, prior-odds adjustment, Recall@FPR sweeps, and Phase-2 `w_i` / `R(A)` export (gated on finalized redesigned H2/H4/H6 metrics). |
