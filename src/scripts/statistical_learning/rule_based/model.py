"""Interpretable, activity-stratified rule-based AML scorer (Phase 1)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.special import expit

from src.scripts.statistical_learning.ml.model import (
    WeightedLogisticRegression,
    compute_pr_and_roc_auc,
    compute_stratified_metrics,
)

RULE_NAMES: tuple[str, ...] = (
    "rule_h1_burst",
    "rule_h2_short_lifetime_ge5",
    "rule_h4_gas_overlap",
    "rule_h6_band_cv_delta_t",
)


@dataclass
class RuleBasedScorer:
    """Activity-stratified rule scorer R(w) = sum(w_i * S_i(w)) grounded in H1, H2, H4, H6."""

    burst_threshold: float = 0.5
    lifetime_threshold_ge5: float = 1.5
    gas_jaccard_threshold: float = 0.0
    cv_dt_threshold_low: float = 1.0
    cv_dt_threshold_high: float = 0.8
    rule_weights_: np.ndarray | None = None
    intercept_: float = 0.0

    def extract_rule_matrix(self, df: pd.DataFrame) -> np.ndarray:
        """Compute binary rule indicators S_i(w) in {0, 1} for H1, H2, H4, H6."""
        n = len(df)
        s_h1 = np.zeros(n, dtype=float)
        s_h2 = np.zeros(n, dtype=float)
        s_h4 = np.zeros(n, dtype=float)
        s_h6 = np.zeros(n, dtype=float)

        if "burst_ratio_usdt" in df.columns:
            burst = pd.to_numeric(df["burst_ratio_usdt"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
            s_h1 = (burst >= self.burst_threshold).astype(float)

        bands = (
            df["activity_band"].astype(str).to_numpy()
            if "activity_band" in df.columns
            else np.full(n, "tx_0_1", dtype=object)
        )

        if "log1p_tx_lifetime_days" in df.columns:
            lt = pd.to_numeric(df["log1p_tx_lifetime_days"], errors="coerce").fillna(np.inf).to_numpy(dtype=float)
            ge5 = (bands == "tx_5_19") | (bands == "tx_20_plus")
            s_h2 = (ge5 & (lt <= self.lifetime_threshold_ge5)).astype(float)

        if "jaccard_index" in df.columns:
            jacc = pd.to_numeric(df["jaccard_index"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
            s_h4 = (jacc > self.gas_jaccard_threshold).astype(float)

        if "log1p_cv_delta_t_all" in df.columns:
            cv_dt = pd.to_numeric(df["log1p_cv_delta_t_all"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
            low_band = (bands == "tx_2_4") | (bands == "tx_5_19")
            high_band = bands == "tx_20_plus"
            # H6 sign flip: irregular/bursty in tx_2_4 & tx_5_19, scripted/regular in tx_20_plus
            s_h6 = ((low_band & (cv_dt >= self.cv_dt_threshold_low)) | (high_band & (cv_dt <= self.cv_dt_threshold_high))).astype(float)

        return np.column_stack([s_h1, s_h2, s_h4, s_h6])

    def fit(
        self,
        df: pd.DataFrame,
        y: np.ndarray,
        sample_weight: np.ndarray | None = None,
        *,
        l2_reg: float = 1.0,
    ) -> RuleBasedScorer:
        """Calibrate rule weights w_i on the training fold using weighted logistic regression."""
        S = self.extract_rule_matrix(df)
        glm = WeightedLogisticRegression(l2_reg=l2_reg).fit(S, y, sample_weight)
        assert glm.weights_ is not None
        self.rule_weights_ = glm.weights_
        self.intercept_ = glm.intercept_
        return self

    def predict_proba(self, df: pd.DataFrame) -> np.ndarray:
        """Return calibrated probability if fit(), else uniform rule-fraction score in [0, 1]."""
        S = self.extract_rule_matrix(df)
        if self.rule_weights_ is not None:
            logits = np.clip(S @ self.rule_weights_ + self.intercept_, -30.0, 30.0)
            return expit(logits)
        return np.clip(np.mean(S, axis=1), 0.0, 1.0)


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
