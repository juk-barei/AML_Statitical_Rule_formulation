# `statistical_learning/hong/` — H1/H3/H5 score (provisional)

<!-- Created: 2026-12-13 | Edit count: 5 -->

Standalone Hong score for H1/H3/H5. It is **isolated** from the H2/H4/H6
`rule_based/` and `ml/` track: those artifacts and behavior are not changed.

Decision and serving contract:
[`docs/dev/statistical_learning/hong-score-h1-h3-h5.md`](../../../../docs/dev/statistical_learning/hong-score-h1-h3-h5.md).
Capstone narrative: `.../Capstone/Lab/STL/Hong_Score_Decision_Log.md`.
End-to-end interpretation: `.../Capstone/Lab/STL/H1_H3_H5_End_to_End_Interpretation.md`.
Web-app recipe: `docs/dev/statistical_learning/hong-score-h1-h3-h5.md` §6.1 and
`docs/dev/etl/load/handoff-webapp-team.md` §6.2.

## Score

For activity band `b`:

```
S_h1      = 1[ avg_hold_time_prop >= τ_h1 ]      # learned sign/cutoff; long-hold redesign
S_h3,b    = 1[ in_degree_usdt >= τ_h3,b ]        # band-conditioned lifetime topology proxy
R(A)      = β0 + Σ_b a_b·B_b(A) + w1·S_h1 + Σ_b w3,b·S_h3,b
p(A)      = Platt(R(A))
tier(A)   = high | medium | low | none
```

- **H1** is not S1 validation. The matched data put illicit on the **long-hold**
  side; `h1_pass_15m` (MIN proxy) is not used.
- **H3** is a **lifetime topology proxy**, band-conditioned, not the 1.5 h S3
  rule. `out_degree`/`amount_cv` are intentionally not in the first version;
  `s3_pass` remains reserved for a future window batch.
- **H5** is exported separately as `h5_proximity_le2` (`d ≤ 2`); it is never a
  model feature (hop/seed metadata is leakage).
- Activity-band one-hot columns are always included, so a rule is not rewarded
  for raw activity.

## Learning / validation

- `StratifiedGroupKFold` grouped by `COALESCE(primary_seed_address, wallet_address)`,
  stratified by `y × activity_band × has_usdt`.
- Signs/cutoffs are selected **inside each training fold** by weighted F1;
  signed weights are weighted logistic; Platt is out-of-fold.
- Operating tiers are **cross-fitted** (threshold chosen on other folds,
  evaluated on the held-out fold); low/medium/high come from β = 2/1/0.5.
- Incremental gate: `activity-only → +H1 → +H1+H3` (and H3-only). A component is
  kept only if ΔPR-AUC has a seed-cluster bootstrap CI above 0 (capped), or a
  fold-level positive gate when `--n-boot 0` (full).
- If nothing lifts, the config is still exported with `status = no_rule_lift`
  and an activity-only baseline score.

## Measured result (snapshot `phase1_transformed_transform_20261127T224625Z`, 2026-12-14)

Both components passed the gate. Capped uses seed-cluster bootstrap CIs; full
uses the fold-level gate (`--n-boot 0`).

| model (OOF, weighted) | capped PR-AUC | full PR-AUC |
| --- | ---: | ---: |
| activity-only baseline | 0.1927 | 0.1918 |
| + H1 long-hold | 0.3368 | 0.3400 |
| H3 lifetime proxy only | 0.3633 | 0.3965 |
| **H1 + H3 (chosen)** | **0.4167** | **0.4378** |

- H1: `avg_hold ≥ 9059.9 s` capped / `≥ 8513.4 s` full (≈2.4–2.5 h), weight
  1.266/1.274 — long-hold, opposite S1.
- H3 proxy: `in_degree_usdt` band cutoffs `tx_0_1 ≥1` (pooled), `tx_2_4 ≥1`,
  `tx_5_19 ≥2`, `tx_20_plus ≥3`; weight concentrated in `tx_20_plus` (1.23) and
  `tx_5_19` (0.19), near zero in low bands.
- H1 vs baseline ΔPR-AUC +0.1440 [+0.1089, +0.1958]; H3 over H1 +0.0799
  [+0.0415, +0.1224] (capped). Full fold deltas +0.1426 / +0.0993 (5/5).
- H3 does **not** improve Recall@1%FPR; it is kept for PR ranking lift.
- Operating tiers capped high/medium/low: 0.5393 / 0.5393 / 0.0520 (high and
  medium coincide); alert rate 0.25% / 0.57%. Full: 0.5542 / 0.5542 / 0.0537.
- H5 is separate: `d ≤ 2` (licit 21.83%, suspicious 68.84% reachable; held-out
  RD +81.17 pp); 4-hop is not shipped.

Artifacts: `outputs/statistical_learning/hong/{capped,full}/` (latest
`*_hong_score_config.json`, `*_h5_proximity_rule.json`, metrics/thresholds/
operating CSVs, PR/calibration PNG, manifest).

## Run

```bash
python -m src.scripts.statistical_learning.hong.main --mode capped --overwrite
python -m src.scripts.statistical_learning.hong.main --mode full --overwrite
# full-mode bootstrap can be expensive: use --n-boot 0 for fold-level gates
python -m src.scripts.statistical_learning.hong.main --mode full --n-boot 0 --overwrite
```

Outputs: `outputs/statistical_learning/hong/{capped,full}/`

- `hong_score_config.json` — signs, cutoffs, activity weights, H1/H3 weights,
  intercept, Platt, operating points, metrics, provenance.
- `h5_proximity_rule.json` — separate `d ≤ 2` rule + graph-audit evidence.
- `cv_metrics.csv`, `thresholds.csv`, `hong_rule_weights.csv`,
  `operating_points.csv`, `pr_and_calibration.png`, `manifest.json`.

## Predict

```python
from src.scripts.statistical_learning.hong import predict_hong_score, predict_hong_tier

p = predict_hong_score(features, config)
tier = predict_hong_tier(p, config)
```

`features` expects `total_tx_count` (or `activity_band`), `avg_hold_time_prop`,
and `in_degree_usdt`. Missing/ineligible H1 values never pass; missing H3 values
never pass. `NULL` means "insufficient transactions", never safe.

## Limits

- H1 average-hold coverage is ~300k eligible wallets; ineligible → indicator 0
  (cannot pass), not a model feature.
- H3 lifetime degree is activity-confounded (Spearman ρ ≈ +0.59) and banded;
  `in_degree` is used first. `out_degree`/`amount_cv` are deferred.
- H5 4-hop distance is non-specific (licit ≈99.5% reachable); only `d ≤ 2` is
  exported, separately.
- No window computation at inference; no ETL/mirror writes.

## Tests

```bash
python -m unittest src.scripts.statistical_learning.hong.tests.test_hong
```
