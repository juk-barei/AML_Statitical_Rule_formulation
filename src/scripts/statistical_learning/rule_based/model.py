"""Interpretable rule-based baseline scorer for AML wallet classification."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.scripts.statistical_learning.ml.model import compute_pr_and_roc_auc, compute_stratified_metrics


@dataclass
class RuleBasedScorer:
    """Threshold-based AML heuristic scorer grounded in H1, H4, and H6."""

    burst_threshold: float = 0.5
    gas_jaccard_threshold: float = 0.0
    cv_delta_t_threshold: float = 1.0

    def predict_proba(self, df: pd.DataFrame) -> np.ndarray:
        """Return a normalized risk score in [0, 1] based on triggered AML rules."""
        n = len(df)
        score = np.zeros(n, dtype=float)

        if "burst_ratio_usdt" in df.columns:
            burst = pd.to_numeric(df["burst_ratio_usdt"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
            score += (burst >= self.burst_threshold).astype(float)

        if "jaccard_index" in df.columns:
            jacc = pd.to_numeric(df["jaccard_index"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
            score += (jacc > self.gas_jaccard_threshold).astype(float)

        if "log1p_cv_delta_t_all" in df.columns:
            cv_dt = pd.to_numeric(df["log1p_cv_delta_t_all"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
            score += (cv_dt >= self.cv_delta_t_threshold).astype(float)

        return np.clip(score / 3.0, 0.0, 1.0)


def evaluate_rule_based(
    df: pd.DataFrame,
    y: np.ndarray,
    sample_weight: np.ndarray | None = None,
    scorer: RuleBasedScorer | None = None,
) -> dict[str, dict[str, float]]:
    """Evaluate RuleBasedScorer overall and stratified by activity_band."""
    model = scorer or RuleBasedScorer()
    probs = model.predict_proba(df)
    if "activity_band" in df.columns:
        return compute_stratified_metrics(y, probs, df["activity_band"].to_numpy(), sample_weight)
    return {"overall": compute_pr_and_roc_auc(y, probs, sample_weight)}
