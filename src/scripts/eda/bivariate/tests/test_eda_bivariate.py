"""Pure-rule and synthetic-Parquet fixture tests for src.scripts.eda.bivariate."""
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
from src.scripts.eda.bivariate.main import run_bivariate_eda
from src.scripts.eda.bivariate.metrics import (
    chi2_cramers_v,
    compute_h4_hurdle_summary,
    compute_hop_numeric_summary,
    compute_rule_pass_crosstabs,
    wilson_ci,
)


def _write_synthetic_bivariate_snapshot(base_dir: Path) -> Path:
    snapshot_id = "phase1_transformed_transform_20261127T224625Z"
    snap_dir = base_dir / snapshot_id
    snap_dir.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, object]] = []
    for cohort, n_wallets in (("illicit", 25), ("suspicious", 45), ("licit", 55), ("unlabeled", 20)):
        for i in range(n_wallets):
            lifetime = float((i + 1) * (3 if cohort == "illicit" else 1))
            cv_all = 0.3 + 0.12 * (i + 1)
            cv_out = 0.25 + 0.10 * (i + 1)
            jaccard = 0.0 if i % 4 else 0.55
            rows.append(
                {
                    "wallet_address": f"T{cohort[:3].upper()}{i:05d}",
                    "wallet_class": cohort,
                    "min_hop_level": ((i % 5) + 1) if cohort == "suspicious" else None,
                    "log1p_tx_lifetime_days": math.log1p(lifetime),
                    "burst_ratio_usdt": min(1.0, 0.15 + 0.015 * i),
                    "jaccard_index": jaccard,
                    "log1p_cv_delta_t_all": math.log1p(cv_all),
                    "log1p_cv_delta_t_out": math.log1p(cv_out),
                    "log1p_total_tx_count": math.log1p(i + 5),
                    "log1p_usdt_volume": math.log1p((i + 1) * 50.0),
                    "trx_tx_count": i + 2,
                    "out_degree_usdt": (i % 6) + 1,
                    "elig_h2_ge5": True,
                    "h2_pass_ge5": 1.0 if i % 5 == 0 else 0.0,
                    "elig_h2_any": True,
                    "h2_pass_any_usdt": 1.0 if i % 2 == 0 else 0.0,
                    "elig_h4": True,
                    "h4_pass": 1.0 if jaccard >= 0.50 else 0.0,
                    "elig_h6_all": True,
                    "h6_pass_all": 1.0 if i == 0 else 0.0,
                    "elig_h6_out": True,
                    "h6_pass_out": 1.0 if i == 0 else 0.0,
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


class TestEdaBivariate(unittest.TestCase):
    def test_wilson_ci_and_cramers_v_sparse_guard(self) -> None:
        lo, hi = wilson_ci(50, 100)
        self.assertLess(lo, 0.5)
        self.assertGreater(hi, 0.5)
        self.assertEqual(wilson_ci(0, 0), (0.0, 0.0))

        sparse = chi2_cramers_v(np.array([[1, 20], [1, 30]]))
        self.assertTrue(sparse["has_sparse_cells"])
        dense = chi2_cramers_v(np.array([[40, 60], [80, 20]]))
        self.assertFalse(dense["has_sparse_cells"])
        self.assertGreater(float(dense["cramers_v"]), 0.3)

    def test_bivariate_metrics_and_end_to_end_runner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap_dir = _write_synthetic_bivariate_snapshot(root / "load")
            out_base = root / "eda"
            snapshot = load_transformed_snapshot(snap_dir)

            hurdle = compute_h4_hurdle_summary(snapshot)
            self.assertEqual(len(hurdle), 4)
            self.assertTrue((hurdle["nonzero_rate"] > 0).all())

            hops = compute_hop_numeric_summary(snapshot)
            self.assertEqual(set(hops["min_hop_level"].unique()), {1, 2, 3, 4, 5})

            ct = compute_rule_pass_crosstabs(snapshot)
            self.assertEqual(len(ct), 20)  # 5 rule flags x 4 cohorts
            self.assertIn("cramers_v", set(ct.columns))

            for run_mode in ("capped", "full"):
                result = run_bivariate_eda(
                    snapshot_dir=snap_dir,
                    output_base_dir=out_base,
                    mode=run_mode,
                    seed=42,
                    max_per_cohort=30,
                    verbose=False,
                )
                self.assertEqual(result["mode"], run_mode)
                self.assertEqual(len(result["generated"]), 4)
                for item in result["generated"]:
                    self.assertTrue((out_base / "bivariate" / run_mode / item["figure"]).exists())
                    self.assertTrue((out_base / "bivariate" / run_mode / item["table"]).exists())
                self.assertTrue(Path(result["manifest_path"]).exists())
                self.assertIn("_manifest.json", Path(result["manifest_path"]).name)


if __name__ == "__main__":
    unittest.main()
