"""Synthetic-Parquet fixture tests for src.scripts.hypothesis_testing.h2."""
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
from src.scripts.hypothesis_testing.h2.main import (
    H2_PROP_REQUEST,
    H2_REQUEST,
    main,
    run_h2_pipeline,
)
from src.scripts.hypothesis_testing.shared import Sampler, capped_sampler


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
            out_dir = root / "ht" / "h2"
            res = run_h2_pipeline(
                snapshot=load_transformed_snapshot(snap_dir),
                sampler=capped_sampler(),
                out_dir=out_dir,
                n_boot=40,
                verbose=False,
            )
            self.assertEqual(res["verdict"], "contradict")
            for suffix in ("_assumptions_log1p_tx_lifetime_days.png", "_omnibus.csv", "_posthoc.csv", "_effects.csv", "_proportions.csv", "_activity_stratified.csv", "_verdict.md", "_manifest.json"):
                self.assertTrue(any(out_dir.glob(f"*{suffix}")), msg=f"Missing *{suffix}")
            manifest = json.loads(Path(res["manifest_path"]).read_text())
            self.assertEqual(manifest["sampler"], "capped")
            self.assertEqual(manifest["output_stage"], "before_resampling")

    def test_swapped_sampler_feeds_steps_4_to_7(self) -> None:
        """A different sample changes the sample statistics, never the full-frame pass rates."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshot = load_transformed_snapshot(_write_synthetic_h2_snapshot(root / "load"))
            seen: list[object] = []
            base = capped_sampler()

            def even_only(snap, request):
                seen.append(request)
                full = base.draw(snap, request)
                kept = full.wallets[full.wallets["wallet_address"].str[-1].isin(list("02468"))]
                return replace(full, wallets=kept.reset_index(drop=True))

            stub = Sampler(name="even_only", output_stage="after_resampling", draw_fn=even_only)
            res_cap = run_h2_pipeline(snapshot=snapshot, sampler=base, out_dir=root / "a", n_boot=20, verbose=False)
            res_alt = run_h2_pipeline(snapshot=snapshot, sampler=stub, out_dir=root / "b", n_boot=20, verbose=False)

            self.assertEqual(seen, [H2_REQUEST, H2_PROP_REQUEST])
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
            snap_dir = _write_synthetic_h2_snapshot(root / "load")
            main(["--snapshot-dir", str(snap_dir), "--output-dir", str(root / "out"), "--n-boot", "20", "--quiet"])
            self.assertTrue(any((root / "out" / "h2").glob("*_verdict.md")))


if __name__ == "__main__":
    unittest.main()
