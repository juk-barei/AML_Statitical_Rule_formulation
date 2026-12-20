"""Hong score fitting, calibration, operating points, and seed-cluster deltas."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from src.scripts.statistical_learning.ml.model import (
    WeightedLogisticRegression,
    compute_pr_and_roc_auc,
    out_of_fold_platt_calibrate,
)

OPERATING_BETAS: tuple[tuple[float, str], ...] = (
    (0.5, "high"),
    (1.0, "medium"),
    (2.0, "low"),
)


def fit_logistic(X: np.ndarray, y: np.ndarray, weights: np.ndarray, l2_reg: float) -> WeightedLogisticRegression:
    return WeightedLogisticRegression(l2_reg=l2_reg).fit(X, y, sample_weight=weights)


def calibrate_oof(oof_probs: np.ndarray, y: np.ndarray, folds: np.ndarray, weights: np.ndarray) -> np.ndarray:
    return out_of_fold_platt_calibrate(oof_probs, y, folds, sample_weight=weights)


def threshold_curve(y: np.ndarray, probs: np.ndarray, weights: np.ndarray, beta: float) -> pd.DataFrame:
    """Weighted precision/recall/F-β at every unique score threshold (descending)."""
    yy = np.asarray(y, dtype=float)
    p = np.asarray(probs, dtype=float)
    w = np.asarray(weights, dtype=float)
    order = np.argsort(-p, kind="mergesort")
    p, yy, w = p[order], yy[order], w[order]
    distinct = np.where(np.diff(p) != 0.0)[0]
    idx = np.r_[distinct, p.size - 1]
    tp = np.cumsum(w * yy)[idx]
    fp = np.cumsum(w * (1.0 - yy))[idx]
    fn = float(np.sum(w * yy)) - tp
    precision = tp / np.maximum(tp + fp, 1e-12)
    recall = tp / np.maximum(tp + fn, 1e-12)
    b2 = float(beta) ** 2
    denom = b2 * precision + recall
    fbeta = np.where(denom > 0, (1.0 + b2) * precision * recall / np.maximum(denom, 1e-12), 0.0)
    total_w = float(np.sum(w))
    return pd.DataFrame(
        {
            "threshold": p[idx],
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": precision,
            "recall": recall,
            "fbeta": fbeta,
            "alert_rate": (tp + fp) / max(total_w, 1e-12),
        }
    )


def threshold_metrics(y: np.ndarray, probs: np.ndarray, weights: np.ndarray, beta: float, threshold: float) -> dict[str, float]:
    p = np.asarray(probs, dtype=float)
    yy = np.asarray(y, dtype=float)
    w = np.asarray(weights, dtype=float)
    ind = (p >= float(threshold)).astype(float)
    tp = float(np.sum(w * ind * yy))
    fp = float(np.sum(w * ind * (1.0 - yy)))
    fn = float(np.sum(w * (1.0 - ind) * yy))
    precision = tp / (tp + fp) if tp + fp > 0 else 0.0
    recall = tp / (tp + fn) if tp + fn > 0 else 0.0
    b2 = float(beta) ** 2
    denom = b2 * precision + recall
    fbeta = ((1.0 + b2) * precision * recall / denom) if denom > 0 else 0.0
    return {
        "threshold": float(threshold),
        "precision": precision,
        "recall": recall,
        "fbeta": fbeta,
        "alert_rate": float(np.sum(w * ind) / max(float(np.sum(w)), 1e-12)),
    }


def select_threshold(y: np.ndarray, probs: np.ndarray, weights: np.ndarray, beta: float) -> dict[str, float]:
    curve = threshold_curve(y, probs, weights, beta)
    if curve.empty:
        return {"threshold": 1.0, "precision": 0.0, "recall": 0.0, "fbeta": 0.0, "alert_rate": 0.0}
    row = curve.sort_values(["fbeta", "recall", "precision", "threshold"], ascending=[False, False, False, False]).iloc[0]
    return {k: float(row[k]) for k in ("threshold", "precision", "recall", "fbeta", "alert_rate")}


def cross_fitted_operating(
    y: np.ndarray,
    probs: np.ndarray,
    folds: np.ndarray,
    weights: np.ndarray,
) -> dict[str, dict[str, float]]:
    """Select each threshold on other folds' OOF, evaluate on the held-out fold."""
    out: dict[str, dict[str, float]] = {}
    yy = np.asarray(y, dtype=float)
    p = np.asarray(probs, dtype=float)
    w = np.asarray(weights, dtype=float)
    for beta, label in OPERATING_BETAS:
        fold_thresholds: list[float] = []
        counts = {"tp": 0.0, "fp": 0.0, "fn": 0.0}
        for fold in np.unique(folds):
            val = folds == fold
            tr = ~val
            sel = select_threshold(yy[tr], p[tr], w[tr], beta)
            fold_thresholds.append(sel["threshold"])
            ind = (p[val] >= sel["threshold"]).astype(float)
            counts["tp"] += float(np.sum(w[val] * ind * yy[val]))
            counts["fp"] += float(np.sum(w[val] * ind * (1.0 - yy[val])))
            counts["fn"] += float(np.sum(w[val] * (1.0 - ind) * yy[val]))
        tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
        precision = tp / (tp + fp) if tp + fp > 0 else 0.0
        recall = tp / (tp + fn) if tp + fn > 0 else 0.0
        b2 = float(beta) ** 2
        denom = b2 * precision + recall
        fbeta = ((1.0 + b2) * precision * recall / denom) if denom > 0 else 0.0
        out[label] = {
            "beta": float(beta),
            "threshold": float(np.median(fold_thresholds)),
            "fold_thresholds": [float(t) for t in fold_thresholds],
            "precision": float(precision),
            "recall": float(recall),
            "fbeta": float(fbeta),
            "alert_rate": float((tp + fp) / max(float(np.sum(w)), 1e-12)),
        }
    # Enforce high >= medium >= low so tiers are monotone even under finite-sample noise.
    order = ["high", "medium", "low"]
    vals = sorted((out[k]["threshold"] for k in order), reverse=True)
    for key, val in zip(order, vals, strict=True):
        out[key]["threshold"] = float(val)
    return out


