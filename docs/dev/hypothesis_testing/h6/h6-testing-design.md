# H6 Interval Consistency Testing Design (`hypothesis_testing/h6`)
<!-- Last updated: 2026-12-01 | Edit count: 2 -->

Runs `H6` as a secondary two-sided falsification test on `log1p_cv_delta_t_all`
and OUT-only `log1p_cv_delta_t_out` (Welch primary, KW sensitivity, Games–Howell
& Dunn post-hoc, $\omega^2$/Cliff's $\delta$, Fisher/Wilson binary contrasts on
`< 0.15`, and seed-cluster bootstrap), explicitly noting the full-history vs.
operational session-split caveat.

`run_h6_pipeline` separates full-frame invariants (`full_stats`, `seed_dependence.csv`,
`proportions.csv` over `TransformedSnapshot`) from two sample requests
(`H6_ALL_REQUEST` and `H6_OUT_REQUEST`) resolved by `Sampler`, routing outputs by
`sampler.output_stage` (`before_resampling` vs. `after_resampling`; see
[`../shared/pluggable-sampler.md`](../shared/pluggable-sampler.md)).
