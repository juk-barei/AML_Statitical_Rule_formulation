"""Combined Phase-1 rule score for H1/H3/H2/H4/H6 (web-app serving artifact).

H1 = learned long-hold indicator; H3 = banded lifetime topology proxy (not S3);
H2/H4/H6 = Hok rule-based indicators with fixed thresholds; H5 = separate d<=2 rule.
Hok's Phase-2 ML track is intentionally excluded.
"""
from __future__ import annotations

import argparse
import json
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.special import expit

from src.scripts.config import STATISTICAL_LEARNING_OUTPUT_DIR
from src.scripts.eda._shared.snapshot_io import (
    TransformedSnapshot,
    load_transformed_snapshot,
)
from src.scripts.output_utils import (
    append_csv_rows,
    get_artifact_output_path,
    get_tabular_output_path,
    set_overwrite_outputs,
    with_user_metadata,
)
from src.scripts.statistical_learning.combined.data import load_combined_frame
from src.scripts.statistical_learning.combined.rules import (
    build_combined_design,
    load_hok_scorer,
    model_feature_indices,
    select_combined_specs,
)
from src.scripts.statistical_learning.combined.score import MODEL_NAMES, fit_model
from src.scripts.statistical_learning.hong.rules import ACTIVITY_BANDS, H3_VARIABLE
from src.scripts.statistical_learning.hong.score import (
    calibrate_oof,
    cross_fitted_operating,
    fit_logistic,
    fold_delta,
)
from src.scripts.statistical_learning.ml.model import (
    PlattCalibrator,
    compute_pr_and_roc_auc,
    compute_stratified_metrics,
)
from src.scripts.statistical_learning.shared.preprocessing import (
    coerce_finite_float,
    resolve_activity_band,
    stratified_group_kfold_indices,
)


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (np.floating, float)):
        out = float(value)
        return out if math.isfinite(out) else None
    if isinstance(value, (np.integer,)):
        return int(value)
    return value


def _finite(value: object) -> float:
    try:
        out = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return float("nan")
    return out if np.isfinite(out) else float("nan")


def _fit_fold(
    train: pd.DataFrame,
    valid: pd.DataFrame,
    y_tr: np.ndarray,
    w_tr: np.ndarray,
    hok_scorer: Any,
    *,
    l2_reg: float,
) -> tuple[dict[str, Any], dict[str, np.ndarray], dict[str, tuple[np.ndarray, list[str]]]]:
    h1, h3 = select_combined_specs(train, y_tr, w_tr)
    X_tr, names = build_combined_design(train, h1, h3, hok_scorer)
    X_va, _ = build_combined_design(valid, h1, h3, hok_scorer)
    probs: dict[str, np.ndarray] = {}
    fitted: dict[str, tuple[np.ndarray, list[str]]] = {}
    for model in MODEL_NAMES:
        cols = model_feature_indices(names, model)
        clf, p_va = fit_model(X_tr[:, cols], y_tr, w_tr, X_va[:, cols], l2_reg=l2_reg)
        probs[model] = p_va
        fitted[model] = (
            clf.weights_.copy() if clf.weights_ is not None else np.zeros(len(cols)),
            [names[i] for i in cols],
        )
    return {"h1": h1, "h3": h3}, probs, fitted


def _weight_rows(model: str, names: list[str], weight_mat: list[np.ndarray]) -> list[dict[str, Any]]:
    if not weight_mat or not names:
        return []
    arr = np.vstack(weight_mat)
    return [
        {"model": model, "feature": name, "mean_weight": float(np.mean(arr[:, i])), "std_weight": float(np.std(arr[:, i]))}
        for i, name in enumerate(names)
    ]


