"""Combined Phase-1 score fitting and calibration helpers."""
from __future__ import annotations

import numpy as np

from src.scripts.statistical_learning.hong.score import fit_logistic
from src.scripts.statistical_learning.ml.model import WeightedLogisticRegression

MODEL_NAMES: tuple[str, ...] = ("baseline", "hong", "hok_rule", "combined")


def fit_model(
    X_train: np.ndarray,
    y_train: np.ndarray,
    w_train: np.ndarray,
    X_valid: np.ndarray,
    *,
    l2_reg: float,
) -> tuple[WeightedLogisticRegression, np.ndarray]:
    """Fit one weighted logistic model inside a training fold and score the validation fold."""
    clf = fit_logistic(X_train, y_train, w_train, l2_reg)
    return clf, clf.predict_proba(X_valid)
