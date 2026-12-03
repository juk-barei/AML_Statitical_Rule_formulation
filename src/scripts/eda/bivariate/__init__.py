"""Lecture 02 Steps 4–6 bivariate EDA module (num-num, 4-arm num-cat, cat-cat)."""
from src.scripts.eda.bivariate.metrics import (
    BIVARIATE_CORE_FEATURES,
    RULE_PASS_SPECS,
    chi2_cramers_v,
    compute_group_numeric_summary,
    compute_h4_hurdle_summary,
    compute_hop_numeric_summary,
    compute_rule_pass_crosstabs,
    wilson_ci,
)
from src.scripts.eda.bivariate.plots_cat_cat import plot_bivariate_cat_cat_rule_passes
from src.scripts.eda.bivariate.plots_num_cat import (
    plot_bivariate_4arm_comparison,
    plot_bivariate_h4_hurdle_and_hops,
)
from src.scripts.eda.bivariate.plots_num_num import plot_bivariate_num_num_relationships

__all__ = [
    "BIVARIATE_CORE_FEATURES",
    "RULE_PASS_SPECS",
    "chi2_cramers_v",
    "compute_group_numeric_summary",
    "compute_h4_hurdle_summary",
    "compute_hop_numeric_summary",
    "compute_rule_pass_crosstabs",
    "wilson_ci",
    "plot_bivariate_cat_cat_rule_passes",
    "plot_bivariate_4arm_comparison",
    "plot_bivariate_h4_hurdle_and_hops",
    "plot_bivariate_num_num_relationships",
]
