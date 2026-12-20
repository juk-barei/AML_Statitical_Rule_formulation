"""Tests for H5 score mapping, ordered-trend statistics, and the loader."""
from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from src.scripts.eda._shared.snapshot_io import load_transformed_snapshot
from src.scripts.hypothesis_testing.h5.data import load_h5_frames, s5_score
from src.scripts.hypothesis_testing.h5.trend import (
    cochran_armitage_trend,
    spearman_trend,
)

SNAPSHOT_ID = "phase1_transformed_transform_20261127T224625Z"


class TestScore(unittest.TestCase):
    def test_mapping(self) -> None:
        self.assertEqual(s5_score(0), 1.0)
        self.assertEqual(s5_score(1), 1.0)
        self.assertEqual(s5_score(2), 0.5)
        self.assertEqual(s5_score(3), 0.25)
        self.assertEqual(s5_score(4), 0.125)
        self.assertEqual(s5_score(5), 0.0)
        self.assertTrue(math.isnan(s5_score(float("nan"))))

    def test_array_bounds_and_monotone(self) -> None:
        hops = np.array([0, 1, 2, 3, 4, 5], dtype=float)
        scores = s5_score(hops)
        self.assertTrue(np.all(scores >= 0.0) and np.all(scores <= 1.0))
        self.assertTrue(np.all(np.diff(scores) <= 0.0))


class TestTrend(unittest.TestCase):
    def test_cochran_armitage_increasing(self) -> None:
        x = [1, 2, 3, 4, 5]
        totals = [1000] * 5
        successes = [10, 20, 40, 60, 90]
        res = cochran_armitage_trend(x, successes, totals)
        self.assertGreater(res["z"], 0)
        self.assertLess(res["p_value"], 0.001)

    def test_cochran_armitage_decreasing(self) -> None:
        res = cochran_armitage_trend([1, 2, 3], [90, 40, 10], [100] * 3)
        self.assertLess(res["z"], 0)

    def test_spearman(self) -> None:
        res = spearman_trend(np.repeat([1, 2, 3, 4, 5], 20), np.arange(100))
        self.assertGreater(res["rho"], 0.9)
        self.assertLess(res["p_value"], 0.001)


def _write_fixture(base: Path) -> tuple[Path, Path]:
    snap_dir = base / SNAPSHOT_ID
    snap_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for hop in (1, 2, 3, 4, 5):
        for i in range(4):
            rows.append({
                "wallet_address": f"W{hop}_{i}",
                "wallet_class": "suspicious",
                "primary_seed_address": f"SEED{hop}",
                "min_hop_level": hop,
                "h1_pass_15m": float(i % 2),
                "h2_pass_ge5": float((i + hop) % 2),
                "out_degree_usdt": 2,
                "in_degree_usdt": 2,
                "total_tx_count": 10 + hop,
                "usdt_tx_count": 8,
            })
    wallets = pd.DataFrame(rows)
    holds = pd.DataFrame(
        [{"wallet_address": r["wallet_address"], "avg_hold_time_prop": 60.0 * (r["min_hop_level"] + i)}
         for i, r in enumerate(rows)]
    )
    conn = duckdb.connect(database=":memory:")
    try:
        conn.register("wallet_features", wallets)
        conn.register("holds", holds)
        conn.execute(f"COPY wallet_features TO '{snap_dir / f'{SNAPSHOT_ID}__wallet_features.parquet'}' (FORMAT PARQUET)")
        artifact = base / "2026-01-01_00-00-00_test_s1_hold_time_wallet.parquet"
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
    (snap_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return snap_dir, artifact


class TestLoader(unittest.TestCase):
    def test_frames(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snap_dir, artifact = _write_fixture(Path(tmp))
            snapshot = load_transformed_snapshot(snap_dir)
            frames = load_h5_frames(
                snapshot, artifact_path=artifact, gradient_per_hop=10, h3_per_hop=1, verbose=False
            )
            dist = frames["score_distribution"].set_index("hop")
            self.assertEqual(int(dist.loc[1, "n"]), 4)
            grad = frames["gradient"]
            self.assertEqual(len(grad), 20)
            self.assertAlmostEqual(float(grad.loc[grad["min_hop_level"] == 3, "s5_score"].iloc[0]), 0.25)
            self.assertTrue(grad["log_avg_hold"].notna().all())
            # all fixture wallets have out/in < 8/7 -> no H3 candidate
            self.assertEqual(int(grad["h3_sampled"].sum()), 0)


if __name__ == "__main__":
    unittest.main()
