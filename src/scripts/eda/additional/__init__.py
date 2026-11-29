"""Additional EDA module: rule threshold sweeps, artifact sensitivities, activity bands, and n-flow."""
from src.scripts.eda.additional.metrics import (
    SWEEP_GRIDS,
    compute_activity_band_stratification,
    compute_threshold_sweeps,
    compute_trx_and_h4_dust_sensitivities,
    compute_unified_phase1_nflow,
)
from src.scripts.eda.additional.plots_sensitivities import (
    plot_activity_band_stratification,
    plot_artifact_and_dust_sensitivities,
    plot_phase1_nflow_reconciliation,
)
from src.scripts.eda.additional.plots_sweeps import plot_rule_threshold_sweeps

__all__ = [
    "SWEEP_GRIDS",
    "compute_activity_band_stratification",
    "compute_threshold_sweeps",
    "compute_trx_and_h4_dust_sensitivities",
    "compute_unified_phase1_nflow",
    "plot_activity_band_stratification",
    "plot_artifact_and_dust_sensitivities",
    "plot_phase1_nflow_reconciliation",
    "plot_rule_threshold_sweeps",
]
