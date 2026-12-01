# H2 Temporal Burstiness Testing Design (`hypothesis_testing/h2`)
<!-- Last updated: 2026-12-01 | Edit count: 2 -->

Tests `H0_L: μ_illicit = μ_licit` on `log1p_tx_lifetime_days` using Welch's
ANOVA (primary) + Kruskal–Wallis (distributional sensitivity) + Games–Howell &
Dunn post-hoc + $\omega^2$ / Cliff's $\delta$ / seed-cluster bootstrap, paired
with full-frame Fisher/Wilson binary contrasts on both `h2_pass_ge5` and
`h2_pass_any_usdt` plus matched tx-count activity bands.

`run_h2_pipeline` separates full-frame invariants (`full_stats`, `seed_dependence.csv`,
`proportions.csv` over `TransformedSnapshot`) from sample-based Steps 4–7
contrasts (`sampler.draw(snapshot, H2_REQUEST)`), routing outputs by
`sampler.output_stage` (`before_resampling` vs. `after_resampling`; see
[`../shared/pluggable-sampler.md`](../shared/pluggable-sampler.md)).
