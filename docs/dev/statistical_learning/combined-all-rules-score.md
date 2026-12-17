# Combined Phase-1 all-rule score — H1/H3/H2/H4/H6 + separate H5

<!-- Created: 2026-12-16 | Last updated: 2026-12-17 | Edit count: 2 -->
<!-- Repo: AML_Statitical_Rule_formulation | Snapshot: phase1_transformed_transform_20261127T224625Z -->

**Status:** implemented and validated on the frozen snapshot; provisional. Web-app
integration is pending.

**Scope:** one self-contained **Phase-1 rule-based** score for the web app:

- H1 long-hold (learned sign/cutoff; not S1).
- H3 band-conditioned lifetime topology proxy (not S3).
- H2 burst + short-lifetime indicators (fixed Hok rule thresholds).
- H4 gas-overlap hurdle indicator.
- H6 band-conditioned CV indicator (fixed thresholds).
- H5 stays a **separate** `d <= 2` rule; never a model feature.

Hok's Phase-2 ML model (`ml_model.json`, GLM/GBDT) is **not** included in this
score. Existing `hong/`, `rule_based/`, and `ml/` code and artifacts are untouched.

---

## 1. Why this score exists

The web-app exporter `src/scripts/etl/load/export_webapp.py` implements this formula in DuckDB: `risk_score = p(w) = Platt(R(w)) ∈ [0,1]`, `risk_tier` from the cross-fitted operating points, and the component/H1/H3 flags; H5 remains a separate `h5_proximity_le2` flag. The old `R(A)=min(10, Σw_iS_i)` draft is historical and is not the serving formula.

The single-arm artifacts are separate:

- Hong `hong_score_config.json` = H1 + H3 (+ activity bands); H5 separate.
- Hok `rule_config.json` = H2 + H4 + H6 only.
- Hok `ml_model.json` = Phase-2 GLM/GBDT benchmark.

The web app needs **one combined Phase-1 score** and one formula to implement.
This artifact adds the H2/H4/H6 rule indicators to the Hong design and learns
one intercept, one set of weights, one Platt calibration, and one set of tiers.

---

## 2. Formula

```text
R_all(A) = β0
           + Σ_b a_b·B_b(A)
           + w1·S_h1(A)
           + Σ_b w3,b·S_h3,b(A)
           + w2b·S_h2_burst(A)
           + w2lt·S_h2_short_lifetime(A)
           + w4·S_h4_gas_overlap(A)
           + w6·S_h6_band_cv(A)

p_all(A)    = Platt_all(R_all(A))
tier_all(A) = low | medium | high | none

S_h5(A)     = 1[graph_distance_hops <= 2]   # separate rule; NOT in R_all
```

### Component definitions

| Component | Definition | Source |
| --- | --- | --- |
| `B_b` | STL activity band one-hot: `tx_0_1`, `tx_2_4`, `tx_5_19`, `tx_20_plus` | derived from `total_tx_count` |
| `S_h1` | `1[avg_hold_time_prop >= τ_h1]` (learned long-hold; not S1) | Hong H1 |
| `S_h3,b` | `1[in_degree_usdt >= τ_h3,b]` inside band `b` (lifetime proxy; not S3) | Hong H3 |
| `S_h2_burst` | `1[burst_ratio_usdt >= 0.5]` | Hok H2 |
| `S_h2_short_lifetime` | `1[band in {tx_5_19, tx_20_plus} and log1p_tx_lifetime_days <= 1.5]` | Hok H2 |
| `S_h4_gas_overlap` | `1[jaccard_index > 0.0]` | Hok H4 |
| `S_h6_band_cv` | `1[finite log1p_cv_delta_t_all and ((band in {tx_2_4, tx_5_19} and CV >= 1.0) or (band == tx_20_plus and CV <= 0.8))]` | Hok H6 |
| `S_h5` | `1[graph_distance_hops <= 2]`; separate rule, never in `R_all` | Hong H5 |

Missing/ineligible behavior:

- H1: missing/undefined average hold → `S_h1 = 0` (“cannot pass”), not fabricated.
- H2 short lifetime: missing lifetime never passes.
- H4: missing Jaccard defaults to `0.0` → never passes.
- H6: missing/NULL CV never triggers.
- H5: missing graph distance returns `None` (`h5_proximity_le2` unknown); not a
  model feature.

---

## 3. Learned parameters (this snapshot)

H1/H3 cutoffs are learned inside training folds; H2/H4/H6 use the fixed thresholds
from Hok's `rule_config.json`; all weights, intercept, Platt calibration, and tiers
are learned inside training folds.

