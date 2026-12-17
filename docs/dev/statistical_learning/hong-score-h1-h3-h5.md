# Hong H1/H3/H5 score — decision record and serving contract
<!-- Created: 2026-12-13 | Last updated: 2026-12-16 | Edit count: 7 -->

**Status: provisional decision, implemented and run (2026-12-14).** This is a separate STL arm for
H1/H3/H5. It does **not** modify the H2/H4/H6 `rule_based/` or `ml/` track.

> **Combined serving note (2026-12-16):** the web app's combined Phase-1
> `risk_score` now lives in `statistical_learning/combined/`; see
> [`combined-all-rules-score.md`](combined-all-rules-score.md). The standalone
> Hong score remains valid for H1/H3/H5 explanation and is not overwritten.

**Decision:** build a **standalone** Hong score that uses
- a learned **long-hold** indicator for H1 (opposite S1's `≤15 min`),
- a band-conditioned **lifetime topology proxy** for H3 (not the 1.5 h S3 rule),
- a separate **`d ≤ 2` graph-proximity rule** for H5 (never a model feature),

and export it as `hong_score_config.json` with learned signs, cutoffs, weights,
Platt calibration, and low/medium/high operating tiers. All learned parameters
are fit **inside training folds only** and evaluated cross-fitted.

External narrative/implementation copies:
`/home/KIMHONG/Documents/Socket/Y3T1/Capstone/Lab/STL/Hong_Score_Decision_Log.md`
and `.../Hong_Score_Implementation_Plan.md`.

---

## 1. Why this exists

The H1/H3/H5 hypothesis results are `contradict`/`descriptive` as written:

| Rule | Matched evidence | Consequence |
| --- | --- | --- |
| **H1** | illicit hold **longer** than licit (Cliff's δ = +0.164; avg S1 pass 7.26% vs 18.12%, RD −10.86 pp; weighted RD −20.26 pp) | S1's `avg hold ≤ 15m` and the shipped MIN proxy are the wrong direction/tail |
| **H3** | windowed S3 pass illicit **0.57%** vs licit **1.90%** (RD −1.33 pp); lifetime `out_degree` / `in_degree` / `amount_cv` AUC = 0.643 / 0.688 / 0.644 | the windowed conjunction is sparse and reversed; lifetime degree carries signal but is activity-confounded |
| **H5** | graph `d ≤ 2` holdout RD **+81.17 pp**; `d = 4` RD **−3.92 pp**, licit 99.5% reachable | 1–2 hops is usable; the rule's 4-hop cap is non-specific; hop metadata is leakage for models |

The web-app handoff already carries draft `s1_pass`, `s3_pass`, `s5_score`, and
`risk_score`. Shipping those unchanged would present misleading defaults (MIN
proxy, reversed S3, saturated S5). This decision gives the web app one explicit,
documented Hong artifact instead.

## 2. Evidence used

- H1: `outputs/hypothesis_testing/{before_resampling,after_resampling}/h1/`,
  `outputs/hypothesis_testing/after_resampling/h1/*verdict.md`;
  `src/scripts/hypothesis_testing/h1/{data,main,robustness}.py`.
- H3: `outputs/hypothesis_testing/before_resampling/capped/h3/` and
  `outputs/hypothesis_testing/after_resampling/h3/`;
  `src/scripts/hypothesis_testing/h3/{data,main}.py`; same-window rule.
- H5: `outputs/hypothesis_testing/before_resampling/h5/` graph audit;
  `src/scripts/hypothesis_testing/h5/{data,graph,main}.py`.
- Snapshot: `phase1_transformed_transform_20261127T224625Z`.
- Single-variable AUCs are matched illicit-vs-licit estimates, not population
  priors; every reported score metric is weighted OOF.

## 3. Alternatives considered and rejected

1. **Keep the literal thresholds** (`S1 ≤15m`, `S3 CV<0.05`, `S5 d≤4`). Rejected:
   direction is reversed/sparse/saturated; moving the same cutoff cannot fix sign.
2. **Windowed-only H3.** Rule-faithful, but sparse/reversed (0.57% vs 1.90%) and
   needs a 26M-row batch for coverage. Rejected for the first score; retained as
   the future upgrade path.
3. **Do nothing; leave draft serving fields.** Rejected: the draft fields
   misrepresent our verdicts; at minimum they must be marked deprecated/NULL.
4. **Extend the H2/H4/H6 six-rule score.** Rejected: changes Hok's model, labels,
   CV, and serving contract; the Hong arm must stay isolated.
5. **Chosen:** standalone Hong score; lifetime H3 proxy labeled as such; H1
   long-hold; H5 separate `d ≤ 2`.

## 4. Score definition

For a wallet `A` (activity band `b` from `total_tx_count`, STL bands
`tx_0_1`, `tx_2_4`, `tx_5_19`, `tx_20_plus`):

```
S_h1        = 1[ avg_hold_time_prop >= τ_h1 ]          # learned sign/cutoff; long-hold redesign
S_h3,b      = 1[ in_degree_usdt >= τ_h3,b ]            # primary lifetime proxy
              [+ optional out_degree / amount_cv terms per band, only if lift]
S_h5        = 1[ graph_distance_hops <= 2 ]            # separate rule; NOT in R

R(A)        = β0 + Σ_b a_b·B_b(A) + w1·S_h1 + Σ_b w3,b·S_h3,b
p(A)        = Platt(R(A))
tier(A)     = low | medium | high   from cross-fitted operating points
```

- Ineligible H1 (no defined average hold, e.g. no outflows) → `S_h1 = 0`
  (cannot pass), not `NaN`.
- `in_degree_usdt` is the most stable H3 proxy (band AUC 0.576–0.764);
  `out_degree_usdt` reverses in `tx_0_1` (0.424) and must be band-conditioned or
  omitted; `amount_cv_usdt` is undefined below `tx_5_19`.
- **H3 is a lifetime topology proxy, not S3.** `s3_pass` remains reserved for a
  future windowed batch.

## 5. What is learned, and how

- Candidate cutoffs from **training-fold weighted quantiles**; sign chosen by
  AUC direction; objective weighted PR-AUC / F-β (β = 0.5, 1, 2).
- Weighted logistic weights + intercept; OOF Platt calibration; prior-odds
  correction for the 1:304 population.
- Operating tiers selected **cross-fitted**: choose the cutoff on 4 folds'
  OOF scores, evaluate on the 5th.
- **Incremental-lift gate:** baseline activity-only → +H1 → +H1+H3. H1/H3 are
  retained only if ΔPR-AUC / ΔRecall@1%/5%FPR has a seed-cluster bootstrap 95%
  CI excluding 0. Otherwise drop the component and report the null.
- H5 `d ≤ 2` is fixed by the graph audit and is not refit as a model feature.

## 5.1 Measured result (2026-12-14, snapshot `phase1_transformed_transform_20261127T224625Z`)

Both H1 and H3 passed the learning gate. Capped mode uses seed-cluster bootstrap
CIs (`--n-boot 200`); full mode uses the fold-level positive gate (`--n-boot 0`)
because a 5.2M-row bootstrap is expensive.

| model (OOF, weighted) | capped PR-AUC | full PR-AUC |
| --- | ---: | ---: |
| activity-only baseline | 0.1927 | 0.1918 |
| + H1 long-hold | 0.3368 | 0.3400 |
| H3 lifetime proxy only | 0.3633 | 0.3965 |
| **H1 + H3 (chosen)** | **0.4167** | **0.4378** |

Chosen-model metrics: capped PR-AUC 0.4167, ROC 0.9593, Recall@1%/5%FPR
0.8113/0.9389, Brier 0.0022, ECE 0.0003. Full: PR-AUC 0.4378, ROC 0.9566,
Recall@1%/5%FPR 0.8096/0.9389, Brier 0.0021, ECE 0.0003.

Incremental gates:
- **H1 vs baseline:** ΔPR-AUC `+0.1440` (95% seed-cluster CI `[+0.1089, +0.1958]`) capped; full fold ΔPR-AUC `+0.1426` (5/5 folds positive).
- **H3 over H1:** ΔPR-AUC `+0.0799` `[+0.0415, +0.1224]` capped; full fold `+0.0993` (5/5). ΔRecall@1%FPR is **not** significant (`-0.0012`, CI `[-0.0033, +0.0152]`), so H3 is justified by ranking lift, not recall.
- Full-mode uses `gate_basis = "fold"`; capped uses `gate_basis = "bootstrap"`.

Learned parameters:
- **H1:** `avg_hold >= 9059.9 s` capped / `>= 8513.4 s` full (≈2.4–2.5 h), sign `>=`, weight 1.266/1.274. This is the long-hold redesign, opposite S1's `≤15m`.
- **H3 lifetime proxy** (`in_degree_usdt`, band-conditioned): thresholds `tx_0_1 >= 1` (pooled fallback), `tx_2_4 >= 1`, `tx_5_19 >= 2`, `tx_20_plus >= 3`. Weights capped/full: `-0.005/-0.006`, `0.062/0.057`, `0.188/0.193`, `1.226/1.231`.
- Activity adjustment weights capped/full: `tx_0_1 -1.275/-1.272`, `tx_2_4 -0.432/-0.440`, `tx_5_19 +0.310/+0.318`, `tx_20_plus +1.405/+1.402`.
- Operating points: capped high/medium/low thresholds `0.5393 / 0.5393 / 0.0520`, full `0.5542 / 0.5542 / 0.0537`. High and medium coincide on this snapshot (β=0.5 and β=1 choose the same cut); low is the recall-oriented β=2 tier.
  - Capped: high precision/recall `0.5645 / 0.4254` (alert 0.25%); low `0.3989 / 0.6937` (alert 0.57%).
  - Full: high `0.5844 / 0.4344` (alert 0.24%); low `0.4116 / 0.6989` (alert 0.56%).
- H5 separate `d ≤ 2`: licit reachable 21.83%, suspicious 68.84%, held-out RD +81.17 pp; `d = 4` remains non-specific and is not shipped.

Artifacts:
- `outputs/statistical_learning/hong/capped/2026-12-14_23-22-58_kimhong_hong_score_config.json`
- `outputs/statistical_learning/hong/full/2026-12-14_23-26-53_kimhong_hong_score_config.json`
- `h5_proximity_rule.json`, `cv_metrics.csv`, `thresholds.csv`, `hong_rule_weights.csv`, `operating_points.csv`, `pr_and_calibration.png` in each mode directory.

## 5.2 How to interpret the result

- The literal S1/S3/S5 rules fail, but the variables are informative after
  re-signing: H1 is a **long-hold** signal, H3 is a banded **lifetime topology
  proxy**, and H5 is usable only at **`d ≤ 2`**.
- The Hong score roughly doubles activity-only PR-AUC (**0.19 → 0.42–0.44**);
  H1 and H3 each add positive incremental lift. H3 improves ranking, **not**
  Recall@1%FPR.
- High and medium tiers coincide on this snapshot; low is the recall-oriented
  tier. Report precision/recall and alert volume, not just the cutoff.
- H3 is **not S3** and must not be described as a 1.5 h window rule. H5 is a
  separate rule, never a model feature.
- The full end-to-end narrative (hypothesis → score → limits) is in
  `/home/KIMHONG/Documents/Socket/Y3T1/Capstone/Lab/STL/H1_H3_H5_End_to_End_Interpretation.md`.

## 6. Artifact and serving contract

`outputs/statistical_learning/hong/{capped,full}/<ts>_<user>_hong_score_config.json`:

```json
{
  "schema_version": 1,
  "model_type": "hong_h1_h3_h5_score",
  "status": "provisional",
  "snapshot_id": "phase1_transformed_transform_20261127T224625Z",
  "components": {
    "h1": {
      "kind": "learned_signed_indicator",
      "variable": "avg_hold_time_prop",
      "unit": "seconds",
      "sign": ">=",
      "cutoff": 0.0,
      "weight": 0.0,
      "eligibility": "avg hold defined; else indicator 0",
      "note": "long-hold redesign, not S1; h1_pass_15m MIN proxy deprecated"
    },
    "h3": {
      "kind": "lifetime_topology_proxy",
      "not_s3": true,
      "bands": {},
      "weight": {},
      "caveat": "activity-confounded; band-conditioned; no 1.5h window"
    },
    "h5": {
      "kind": "separate_rule",
      "in_model": false,
      "variable": "graph_distance_hops",
      "cutoff_hops": 2
    }
  },
  "intercept": 0.0,
  "platt_calibration": {"slope": 1.0, "intercept": 0.0},
  "operating_points": {"low": 0.0, "medium": 0.0, "high": 0.0},
  "metrics": {},
  "provenance": {"trained_at": "", "seed": 42, "mode": "capped"}
}
```

Serving fields (new; H2/H4/H6 fields untouched):

| Field | Meaning |
| --- | --- |
| `hong_score` | calibrated probability from the Hong config |
| `hong_tier` | low / medium / high from `operating_points` |
| `hong_h1_long_hold_pass` | `S_h1` |
| `hong_h3_lifetime_proxy` | `S_h3` (proxy, not S3) |
| `h5_proximity_le2` | separate `d ≤ 2` rule |

Deprecations/reconciliation:
- `s1_pass` (MIN proxy) is **not** the Hong H1 signal; mark deprecated or keep
  as a separate display field with its caveat.
- `s3_pass` stays **NULL** until the windowed batch exists; do not fill it with
  the lifetime proxy.
- `s5_score` (`10·2^(1−d)`, `d≤4`) conflicts with the audited `2^(1−d)` / `d≤2`
  result; document the migration and keep the new `h5_proximity_le2`.
- `risk_score` must be defined explicitly (Hong only vs Hok's model vs combined).

### 6.1 Web-app implementation

The WA can implement the Hong score with the same pattern as the H2/H4/H6
`rule_config.json`/`ml_model.json` path: load one JSON, join a few per-wallet
inputs, apply the formula, return the score/tier. Do **not** hardcode the
example values; read them from the artifact.

**Inputs**

| Input | Artifact field | Source | Missing behaviour |
| --- | --- | --- | --- |
| `total_tx_count` | activity band key | `wallet_serving` | derive band (0 -> `tx_0_1`) |
| `avg_hold_time_prop` | `components.h1` | H1 artifact `outputs/eda/additional/full/*_s1_hold_time_wallet.parquet` (batch join) | indicator 0 (cannot pass) |
| `in_degree_usdt` | `components.h3.bands[band]` | `wallet_serving` | indicator 0 |
| `graph_distance_hops` | `components.h5` | H5 BFS batch (`src/scripts/hypothesis_testing/h5/graph.py`) | rule unknown/null |

STL activity bands (do not use the HT `tx_20_99`/`tx_100_plus` split here):
`tx_0_1` (<=1), `tx_2_4` (2–4), `tx_5_19` (5–19), `tx_20_plus` (>=20).

**Algorithm**

```text
band = derive_band(total_tx_count)

S_h1 = 1 if avg_hold_time_prop finite and satisfies h1.sign/h1.cutoff else 0
S_h3 = 1 if in_degree_usdt satisfies h3.bands[band].sign/cutoff else 0

logit = intercept
      + activity_weights[band]
      + h1.weight * S_h1
      + h3.bands[band].weight * S_h3

p = sigmoid(platt.slope * logit_inverse(p_raw) + platt.intercept)
tier = high  if p >= operating_points.high.threshold
       medium if p >= operating_points.medium.threshold
       low    if p >= operating_points.low.threshold
       none   otherwise

h5_le2 = 1 if graph_distance_hops <= 2 else 0   # separate rule; not in p
```

Reference implementation: `predict_hong_score(features, config)` and
`predict_hong_tier(prob, config)` in
`src/scripts/statistical_learning/hong/main.py`. The WA may port the arithmetic
or call the helper in a batch job.

**Worked example** (latest `full` artifact; values must be read from JSON):

`total_tx_count=150`, `avg_hold_time_prop=10000`, `in_degree_usdt=3`

- band `tx_20_plus`; H1 cutoff `>=8513.4` -> `S_h1=1`; H3 cutoff `>=3` -> `S_h3=1`.
- `logit = -5.0682 + 1.4017 + 1.2740 + 1.2315 = -1.161`.
- Platt -> `p=0.556`; high threshold `0.5542` -> **tier = high**.
- If `graph_distance_hops <= 2`, set `h5_proximity_le2=1`; otherwise 0.

**Batch vs runtime**

- **Recommended:** precompute `avg_hold_time_prop` (H1 artifact join; without it H1 is always 0 and the score is incomplete) and
  `graph_distance_hops` (H5 BFS), then compute `hong_score`, `hong_tier`,
  `hong_h1_long_hold_pass`, `hong_h3_lifetime_proxy`, `h5_proximity_le2` in the
  `wallet_serving` build job. `in_degree_usdt` and `total_tx_count` already exist.
- Runtime arithmetic from the stored row + JSON is also valid; H1 and H5 still
  require their batch inputs. Do not run a window scan or graph BFS per request.

**Validation and versioning**

- Load `hong_score_config.json` from the latest
  `outputs/statistical_learning/hong/full/<ts>_<user>_hong_score_config.json`
  and assert its `snapshot_id` matches `wallet_serving.snapshot_id`.
- Recompute the worked example (or a stored test vector) with
  `predict_hong_score`; parity tolerance `1e-12`.
- Rebuild `hong_score`/tier whenever the artifact changes; never mix rules from
  different snapshots.

## 7. Implementation plan (implemented)

Implemented under `src/scripts/statistical_learning/hong/`; measured outputs above. The code reuses custom GLM/Platt/preprocessing without changing the H2/H4/H6 track.

Code is isolated under `src/scripts/statistical_learning/hong/`; no edits to
shared defaults, `rule_based/model.py`, or `ml/` behavior.

| Phase | Work | Files / outputs |
| --- | --- | --- |
| A | Scaffold + loaders | `hong/{__init__,data}.py`, `tests/test_hong.py` |
| B | Signed/banded indicators | `hong/rules.py` |
| C | Cutoff/sign/weight/Platt/tier learner | `hong/score.py` |
| D | CLI + exports | `hong/main.py`, `hong/README.md`, `outputs/statistical_learning/hong/{capped,full}/` |
| E | Validation + serving docs | this doc, `handoff-webapp-team.md`, `README.md`, AGENTS |

Commands:
```bash
python -m src.scripts.statistical_learning.hong.main --mode capped --overwrite
python -m src.scripts.statistical_learning.hong.main --mode full --overwrite
python -m unittest src.scripts.statistical_learning.hong.tests.test_hong
```

No new third-party dependencies: reuse the existing custom preprocessor,
weighted logistic, Platt calibrator, CV splitter, and metrics.

## 8. Verification and reversal criteria

- Tests: loader/missingness/n-flow; sign/cutoff determinism; no full-frame
  leakage; predictor parity with training; tier monotonicity; H1 ineligible = 0;
  H3 band behavior.
- H2/H4/H6 regression: `rule_config.json` and `ml_model.json` must hash
  identically before/after a Hong run.
- H1/H3 incremental lift: drop a component when its bootstrap CI includes 0.
- Upgrade: if a windowed H3 batch is produced and passes the incremental gate,
  replace the lifetime proxy and populate `s3_pass`; do not keep two definitions.
- The combined Phase-1 serving score is implemented separately in
  `statistical_learning/combined/` (H1/H3 + H2/H4/H6 indicators; H5 separate).
  Existing Hong and H2/H4/H6 artifacts remain unchanged; see
  [`combined-all-rules-score.md`](combined-all-rules-score.md).
