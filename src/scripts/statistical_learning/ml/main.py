"""CLI entry point for Statistical Learning (illicit vs. licit, capped HT-weighted or full-frame)."""
from __future__ import annotations

import argparse
import gc
import json
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.scripts.config import STATISTICAL_LEARNING_OUTPUT_DIR
from src.scripts.eda._shared.snapshot_io import (
    VALID_RUN_MODES,
    load_transformed_snapshot,
    sample_wallets_for_mode,
)
from src.scripts.eda._shared.style import (
    COHORT_COLORS,
    INK_PRIMARY,
    apply_theme,
    stamp_figure,
)
from src.scripts.output_utils import (
    append_csv_rows,
    get_artifact_output_path,
    get_tabular_output_path,
    with_user_metadata,
)
from src.scripts.statistical_learning.ml.model import (
    PlattCalibrator,
    WeightedGBDT,
    WeightedLogisticRegression,
    check_suspicious_monotonicity,
    compute_pr_and_roc_auc,
    compute_stratified_metrics,
    export_ml_model,
    out_of_fold_platt_calibrate,
    outer_holdout_split,
)
from src.scripts.statistical_learning.shared.preprocessing import (
    ALL_MODEL_FEATURES,
    CONTINUOUS_FEATURES,
    ELIGIBILITY_FLAGS,
    STL_METADATA_COLUMNS,
    FoldPreprocessor,
    attach_first_tx_ts,
    derive_stl_stratification_columns,
    stratified_group_kfold_indices,
    temporal_era_split,
)


def _plot_cv_summary(
    oof_y: np.ndarray,
    oof_probs: np.ndarray,
    oof_weights: np.ndarray,
    coef_df: pd.DataFrame,
    *,
    mode: str,
    snapshot_id: str,
    stage: str,
    is_partial: bool,
    n_illicit: int,
    n_licit: int,
    out_path: Path,
) -> None:
    apply_theme()
    fig, axes = plt.subplots(1, 2, figsize=(15.0, 5.6))

    # Panel A: Top feature coefficients (mean standardized log-odds)
    ax0 = axes[0]
    top = coef_df.reindex(coef_df["mean_coef"].abs().sort_values(ascending=True).index).tail(12)
    colors = [COHORT_COLORS["illicit"] if v > 0 else COHORT_COLORS["licit"] for v in top["mean_coef"]]
    ax0.barh(top["feature"], top["mean_coef"], color=colors, alpha=0.85)
    ax0.axvline(0.0, color=INK_PRIMARY, linewidth=1.0, linestyle="--")
    ax0.set_title("A. Top Standardized Log-Odds Coefficients (5-Fold Mean)", loc="left")
    ax0.set_xlabel("Log-Odds Weight (+ = higher illicit risk)")

    # Panel B: 10-bin calibration reliability curve (weighted)
    ax1 = axes[1]
    bins = np.linspace(0.0, 1.0, 11)
    bin_conf, bin_acc = [], []
    for i in range(10):
        lo, hi = bins[i], bins[i + 1]
        mask = (oof_probs >= lo) & (oof_probs <= hi if i == 9 else oof_probs < hi)
        if np.any(mask):
            bin_conf.append(float(np.average(oof_probs[mask], weights=oof_weights[mask])))
            bin_acc.append(float(np.average(oof_y[mask], weights=oof_weights[mask])))
    ax1.plot([0, 1], [0, 1], linestyle="--", color=INK_PRIMARY, linewidth=1.1, label="Perfect calibration")
    if bin_conf:
        ax1.plot(bin_conf, bin_acc, marker="o", color=COHORT_COLORS["illicit"], linewidth=1.8, label="Weighted GLM")
    ax1.set_xlim(0, 1)
    ax1.set_ylim(0, 1)
    ax1.set_xlabel("Predicted Illicit Probability")
    ax1.set_ylabel("Observed Weighted Illicit Rate")
    ax1.set_title("B. Out-of-Fold Calibration Curve (Population Prior)", loc="left")
    ax1.legend(loc="upper left", fontsize=8.5)

    stamp_figure(
        fig,
        title="Statistical Learning: Illicit vs. Licit Baseline GLM (5-Fold CV)",
        subtitle="Train-fold-only Winsorization & scaling; HT-weighted / full-frame evaluation at true base rate.",
        stage=stage,
        snapshot_at=snapshot_id,
        denominator_text=f"Mode: {mode} | illicit={n_illicit:,}, licit={n_licit:,}",
        is_partial=is_partial,
        top=0.84,
        bottom=0.14,
    )
    fig.subplots_adjust(wspace=0.30)
    fig.savefig(out_path, dpi=180, bbox_inches="tight")
    plt.close(fig)