def _pr_curve(y: np.ndarray, probs: np.ndarray, weights: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    yy = np.asarray(y, dtype=float)
    p = np.asarray(probs, dtype=float)
    w = np.asarray(weights, dtype=float)
    order = np.argsort(-p, kind="mergesort")
    p, yy, w = p[order], yy[order], w[order]
    idx = np.r_[np.where(np.diff(p) != 0.0)[0], p.size - 1]
    tp = np.cumsum(w * yy)[idx]
    fp = np.cumsum(w * (1.0 - yy))[idx]
    fn = float(np.sum(w * yy)) - tp
    precision = tp / np.maximum(tp + fp, 1e-12)
    recall = tp / np.maximum(tp + fn, 1e-12)
    return np.r_[0.0, recall], np.r_[1.0, precision]


def _plot(y: np.ndarray, probs: dict[str, np.ndarray], weights: np.ndarray, out_path: Path, chosen: str) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.6))
    for name, p in probs.items():
        rec, prec = _pr_curve(y, p, weights)
        axes[0].plot(rec, prec, label=name)
    axes[0].set_xlabel("Recall")
    axes[0].set_ylabel("Precision")
    axes[0].set_title("Combined Phase-1 score OOF precision–recall")
    axes[0].legend(fontsize=8)
    axes[0].grid(alpha=0.25)

    p = probs[chosen]
    bins = np.linspace(0.0, 1.0, 11)
    mids, frac, weights_bin = [], [], []
    yy = np.asarray(y, dtype=float)
    ww = np.asarray(weights, dtype=float)
    for i in range(10):
        mask = (p >= bins[i]) & (p < bins[i + 1] if i < 9 else p <= bins[i + 1])
        if np.any(mask):
            mids.append(float(np.average(p[mask], weights=ww[mask])))
            frac.append(float(np.average(yy[mask], weights=ww[mask])))
            weights_bin.append(float(np.sum(ww[mask])))
    axes[1].plot([0, 1], [0, 1], linestyle="--", linewidth=1)
    if mids:
        axes[1].scatter(mids, frac, s=np.clip(np.asarray(weights_bin) / max(sum(weights_bin), 1e-12) * 500, 8, 80))
    axes[1].set_xlabel("Mean predicted probability")
    axes[1].set_ylabel("Observed illicit rate")
    axes[1].set_title("Calibration (combined score)")
    axes[1].grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(out_path, dpi=170)
    plt.close(fig)


