"""Synthetic-snapshot tests for S1 out/in USDT volume-ratio diagnostics."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import duckdb
import pandas as pd

from src.scripts.eda._shared.snapshot_io import load_transformed_snapshot
from src.scripts.eda.additional.metrics import compute_s1_ratio_diagnostics
from src.scripts.eda.additional.plots_s1_ratio import plot_s1_out_in_ratio

SNAPSHOT_ID = "phase1_transformed_transform_20261127T224625Z"


def _write_ratio_snapshot(base_dir: Path) -> Path:
    snap_dir = base_dir / SNAPSHOT_ID
    snap_dir.mkdir(parents=True, exist_ok=True)
    rows = [
        # illicit: 4 eligible, 3 >= 0.95, 2 exactly 1.0, median 1.0
        {"wallet_address": "TI0", "wallet_class": "illicit", "in_out_vol_ratio_usdt": 0.5},
        {"wallet_address": "TI1", "wallet_class": "illicit", "in_out_vol_ratio_usdt": 1.0},
        {"wallet_address": "TI2", "wallet_class": "illicit", "in_out_vol_ratio_usdt": 1.0},
        {"wallet_address": "TI3", "wallet_class": "illicit", "in_out_vol_ratio_usdt": 2.0},
        # licit: 2 eligible, 0 >= 0.95
        {"wallet_address": "TL0", "wallet_class": "licit", "in_out_vol_ratio_usdt": 0.1},
        {"wallet_address": "TL1", "wallet_class": "licit", "in_out_vol_ratio_usdt": 0.9},
        # suspicious: 1 eligible, 1 >= 0.95
        {"wallet_address": "TS0", "wallet_class": "suspicious", "in_out_vol_ratio_usdt": 1.5},
        # unlabeled: one NULL (ineligible), one 0.5
        {"wallet_address": "TU0", "wallet_class": "unlabeled", "in_out_vol_ratio_usdt": None},
        {"wallet_address": "TU1", "wallet_class": "unlabeled", "in_out_vol_ratio_usdt": 0.5},
    ]
    wf_df = pd.DataFrame(rows)

    conn = duckdb.connect(database=":memory:")
    try:
        conn.register("wallet_features", wf_df)
        out_pq = str(snap_dir / f"{SNAPSHOT_ID}__wallet_features.parquet").replace("'", "''")
        conn.execute(f"COPY wallet_features TO '{out_pq}' (FORMAT PARQUET)")
    finally:
        conn.close()

    manifest = {
        "snapshot": SNAPSHOT_ID,
        "directory": SNAPSHOT_ID,
        "phase": 1,
        "stage": "transformed",
        "schema": "transform",
        "partial": False,
        "created_at": "2026-11-27T22:54:44+00:00",
        "tables": {
            "wallet_features": {
                "file": f"{SNAPSHOT_ID}__wallet_features.parquet",
                "rows": len(wf_df),
                "columns": list(wf_df.columns),
            },
        },
    }
    (snap_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return snap_dir


class TestS1Ratio(unittest.TestCase):
    def test_ratio_summary_and_frames(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snap_dir = _write_ratio_snapshot(Path(tmp))
            snapshot = load_transformed_snapshot(snap_dir)

            diagnostics = compute_s1_ratio_diagnostics(snapshot)
            summary = diagnostics["summary"].set_index("wallet_class")

            illicit = summary.loc["illicit"]
            self.assertEqual(int(illicit["n_eligible"]), 4)
            self.assertAlmostEqual(float(illicit["p50"]), 1.0, places=6)
            self.assertAlmostEqual(float(illicit["share_ge_threshold"]), 0.75, places=6)
            self.assertAlmostEqual(float(illicit["share_eq_1"]), 0.5, places=6)

            licit = summary.loc["licit"]
            self.assertEqual(int(licit["n_eligible"]), 2)
            self.assertAlmostEqual(float(licit["share_ge_threshold"]), 0.0, places=6)

            self.assertEqual(int(summary.loc["suspicious"]["n_eligible"]), 1)
            self.assertEqual(int(summary.loc["unlabeled"]["n_eligible"]), 1)

            histogram = diagnostics["histogram"]
            self.assertFalse(histogram.empty)
            self.assertTrue((histogram["share"] >= 0.0).all())
            self.assertTrue((histogram["share"] <= 1.0).all())

            ecdf = diagnostics["ecdf"]
            self.assertFalse(ecdf.empty)
            self.assertTrue((ecdf["probability"].between(0.0, 1.0)).all())

    def test_plot_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snap_dir = _write_ratio_snapshot(Path(tmp))
            snapshot = load_transformed_snapshot(snap_dir)
            fig, axes, summary = plot_s1_out_in_ratio(snapshot, out_path=None, verbose=False)
            self.assertEqual(len(axes), 8)
            self.assertEqual(len(summary), 4)
            import matplotlib.pyplot as plt

            plt.close(fig)


if __name__ == "__main__":
    unittest.main()
