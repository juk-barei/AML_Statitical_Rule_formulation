"""Interpretable L2-regularized Logistic Regression and AML evaluation metrics."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit


@dataclass
class WeightedLogisticRegression:
    """L2-regularized logistic regression fit with L-BFGS-B and sample weights."""

    l2_reg: float = 1.0
    max_iter: int = 200
    weights_: np.ndarray | None = None
    intercept_: float = 0.0

    def fit(
        self,
        X: np.ndarray,
        y: np.ndarray,
        sample_weight: np.ndarray | None = None,
    ) -> WeightedLogisticRegression:
        n_samples, n_features = X.shape
        sw = np.ones(n_samples, dtype=float) if sample_weight is None else np.asarray(sample_weight, dtype=float)
        sw = sw / max(float(np.sum(sw)), 1e-12)
        y_arr = np.asarray(y, dtype=float)

        def _loss_and_grad(params: np.ndarray) -> tuple[float, np.ndarray]:
            w = params[:-1]
            b = params[-1]
            logits = np.clip(X @ w + b, -30.0, 30.0)
            probs = expit(logits)
            eps = 1e-12
            bce = -np.sum(sw * (y_arr * np.log(probs + eps) + (1.0 - y_arr) * np.log(1.0 - probs + eps)))
            # Scale L2 penalty by 1/n_samples to match sum-of-losses regularization (C = 1/l2_reg) on mean BCE
            reg = 0.5 * self.l2_reg * float(np.sum(w * w)) / max(n_samples, 1)
            diff = sw * (probs - y_arr)
            grad_w = (X.T @ diff) + (self.l2_reg * w / max(n_samples, 1))
            grad_b = float(np.sum(diff))
            return float(bce + reg), np.append(grad_w, grad_b)

        init = np.zeros(n_features + 1, dtype=float)
        res = minimize(
            _loss_and_grad,
            init,
            jac=True,
            method="L-BFGS-B",
            options={"maxiter": self.max_iter},
        )
        self.weights_ = res.x[:-1].copy()
        self.intercept_ = float(res.x[-1])
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        if self.weights_ is None:
            raise RuntimeError("Model must be fit() before predict_proba().")
        logits = np.clip(X @ self.weights_ + self.intercept_, -30.0, 30.0)
        return expit(logits)


def calibrate_prior_odds(
    probs: np.ndarray,
    *,
    train_prior: float,
    pop_prior: float,
) -> np.ndarray:
    """Shift predicted probabilities from training prior to population prior via log-odds offset."""
    p = np.clip(probs, 1e-9, 1.0 - 1e-9)
    tp = float(np.clip(train_prior, 1e-9, 1.0 - 1e-9))
    pp = float(np.clip(pop_prior, 1e-9, 1.0 - 1e-9))
    offset = np.log(pp / (1.0 - pp)) - np.log(tp / (1.0 - tp))
    logits = np.log(p / (1.0 - p)) + offset
    return expit(np.clip(logits, -30.0, 30.0))


def compute_pr_and_roc_auc(
    y_true: np.ndarray,
    y_score: np.ndarray,
    sample_weight: np.ndarray | None = None,
) -> dict[str, float]:
    """Compute weighted PR-AUC, ROC-AUC, Recall@1%FPR, Recall@5%FPR, Brier, and ECE."""
    y = np.asarray(y_true, dtype=float)
    s = np.asarray(y_score, dtype=float)
    w = np.ones_like(y, dtype=float) if sample_weight is None else np.asarray(sample_weight, dtype=float)

    order = np.argsort(-s, kind="mergesort")
    s_ord = s[order]
    y_ord = y[order]
    w_ord = w[order]

    pos_total = float(np.sum(w_ord * y_ord))
    neg_total = float(np.sum(w_ord * (1.0 - y_ord)))
    if pos_total <= 0 or neg_total <= 0:
        return {
            "pr_auc": float("nan"),
            "roc_auc": float("nan"),
            "recall_at_1pct_fpr": float("nan"),
            "recall_at_5pct_fpr": float("nan"),
            "brier": float(np.average((s - y) ** 2, weights=w)),
            "ece": float("nan"),
        }

    # Aggregate at unique score thresholds so tied scores are order-invariant
    distinct_idx = np.where(np.diff(s_ord) != 0.0)[0]
    threshold_idxs = np.r_[distinct_idx, s_ord.size - 1]
    tp = np.cumsum(w_ord * y_ord)[threshold_idxs]
    fp = np.cumsum(w_ord * (1.0 - y_ord))[threshold_idxs]
    tpr = tp / pos_total
    fpr = fp / neg_total
    prec = tp / np.maximum(tp + fp, 1e-12)

    # Step-function average precision (AP)
    tpr_prev = np.concatenate(([0.0], tpr[:-1]))
    pr_auc = float(np.sum((tpr - tpr_prev) * prec))
    roc_auc = float(np.trapezoid(np.concatenate(([0.0], tpr)), np.concatenate(([0.0], fpr))))

    r_1pct = float(tpr[np.searchsorted(fpr, 0.01, side="right") - 1]) if np.any(fpr <= 0.01) else 0.0
    r_5pct = float(tpr[np.searchsorted(fpr, 0.05, side="right") - 1]) if np.any(fpr <= 0.05) else 0.0
    brier = float(np.average((s - y) ** 2, weights=w))

    # 10-bin Expected Calibration Error
    bins = np.linspace(0.0, 1.0, 11)
    ece = 0.0
    w_sum = float(np.sum(w))
    for i in range(10):
        lo, hi = bins[i], bins[i + 1]
        mask = (s >= lo) & (s <= hi if i == 9 else s < hi)
        if np.any(mask):
            bw = float(np.sum(w[mask]))
            acc = float(np.average(y[mask], weights=w[mask]))
            conf = float(np.average(s[mask], weights=w[mask]))
            ece += (bw / w_sum) * abs(acc - conf)

    return {
        "pr_auc": pr_auc,
        "roc_auc": roc_auc,
        "recall_at_1pct_fpr": r_1pct,
        "recall_at_5pct_fpr": r_5pct,
        "brier": brier,
        "ece": float(ece),
    }