def _metric_pair(y: np.ndarray, probs_a: np.ndarray, probs_b: np.ndarray, weights: np.ndarray) -> tuple[float, float, float, float]:
    a = compute_pr_and_roc_auc(y, probs_a, sample_weight=weights)
    b = compute_pr_and_roc_auc(y, probs_b, sample_weight=weights)
    return (
        float(a["pr_auc"] - b["pr_auc"]),
        float(a["recall_at_1pct_fpr"] - b["recall_at_1pct_fpr"]),
        float(a["pr_auc"]),
        float(b["pr_auc"]),
    )


def _cluster_subset(
    groups: np.ndarray,
    max_rows: int,
    seed: int,
) -> np.ndarray:
    """Indices of a random whole-cluster subset no larger than ``max_rows`` (for bootstrap only)."""
    uniq = np.unique(groups)
    if len(groups) <= max_rows or len(uniq) == 0:
        return np.arange(len(groups))
    rng = np.random.default_rng(seed)
    perm = rng.permutation(uniq)
    counts = {g: int(np.sum(groups == g)) for g in uniq}
    chosen: list[Any] = []
    total = 0
    for g in perm:
        if total + counts[g] > max_rows and chosen:
            break
        chosen.append(g)
        total += counts[g]
    mask = np.isin(groups, chosen)
    return np.flatnonzero(mask)


