# `hypothesis_testing`
<!-- Last updated: 2026-12-01 | Edit count: 2 -->

Code for the eight-step ANOVA workflow on the active hypotheses **H2, H4, H6** (H1, H3, H5 are deferred). The live plan, status, and task tables are in [`tasks/hypothesis_testing/`](../../../tasks/hypothesis_testing/README.md) — read the tracker first; this folder holds the code that runs the steps.

Eight steps: response/factor/groups → H0/Ha and α → explore → assumptions → omnibus test → post-hoc → effect size → conclusion. Assumptions decide the branch: Welch ANOVA + Games–Howell (primary continuous), Kruskal–Wallis + Dunn (distributional sensitivity), or Fisher/Wilson proportions (zero-inflated hurdle responses), paired with seed-cluster bootstrap on `suspicious`. Report effect sizes and exact denominators beside every p-value.

Inference constraints — nesting, seed-cluster dependence, illicit vs licit contrast — are in [`AGENTS.md`](../../../AGENTS.md).

## Folders

| Folder | Contents | Output |
| --- | --- | --- |
| `shared/` | Steps 4–7 statistical engine (`assumptions`, `omnibus`, `posthoc`, `effects`, `proportions`) plus pluggable `Sampler` contract (`sampling`, `cli`) | `outputs/hypothesis_testing/{before_resampling,after_resampling}/shared/` |
| `resampling/` | Pure 2D (`activity_band × has_usdt`) CEM + whole-seed cluster resampling engine and `matched_sampler` | `outputs/hypothesis_testing/after_resampling/shared/{matched_cohort.parquet,sampling_manifest.json,nflow.csv}` |
| `h2/` | H2 response, factors, groups, Steps 4–8 runner (`--sampler capped\|matched`) | `outputs/hypothesis_testing/{before_resampling,after_resampling}/h2/` |
| `h4/` | H4 proportion/hurdle + no-dust TRX sensitivity runner (`--sampler capped\|matched`) | `outputs/hypothesis_testing/{before_resampling,after_resampling}/h4/` |
| `h6/` | H6 all-tx & OUT-only falsification runner (`--sampler capped\|matched`) | `outputs/hypothesis_testing/{before_resampling,after_resampling}/h6/` |

One hypothesis, one folder. Each runner accepts an injected `Sampler` (`capped` → `before_resampling`, `matched` → `after_resampling`) so both stages execute the exact same test code without duplication.

## Inputs

- `outputs/etl/load/<snapshot>/` — frozen transformed Parquet snapshot (`wallet_features.parquet`, `clean_transactions.parquet`, `manifest.json`), queried read-only via DuckDB.
- `outputs/hypothesis_testing/after_resampling/shared/` — materialized `matched_cohort.parquet` + `sampling_manifest.json` verified against `snapshot.snapshot_id`.
- `outputs/eda/` — exploration outputs for Step 3 (distributions, group shape, outliers).

State the snapshot and row counts beside every quantitative claim, and never mix CSV-export counts with mirror or frozen-snapshot counts.

## Outputs

`outputs/hypothesis_testing/{before_resampling,after_resampling}/{shared,h2,h4,h6}/` — assumption-check tables, test result tables, post-hoc pairs, effect sizes, manifests, n-flow tables, and `verdict.md` reports.
