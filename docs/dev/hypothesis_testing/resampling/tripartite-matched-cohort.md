# Tripartite Matched-Cohort Engine (`hypothesis_testing/resampling`)
<!-- Created: 2026-12-01 | Last updated: 2026-12-01 | Edit count: 1 -->

## Why Resampling Lives in `hypothesis_testing/resampling/`, Not `etl/transform/`

1. **Consumer Neutrality of L1–L3 (`AGENTS.md`):** `etl/transform/` prepares
   cleaned events, cohort labels, and wallet-level features for **all consumers**
   (`H1`–`H6` plus `wallet_serving` for the web application). Downsampling
   `5,180,495` `licit` wallets to `17,046` case-matched controls is an
   inferential case-control slice tailored to `illicit`, not a domain feature
   transform.
2. **Data-Dependent Quotas:** Licit stratum targets $k \cdot n_{\text{illicit}, h}$
   depend on empirical target-class counts — analogous to stateful ML scalers
   kept out of ETL.
3. **One-Way Layer Dependency (doc 02):** `resampling/` reads frozen L5 Parquet
   snapshots (`outputs/etl/load/phase1_transformed_transform_20261127T224625Z`)
   and writes analytical L4 artifacts under
   `outputs/hypothesis_testing/after_resampling/shared/`. Changing `--seed`,
   `--matching-ratio`, or `--max-cluster-size` completes in `< 2 s` over DuckDB
   without re-materializing PostgreSQL or re-exporting ETL snapshots.

## Architecture: Pure Core + DuckDB Shell

```text
strata.py (pure) ──► ACTIVITY_BANDS + Python classifiers + generated DuckDB CASE SQL
      │
      ▼
design.py (pure) ──► SamplingDesign + allocate_cem_quotas() + survey weights (N_h / n_h)
      │
      ▼
draw.py (shell)  ──► DuckDB over TransformedSnapshot ──► MatchedCohort(wallets, manifest, nflow)
      │                                                         │
      ▼                                                         ▼
matched_sampler() ──► plugs into shared/sampling.py      main.py writes after_resampling/shared/
```

- **Single Rule Definition (`strata.py`):** `ACTIVITY_BANDS` (`tx_0_1`, `tx_2_4`,
  `tx_5_19`, `tx_20_99`, `tx_100_plus`) × `has_usdt` (`usdt_tx_count > 0`)
  generates both the Python classifiers and the DuckDB `CASE` SQL expression.
  Including `tx_0_1` preserves the exact **100% `illicit` census (`17,046`
  wallets: `675` zero-tx, `330` single-tx, `16,041` `tx >= 2`)** without silently
  dropping zero/single-event rows, while quarantining `licit`'s `83.2%`
  single-tx dust strictly inside the `tx_0_1` quota (`1,005 / 17,046` instead of
  dominating unstratified means).
- **Portable Deterministic Ordering (`draw.py`):** Uses
  `ORDER BY md5(entity_id || ':' || seed), entity_id` rather than DuckDB's
  internal `hash()`, which is not guaranteed stable across DuckDB versions.
- **Whole-Seed Cluster Integrity & Mega-Cluster Gate:** `suspicious` has `15,617`
  seeds with heavy right skew (`p50 = 59`, `p99 = 1,514`, max = `1,250,229`
  wallets). A single `1.25M` seed violates `MAX_WALLET_SAMPLE_ROWS = 100,000`.
  `SamplingDesign(n_suspicious_seeds=500, max_cluster_size=10_000)` excludes the
  `19` mega-hub seeds (`0.12%` of seeds, `2,148,700` wallets, logged explicitly in
  `nflow.csv` and `sampling_manifest.json`) and draws `500 / 15,598` whole seeds
  (`57,575` wallets on `seed=42`, total matched cohort = `91,667` wallets),
  asserting zero partially sampled seeds (`partial_seeds == 0`).

## Failure Modes & Limits

- **Snapshot Drift Guard:** `matched_sampler(cohort_dir=...)` compares
  `manifest["source_snapshot"]` against `snapshot.snapshot_id` and raises
  `ValueError` on mismatch so full-frame denominators and matched-sample tests
  never mix snapshots.
- **Quota Saturation:** If `matching_ratio * n_illicit_h > N_licit_h` (e.g.
  `tx_100_plus__usdt_true` at `matching_ratio = 2.0`, where `2 * 7,852 = 15,704 > 12,165`),
  `allocate_cem_quotas` caps at `N_licit_h`, sets `quota_capped = True` and
  `weight_licit = 1.0`, and logs the cap in `nflow.csv`.
- **Statistical Learning Boundary:** Phase 2 ML (`statistical_learning/`) must
  never fit scalers or CV splits on a globally pre-matched evaluation file; CV
  folds must partition raw wallets/clusters first to prevent leakage.

## Verification

```bash
.venv/bin/python3 -m unittest src.scripts.hypothesis_testing.resampling.tests.test_resampling
.venv/bin/python3 -m src.scripts.hypothesis_testing.resampling.main
```
