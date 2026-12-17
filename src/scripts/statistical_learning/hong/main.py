"""Hong H1/H3/H5 scoring runner (standalone; H2/H4/H6 artifacts untouched).

H1 is a learned **long-hold** indicator from the local average hold-time artifact.
H3 is a band-conditioned **lifetime topology proxy** (``in_degree_usdt``), not the
1.5 h S3 rule. H5 is exported separately as ``d ≤ 2`` and never enters the model.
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

from src.scripts.config import OUTPUT, STATISTICAL_LEARNING_OUTPUT_DIR
from src.scripts.eda._shared.snapshot_io import TransformedSnapshot, load_transformed_snapshot
from src.scripts.output_utils import (
    append_csv_rows,
    get_artifact_output_path,
    get_tabular_output_path,
    set_overwrite_outputs,
    with_user_metadata,
)
from src.scripts.statistical_learning.hong.data import load_hong_frame
from src.scripts.statistical_learning.hong.rules import (
    ACTIVITY_BANDS,
    H1_VARIABLE,
    H3_VARIABLE,
    build_design,
    select_banded_h3,
    select_sign_cutoff,
)
from src.scripts.statistical_learning.hong.score import (
    bootstrap_delta,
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
    resolve_activity_band,
    stratified_group_kfold_indices,
)

MODEL_NAMES: tuple[str, ...] = ("baseline", "h1", "h3_only", "h1_h3")


def _json_safe(value: Any) -> Any:
    """Recursively replace non-finite floats with null for strict JSON consumers."""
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


def _choose_specs(
    frame: pd.DataFrame,
    y: np.ndarray,
    weights: np.ndarray,
) -> tuple[dict[str, Any] | None, dict[str, dict[str, Any]]]:
    h1 = select_sign_cutoff(frame[H1_VARIABLE], y, weights, variable="avg_hold_time_prop")
    h3 = select_banded_h3(frame, y, weights)
    return h1, h3


def _model_design(
    frame: pd.DataFrame,
    model: str,
    h1: dict[str, Any] | None,
    h3: dict[str, dict[str, Any]] | None,
) -> tuple[np.ndarray, list[str]]:
    if model == "baseline":
        return build_design(frame, h1_spec=None, h3_specs=None)
    if model == "h1":
        return build_design(frame, h1_spec=h1, h3_specs=None)
    if model == "h3_only":
        return build_design(frame, h1_spec=None, h3_specs=h3 or {})
    return build_design(frame, h1_spec=h1, h3_specs=h3 or {})


def _fold_fit(
    train: pd.DataFrame,
    valid: pd.DataFrame,
    y_tr: np.ndarray,
    y_va: np.ndarray,
    w_tr: np.ndarray,
    w_va: np.ndarray,
    *,
    l2_reg: float,
) -> tuple[dict[str, Any], dict[str, np.ndarray], dict[str, tuple[np.ndarray, list[str]]]]:
    h1, h3 = _choose_specs(train, y_tr, w_tr)
    probs: dict[str, np.ndarray] = {}
    fitted: dict[str, tuple[np.ndarray, list[str]]] = {}
    for model in MODEL_NAMES:
        X_tr, names = _model_design(train, model, h1, h3)
        X_va, _ = _model_design(valid, model, h1, h3)
        clf = fit_logistic(X_tr, y_tr, w_tr, l2_reg)
        probs[model] = clf.predict_proba(X_va)
        fitted[model] = (clf.weights_.copy() if clf.weights_ is not None else np.array([]), names)
        del X_tr, X_va
    return {"h1": h1, "h3": h3}, probs, fitted


def _keep(delta: dict[str, float], folds: dict[str, float], *, use_boot: bool) -> bool:
    if use_boot:
        lo = delta.get("delta_pr_ci_low", float("nan"))
        return bool(np.isfinite(lo) and lo > 0.0)
    return bool(
        folds.get("fold_delta_pr_auc_mean", -1.0) > 0.0
        and folds.get("fold_delta_pr_auc_positive", 0) >= 4
        and folds.get("n_folds", 0) >= 4
    )


def _weight_rows(model: str, names: list[str], weight_mat: list[np.ndarray]) -> list[dict[str, Any]]:
    if not weight_mat or not names:
        return []
    arr = np.vstack(weight_mat)
    return [
        {"model": model, "feature": name, "mean_weight": float(np.mean(arr[:, i])), "std_weight": float(np.std(arr[:, i]))}
        for i, name in enumerate(names)
    ]


def _load_h5_evidence() -> dict[str, Any]:
    base = OUTPUT / "hypothesis_testing" / "before_resampling" / "h5"
    evidence: dict[str, Any] = {"source": str(base), "available": False}
    try:
        spec_files = sorted(base.glob("*_graph_specificity.csv"))
        hold_files = sorted(base.glob("*_holdout_proximity.csv"))
        if not spec_files or not hold_files:
            return evidence
        spec = pd.read_csv(spec_files[-1])
        hold = pd.read_csv(hold_files[-1])
        if "overwritten" in spec:
            spec = spec[spec["overwritten"] != True]  # noqa: E712
        if "overwritten" in hold:
            hold = hold[hold["overwritten"] != True]  # noqa: E712
        spec["k"] = spec["k"].astype(str)
        licit = spec[(spec["class"] == "licit") & (spec["k"] == "2")]
        susp = spec[(spec["class"] == "suspicious") & (spec["k"] == "2")]
        h2 = hold[hold["rule_name"] == "proximity_le_2"]
        evidence.update(
            {
                "available": True,
                "licit_reachable_le2": float(licit["rate"].iloc[0]) if not licit.empty else None,
                "suspicious_reachable_le2": float(susp["rate"].iloc[0]) if not susp.empty else None,
                "holdout_rd_le2": float(h2["risk_diff_a_minus_b"].iloc[0]) if not h2.empty else None,
            }
        )
    except Exception as exc:  # evidence is optional; never fail the score on it
        evidence["error"] = str(exc)
    return evidence


def _h5_rule() -> dict[str, Any]:
    evidence = _load_h5_evidence()
    return with_user_metadata(
        {
            "schema_version": 1,
            "rule": "h5_proximity_le2",
            "variable": "graph_distance_hops",
            "cutoff_hops": 2,
            "in_model": False,
            "status": "provisional",
            "note": "Use d <= 2; d <= 4 is non-specific (graph saturation). Not a model feature.",
            "evidence": evidence,
        }
    )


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
    axes[0].set_title("Hong score OOF precision–recall")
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
    axes[1].set_title("Calibration (selected model)")
    axes[1].grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(out_path, dpi=170)
    plt.close(fig)


def run_hong(
    *,
    snapshot: TransformedSnapshot | None = None,
    mode: str = "capped",
    max_per_cohort: int = 50_000,
    artifact_path: Path | None = None,
    output_dir: Path | None = None,
    seed: int = 42,
    k_folds: int = 5,
    l2_reg: float = 1e-3,
    n_boot: int = 200,
    verbose: bool = True,
) -> dict[str, Any]:
    snapshot = snapshot if snapshot is not None else load_transformed_snapshot()
    base = Path(output_dir) if output_dir is not None else (STATISTICAL_LEARNING_OUTPUT_DIR / "hong")
    out_dir = base if base.name == mode else base / mode
    out_dir.mkdir(parents=True, exist_ok=True)

    data = load_hong_frame(
        snapshot, mode=mode, max_per_cohort=max_per_cohort,
        artifact_path=artifact_path, seed=seed, verbose=verbose,
    )
    df = data["frame"]
    y = data["y"]
    w = data["weights"]
    folds = stratified_group_kfold_indices(df, y, k_folds=k_folds, seed=seed)
    groups = (
        df["primary_seed_address"].fillna(df["wallet_address"]).astype(str).to_numpy()
        if "primary_seed_address" in df.columns
        else df["wallet_address"].astype(str).to_numpy()
    )

    oof = {name: np.zeros(len(df), dtype=float) for name in MODEL_NAMES}
    fold_specs: list[dict[str, Any]] = []
    fold_weights: dict[str, list[np.ndarray]] = {name: [] for name in MODEL_NAMES}
    fold_names: dict[str, list[str]] = {}
    for fold in range(k_folds):
        val = folds == fold
        tr = ~val
        specs, probs, fitted = _fold_fit(
            df.loc[tr], df.loc[val], y[tr], y[val], w[tr], w[val], l2_reg=l2_reg
        )
        fold_specs.append({"fold": fold, **specs})
        for name in MODEL_NAMES:
            oof[name][val] = probs[name]
            weight_vec, names = fitted[name]
            fold_weights[name].append(weight_vec)
            fold_names[name] = names

    calibrated = {name: calibrate_oof(oof[name], y, folds, w) for name in MODEL_NAMES}
    metrics = {name: compute_pr_and_roc_auc(y, calibrated[name], sample_weight=w) for name in MODEL_NAMES}

    deltas = {
        "h1_vs_baseline": bootstrap_delta(y, calibrated["h1"], calibrated["baseline"], groups, w, n_boot=n_boot, seed=seed),
        "h3_vs_h1": bootstrap_delta(y, calibrated["h1_h3"], calibrated["h1"], groups, w, n_boot=n_boot, seed=seed),
        "h3_vs_baseline": bootstrap_delta(y, calibrated["h3_only"], calibrated["baseline"], groups, w, n_boot=n_boot, seed=seed),
    }
    fold_deltas = {
        "h1_vs_baseline": fold_delta(y, calibrated["h1"], calibrated["baseline"], folds, w),
        "h3_vs_h1": fold_delta(y, calibrated["h1_h3"], calibrated["h1"], folds, w),
        "h3_vs_baseline": fold_delta(y, calibrated["h3_only"], calibrated["baseline"], folds, w),
    }
    use_boot = n_boot > 0
    h1_keep = _keep(deltas["h1_vs_baseline"], fold_deltas["h1_vs_baseline"], use_boot=use_boot)
    h3_keep = _keep(
        deltas["h3_vs_h1"] if h1_keep else deltas["h3_vs_baseline"],
        fold_deltas["h3_vs_h1"] if h1_keep else fold_deltas["h3_vs_baseline"],
        use_boot=use_boot,
    )

    h1_final, h3_final = _choose_specs(df, y, w)
    if not h1_keep:
        h1_final = None
    if not h3_keep:
        h3_final = None
    if h1_final is None:
        h1_keep = False
    if not h3_final:
        h3_keep = False
    chosen = "h1_h3" if (h1_keep and h3_keep) else ("h1" if h1_keep else ("h3_only" if h3_keep else "baseline"))
    X_final, feature_names = _model_design(df, chosen, h1_final, h3_final)
    final_model = fit_logistic(X_final, y, w, l2_reg)
    chosen_oof = calibrated[chosen]
    final_platt = PlattCalibrator().fit(oof[chosen], y, sample_weight=w)
    operating = cross_fitted_operating(y, chosen_oof, folds, w)

    weights = final_model.weights_ if final_model.weights_ is not None else np.zeros(len(feature_names))
    activity_weights = {
        band: float(weights[feature_names.index(f"band:{band}")])
        for band in ACTIVITY_BANDS
        if f"band:{band}" in feature_names
    }
    weights_by_name = {name: float(weights[i]) for i, name in enumerate(feature_names)}
    h1_weight = weights_by_name.get("rule:h1_long_hold", 0.0)
    h3_weights = {
        band: weights_by_name.get(f"rule:h3_proxy:{band}", 0.0) for band in ACTIVITY_BANDS
    }
    h3_bands = {
        band: {
            **(h3_final.get(band) or {}),
            "weight": float(h3_weights.get(band, 0.0)),
        }
        for band in ACTIVITY_BANDS
    } if h3_final else {}

    config = with_user_metadata(
        {
            "schema_version": 1,
            "model_type": "hong_h1_h3_h5_score",
            "status": "provisional" if chosen != "baseline" else "no_rule_lift",
            "snapshot_id": snapshot.snapshot_id,
            "mode": mode,
            "seed": int(seed),
            "decision": {
                "h1_kept": bool(h1_keep),
                "h3_kept": bool(h3_keep),
                "chosen_model": chosen,
                "gate_basis": "bootstrap" if use_boot else "fold",
                "delta_gate": {"bootstrap": bool(use_boot), **{k: v for k, v in deltas.items()}},
            },
            "activity_bands": list(ACTIVITY_BANDS),
            "activity_weights": activity_weights,
            "components": {
                "h1": {
                    "enabled": bool(h1_keep),
                    "kind": "learned_signed_indicator",
                    "variable": "avg_hold_time_prop",
                    "unit": "seconds",
                    **(h1_final or {}),
                    "weight": float(h1_weight),
                    "note": "Long-hold redesign, not S1; h1_pass_15m MIN proxy is not used.",
                },
                "h3": {
                    "enabled": bool(h3_keep),
                    "kind": "lifetime_topology_proxy",
                    "not_s3": True,
                    "variable": H3_VARIABLE,
                    "bands": h3_bands,
                    "deferred_variables": ["out_degree_usdt", "amount_cv_usdt"],
                    "caveat": "Lifetime activity-confounded topology, band-conditioned; NOT the 1.5 h S3 rule.",
                },
                "h5": {
                    "in_model": False,
                    "rule": "h5_proximity_le2",
                    "artifact": "h5_proximity_rule.json",
                    "note": "Separate d <= 2 graph rule; never a model feature.",
                },
            },
            "intercept": float(final_model.intercept_),
            "platt_calibration": {"slope": float(final_platt.slope_), "intercept": float(final_platt.intercept_)},
            "operating_points": operating,
            "metrics": metrics[chosen],
            "metrics_by_model": metrics,
            "deltas": deltas,
            "fold_deltas": fold_deltas,
        }
    )

    config_path = get_artifact_output_path(out_dir, "hong_score_config", "json")
    config_path.write_text(json.dumps(_json_safe(config), indent=2), encoding="utf-8")
    h5_path = get_artifact_output_path(out_dir, "h5_proximity_rule", "json")
    h5_path.write_text(json.dumps(_json_safe(_h5_rule()), indent=2), encoding="utf-8")

    # CSV artifacts (append-safe, user-scoped).
    metric_rows = []
    for name in MODEL_NAMES:
        for fold in np.unique(folds):
            mask = folds == fold
            m = compute_pr_and_roc_auc(y[mask], calibrated[name][mask], sample_weight=w[mask])
            metric_rows.append({"model": name, "fold": int(fold), "n_val": int(np.sum(mask)), **m})
        metric_rows.append({"model": name, "fold": "oof_overall", "n_val": int(len(y)), **metrics[name]})
    metric_rows.append({"model": chosen, "fold": "chosen", "n_val": int(len(y)), "delta_gate": json.dumps({"h1": h1_keep, "h3": h3_keep})})
    for band, bm in compute_stratified_metrics(y, chosen_oof, df["activity_band"].to_numpy(), sample_weight=w).items():
        if band != "overall":
            metric_rows.append({"model": chosen, "fold": f"band_{band}", "n_val": int(np.sum(df["activity_band"].to_numpy() == band)), **bm})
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
    weights_path = get_tabular_output_path(out_dir, "hong_rule_weights")
    append_csv_rows(weights_path, weight_rows)

    operating_rows = [
        {"tier": label, **values, "selected_on": "cross_fitted_oof"}
        for label, values in operating.items()
    ]
    operating_path = get_tabular_output_path(out_dir, "operating_points")
    append_csv_rows(operating_path, operating_rows)

    plot_path = get_artifact_output_path(out_dir, "pr_and_calibration", "png")
    _plot(y, calibrated, w, plot_path, chosen)

    manifest = with_user_metadata(
        {
            "snapshot_id": snapshot.snapshot_id,
            "mode": mode,
            "seed": int(seed),
            "k_folds": int(k_folds),
            "n_rows": int(len(df)),
            "n_illicit": int(y.sum()),
            "n_licit": int((1 - y).sum()),
            "artifact_path": data["artifact"],
            "decision": {"h1_kept": bool(h1_keep), "h3_kept": bool(h3_keep), "chosen_model": chosen},
            "metrics": metrics[chosen],
            "fold_deltas": fold_deltas,
            "operating_points": operating,
            "artifacts": [config_path.name, h5_path.name, metrics_path.name, thresholds_path.name, weights_path.name, operating_path.name, plot_path.name],
        }
    )
    manifest_path = get_artifact_output_path(out_dir, "manifest", "json")
    manifest_path.write_text(json.dumps(_json_safe(manifest), indent=2), encoding="utf-8")

    if verbose:
        print(
            f"[hong:{mode}] rows={len(df):,} chosen={chosen} h1={h1_keep} h3={h3_keep} "
            f"pr_auc={metrics[chosen]['pr_auc']:.4f} manifest={manifest_path}"
        )
    return {
        "config_path": str(config_path),
        "manifest_path": str(manifest_path),
        "decision": manifest["decision"],
        "metrics": metrics,
        "deltas": deltas,
    }


def predict_hong_score(features: dict[str, object], config: dict[str, object]) -> float:
    """Score one wallet feature dict using an exported ``hong_score_config.json``."""
    band = resolve_activity_band(features)
    logit = float(config.get("intercept", 0.0))
    logit += float((config.get("activity_weights") or {}).get(band, 0.0))  # type: ignore[union-attr]
    comp = config.get("components") or {}
    h1 = (comp or {}).get("h1") or {}  # type: ignore[union-attr]
    if h1.get("enabled"):
        value = _finite(features.get("avg_hold_time_prop", features.get("avg_hold")))
        if np.isfinite(value):
            sign = h1.get("sign", ">=")
            hit = value >= float(h1.get("cutoff", 0.0)) if sign == ">=" else value <= float(h1.get("cutoff", 0.0))
            if hit:
                logit += float(h1.get("weight", 0.0))
    h3 = (comp or {}).get("h3") or {}  # type: ignore[union-attr]
    if h3.get("enabled"):
        band_spec = (h3.get("bands") or {}).get(band) or {}  # type: ignore[union-attr]
        value = _finite(features.get(H3_VARIABLE))
        if band_spec and np.isfinite(value):
            sign = band_spec.get("sign", ">=")
            hit = value >= float(band_spec.get("cutoff", 0.0)) if sign == ">=" else value <= float(band_spec.get("cutoff", 0.0))
            if hit:
                logit += float(band_spec.get("weight", 0.0))
    raw = expit(np.clip(logit, -30.0, 30.0))
    cal = config.get("platt_calibration") or {}
    p = float(np.clip(raw, 1e-6, 1.0 - 1e-6))
    cal_logit = float(cal.get("slope", 1.0)) * float(np.log(p / (1.0 - p))) + float(cal.get("intercept", 0.0))  # type: ignore[union-attr]
    return float(expit(np.clip(cal_logit, -30.0, 30.0)))


def predict_hong_tier(prob: float, config: dict[str, object]) -> str:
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


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Frozen transformed snapshot directory (default: latest).")
    parser.add_argument("--artifact-path", type=Path, default=None, help="Average hold-time artifact (.parquet); default: newest local.")
    parser.add_argument("--output-dir", type=Path, default=None, help="Base output directory for Hong artifacts (default: outputs/statistical_learning/hong).")
    parser.add_argument("--mode", choices=("capped", "full"), default="capped", help="Sampling mode for illicit vs licit.")
    parser.add_argument("--max-per-cohort", type=int, default=50_000, help="Max licit wallets in capped mode.")
    parser.add_argument("--k-folds", type=int, default=5, help="StratifiedGroupKFold folds.")
    parser.add_argument("--l2-reg", type=float, default=1e-3, help="L2 regularization for signed rule weights.")
    parser.add_argument("--seed", type=int, default=42, help="Sampling, split, and bootstrap seed.")
    parser.add_argument("--n-boot", type=int, default=200, help="Seed-cluster bootstrap resamples for incremental Δ gates; 0 uses fold-level gates.")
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
            f"[hong] Options: snapshot={snapshot.snapshot_id} mode={args.mode} seed={args.seed} "
            f"k_folds={args.k_folds} l2_reg={args.l2_reg} n_boot={args.n_boot} "
            f"artifact={args.artifact_path} out={args.output_dir} overwrite={args.overwrite}"
        )
    run_hong(
        snapshot=snapshot,
        mode=args.mode,
        max_per_cohort=args.max_per_cohort,
        artifact_path=args.artifact_path,
        output_dir=args.output_dir,
        seed=args.seed,
        k_folds=args.k_folds,
        l2_reg=args.l2_reg,
        n_boot=args.n_boot,
        verbose=not args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
