"""Signed indicator/cutoff construction for the Hong H1/H3 score.

H1 is a **learned long-hold** indicator on ``avg_hold`` (opposite S1's ``≤15m``).
H3 is a **band-conditioned lifetime topology proxy** on ``in_degree_usdt`` — not
the 1.5 h S3 rule. Activity-band one-hot columns are included in every design as
an adjustment, so a rule is not rewarded for raw activity.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd

from src.scripts.statistical_learning.shared.preprocessing import ACTIVITY_BANDS

H3_VARIABLE = "in_degree_usdt"
H1_VARIABLE = "avg_hold"
DEFAULT_BETA = 1.0
MIN_POSITIVES = 20


def _finite(values: Any) -> np.ndarray:
    return pd.to_numeric(pd.Series(values), errors="coerce").to_numpy(dtype=float)


def _weighted_quantile(values: np.ndarray, weights: np.ndarray, q: float) -> float:
    finite = np.isfinite(values) & np.isfinite(weights) & (weights > 0.0)
    v = values[finite]
    w = weights[finite]
    if v.size == 0:
        return float("nan")
    order = np.argsort(v, kind="mergesort")
    v, w = v[order], w[order]
    cum = np.cumsum(w)
    total = float(cum[-1])
    if total <= 0.0:
        return float("nan")
    target = float(q) * total
    idx = int(np.searchsorted(cum, target, side="left"))
    return float(v[min(max(idx, 0), v.size - 1)])


def _candidate_cutoffs(values: np.ndarray, weights: np.ndarray) -> np.ndarray:
    qs = np.linspace(0.05, 0.95, 19)
    cuts = [_weighted_quantile(values, weights, float(q)) for q in qs]
    cuts = [c for c in cuts if np.isfinite(c)]
    if not cuts:
        return np.empty(0, dtype=float)
    return np.unique(np.asarray(cuts, dtype=float))


def weighted_auc(values: np.ndarray, y: np.ndarray, weights: np.ndarray) -> float:
    """Weighted AUC of ``values`` for ``y == 1`` (ties get half credit)."""
    v = np.asarray(values, dtype=float)
    yy = np.asarray(y, dtype=float)
    w = np.asarray(weights, dtype=float)
    mask = np.isfinite(v) & np.isfinite(w) & (w > 0)
    v, yy, w = v[mask], yy[mask], w[mask]
    pos_total = float(np.sum(w * yy))
    neg_total = float(np.sum(w * (1.0 - yy)))
    if v.size == 0 or pos_total <= 0 or neg_total <= 0:
        return float("nan")
    order = np.argsort(v, kind="mergesort")
    v, yy, w = v[order], yy[order], w[order]
    starts = np.r_[0, np.flatnonzero(np.diff(v) != 0) + 1]
    ends = np.r_[starts[1:], v.size]
    neg_below = 0.0
    auc_sum = 0.0
    for lo, hi in zip(starts, ends, strict=True):
        wg = w[lo:hi]
        yg = yy[lo:hi]
        pos_w = float(np.sum(wg * yg))
        neg_w = float(np.sum(wg * (1.0 - yg)))
        auc_sum += pos_w * (neg_below + 0.5 * neg_w)
        neg_below += neg_w
    return float(auc_sum / (pos_total * neg_total))


def binary_metrics(indicator: np.ndarray, y: np.ndarray, weights: np.ndarray, beta: float) -> dict[str, float]:
    ind = np.asarray(indicator, dtype=float)
    yy = np.asarray(y, dtype=float)
    w = np.asarray(weights, dtype=float)
    tp = float(np.sum(w * ind * yy))
    fp = float(np.sum(w * ind * (1.0 - yy)))
    fn = float(np.sum(w * (1.0 - ind) * yy))
    precision = tp / (tp + fp) if tp + fp > 0 else 0.0
    recall = tp / (tp + fn) if tp + fn > 0 else 0.0
    b2 = float(beta) ** 2
    denom = b2 * precision + recall
    fbeta = ((1.0 + b2) * precision * recall / denom) if denom > 0 else 0.0
    return {"precision": precision, "recall": recall, "fbeta": fbeta}


def indicator(values: Any, spec: dict[str, Any]) -> np.ndarray:
    """Apply a signed cutoff; missing/NaN never passes."""
    v = _finite(values)
    sign = spec.get("sign", ">=")
    cutoff = float(spec["cutoff"])
    with np.errstate(invalid="ignore"):
        raw = v >= cutoff if sign == ">=" else v <= cutoff
    return (np.isfinite(v) & raw).astype(float)


def select_sign_cutoff(
    values: Any,
    y: np.ndarray,
    weights: np.ndarray,
    *,
    beta: float = DEFAULT_BETA,
    sign_choices: Sequence[str] = (">=", "<="),
    min_positives: int = MIN_POSITIVES,
    min_auc: float = 0.5,
    variable: str = "",
) -> dict[str, Any] | None:
    """Choose sign + cutoff maximizing weighted F-β inside the provided rows."""
    v = _finite(values)
    yy = np.asarray(y, dtype=float)
    w = np.asarray(weights, dtype=float)
    valid = np.isfinite(v) & np.isfinite(w) & (w > 0.0)
    v, yy, w = v[valid], yy[valid], w[valid]
    if v.size < 2 or float(yy.sum()) < float(min_positives) or float((1.0 - yy).sum()) < float(min_positives):
        return None
    candidates = _candidate_cutoffs(v, w)
    if candidates.size == 0:
        return None
    auc_ge = weighted_auc(v, yy, w)
    auc_le = 1.0 - auc_ge if np.isfinite(auc_ge) else float("nan")
    best: dict[str, Any] | None = None
    for sign in sign_choices:
        for cutoff in candidates:
            ind = (v >= cutoff) if sign == ">=" else (v <= cutoff)
            n_flag = int(ind.sum())
            if n_flag == 0 or n_flag == v.size:
                continue
            m = binary_metrics(ind.astype(float), yy, w, beta)
            spec_auc = float(auc_ge if sign == ">=" else auc_le)
            if not np.isfinite(spec_auc) or spec_auc < float(min_auc):
                continue
            spec = {
                "variable": variable,
                "sign": str(sign),
                "cutoff": float(cutoff),
                "fbeta": float(m["fbeta"]),
                "precision": float(m["precision"]),
                "recall": float(m["recall"]),
                "auc": float(auc_ge if sign == ">=" else auc_le),
                "n_positives": int(np.sum(yy)),
                "n_total": int(v.size),
            }
            key = (spec["fbeta"], spec["recall"], spec["precision"])
            if best is None or key > (best["fbeta"], best["recall"], best["precision"]):
                best = spec
    return best


def select_banded_h3(
    df: pd.DataFrame,
    y: np.ndarray,
    weights: np.ndarray,
    *,
    variable: str = H3_VARIABLE,
    beta: float = DEFAULT_BETA,
    min_positives: int = MIN_POSITIVES,
    min_auc: float = 0.5,
) -> dict[str, dict[str, Any]]:
    """Per-activity-band lifetime H3 proxy specs, with pooled fallback."""
    bands = df["activity_band"].astype(str).to_numpy()
    pooled = select_sign_cutoff(
        df[variable], y, weights, beta=beta, min_positives=min_positives, min_auc=min_auc, variable=variable
    )
    specs: dict[str, dict[str, Any]] = {}
    for band in ACTIVITY_BANDS:
        mask = bands == band
        spec = select_sign_cutoff(
            df.loc[mask, variable],
            y[mask],
            weights[mask],
            beta=beta,
            min_positives=min_positives,
            min_auc=min_auc,
            variable=variable,
        )
        if spec is not None:
            spec = {**spec, "source": "band"}
        elif pooled is not None:
            spec = {**pooled, "source": "pooled"}
        else:
            continue
        specs[band] = spec
    return specs


def activity_matrix(df: pd.DataFrame) -> tuple[np.ndarray, list[str]]:
    bands = df["activity_band"].astype(str).to_numpy()
    cols = [(bands == band).astype(float) for band in ACTIVITY_BANDS]
    return np.column_stack(cols), [f"band:{b}" for b in ACTIVITY_BANDS]


def build_design(
    df: pd.DataFrame,
    *,
    h1_spec: dict[str, Any] | None,
    h3_specs: dict[str, dict[str, Any]] | None,
) -> tuple[np.ndarray, list[str]]:
    """Design = activity-band one-hot [+ H1 indicator] [+ H3 indicator per band]."""
    x_act, names = activity_matrix(df)
    blocks = [x_act]
    if h1_spec is not None:
        blocks.append(indicator(df[H1_VARIABLE], h1_spec).reshape(-1, 1))
        names = [*names, "rule:h1_long_hold"]
    if h3_specs is not None:
        bands = df["activity_band"].astype(str).to_numpy()
        for band in ACTIVITY_BANDS:
            spec = h3_specs.get(band)
            in_band = bands == band
            if spec is None:
                blocks.append(np.zeros((len(df), 1), dtype=float))
            else:
                # Band-conditioned: a band's cutoff only applies inside that activity band.
                blocks.append((indicator(df[H3_VARIABLE], spec) * in_band).reshape(-1, 1))
            names = [*names, f"rule:h3_proxy:{band}"]
    return np.column_stack(blocks), names
