# `statistical_learning/rule_based/` (Phase 1)

Phase 1 implements interpretable, activity-stratified rule formulation and calibrated weighted rule scoring (`R(w) = sum(w_i * S_i(w))`) strictly within the **H2, H4, H6** scope (`rule_h2_burst`, `rule_h2_short_lifetime_ge5`, `rule_h4_gas_overlap`, `rule_h6_band_cv_delta_t`) for backend/SQL deployment, evaluated on the exact same `shared/` CV folds as Phase 2 (`ml/`). NULL `log1p_cv_delta_t_all` values never trigger `rule_h6_band_cv_delta_t`.

See [`docs/dev/statistical_learning/architecture-and-model-plan.md`](../../../../docs/dev/statistical_learning/architecture-and-model-plan.md).
