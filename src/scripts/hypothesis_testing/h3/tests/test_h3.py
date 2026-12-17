"""Tests for H3 windowed geometry (same-window degree + CV) and loader."""
from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

import duckdb
import pandas as pd

from src.scripts.eda._shared.snapshot_io import load_transformed_snapshot
from src.scripts.hypothesis_testing.h3.data import load_h3_window_frame, window_pass

SNAPSHOT_ID = "phase1_transformed_transform_20261127T224625Z"


class TestWindowPass(unittest.TestCase):
    def test_fanout_strict_gt_seven(self) -> None:
        ts = [i * 60 for i in range(8)]
        cp = [f"C{i}" for i in range(8)]
        amt = [100.0] * 8
        res = window_pass(ts, cp, amt, degree_threshold=8)
        self.assertTrue(res["pass"])
        self.assertEqual(res["max_degree"], 8)
        self.assertAlmostEqual(res["min_cv_at_max_degree"], 0.0, places=9)

    def test_fanout_seven_distinct_fails(self) -> None:
        ts = [i * 60 for i in range(7)]
        cp = [f"C{i}" for i in range(7)]
        res = window_pass(ts, cp, [100.0] * 7, degree_threshold=8)
        self.assertFalse(res["pass"])

    def test_fanin_ge_seven(self) -> None:
        ts = [i * 60 for i in range(7)]
        cp = [f"C{i}" for i in range(7)]
        res = window_pass(ts, cp, [100.0] * 7, degree_threshold=7)
        self.assertTrue(res["pass"])

    def test_degree_and_cv_must_share_a_window(self) -> None:
        # Window A: 8 distinct counterparties, high CV. Window B: 3 distinct, CV=0.
        ts, cp, amt = [], [], []
        for i in range(8):
            ts.append(i * 60)
            cp.append(f"A{i}")
            amt.append(100.0 if i % 2 == 0 else 300.0)
        for i in range(3):
            ts.append(10_000 + i * 60)
            cp.append(f"B{i}")
            amt.append(100.0)
        res = window_pass(ts, cp, amt, degree_threshold=8)
        self.assertEqual(res["max_degree"], 8)
        self.assertFalse(res["pass"])

    def test_high_cv_fails(self) -> None:
        ts = [i * 60 for i in range(8)]
        cp = [f"C{i}" for i in range(8)]
        amt = [100.0, 300.0] * 4
        res = window_pass(ts, cp, amt, degree_threshold=8)
        self.assertFalse(res["pass"])
        self.assertGreater(res["min_cv_at_max_degree"], 0.05)

    def test_window_boundary_excludes_end(self) -> None:
        # 7 events at t=0..360 and one at exactly t=5400 -> not in the [0,5400) window.
        ts = [i * 60 for i in range(7)] + [5400]
        cp = [f"C{i}" for i in range(7)] + ["C_END"]
        res = window_pass(ts, cp, [100.0] * 8, degree_threshold=8)
        self.assertFalse(res["pass"])


