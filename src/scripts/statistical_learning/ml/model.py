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


@dataclass
class _DecisionStump:
    feature_idx: int
    threshold: float
    left_val: float
    right_val: float

    def predict(self, X: np.ndarray) -> np.ndarray:
        return np.where(X[:, self.feature_idx] <= self.threshold, self.left_val, self.right_val)


@dataclass
class WeightedGBDT:
    """Tier-2 gradient-boosted decision stumps with sample weights."""

    n_estimators: int = 50
    learning_rate: float = 0.1
    l2_reg: float = 1.0
    max_bins: int = 16
    init_logit_: float = 0.0
    stumps_: list[_DecisionStump] | None = None

    def fit(
        self,
        X: np.ndarray,
        y: np.ndarray,
        sample_weight: np.ndarray | None = None,
    ) -> WeightedGBDT:
        n_samples, n_features = X.shape
        w = np.ones(n_samples, dtype=float) if sample_weight is None else np.asarray(sample_weight, dtype=float)
        w = np.where(np.isfinite(w) & (w > 0.0), w, 0.0)
        y_f = np.asarray(y, dtype=float)

        pos_w = float(np.sum(w * y_f))
        neg_w = float(np.sum(w * (1.0 - y_f)))
        self.init_logit_ = float(np.log(np.clip(pos_w, 1e-6, None) / np.clip(neg_w, 1e-6, None)))
        raw = np.full(n_samples, self.init_logit_, dtype=float)
        stumps: list[_DecisionStump] = []

        # Precompute candidate thresholds per feature
        cand_thresholds: list[np.ndarray] = []
        qs = np.linspace(0.05, 0.95, self.max_bins)
        for j in range(n_features):
            col = X[:, j]
            uniq = np.unique(np.quantile(col, qs))
            cand_thresholds.append(uniq)

        for _ in range(self.n_estimators):
            p = expit(np.clip(raw, -30.0, 30.0))
            g = w * (p - y_f)
            h = w * np.maximum(p * (1.0 - p), 1e-6)
            total_g = float(np.sum(g))
            total_h = float(np.sum(h))

            best_gain = -1.0
            best_stump: _DecisionStump | None = None
            parent_score = (total_g ** 2) / (total_h + self.l2_reg)

            for j in range(n_features):
                col = X[:, j]
                for thr in cand_thresholds[j]:
                    left = col <= thr
                    g_l = float(np.sum(g[left]))
                    h_l = float(np.sum(h[left]))
                    g_r = total_g - g_l
                    h_r = total_h - h_l
                    if h_l <= 0.0 or h_r <= 0.0:
                        continue
                    gain = (g_l ** 2) / (h_l + self.l2_reg) + (g_r ** 2) / (h_r + self.l2_reg) - parent_score
                    if gain > best_gain:
                        best_gain = gain
                        best_stump = _DecisionStump(
                            feature_idx=j,
                            threshold=float(thr),
                            left_val=-g_l / (h_l + self.l2_reg),
                            right_val=-g_r / (h_r + self.l2_reg),
                        )

            if best_stump is None or best_gain <= 1e-9:
                break
            stumps.append(best_stump)
            raw += self.learning_rate * best_stump.predict(X)

        self.stumps_ = stumps
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        raw = np.full(X.shape[0], self.init_logit_, dtype=float)
        if self.stumps_:
            for stump in self.stumps_:
                raw += self.learning_rate * stump.predict(X)
        return expit(np.clip(raw, -30.0, 30.0))


@dataclass
class PlattCalibrator:
    """Weighted Platt scaling (logistic regression on model log-odds)."""

    l2_reg: float = 1e-3
    slope_: float = 1.0
    intercept_: float = 0.0

    def fit(
        self,
        probs: np.ndarray,
        y: np.ndarray,
        sample_weight: np.ndarray | None = None,
    ) -> PlattCalibrator:
        p = np.clip(probs, 1e-6, 1.0 - 1e-6)
        logits = np.log(p / (1.0 - p)).reshape(-1, 1)
        glm = WeightedLogisticRegression(l2_reg=self.l2_reg, max_iter=100).fit(logits, y, sample_weight)
        self.slope_ = float(glm.weights_[0])
        self.intercept_ = float(glm.intercept_)
        return self

    def transform(self, probs: np.ndarray) -> np.ndarray:
        p = np.clip(probs, 1e-6, 1.0 - 1e-6)
        logits = np.log(p / (1.0 - p))
        return expit(np.clip(self.slope_ * logits + self.intercept_, -30.0, 30.0))


