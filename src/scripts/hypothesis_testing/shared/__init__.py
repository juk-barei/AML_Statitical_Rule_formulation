"""Shared statistical engine for Steps 4–8 hypothesis testing (H2, H4, H6)."""
from src.scripts.hypothesis_testing.shared.assumptions import (
    audit_seed_cluster_dependence,
    plot_assumption_diagnostics,
    run_normality_and_variance_checks,
)
from src.scripts.hypothesis_testing.shared.effects import (
    cliffs_delta,
    cohens_d_welch,
    eta_and_omega_squared,
)
from src.scripts.hypothesis_testing.shared.omnibus import (
    classic_oneway_anova,
    kruskal_wallis_test,
    seed_cluster_bootstrap_diff,
    welch_oneway_anova,
)
from src.scripts.hypothesis_testing.shared.posthoc import (
    dunn_posthoc,
    games_howell_posthoc,
    holm_adjust,
)
from src.scripts.hypothesis_testing.shared.proportions import (
    OUTPUT_STAGES,
    frame_proportion_contrast,
    resolve_ht_output_dir,
    two_proportion_contrast,
    write_ht_csv,
    write_ht_manifest,
)
from src.scripts.hypothesis_testing.shared.sampling import (
    Sampler,
    SampleRequest,
    arm_values,
    capped_sampler,
    ensure_same_snapshot,
    full_sampler,
    resolve_sampler_output_dir,
)

__all__ = [
    "OUTPUT_STAGES",
    "SampleRequest",
    "Sampler",
    "arm_values",
    "audit_seed_cluster_dependence",
    "capped_sampler",
    "classic_oneway_anova",
    "cliffs_delta",
    "cohens_d_welch",
    "dunn_posthoc",
    "ensure_same_snapshot",
    "eta_and_omega_squared",
    "frame_proportion_contrast",
    "full_sampler",
    "games_howell_posthoc",
    "holm_adjust",
    "kruskal_wallis_test",
    "plot_assumption_diagnostics",
    "resolve_ht_output_dir",
    "resolve_sampler_output_dir",
    "run_normality_and_variance_checks",
    "seed_cluster_bootstrap_diff",
    "two_proportion_contrast",
    "welch_oneway_anova",
    "write_ht_csv",
    "write_ht_manifest",
]
