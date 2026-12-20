# Project Glossary
<!-- Last updated: 2026-12-20 | Edit count: 2 -->

Authoritative reference for keywords, abbreviations, software terms, and mathematical/statistical terms used across the repository.

---

## 1. Keywords & Meanings

### Rules, Hypotheses & Verdicts
| Keyword | Canonical Form | Meaning |
| --- | --- | --- |
| **Rule** | `S1`–`S6` | AML decision function and thresholds defined in `docs/dev/hypothesis_testing.md` (never write "rule H2"). |
| **Research Question** | `H1`–`H6` | Empirical claim a rule assumes; `Hn` ↔ `Sn` (`H2, H4, H6` for Hok; `H1, H3, H5` for Hong). |
| **Null Hypothesis** | `H0(Hn)` | Population parameter is equal across groups. |
| **Alternative Hypothesis** | `Ha(Hn)` | The rule's predicted direction. Never write `H1` for alternative hypothesis (`H1` is research question 1). |
| **Verdict** | `support` / `contradict` / `underpowered` | Evidence decision based on rule pass rates (`P(rule passes | group)`), ROC, or PR — not proof of a rule. |
| **Precursor** | — | A mean/location test run prior to rule evaluation; not a rule verdict on its own. |

### Cohorts & Data Frames
| Keyword | Meaning |
| --- | --- |
| **`illicit`** | Confirmed illicit wallets (`17,046` in frozen `phase1_transformed_transform_20261127T224625Z`, `cohort_wallet.parquet`). |
| **`suspicious`** | Flagged suspicious wallets (`3,959,525` in frozen snapshot). |
| **`licit`** | External DB wallets **after** removing `illicit` and `suspicious` overlap (`5,180,495` in frozen snapshot; `1,434,186` removed). Never pool `unlabeled` into `licit`. |
| **`unlabeled`** | Wallets without a label (`719,801` in frozen snapshot). Total across all 4 cohorts: `9,876,867` wallets. |
| **`background`** | Retired legacy term — do not use. |
| **`_L` frame** | Clean licit frame (current active target, e.g. `H0_L`, `Ha_L`). |
| **`_U` frame** | Legacy unlabeled frame (historical pre-transform). |

---

## 2. Abbreviations & Acronyms

| Abbreviation | Full Form | Context |
| --- | --- | --- |
| **AML** | Anti-Money Laundering | Core domain of the capstone project. |
| **ATT** | Average Treatment Effect on the Treated | Estimand for matched cohort contrasts. |
| **CLI** | Command-Line Interface | Pipeline execution via `main.py` / `uv run`. |
| **CV** | Cross-Validation | Model evaluation in statistical learning (`--stl-mode ml`). |
| **DB** | Database | External/online database source for ETL. |
| **DEP** | Data Engineering Pipeline | Team/workflow responsible for full-stack extraction from online DB (`team_guides.md`). |
| **DPA** | Data & Statistical Analysis | Analysis team/workflow (`README.md`). |
| **ECE** | Expected Calibration Error | Probability calibration metric in statistical learning. |
| **EDA** | Exploratory Data Analysis | Univariate, bivariate, multivariate, and profile analysis. |
| **ETL** | Extract, Transform, Load | Data ingestion and feature engineering pipeline (`L1`–`L3`). |
| **FPR** | False Positive Rate | Used in `Recall@1%FPR` for imbalanced classification. |
| **ICC** | Intraclass Correlation Coefficient | Measures within-seed dependence across clusters. |
| **KW** | Kruskal-Wallis | Non-parametric rank-based multi-group test. |
| **L1 / L2 / L3** | Layer 1 / Layer 2 / Layer 3 | Transform stages: `L1` transaction cleaning, `L2` cohort priority & nesting, `L3` wallet features & eligibility. |
| **ML** | Machine Learning | Statistical learning / classification models. |
| **PR** | Precision-Recall | Evaluation curve/metric for imbalanced classification. |
| **ROC** | Receiver Operating Characteristic | Evaluation curve/metric (`AUC-ROC`). |
| **STL** | Statistical Learning | Pipeline stage (`--stl-mode`). |
| **WA** | Web Application | Downstream web app team (`team_guides.md`, `handoff_webapp.md`). |

---

## 3. Software & Engineering Terms

