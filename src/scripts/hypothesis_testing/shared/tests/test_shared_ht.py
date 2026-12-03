"""Pure-rule and synthetic fixture tests for src.scripts.hypothesis_testing.shared."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import duckdb
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.scripts.eda._shared.snapshot_io import load_transformed_snapshot
from src.scripts.hypothesis_testing.shared import (
    audit_seed_cluster_dependence,
    classic_oneway_anova,
    cliffs_delta,
    cohens_d_welch,
    dunn_posthoc,
    eta_and_omega_squared,
    games_howell_posthoc,
    holm_adjust,
    kruskal_wallis_test,
    plot_assumption_diagnostics,
    run_normality_and_variance_checks,
    seed_cluster_bootstrap_diff,
    two_proportion_contrast,
    welch_oneway_anova,
)


def _write_synthetic_ht_snapshot(base_dir: Path) -> Path:
    snapshot_id = "phase1_transformed_transform_20261127T224625Z"
    snap_dir = base_dir / snapshot_id
    snap_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)
    rows = []
    for seed_idx in range(10):
        seed_offset = seed_idx * 0.6
        for j in range(15):
            rows.append(
                {
                    "wallet_address": f"TSUSP{seed_idx}_{j}",
                    "wallet_class": "suspicious",
                    "primary_seed_address": f"TSEED{seed_idx:03d}",
                    "seed_count": 2 if j % 3 == 0 else 1,
                    "log1p_tx_lifetime_days": float(2.0 + seed_offset + rng.normal(0, 0.2)),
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
        "tables": {
            "wallet_features": {
                "file": f"{snapshot_id}__wallet_features.parquet",
                "rows": len(df),
                "columns": list(df.columns),
            }
        },
    }
    (snap_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return snap_dir


class TestHypothesisTestingShared(unittest.TestCase):
    def test_omnibus_posthoc_effects_and_holm(self) -> None:
        rng = np.random.default_rng(42)
        groups = {
            "illicit": rng.normal(4.3, 1.8, size=200),
            "suspicious": rng.normal(3.8, 1.5, size=200),
            "licit": rng.normal(2.7, 2.0, size=200),
        }
        welch = welch_oneway_anova(groups)
        classic = classic_oneway_anova(groups)
        kw = kruskal_wallis_test(groups)
        self.assertLess(welch["p_value"], 1e-6)
        self.assertLess(classic["p_value"], 1e-6)
        self.assertLess(kw["p_value"], 1e-6)

        gh = games_howell_posthoc(groups)
        dunn = dunn_posthoc(groups)
        self.assertEqual(len(gh), 3)
        self.assertEqual(len(dunn), 3)
        self.assertTrue(bool(gh.loc[(gh["group_a"] == "illicit") & (gh["group_b"] == "licit"), "reject_holm"].iloc[0]))

        eff = eta_and_omega_squared(groups)
        self.assertGreater(eff["omega_squared"], 0.05)
        cd = cliffs_delta(groups["illicit"], groups["licit"], n_boot=50, seed=42)
        self.assertGreater(cd["cliffs_delta"], 0.3)
        self.assertGreater(cohens_d_welch(groups["illicit"], groups["licit"]), 0.5)

        adj = holm_adjust([0.01, 0.04, 0.03])
        self.assertAlmostEqual(adj[0], 0.03)
        self.assertAlmostEqual(adj[2], 0.06)
        self.assertAlmostEqual(adj[1], 0.06)

    def test_seed_cluster_icc_bootstrap_and_assumptions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap_dir = _write_synthetic_ht_snapshot(root / "load")
            snapshot = load_transformed_snapshot(snap_dir)
            dep = audit_seed_cluster_dependence(snapshot, "log1p_tx_lifetime_days")
            self.assertEqual(dep["n_seeds"], 10)
            self.assertGreater(dep["icc_oneway"], 0.8)
            self.assertFalse(dep["iid_valid"])

            rng = np.random.default_rng(1)
            groups = {"illicit": rng.normal(4.0, 1.0, 150), "licit": rng.normal(2.5, 2.5, 150)}
            norm_df, var_df = run_normality_and_variance_checks(groups, response_name="log1p_tx_lifetime_days")
            self.assertFalse(bool(var_df["equal_var_at_005"].iloc[0]))

            out_png = root / "assumptions.png"
            fig, _, _ = plot_assumption_diagnostics(
                groups,
                response_name="log1p_tx_lifetime_days",
                snapshot=snapshot,
                normality_df=norm_df,
                variance_df=var_df,
                out_path=out_png,
                verbose=False,
            )
            plt.close(fig)
            self.assertTrue(out_png.exists())

            cl_df = pd.DataFrame(
                {
                    "primary_seed_address": [f"S{i % 10}" for i in range(100)],
                    "y": [2.0 + (i % 10) * 0.1 for i in range(100)],
                }
            )
            boot = seed_cluster_bootstrap_diff(groups["illicit"], cl_df, value_col="y", n_boot=80, seed=42)
            self.assertGreater(boot["mean_diff"], 1.0)
            self.assertLess(boot["p_boot_two_sided"], 0.05)

    def test_two_proportion_contrast(self) -> None:
        res = two_proportion_contrast(52, 13417, 9096, 135588, rule_name="h4_pass")
        self.assertLess(res["risk_diff_a_minus_b"], -0.05)
        self.assertLess(res["p_value_fisher"], 1e-10)
        self.assertLess(res["ci_a_low"], res["rate_a"])
        self.assertGreater(res["ci_a_high"], res["rate_a"])


if __name__ == "__main__":
    unittest.main()
