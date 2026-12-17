"""Tests for the combined Phase-1 H1/H3/H2/H4/H6 rule score."""
from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy.special import expit

from src.scripts.eda._shared.snapshot_io import load_transformed_snapshot
from src.scripts.statistical_learning.combined.data import load_combined_frame
from src.scripts.statistical_learning.combined.main import (
    predict_combined_score,
    predict_combined_tier,
    predict_h5_proximity,
)
from src.scripts.statistical_learning.combined.rules import (
    build_combined_design,
    load_hok_scorer,
    model_feature_indices,
)
from src.scripts.statistical_learning.rule_based.model import RuleBasedScorer

SNAPSHOT_ID = "phase1_transformed_transform_20261127T224625Z"


class TestCombinedDesign(unittest.TestCase):
    def test_design_contains_all_phase1_rules_and_no_h5(self) -> None:
        df = pd.DataFrame(
            {
                "activity_band": ["tx_0_1", "tx_2_4", "tx_5_19", "tx_20_plus"],
                "avg_hold": [10.0, 100.0, 2000.0, 3000.0],
                "in_degree_usdt": [0.0, 2.0, 3.0, 4.0],
                "burst_ratio_usdt": [0.0, 0.4, 0.6, 0.9],
                "log1p_tx_lifetime_days": [2.0, 2.0, 1.0, 1.0],
                "jaccard_index": [0.0, 0.0, 0.01, 0.2],
                "log1p_cv_delta_t_all": [np.nan, 1.2, 1.1, 0.5],
            }
        )
        h1_spec = {"sign": ">=", "cutoff": 1000.0}
        h3_specs = {band: {"sign": ">=", "cutoff": 2.0} for band in df["activity_band"]}
        X, names = build_combined_design(df, h1_spec, h3_specs, RuleBasedScorer())
        self.assertEqual(len(names), 4 + 1 + 4 + 4)
        self.assertNotIn("rule:h5_proximity_le2", names)
        self.assertIn("rule_h2_burst", names)
        self.assertIn("rule_h4_gas_overlap", names)
        self.assertIn("rule_h6_band_cv_delta_t", names)

        idx = {name: i for i, name in enumerate(names)}
        self.assertEqual(X[:, idx["rule:h1_long_hold"]].tolist(), [0.0, 0.0, 1.0, 1.0])
        self.assertEqual(X[:, idx["rule_h2_burst"]].tolist(), [0.0, 0.0, 1.0, 1.0])
        self.assertEqual(X[:, idx["rule_h2_short_lifetime_ge5"]].tolist(), [0.0, 0.0, 1.0, 1.0])
        self.assertEqual(X[:, idx["rule_h4_gas_overlap"]].tolist(), [0.0, 0.0, 1.0, 1.0])
        self.assertEqual(X[:, idx["rule_h6_band_cv_delta_t"]].tolist(), [0.0, 1.0, 1.0, 1.0])
        self.assertEqual(len(model_feature_indices(names, "baseline")), 4)
        self.assertEqual(len(model_feature_indices(names, "hong")), 9)
        self.assertEqual(len(model_feature_indices(names, "hok_rule")), 4)
        self.assertEqual(len(model_feature_indices(names, "combined")), 13)

    def test_load_hok_scorer_reads_existing_thresholds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rule_config.json"
            path.write_text(
                json.dumps(
                    {
                        "thresholds": {
                            "burst_threshold": 0.4,
                            "lifetime_threshold_ge5": 2.0,
                            "gas_jaccard_threshold": 0.1,
                            "cv_dt_threshold_low": 1.3,
                            "cv_dt_threshold_high": 0.7,
                        }
                    }
                ),
                encoding="utf-8",
            )
            scorer, meta = load_hok_scorer("full", path)
            self.assertEqual(scorer.burst_threshold, 0.4)
            self.assertEqual(scorer.lifetime_threshold_ge5, 2.0)
            self.assertEqual(scorer.cv_dt_threshold_high, 0.7)
            self.assertEqual(meta["source"], str(path))


