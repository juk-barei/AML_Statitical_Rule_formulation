# Hong H1/H3/H5 score — decision record and serving contract
<!-- Created: 2026-12-13 | Edit count: 1 -->

**Status: provisional decision (2026-12-13).** This is a separate STL arm for
H1/H3/H5. It does **not** modify the H2/H4/H6 `rule_based/` or `ml/` track.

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

R(A)        = β0 + w1·S_h1 + Σ_b w3,b·S_h3,b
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

## 7. Implementation plan (summary)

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
- If the web app needs one combined score later, concatenate the Hong and
  H2/H4/H6 component vectors; do not refit or overwrite either artifact.
