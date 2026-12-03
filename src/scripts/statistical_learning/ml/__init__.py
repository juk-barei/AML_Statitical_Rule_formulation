"""Phase 2: Machine Learning (Tier 1 GLM baseline + Tier 2 non-linear models)."""
from src.scripts.statistical_learning.ml.main import main, run_statistical_learning
from src.scripts.statistical_learning.ml.model import (
    PlattCalibrator,
    WeightedGBDT,
    WeightedLogisticRegression,
    calibrate_prior_odds,
    check_suspicious_monotonicity,
    compute_pr_and_roc_auc,
    compute_stratified_metrics,
    out_of_fold_platt_calibrate,
    outer_holdout_split,
)

__all__ = [
    "PlattCalibrator",
    "WeightedGBDT",
    "WeightedLogisticRegression",
    "calibrate_prior_odds",
    "check_suspicious_monotonicity",
    "compute_pr_and_roc_auc",
    "compute_stratified_metrics",
    "main",
    "out_of_fold_platt_calibrate",
    "outer_holdout_split",
    "run_statistical_learning",
]
