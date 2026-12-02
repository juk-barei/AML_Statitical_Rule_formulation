"""Unit tests for Statistical Learning (no-leakage preprocessing, GLM, metrics, capped/full)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from src.scripts.statistical_learning.ml.main import main, run_statistical_learning
from src.scripts.statistical_learning.ml.model import (
    WeightedLogisticRegression,
    calibrate_prior_odds,
    compute_pr_and_roc_auc,
)
from src.scripts.statistical_learning.shared.preprocessing import (
    ALL_MODEL_FEATURES,
    CONTINUOUS_FEATURES,
    ELIGIBILITY_FLAGS,
    FoldPreprocessor,
)

SNAPSHOT_ID = "phase1_transformed_transform_20261127T224625Z"


def _write_synthetic_stl_snapshot(base_dir: Path) -> Path:
    snap_dir = base_dir / SNAPSHOT_ID
    snap_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(42)

    rows: list[dict[str, object]] = []
    for cohort, n_rows, shift in (("illicit", 30, 1.8), ("licit", 90, 0.0), ("suspicious", 20, 0.9)):
        for i in range(n_rows):
            row: dict[str, object] = {
                "wallet_address": f"T{cohort[:2].upper()}{i:04d}",
                "wallet_class": cohort,
            }
            for col in CONTINUOUS_FEATURES:
                val = float(rng.normal(loc=shift, scale=0.6))
                row[col] = float("nan") if (i % 15 == 0 and col == "amount_cv_usdt") else max(val, 0.0)
            for flag in ELIGIBILITY_FLAGS:
                row[flag] = bool(rng.integers(0, 2))
            rows.append(row)

    df = pd.DataFrame(rows)
    pq_name = f"{SNAPSHOT_ID}__wallet_features.parquet"
    pq_path = snap_dir / pq_name
    con = duckdb.connect(database=":memory:")
    con.register("df", df)
    con.execute(f"COPY df TO '{pq_path}' (FORMAT PARQUET)")
    con.close()

    manifest = {
        "snapshot": SNAPSHOT_ID,
        "directory": SNAPSHOT_ID,
        "phase": 1,
        "stage": "transformed",
        "schema": "transform",
        "partial": False,
        "tables": {
            "wallet_features": {
                "file": pq_name,
                "rows": len(df),
                "columns": list(df.columns),
            }
        },
    }
    (snap_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return snap_dir


class TestStatisticalLearning(unittest.TestCase):
    def test_fold_preprocessor_zero_leakage(self) -> None:
        train_df = pd.DataFrame(
            {
                **{c: np.linspace(0.0, 10.0, 20) for c in CONTINUOUS_FEATURES},
                **{f: np.ones(20, dtype=bool) for f in ELIGIBILITY_FLAGS},
            }
        )
        val_extreme = train_df.copy()
        val_extreme.loc[0, "log1p_usdt_volume"] = 1e9  # Extreme outlier only in validation

        pre = FoldPreprocessor().fit(train_df)
        assert pre.clip_high_ is not None
        self.assertLess(pre.clip_high_[1], 100.0)
        X_val = pre.transform(val_extreme)
        # Extreme validation value must be clipped to training cap, never leaking 1e9
        self.assertLess(float(np.max(X_val[:, 1])), 10.0)

    def test_weighted_glm_and_metrics(self) -> None:
        rng = np.random.default_rng(7)
        X = rng.normal(size=(200, 3))
        y = (X[:, 0] - 0.5 * X[:, 1] + rng.normal(scale=0.3, size=200) > 0).astype(int)
        clf = WeightedLogisticRegression(l2_reg=0.5).fit(X, y)
        probs = clf.predict_proba(X)
        m = compute_pr_and_roc_auc(y, probs)
        self.assertGreater(m["roc_auc"], 0.90)
        self.assertGreater(m["pr_auc"], 0.85)
        self.assertLess(m["brier"], 0.15)

        cal = calibrate_prior_odds(probs, train_prior=0.5, pop_prior=0.01)
        self.assertLess(float(np.mean(cal)), float(np.mean(probs)))

        # Tied scores must produce identical metrics regardless of row order
        y_tie = np.array([1, 0, 1, 0, 1, 0])
        s_tie = np.array([0.9, 0.5, 0.5, 0.5, 0.5, 0.1])
        m1 = compute_pr_and_roc_auc(y_tie, s_tie)
        m2 = compute_pr_and_roc_auc(y_tie[::-1], s_tie[::-1])
        self.assertAlmostEqual(m1["roc_auc"], m2["roc_auc"], places=12)
        self.assertAlmostEqual(m1["pr_auc"], m2["pr_auc"], places=12)

    def test_end_to_end_capped_and_full_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap_dir = _write_synthetic_stl_snapshot(root / "load")
            out_dir = root / "stl"

            for run_mode in ("capped", "full"):
                res = run_statistical_learning(
                    snapshot_dir=snap_dir,
                    output_base_dir=out_dir,
                    mode=run_mode,
                    max_per_cohort=25,
                    k_folds=3,
                    verbose=False,
                )
                self.assertEqual(res["mode"], run_mode)
                mode_dir = out_dir / run_mode
                self.assertTrue((mode_dir / "cv_metrics.csv").exists())
                self.assertTrue((mode_dir / "coefficients.csv").exists())
                self.assertTrue((mode_dir / "pr_and_calibration.png").exists())
                manifest = json.loads((mode_dir / "manifest.json").read_text(encoding="utf-8"))
                self.assertEqual(manifest["mode"], run_mode)
                self.assertGreater(manifest["oof_metrics"]["roc_auc"], 0.80)

            rc = main(
                [
                    "--snapshot-dir",
                    str(snap_dir),
                    "--output-dir",
                    str(out_dir),
                    "--mode",
                    "capped",
                    "--max-per-cohort",
                    "20",
                    "--k-folds",
                    "3",
                    "--quiet",
                ]
            )
            self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
