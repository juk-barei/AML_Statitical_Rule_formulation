# H6 Interval Consistency Testing Design (`hypothesis_testing/h6`)
<!-- Last updated: 2026-12-03 | Edit count: 3 -->

Runs `H6` as a secondary two-sided falsification test on `log1p_cv_delta_t_all`
and OUT-only `log1p_cv_delta_t_out` (Welch primary, KW sensitivity, Games–Howell
& Dunn post-hoc, $\omega^2$/Cliff's $\delta$, Fisher/Wilson binary contrasts on
`< 0.15`, and seed-cluster bootstrap), explicitly noting the full-history vs.
operational session-split caveat.

`run_h6_pipeline` separates full-frame invariants (`full_stats`, `seed_dependence.csv`,
`proportions.csv` `scope="full_frame"`) from sample requests resolved by `Sampler`
(`H6_ALL_REQUEST`, `H6_OUT_REQUEST`, and `H6_PROP_REQUEST` in `after_resampling` mode
for `scope="matched"` pass-rate contrasts), routing outputs by `sampler.output_stage`
(`before_resampling` vs. `after_resampling`; see [`../shared/pluggable-sampler.md`](../shared/pluggable-sampler.md)).
