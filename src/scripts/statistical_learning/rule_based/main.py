"""Phase 1: Rule-based AML baseline runner evaluated on shared StratifiedGroupKFold."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

_DATA_ANALYSIS_ROOT = Path(__file__).resolve().parents[4]
if str(_DATA_ANALYSIS_ROOT) not in sys.path:
    sys.path.insert(0, str(_DATA_ANALYSIS_ROOT))

from src.scripts.config import STATISTICAL_LEARNING_OUTPUT_DIR
from src.scripts.eda._shared.snapshot_io import (
    load_transformed_snapshot,
    sample_wallets_for_mode,
)
from src.scripts.statistical_learning.ml.model import (
    PlattCalibrator,
    compute_pr_and_roc_auc,
    compute_stratified_metrics,
    out_of_fold_platt_calibrate,
)
from src.scripts.statistical_learning.rule_based.model import (
    RULE_NAMES,
    RuleBasedScorer,
    export_rule_config,
)
from src.scripts.statistical_learning.shared.preprocessing import (
    STL_METADATA_COLUMNS,
    attach_first_tx_ts,
    derive_stl_stratification_columns,
    stratified_group_kfold_indices,
    temporal_era_split,
)

RULE_REQUIRED_FEATURES: tuple[str, ...] = (
    "burst_ratio_usdt",
    "log1p_tx_lifetime_days",
    "jaccard_index",
    "log1p_cv_delta_t_all",
)


def run_rule_based(
    *,
    snapshot_dir: Path | None = None,
    output_base_dir: Path | None = None,
    mode: str = "capped",
    max_per_cohort: int = 50_000,
    k_folds: int = 5,
    l2_reg: float = 1e-3,
    seed: int = 42,
    verbose: bool = True,
) -> dict[str, Any]:
    """Run StratifiedGroupKFold CV for the calibrated RuleBasedScorer."""
    snapshot = load_transformed_snapshot(snapshot_dir)
    base_dir = Path(output_base_dir) if output_base_dir is not None else (STATISTICAL_LEARNING_OUTPUT_DIR / "rule_based")
    out_dir = base_dir if base_dir.name == mode else base_dir / mode
    out_dir.mkdir(parents=True, exist_ok=True)

    req_cols = list(RULE_REQUIRED_FEATURES + STL_METADATA_COLUMNS)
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
    del sample
    df = attach_first_tx_ts(df, snapshot)
    folds = stratified_group_kfold_indices(df, y, k_folds=k_folds, seed=seed)

    oof_probs = np.zeros(len(df), dtype=float)
    fold_rows: list[dict[str, Any]] = []
    weight_mat: list[np.ndarray] = []

    for fold in range(k_folds):
        val_mask = folds == fold
        tr_mask = ~val_mask

        scorer = RuleBasedScorer().fit(df.loc[tr_mask], y[tr_mask], sample_weight=weights[tr_mask], l2_reg=l2_reg)
        assert scorer.rule_weights_ is not None
        weight_mat.append(scorer.rule_weights_)

        probs_va = scorer.predict_proba(df.loc[val_mask])
        oof_probs[val_mask] = probs_va
        m = compute_pr_and_roc_auc(y[val_mask], probs_va, sample_weight=weights[val_mask])
        fold_rows.append({"fold": fold, "n_val": int(np.sum(val_mask)), **m})

    oof_platt = out_of_fold_platt_calibrate(oof_probs, y, folds, sample_weight=weights)
    oof_metrics = compute_pr_and_roc_auc(y, oof_platt, sample_weight=weights)
    extra_rows = [{"fold": "oof_overall_platt", "n_val": len(df), **oof_metrics}]

    if "activity_band" in df.columns:
        strat = compute_stratified_metrics(y, oof_platt, df["activity_band"].to_numpy(), sample_weight=weights)
        for band, bm in strat.items():
            if band != "overall":
                extra_rows.append({"fold": f"band_{band}", "n_val": int(np.sum(df["activity_band"] == band)), **bm})

    t_split = temporal_era_split(df)
    if t_split is not None:
        tr_t, va_t = t_split
        if len(np.unique(y[tr_t])) > 1:
            scorer_t = RuleBasedScorer().fit(df.loc[tr_t], y[tr_t], sample_weight=weights[tr_t], l2_reg=l2_reg)
            cal_t = PlattCalibrator().fit(scorer_t.predict_proba(df.loc[tr_t]), y[tr_t], sample_weight=weights[tr_t])
            tm = compute_pr_and_roc_auc(
                y[va_t], cal_t.transform(scorer_t.predict_proba(df.loc[va_t])), sample_weight=weights[va_t]
            )
            extra_rows.append({"fold": "temporal_forward", "n_val": int(np.sum(va_t)), **tm})

    metrics_df = pd.DataFrame(fold_rows + extra_rows)
    from src.scripts.output_utils import (
        append_csv_rows,
        get_artifact_output_path,
        get_tabular_output_path,
        with_user_metadata,
    )

    cv_csv = get_tabular_output_path(out_dir, "cv_metrics")
    append_csv_rows(cv_csv, metrics_df.to_dict(orient="records"))

    w_arr = np.vstack(weight_mat)
    weights_df = pd.DataFrame(
        {
            "rule": list(RULE_NAMES),
            "mean_weight": np.mean(w_arr, axis=0),
            "std_weight": np.std(w_arr, axis=0),
        }
    ).sort_values("mean_weight", ascending=False)
    weights_csv = get_tabular_output_path(out_dir, "rule_weights")
    append_csv_rows(weights_csv, weights_df.to_dict(orient="records"))

    full_scorer = RuleBasedScorer().fit(df, y, sample_weight=weights, l2_reg=l2_reg)
    full_cal = PlattCalibrator().fit(oof_probs, y, sample_weight=weights)
    rule_config = with_user_metadata(
        export_rule_config(
            full_scorer,
            platt_slope=full_cal.slope_,
            platt_intercept=full_cal.intercept_,
        )
    )
    rule_cfg_path = get_artifact_output_path(out_dir, "rule_config", "json")
    rule_cfg_path.write_text(json.dumps(rule_config, indent=2), encoding="utf-8")

    manifest = with_user_metadata(
        {
            "snapshot_id": snapshot.snapshot_id,
            "mode": mode,
            "k_folds": k_folds,
            "l2_reg": l2_reg,
            "oof_metrics": oof_metrics,
        }
    )
    manifest_path = get_artifact_output_path(out_dir, "manifest", "json")
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    if verbose:
        print(
            f"[rule_based:{mode}] PR-AUC={oof_metrics['pr_auc']:.4f} "
            f"ROC-AUC={oof_metrics['roc_auc']:.4f} "
            f"Recall@1%FPR={oof_metrics['recall_at_1pct_fpr']:.4f}"
        )
    return manifest


def _str_to_bool(val: str) -> bool:
    if val.lower() in ("true", "1", "yes", "y"):
        return True
    if val.lower() in ("false", "0", "no", "n"):
        return False
    raise argparse.ArgumentTypeError(f"Boolean value expected, got {val!r}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Phase 1 rule-based AML baseline CV.")
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Path to frozen ETL snapshot directory (default: latest).")
    parser.add_argument("--output-dir", type=Path, default=None, help="Base output directory for rule-based artifacts (default: outputs/statistical_learning/rule_based).")
    parser.add_argument("--mode", choices=("capped", "full"), default="capped", help="Sampling mode: 'capped' (HT-weighted) or 'full' (default: capped).")
    parser.add_argument("--max-per-cohort", type=int, default=50_000, help="Max licit wallets per cohort in capped mode (default: 50000).")
    parser.add_argument("--k-folds", type=int, default=5, help="Number of StratifiedGroupKFold CV folds (default: 5).")
    parser.add_argument("--l2-reg", type=float, default=1e-3, help="L2 regularization strength for rule-weight calibration (default: 0.001).")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for CV splitting and sampling (default: 42).")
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


def main(argv: list[str] | None = None) -> int:
    from src.scripts.output_utils import set_overwrite_outputs

    args = parse_args(argv)
    set_overwrite_outputs(args.overwrite)

    if not args.quiet:
        opts = ", ".join(f"{k}={v}" for k, v in vars(args).items())
        print(f"[rule_based] Options: {opts}")

    run_rule_based(
        snapshot_dir=args.snapshot_dir,
        output_base_dir=args.output_dir,
        mode=args.mode,
        max_per_cohort=args.max_per_cohort,
        k_folds=args.k_folds,
        l2_reg=args.l2_reg,
        seed=args.seed,
        verbose=not args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
