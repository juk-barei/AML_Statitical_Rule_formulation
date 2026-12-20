"""Interpretable L2-regularized Logistic Regression and AML evaluation metrics."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import stats
from scipy.optimize import minimize
from scipy.special import expit


@dataclass
class WeightedLogisticRegression:
    """L2-regularized logistic regression fit with L-BFGS-B and sample weights."""

    l2_reg: float = 1e-3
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
            # Mean BCE weighted sum is unit-normalized; keep L2 penalty invariant to sample size and HT weights
            reg = 0.5 * self.l2_reg * float(np.sum(w * w))
            diff = sw * (probs - y_arr)
            grad_w = (X.T @ diff) + (self.l2_reg * w)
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
class _TreeNode:
    """Recursive binary regression tree node for weighted gradient boosting."""

    value: float = 0.0
    feature_idx: int | None = None
    threshold: float | None = None
    left: _TreeNode | None = None
    right: _TreeNode | None = None

    def _predict_into(self, X: np.ndarray, idx: np.ndarray, out: np.ndarray) -> None:
        if self.feature_idx is None or self.threshold is None or self.left is None or self.right is None:
            out[idx] = self.value
            return
        go_left = X[idx, self.feature_idx] <= self.threshold
        if np.any(go_left):
            self.left._predict_into(X, idx[go_left], out)
        if np.any(~go_left):
            self.right._predict_into(X, idx[~go_left], out)

    def predict(self, X: np.ndarray) -> np.ndarray:
        out = np.empty(X.shape[0], dtype=float)
        if X.shape[0] == 0:
            return out
        self._predict_into(X, np.arange(X.shape[0], dtype=np.int32), out)
        return out

    def to_dict(self) -> dict[str, object]:
        if self.feature_idx is None or self.threshold is None or self.left is None or self.right is None:
            return {"value": float(self.value)}
        return {
            "feature_idx": int(self.feature_idx),
            "threshold": float(self.threshold),
            "left": self.left.to_dict(),
            "right": self.right.to_dict(),
        }


def _eval_tree_dict(node: dict[str, object], x_vec: np.ndarray) -> float:
    """Evaluate a serialized recursive tree node on a single feature vector."""
    if "feature_idx" not in node:
        return float(node["value"])  # type: ignore[arg-type]
    branch = node["left"] if x_vec[int(node["feature_idx"])] <= float(node["threshold"]) else node["right"]  # type: ignore[arg-type]
    return _eval_tree_dict(branch, x_vec)  # type: ignore[arg-type]


@dataclass
class WeightedGBDT:
    """Tier-2 gradient-boosted regression trees with sample weights and interaction depth."""

    n_estimators: int = 50
    learning_rate: float = 0.1
    max_depth: int = 3
    l2_reg: float = 1.0
    min_child_weight: float = 1e-3
    max_bins: int = 16
    init_logit_: float = 0.0
    trees_: list[_TreeNode] | None = None

    def _build_tree_binned(
        self,
        bin_cols: list[np.ndarray],
        idx: np.ndarray,
        g: np.ndarray,
        h: np.ndarray,
        cand_thresholds: list[np.ndarray],
        depth: int,
    ) -> _TreeNode:
        g_node = g[idx]
        h_node = h[idx]
        total_g = float(np.sum(g_node))
        total_h = float(np.sum(h_node))
        leaf_val = -total_g / (total_h + self.l2_reg)
        if depth >= self.max_depth or idx.size < 4 or total_h <= 2.0 * self.min_child_weight:
            return _TreeNode(value=leaf_val)

        parent_score = (total_g ** 2) / (total_h + self.l2_reg)
        best_gain = 0.0
        best_feat: int | None = None
        best_bin: int = -1
        best_thr: float | None = None

        for j, thr_j in enumerate(cand_thresholds):
            n_thr = thr_j.size
            if n_thr == 0:
                continue
            b_col = bin_cols[j][idx]
            # Bin n_thr holds values > thr_j[-1] (plus NaNs); bins 0..n_thr-1 correspond to <= thr_j[b]
            hist_g = np.bincount(b_col, weights=g_node, minlength=n_thr + 1)
            hist_h = np.bincount(b_col, weights=h_node, minlength=n_thr + 1)
            cum_g = np.cumsum(hist_g[:n_thr])
            cum_h = np.cumsum(hist_h[:n_thr])
            right_g = total_g - cum_g
            right_h = total_h - cum_h
            valid = (cum_h >= self.min_child_weight) & (right_h >= self.min_child_weight)
            if not np.any(valid):
                continue
            gains = np.where(
                valid,
                (cum_g ** 2) / (cum_h + self.l2_reg) + (right_g ** 2) / (right_h + self.l2_reg) - parent_score,
                -np.inf,
            )
            local_best = int(np.argmax(gains))
            gain = float(gains[local_best])
            if gain > best_gain:
                best_gain = gain
                best_feat = j
                best_bin = local_best
                best_thr = float(thr_j[local_best])

        if best_feat is None or best_thr is None or best_gain <= 1e-7:
            return _TreeNode(value=leaf_val)

        go_left = bin_cols[best_feat][idx] <= best_bin
        left_idx = idx[go_left]
        right_idx = idx[~go_left]
        left_node = self._build_tree_binned(bin_cols, left_idx, g, h, cand_thresholds, depth + 1)
        right_node = self._build_tree_binned(bin_cols, right_idx, g, h, cand_thresholds, depth + 1)
        return _TreeNode(
            value=leaf_val,
            feature_idx=best_feat,
            threshold=best_thr,
            left=left_node,
            right=right_node,
        )

    def fit(
        self,
        X: np.ndarray,
        y: np.ndarray,
        sample_weight: np.ndarray | None = None,
    ) -> WeightedGBDT:
        from src.scripts.statistical_learning.shared.preprocessing import (
            _weighted_quantiles_batch,
        )

        n_samples, n_features = X.shape
        w = np.ones(n_samples, dtype=float) if sample_weight is None else np.asarray(sample_weight, dtype=float)
        w = np.where(np.isfinite(w) & (w > 0.0), w, 0.0)
        n_active = int(np.sum(w > 0.0))
        w_sum = float(np.sum(w))
        if n_active > 0 and w_sum > 0.0:
            # Keep average active sample weight = 1.0 so Hessian L2 reg scales identically in capped and full modes
            w = w * (n_active / w_sum)
        y_f = np.asarray(y, dtype=float)

        pos_w = float(np.sum(w * y_f))
        neg_w = float(np.sum(w * (1.0 - y_f)))
        self.init_logit_ = float(np.log(np.clip(pos_w, 1e-6, None) / np.clip(neg_w, 1e-6, None)))
        raw = np.full(n_samples, self.init_logit_, dtype=float)
        trees: list[_TreeNode] = []

        # Weighted quantile candidate thresholds including upper tail (98th, 99.5th), sorted once per feature
        cand_thresholds: list[np.ndarray] = []
        bin_cols: list[np.ndarray] = []
        qs = np.unique(np.concatenate([np.linspace(0.02, 0.95, max(self.max_bins - 2, 4)), [0.98, 0.995]]))
        for j in range(n_features):
            col = X[:, j]
            finite_mask = np.isfinite(col)
            if not np.any(finite_mask):
                cand_thresholds.append(np.empty(0, dtype=float))
                bin_cols.append(np.empty(0, dtype=np.uint8))
                continue
            vals = col[finite_mask]
            w_vals = w[finite_mask]
            uniq = np.unique(_weighted_quantiles_batch(vals, w_vals, qs))
            cand_thresholds.append(uniq)
            bin_dtype = np.uint8 if uniq.size <= 254 else np.uint16
            bin_cols.append(np.searchsorted(uniq, col, side="left").astype(bin_dtype))

        all_idx = np.arange(n_samples, dtype=np.int32)
        for _ in range(self.n_estimators):
            p = expit(np.clip(raw, -30.0, 30.0))
            g = w * (p - y_f)
            h = w * np.maximum(p * (1.0 - p), 1e-6)
            tree = self._build_tree_binned(bin_cols, all_idx, g, h, cand_thresholds, depth=0)
            if tree.feature_idx is None:
                break
            trees.append(tree)
            raw += self.learning_rate * tree.predict(X)

        self.trees_ = trees
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        raw = np.full(X.shape[0], self.init_logit_, dtype=float)
        if self.trees_:
            for tree in self.trees_:
                raw += self.learning_rate * tree.predict(X)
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
    y: np.ndarray | None = None,
    holdout_frac: float = 0.2,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray]:
    """Lock an outer holdout of groups (seeds/wallets), stratified by class when ``y`` is given."""
    rng = np.random.default_rng(seed)
    if y is None:
        uniq = np.unique(groups)
        if len(uniq) < 2:
            return np.ones(len(groups), dtype=bool), np.zeros(len(groups), dtype=bool)
        perm = rng.permutation(uniq)
        n_holdout = min(len(uniq) - 1, max(1, round(len(uniq) * holdout_frac)))
        holdout_groups = set(perm[:n_holdout].tolist())
    else:
        group_max_y: dict[object, int] = {}
        for g, yi in zip(groups, y):
            yi_i = int(yi)
            if g not in group_max_y or yi_i > group_max_y[g]:
                group_max_y[g] = yi_i
        holdout_groups = set()
        for cls_val in (0, 1):
            cls_groups = np.array([g for g, cls in group_max_y.items() if cls == cls_val], dtype=object)
            if cls_groups.size < 2:
                continue
            perm = rng.permutation(cls_groups)
            n_h = min(cls_groups.size - 1, max(1, round(cls_groups.size * holdout_frac)))
            holdout_groups.update(perm[:n_h].tolist())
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
    # Tie-averaged Spearman rank correlation (critical because min_hop_level has 5 discrete values)
    res = stats.spearmanr(h_v, s_v)
    rho_raw = float(res.statistic)  # type: ignore[attr-defined]
    rho = 0.0 if not np.isfinite(rho_raw) else rho_raw
    hop_means = [float(np.mean(s_v[h_v == lvl])) for lvl in sorted(np.unique(h_v))]
    monotone = all(hop_means[i] >= hop_means[i + 1] - 1e-6 for i in range(len(hop_means) - 1))
    return {
        "spearman_rho": rho,
        "is_monotone_nonincreasing": 1.0 if monotone else 0.0,
    }


def export_ml_model(
    pre: object,
    glm: WeightedLogisticRegression,
    gbdt: WeightedGBDT | None = None,
    *,
    platt_slope: float = 1.0,
    platt_intercept: float = 0.0,
    gbdt_platt_slope: float = 1.0,
    gbdt_platt_intercept: float = 0.0,
) -> dict[str, object]:
    """Serialize FoldPreprocessor + Tier-1 GLM + Tier-2 GBDT + Platt calibration for web serving."""
    assert glm.weights_ is not None
    flag_means = getattr(pre, "flag_means_", None)
    flag_stds = getattr(pre, "flag_stds_", None)
    derived_means = getattr(pre, "derived_means_", None)
    derived_stds = getattr(pre, "derived_stds_", None)
    artifact: dict[str, object] = {
        "schema_version": 2,
        "model_type": "ml_tier1_glm_and_tier2_gbdt",
        "preprocessor": {
            "continuous_cols": list(pre.continuous_cols),  # type: ignore[attr-defined]
            "flag_cols": list(pre.flag_cols),  # type: ignore[attr-defined]
            "feature_names": list(pre.feature_names),  # type: ignore[attr-defined]
            "clip_low": [float(v) for v in pre.clip_low_],  # type: ignore[attr-defined]
            "clip_high": [float(v) for v in pre.clip_high_],  # type: ignore[attr-defined]
            "medians": [float(v) for v in pre.medians_],  # type: ignore[attr-defined]
            "means": [float(v) for v in pre.means_],  # type: ignore[attr-defined]
            "stds": [float(v) for v in pre.stds_],  # type: ignore[attr-defined]
            "flag_means": [float(v) for v in flag_means] if flag_means is not None else [],
            "flag_stds": [float(v) for v in flag_stds] if flag_stds is not None else [],
            "derived_means": [float(v) for v in derived_means] if derived_means is not None else [],
            "derived_stds": [float(v) for v in derived_stds] if derived_stds is not None else [],
        },
        "glm": {
            "weights": [float(w) for w in glm.weights_],
            "intercept": float(glm.intercept_),
        },
        "platt_calibration": {"slope": float(platt_slope), "intercept": float(platt_intercept)},
    }
    if gbdt is not None and gbdt.trees_ is not None:
        artifact["gbdt"] = {
            "init_logit": float(gbdt.init_logit_),
            "learning_rate": float(gbdt.learning_rate),
            "max_depth": int(gbdt.max_depth),
            "trees": [t.to_dict() for t in gbdt.trees_],
            "platt_calibration": {"slope": float(gbdt_platt_slope), "intercept": float(gbdt_platt_intercept)},
        }
    return artifact


def predict_wallet_from_ml_model(
    features: dict[str, object],
    artifact: dict[str, object],
    *,
    tier: str = "glm",
) -> float:
    """Score a single wallet feature dict using an exported ml_model.json."""
    prep = artifact["preprocessor"]  # type: ignore[index]
    cont_cols: list[str] = prep["continuous_cols"]  # type: ignore[index]
    flag_cols: list[str] = prep["flag_cols"]  # type: ignore[index]
    clip_low: list[float] = prep["clip_low"]  # type: ignore[index]
    clip_high: list[float] = prep["clip_high"]  # type: ignore[index]
    medians: list[float] = prep["medians"]  # type: ignore[index]
    means: list[float] = prep["means"]  # type: ignore[index]
    stds: list[float] = prep["stds"]  # type: ignore[index]

    from src.scripts.statistical_learning.shared.preprocessing import (
        coerce_finite_float,
        resolve_activity_band,
    )

    imputed = np.zeros(len(cont_cols), dtype=float)
    for j, col in enumerate(cont_cols):
        val = coerce_finite_float(features.get(col, medians[j]), float(medians[j]))
        imputed[j] = float(np.clip(val, clip_low[j], clip_high[j]))
    scaled = (imputed - np.asarray(means, dtype=float)) / np.asarray(stds, dtype=float)
    flags = np.array([coerce_finite_float(features.get(c), 0.0) for c in flag_cols], dtype=float)
    flag_means = prep.get("flag_means", [])  # type: ignore[attr-defined]
    flag_stds = prep.get("flag_stds", [])  # type: ignore[attr-defined]
    if flag_means and flag_stds:
        flags = (flags - np.asarray(flag_means, dtype=float)) / np.asarray(flag_stds, dtype=float)

    col_idx = {c: i for i, c in enumerate(cont_cols)}
    jacc = imputed[col_idx["jaccard_index"]] if "jaccard_index" in col_idx else 0.0
    lt = imputed[col_idx["log1p_tx_lifetime_days"]] if "log1p_tx_lifetime_days" in col_idx else 0.0
    cv_all = imputed[col_idx["log1p_cv_delta_t_all"]] if "log1p_cv_delta_t_all" in col_idx else 0.0
    band = resolve_activity_band(features)
    b2 = 1.0 if band == "tx_2_4" else 0.0
    b5 = 1.0 if band == "tx_5_19" else 0.0
    b20 = 1.0 if band == "tx_20_plus" else 0.0
    derived = np.array([1.0 if jacc > 0.0 else 0.0, b2, b5, b20, b2 * lt, b5 * lt, b20 * lt, b5 * cv_all, b20 * cv_all], dtype=float)
    derived_means = prep.get("derived_means", [])  # type: ignore[attr-defined]
    derived_stds = prep.get("derived_stds", [])  # type: ignore[attr-defined]
    if derived_means and derived_stds:
        derived = (derived - np.asarray(derived_means, dtype=float)) / np.asarray(derived_stds, dtype=float)
    x_vec = np.concatenate([scaled, flags, derived])

    if tier == "gbdt" and "gbdt" in artifact:
        g = artifact["gbdt"]  # type: ignore[index]
        raw = float(g["init_logit"])  # type: ignore[index]
        lr = float(g["learning_rate"])  # type: ignore[index]
        for tree in g["trees"]:  # type: ignore[index]
            raw += lr * _eval_tree_dict(tree, x_vec)
        raw_prob = float(expit(np.clip(raw, -30.0, 30.0)))
        cal_g = g.get("platt_calibration", {"slope": 1.0, "intercept": 0.0})  # type: ignore[attr-defined]
        p_clip = float(np.clip(raw_prob, 1e-6, 1.0 - 1e-6))
        cal_logit = float(cal_g["slope"]) * float(np.log(p_clip / (1.0 - p_clip))) + float(cal_g["intercept"])  # type: ignore[index]
        return float(expit(np.clip(cal_logit, -30.0, 30.0)))

    glm = artifact["glm"]  # type: ignore[index]
    w = np.asarray(glm["weights"], dtype=float)  # type: ignore[index]
    raw_logit = float(x_vec @ w + float(glm["intercept"]))  # type: ignore[index]
    raw_prob = float(expit(np.clip(raw_logit, -30.0, 30.0)))
    cal = artifact["platt_calibration"]  # type: ignore[index]
    p_clip = float(np.clip(raw_prob, 1e-6, 1.0 - 1e-6))
    cal_logit = float(cal["slope"]) * float(np.log(p_clip / (1.0 - p_clip))) + float(cal["intercept"])  # type: ignore[index]
    return float(expit(np.clip(cal_logit, -30.0, 30.0)))
