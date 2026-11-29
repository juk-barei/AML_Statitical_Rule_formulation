"""Synthetic-Parquet fixture tests for src.scripts.hypothesis_testing.h6."""
from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

import duckdb
import pandas as pd

from src.scripts.hypothesis_testing.h6.main import run_h6_pipeline


def _write_synthetic_h6_snapshot(base_dir: Path) -> Path:
    snapshot_id = "phase1_transformed_transform_20261127T224625Z"
    snap_dir = base_dir / snapshot_id
    snap_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for cohort, n_w, base_cv in (("illicit", 30, 3.2), ("suspicious", 40, 1.4), ("licit", 50, 1.3)):
        for i in range(n_w):
            cv_all = base_cv + (i % 6) * 0.25
            cv_out = max(0.1, cv_all * 0.85)
            rows.append(
                {
                    "wallet_address": f"T{cohort[:3].upper()}{i:04d}",
                    "wallet_class": cohort,
                    "primary_seed_address": f"TSEED{i % 6:02d}" if cohort == "suspicious" else None,
                    "seed_count": 2 if (cohort == "suspicious" and i % 3 == 0) else 1,
                    "total_tx_count": 10 if i % 3 == 0 else (40 if i % 3 == 1 else 150),
                    "cv_delta_t_all": cv_all,
                    "log1p_cv_delta_t_all": math.log1p(cv_all),
                    "elig_h6_all": True,
                    "h6_pass_all": 1.0 if (cohort == "licit" and i % 10 == 0) else 0.0,
                    "cv_delta_t_out": cv_out,
                    "log1p_cv_delta_t_out": math.log1p(cv_out),
                    "elig_h6_out": True,
                    "h6_pass_out": 1.0 if (cohort == "licit" and i % 8 == 0) else 0.0,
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


class TestH6Pipeline(unittest.TestCase):
    def test_h6_pipeline_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap_dir = _write_synthetic_h6_snapshot(root / "load")
            out_dir = root / "ht"
            res = run_h6_pipeline(snapshot_dir=snap_dir, output_base_dir=out_dir, n_boot=40, verbose=False)
            self.assertEqual(res["verdict"], "contradict")
            for fname in ("assumptions_log1p_cv_delta_t_all.png", "omnibus.csv", "posthoc.csv", "effects.csv", "proportions.csv", "activity_stratified.csv", "verdict.md", "manifest.json"):
                self.assertTrue((out_dir / "h6" / fname).exists(), msg=f"Missing {fname}")


if __name__ == "__main__":
    unittest.main()