def run_combined(
    *,
    snapshot: TransformedSnapshot | None = None,
    mode: str = "capped",
    max_per_cohort: int = 50_000,
    artifact_path: Path | None = None,
    rule_config_path: Path | None = None,
    output_dir: Path | None = None,
    seed: int = 42,
    k_folds: int = 5,
    l2_reg: float = 1e-3,
    verbose: bool = True,
) -> dict[str, Any]:
    snapshot = snapshot if snapshot is not None else load_transformed_snapshot()
    base = Path(output_dir) if output_dir is not None else (STATISTICAL_LEARNING_OUTPUT_DIR / "combined")
    out_dir = base if base.name == mode else base / mode
    out_dir.mkdir(parents=True, exist_ok=True)

    hok_scorer, hok_meta = load_hok_scorer(mode, rule_config_path)
    data = load_combined_frame(
        snapshot,
        mode=mode,
        max_per_cohort=max_per_cohort,
        artifact_path=artifact_path,
        seed=seed,
        verbose=verbose,
    )
    df = data["frame"]
    y = data["y"]
    w = data["weights"]
    folds = stratified_group_kfold_indices(df, y, k_folds=k_folds, seed=seed)

    oof = {name: np.zeros(len(df), dtype=float) for name in MODEL_NAMES}
    fold_specs: list[dict[str, Any]] = []
    fold_weights: dict[str, list[np.ndarray]] = {name: [] for name in MODEL_NAMES}
    fold_names: dict[str, list[str]] = {}
    for fold in range(k_folds):
        val = folds == fold
        tr = ~val
        specs, probs, fitted = _fit_fold(
            df.loc[tr], df.loc[val], y[tr], w[tr], hok_scorer, l2_reg=l2_reg
        )
        fold_specs.append({"fold": fold, **specs})
        for name in MODEL_NAMES:
            oof[name][val] = probs[name]
            weight_vec, names = fitted[name]
            fold_weights[name].append(weight_vec)
            fold_names[name] = names

    calibrated = {name: calibrate_oof(oof[name], y, folds, w) for name in MODEL_NAMES}
    metrics = {name: compute_pr_and_roc_auc(y, calibrated[name], sample_weight=w) for name in MODEL_NAMES}
    fold_deltas = {
        "combined_vs_hong": fold_delta(y, calibrated["combined"], calibrated["hong"], folds, w),
        "combined_vs_hok_rule": fold_delta(y, calibrated["combined"], calibrated["hok_rule"], folds, w),
    }

    h1_final, h3_final = select_combined_specs(df, y, w)
    X_final, names = build_combined_design(df, h1_final, h3_final, hok_scorer)
    final_model = fit_logistic(X_final, y, w, l2_reg)
    chosen_oof = calibrated["combined"]
    final_platt = PlattCalibrator().fit(oof["combined"], y, sample_weight=w)
    operating = cross_fitted_operating(y, chosen_oof, folds, w)

    weights = final_model.weights_ if final_model.weights_ is not None else np.zeros(len(names))
    weights_by_name = {name: float(weights[i]) for i, name in enumerate(names)}
    activity_weights = {
        band: weights_by_name.get(f"band:{band}", 0.0) for band in ACTIVITY_BANDS
    }
    h1_weight = weights_by_name.get("rule:h1_long_hold", 0.0)
    h3_weights = {band: weights_by_name.get(f"rule:h3_proxy:{band}", 0.0) for band in ACTIVITY_BANDS}
    h3_bands = {
        band: {**(h3_final.get(band) or {}), "weight": float(h3_weights.get(band, 0.0))}
        for band in ACTIVITY_BANDS
        if (h3_final or {}).get(band)
    } if h3_final else {}

    hok_weights = {
        "rule_h2_burst": weights_by_name.get("rule_h2_burst", 0.0),
        "rule_h2_short_lifetime_ge5": weights_by_name.get("rule_h2_short_lifetime_ge5", 0.0),
        "rule_h4_gas_overlap": weights_by_name.get("rule_h4_gas_overlap", 0.0),
        "rule_h6_band_cv_delta_t": weights_by_name.get("rule_h6_band_cv_delta_t", 0.0),
    }

    config = with_user_metadata(
        {
            "schema_version": 1,
            "model_type": "combined_phase1_rule_score",
            "status": "provisional",
            "snapshot_id": snapshot.snapshot_id,
            "mode": mode,
            "seed": int(seed),
            "activity_bands": list(ACTIVITY_BANDS),
            "activity_weights": activity_weights,
            "components": {
                "h1": {
                    "enabled": bool(h1_final is not None),
                    "kind": "learned_signed_indicator",
                    "variable": "avg_hold_time_prop",
                    "unit": "seconds",
                    **(h1_final or {}),
                    "weight": float(h1_weight),
                    "note": "Long-hold redesign, not S1; h1_pass_15m MIN proxy is not used.",
                },
                "h3": {
                    "enabled": bool(h3_final),
                    "kind": "lifetime_topology_proxy",
                    "not_s3": True,
                    "variable": H3_VARIABLE,
                    "bands": h3_bands,
                    "weight_note": "Per-band weights are stored inside each band entry.",
                    "caveat": "Lifetime activity-confounded topology, band-conditioned; NOT the 1.5 h S3 rule.",
                },
                "h2_burst": {
                    "enabled": True,
                    "kind": "rule_indicator",
                    "variable": "burst_ratio_usdt",
                    "sign": ">=",
                    "cutoff": float(hok_scorer.burst_threshold),
                    "weight": float(hok_weights["rule_h2_burst"]),
                    "note": "H2 burst indicator; fixed threshold from Hok rule config.",
                },
                "h2_short_lifetime": {
                    "enabled": True,
                    "kind": "rule_indicator",
                    "variable": "log1p_tx_lifetime_days",
                    "bands": ["tx_5_19", "tx_20_plus"],
                    "sign": "<=",
                    "cutoff": float(hok_scorer.lifetime_threshold_ge5),
                    "weight": float(hok_weights["rule_h2_short_lifetime_ge5"]),
                    "note": "H2 short lifetime only in high-activity bands; missing/NULL never passes.",
                },
                "h4_gas_overlap": {
                    "enabled": True,
                    "kind": "rule_indicator",
                    "variable": "jaccard_index",
                    "sign": ">",
                    "cutoff": float(hok_scorer.gas_jaccard_threshold),
                    "weight": float(hok_weights["rule_h4_gas_overlap"]),
                    "note": "H4 gas-overlap hurdle; J=0 never triggers.",
                },
                "h6_band_cv": {
                    "enabled": True,
                    "kind": "rule_indicator",
                    "variable": "log1p_cv_delta_t_all",
                    "low_bands": ["tx_2_4", "tx_5_19"],
                    "high_band": "tx_20_plus",
                    "low_sign": ">=",
                    "low_cutoff": float(hok_scorer.cv_dt_threshold_low),
                    "high_sign": "<=",
                    "high_cutoff": float(hok_scorer.cv_dt_threshold_high),
                    "weight": float(hok_weights["rule_h6_band_cv_delta_t"]),
                    "note": "H6 band-conditioned CV; missing/NULL never triggers.",
                },
                "h5": {
                    "in_model": False,
                    "rule": "h5_proximity_le2",
                    "variable": "graph_distance_hops",
                    "cutoff_hops": 2,
                    "note": "Separate d <= 2 graph rule; never a model feature.",
                },
            },
            "intercept": float(final_model.intercept_),
            "platt_calibration": {"slope": float(final_platt.slope_), "intercept": float(final_platt.intercept_)},
            "operating_points": operating,
            "metrics": metrics["combined"],
            "metrics_by_model": metrics,
            "fold_deltas": fold_deltas,
            "provenance": {
                "h1_artifact": data["artifact"],
                "hok_rule_config": hok_meta,
                "hok_ml_included": False,
            },
        }
    )

    config_path = get_artifact_output_path(out_dir, "combined_score_config", "json")
    config_path.write_text(json.dumps(_json_safe(config), indent=2), encoding="utf-8")

    metric_rows = []
    for name in MODEL_NAMES:
        for fold in np.unique(folds):
            mask = folds == fold
            m = compute_pr_and_roc_auc(y[mask], calibrated[name][mask], sample_weight=w[mask])
            metric_rows.append({"model": name, "fold": int(fold), "n_val": int(np.sum(mask)), **m})
        metric_rows.append({"model": name, "fold": "oof_overall", "n_val": len(y), **metrics[name]})
    for band, bm in compute_stratified_metrics(y, chosen_oof, df["activity_band"].to_numpy(), sample_weight=w).items():
        if band != "overall":
            metric_rows.append({"model": "combined", "fold": f"band_{band}", "n_val": int(np.sum(df["activity_band"].to_numpy() == band)), **bm})
    metrics_path = get_tabular_output_path(out_dir, "cv_metrics")
    append_csv_rows(metrics_path, metric_rows)

    spec_rows = []
    for entry in fold_specs:
        fold = entry["fold"]
        h1 = entry.get("h1")
        if h1:
            spec_rows.append({"fold": fold, "component": "h1", "band": "all", **h1})
        for band, spec in (entry.get("h3") or {}).items():
            spec_rows.append({"fold": fold, "component": "h3_proxy", "band": band, **spec})
    thresholds_path = get_tabular_output_path(out_dir, "thresholds")
    append_csv_rows(thresholds_path, spec_rows)

    weight_rows = []
    for name in MODEL_NAMES:
        if fold_weights[name]:
            weight_rows.extend(_weight_rows(name, fold_names.get(name, []), fold_weights[name]))
    weights_path = get_tabular_output_path(out_dir, "rule_weights")
    append_csv_rows(weights_path, weight_rows)

    operating_rows = [
        {"tier": label, **values, "selected_on": "cross_fitted_oof"}
        for label, values in operating.items()
    ]
    operating_path = get_tabular_output_path(out_dir, "operating_points")
    append_csv_rows(operating_path, operating_rows)

    plot_path = get_artifact_output_path(out_dir, "pr_and_calibration", "png")
    _plot(y, calibrated, w, plot_path, "combined")

    manifest = with_user_metadata(
        {
            "snapshot_id": snapshot.snapshot_id,
            "mode": mode,
            "seed": int(seed),
            "k_folds": int(k_folds),
            "n_rows": len(df),
            "n_illicit": int(y.sum()),
            "n_licit": int((1 - y).sum()),
            "artifact_path": data["artifact"],
            "hok_rule_config_path": hok_meta.get("source"),
            "hok_ml_included": False,
            "metrics": metrics["combined"],
            "metrics_by_model": metrics,
            "operating_points": operating,
            "artifacts": [config_path.name, metrics_path.name, thresholds_path.name, weights_path.name, operating_path.name, plot_path.name],
        }
    )
    manifest_path = get_artifact_output_path(out_dir, "manifest", "json")
    manifest_path.write_text(json.dumps(_json_safe(manifest), indent=2), encoding="utf-8")

    if verbose:
        print(
            f"[combined:{mode}] rows={len(df):,} pr_auc={metrics['combined']['pr_auc']:.4f} "
            f"hong_pr_auc={metrics['hong']['pr_auc']:.4f} hok_pr_auc={metrics['hok_rule']['pr_auc']:.4f} "
            f"manifest={manifest_path}"
        )
    return {
        "config_path": str(config_path),
        "manifest_path": str(manifest_path),
        "metrics": metrics,
        "operating_points": operating,
    }


