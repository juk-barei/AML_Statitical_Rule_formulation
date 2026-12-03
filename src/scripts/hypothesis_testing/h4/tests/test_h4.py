"""Synthetic-Parquet fixture tests for src.scripts.hypothesis_testing.h4."""
from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import duckdb
import pandas as pd

from src.scripts.eda._shared.snapshot_io import load_transformed_snapshot
from src.scripts.hypothesis_testing.h4.main import (
    H4_POS_JACCARD_REQUEST,
    H4_PROP_REQUEST,
    main,
    run_h4_pipeline,
)
from src.scripts.hypothesis_testing.shared import Sampler, capped_sampler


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
            out_dir = root / "ht" / "h4"
            res = run_h4_pipeline(
                snapshot=load_transformed_snapshot(snap_dir),
                sampler=capped_sampler(),
                out_dir=out_dir,
                n_boot=40,
                verbose=False,
            )
            self.assertEqual(res["verdict"], "contradict")
            for suffix in ("_proportions.csv", "_nodust_sensitivity.csv", "_effects_conditional_positive.csv", "_h4_hurdle_and_pass_contrast.png", "_verdict.md", "_manifest.json"):
                self.assertTrue(any(out_dir.glob(f"*{suffix}")), msg=f"Missing *{suffix}")
            manifest = json.loads(Path(res["manifest_path"]).read_text())
            self.assertEqual(manifest["sampler"], "capped")
            self.assertEqual(manifest["output_stage"], "before_resampling")

    def test_swapped_sampler_feeds_conditional_positive_effect(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshot = load_transformed_snapshot(_write_synthetic_h4_snapshot(root / "load"))
            seen: list[object] = []
            base = capped_sampler()

            def subset_draw(snap, request):
                seen.append(request)
                full = base.draw(snap, request)
                kept = full.wallets.iloc[::2].reset_index(drop=True)
                return replace(full, wallets=kept)

            stub = Sampler(name="half_pos", output_stage="after_resampling", draw_fn=subset_draw)
            res_cap = run_h4_pipeline(snapshot=snapshot, sampler=base, out_dir=root / "a", n_boot=20, verbose=False)
            res_alt = run_h4_pipeline(snapshot=snapshot, sampler=stub, out_dir=root / "b", n_boot=20, verbose=False)

            self.assertEqual(seen, [H4_PROP_REQUEST, H4_POS_JACCARD_REQUEST])
            alt_full = res_alt["proportions"][res_alt["proportions"]["scope"] == "full_frame"].reset_index(drop=True)
            pd.testing.assert_frame_equal(res_cap["proportions"].reset_index(drop=True), alt_full)
            alt_matched = res_alt["proportions"][res_alt["proportions"]["scope"] == "matched"]
            self.assertEqual(len(alt_matched), 4)
            self.assertNotEqual(int(alt_matched["n_b"].iloc[0]), int(alt_full["n_b"].iloc[0]))
            self.assertNotEqual(res_cap["effects"]["n_a"].iloc[0], res_alt["effects"]["n_a"].iloc[0])
            self.assertEqual(json.loads(Path(res_alt["manifest_path"]).read_text())["sampler"], "half_pos")

    def test_cli_routes_to_stage_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap_dir = _write_synthetic_h4_snapshot(root / "load")
            main(["--snapshot-dir", str(snap_dir), "--output-dir", str(root / "out"), "--n-boot", "20", "--quiet"])
            self.assertTrue(any((root / "out" / "h4").glob("*_verdict.md")))


if __name__ == "__main__":
    unittest.main()
