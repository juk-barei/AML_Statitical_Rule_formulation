"""Unit and synthetic-Parquet fixture tests for src.scripts.eda._shared."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import duckdb
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.figure import Figure

from src.scripts import config as project_config
from src.scripts.eda._shared.export import (
    export_eda_plot,
    resolve_eda_section_output_dir,
    write_section_manifest,
)
from src.scripts.eda._shared.snapshot_io import (
    load_transformed_snapshot,
    query_full_frame,
    resolve_latest_transformed_snapshot_dir,
    sample_wallets_for_mode,
    sample_wallets_stratified,
    weighted_corr_matrix,
    weighted_ols,
    weighted_pearsonr,
    weighted_spearmanr,
)
from src.scripts.eda._shared.style import (
    COHORT_COLORS,
    COHORT_ORDER,
    HOP_COLORS,
    HOP_LEVELS,
    RULE_THRESHOLDS,
)
from src.scripts.eda.profile import style as profile_style


def _write_synthetic_snapshot(
    base_dir: Path,
    *,
    snapshot_id: str = "phase1_transformed_transform_20261127T224625Z",
    stage: str = "transformed",
    counts_by_cohort: dict[str, int] | None = None,
) -> Path:
    """Create a tiny valid transformed Parquet snapshot with manifest.json."""
    snapshot_dir = base_dir / snapshot_id
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    cohort_counts = counts_by_cohort or {
        "illicit": 12,
        "suspicious": 30,
        "licit": 40,
        "unlabeled": 18,
    }
    rows: list[dict[str, object]] = []
    for cohort, count in cohort_counts.items():
        for idx in range(count):
            rows.append(
                {
                    "wallet_address": f"T{cohort[:3].upper()}{idx:05d}",
                    "wallet_class": cohort,
                    "min_hop_level": ((idx % 5) + 1) if cohort == "suspicious" else None,
                    "tx_lifetime_days": float(idx + 1),
                    "tx_lifetime_days_exact": f"{idx + 1}.0",
                    "log1p_tx_lifetime_days": float(idx) * 0.1,
                    "burst_ratio_usdt": min(1.0, (idx + 1) / max(count, 1)),
                    "jaccard_index": 0.0 if idx % 3 else 0.6,
                    "cv_delta_t_all": 0.5 + idx * 0.05,
                    "elig_h2_ge5": bool(idx % 2 == 0),
                    "fee_trx": 0.0,
                }
            )
    features_frame = pd.DataFrame(rows)
    parquet_name = f"{snapshot_id}__wallet_features.parquet"
    parquet_path = snapshot_dir / parquet_name
    conn = duckdb.connect(database=":memory:")
    try:
        conn.register("features_frame", features_frame)
        escaped = str(parquet_path).replace("'", "''")
        conn.execute(f"COPY features_frame TO '{escaped}' (FORMAT PARQUET)")
    finally:
        conn.close()

    manifest = {
        "snapshot": snapshot_id,
        "directory": snapshot_id,
        "phase": 1,
        "stage": stage,
        "schema": "transform",
        "partial": False,
        "created_at": "2026-11-27T22:54:44+00:00",
        "tables": {
            "wallet_features": {
                "file": parquet_name,
                "rows": len(features_frame),
                "columns": list(features_frame.columns),
            }
        },
    }
    (snapshot_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return snapshot_dir


class TestEdaShared(unittest.TestCase):
    def test_style_single_source_of_truth_with_config_and_profile(self) -> None:
        self.assertIs(COHORT_ORDER, project_config.COHORT_ORDER)
        self.assertIs(HOP_LEVELS, project_config.HOP_LEVELS)
        self.assertIs(RULE_THRESHOLDS, project_config.RULE_THRESHOLDS)
        self.assertIs(profile_style.COHORT_COLORS, COHORT_COLORS)
        self.assertIs(profile_style.COHORT_ORDER, COHORT_ORDER)
        self.assertEqual(set(HOP_COLORS.keys()), set(HOP_LEVELS))
        self.assertEqual(RULE_THRESHOLDS["h2_lifetime_days"], 7.0)
        self.assertEqual(RULE_THRESHOLDS["h4_jaccard_index"], 0.50)
        self.assertEqual(RULE_THRESHOLDS["h6_cv_delta_t"], 0.15)

    def test_project_config_stays_stdlib_only(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys, src.scripts.config; "
                    "heavy = [m for m in ('matplotlib', 'pandas', 'duckdb', 'numpy') if m in sys.modules]; "
                    "assert not heavy, f'Unexpected heavy imports in config.py: {heavy}'"
                ),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)

    def test_snapshot_discovery_manifest_validation_and_column_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            load_dir = Path(tmp) / "load"
            _write_synthetic_snapshot(
                load_dir,
                snapshot_id="phase1_transformed_transform_20261125T000000Z",
            )
            newer_dir = _write_synthetic_snapshot(
                load_dir,
                snapshot_id="phase1_transformed_transform_20261127T224625Z",
            )
            self.assertEqual(resolve_latest_transformed_snapshot_dir(load_dir), newer_dir)

            snapshot = load_transformed_snapshot(load_base_dir=load_dir)
            self.assertEqual(snapshot.snapshot_id, "phase1_transformed_transform_20261127T224625Z")
            self.assertEqual(snapshot.phase, 1)
            self.assertEqual(snapshot.table_rows["wallet_features"], 100)

            # Column guards block SELECT *, banned columns, *_exact strings, and unknown cols
            with self.assertRaises(ValueError):
                snapshot.validate_columns("wallet_features", [])
            with self.assertRaises(ValueError):
                snapshot.validate_columns("wallet_features", ["fee_trx"])
            with self.assertRaises(ValueError):
                snapshot.validate_columns("wallet_features", ["tx_lifetime_days_exact"])
            self.assertEqual(
                snapshot.validate_columns("wallet_features", ["tx_lifetime_days_exact"], allow_exact=True),
                ("tx_lifetime_days_exact",),
            )
            with self.assertRaises(ValueError):
                snapshot.validate_columns("wallet_features", ["nonexistent_column"])

            # Raw stage manifest must be rejected by transformed loader
            raw_dir = _write_synthetic_snapshot(
                load_dir,
                snapshot_id="phase1_raw_illicit_20261123T043155Z",
                stage="raw",
            )
            with self.assertRaises(ValueError):
                load_transformed_snapshot(raw_dir)

    def test_query_full_frame_and_row_bound_enforcement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snapshot_dir = _write_synthetic_snapshot(Path(tmp) / "load")
            snapshot = load_transformed_snapshot(snapshot_dir)

            counts = query_full_frame(
                snapshot,
                "SELECT wallet_class, COUNT(*) AS n_wallets FROM wallet_features GROUP BY wallet_class ORDER BY wallet_class",
            )
            count_map = dict(zip(counts["wallet_class"], counts["n_wallets"], strict=True))
            self.assertEqual(count_map, {"illicit": 12, "licit": 40, "suspicious": 30, "unlabeled": 18})

            with self.assertRaises(ValueError):
                query_full_frame(snapshot, "SELECT wallet_address FROM wallet_features", max_rows=50)

    def test_stratified_wallet_sampling_is_deterministic_with_illicit_census(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snapshot_dir = _write_synthetic_snapshot(Path(tmp) / "load")
            snapshot = load_transformed_snapshot(snapshot_dir)

            sample_a = sample_wallets_stratified(
                snapshot,
                ["tx_lifetime_days", "burst_ratio_usdt"],
                seed=42,
                max_per_cohort=10,
                illicit_census=True,
            )
            sample_b = sample_wallets_stratified(
                snapshot,
                ["tx_lifetime_days", "burst_ratio_usdt"],
                seed=42,
                max_per_cohort=10,
                illicit_census=True,
            )
            pd.testing.assert_frame_equal(sample_a.wallets, sample_b.wallets)

            # Illicit is censused (12/12, weight 1.0); other cohorts capped at 10
            self.assertEqual(sample_a.full_counts_by_stratum, {"illicit": 12, "suspicious": 30, "licit": 40, "unlabeled": 18})
            self.assertEqual(sample_a.sample_counts_by_stratum, {"illicit": 12, "suspicious": 10, "licit": 10, "unlabeled": 10})
            self.assertAlmostEqual(sample_a.sampling_weights_by_stratum["illicit"], 1.0)
            self.assertAlmostEqual(sample_a.sampling_weights_by_stratum["licit"], 4.0)
            self.assertIn("seed=42", sample_a.provenance_text())
            self.assertIn("illicit=census", sample_a.provenance_text())

            # WHERE filter restricts denominator and sample consistently
            filtered = sample_wallets_stratified(
                snapshot,
                ["tx_lifetime_days"],
                seed=42,
                max_per_cohort=5,
                illicit_census=True,
                where_sql="elig_h2_ge5 = TRUE",
            )
            self.assertEqual(filtered.full_counts_by_stratum["illicit"], 6)
            self.assertEqual(filtered.sample_counts_by_stratum["illicit"], 6)
            self.assertEqual(filtered.sample_counts_by_stratum["licit"], 5)

    def test_export_eda_plot_and_section_manifest(self) -> None:
        def _custom_plot(scale: float) -> tuple[Figure, object, pd.DataFrame]:
            fig, ax = plt.subplots(figsize=(4, 3))
            ax.plot([0, 1], [0, scale])
            return fig, ax, pd.DataFrame({"x": [0, 1], "y": [0.0, scale]})

        with tempfile.TemporaryDirectory() as tmp:
            out_base = Path(tmp) / "eda"
            self.assertEqual(
                resolve_eda_section_output_dir("univariate", base_dir=out_base),
                out_base / "univariate",
            )
            self.assertEqual(
                resolve_eda_section_output_dir("univariate", base_dir=out_base / "univariate"),
                out_base / "univariate",
            )
            with self.assertRaises(ValueError):
                resolve_eda_section_output_dir("invalid_section", base_dir=out_base)

            fig_inline, _, _ = export_eda_plot(
                _custom_plot,
                2.0,
                section="univariate",
                filename="01_demo",
                export=False,
                output_base_dir=out_base,
            )
            self.assertFalse((out_base / "univariate" / "01_demo.png").exists())
            plt.close(fig_inline)

            fig_exported, _, summary = export_eda_plot(
                _custom_plot,
                3.0,
                section="univariate",
                filename="01_demo",
                export=True,
                output_base_dir=out_base,
                dpi=72,
                close=True,
            )
            self.assertIsInstance(fig_exported, Figure)
            self.assertEqual(len(summary), 2)
            self.assertTrue(any((out_base / "univariate").glob("*01_demo.png")))
            self.assertTrue(any((out_base / "univariate").glob("*01_demo.csv")))

            manifest_path = write_section_manifest(
                "univariate",
                out_base / "univariate",
                snapshot_id="phase1_transformed_transform_20261127T224625Z",
                generated=[{"figure": "01_demo.png", "table": "01_demo.csv", "summary_rows": 2}],
            )
            parsed = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(parsed["section"], "univariate")
            self.assertEqual(parsed["snapshot_id"], "phase1_transformed_transform_20261127T224625Z")
            self.assertEqual(len(parsed["generated"]), 1)

    def test_full_mode_and_weighted_statistics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snap_dir = _write_synthetic_snapshot(Path(tmp))
            snapshot = load_transformed_snapshot(snap_dir)
            full_s = sample_wallets_for_mode(snapshot, ["tx_lifetime_days"], mode="full")
            self.assertEqual(full_s.sample_total, full_s.full_total)
            self.assertIn("Mode: full", full_s.provenance_text())
            self.assertAlmostEqual(full_s.sampling_weights_by_stratum["licit"], 1.0)

            capped_s = sample_wallets_for_mode(snapshot, ["tx_lifetime_days"], mode="capped", max_per_cohort=5)
            self.assertIn("Mode: capped", capped_s.provenance_text())
            self.assertEqual(len(capped_s.row_weights()), capped_s.sample_total)

            with self.assertRaises(ValueError):
                sample_wallets_for_mode(snapshot, ["tx_lifetime_days"], mode="invalid")

        # Verify Horvitz-Thompson weighted correlation recovers population correlation
        # Pop: 100 obs in A (corr=+1), 1000 obs in B (corr=-1); sample 100 A (w=1) and 10 B (w=100)
        x = [1.0, 2.0, 3.0, 4.0] + [1.0, 2.0, 3.0, 4.0]
        y = [1.0, 2.0, 3.0, 4.0] + [4.0, 3.0, 2.0, 1.0]
        w = [1.0, 1.0, 1.0, 1.0] + [100.0, 100.0, 100.0, 100.0]
        self.assertLess(weighted_pearsonr(x, y, w), -0.95)
        self.assertLess(weighted_spearmanr(x, y, w), -0.95)
        slope, _ = weighted_ols(x, y, w)
        self.assertLess(slope, -0.95)
        mat = weighted_corr_matrix(pd.DataFrame({"x": x, "y": y}), ["x", "y"], w)
        self.assertLess(mat.loc["x", "y"], -0.95)

        # Vectorized _weighted_midranks must handle ties and matched provenance cleanly
        import numpy as np

        from src.scripts.eda._shared.snapshot_io import WalletSample, _weighted_midranks
        from src.scripts.eda._shared.style import save_figure_and_table

        ranks = _weighted_midranks(np.array([10.0, 20.0, 10.0, 30.0]), np.array([1.0, 2.0, 3.0, 4.0]))
        # 10.0 has total weight 1+3=4 -> midrank 2.0; 20.0 -> 4+1=5.0; 30.0 -> 6+2=8.0
        np.testing.assert_allclose(ranks, [2.0, 5.0, 2.0, 8.0], atol=1e-12)

        ws_matched = WalletSample(
            wallets=pd.DataFrame({"wallet_class": ["illicit", "licit"]}),
            snapshot_id="snap",
            seed=42,
            strata_column="wallet_class",
            illicit_census=True,
            max_per_stratum=1,
            full_counts_by_stratum={"illicit": 10, "licit": 100},
            sample_counts_by_stratum={"illicit": 1, "licit": 1},
            sampling_weights_by_stratum={"illicit": 10.0, "licit": 100.0},
            mode="matched",
        )
        self.assertIn("Mode: matched", ws_matched.provenance_text())

        with tempfile.TemporaryDirectory() as tmp2:
            fig, ax = plt.subplots()
            ax.plot([0, 1], [0, 1])
            p_png = Path(tmp2) / "2026-01-01_00-00-00_alice_empty_guard.png"
            _, p_csv = save_figure_and_table(fig, pd.DataFrame([{"col": 1}]), p_png)
            save_figure_and_table(fig, pd.DataFrame(columns=["col"]), p_png)
            plt.close(fig)
            self.assertEqual(len(pd.read_csv(p_csv)), 1)

    def test_apply_theme_loads_base_mplstyle(self) -> None:
        from src.scripts.eda._shared.style import BASE_STYLE_PATH, apply_theme

        self.assertTrue(BASE_STYLE_PATH.exists())
        apply_theme()
        self.assertEqual(plt.rcParams["savefig.dpi"], 300)
        self.assertEqual(plt.rcParams["pdf.fonttype"], 42)
        self.assertEqual(plt.rcParams["svg.fonttype"], "none")
        self.assertFalse(plt.rcParams["axes.spines.top"])
        self.assertFalse(plt.rcParams["axes.spines.right"])
        self.assertTrue(plt.rcParams["axes.grid"])
        self.assertTrue(plt.rcParams["axes.axisbelow"])


if __name__ == "__main__":
    unittest.main()