def _write_fixture(base: Path) -> Path:
    snap_dir = base / SNAPSHOT_ID
    snap_dir.mkdir(parents=True, exist_ok=True)

    wallets = pd.DataFrame(
        [
            {"wallet_address": "W_OUT", "wallet_class": "illicit", "out_degree_usdt": 8, "in_degree_usdt": 0, "total_tx_count": 8, "usdt_tx_count": 8, "amount_cv_usdt": 1.0, "primary_seed_address": None},
            {"wallet_address": "W_IN", "wallet_class": "licit", "out_degree_usdt": 0, "in_degree_usdt": 7, "total_tx_count": 7, "usdt_tx_count": 7, "amount_cv_usdt": 1.0, "primary_seed_address": None},
            {"wallet_address": "W_FAIL", "wallet_class": "licit", "out_degree_usdt": 8, "in_degree_usdt": 0, "total_tx_count": 8, "usdt_tx_count": 8, "amount_cv_usdt": 1.0, "primary_seed_address": None},
            {"wallet_address": "W_SPLIT", "wallet_class": "suspicious", "out_degree_usdt": 8, "in_degree_usdt": 0, "total_tx_count": 8, "usdt_tx_count": 8, "amount_cv_usdt": 1.0, "primary_seed_address": "SEED"},
        ]
    )
    t0 = pd.Timestamp("2025-01-01T00:00:00Z")
    tx = []

    def add(src, dst, ts_off, amount, token="USDT", valid=True):
        tx.append({
            "from_address": src, "to_address": dst, "token_symbol": token,
            "amount": amount, "block_timestamp": t0 + pd.Timedelta(seconds=ts_off),
            "is_valid_for_features": valid,
        })

    for i in range(8):
        add("W_OUT", f"OUT{i}", i * 60, 100.0)
    for i in range(7):
        add(f"IN{i}", "W_IN", i * 60, 100.0)
    for i in range(8):
        add("W_FAIL", f"F{i}", i * 60, 100.0 if i % 2 == 0 else 300.0)
    for i in range(4):
        add("W_SPLIT", f"S{i}", i * 60, 100.0)
        add("W_SPLIT", f"S{i + 4}", 10_000 + i * 60, 100.0)
    # ignored: invalid flag and non-USDT
    add("W_FAIL", "IGNORED", 0, 100.0, valid=False)
    add("W_FAIL", "TRXONLY", 0, 100.0, token="TRX")

    conn = duckdb.connect(database=":memory:")
    try:
        conn.register("wallet_features", wallets)
        conn.register("clean_transactions", pd.DataFrame(tx))
        conn.execute(f"COPY wallet_features TO '{str(snap_dir / f'{SNAPSHOT_ID}__wallet_features.parquet')}' (FORMAT PARQUET)")
        conn.execute(f"COPY clean_transactions TO '{str(snap_dir / f'{SNAPSHOT_ID}__clean_transactions.parquet')}' (FORMAT PARQUET)")
    finally:
        conn.close()

    manifest = {
        "snapshot": SNAPSHOT_ID, "directory": SNAPSHOT_ID, "phase": 1,
        "stage": "transformed", "schema": "transform", "partial": False,
        "created_at": "2026-11-27T22:54:44+00:00",
        "tables": {
            "wallet_features": {"file": f"{SNAPSHOT_ID}__wallet_features.parquet", "rows": len(wallets), "columns": list(wallets.columns)},
            "clean_transactions": {"file": f"{SNAPSHOT_ID}__clean_transactions.parquet", "rows": len(tx), "columns": list(tx[0].keys())},
        },
    }
    (snap_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return snap_dir


class TestLoadH3WindowFrame(unittest.TestCase):
    def test_same_window_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snap_dir = _write_fixture(Path(tmp))
            snapshot = load_transformed_snapshot(snap_dir)
            wallets = pd.DataFrame(
                [
                    {"wallet_address": w, "wallet_class": c}
                    for w, c in [("W_OUT", "illicit"), ("W_IN", "licit"), ("W_FAIL", "licit"), ("W_SPLIT", "suspicious")]
                ]
            )
            frame = load_h3_window_frame(snapshot, wallets=wallets, verbose=False).set_index("wallet_address")
            self.assertEqual(int(frame.loc["W_OUT", "s3_pass_out"]), 1)
            self.assertEqual(int(frame.loc["W_IN", "s3_pass_in"]), 1)
            self.assertEqual(int(frame.loc["W_FAIL", "s3_pass_out"]), 0)
            self.assertEqual(int(frame.loc["W_SPLIT", "s3_pass_out"]), 0)
            self.assertEqual(int(frame.loc["W_OUT", "out_max_degree"]), 8)
            # OR combination
            self.assertEqual(int(frame.loc["W_IN", "s3_pass"]), 1)
            self.assertEqual(int(frame.loc["W_SPLIT", "s3_pass"]), 0)


if __name__ == "__main__":
    unittest.main()
