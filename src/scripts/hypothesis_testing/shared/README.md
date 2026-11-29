# `hypothesis_testing/shared` — Reusable Steps 4–7 Statistical Engine
<!-- Last updated: 2026-11-29 | Edit count: 1 -->

Pure statistical core shared by `h2/`, `h4/`, and `h6/` over frozen transformed
Parquet snapshots (`src/scripts/eda/_shared/snapshot_io.py`):

| Module | Step | Functions |
| --- | --- | --- |
| `assumptions.py` | Step 4 | `audit_seed_cluster_dependence` (exact DuckDB ICC), `run_normality_and_variance_checks` (Shapiro–Wilk, Anderson–Darling, Brown–Forsythe/Levene), `plot_assumption_diagnostics` |
| `omnibus.py` | Step 5 | `welch_oneway_anova` (primary), `kruskal_wallis_test` (sensitivity), `classic_oneway_anova` (reference), `seed_cluster_bootstrap_diff` |
| `posthoc.py` | Step 6 | `games_howell_posthoc`, `dunn_posthoc`, `holm_adjust` |
| `effects.py` | Step 7 | `eta_and_omega_squared`, `cliffs_delta` ($O(n \log n)$ via Mann–Whitney $U$ + bootstrap CI), `cohens_d_welch` |
| `proportions.py` | Steps 5–7 | `two_proportion_contrast` (Wilson 95% CIs, Newcombe risk difference, $z$-test, Fisher exact), `resolve_ht_output_dir`, `write_ht_manifest` |

## Tests

```bash
python -m unittest src.scripts.hypothesis_testing.shared.tests.test_shared_ht
```
