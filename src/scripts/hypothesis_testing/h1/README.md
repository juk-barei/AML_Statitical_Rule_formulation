# `hypothesis_testing/h1` — S1 Pass-Through Speed via the hold-time artifact
<!-- Created: 2026-12-10 | Edit count: 2 -->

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

### Robustness (matched path)

`robustness.py` adds three sensitivities on the matched frame: a
**post-stratified weighted** contrast (`sampling_weight`; illicit census, licit
reweighted to the eligible population, suspicious cluster weight) with a
stratified bootstrap CI/p; an **activity-band stratified** contrast plus a
Mantel–Haenszel pooled RD/OR; and a **threshold curve** for average vs MIN hold
at 3m/15m/1h/1d. The weighted MIN uses the shipped `h1_pass_15m` proxy; the
threshold curve uses the artifact's `min_hold_time_prop` (labeled in the CSV).

## Run

```bash
# before_resampling: full eligible frame -> before_resampling/h1/
python -m src.scripts.hypothesis_testing.h1.main

# after_resampling: tripartite matched cohort -> after_resampling/h1/
# (build the matched cohort once if missing)
python -m src.scripts.hypothesis_testing.resampling.main
python -m src.scripts.hypothesis_testing.h1.main --matched   # add --overwrite on reruns

# explicit artifact
python -m src.scripts.hypothesis_testing.h1.main \
  --artifact-path outputs/eda/additional/full/2026-12-09_22-43-50_kimhong_s1_hold_time_wallet.parquet
```

## Outputs

`outputs/hypothesis_testing/before_resampling/h1/`:
`seed_dependence.csv`, `omnibus.csv`, `posthoc.csv`, `effects.csv`,
`proportions.csv`, `assumptions_log1p_avg_hold_time_prop.{png,csv}`,
`manifest.json`, `verdict.md`.

`after_resampling/h1/` adds `weighted_contrast.csv`,
`stratified_contrast.csv`, `threshold_sensitivity.csv` when robustness is on
(`--no-robustness` disables it; `--overwrite` flags prior rows instead of
appending duplicates).

## Expected result (snapshot 20261127)

`verdict = contradict`: illicit wallets have **longer** average hold than licit
(Cliff's δ ≈ +0.27, Welch d ≈ +0.51). Faithful-avg S1 pass: illicit ≈ 7.3% vs
licit ≈ 26.5% (opposite the premise). The shipped MIN proxy flips direction
(illicit 56.9% vs licit 47.5%) because it measures "ever flipped once", not
typical holding time. Suspicious ICC ≈ 0.10 → cluster bootstrap, not iid.

**Matched (`after_resampling`):** the direction holds but is smaller (Cliff's
δ ≈ +0.16), and the MIN proxy **no longer flips** — on the activity-matched
cohort licit passes more under both the faithful average (illicit 7.3% vs licit
18.1%) and the MIN proxy (illicit 56.9% vs licit 73.0%). This isolates the
full-frame MIN flip as an activity/`has_usdt` selection artifact.

**Robustness (`--matched`):** population-weighting keeps the contradiction
(mean log-hold diff ≈ +1.93, hold ratio ≈ 6.9x; S1-avg RD ≈ −20.3pp), while the
weighted shipped-MIN RD is ≈ +3.0pp (CI includes 0) — i.e. the MIN advantage for
licit is composition-dependent. Activity stratification is negative in 3/4 bands
but **reverses in `tx_2_4`** (+11.9pp); report that exception, not just the
pooled MH RD (≈ −13.2pp). The threshold curve shows licit passing more at every
average-hold threshold.

## Limits

- Cohorts are differently selected; unmatched vs matched are reported separately.
- The ETL promotion (`wallet_features`) path is not implemented; H1 still needs
  the local artifact.
- Weighted inference is a stratified bootstrap (not a parametric survey design);
  treat its p-values as design-aware sensitivity, not a designed SE.
- The `--n-boot` bootstrap is capped internally for Cliff's δ; see
  `shared/effects.py`.

## Tests

```bash
python -m unittest src.scripts.hypothesis_testing.h1.tests.test_h1 \
  src.scripts.hypothesis_testing.h1.tests.test_h1_robustness
```
