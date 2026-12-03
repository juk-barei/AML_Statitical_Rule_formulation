# H4 TRX Gas Co-Occurrence Testing Design (`hypothesis_testing/h4`)
<!-- Last updated: 2026-12-01 | Edit count: 2 -->

Uses exact Fisher / two-proportion $z$ / Wilson-Newcombe CIs on `h4_pass` and
`P(jaccard > 0)` across both baseline and no-dust TRX (`is_1sun_dust = FALSE`)
definitions, plus conditional positive-only Cliff's $\delta$.

`run_h4_pipeline` keeps baseline/no-dust pass-rate counts and ICC strictly
full-frame on `TransformedSnapshot`, while injecting `Sampler`
(`H4_POS_JACCARD_REQUEST`) for the conditional `jaccard_index > 0` rank-order
effect size and stage-scoped output routing (`before_resampling` vs.
`after_resampling`; see [`../shared/pluggable-sampler.md`](../shared/pluggable-sampler.md)).
