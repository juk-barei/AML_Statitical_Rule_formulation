"""Synthetic-Parquet fixture tests for src.scripts.hypothesis_testing.h6."""
from __future__ import annotations

import json
import math
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import duckdb
import pandas as pd

from src.scripts.eda._shared.snapshot_io import load_transformed_snapshot
from src.scripts.hypothesis_testing.h6.main import (
    H6_ALL_REQUEST,
    H6_OUT_REQUEST,
    H6_PROP_REQUEST,
    main,
    run_h6_pipeline,
)
from src.scripts.hypothesis_testing.shared import Sampler, capped_sampler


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
            out_dir = root / "ht" / "h6"
            res = run_h6_pipeline(
                snapshot=load_transformed_snapshot(snap_dir),
                sampler=capped_sampler(),
                out_dir=out_dir,
                n_boot=40,
                verbose=False,
            )
            self.assertEqual(res["verdict"], "contradict")
            for suffix in ("_assumptions_log1p_cv_delta_t_all.png", "_omnibus.csv", "_posthoc.csv", "_effects.csv", "_proportions.csv", "_activity_stratified.csv", "_verdict.md", "_manifest.json"):
                self.assertTrue(any(out_dir.glob(f"*{suffix}")), msg=f"Missing *{suffix}")
            manifest = json.loads(Path(res["manifest_path"]).read_text())
            self.assertEqual(manifest["sampler"], "capped")
            self.assertEqual(manifest["output_stage"], "before_resampling")

    def test_swapped_sampler_serves_both_all_and_out_requests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshot = load_transformed_snapshot(_write_synthetic_h6_snapshot(root / "load"))
            seen: list[object] = []
            base = capped_sampler()

            def even_only(snap, request):
                seen.append(request)
                full = base.draw(snap, request)
                kept = full.wallets[full.wallets["wallet_address"].str[-1].isin(list("02468"))]
                return replace(full, wallets=kept.reset_index(drop=True))

            stub = Sampler(name="even_only", output_stage="after_resampling", draw_fn=even_only)
            res_cap = run_h6_pipeline(snapshot=snapshot, sampler=base, out_dir=root / "a", n_boot=20, verbose=False)
            res_alt = run_h6_pipeline(snapshot=snapshot, sampler=stub, out_dir=root / "b", n_boot=20, verbose=False)

            self.assertEqual(seen, [H6_ALL_REQUEST, H6_OUT_REQUEST, H6_PROP_REQUEST])
            alt_full = res_alt["proportions"][res_alt["proportions"]["scope"] == "full_frame"].reset_index(drop=True)
            pd.testing.assert_frame_equal(res_cap["proportions"].reset_index(drop=True), alt_full)
            alt_matched = res_alt["proportions"][res_alt["proportions"]["scope"] == "matched"]
            self.assertEqual(len(alt_matched), 2)
            self.assertNotEqual(int(alt_matched["n_b"].iloc[0]), int(alt_full["n_b"].iloc[0]))
            self.assertNotEqual(res_cap["omnibus"]["n_total"].iloc[0], res_alt["omnibus"]["n_total"].iloc[0])
            self.assertEqual(json.loads(Path(res_alt["manifest_path"]).read_text())["sampler"], "even_only")

    def test_cli_routes_to_stage_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap_dir = _write_synthetic_h6_snapshot(root / "load")
            main(["--snapshot-dir", str(snap_dir), "--output-dir", str(root / "out"), "--n-boot", "20", "--quiet"])
            self.assertTrue(any((root / "out" / "h6").glob("*_verdict.md")))


if __name__ == "__main__":
    unittest.main()