| Parameter | Capped | Full |
| --- | ---: | ---: |
| H1 cutoff (`>=`) | `9,059.9 s` (≈2.5 h) | `8,513.4 s` (≈2.4 h) |
| H1 weight | 1.2499 | 1.2585 |
| H3 weights (`tx_0_1 / tx_2_4 / tx_5_19 / tx_20_plus`) | `−0.0031 / 0.0648 / 0.1790 / 1.2173` | `−0.0039 / 0.0601 / 0.1856 / 1.2243` |
| Activity weights (`tx_0_1 / tx_2_4 / tx_5_19 / tx_20_plus`) | `−1.2439 / −0.4161 / 0.2844 / 1.3759` | `−1.2410 / −0.4235 / 0.2929 / 1.3718` |
| H2 burst weight | 0.2321 | 0.2390 |
| H2 short-lifetime weight | 0.1794 | 0.1738 |
| H4 gas-overlap weight | 0.3385 | 0.3544 |
| H6 banded-CV weight | 0.3055 | 0.3046 |

All six component weights are positive in both modes; no component was dropped.

Config modules:

- `activity_bands` / `activity_weights`
- `components.h1`, `components.h3`, `components.h2_burst`,
  `components.h2_short_lifetime`, `components.h4_gas_overlap`,
  `components.h6_band_cv`, `components.h5`
- `intercept`, `platt_calibration`, `operating_points`, `metrics`,
  `metrics_by_model`, `fold_deltas`, `provenance`

`components.h3.kind = "lifetime_topology_proxy"` and `not_s3: true`;
`components.h5.in_model: false`.

---

## 4. Implementation layout

```text
src/scripts/statistical_learning/combined/
├── __init__.py
├── data.py          # snapshot + H1 artifact join; combined feature columns
├── rules.py         # H1/H3/H2/H4/H6 indicator design; fixed Hok thresholds
├── score.py         # fitting/calibration helpers
├── main.py          # CLI, exports, predict_combined_score/tier, predict_h5_proximity
├── README.md
└── tests/
    └── test_combined.py
```

Predictor entry points:

```python
from src.scripts.statistical_learning.combined.main import (
    predict_combined_score,
    predict_combined_tier,
    predict_h5_proximity,
)

p_comb = predict_combined_score(wallet_row, combined_cfg)
tier = predict_combined_tier(p_comb, combined_cfg)
h5_le2 = predict_h5_proximity(wallet_row, combined_cfg)
```

### Run

```bash
python -m src.scripts.statistical_learning.combined.main --mode capped --overwrite
python -m src.scripts.statistical_learning.combined.main --mode full --overwrite
python -m unittest src.scripts.statistical_learning.combined.tests.test_combined
```

### Outputs

`outputs/statistical_learning/combined/{capped,full}/`:

- latest `*_combined_score_config.json`
- latest `*_manifest.json`
- latest `*_pr_and_calibration.png`
- `<user>_cv_metrics.csv`
- `<user>_thresholds.csv`
- `<user>_rule_weights.csv`
- `<user>_operating_points.csv`

Latest full config:
`outputs/statistical_learning/combined/full/2026-12-16_12-46-14_kimhong_combined_score_config.json`.

---

## 5. Validation results

Weighted OOF evaluation on the frozen snapshot, seed-grouped 2D-stratified CV:

| Model | Capped PR-AUC | Full PR-AUC | Capped ROC | Full ROC | Capped Recall@1% FPR | Full Recall@1% FPR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Activity-only baseline | 0.1927 | 0.1918 | 0.9556 | 0.9554 | 0.7416 | 0.7416 |
| Hong H1+H3 only | 0.4167 | 0.4385 | 0.9593 | 0.9566 | 0.8113 | 0.8105 |
| Hok rule-only (H2/H4/H6) | 0.0582 | 0.0593 | 0.7042 | 0.7038 | 0.3894 | 0.4017 |
| **Combined all-rule** | **0.4338** | **0.4574** | **0.9601** | **0.9568** | **0.8146** | **0.8156** |

Recall@5% FPR is **0.9389** for both capped and full combined models.

Fold-level deltas for combined vs Hong:

| Mode | ΔPR-AUC mean | ΔPR-AUC SD | Positive folds | ΔRecall@1% mean | Positive folds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Capped | **+0.0208** | 0.0097 | **5/5** | +0.0165 | 5/5 |
| Full | **+0.0236** | 0.0025 | **5/5** | +0.0067 | 5/5 |

H2/H4/H6 add a small but consistent ranking gain over H1/H3. Hok rule-only
is weak as a standalone score (it has no activity-band terms); that is why the
combined model includes the activity-band adjustment.

### Operating tiers

| Tier | Capped threshold | Full threshold | Capped P / R | Full P / R | Capped alert rate | Full alert rate |
| --- | ---: | ---: | --- | --- | ---: | ---: |
| high | 0.3011 | 0.3227 | 0.5645 / 0.5357 | 0.5843 / 0.5421 | 0.31% | 0.30% |
| medium | 0.1732 | 0.2196 | 0.5112 / 0.5974 | 0.5635 / 0.5667 | 0.38% | 0.33% |
| low | 0.0594 | 0.0589 | 0.3969 / 0.7121 | 0.4070 / 0.7168 | 0.59% | 0.58% |

Unlike the Hong-only score, high and medium are distinct on this snapshot.

---

## 6. Web-app serving contract

Use the **combined** config as the single Phase-1 score source. The full recipe
and schema are in [`handoff-webapp-team.md`](../etl/load/handoff-webapp-team.md).