_LARGE_FRAME_SEQUENTIAL_THRESHOLD = 250_000


def _run_single_cv_fold(
    fold: int,
    df_tr: pd.DataFrame,
    df_va: pd.DataFrame,
    y_tr: np.ndarray,
    y_va: np.ndarray,
    w_tr: np.ndarray,
    w_va: np.ndarray,
    val_mask: np.ndarray,
    l2_reg: float,
) -> tuple[int, np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]:
    pre = FoldPreprocessor()
    X_tr = pre.fit_transform(df_tr, sample_weight=w_tr)
    X_va = pre.transform(df_va)

    clf = WeightedLogisticRegression(l2_reg=l2_reg)
    clf.fit(X_tr, y_tr, sample_weight=w_tr)
    assert clf.weights_ is not None
    probs_va = clf.predict_proba(X_va)

    gbdt = WeightedGBDT(n_estimators=40, learning_rate=0.1, l2_reg=max(l2_reg, 1.0))
    gbdt.fit(X_tr, y_tr, sample_weight=w_tr)
    gbdt_va = gbdt.predict_proba(X_va)

    m = compute_pr_and_roc_auc(y_va, probs_va, sample_weight=w_va)
    row = {"fold": fold, "n_val": int(np.sum(val_mask)), **m}
    return fold, val_mask, clf.weights_, probs_va, gbdt_va, row