def predict_combined_score(features: dict[str, object], config: dict[str, object]) -> float:
    """Score one wallet feature dict using an exported ``combined_score_config.json``."""
    band = resolve_activity_band(features)
    logit = float(config.get("intercept", 0.0))
    logit += float((config.get("activity_weights") or {}).get(band, 0.0))  # type: ignore[union-attr]
    comp = config.get("components") or {}
    if not isinstance(comp, dict):
        comp = {}

    h1 = comp.get("h1") or {}
    if isinstance(h1, dict) and h1.get("enabled"):
        value = _finite(features.get("avg_hold_time_prop", features.get("avg_hold")))
        if np.isfinite(value):
            sign = h1.get("sign", ">=")
            cutoff = float(h1.get("cutoff", 0.0))
            hit = value >= cutoff if sign == ">=" else value <= cutoff
            if hit:
                logit += float(h1.get("weight", 0.0))

    h3 = comp.get("h3") or {}
    if isinstance(h3, dict) and h3.get("enabled"):
        band_spec = (h3.get("bands") or {}).get(band) or {}
        value = _finite(features.get(H3_VARIABLE))
        if isinstance(band_spec, dict) and np.isfinite(value):
            sign = band_spec.get("sign", ">=")
            cutoff = float(band_spec.get("cutoff", 0.0))
            hit = value >= cutoff if sign == ">=" else value <= cutoff
            if hit:
                logit += float(band_spec.get("weight", 0.0))

    h2b = comp.get("h2_burst") or {}
    if isinstance(h2b, dict) and h2b.get("enabled"):
        value = coerce_finite_float(features.get("burst_ratio_usdt"), 0.0)
        if value >= float(h2b.get("cutoff", 0.5)):
            logit += float(h2b.get("weight", 0.0))

    h2lt = comp.get("h2_short_lifetime") or {}
    if isinstance(h2lt, dict) and h2lt.get("enabled"):
        value = coerce_finite_float(features.get("log1p_tx_lifetime_days"), float("inf"))
        if band in (h2lt.get("bands") or ["tx_5_19", "tx_20_plus"]) and value <= float(h2lt.get("cutoff", 1.5)):
            logit += float(h2lt.get("weight", 0.0))

    h4 = comp.get("h4_gas_overlap") or {}
    if isinstance(h4, dict) and h4.get("enabled"):
        value = coerce_finite_float(features.get("jaccard_index"), 0.0)
        cutoff = float(h4.get("cutoff", 0.0))
        sign = h4.get("sign", ">")
        hit = value > cutoff if sign == ">" else value >= cutoff
        if hit:
            logit += float(h4.get("weight", 0.0))

    h6 = comp.get("h6_band_cv") or {}
    if isinstance(h6, dict) and h6.get("enabled"):
        cv = coerce_finite_float(features.get("log1p_cv_delta_t_all"), float("nan"))
        if np.isfinite(cv):
            low_bands = h6.get("low_bands") or ["tx_2_4", "tx_5_19"]
            high_band = h6.get("high_band", "tx_20_plus")
            low_hit = band in low_bands and cv >= float(h6.get("low_cutoff", 1.0))
            high_hit = band == high_band and cv <= float(h6.get("high_cutoff", 0.8))
            if low_hit or high_hit:
                logit += float(h6.get("weight", 0.0))

    raw = expit(np.clip(logit, -30.0, 30.0))
    cal = config.get("platt_calibration") or {}
    p = float(np.clip(raw, 1e-6, 1.0 - 1e-6))
    cal_logit = float(cal.get("slope", 1.0)) * float(np.log(p / (1.0 - p))) + float(cal.get("intercept", 0.0))  # type: ignore[union-attr]
    return float(expit(np.clip(cal_logit, -30.0, 30.0)))