def bootstrap_delta(
    y: np.ndarray,
    probs_a: np.ndarray,
    probs_b: np.ndarray,
    groups: np.ndarray,
    weights: np.ndarray,
    *,
    n_boot: int = 200,
    seed: int = 42,
    max_rows: int = 200_000,
) -> dict[str, float | bool]:
    """Seed-cluster bootstrap CI for ΔPR-AUC and ΔRecall@1%FPR (A − B)."""
    yy = np.asarray(y, dtype=float)
    pa = np.asarray(probs_a, dtype=float)
    pb = np.asarray(probs_b, dtype=float)
    w = np.asarray(weights, dtype=float)
    g = np.asarray(groups, dtype=object)
    if n_boot <= 0 or yy.size == 0:
        return {
            "delta_pr_auc": float("nan"),
            "delta_pr_ci_low": float("nan"),
            "delta_pr_ci_high": float("nan"),
            "delta_recall_1pct_fpr": float("nan"),
            "delta_recall_ci_low": float("nan"),
            "delta_recall_ci_high": float("nan"),
            "approximate": True,
            "n_boot": 0,
        }
    approximate = bool(len(yy) > max_rows)
    idx_pool = _cluster_subset(g, max_rows, seed) if approximate else np.arange(len(yy))
    yy, pa, pb, w, g = yy[idx_pool], pa[idx_pool], pb[idx_pool], w[idx_pool], g[idx_pool]
    point_pr, point_rec, _, _ = _metric_pair(yy, pa, pb, w)
    uniq = np.unique(g)
    group_idx = {key: np.flatnonzero(g == key) for key in uniq}
    rng = np.random.default_rng(seed)
    boot_pr = np.empty(n_boot, dtype=float)
    boot_rec = np.empty(n_boot, dtype=float)
    for b in range(n_boot):
        pick = rng.integers(0, len(uniq), size=len(uniq))
        indices = np.concatenate([group_idx[uniq[i]] for i in pick])
        dpr, drec, _, _ = _metric_pair(yy[indices], pa[indices], pb[indices], w[indices])
        boot_pr[b] = dpr
        boot_rec[b] = drec
    pr_lo, pr_hi = np.nanpercentile(boot_pr, [2.5, 97.5])
    rec_lo, rec_hi = np.nanpercentile(boot_rec, [2.5, 97.5])
    return {
        "delta_pr_auc": point_pr,
        "delta_pr_ci_low": float(pr_lo),
        "delta_pr_ci_high": float(pr_hi),
        "delta_recall_1pct_fpr": point_rec,
        "delta_recall_ci_low": float(rec_lo),
        "delta_recall_ci_high": float(rec_hi),
        "approximate": approximate,
        "n_boot": int(n_boot),
    }


def fold_delta(
    y: np.ndarray,
    probs_a: np.ndarray,
    probs_b: np.ndarray,
    folds: np.ndarray,
    weights: np.ndarray,
) -> dict[str, float]:
    """Fold-level Δ metrics, used when bootstrap is disabled (full mode)."""
    pr, rec = [], []
    for fold in np.unique(folds):
        mask = folds == fold
        if len(np.unique(y[mask])) < 2:
            continue
        a = compute_pr_and_roc_auc(y[mask], probs_a[mask], sample_weight=weights[mask])
        b = compute_pr_and_roc_auc(y[mask], probs_b[mask], sample_weight=weights[mask])
        pr.append(float(a["pr_auc"] - b["pr_auc"]))
        rec.append(float(a["recall_at_1pct_fpr"] - b["recall_at_1pct_fpr"]))
    return {
        "fold_delta_pr_auc_mean": float(np.mean(pr)) if pr else float("nan"),
        "fold_delta_pr_auc_sd": float(np.std(pr)) if pr else float("nan"),
        "fold_delta_pr_auc_positive": int(sum(v > 0 for v in pr)),
        "fold_delta_recall_mean": float(np.mean(rec)) if rec else float("nan"),
        "fold_delta_recall_positive": int(sum(v > 0 for v in rec)),
        "n_folds": len(pr),
    }