| Term | Meaning |
| --- | --- |
| **Capped Mode (`--mode capped`)** | Default pipeline execution mode for limited compute environments. |
| **Full Mode (`--mode full`)** | High-compute pipeline execution mode keeping full-frame 2D CEM for `after_resampling`. |
| **DuckDB** | In-process analytical SQL engine used for stage profiling and reproducible exports. |
| **Parquet** | Columnar storage format used for frozen data snapshots (`cohort_wallet.parquet`, `matched_cohort.parquet`). |
| **Sampling Manifest (`sampling_manifest.json`)** | Metadata file recording resampling parameters and provenance alongside `matched_cohort.parquet` and `nflow.csv`. |
| **Seed-Cluster Resampling** | Deterministic resampling strategy anchored on seed clusters to build matched cohorts. |
| **`uv`** | Python package and project manager used to sync dependencies and run scripts (`uv sync`, `uv run`). |
| **Writer Rule** | Architectural convention governing which modules/scripts are permitted to write outputs. |

---

## 4. Mathematical & Statistical Terms

| Term | Meaning |
| --- | --- |
| **2D CEM (Coarsened Exact Matching)** | Non-parametric matching method used in `after_resampling` to balance covariates (`log1p_total_tx_count`, `log1p_usdt_tx_count`, `era_days_since_epoch`) between illicit and licit cohorts. |
| **ATT (Average Treatment Effect on the Treated)** | Unweighted matched contrast $\hat{\tau}_{\text{ATT}} = \bar{Y}_{\text{illicit}} - \bar{Y}_{\text{licit, matched}}$ estimating treatment effect among comparable wallets. |
| **Brier Score & ECE** | Calibration metrics measuring how closely predicted probabilities match observed event frequencies. |
| **Cliff's $\delta$ (Cliff's Delta)** | Non-parametric effect size measure quantifying how often values in one group exceed those in another. |
| **Fisher's Exact Test & Wilson CI** | Exact binary proportion test and confidence interval used for low-count rule-pass contrasts. |
| **ICC (Intraclass Correlation Coefficient)** | Metric quantifying within-cluster (seed) dependence (`0.0441–0.2663` across seeds). |
| **Kruskal-Wallis (KW) & Dunn Post-Hoc** | Non-parametric rank-based multi-group test and pairwise post-hoc comparison. |
| **Logit / Log-Odds** | Linear predictor $\text{logit}(P(\text{illicit})) = \beta_0 + \sum \beta_j x_j$ produced by Tier 1 regularized logistic regression. |
| **Mann-Whitney U Test** | Non-parametric two-group rank-sum test used for skewed/heavy-tailed features. |
| **Non-Parametric Test** | Distribution-free hypothesis test (e.g., Mann-Whitney U, Kruskal-Wallis, permutation/bootstrap) used when features are non-normal. |
| **$\omega^2$ (Omega-Squared)** | Effect size measure estimating the proportion of variance explained across groups. |
| **Pass Rate (`P(rule passes \| group)`)** | Conditional probability that a wallet satisfies a rule `Sn` given its cohort group; primary metric for rule verdicts. |
| **Post-Stratification Survey Weights ($w_h = N_h / n_h$)** | Inverse-probability population weights (`sampling_weight`) recorded alongside matched samples for population inference. |
| **PR-AUC (Average Precision)** | Primary ranking metric under extreme class imbalance (`1:304` `illicit:licit`). |
| **Recall@1%FPR** | Recall achieved at a 1% False Positive Rate threshold. |
| **ROC-AUC** | Area under the Receiver Operating Characteristic curve. |
| **Seed-Cluster Bootstrap** | Cluster-level resampling (`O(n_clusters)` per draw) preserving within-seed dependence. |
| **Tripartite Matched Cohort** | Matched cohort structure balancing three groups (`illicit`, `suspicious`, `licit`) during resampling. |
| **Underpowered** | Verdict when sample size or effect size is insufficient to support or contradict `Ha(Hn)` with statistical confidence. |
| **Activity Bands (5-band vs. 4-band)** | Coarsened `total_tx_count` strata: `resampling/strata.py` uses 5 bands (`tx_0_1`, `tx_2_4`, `tx_5_19`, `tx_20_99`, `tx_100_plus`), whereas `statistical_learning/shared/preprocessing.py` collapses the upper two into `tx_20_plus` (4 bands). Each stage derives bands independently from `total_tx_count`. |
| **Welch ANOVA** | Heteroscedasticity-robust ANOVA for comparing means when group variances are unequal. |