### Fields

- `risk_score` = combined calibrated probability (`predict_combined_score`)
- `risk_tier` = `low | medium | high | none` (`predict_combined_tier`)
- explainability fields:
  - `hong_score`, `hong_tier`
  - `hong_h1_long_hold_pass`
  - `hong_h3_lifetime_proxy`
  - `h5_proximity_le2`
  - H2/H4/H6 component flags as useful for the UI

### Required inputs

| Input | Source |
| --- | --- |
| `total_tx_count` | `wallet_serving` / `wallet_features`; used to derive activity band |
| `avg_hold_time_prop` | H1 hold-time artifact batch join |
| `in_degree_usdt` | `wallet_serving` / `wallet_features` |
| `burst_ratio_usdt` | `wallet_serving` / `wallet_features` |
| `log1p_tx_lifetime_days` | `wallet_serving` / `wallet_features` |
| `jaccard_index` | `wallet_serving` / `wallet_features` |
| `log1p_cv_delta_t_all` | `wallet_serving` / `wallet_features` |
| `graph_distance_hops` | H5 BFS batch; only for separate H5 rule |

### Algorithm / pseudocode

```text
band = derive_band(total_tx_count)
logit = intercept + activity_weights[band]

if H1 enabled and finite(avg_hold_time_prop) and H1 condition:
    logit += H1.weight
if H3 enabled and finite(in_degree_usdt) and band H3 condition:
    logit += H3.bands[band].weight
if H2 burst condition:
    logit += H2_burst.weight
if H2 short-lifetime condition:
    logit += H2_short_lifetime.weight
if H4 gas condition:
    logit += H4.weight
if H6 finite-CV band condition:
    logit += H6.weight

p_all = Platt(expit(logit))
tier = tier_from_operating_points(p_all)
h5_le2 = False if no finite graph_distance_hops else (graph_distance_hops <= 2)
```

Do not hardcode example values; read thresholds, weights, intercept, Platt
parameters, and tiers from the exported config.

### Acceptance test vector (full config)

Input:

```json
{
  "total_tx_count": 150,
  "avg_hold_time_prop": 10000,
  "in_degree_usdt": 3,
  "burst_ratio_usdt": 0.8,
  "log1p_tx_lifetime_days": 1.0,
  "jaccard_index": 0.2,
  "log1p_cv_delta_t_all": 0.5,
  "graph_distance_hops": 2
}
```

Expected with the latest full config:
- `predict_combined_score ≈ 0.8348`
- `predict_combined_tier = "high"`
- `predict_h5_proximity = True`

Empty/missing vector: `total_tx_count=0` and all rule inputs missing →
`predict_combined_score ≈ 0.0006267`, tier `"none"`, H5 `None`.

Also assert `snapshot_id` in the config matches `wallet_serving.snapshot_id`.

### Batch build before `wallet_serving` swap

1. Join `avg_hold_time_prop` from the H1 artifact on `wallet_address`.
2. Keep `total_tx_count`, `in_degree_usdt`, `burst_ratio_usdt`,
   `log1p_tx_lifetime_days`, `jaccard_index`, `log1p_cv_delta_t_all` from
   `wallet_features`/`wallet_serving`.
3. Attach `graph_distance_hops` from the H5 BFS batch, or leave NULL.
4. Load the latest `combined_score_config.json`; compute `risk_score`, `risk_tier`,
   and component flags per row with `predict_combined_score` /
   `predict_combined_tier` / `predict_h5_proximity`.
5. Store fields in `wallet_serving`; runtime arithmetic from the row + JSON is
   also valid, but do not run H1/H5 batch jobs or window scans per request.

---

## 7. Limits and what not to claim

- **Snapshot-bound:** thresholds, weights, Platt calibration, and tiers are for
  `phase1_transformed_transform_20261127T224625Z`; rebuild on a new snapshot.
- **Not ML:** this is the Phase-1 interpretable rule score; Hok's Phase-2 GLM/GBDT
  remains a separate benchmark and is not included.
- **H3 is not S3:** H3 is a band-conditioned lifetime topology proxy; `s3_pass`
  remains reserved for a future 1.5 h window batch.
- **H5 is separate:** only `d <= 2` is shipped; it is never a model feature and a
  missing graph distance is unknown, not zero.
- **H1 coverage:** only wallets with a valid `avg_hold_time_prop` can pass H1;
  ineligible wallets are not “safe.”
- **Not causal:** this is a calibrated triage ranking, not proof of illicit
  behavior.
- **Existing artifacts preserved:** `rule_based/`, `ml/`, and `hong/` artifacts
  are not modified by this build.

---

## 8. Verification summary

- Unit tests: `python -m unittest src.scripts.statistical_learning.combined.tests.test_combined`
  → 5 tests pass.
- Capped/full builds run; latest artifacts are under
  `outputs/statistical_learning/combined/{capped,full}/`.
- Existing Hong/Hok artifacts remain unchanged (no edits to their code or output
  files).
- Web-app handoff updated with the combined contract and test vector.
- CLI options print resolved values; `--quiet` suppresses progress.
