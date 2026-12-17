"""Additional EDA module: rule threshold sweeps, sensitivities, activity bands, and critic updates."""
from src.scripts.eda.additional.metrics import (
    S1_VOLUME_SPECS,
    SWEEP_GRIDS,
    compute_activity_band_stratification,
    compute_h2_simpson_paradox_metrics,
    compute_h3_rolling_window_metrics,
    compute_h6_sessionization_metrics,
    compute_s1_volume_diagnostics,
    compute_s1_volume_rank_curve,
    compute_s1_ratio_diagnostics,
    compute_threshold_sweeps,
    compute_trx_and_h4_dust_sensitivities,
    compute_unified_phase1_nflow,
)
from src.scripts.eda.additional.plots_critics import (
    plot_h2_simpson_paradox,
    plot_h3_rolling_windowing,
    plot_h6_sessionization,
)
from src.scripts.eda.additional.plots_sensitivities import (
    plot_activity_band_stratification,
    plot_artifact_and_dust_sensitivities,
    plot_phase1_nflow_reconciliation,
)
from src.scripts.eda.additional.plots_s1_volume import (
    plot_s1_volume_composition,
    plot_s1_volume_wallet_rank_curve,
)
from src.scripts.eda.additional.plots_s1_core import (
    plot_s1_hold_time_distribution,
    plot_s1_hold_time_ecdf,
    plot_s1_hold_time_eligibility,
)
from src.scripts.eda.additional.plots_s1_ratio import plot_s1_out_in_ratio
from src.scripts.eda.additional.plots_s1_prep import (
    plot_s1_hold_time_variants,
    plot_s1_frames_and_conjunction,
    plot_s1_design_preview,
)
from src.scripts.eda.additional.plots_sweeps import plot_rule_threshold_sweeps

__all__ = [
    "S1_VOLUME_SPECS",
    "SWEEP_GRIDS",
    "compute_activity_band_stratification",
    "compute_h2_simpson_paradox_metrics",
    "compute_h3_rolling_window_metrics",
    "compute_h6_sessionization_metrics",
    "compute_s1_volume_diagnostics",
    "compute_s1_volume_rank_curve",
    "compute_s1_ratio_diagnostics",
    "compute_threshold_sweeps",
    "compute_trx_and_h4_dust_sensitivities",
    "compute_unified_phase1_nflow",
    "plot_activity_band_stratification",
    "plot_artifact_and_dust_sensitivities",
    "plot_h2_simpson_paradox",
    "plot_h3_rolling_windowing",
    "plot_h6_sessionization",
    "plot_phase1_nflow_reconciliation",
    "plot_rule_threshold_sweeps",
    "plot_s1_volume_composition",
    "plot_s1_volume_wallet_rank_curve",
    "plot_s1_hold_time_distribution",
    "plot_s1_hold_time_ecdf",
    "plot_s1_hold_time_eligibility",
    "plot_s1_out_in_ratio",
    "plot_s1_hold_time_variants",
    "plot_s1_frames_and_conjunction",
    "plot_s1_design_preview",
]
