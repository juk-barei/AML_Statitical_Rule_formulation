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
    "rule_h2_burst",
    "rule_h2_short_lifetime_ge5",
    "rule_h4_gas_overlap",
    "rule_h6_band_cv_delta_t",
)


@dataclass
class RuleBasedScorer:
    """Activity-stratified rule scorer R(w) = sum(w_i * S_i(w)) grounded in H2, H4, H6."""

    burst_threshold: float = 0.5
    lifetime_threshold_ge5: float = 1.5
    gas_jaccard_threshold: float = 0.0
    cv_dt_threshold_low: float = 1.0
    cv_dt_threshold_high: float = 0.8
    rule_weights_: np.ndarray | None = None
    intercept_: float = 0.0

    def extract_rule_matrix(self, df: pd.DataFrame) -> np.ndarray:
        """Compute binary rule indicators S_i(w) in {0, 1} for H2, H4, H6."""
        n = len(df)
        s_h2_burst = np.zeros(n, dtype=float)
        s_h2_lt = np.zeros(n, dtype=float)
        s_h4 = np.zeros(n, dtype=float)
        s_h6 = np.zeros(n, dtype=float)

        if "burst_ratio_usdt" in df.columns:
            burst = pd.to_numeric(df["burst_ratio_usdt"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
            s_h2_burst = (burst >= self.burst_threshold).astype(float)

        bands = (
            df["activity_band"].astype(str).to_numpy()
            if "activity_band" in df.columns
            else np.full(n, "tx_0_1", dtype=object)
        )

        if "log1p_tx_lifetime_days" in df.columns:
            lt = pd.to_numeric(df["log1p_tx_lifetime_days"], errors="coerce").fillna(np.inf).to_numpy(dtype=float)
            ge5 = (bands == "tx_5_19") | (bands == "tx_20_plus")
            s_h2_lt = (ge5 & (lt <= self.lifetime_threshold_ge5)).astype(float)

        if "jaccard_index" in df.columns:
            jacc = pd.to_numeric(df["jaccard_index"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
            s_h4 = (jacc > self.gas_jaccard_threshold).astype(float)

        if "log1p_cv_delta_t_all" in df.columns:
            raw_cv = pd.to_numeric(df["log1p_cv_delta_t_all"], errors="coerce").to_numpy(dtype=float)
            finite_cv = np.isfinite(raw_cv)
            low_band = (bands == "tx_2_4") | (bands == "tx_5_19")
            high_band = bands == "tx_20_plus"
            # H6 sign flip: irregular/bursty in tx_2_4 & tx_5_19, scripted/regular in tx_20_plus; NULL never triggers
            s_h6 = (
                finite_cv
                & ((low_band & (raw_cv >= self.cv_dt_threshold_low)) | (high_band & (raw_cv <= self.cv_dt_threshold_high)))
            ).astype(float)

        return np.column_stack([s_h2_burst, s_h2_lt, s_h4, s_h6])

    def fit(
        self,
        df: pd.DataFrame,
        y: np.ndarray,
        sample_weight: np.ndarray | None = None,
        *,
        l2_reg: float = 1e-3,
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


def export_rule_config(
    scorer: RuleBasedScorer,
    *,
    platt_slope: float = 1.0,
    platt_intercept: float = 0.0,
) -> dict[str, object]:
    """Serialize RuleBasedScorer thresholds, weights, and Platt calibration for web-app serving."""
    assert scorer.rule_weights_ is not None
    return {
        "schema_version": 1,
        "model_type": "rule_based_v1",
        "rules": list(RULE_NAMES),
        "thresholds": {
            "burst_threshold": scorer.burst_threshold,
            "lifetime_threshold_ge5": scorer.lifetime_threshold_ge5,
            "gas_jaccard_threshold": scorer.gas_jaccard_threshold,
            "cv_dt_threshold_low": scorer.cv_dt_threshold_low,
            "cv_dt_threshold_high": scorer.cv_dt_threshold_high,
        },
        "weights": {name: float(w) for name, w in zip(RULE_NAMES, scorer.rule_weights_)},
        "intercept": float(scorer.intercept_),
        "platt_calibration": {"slope": float(platt_slope), "intercept": float(platt_intercept)},
    }


def _parse_optional_float(value: object, default: float) -> float:
    """Convert feature scalar to finite float without collapsing legitimate zeros."""
    if value is None:
        return default
    try:
        out = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return out if np.isfinite(out) else default


def predict_wallet_from_rule_config(features: dict[str, object], config: dict[str, object]) -> float:
    """Score a single wallet feature dict using an exported rule_config.json."""
    thr = config["thresholds"]  # type: ignore[index]
    weights = config["weights"]  # type: ignore[index]
    band = str(features.get("activity_band", "tx_0_1"))
    burst = _parse_optional_float(features.get("burst_ratio_usdt"), 0.0)
    lt = _parse_optional_float(features.get("log1p_tx_lifetime_days"), float("inf"))
    jacc = _parse_optional_float(features.get("jaccard_index"), 0.0)
    cv_dt = _parse_optional_float(features.get("log1p_cv_delta_t_all"), float("nan"))

    s_h2_burst = 1.0 if burst >= float(thr["burst_threshold"]) else 0.0  # type: ignore[index]
    s_h2_lt = 1.0 if (band in ("tx_5_19", "tx_20_plus") and lt <= float(thr["lifetime_threshold_ge5"])) else 0.0  # type: ignore[index]
    s_h4 = 1.0 if jacc > float(thr["gas_jaccard_threshold"]) else 0.0  # type: ignore[index]
    s_h6 = (
        1.0
        if np.isfinite(cv_dt)
        and (
            (band in ("tx_2_4", "tx_5_19") and cv_dt >= float(thr["cv_dt_threshold_low"]))  # type: ignore[index]
            or (band == "tx_20_plus" and cv_dt <= float(thr["cv_dt_threshold_high"]))  # type: ignore[index]
        )
        else 0.0
    )
    raw_logit = float(config["intercept"]) + (  # type: ignore[arg-type]
        float(weights["rule_h2_burst"]) * s_h2_burst  # type: ignore[index]
        + float(weights["rule_h2_short_lifetime_ge5"]) * s_h2_lt  # type: ignore[index]
        + float(weights["rule_h4_gas_overlap"]) * s_h4  # type: ignore[index]
        + float(weights["rule_h6_band_cv_delta_t"]) * s_h6  # type: ignore[index]
    )
    raw_prob = float(expit(np.clip(raw_logit, -30.0, 30.0)))
    cal = config["platt_calibration"]  # type: ignore[index]
    p_clip = float(np.clip(raw_prob, 1e-6, 1.0 - 1e-6))
    cal_logit = float(cal["slope"]) * float(np.log(p_clip / (1.0 - p_clip))) + float(cal["intercept"])  # type: ignore[index]
    return float(expit(np.clip(cal_logit, -30.0, 30.0)))
