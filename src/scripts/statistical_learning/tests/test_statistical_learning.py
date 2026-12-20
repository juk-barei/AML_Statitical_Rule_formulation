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
            band_tx = (0, 3, 10, 40)[i % 4]
            row: dict[str, object] = {
                "wallet_address": f"T{cohort[:2].upper()}{i:04d}",
                "wallet_class": cohort,
                "total_tx_count": band_tx,
                "usdt_tx_count": band_tx if i % 3 != 0 else 0,
                "primary_seed_address": f"TSEED{i % 5:02d}" if cohort != "licit" else None,
                "min_hop_level": float((i % 5) + 1) if cohort == "suspicious" else None,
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
    def test_derive_stl_stratification_columns(self) -> None:
        from src.scripts.statistical_learning.shared.preprocessing import (
            derive_stl_stratification_columns,
        )

        df_in = pd.DataFrame({"total_tx_count": [0, 1, 2, 4, 5, 19, 20, 150], "usdt_tx_count": [0, 1, 0, 2, 5, 0, 10, 50]})
        out = derive_stl_stratification_columns(df_in)
        self.assertEqual(
            out["activity_band"].tolist(),
            ["tx_0_1", "tx_0_1", "tx_2_4", "tx_2_4", "tx_5_19", "tx_5_19", "tx_20_plus", "tx_20_plus"],
        )
        self.assertEqual(out["has_usdt"].tolist(), [False, True, False, True, True, False, True, True])
        with self.assertRaises(ValueError):
            derive_stl_stratification_columns(pd.DataFrame({"usdt_tx_count": [1]}))

    def test_fold_preprocessor_zero_leakage(self) -> None:
        from src.scripts.statistical_learning.shared.preprocessing import (
            DERIVED_FEATURES,
        )

        self.assertNotIn("band_tx_2_4_x_log1p_cv_delta_t_all", DERIVED_FEATURES)
        train_df = pd.DataFrame(
            {
                **{c: np.linspace(0.0, 10.0, 20) for c in CONTINUOUS_FEATURES},
                **{f: np.ones(20, dtype=bool) for f in ELIGIBILITY_FLAGS},
                "activity_band": np.tile(["tx_2_4", "tx_5_19", "tx_20_plus", "tx_0_1"], 5),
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
        # Training columns (including derived interactions) must be standardized
        X_tr = pre.transform(train_df)
        self.assertAlmostEqual(float(np.mean(X_tr[:, -1])), 0.0, places=6)
        self.assertAlmostEqual(float(np.std(X_tr[:, -1])), 1.0, places=6)

    def test_weighted_glm_and_metrics(self) -> None:
        rng = np.random.default_rng(7)
        X = rng.normal(size=(200, 3))
        y = (X[:, 0] - 0.5 * X[:, 1] + rng.normal(scale=0.3, size=200) > 0).astype(int)
        clf = WeightedLogisticRegression(l2_reg=1e-2).fit(X, y)
        probs = clf.predict_proba(X)
        m = compute_pr_and_roc_auc(y, probs)
        self.assertGreater(m["roc_auc"], 0.90)
        self.assertGreater(m["pr_auc"], 0.85)
        self.assertLess(m["brier"], 0.15)

        # Scaling sample weights or duplicating rows identically must leave L2 GLM weights invariant
        clf_scaled = WeightedLogisticRegression(l2_reg=1e-2).fit(X, y, sample_weight=np.full(200, 100.0))
        clf_duped = WeightedLogisticRegression(l2_reg=1e-2).fit(np.vstack([X, X]), np.concatenate([y, y]))
        assert clf.weights_ is not None and clf_scaled.weights_ is not None and clf_duped.weights_ is not None
        np.testing.assert_allclose(clf.weights_, clf_scaled.weights_, atol=1e-5)
        np.testing.assert_allclose(clf.weights_, clf_duped.weights_, atol=1e-5)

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
                cv_files = list(mode_dir.glob("*_cv_metrics.csv"))
                coef_files = list(mode_dir.glob("*_coefficients.csv"))
                self.assertEqual(len(cv_files), 1)
                self.assertEqual(len(coef_files), 1)
                self.assertTrue(any(mode_dir.glob("*_pr_and_calibration.png")))
                cv_df = pd.read_csv(cv_files[0])
                self.assertTrue(any(str(f).startswith("band_tx_") for f in cv_df["fold"]))
                coef_df = pd.read_csv(coef_files[0]).set_index("feature")
                for feat in ("log1p_min_passthrough_sec_usdt", "in_out_vol_ratio_usdt", "band_tx_5_19"):
                    self.assertNotAlmostEqual(float(coef_df.loc[feat, "mean_coef"]), 0.0, places=6)
                manifest = json.loads(Path(res["manifest_path"]).read_text(encoding="utf-8"))
                self.assertEqual(manifest["mode"], run_mode)
                self.assertIsNotNone(manifest["suspicious_monotonicity"])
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

    def test_group_cv_gbdt_rule_based_and_stratified_eval(self) -> None:
        from src.scripts.statistical_learning.ml.model import (
            WeightedGBDT,
            check_suspicious_monotonicity,
            compute_stratified_metrics,
            out_of_fold_platt_calibrate,
            outer_holdout_split,
        )
        from src.scripts.statistical_learning.rule_based import (
            RuleBasedScorer,
            evaluate_rule_based,
        )
        from src.scripts.statistical_learning.shared.preprocessing import (
            stratified_group_kfold_indices,
            temporal_era_split,
        )

        rng = np.random.default_rng(7)
        n = 120
        seeds = np.repeat([f"seed_{i}" for i in range(20)], 6)
        bands = np.tile(["tx_0_1", "tx_2_4", "tx_5_19"], n // 3)
        y = np.tile([0, 1], n // 2)
        df = pd.DataFrame(
            {
                "wallet_address": [f"w_{i}" for i in range(n)],
                "primary_seed_address": seeds,
                "activity_band": bands,
                "has_usdt": np.ones(n, dtype=int),
                "first_tx_ts": np.arange(n, dtype=float),
                "burst_ratio_usdt": np.where(y == 1, 0.8, 0.1) + rng.normal(0, 0.05, n),
                "jaccard_index": np.where(y == 1, 0.3, 0.0),
                "log1p_cv_delta_t_all": np.where(y == 1, 1.5, 0.2),
            }
        )
        folds = stratified_group_kfold_indices(df, y, k_folds=4, seed=42)
        for s in np.unique(seeds):
            self.assertEqual(len(np.unique(folds[seeds == s])), 1)

        t_split = temporal_era_split(df)
        self.assertIsNotNone(t_split)

        dev_mask, holdout_mask = outer_holdout_split(seeds, y=y, holdout_frac=0.2, seed=42)
        self.assertTrue(np.any(dev_mask) and np.any(holdout_mask))
        self.assertEqual(len(set(seeds[dev_mask]) & set(seeds[holdout_mask])), 0)
        self.assertEqual(len(np.unique(y[holdout_mask])), 2)

        X = df[["burst_ratio_usdt", "jaccard_index", "log1p_cv_delta_t_all"]].to_numpy()
        gbdt = WeightedGBDT(n_estimators=15, learning_rate=0.2, max_depth=3).fit(X[dev_mask], y[dev_mask])
        probs = gbdt.predict_proba(X)
        cal = out_of_fold_platt_calibrate(probs, y, folds)
        strat = compute_stratified_metrics(y, cal, bands)
        self.assertIn("overall", strat)
        self.assertGreater(strat["overall"]["roc_auc"], 0.85)

        # Depth-3 GBDT must learn pure XOR feature interactions that single stumps cannot separate
        X_xor = rng.uniform(-1.0, 1.0, size=(200, 2))
        y_xor = ((X_xor[:, 0] > 0) ^ (X_xor[:, 1] > 0)).astype(int)
        gbdt_xor = WeightedGBDT(n_estimators=20, learning_rate=0.3, max_depth=3, l2_reg=0.1).fit(X_xor, y_xor)
        xor_m = compute_pr_and_roc_auc(y_xor, gbdt_xor.predict_proba(X_xor))
        self.assertGreater(xor_m["roc_auc"], 0.90)

        rb = evaluate_rule_based(df, y, scorer=RuleBasedScorer())
        self.assertGreater(rb["overall"]["roc_auc"], 0.85)

        hops = np.array([1, 2, 3, 4, 5] * 4, dtype=float)
        hop_scores = 1.0 - 0.15 * hops
        mono = check_suspicious_monotonicity(hop_scores, hops)
        self.assertEqual(mono["is_monotone_nonincreasing"], 1.0)

    def test_rule_based_theory_alignment_and_runner(self) -> None:
        from src.scripts.statistical_learning.rule_based import (
            RuleBasedScorer,
            run_rule_based,
        )

        # Verify H2 (burst + ge5 short lifetime) and H6 sign flip (high cv in tx_2_4/tx_5_19, low cv in tx_20_plus; NULL never fires)
        df_rules = pd.DataFrame(
            {
                "burst_ratio_usdt": [0.8, 0.1, 0.8, 0.1, 0.1],
                "activity_band": ["tx_5_19", "tx_0_1", "tx_20_plus", "tx_20_plus", "tx_20_plus"],
                "log1p_tx_lifetime_days": [0.5, 0.5, 0.5, 3.0, 3.0],
                "jaccard_index": [0.2, 0.0, 0.2, 0.0, 0.0],
                "log1p_cv_delta_t_all": [1.5, 1.5, 0.3, 1.5, float("nan")],
            }
        )
        scorer = RuleBasedScorer()
        S = scorer.extract_rule_matrix(df_rules)
        self.assertEqual(S[0].tolist(), [1.0, 1.0, 1.0, 1.0])
        self.assertEqual(S[1].tolist(), [0.0, 0.0, 0.0, 0.0])
        self.assertEqual(S[2].tolist(), [1.0, 1.0, 1.0, 1.0])
        self.assertEqual(S[3].tolist(), [0.0, 0.0, 0.0, 0.0])
        self.assertEqual(S[4].tolist(), [0.0, 0.0, 0.0, 0.0])

        y_rules = np.array([1, 0, 1, 0, 0])
        scorer.fit(df_rules, y_rules)
        probs = scorer.predict_proba(df_rules)
        self.assertGreater(probs[0], probs[1])
        self.assertGreater(probs[2], probs[3])

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            snap_dir = _write_synthetic_stl_snapshot(tmp_path)
            out_dir = tmp_path / "rb_out"
            manifest = run_rule_based(
                snapshot_dir=snap_dir,
                output_base_dir=out_dir,
                mode="capped",
                max_per_cohort=25,
                k_folds=3,
                verbose=False,
            )
            self.assertEqual(manifest["mode"], "capped")
            cv_files = list((out_dir / "capped").glob("*_cv_metrics.csv"))
            rw_files = list((out_dir / "capped").glob("*_rule_weights.csv"))
            self.assertEqual(len(cv_files), 1)
            self.assertEqual(len(rw_files), 1)
            cv_df = pd.read_csv(cv_files[0])
            self.assertTrue(any(str(f).startswith("band_tx_") for f in cv_df["fold"]))
            rw_df = pd.read_csv(rw_files[0]).set_index("rule")
            self.assertIn("rule_h2_burst", rw_df.index)
            self.assertNotIn("rule_h1_burst", rw_df.index)
            self.assertNotAlmostEqual(float(rw_df.loc["rule_h2_short_lifetime_ge5", "mean_weight"]), 0.0, places=6)
            self.assertNotAlmostEqual(float(rw_df.loc["rule_h6_band_cv_delta_t", "mean_weight"]), 0.0, places=6)
            rule_cfg_files = list((out_dir / "capped").glob("*_rule_config.json"))
            self.assertEqual(len(rule_cfg_files), 1)
            self.assertTrue(any((out_dir / "capped").glob("*_manifest.json")))

            from src.scripts.statistical_learning.rule_based.model import (
                predict_wallet_from_rule_config,
            )

            rule_cfg = json.loads(rule_cfg_files[0].read_text(encoding="utf-8"))
            self.assertIn("rule_h2_burst", rule_cfg["weights"])
            p_rb = predict_wallet_from_rule_config(
                {"burst_ratio_usdt": 0.9, "activity_band": "tx_5_19", "log1p_tx_lifetime_days": 0.5, "jaccard_index": 0.3, "log1p_cv_delta_t_all": 1.5},
                rule_cfg,
            )
            self.assertGreaterEqual(p_rb, 0.0)
            self.assertLessEqual(p_rb, 1.0)
            # Null CV on tx_20_plus must match finite non-triggering CV (neither fires s_h6)
            p_null_cv = predict_wallet_from_rule_config(
                {"burst_ratio_usdt": 0.0, "activity_band": "tx_20_plus", "log1p_tx_lifetime_days": 3.0, "jaccard_index": 0.0, "log1p_cv_delta_t_all": None},
                rule_cfg,
            )
            p_high_cv = predict_wallet_from_rule_config(
                {"burst_ratio_usdt": 0.0, "activity_band": "tx_20_plus", "log1p_tx_lifetime_days": 3.0, "jaccard_index": 0.0, "log1p_cv_delta_t_all": 1.5},
                rule_cfg,
            )
            self.assertAlmostEqual(p_null_cv, p_high_cv, places=12)

    def test_ml_model_json_export_and_predict(self) -> None:
        from src.scripts.statistical_learning.ml.model import (
            predict_wallet_from_ml_model,
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            snap_dir = _write_synthetic_stl_snapshot(tmp_path)
            out_dir = tmp_path / "ml_out"
            run_statistical_learning(
                snapshot_dir=snap_dir,
                output_base_dir=out_dir,
                mode="capped",
                max_per_cohort=25,
                k_folds=3,
                verbose=False,
            )
            ml_files = list((out_dir / "capped").glob("*_ml_model.json"))
            self.assertEqual(len(ml_files), 1)
            artifact = json.loads(ml_files[0].read_text(encoding="utf-8"))
            sample_feat = {"log1p_total_tx_count": 2.0, "burst_ratio_usdt": 0.8, "activity_band": "tx_5_19"}
            p_glm = predict_wallet_from_ml_model(sample_feat, artifact, tier="glm")
            p_gbdt = predict_wallet_from_ml_model(sample_feat, artifact, tier="gbdt")
            self.assertGreaterEqual(p_glm, 0.0)
            self.assertLessEqual(p_glm, 1.0)
            self.assertGreaterEqual(p_gbdt, 0.0)
            self.assertLessEqual(p_gbdt, 1.0)
            self.assertIn("trees", artifact["gbdt"])
            self.assertIn("platt_calibration", artifact["gbdt"])

    def test_duckdb_first_tx_ts_fallback_enables_temporal_era_split(self) -> None:
        from src.scripts.statistical_learning.rule_based import run_rule_based

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap_dir = _write_synthetic_stl_snapshot(root / "load")
            con = duckdb.connect(database=":memory:")
            wf_df = con.execute(
                f"SELECT wallet_address FROM read_parquet('{snap_dir / f'{SNAPSHOT_ID}__wallet_features.parquet'}')"
            ).fetchdf()
            # Build clean_transactions.parquet WITHOUT adding first_tx_ts to wallet_features
            tx_df = pd.DataFrame(
                {
                    "from_address": wf_df["wallet_address"],
                    "to_address": ["TRECEIVER000"] * len(wf_df),
                    "block_timestamp": pd.date_range("2025-01-01", periods=len(wf_df), freq="1h", tz="UTC"),
                    "is_valid_for_features": [True] * len(wf_df),
                }
            )
            tx_name = f"{SNAPSHOT_ID}__clean_transactions.parquet"
            con.register("tx_df", tx_df)
            con.execute(f"COPY tx_df TO '{snap_dir / tx_name}' (FORMAT PARQUET)")
            con.close()
            manifest_path = snap_dir / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["tables"]["clean_transactions"] = {
                "file": tx_name,
                "rows": len(tx_df),
                "columns": list(tx_df.columns),
            }
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

            ml_out = root / "ml_out"
            rb_out = root / "rb_out"
            run_statistical_learning(snapshot_dir=snap_dir, output_base_dir=ml_out, mode="capped", max_per_cohort=25, k_folds=3, verbose=False)
            run_rule_based(snapshot_dir=snap_dir, output_base_dir=rb_out, mode="capped", max_per_cohort=25, k_folds=3, verbose=False)
            ml_cv = pd.read_csv(next((ml_out / "capped").glob("*_cv_metrics.csv")))
            rb_cv = pd.read_csv(next((rb_out / "capped").glob("*_cv_metrics.csv")))
            self.assertIn("temporal_forward", set(ml_cv["fold"].astype(str)))
            self.assertIn("temporal_forward", set(rb_cv["fold"].astype(str)))

    def test_memory_safe_fit_transform_binned_gbdt_and_large_frame_cv(self) -> None:
        import importlib
        from unittest.mock import patch

        ml_main_mod = importlib.import_module("src.scripts.statistical_learning.ml.main")
        from src.scripts.statistical_learning.ml.model import WeightedGBDT
        from src.scripts.statistical_learning.shared.preprocessing import (
            stratified_group_kfold_indices,
        )

        # 1. FoldPreprocessor.fit_transform must match fit().transform() exactly
        rng = np.random.default_rng(11)
        df_pre = pd.DataFrame(
            {
                **{c: rng.normal(loc=1.0, scale=0.8, size=60) for c in CONTINUOUS_FEATURES},
                **{f: rng.integers(0, 2, size=60) for f in ELIGIBILITY_FLAGS},
                "activity_band": np.tile(["tx_0_1", "tx_2_4", "tx_5_19", "tx_20_plus"], 15),
            }
        )
        df_pre.loc[0, "amount_cv_usdt"] = np.nan
        w_pre = rng.uniform(0.5, 2.0, size=60)
        x_ft = FoldPreprocessor().fit_transform(df_pre, sample_weight=w_pre)
        x_two = FoldPreprocessor().fit(df_pre, sample_weight=w_pre).transform(df_pre)
        np.testing.assert_allclose(x_ft, x_two, atol=1e-12)

        # 2. Binned WeightedGBDT handles NaNs and boundary values cleanly via _predict_into
        x_nan = np.array([[0.0, 1.0], [1.0, 0.0], [np.nan, 1.0], [np.nan, 0.0], [0.2, 0.8], [0.9, 0.1]])
        y_nan = np.array([1, 0, 1, 0, 1, 0])
        gbdt_nan = WeightedGBDT(n_estimators=5, learning_rate=0.2, max_depth=2).fit(x_nan, y_nan)
        probs_nan = gbdt_nan.predict_proba(x_nan)
        self.assertEqual(probs_nan.shape, (6,))
        self.assertTrue(np.all(np.isfinite(probs_nan)))

        # 3. Vectorized stratified_group_kfold_indices handles mixed multi-row + singleton groups
        n_mix = 240
        seeds_mix = np.array(([f"seed_{i // 4}" for i in range(40)] + [f"solo_{i}" for i in range(200)]), dtype=object)
        df_mix = pd.DataFrame(
            {
                "wallet_address": [f"w_{i}" for i in range(n_mix)],
                "primary_seed_address": [s if str(s).startswith("seed_") else None for s in seeds_mix],
                "activity_band": np.tile(["tx_0_1", "tx_2_4", "tx_5_19", "tx_20_plus"], n_mix // 4),
                "has_usdt": np.tile([0, 1], n_mix // 2),
            }
        )
        y_mix = np.array([1] * 40 + [0] * 200)
        folds_mix = stratified_group_kfold_indices(df_mix, y_mix, k_folds=5, seed=42)
        for seed_val in {s for s in seeds_mix if str(s).startswith("seed_")}:
            self.assertEqual(len(np.unique(folds_mix[seeds_mix == seed_val])), 1)
        self.assertEqual(sorted(np.unique(folds_mix).tolist()), [0, 1, 2, 3, 4])

        # 4. Large-frame guard forces sequential CV even when n_jobs > 1
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            snap_dir = _write_synthetic_stl_snapshot(tmp_path)
            out_dir = tmp_path / "seq_guard"
            with (
                patch.object(ml_main_mod, "_LARGE_FRAME_SEQUENTIAL_THRESHOLD", 10),
                patch.object(ml_main_mod, "ProcessPoolExecutor", side_effect=AssertionError("ProcessPoolExecutor must not spawn above threshold")),
            ):
                res = run_statistical_learning(
                    snapshot_dir=snap_dir,
                    output_base_dir=out_dir,
                    mode="capped",
                    max_per_cohort=25,
                    k_folds=3,
                    n_jobs=4,
                    verbose=False,
                )
            self.assertGreater(res["oof_metrics"]["roc_auc"], 0.80)

    def test_phase4_parity_ties_and_holdout_guards(self) -> None:
        from scipy import stats

        from src.scripts.statistical_learning.ml.model import (
            check_suspicious_monotonicity,
            outer_holdout_split,
            predict_wallet_from_ml_model,
        )
        from src.scripts.statistical_learning.rule_based import run_rule_based
        from src.scripts.statistical_learning.rule_based.model import (
            predict_wallet_from_rule_config,
        )

        # 1. Tie-averaged Spearman in check_suspicious_monotonicity
        hops = np.repeat([1.0, 2.0, 3.0, 4.0, 5.0], 4)
        scores = np.array([0.9, 0.9, 0.8, 0.8, 0.7, 0.7, 0.6, 0.6, 0.5, 0.5, 0.4, 0.4, 0.3, 0.3, 0.2, 0.2, 0.1, 0.1, 0.05, 0.05])
        mono = check_suspicious_monotonicity(scores, hops)
        expected_rho = float(stats.spearmanr(hops, scores).statistic)  # type: ignore[attr-defined]
        self.assertAlmostEqual(mono["spearman_rho"], expected_rho, places=10)

        # 2. outer_holdout_split must not exhaust a 1-group class from dev_mask
        groups_single = np.array(["pos_only", "pos_only", "neg_1", "neg_2", "neg_3"])
        y_single = np.array([1, 1, 0, 0, 0])
        dev_m, hold_m = outer_holdout_split(groups_single, y=y_single, holdout_frac=0.5, seed=42)
        self.assertTrue(np.any(dev_m & (y_single == 1)))
        self.assertTrue(np.any(hold_m))

        # 3. Serving helpers derive activity_band from total_tx_count and handle NaN/strings
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            snap_dir = _write_synthetic_stl_snapshot(tmp_path)
            ml_out = tmp_path / "ml_out"
            rb_out = tmp_path / "rb_out" / "capped"
            run_statistical_learning(
                snapshot_dir=snap_dir, output_base_dir=ml_out, mode="capped", max_per_cohort=25, k_folds=3, verbose=False
            )
            run_rule_based(
                snapshot_dir=snap_dir, output_base_dir=rb_out, mode="capped", max_per_cohort=25, k_folds=3, verbose=False
            )
            # Double-nesting guard: passing .../capped must not create .../capped/capped
            self.assertFalse((rb_out / "capped").exists())
            ml_art = json.loads(next((ml_out / "capped").glob("*_ml_model.json")).read_text(encoding="utf-8"))
            rb_cfg = json.loads(next(rb_out.glob("*_rule_config.json")).read_text(encoding="utf-8"))

            feat_explicit = {
                "total_tx_count": 25,
                "activity_band": "tx_20_plus",
                "burst_ratio_usdt": 0.9,
                "log1p_tx_lifetime_days": 0.5,
                "jaccard_index": 0.3,
                "log1p_cv_delta_t_all": 0.2,
                "elig_h1": float("nan"),
                "amount_cv_usdt": "invalid",
            }
            feat_derived = {**feat_explicit}
            del feat_derived["activity_band"]
            self.assertAlmostEqual(
                predict_wallet_from_ml_model(feat_explicit, ml_art, tier="glm"),
                predict_wallet_from_ml_model(feat_derived, ml_art, tier="glm"),
                places=12,
            )
            self.assertAlmostEqual(
                predict_wallet_from_rule_config(feat_explicit, rb_cfg),
                predict_wallet_from_rule_config(feat_derived, rb_cfg),
                places=12,
            )


if __name__ == "__main__":
    unittest.main()
