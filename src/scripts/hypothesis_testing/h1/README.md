# `hypothesis_testing/h1` — S1 Pass-Through Speed via the hold-time artifact
<!-- Created: 2026-12-10 | Edit count: 1 -->

Runs Lecture-05 Steps 4–8 for `H1` (`S1: average holding time < 15 min AND
out/in USDT volume ratio ≥ 0.95`) directly from the frozen snapshot **without**
an ETL change, re-export, or transaction recomputation.

## Data path (artifact join)

`S1`'s average holding time is a derived feature, currently stored only in the
EDA wallet-level artifact (`*_s1_hold_time_wallet.parquet`). `data.py`:

1. reads eligible `wallet_features` from the snapshot (`usdt_in_volume > 0 AND
   usdt_out_volume > 0`);
2. registers the artifact parquet in DuckDB and joins it on `wallet_address`;
3. **asserts the artifact manifest `snapshot_id` equals the snapshot id** (so
   full-frame and artifact counts never mix); and
4. derives `log_hold = log1p(avg_hold_time_prop)`, `s1_pass_avg`
   (`avg ≤ 900 AND ratio ≥ 0.95`), and `s1_pass_min` (MIN proxy `h1_pass_15m = 1
   AND ratio ≥ 0.95`).

It is the "B" path: fast, no shared-snapshot mutation. The trade-off is that
another teammate needs the artifact (or regenerates it) to reproduce H1; the
future "A" path promotes the columns into `wallet_features` (see
`docs/dev/etl/transform/features/`).

## Steps

- **Step 4:** Shapiro/Anderson–Darling + Levene/Brown–Forsythe, Q–Q diagnostics,
  and a seed-cluster ICC of `log_hold` on `suspicious` (one-way random effects on
  the joined frame).
- **Step 5:** Welch ANOVA (illicit vs licit, primary), Kruskal–Wallis sensitivity,
  3-arm nested caveat, seed-cluster bootstrap (illicit − suspicious).
- **Step 6:** Games–Howell + Dunn, Holm-adjusted.
- **Step 7:** η²/ω², Cliff's δ + bootstrap CI, Welch d; two-proportion contrasts
  (Wilson CI, Newcombe RD, z/Fisher) for **both** binaries:
  `s1_pass_avg` (denominator = matched) and `s1_pass_min` (denominator =
  eligible).
- **Step 8:** `verdict.md`.

## Run

```bash
# default: latest snapshot + newest local artifact -> before_resampling/h1/
python -m src.scripts.hypothesis_testing.h1.main

# explicit
python -m src.scripts.hypothesis_testing.h1.main \
  --snapshot-dir outputs/etl/load/phase1_transformed_transform_20261127T224625Z \
  --artifact-path outputs/eda/additional/full/2026-12-09_22-43-50_kimhong_s1_hold_time_wallet.parquet \
  --n-boot 1000
```

## Outputs

`outputs/hypothesis_testing/before_resampling/h1/`:
`seed_dependence.csv`, `omnibus.csv`, `posthoc.csv`, `effects.csv`,
`proportions.csv`, `assumptions_log1p_avg_hold_time_prop.{png,csv}`,
`manifest.json`, `verdict.md`.

## Expected result (snapshot 20261127)

`verdict = contradict`: illicit wallets have **longer** average hold than licit
(Cliff's δ ≈ +0.27, Welch d ≈ +0.51). Faithful-avg S1 pass: illicit ≈ 7.3% vs
licit ≈ 26.5% (opposite the premise). The shipped MIN proxy flips direction
(illicit 56.9% vs licit 47.5%) because it measures "ever flipped once", not
typical holding time. Suspicious ICC ≈ 0.10 → cluster bootstrap, not iid.

## Limits

- Descriptive/inferential only where noted; cohorts are differently selected.
- **Not yet implemented:** `matched`/`after_resampling` H1 (resampling + artifact
  join), and the ETL promotion (`wallet_features`) path.
- The `--n-boot` bootstrap is capped internally for Cliff's δ; see
  `shared/effects.py`.

## Tests

```bash
python -m unittest src.scripts.hypothesis_testing.h1.tests.test_h1
```
