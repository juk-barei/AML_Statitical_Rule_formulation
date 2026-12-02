"""Train-fold-only preprocessing for Statistical Learning (no test-fold leakage)."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

CONTINUOUS_FEATURES: tuple[str, ...] = (
    "log1p_total_tx_count",
    "log1p_usdt_volume",
    "log1p_tx_lifetime_days",
    "burst_ratio_usdt",
    "burst_ratio_usdt_any",
    "jaccard_index",
    "log1p_cv_delta_t_all",
    "log1p_cv_delta_t_out",
    "in_degree_usdt",
    "out_degree_usdt",
    "fan_out_in_ratio_usdt",
    "amount_cv_usdt",
)

ELIGIBILITY_FLAGS: tuple[str, ...] = (
    "elig_h1",
    "elig_h2_ge5",
    "elig_h4",
    "elig_h6_all",
    "elig_h6_out",
)

ALL_MODEL_FEATURES: tuple[str, ...] = CONTINUOUS_FEATURES + ELIGIBILITY_FLAGS


@dataclass
class FoldPreprocessor:
    """Fit-on-train-only Winsorizer, median imputer, and standardizer."""

    continuous_cols: tuple[str, ...] = CONTINUOUS_FEATURES
    flag_cols: tuple[str, ...] = ELIGIBILITY_FLAGS
    low_q: float = 0.005
    high_q: float = 0.995
    clip_low_: np.ndarray | None = None
    clip_high_: np.ndarray | None = None
    medians_: np.ndarray | None = None
    means_: np.ndarray | None = None
    stds_: np.ndarray | None = None

    def fit(self, df: pd.DataFrame) -> FoldPreprocessor:
        x_cont = df[list(self.continuous_cols)].to_numpy(dtype=float)
        n_cols = x_cont.shape[1]
        clip_low = np.zeros(n_cols, dtype=float)
        clip_high = np.zeros(n_cols, dtype=float)
        medians = np.zeros(n_cols, dtype=float)

        for j in range(n_cols):
            col = x_cont[:, j]
            finite = col[np.isfinite(col)]
            if finite.size == 0:
                clip_low[j], clip_high[j], medians[j] = 0.0, 0.0, 0.0
            else:
                clip_low[j] = float(np.quantile(finite, self.low_q))
                clip_high[j] = float(np.quantile(finite, self.high_q))
                clipped = np.clip(finite, clip_low[j], clip_high[j])
                medians[j] = float(np.median(clipped))

        self.clip_low_ = clip_low
        self.clip_high_ = clip_high
        self.medians_ = medians

        imputed = self._clip_and_impute(x_cont)
        self.means_ = np.mean(imputed, axis=0)
        stds = np.std(imputed, axis=0)
        self.stds_ = np.where(stds > 1e-12, stds, 1.0)
        return self

    def _clip_and_impute(self, x_cont: np.ndarray) -> np.ndarray:
        assert self.clip_low_ is not None and self.clip_high_ is not None and self.medians_ is not None
        out = x_cont.copy()
        for j in range(out.shape[1]):
            col = out[:, j]
            bad = ~np.isfinite(col)
            if np.any(bad):
                col[bad] = self.medians_[j]
            out[:, j] = np.clip(col, self.clip_low_[j], self.clip_high_[j])
        return out

    def transform(self, df: pd.DataFrame) -> np.ndarray:
        if self.means_ is None or self.stds_ is None:
            raise RuntimeError("FoldPreprocessor must be fit() before transform().")
        x_cont = df[list(self.continuous_cols)].to_numpy(dtype=float)
        imputed = self._clip_and_impute(x_cont)
        scaled = (imputed - self.means_) / self.stds_
        if not self.flag_cols:
            return scaled
        flags = df[list(self.flag_cols)].fillna(0).to_numpy(dtype=float)
        return np.hstack([scaled, flags])

    def fit_transform(self, df: pd.DataFrame) -> np.ndarray:
        return self.fit(df).transform(df)

    @property
    def feature_names(self) -> tuple[str, ...]:
        return self.continuous_cols + self.flag_cols
