"""Synthetic-Parquet fixture tests for src.scripts.hypothesis_testing.h2."""
from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

import duckdb
import pandas as pd

from src.scripts.hypothesis_testing.h2.main import run_h2_pipeline


def _write_synthetic_h2_snapshot(base_dir: Path) -> Path:
    snapshot_id = "phase1_transformed_transform_20261127T224625Z"
    snap_dir = base_dir / snapshot_id
    snap_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for cohort, n_w, base_days, pass_mod in (
        ("illicit", 30, 80.0, 10),
        ("suspicious", 40, 45.0, 8),
        ("licit", 50, 12.0, 4),
    ):
        for i in range(n_w):
            days = base_days + i * 1.5
            rows.append(
                {
                    "wallet_address": f"T{cohort[:3].upper()}{i:04d}",
                    "wallet_class": cohort,
                    "primary_seed_address": f"TSEED{i % 6:02d}" if cohort == "suspicious" else None,
                    "seed_count": 2 if (cohort == "suspicious" and i % 3 == 0) else 1,
                    "total_tx_count": 3 if i % 4 == 0 else (12 if i % 4 == 1 else (45 if i % 4 == 2 else 150)),
                    "tx_lifetime_days": days,
                    "log1p_tx_lifetime_days": math.log1p(days),
                    "burst_ratio_usdt": 0.25 + (i % 5) * 0.12,
                    "elig_h2_ge5": True,
                    "h2_pass_ge5": 1.0 if i % pass_mod == 0 else 0.0,
                    "elig_h2_any": True,
                    "h2_pass_any_usdt": 1.0 if i % max(pass_mod // 2, 2) == 0 else 0.0,
                }
            )
    df = pd.DataFrame(rows)
    conn = duckdb.connect(database=":memory:")
    try:
        conn.register("wallet_features", df)
        pq = str(snap_dir / f"{snapshot_id}__wallet_features.parquet").replace("'", "''")
        conn.execute(f"COPY wallet_features TO '{pq}' (FORMAT PARQUET)")
    finally:
        conn.close()
    manifest = {
        "snapshot": snapshot_id,
        "directory": snapshot_id,
        "phase": 1,
        "stage": "transformed",
        "schema": "transform",
        "partial": False,
        "tables": {"wallet_features": {"file": f"{snapshot_id}__wallet_features.parquet", "rows": len(df), "columns": list(df.columns)}},
    }
    (snap_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return snap_dir


class TestH2Pipeline(unittest.TestCase):
    def test_h2_pipeline_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap_dir = _write_synthetic_h2_snapshot(root / "load")
            out_dir = root / "ht"
            res = run_h2_pipeline(snapshot_dir=snap_dir, output_base_dir=out_dir, n_boot=40, verbose=False)
            self.assertEqual(res["verdict"], "contradict")
            for fname in ("assumptions_log1p_tx_lifetime_days.png", "omnibus.csv", "posthoc.csv", "effects.csv", "proportions.csv", "activity_stratified.csv", "verdict.md", "manifest.json"):
                self.assertTrue((out_dir / "h2" / fname).exists(), msg=f"Missing {fname}")


if __name__ == "__main__":
    unittest.main()
