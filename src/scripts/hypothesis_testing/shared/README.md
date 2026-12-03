# `hypothesis_testing/shared` — Reusable Steps 4–7 Statistical Engine
<!-- Last updated: 2026-12-01 | Edit count: 2 -->

Pure statistical core shared by `h2/`, `h4/`, and `h6/` over frozen transformed
Parquet snapshots (`src/scripts/eda/_shared/snapshot_io.py`):

| Module | Step | Functions |
| --- | --- | --- |
| `assumptions.py` | Step 4 | `audit_seed_cluster_dependence` (exact DuckDB ICC), `run_normality_and_variance_checks` (Shapiro–Wilk, Anderson–Darling, Brown–Forsythe/Levene), `plot_assumption_diagnostics` |
| `omnibus.py` | Step 5 | `welch_oneway_anova` (primary), `kruskal_wallis_test` (sensitivity), `classic_oneway_anova` (reference), `seed_cluster_bootstrap_diff` |
| `posthoc.py` | Step 6 | `games_howell_posthoc`, `dunn_posthoc`, `holm_adjust` |
| `effects.py` | Step 7 | `eta_and_omega_squared`, `cliffs_delta` ($O(n \log n)$ via Mann–Whitney $U$ + bootstrap CI), `cohens_d_welch` |
| `proportions.py` | Steps 5–7 | `two_proportion_contrast` (Wilson 95% CIs, Newcombe risk difference, $z$-test, Fisher exact), `resolve_ht_output_dir` (`stage=before_resampling\|after_resampling`), `write_ht_manifest` |
| `cli.py` | CLI | `add_sampler_args`, `sampler_from_args`: the one `--sampler` name → `Sampler` map used by every runner |
| `sampling.py` | Sample hand-off | `SampleRequest`, `Sampler`, `capped_sampler` (illicit census + capped arms → `before_resampling`), `arm_values`, `ensure_same_snapshot`, `resolve_sampler_output_dir`. Mechanism: [`pluggable-sampler.md`](../../../../docs/dev/hypothesis_testing/shared/pluggable-sampler.md) |

## Tests

```bash
python -m unittest src.scripts.hypothesis_testing.shared.tests.test_shared_ht \
    src.scripts.hypothesis_testing.shared.tests.test_sampling
```
