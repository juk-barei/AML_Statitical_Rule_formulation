# H4 TRX Gas Co-Occurrence Testing Design (`hypothesis_testing/h4`)
<!-- Last updated: 2026-12-03 | Edit count: 3 -->

Uses exact Fisher / two-proportion $z$ / Wilson-Newcombe CIs on `h4_pass` and
`P(jaccard > 0)` across both baseline and no-dust TRX (`is_1sun_dust = FALSE`)
definitions, plus conditional positive-only Cliff's $\delta$.

`run_h4_pipeline` keeps full-frame baseline/no-dust pass-rate counts (`scope="full_frame"`)
and ICC on `TransformedSnapshot`, while injecting `Sampler` (`H4_POS_JACCARD_REQUEST`
for conditional `jaccard_index > 0` Cliff's $\delta$, and `H4_PROP_REQUEST` in
`after_resampling` mode for `scope="matched"` baseline and no-dust pass-rate contrasts)
with stage-scoped routing (`before_resampling` vs. `after_resampling`; see
[`../shared/pluggable-sampler.md`](../shared/pluggable-sampler.md)).