def run_statistical_learning(
    *,
    snapshot_dir: Path | None = None,
    output_base_dir: Path | None = None,
    mode: str = "capped",
    max_per_cohort: int = 50_000,
    k_folds: int = 5,
    l2_reg: float = 1e-3,
    seed: int = 42,
    n_jobs: int = 1,
    verbose: bool = True,
) -> dict[str, Any]:
    """Run 5-fold CV logistic regression on illicit vs. licit in ``capped`` or ``full`` mode."""
    if mode not in VALID_RUN_MODES:
        raise ValueError(f"mode must be one of {VALID_RUN_MODES}, got {mode!r}")

    snapshot = load_transformed_snapshot(snapshot_dir)
    base_dir = Path(output_base_dir) if output_base_dir is not None else (STATISTICAL_LEARNING_OUTPUT_DIR / "ml")
    out_dir = base_dir if base_dir.name == mode else base_dir / mode
    out_dir.mkdir(parents=True, exist_ok=True)

    req_cols = list(CONTINUOUS_FEATURES + ELIGIBILITY_FLAGS + STL_METADATA_COLUMNS)
    if "first_tx_ts" in snapshot.table_columns.get("wallet_features", ()):
        req_cols.append("first_tx_ts")
    sample = sample_wallets_for_mode(
        snapshot,
        req_cols,
        mode=mode,
        seed=seed,
        max_per_cohort=max_per_cohort,
        illicit_census=True,
        cohorts=("illicit", "licit"),
    )
    df = derive_stl_stratification_columns(sample.wallets.reset_index(drop=True))
    y = (df["wallet_class"] == "illicit").astype(int).to_numpy()
    weights = sample.row_weights(df)
    sample_counts = dict(sample.sample_counts_by_stratum)
    full_counts = dict(sample.full_counts_by_stratum)
    del sample
    df = attach_first_tx_ts(df, snapshot)
    folds = stratified_group_kfold_indices(df, y, k_folds=k_folds, seed=seed)

    oof_probs = np.zeros(len(df), dtype=float)
    oof_gbdt_probs = np.zeros(len(df), dtype=float)
    fold_rows: list[dict[str, Any]] = []
    coef_mat: list[np.ndarray] = []

    if n_jobs > 1 and len(df) <= _LARGE_FRAME_SEQUENTIAL_THRESHOLD:
        fold_tasks = []
        for fold in range(k_folds):
            val_mask = folds == fold
            tr_mask = ~val_mask
            fold_tasks.append(
                (fold, df.loc[tr_mask], df.loc[val_mask], y[tr_mask], y[val_mask], weights[tr_mask], weights[val_mask], val_mask, l2_reg)
            )
        with ProcessPoolExecutor(max_workers=min(n_jobs, k_folds)) as pool:
            fold_results = list(pool.map(_run_single_cv_fold, *zip(*fold_tasks)))
        del fold_tasks
    else:
        # Process large/full frames one fold at a time so 5x DataFrame/X copies never coexist in RAM
        fold_results = []
        for fold in range(k_folds):
            val_mask = folds == fold
            tr_mask = ~val_mask
            fold_results.append(
                _run_single_cv_fold(
                    fold,
                    df.loc[tr_mask],
                    df.loc[val_mask],
                    y[tr_mask],
                    y[val_mask],
                    weights[tr_mask],
                    weights[val_mask],
                    val_mask,
                    l2_reg,
                )
            )
            gc.collect()

    for _, val_mask, coef_w, probs_va, gbdt_va, row in sorted(fold_results, key=lambda r: r[0]):
        coef_mat.append(coef_w)
        oof_probs[val_mask] = probs_va
        oof_gbdt_probs[val_mask] = gbdt_va
        fold_rows.append(row)

    oof_platt = out_of_fold_platt_calibrate(oof_probs, y, folds, sample_weight=weights)
    oof_metrics = compute_pr_and_roc_auc(y, oof_platt, sample_weight=weights)
    oof_gbdt_platt = out_of_fold_platt_calibrate(oof_gbdt_probs, y, folds, sample_weight=weights)
    gbdt_metrics = compute_pr_and_roc_auc(y, oof_gbdt_platt, sample_weight=weights)

    extra_rows = [
        {"fold": "oof_overall_platt", "n_val": len(df), **oof_metrics},
        {"fold": "oof_gbdt", "n_val": len(df), **gbdt_metrics},
    ]
    if "activity_band" in df.columns:
        strat = compute_stratified_metrics(y, oof_platt, df["activity_band"].to_numpy(), sample_weight=weights)
        for band, bm in strat.items():
            if band != "overall":
                extra_rows.append({"fold": f"band_{band}", "n_val": int(np.sum(df["activity_band"] == band)), **bm})

    t_split = temporal_era_split(df)
    if t_split is not None:
        tr_t, va_t = t_split
        if len(np.unique(y[tr_t])) > 1:
            pre_t = FoldPreprocessor()
            X_tr_t = pre_t.fit_transform(df.loc[tr_t], sample_weight=weights[tr_t])
            X_va_t = pre_t.transform(df.loc[va_t])
            clf_t = WeightedLogisticRegression(l2_reg=l2_reg).fit(X_tr_t, y[tr_t], sample_weight=weights[tr_t])
            cal_t = PlattCalibrator().fit(clf_t.predict_proba(X_tr_t), y[tr_t], sample_weight=weights[tr_t])
            tm = compute_pr_and_roc_auc(y[va_t], cal_t.transform(clf_t.predict_proba(X_va_t)), sample_weight=weights[va_t])
            extra_rows.append({"fold": "temporal_forward", "n_val": int(np.sum(va_t)), **tm})
            del pre_t, X_tr_t, X_va_t, clf_t, cal_t
    del t_split
    gc.collect()

    # Locked 20% class-stratified outer holdout evaluation (GLM + GBDT)
    groups = (
        df["primary_seed_address"].fillna(df["wallet_address"]).astype(str).to_numpy()
        if "primary_seed_address" in df.columns and "wallet_address" in df.columns
        else np.arange(len(df)).astype(str)
    )
    dev_mask, holdout_mask = outer_holdout_split(groups, y=y, holdout_frac=0.2, seed=seed)
    del groups
    if (
        np.any(dev_mask)
        and np.any(holdout_mask)
        and len(np.unique(y[dev_mask])) > 1
        and len(np.unique(y[holdout_mask])) > 1
    ):
        pre_h = FoldPreprocessor()
        X_dev = pre_h.fit_transform(df.loc[dev_mask], sample_weight=weights[dev_mask])
        X_hold = pre_h.transform(df.loc[holdout_mask])
        clf_h = WeightedLogisticRegression(l2_reg=l2_reg).fit(X_dev, y[dev_mask], sample_weight=weights[dev_mask])
        cal_h = PlattCalibrator().fit(clf_h.predict_proba(X_dev), y[dev_mask], sample_weight=weights[dev_mask])
        hm = compute_pr_and_roc_auc(y[holdout_mask], cal_h.transform(clf_h.predict_proba(X_hold)), sample_weight=weights[holdout_mask])
        extra_rows.append({"fold": "outer_holdout_20pct", "n_val": int(np.sum(holdout_mask)), **hm})

        gbdt_h = WeightedGBDT(n_estimators=40, learning_rate=0.1, l2_reg=max(l2_reg, 1.0)).fit(
            X_dev, y[dev_mask], sample_weight=weights[dev_mask]
        )
        cal_gbdt_h = PlattCalibrator().fit(gbdt_h.predict_proba(X_dev), y[dev_mask], sample_weight=weights[dev_mask])
        h_gbdt_m = compute_pr_and_roc_auc(
            y[holdout_mask], cal_gbdt_h.transform(gbdt_h.predict_proba(X_hold)), sample_weight=weights[holdout_mask]
        )
        extra_rows.append({"fold": "outer_holdout_20pct_gbdt", "n_val": int(np.sum(holdout_mask)), **h_gbdt_m})
        del pre_h, X_dev, X_hold, clf_h, cal_h, gbdt_h, cal_gbdt_h
    del dev_mask, holdout_mask
    gc.collect()

    metrics_df = pd.DataFrame(fold_rows + extra_rows)
    cv_csv = get_tabular_output_path(out_dir, "cv_metrics")
    append_csv_rows(cv_csv, metrics_df.to_dict(orient="records"))

    coef_arr = np.vstack(coef_mat)
    coef_df = pd.DataFrame(
        {
            "feature": list(ALL_MODEL_FEATURES),
            "mean_coef": np.mean(coef_arr, axis=0),
            "std_coef": np.std(coef_arr, axis=0),
        }
    ).sort_values("mean_coef", ascending=False)
    coef_csv = get_tabular_output_path(out_dir, "coefficients")
    append_csv_rows(coef_csv, coef_df.to_dict(orient="records"))

    n_rows_total = len(df)
    full_pre = FoldPreprocessor()
    X_full = full_pre.fit_transform(df, sample_weight=weights)
    full_glm = WeightedLogisticRegression(l2_reg=l2_reg).fit(X_full, y, sample_weight=weights)
    full_gbdt = WeightedGBDT(n_estimators=40, learning_rate=0.1, l2_reg=max(l2_reg, 1.0)).fit(
        X_full, y, sample_weight=weights
    )
    del X_full
    gc.collect()
    full_cal = PlattCalibrator().fit(oof_probs, y, sample_weight=weights)
    full_gbdt_cal = PlattCalibrator().fit(oof_gbdt_probs, y, sample_weight=weights)
    ml_artifact = with_user_metadata(
        export_ml_model(
            full_pre,
            full_glm,
            full_gbdt,
            platt_slope=full_cal.slope_,
            platt_intercept=full_cal.intercept_,
            gbdt_platt_slope=full_gbdt_cal.slope_,
            gbdt_platt_intercept=full_gbdt_cal.intercept_,
        )
    )
    ml_model_path = get_artifact_output_path(out_dir, "ml_model", "json")
    ml_model_path.write_text(json.dumps(ml_artifact, indent=2), encoding="utf-8")

    n_il = int(sample_counts.get("illicit", 0))
    n_li = int(sample_counts.get("licit", 0))
    pr_png = get_artifact_output_path(out_dir, "pr_and_calibration", "png")
    _plot_cv_summary(
        y,
        oof_platt,
        weights,
        coef_df,
        mode=mode,
        snapshot_id=snapshot.snapshot_id,
        stage=snapshot.stage,
        is_partial=snapshot.is_partial,
        n_illicit=n_il,
        n_licit=n_li,
        out_path=pr_png,
    )

    # Free the 5.2M illicit+licit training frame before loading 3.96M suspicious rows in full mode
    del df, y, weights, folds, oof_probs, oof_gbdt_probs, oof_platt, oof_gbdt_platt
    gc.collect()

    # Out-of-sample suspicious (min_hop_level 1..5) monotonicity check if available
    suspicious_mono: dict[str, float] | None = None
    try:
        susp_sample = sample_wallets_for_mode(
            snapshot,
            list(CONTINUOUS_FEATURES + ELIGIBILITY_FLAGS + STL_METADATA_COLUMNS + ("min_hop_level",)),
            mode=mode,
            seed=seed,
            max_per_cohort=max_per_cohort,
            illicit_census=False,
            cohorts=("suspicious",),
        )
        susp_df = susp_sample.wallets
        del susp_sample
        if len(susp_df) >= 5 and "min_hop_level" in susp_df.columns:
            susp_df = derive_stl_stratification_columns(susp_df)
            X_susp = full_pre.transform(susp_df)
            s_scores = full_cal.transform(full_glm.predict_proba(X_susp))
            suspicious_mono = check_suspicious_monotonicity(
                s_scores, pd.to_numeric(susp_df["min_hop_level"], errors="coerce").to_numpy()
            )
            del X_susp, s_scores
        del susp_df
    except Exception:  # noqa: BLE001 — optional suspicious monotonicity check
        suspicious_mono = None
    gc.collect()

    manifest = with_user_metadata(
        {
            "area": "statistical_learning",
            "mode": mode,
            "snapshot_id": snapshot.snapshot_id,
            "generated_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "seed": int(seed),
            "k_folds": int(k_folds),
            "max_per_cohort": int(max_per_cohort) if mode == "capped" else None,
            "sample_counts": sample_counts,
            "full_counts": full_counts,
            "oof_metrics": oof_metrics,
            "suspicious_monotonicity": suspicious_mono,
            "artifacts": [cv_csv.name, coef_csv.name, pr_png.name, ml_model_path.name],
        }
    )
    manifest_path = get_artifact_output_path(out_dir, "manifest", "json")
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    if verbose:
        print(
            f"[stl] mode={mode} n={n_rows_total:,} pr_auc={oof_metrics['pr_auc']:.4f} "
            f"roc_auc={oof_metrics['roc_auc']:.4f} manifest={manifest_path}"
        )
    return {"mode": mode, "oof_metrics": oof_metrics, "manifest_path": str(manifest_path), "out_dir": str(out_dir)}