def out_of_fold_platt_calibrate(
    oof_probs: np.ndarray,
    y: np.ndarray,
    folds: np.ndarray,
    sample_weight: np.ndarray | None = None,
) -> np.ndarray:
    """Fit Platt calibration out-of-fold on unadjusted validation folds (safe under 2D-CEM)."""
    calibrated = np.empty_like(oof_probs, dtype=float)
    for f in np.unique(folds):
        val_mask = folds == f
        tr_mask = ~val_mask
        w_tr = sample_weight[tr_mask] if sample_weight is not None else None
        cal = PlattCalibrator().fit(oof_probs[tr_mask], y[tr_mask], w_tr)
        calibrated[val_mask] = cal.transform(oof_probs[val_mask])
    return calibrated


def outer_holdout_split(
    groups: np.ndarray,
    *,
    holdout_frac: float = 0.2,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray]:
    """Lock an outer holdout of groups (seeds/wallets) before hyperparameter tuning."""
    uniq = np.unique(groups)
    rng = np.random.default_rng(seed)
    perm = rng.permutation(uniq)
    n_holdout = max(1, int(round(len(uniq) * holdout_frac)))
    holdout_groups = set(perm[:n_holdout].tolist())
    holdout_mask = np.array([g in holdout_groups for g in groups], dtype=bool)
    return ~holdout_mask, holdout_mask


def compute_stratified_metrics(
    y_true: np.ndarray,
    y_score: np.ndarray,
    activity_band: np.ndarray,
    sample_weight: np.ndarray | None = None,
) -> dict[str, dict[str, float]]:
    """Compute overall and per-activity_band PR-AUC, ROC-AUC, and Recall@1%FPR."""
    results: dict[str, dict[str, float]] = {
        "overall": compute_pr_and_roc_auc(y_true, y_score, sample_weight),
    }
    bands = np.asarray(activity_band, dtype=object)
    for band in np.unique(bands):
        mask = bands == band
        if np.sum(mask) < 2 or len(np.unique(y_true[mask])) < 2:
            continue
        w_b = sample_weight[mask] if sample_weight is not None else None
        results[str(band)] = compute_pr_and_roc_auc(y_true[mask], y_score[mask], w_b)
    return results


def check_suspicious_monotonicity(
    scores: np.ndarray,
    min_hop_level: np.ndarray,
) -> dict[str, float]:
    """Validate that predicted risk decreases monotonically with min_hop_level (1..5)."""
    hops = np.asarray(min_hop_level, dtype=float)
    s = np.asarray(scores, dtype=float)
    valid = np.isfinite(hops) & np.isfinite(s) & (hops >= 1) & (hops <= 5)
    if np.sum(valid) < 5 or len(np.unique(hops[valid])) < 2:
        return {"spearman_rho": 0.0, "is_monotone_nonincreasing": 1.0}

    h_v = hops[valid]
    s_v = s[valid]
    # Spearman rank correlation
    h_rank = np.argsort(np.argsort(h_v)).astype(float)
    s_rank = np.argsort(np.argsort(s_v)).astype(float)
    rho = float(np.corrcoef(h_rank, s_rank)[0, 1])
    hop_means = [float(np.mean(s_v[h_v == lvl])) for lvl in sorted(np.unique(h_v))]
    monotone = all(hop_means[i] >= hop_means[i + 1] - 1e-6 for i in range(len(hop_means) - 1))
    return {
        "spearman_rho": rho,
        "is_monotone_nonincreasing": 1.0 if monotone else 0.0,
    }
