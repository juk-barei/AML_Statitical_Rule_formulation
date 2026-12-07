"""Synthetic-snapshot tests for wallet-level S1 holding-time computation."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import duckdb
import pandas as pd

from src.scripts.eda._shared.snapshot_io import load_transformed_snapshot
from src.scripts.eda.additional.hold_time_compute import (
    compute_hold_time_eligibility,
    compute_hold_time_table,
    load_latest_hold_time_frame,
    run_hold_time_compute,
)
from src.scripts.eda.additional.plots_s1_core import _count_denominators

SNAPSHOT_ID = "phase1_transformed_transform_20261127T224625Z"
BASE_TS = pd.Timestamp("2023-09-26 12:00:00+00:00")


def _write_hold_time_snapshot(base_dir: Path) -> Path:
    snap_dir = base_dir / SNAPSHOT_ID
    snap_dir.mkdir(parents=True, exist_ok=True)

    wallet_rows = [
        {"wallet_address": "TW1", "wallet_class": "illicit", "usdt_in_volume": 100.0, "usdt_out_volume": 100.0},
        {"wallet_address": "TW2", "wallet_class": "licit", "usdt_in_volume": 200.0, "usdt_out_volume": 100.0},
        {"wallet_address": "TW4", "wallet_class": "unlabeled", "usdt_in_volume": 50.0, "usdt_out_volume": 100.0},
    ]
    tx_rows = [
        # W1: one IN then a 60s-later OUT -> hold 60 under both methods.
        {"from_address": "TEXT1", "to_address": "TW1", "token_symbol": "USDT", "amount": 100.0,
         "block_timestamp": BASE_TS, "is_valid_for_features": True},
        {"from_address": "TW1", "to_address": "TEXT2", "token_symbol": "USDT", "amount": 100.0,
         "block_timestamp": BASE_TS + pd.Timedelta(seconds=60), "is_valid_for_features": True},
        # W2: IN@0, IN@100, OUT@200 -> FIFO 200, proportional 150.
        {"from_address": "TEXT1", "to_address": "TW2", "token_symbol": "USDT", "amount": 100.0,
         "block_timestamp": BASE_TS, "is_valid_for_features": True},
        {"from_address": "TEXT3", "to_address": "TW2", "token_symbol": "USDT", "amount": 100.0,
         "block_timestamp": BASE_TS + pd.Timedelta(seconds=100), "is_valid_for_features": True},
        {"from_address": "TW2", "to_address": "TEXT4", "token_symbol": "USDT", "amount": 100.0,
         "block_timestamp": BASE_TS + pd.Timedelta(seconds=200), "is_valid_for_features": True},
        # W4: IN 50 then OUT 100 -> covered 50, excess 50 (pre-funded), hold 10.
        {"from_address": "TEXT5", "to_address": "TW4", "token_symbol": "USDT", "amount": 50.0,
         "block_timestamp": BASE_TS, "is_valid_for_features": True},
        {"from_address": "TW4", "to_address": "TEXT6", "token_symbol": "USDT", "amount": 100.0,
         "block_timestamp": BASE_TS + pd.Timedelta(seconds=10), "is_valid_for_features": True},
    ]
    wf_df = pd.DataFrame(wallet_rows)
    tx_df = pd.DataFrame(tx_rows)

    conn = duckdb.connect(database=":memory:")
    try:
        for name, frame in (("wallet_features", wf_df), ("clean_transactions", tx_df)):
            conn.register(name, frame)
            out_pq = str(snap_dir / f"{SNAPSHOT_ID}__{name}.parquet").replace("'", "''")
            conn.execute(f"COPY {name} TO '{out_pq}' (FORMAT PARQUET)")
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
            "clean_transactions": {
                "file": f"{SNAPSHOT_ID}__clean_transactions.parquet",
                "rows": len(tx_df),
                "columns": list(tx_df.columns),
            },
        },
    }
    (snap_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return snap_dir


class TestHoldTimeCompute(unittest.TestCase):
    def test_compute_and_write_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap_dir = _write_hold_time_snapshot(root)
            snapshot = load_transformed_snapshot(snap_dir)
            frame = compute_hold_time_table(snapshot)

            self.assertEqual(len(frame), 3)
            indexed = frame.set_index("wallet_address")

            w1 = indexed.loc["TW1"]
            self.assertAlmostEqual(float(w1["avg_hold_time_prop"]), 60.0, places=6)
            self.assertAlmostEqual(float(w1["avg_hold_time_fifo"]), 60.0, places=6)

            w2 = indexed.loc["TW2"]
            self.assertAlmostEqual(float(w2["avg_hold_time_prop"]), 150.0, places=6)
            self.assertAlmostEqual(float(w2["avg_hold_time_fifo"]), 200.0, places=6)

            w4 = indexed.loc["TW4"]
            self.assertEqual(int(w4["n_out_partial"]), 1)
            self.assertAlmostEqual(float(w4["excess_out_vol"]), 50.0, places=6)
            self.assertAlmostEqual(float(w4["avg_hold_time_prop"]), 10.0, places=6)

            result = run_hold_time_compute(snapshot_dir=snap_dir, output_dir=root / "out", verbose=False)
            artifact = Path(result["artifact_path"])
            self.assertTrue(artifact.exists())
            self.assertTrue(Path(result["manifest_path"]).exists())

            cached = load_latest_hold_time_frame(snapshot, output_dir=root / "out")
            self.assertIsNotNone(cached)
            self.assertEqual(len(cached), 3)

            missing = load_latest_hold_time_frame(snapshot, output_dir=root / "empty")
            self.assertIsNone(missing)

            conn = duckdb.connect(database=":memory:")
            try:
                written = conn.execute(f"SELECT COUNT(*) FROM read_parquet('{str(artifact).replace(chr(39), chr(39) * 2)}')").fetchone()[0]
            finally:
                conn.close()
            self.assertEqual(int(written), 3)

    def test_eligibility_funnel_and_denominators(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap_dir = _write_hold_time_snapshot(root)
            snapshot = load_transformed_snapshot(snap_dir)
            frame = compute_hold_time_table(snapshot)

            funnel = compute_hold_time_eligibility(snapshot, frame)
            self.assertEqual(
                set(funnel["wallet_class"]),
                {"illicit", "suspicious", "licit", "unlabeled"},
            )
            indexed = funnel.set_index("wallet_class")
            illicit = indexed.loc["illicit"]
            self.assertEqual(int(illicit["total"]), 1)
            self.assertEqual(int(illicit["eligible"]), 1)
            self.assertEqual(int(illicit["matched"]), 1)
            self.assertEqual(int(illicit["positive"]), 1)
            self.assertAlmostEqual(float(illicit["pct_eligible"]), 1.0, places=6)
            self.assertEqual(int(indexed.loc["suspicious"]["total"]), 0)

            denom_frame = pd.DataFrame(
                {"avg_hold_time_prop": [10.0, 0.0, float("nan")]}
            )
            eligible_n, matched_n, positive_n = _count_denominators(denom_frame)
            self.assertEqual((eligible_n, matched_n, positive_n), (3, 2, 1))


if __name__ == "__main__":
    unittest.main()
