"""Tests for the Hong score indicators, design, predictor, and loader."""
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
from src.scripts.statistical_learning.hong.data import load_hong_frame
from src.scripts.statistical_learning.hong.main import (
    predict_hong_score,
    predict_hong_tier,
)
from src.scripts.statistical_learning.hong.rules import (
    ACTIVITY_BANDS,
    build_design,
    indicator,
    select_banded_h3,
    select_sign_cutoff,
)
from src.scripts.statistical_learning.hong.score import (
    select_threshold,
    threshold_metrics,
)

SNAPSHOT_ID = "phase1_transformed_transform_20261127T224625Z"


class TestRules(unittest.TestCase):
    def test_select_long_hold_sign_and_cutoff(self) -> None:
        values = np.arange(1, 101, dtype=float)
        y = (values >= 80).astype(float)
        w = np.ones_like(values)
        spec = select_sign_cutoff(values, y, w, variable="avg_hold_time_prop")
        assert spec is not None
        self.assertEqual(spec["sign"], ">=")
        self.assertGreaterEqual(spec["cutoff"], 70.0)
        self.assertLessEqual(spec["cutoff"], 85.0)
        self.assertGreater(spec["fbeta"], 0.9)

    def test_banded_h3_specs(self) -> None:
        rows = []
        for band in ACTIVITY_BANDS:
            for i in range(100):
                rows.append({"activity_band": band, "in_degree_usdt": i})
        df = pd.DataFrame(rows)
        y = (df["in_degree_usdt"] >= 80).astype(int).to_numpy()
        w = np.ones(len(df))
        specs = select_banded_h3(df, y, w)
        self.assertEqual(set(specs), set(ACTIVITY_BANDS))
        for band in ACTIVITY_BANDS:
            self.assertEqual(specs[band]["sign"], ">=")

    def test_indicator_missing_never_passes(self) -> None:
        spec = {"sign": ">=", "cutoff": 10.0}
        out = indicator(pd.Series([5.0, 10.0, np.nan]), spec)
        self.assertEqual(out.tolist(), [0.0, 1.0, 0.0])

    def test_design_columns(self) -> None:
        df = pd.DataFrame(
            {
                "activity_band": ["tx_0_1", "tx_100_plus"],
                "avg_hold": [10.0, 10000.0],
                "in_degree_usdt": [1.0, 10.0],
            }
        )
        X, names = build_design(
            df,
            h1_spec={"sign": ">=", "cutoff": 1000.0},
            h3_specs={b: {"sign": ">=", "cutoff": 5.0} for b in ACTIVITY_BANDS},
        )
        self.assertEqual(X.shape[0], 2)
        self.assertEqual(len(names), 4 + 1 + 4)
        self.assertIn("rule:h1_long_hold", names)


class TestThresholds(unittest.TestCase):
    def test_select_threshold(self) -> None:
        y = np.array([1] * 10 + [0] * 90, dtype=float)
        p = np.r_[np.linspace(0.9, 0.1, 10), np.linspace(0.05, 0.0, 90)]
        w = np.ones_like(y)
        sel = select_threshold(y, p, w, 1.0)
        self.assertGreater(sel["fbeta"], 0.9)
        m = threshold_metrics(y, p, w, 1.0, sel["threshold"])
        self.assertAlmostEqual(m["fbeta"], sel["fbeta"], places=12)


class TestPredictor(unittest.TestCase):
    def test_score_and_tier(self) -> None:
        config = {
            "intercept": -1.0,
            "activity_weights": {"tx_20_plus": 0.5},
            "platt_calibration": {"slope": 1.0, "intercept": 0.0},
            "components": {
                "h1": {"enabled": True, "sign": ">=", "cutoff": 1000.0, "weight": 1.0},
                "h3": {
                    "enabled": True,
                    "bands": {"tx_20_plus": {"sign": ">=", "cutoff": 5.0, "weight": 2.0}},
                },
            },
            "operating_points": {
                "high": {"threshold": 0.8},
                "medium": {"threshold": 0.5},
                "low": {"threshold": 0.2},
            },
        }
        features = {"total_tx_count": 150, "avg_hold_time_prop": 2000.0, "in_degree_usdt": 10.0}
        logit = -1.0 + 0.5 + 1.0 + 2.0
        self.assertAlmostEqual(predict_hong_score(features, config), float(expit(logit)), places=12)
        self.assertEqual(predict_hong_tier(0.9, config), "high")
        self.assertEqual(predict_hong_tier(0.3, config), "low")
        self.assertEqual(predict_hong_tier(0.1, config), "none")


def _write_fixture(base: Path) -> Path:
    snap = base / SNAPSHOT_ID
    snap.mkdir(parents=True, exist_ok=True)
    rows = []
    for i in range(4):
        rows.append({
            "wallet_address": f"I{i}", "wallet_class": "illicit", "in_degree_usdt": 10 + i,
            "out_degree_usdt": 5, "amount_cv_usdt": 1.0, "fan_out_in_ratio_usdt": 1.0,
            "in_out_vol_ratio_usdt": 1.0, "elig_h1": True, "elig_h3": True,
            "total_tx_count": 150 + i, "usdt_tx_count": 10, "primary_seed_address": f"S{i}",
        })
    for i in range(4):
        rows.append({
            "wallet_address": f"L{i}", "wallet_class": "licit", "in_degree_usdt": 1,
            "out_degree_usdt": 1, "amount_cv_usdt": 1.0, "fan_out_in_ratio_usdt": 1.0,
            "in_out_vol_ratio_usdt": 1.0, "elig_h1": True, "elig_h3": True,
            "total_tx_count": 150 + i, "usdt_tx_count": 10, "primary_seed_address": None,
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


class TestLoader(unittest.TestCase):
    def test_full_frame_join_and_weights(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snap_dir = _write_fixture(Path(tmp))
            snapshot = load_transformed_snapshot(snap_dir)
            data = load_hong_frame(
                snapshot, mode="full", artifact_path=Path(tmp) / "2026-01-01_00-00-00_test_s1_hold_time_wallet.parquet",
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
