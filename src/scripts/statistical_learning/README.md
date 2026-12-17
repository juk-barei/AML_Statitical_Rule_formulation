# `statistical_learning`

Two-track modeling and rule-formulation pipeline downstream of `after_resampling` hypothesis testing (`outputs/hypothesis_testing/after_resampling/{h2,h4,h6}/`). The separate Hong H1/H3/H5 arm is documented in [`docs/dev/statistical_learning/hong-score-h1-h3-h5.md`](../../../docs/dev/statistical_learning/hong-score-h1-h3-h5.md). The combined Phase-1 all-rule serving score is documented in [`docs/dev/statistical_learning/combined-all-rules-score.md`](../../../docs/dev/statistical_learning/combined-all-rules-score.md).

## Directory Structure

| Subdirectory | Phase / Role | Outputs (`outputs/statistical_learning/`) |
| --- | --- | --- |
| `shared/` | Frozen Parquet loader, seed-grouped 2D-stratified CV splitter, train-fold-only `FoldPreprocessor`, calibration & PR/FPR metrics | `shared/` |
| `rule_based/` | **Phase 1:** Activity-stratified & hurdle rules, train-fold-calibrated weighted score $R(w) = \sum w_i S_i$ for O(1) SQL/backend triage | `rule_based/{capped,full}/` |
| `ml/` | **Phase 2:** Tier-1 Linear+Interaction GLM (`WeightedLogisticRegression`) and Tier-2 non-linear benchmark (GBDT) | `ml/{capped,full}/` |
| `hong/` | **Separate Hong H1/H3/H5 arm (provisional):** learned long-hold H1, banded lifetime H3 proxy, separate H5 `d ≤ 2`; does not modify the H2/H4/H6 track | `hong/{capped,full}/` |
| `combined/` | **Combined Phase-1 all-rule score (provisional):** H1/H3 + H2/H4/H6 rule indicators + activity bands, H5 separate `d ≤ 2`; Hok Phase-2 ML excluded | `combined/{capped,full}/` |

## Rules

- Read frozen Parquet from `outputs/etl/load/<snapshot>/` via DuckDB (`wallet_features.parquet`), never the live PostgreSQL mirror and never `matched_cohort.parquet` as a single CV pool.
- Group CV splits by `COALESCE(primary_seed_address, wallet_address)` so no laundering cluster spans train and validation.
- Keep `illicit`, `licit`, `suspicious`, and `unlabeled` separate; train/evaluate binary models on `illicit` vs. `licit` (`1:304` true prior), and audit `suspicious` / `unlabeled` out-of-sample.
- Fit all stateful preprocessing (Winsorization, imputation, scaling, rule weights/thresholds) strictly inside training folds (weighted when `mode="capped"`).
- Every CLI entry point must define explicit `help` descriptions for all flags and print the resolved options (including defaults) when executed (unless `--quiet` is passed).

## Web App Serving Artifacts

Each track exports a self-contained JSON formula artifact for the web app backend/API:

- **Phase 1 (`rule_based/{capped,full}/rule_config.json`)**: Contains thresholds, calibrated rule weights, intercept, and Platt calibration (`slope`, `intercept`). Score any wallet dict via `predict_wallet_from_rule_config(features, config)`.
- **Phase 2 (`ml/{capped,full}/ml_model.json`)**: Contains `FoldPreprocessor` clip bounds/medians and standardized moments across continuous features, flags, and derived terms (`9` non-collinear terms), Tier-1 GLM weights/intercept, Tier-2 depth-3 GBDT trees (`trees`), and Platt calibration for both tiers. Score any wallet dict via `predict_wallet_from_ml_model(features, artifact, tier="glm" | "gbdt")`.
- **Combined Phase 1 (`combined/{capped,full}/combined_score_config.json`)**: Contains activity-band weights, H1/H3 thresholds/weights, H2/H4/H6 fixed thresholds + learned combined weights, intercept, Platt calibration, cross-fitted tiers, and separate H5 `d ≤ 2` block. Score any wallet dict via `predict_combined_score` / `predict_combined_tier` / `predict_h5_proximity` in `combined/main.py`; this is the web app's combined `risk_score` source.
- **Temporal Era Split Fallback**: Reads `first_tx_ts` directly from `wallet_features.parquet` when materialized, or derives `MIN(EPOCH(block_timestamp))` from `clean_transactions.parquet` via DuckDB (`attach_first_tx_ts`) for older snapshots.

Architecture, math audit, and roadmap: [`docs/dev/statistical_learning/architecture-and-model-plan.md`](../../../docs/dev/statistical_learning/architecture-and-model-plan.md).
Data and inference contract: [`AGENTS.md`](../../../AGENTS.md).
