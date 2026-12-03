# `hypothesis_testing/resampling` — Tripartite Matched-Cohort Engine
<!-- Created: 2026-12-01 | Last updated: 2026-12-03 | Edit count: 2 -->

Builds the reproducible `after_resampling` evaluation slice directly from frozen
transformed Parquet snapshots (`outputs/etl/load/phase*_transformed_*/`) without
touching L0 mirror tables (`illicit.*`, `licit.*`).

| Module | Layer | Responsibility |
| --- | --- | --- |
| `strata.py` | Pure core | Single source of truth for 2D `activity_band` (`tx_0_1`, `tx_2_4`, `tx_5_19`, `tx_20_99`, `tx_100_plus`) × `has_usdt` (`usdt_tx_count > 0`) classification and generated DuckDB SQL `CASE` expressions |
| `design.py` | Pure core | `SamplingDesign`, `allocate_cem_quotas` (100% `illicit` census + `licit` CEM quota + post-stratification weights $w_h = N_h / n_h$), `compute_cluster_sampling_weight`, `validate_sample_budget` (`<= 100,000` rows) |
| `draw.py` | DuckDB shell | `build_matched_cohort` (portable `md5(entity || ':' || seed)` ordering, whole-seed integrity assertion, full 4-arm `nflow.csv`), `write_matched_cohort`, and `matched_sampler` (implements `shared.sampling.Sampler`) |
| `balance.py` | Diagnostics | ATT covariate balance (`balance.csv`), Love plot (`balance_love.png`), and `before_after_contrast.csv` joining `before_resampling/{full,capped}/<h>` vs. `after_resampling/<h>` on `(contrast, response)` |
| `main.py` | CLI | Materializes `matched_cohort.parquet`, `sampling_manifest.json`, `nflow.csv`, and balance diagnostics under `outputs/hypothesis_testing/after_resampling/shared/` |

Mechanism, trade-offs, and limits:
[`docs/dev/hypothesis_testing/resampling/tripartite-matched-cohort.md`](../../../../docs/dev/hypothesis_testing/resampling/tripartite-matched-cohort.md).

## Commands

```bash
.venv/bin/python3 -m unittest src.scripts.hypothesis_testing.resampling.tests.test_resampling
.venv/bin/python3 -m src.scripts.hypothesis_testing.resampling.main
```