class TestCombinedPredictor(unittest.TestCase):
    def _config(self) -> dict[str, object]:
        return {
            "intercept": -1.0,
            "activity_weights": {"tx_20_plus": 0.5, "tx_0_1": -0.5},
            "platt_calibration": {"slope": 1.0, "intercept": 0.0},
            "components": {
                "h1": {"enabled": True, "sign": ">=", "cutoff": 1000.0, "weight": 1.0},
                "h3": {
                    "enabled": True,
                    "bands": {"tx_20_plus": {"sign": ">=", "cutoff": 5.0, "weight": 2.0}},
                },
                "h2_burst": {"enabled": True, "cutoff": 0.5, "weight": 0.4},
                "h2_short_lifetime": {
                    "enabled": True,
                    "bands": ["tx_5_19", "tx_20_plus"],
                    "cutoff": 1.5,
                    "weight": 0.3,
                },
                "h4_gas_overlap": {"enabled": True, "sign": ">", "cutoff": 0.0, "weight": 0.2},
                "h6_band_cv": {
                    "enabled": True,
                    "low_bands": ["tx_2_4", "tx_5_19"],
                    "high_band": "tx_20_plus",
                    "low_cutoff": 1.0,
                    "high_cutoff": 0.8,
                    "weight": 0.6,
                },
                "h5": {"in_model": False, "cutoff_hops": 2},
            },
            "operating_points": {
                "high": {"threshold": 0.8},
                "medium": {"threshold": 0.5},
                "low": {"threshold": 0.2},
            },
        }

    def test_score_all_components_and_h5_separate(self) -> None:
        cfg = self._config()
        features = {
            "total_tx_count": 150,
            "avg_hold_time_prop": 2000.0,
            "in_degree_usdt": 10.0,
            "burst_ratio_usdt": 0.7,
            "log1p_tx_lifetime_days": 1.0,
            "jaccard_index": 0.1,
            "log1p_cv_delta_t_all": 0.2,
            "graph_distance_hops": 2,
        }
        logit = -1.0 + 0.5 + 1.0 + 2.0 + 0.4 + 0.3 + 0.2 + 0.6
        self.assertAlmostEqual(predict_combined_score(features, cfg), float(expit(logit)), places=12)
        self.assertEqual(predict_combined_tier(0.9, cfg), "high")
        self.assertEqual(predict_combined_tier(0.3, cfg), "low")
        self.assertEqual(predict_combined_tier(0.1, cfg), "none")
        self.assertTrue(predict_h5_proximity(features, cfg))
        self.assertFalse(predict_h5_proximity({**features, "graph_distance_hops": 3}, cfg))
        self.assertIsNone(predict_h5_proximity({**features, "graph_distance_hops": None}, cfg))

    def test_missing_or_noneligible_components_do_not_trigger(self) -> None:
        cfg = self._config()
        features = {
            "total_tx_count": 1,
            "avg_hold_time_prop": None,
            "in_degree_usdt": None,
            "burst_ratio_usdt": None,
            "log1p_tx_lifetime_days": None,
            "jaccard_index": None,
            "log1p_cv_delta_t_all": None,
        }
        logit = -1.0 - 0.5  # tx_0_1 only; every missing rule indicator is 0
        self.assertAlmostEqual(predict_combined_score(features, cfg), float(expit(logit)), places=12)


def _write_fixture(base: Path) -> Path:
    snap = base / SNAPSHOT_ID
    snap.mkdir(parents=True, exist_ok=True)
    rows = []
    for i in range(4):
        rows.append({
            "wallet_address": f"I{i}", "wallet_class": "illicit", "in_degree_usdt": 10 + i,
            "burst_ratio_usdt": 0.8, "log1p_tx_lifetime_days": 1.0, "jaccard_index": 0.2,
            "log1p_cv_delta_t_all": 0.5, "elig_h1": True, "elig_h2_ge5": True,
            "elig_h4": True, "elig_h6_all": True, "total_tx_count": 150 + i,
            "usdt_tx_count": 10, "primary_seed_address": f"S{i}",
        })
    for i in range(4):
        rows.append({
            "wallet_address": f"L{i}", "wallet_class": "licit", "in_degree_usdt": 1,
            "burst_ratio_usdt": 0.1, "log1p_tx_lifetime_days": 2.0, "jaccard_index": 0.0,
            "log1p_cv_delta_t_all": np.nan, "elig_h1": True, "elig_h2_ge5": True,
            "elig_h4": True, "elig_h6_all": True, "total_tx_count": 150 + i,
            "usdt_tx_count": 10, "primary_seed_address": None,
        })
    wallets = pd.DataFrame(rows)
    holds = pd.DataFrame(
        [{"wallet_address": r["wallet_address"], "avg_hold_time_prop": 100.0 + 10 * i} for i, r in enumerate(rows[:3])]
    )
    artifact = base / "2026-01-01_00-00-00_test_s1_hold_time_wallet.parquet"
    conn = duckdb.connect(database=":memory:")
    try:
        conn.register("wallet_features", wallets)
        conn.register("holds", holds)
        conn.execute(f"COPY wallet_features TO '{snap / f'{SNAPSHOT_ID}__wallet_features.parquet'}' (FORMAT PARQUET)")
        conn.execute(f"COPY holds TO '{artifact}' (FORMAT PARQUET)")
    finally:
        conn.close()
    (base / f"{artifact.stem}_manifest.json").write_text(
        json.dumps({"snapshot_id": SNAPSHOT_ID, "n_wallets": len(holds)}), encoding="utf-8"
    )
    manifest = {
        "snapshot": SNAPSHOT_ID, "directory": SNAPSHOT_ID, "phase": 1,
        "stage": "transformed", "schema": "transform", "partial": False,
        "created_at": "2026-11-27T22:54:44+00:00",
        "tables": {"wallet_features": {
            "file": f"{SNAPSHOT_ID}__wallet_features.parquet",
            "rows": len(wallets), "columns": list(wallets.columns),
        }},
    }
    (snap / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return snap


class TestCombinedLoader(unittest.TestCase):
    def test_full_frame_join_and_weights(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snap_dir = _write_fixture(Path(tmp))
            snapshot = load_transformed_snapshot(snap_dir)
            data = load_combined_frame(
                snapshot,
                mode="full",
                artifact_path=Path(tmp) / "2026-01-01_00-00-00_test_s1_hold_time_wallet.parquet",
                verbose=False,
            )
            self.assertEqual(len(data["frame"]), 8)
            self.assertEqual(int(data["y"].sum()), 4)
            self.assertEqual(len(data["weights"]), 8)
            frame = data["frame"].set_index("wallet_address")
            self.assertTrue(math.isfinite(frame.loc["I0", "avg_hold"]))
            self.assertTrue(math.isnan(frame.loc["I3", "avg_hold"]))
            self.assertTrue(np.all(data["weights"] > 0))


if __name__ == "__main__":
    unittest.main()