def predict_combined_tier(prob: float, config: dict[str, object]) -> str:
    """Map a calibrated probability to low/medium/high (or none) from the config."""
    points = config.get("operating_points") or {}
    high = float((points or {}).get("high", {}).get("threshold", 1.0))  # type: ignore[union-attr]
    medium = float((points or {}).get("medium", {}).get("threshold", 1.0))  # type: ignore[union-attr]
    low = float((points or {}).get("low", {}).get("threshold", 1.0))  # type: ignore[union-attr]
    if prob >= high:
        return "high"
    if prob >= medium:
        return "medium"
    if prob >= low:
        return "low"
    return "none"


def predict_h5_proximity(features: dict[str, object], config: dict[str, object]) -> bool | None:
    """Return the separate H5 d<=2 rule; None when graph distance is unavailable."""
    comp = config.get("components") or {}
    h5 = comp.get("h5") if isinstance(comp, dict) else None
    cutoff = float((h5 or {}).get("cutoff_hops", 2)) if isinstance(h5, dict) else 2.0
    value = _finite(features.get("graph_distance_hops"))
    if not np.isfinite(value):
        return None
    return bool(value <= cutoff)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Frozen transformed snapshot directory (default: latest).")
    parser.add_argument("--artifact-path", type=Path, default=None, help="Average hold-time artifact (.parquet); default: newest local.")
    parser.add_argument("--rule-config-path", type=Path, default=None, help="Hok rule_config.json supplying H2/H4/H6 thresholds (default: latest mode config).")
    parser.add_argument("--output-dir", type=Path, default=None, help="Base output directory for combined artifacts (default: outputs/statistical_learning/combined).")
    parser.add_argument("--mode", choices=("capped", "full"), default="capped", help="Sampling mode for illicit vs licit.")
    parser.add_argument("--max-per-cohort", type=int, default=50_000, help="Max licit wallets in capped mode.")
    parser.add_argument("--k-folds", type=int, default=5, help="StratifiedGroupKFold folds.")
    parser.add_argument("--l2-reg", type=float, default=1e-3, help="L2 regularization for combined rule weights.")
    parser.add_argument("--seed", type=int, default=42, help="Sampling and split seed.")
    parser.add_argument("--overwrite", action="store_true", help="Mark prior rows/artifacts overwritten instead of appending duplicates.")
    parser.add_argument("--quiet", action="store_true", help="Suppress progress output.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.overwrite:
        set_overwrite_outputs(True)
    snapshot = load_transformed_snapshot(args.snapshot_dir)
    if not args.quiet:
        print(
            f"[combined] Options: snapshot={snapshot.snapshot_id} mode={args.mode} seed={args.seed} "
            f"k_folds={args.k_folds} l2_reg={args.l2_reg} artifact={args.artifact_path} "
            f"rule_config={args.rule_config_path} out={args.output_dir} overwrite={args.overwrite}"
        )
    run_combined(
        snapshot=snapshot,
        mode=args.mode,
        max_per_cohort=args.max_per_cohort,
        artifact_path=args.artifact_path,
        rule_config_path=args.rule_config_path,
        output_dir=args.output_dir,
        seed=args.seed,
        k_folds=args.k_folds,
        l2_reg=args.l2_reg,
        verbose=not args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
