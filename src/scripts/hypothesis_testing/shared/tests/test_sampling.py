"""Pure-rule and synthetic-Parquet tests for the pluggable sampler contract."""
from __future__ import annotations

import argparse
import json
import tempfile
import unittest
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from src.scripts.config import HYPOTHESIS_TESTING_OUTPUT_DIR
from src.scripts.eda._shared.snapshot_io import WalletSample, load_transformed_snapshot
from src.scripts.hypothesis_testing.shared import (
    Sampler,
    SampleRequest,
    arm_values,
    capped_sampler,
    full_sampler,
    resolve_ht_output_dir,
    resolve_sampler_output_dir,
)
from src.scripts.hypothesis_testing.shared.cli import (
    add_sampler_args,
    sampler_from_args,
)

SNAPSHOT_ID = "phase1_transformed_transform_20261127T224625Z"


def _write_snapshot(base_dir: Path) -> Path:
    snap_dir = base_dir / SNAPSHOT_ID
    snap_dir.mkdir(parents=True, exist_ok=True)
    rows = [
        {"wallet_address": f"T{cohort[:3].upper()}{i:03d}", "wallet_class": cohort, "y": float(i)}
        for cohort, n in (("illicit", 12), ("suspicious", 30), ("licit", 40))
        for i in range(n)
    ]
    df = pd.DataFrame(rows)
    conn = duckdb.connect(database=":memory:")
    try:
        conn.register("wallet_features", df)
        pq = str(snap_dir / f"{SNAPSHOT_ID}__wallet_features.parquet").replace("'", "''")
        conn.execute(f"COPY wallet_features TO '{pq}' (FORMAT PARQUET)")
    finally:
        conn.close()
    manifest = {
        "snapshot": SNAPSHOT_ID,
        "directory": SNAPSHOT_ID,
        "phase": 1,
        "stage": "transformed",
        "schema": "transform",
        "tables": {
            "wallet_features": {
                "file": f"{SNAPSHOT_ID}__wallet_features.parquet",
                "rows": len(df),
                "columns": list(df.columns),
            }
        },
    }
    (snap_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return snap_dir


def _fixed_sample(snapshot_id: str) -> WalletSample:
    frame = pd.DataFrame(
        {"wallet_address": ["A", "B", "C"], "wallet_class": ["illicit", "licit", "licit"], "y": [9.0, 1.0, 2.0]}
    )
    return WalletSample(
        wallets=frame,
        snapshot_id=snapshot_id,
        seed=0,
        strata_column="wallet_class",
        illicit_census=True,
        max_per_stratum=3,
        full_counts_by_stratum={"illicit": 1, "licit": 2},
        sample_counts_by_stratum={"illicit": 1, "licit": 2},
        sampling_weights_by_stratum={"illicit": 1.0, "licit": 1.0},
    )


class TestSamplerContract(unittest.TestCase):
    def test_request_rejects_empty_columns_and_cohorts(self) -> None:
        with self.assertRaises(ValueError):
            SampleRequest(columns=())
        with self.assertRaises(ValueError):
            SampleRequest(columns=("y",), cohorts=())

    def test_sampler_rejects_unknown_stage(self) -> None:
        with self.assertRaises(ValueError):
            Sampler(name="x", output_stage="resampled", draw_fn=lambda s, r: _fixed_sample("x"))

    def test_output_dir_follows_sampler_stage(self) -> None:
        stub = Sampler(name="stub", output_stage="after_resampling", draw_fn=lambda s, r: _fixed_sample("x"))
        self.assertEqual(
            resolve_sampler_output_dir("h2", stub),
            HYPOTHESIS_TESTING_OUTPUT_DIR / "after_resampling" / "h2",
        )
        self.assertEqual(
            resolve_sampler_output_dir("h2", capped_sampler()),
            HYPOTHESIS_TESTING_OUTPUT_DIR / "before_resampling" / "capped" / "h2",
        )
        self.assertEqual(
            resolve_sampler_output_dir("h2", full_sampler()),
            HYPOTHESIS_TESTING_OUTPUT_DIR / "before_resampling" / "full" / "h2",
        )
        # Default no longer escapes the before/after split.
        self.assertEqual(resolve_ht_output_dir("h6"), HYPOTHESIS_TESTING_OUTPUT_DIR / "before_resampling" / "h6")
        self.assertEqual(resolve_ht_output_dir("h4", base_dir=Path("/x")), Path("/x/h4"))
        with self.assertRaises(ValueError):
            resolve_ht_output_dir("h2", stage="resampled")

    def test_manifest_fields_record_provenance(self) -> None:
        fields = capped_sampler(seed=7, max_per_cohort=99).manifest_fields()
        self.assertEqual(
            fields,
            {"sampler": "capped", "output_stage": "before_resampling", "seed": 7, "max_per_cohort": 99},
        )

    def test_swapping_sampler_changes_only_the_sample(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = load_transformed_snapshot(_write_snapshot(Path(tmp)))
            request = SampleRequest(columns=("y",), cohorts=("illicit", "licit"))
            stub = Sampler(name="stub", output_stage="after_resampling", draw_fn=lambda s, r: _fixed_sample(s.snapshot_id))

            stub_groups = arm_values(stub.draw(snapshot, request), "y", ("illicit", "licit"))
            np.testing.assert_array_equal(stub_groups["illicit"], [9.0])
            np.testing.assert_array_equal(stub_groups["licit"], [1.0, 2.0])

            capped = capped_sampler(seed=42, max_per_cohort=10).draw(snapshot, request)
            self.assertEqual(capped.sample_counts_by_stratum, {"illicit": 12, "licit": 10})
            self.assertEqual(capped.full_counts_by_stratum, {"illicit": 12, "licit": 40})
            self.assertEqual(set(capped.wallets["wallet_class"]), {"illicit", "licit"})

            full = full_sampler(seed=42).draw(snapshot, request)
            self.assertEqual(full.sample_counts_by_stratum, {"illicit": 12, "licit": 40})
            self.assertIn("Mode: full", full.provenance_text())

    def test_capped_sampler_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = load_transformed_snapshot(_write_snapshot(Path(tmp)))
            request = SampleRequest(columns=("y",), where_sql="y >= 2")
            first = capped_sampler(seed=3, max_per_cohort=5).draw(snapshot, request).wallets
            second = capped_sampler(seed=3, max_per_cohort=5).draw(snapshot, request).wallets
            pd.testing.assert_frame_equal(first, second)
            self.assertTrue((first["y"] >= 2).all())

    def test_cli_builds_named_sampler(self) -> None:
        parser = argparse.ArgumentParser()
        add_sampler_args(parser)
        sampler = sampler_from_args(parser.parse_args(["--seed", "5", "--max-per-cohort", "11"]))
        self.assertEqual(sampler.name, "capped")
        self.assertEqual(dict(sampler.config), {"seed": 5, "max_per_cohort": 11})

        matched = sampler_from_args(parser.parse_args(["--sampler", "matched", "--seed", "7", "--matching-ratio", "1.5"]))
        self.assertEqual(matched.name, "matched")
        self.assertEqual(matched.output_stage, "after_resampling")
        self.assertEqual(matched.config["seed"], 7)
        self.assertAlmostEqual(matched.config["matching_ratio"], 1.5)

        with self.assertRaises(SystemExit):
            parser.parse_args(["--sampler", "nope"])

    def test_draw_refuses_sample_from_other_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = load_transformed_snapshot(_write_snapshot(Path(tmp)))
            stale = Sampler(name="stale", output_stage="after_resampling", draw_fn=lambda s, r: _fixed_sample("phase1_transformed_transform_OLD"))
            with self.assertRaisesRegex(ValueError, "does not match"):
                stale.draw(snapshot, SampleRequest(columns=("y",)))


if __name__ == "__main__":
    unittest.main()
