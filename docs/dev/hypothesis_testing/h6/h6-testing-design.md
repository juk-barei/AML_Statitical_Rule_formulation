# H6 Interval Consistency Testing Design (`hypothesis_testing/h6`)
<!-- Last updated: 2026-11-29 | Edit count: 1 -->

Runs `H6` as a secondary two-sided falsification test on `log1p_cv_delta_t_all`
and OUT-only `log1p_cv_delta_t_out` (Welch primary, KW sensitivity, Games–Howell
& Dunn post-hoc, $\omega^2$/Cliff's $\delta$, Fisher/Wilson binary contrasts on
`< 0.15`, and seed-cluster bootstrap), explicitly noting the full-history vs.
operational session-split caveat.
