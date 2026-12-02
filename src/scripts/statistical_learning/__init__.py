"""Statistical Learning package (Phase 1 rule_based, Phase 2 ml, and shared)."""
from src.scripts.statistical_learning.ml.main import run_statistical_learning
from src.scripts.statistical_learning.ml.model import (
    WeightedLogisticRegression,
    calibrate_prior_odds,
    compute_pr_and_roc_auc,
)
from src.scripts.statistical_learning.shared.preprocessing import (
    ALL_MODEL_FEATURES,
    CONTINUOUS_FEATURES,
    ELIGIBILITY_FLAGS,
    FoldPreprocessor,
)

__all__ = [
    "ALL_MODEL_FEATURES",
    "CONTINUOUS_FEATURES",
    "ELIGIBILITY_FLAGS",
    "FoldPreprocessor",
    "WeightedLogisticRegression",
    "calibrate_prior_odds",
    "compute_pr_and_roc_auc",
    "run_statistical_learning",
]
