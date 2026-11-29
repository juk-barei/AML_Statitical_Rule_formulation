"""Synthetic-Parquet fixture tests for src.scripts.hypothesis_testing.h4."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import duckdb
import pandas as pd

from src.scripts.hypothesis_testing.h4.main import run_h4_pipeline


def _write_synthetic_h4_snapshot(base_dir: Path) -> Path:
    snapshot_id = "phase1_transformed_transform_20261127T224625Z"
    snap_dir = base_dir / snapshot_id
    snap_dir.mkdir(parents=True, exist_ok=True)
    wallet_rows = []
    tx_rows = []
    tx_id = 0
    for cohort, n_w in (("illicit", 20), ("suspicious", 25), ("licit", 30), ("unlabeled", 10)):
        for i in range(n_w):
            addr = f"T{cohort[:3].upper()}{i:04d}"
            j_val = 0.6 if (cohort == "licit" and i % 4 == 0) else (0.1 if i % 3 == 0 else 0.0)
            wallet_rows.append(
                {
                    "wallet_address": addr,
                    "wallet_class": cohort,
                    "primary_seed_address": f"TSEED{i % 5:02d}" if cohort == "suspicious" else None,
                    "seed_count": 1,
                    "trx_volume": 10.0,
                    "trx_volume_excl_4444": 10.0,
                    "trx_tx_count": 2,
                    "trx_tx_count_excl_4444": 2,
                    "trx_tx_count_nodust": 1,
                    "elig_h4": True,
                    "jaccard_index": j_val,
                    "h4_pass": 1.0 if j_val >= 0.5 else 0.0,
                }
            )
            funder = f"TFUND{i:04d}"
            tx_rows.append({"tx_hash": f"0x{tx_id:06x}", "from_address": funder, "to_address": addr, "token_symbol": "TRX", "is_valid_for_features": True, "is_1sun_dust": False})
            tx_id += 1
            tx_rows.append({"tx_hash": f"0x{tx_id:06x}", "from_address": addr, "to_address": funder if j_val > 0 else f"TREC{i:04d}", "token_symbol": "USDT", "is_valid_for_features": True, "is_1sun_dust": False})
            tx_id += 1
    wf_df = pd.DataFrame(wallet_rows)
    tx_df = pd.DataFrame(tx_rows)
    conn = duckdb.connect(database=":memory:")
    try:
        for name, frame in (("wallet_features", wf_df), ("clean_transactions", tx_df)):
            conn.register(name, frame)
            pq = str(snap_dir / f"{snapshot_id}__{name}.parquet").replace("'", "''")
            conn.execute(f"COPY {name} TO '{pq}' (FORMAT PARQUET)")
    finally:
        conn.close()
    manifest = {
        "snapshot": snapshot_id,
        "directory": snapshot_id,
        "phase": 1,
        "stage": "transformed",
        "schema": "transform",
        "partial": False,
        "tables": {
            "wallet_features": {"file": f"{snapshot_id}__wallet_features.parquet", "rows": len(wf_df), "columns": list(wf_df.columns)},
            "clean_transactions": {"file": f"{snapshot_id}__clean_transactions.parquet", "rows": len(tx_df), "columns": list(tx_df.columns)},
        },
    }
    (snap_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return snap_dir


class TestH4Pipeline(unittest.TestCase):
    def test_h4_pipeline_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap_dir = _write_synthetic_h4_snapshot(root / "load")
            out_dir = root / "ht"
            res = run_h4_pipeline(snapshot_dir=snap_dir, output_base_dir=out_dir, n_boot=40, verbose=False)
            self.assertEqual(res["verdict"], "contradict")
            for fname in ("proportions.csv", "nodust_sensitivity.csv", "effects_conditional_positive.csv", "h4_hurdle_and_pass_contrast.png", "verdict.md", "manifest.json"):
                self.assertTrue((out_dir / "h4" / fname).exists(), msg=f"Missing {fname}")


if __name__ == "__main__":
    unittest.main()
