"""Synthetic-Parquet fixture tests for src.scripts.eda.multivariate."""
from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

import duckdb
import pandas as pd

from src.scripts.eda.multivariate.main import run_multivariate_eda


def _write_synthetic_multivariate_snapshot(base_dir: Path) -> Path:
    snapshot_id = "phase1_transformed_transform_20261127T224625Z"
    snap_dir = base_dir / snapshot_id
    snap_dir.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, object]] = []
    for cohort, n_wallets in (("illicit", 25), ("suspicious", 35), ("licit", 45), ("unlabeled", 20)):
        for i in range(n_wallets):
            rows.append(
                {
                    "wallet_address": f"T{cohort[:3].upper()}{i:05d}",
                    "wallet_class": cohort,
                    "log1p_tx_lifetime_days": math.log1p((i + 1) * (2 if cohort == "illicit" else 1)),
                    "burst_ratio_usdt": min(1.0, 0.1 + 0.02 * i),
                    "jaccard_index": 0.0 if i % 4 else 0.45,
                    "log1p_cv_delta_t_all": math.log1p(0.3 + 0.09 * (i + 1)),
                    "log1p_usdt_volume": math.log1p((i + 1) * 120.0),
                }
            )
    wf_df = pd.DataFrame(rows)
    conn = duckdb.connect(database=":memory:")
    try:
        conn.register("wallet_features", wf_df)
        out_pq = str(snap_dir / f"{snapshot_id}__wallet_features.parquet").replace("'", "''")
        conn.execute(f"COPY wallet_features TO '{out_pq}' (FORMAT PARQUET)")
    finally:
        conn.close()

    manifest = {
        "snapshot": snapshot_id,
        "directory": snapshot_id,
        "phase": 1,
        "stage": "transformed",
        "schema": "transform",
        "partial": False,
        "created_at": "2026-11-27T22:54:44+00:00",
        "tables": {
            "wallet_features": {
                "file": f"{snapshot_id}__wallet_features.parquet",
                "rows": len(wf_df),
                "columns": list(wf_df.columns),
            }
        },
    }
    (snap_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return snap_dir


class TestEdaMultivariate(unittest.TestCase):
    def test_multivariate_preview_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap_dir = _write_synthetic_multivariate_snapshot(root / "load")
            out_base = root / "eda"
            for run_mode in ("capped", "full"):
                result = run_multivariate_eda(
                    snapshot_dir=snap_dir,
                    output_base_dir=out_base,
                    mode=run_mode,
                    seed=42,
                    max_per_cohort=25,
                    verbose=False,
                )
                self.assertEqual(result["mode"], run_mode)
                self.assertEqual(len(result["generated"]), 2)
                for item in result["generated"]:
                    self.assertTrue((out_base / "multivariate" / run_mode / item["figure"]).exists())
                    self.assertTrue((out_base / "multivariate" / run_mode / item["table"]).exists())
                manifest_path = Path(result["manifest_path"])
                self.assertTrue(manifest_path.exists())
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                self.assertTrue(manifest["exploratory_only"])
                self.assertEqual(manifest["mode"], run_mode)


if __name__ == "__main__":
    unittest.main()
