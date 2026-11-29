# H2 Temporal Burstiness Testing Design (`hypothesis_testing/h2`)
<!-- Last updated: 2026-11-29 | Edit count: 1 -->

Tests `H0_L: μ_illicit = μ_licit` on `log1p_tx_lifetime_days` using Welch's
ANOVA (primary) + Kruskal–Wallis (distributional sensitivity) + Games–Howell &
Dunn post-hoc + $\omega^2$ / Cliff's $\delta$ / seed-cluster bootstrap, paired
with full-frame Fisher/Wilson binary contrasts on both `h2_pass_ge5` and
`h2_pass_any_usdt` plus matched tx-count activity bands.
