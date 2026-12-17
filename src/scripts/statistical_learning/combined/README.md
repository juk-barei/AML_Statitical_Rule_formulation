# `statistical_learning/combined/` — Phase-1 all-rule score (provisional)

Standalone **Phase-1 combined rule score** for the web app:

- **H1:** learned long-hold indicator (not S1).
- **H3:** banded lifetime topology proxy (not S3).
- **H2:** burst + short-lifetime indicators (fixed Hok thresholds).
- **H4:** gas-overlap hurdle indicator.
- **H6:** band-conditioned CV indicator.
- **H5:** separate `d <= 2` rule; never a model feature.

The Phase-2 ML track (`ml_model.json`, GLM/GBDT) is intentionally **not** part of this
score. Existing `hong/`, `rule_based/`, and `ml/` code and artifacts are unchanged.

## Formula

```text
R_all(A) = β0 + Σ_b a_b·B_b(A)
           + w1·S_h1
           + Σ_b w3,b·S_h3,b
           + w2b·S_h2_burst
           + w2lt·S_h2_short_lifetime
           + w4·S_h4_gas_overlap
           + w6·S_h6_band_cv

p_all(A)    = Platt_all(R_all(A))
tier_all(A) = low | medium | high
S_h5(A)     = 1[graph_distance_hops <= 2]
```

## Files

- `data.py` — snapshot + H1 artifact loader.
- `rules.py` — H1/H3/H2/H4/H6 indicator design and fixed-threshold Hok scorer.
- `score.py` — fitting/calibration helpers.
- `main.py` — CLI, exports, `predict_combined_score`, `predict_combined_tier`,
  `predict_h5_proximity`.
- `tests/test_combined.py` — unit tests.

## Run

```bash
python -m src.scripts.statistical_learning.combined.main --mode capped --overwrite
python -m src.scripts.statistical_learning.combined.main --mode full --overwrite
python -m unittest src.scripts.statistical_learning.combined.tests.test_combined
```

## Outputs

`outputs/statistical_learning/combined/{capped,full}/`:

- `<ts>_<user>_combined_score_config.json`
- `<ts>_<user>_manifest.json`
- `<ts>_<user>_pr_and_calibration.png`
- `<user>_cv_metrics.csv`
- `<user>_thresholds.csv`
- `<user>_rule_weights.csv`
- `<user>_operating_points.csv`

## Serving contract

Primary docs:

- `docs/dev/statistical_learning/combined-all-rules-score.md`
- `docs/dev/etl/load/handoff-webapp-team.md`

Serving fields: `risk_score` (combined calibrated probability), `risk_tier`,
`hong_score`, `hong_tier`, `hong_h1_long_hold_pass`, `hong_h3_lifetime_proxy`,
`h5_proximity_le2`, plus combined component flags.