def _str_to_bool(val: str) -> bool:
    if val.lower() in ("true", "1", "yes", "y"):
        return True
    if val.lower() in ("false", "0", "no", "n"):
        return False
    raise argparse.ArgumentTypeError(f"Boolean value expected, got {val!r}")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Path to frozen ETL snapshot directory (default: latest).")
    parser.add_argument("--output-dir", type=Path, default=None, help="Base output directory for ML artifacts (default: outputs/statistical_learning/ml).")
    parser.add_argument("--mode", choices=VALID_RUN_MODES, default="capped", help="Sampling mode: 'capped' (HT-weighted) or 'full' (default: capped).")
    parser.add_argument("--max-per-cohort", type=int, default=50_000, help="Max licit wallets per cohort in capped mode (default: 50000).")
    parser.add_argument("--k-folds", type=int, default=5, help="Number of StratifiedGroupKFold CV folds (default: 5).")
    parser.add_argument("--l2-reg", type=float, default=1e-3, help="L2 regularization strength for GLM (default: 0.001).")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for CV splitting and sampling (default: 42).")
    parser.add_argument("--n-jobs", default="1", help="CPU workers ('1', integer N, or 'max'). Default: 1.")
    parser.add_argument("--no-cpu-margin", action="store_true", help="Use all cores when --n-jobs max is set.")
    parser.add_argument(
        "--overwrite",
        nargs="?",
        const=True,
        default=False,
        type=_str_to_bool,
        help="Delete prior user timestamped artifacts and mark matching CSV rows as overwritten (default: False).",
    )
    parser.add_argument("--quiet", action="store_true", help="Suppress progress and option summary output.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    from src.scripts.benchmark.system_metrics import resolve_n_jobs
    from src.scripts.output_utils import set_overwrite_outputs

    args = parse_args(argv)
    set_overwrite_outputs(args.overwrite)
    n_jobs = resolve_n_jobs(args.n_jobs, no_cpu_margin=args.no_cpu_margin)
    if not args.quiet:
        opts = ", ".join(f"{k}={v}" for k, v in vars(args).items())
        print(f"[ml] Options: {opts}, resolved_n_jobs={n_jobs}")
    run_statistical_learning(
        snapshot_dir=args.snapshot_dir,
        output_base_dir=args.output_dir,
        mode=args.mode,
        max_per_cohort=args.max_per_cohort,
        k_folds=args.k_folds,
        l2_reg=args.l2_reg,
        seed=args.seed,
        n_jobs=n_jobs,
        verbose=not args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
