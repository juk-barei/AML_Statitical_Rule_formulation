"""Statistical Learning pipeline (train-fold-only scaling, weighted GLM, capped/full evaluation)."""
from src.scripts.statistical_learning.main import run_statistical_learning
from src.scripts.statistical_learning.model import (
    WeightedLogisticRegression,
    calibrate_prior_odds,
    compute_pr_and_roc_auc,
)
from src.scripts.statistical_learning.preprocessing import (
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
