"""Tests for H1 robustness sensitivities (weighted, stratified, threshold)."""
from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.scripts.hypothesis_testing.h1.robustness import (
    run_h1_robustness,
    stratified_contrast,
    threshold_sensitivity,
    weighted_contrast,
)


def _frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    df["s1_pass_avg"] = df["s1_pass_avg"].astype(int)
    df["s1_pass_min"] = df["s1_pass_min"].astype(int)
    return df


class TestWeightedContrast(unittest.TestCase):
    def test_weighted_mean_and_pass_diff(self) -> None:
        rows = []
        # illicit: mean log-hold = 1.0, never passes avg, half pass min
        for hold, pa, pm in [(1.0, 0, 1), (1.0, 0, 0), (1.0, 0, 1), (1.0, 0, 0)]:
            rows.append({
                "wallet_class": "illicit", "log_hold": hold, "avg_hold": math.expm1(hold),
                "min_hold": math.expm1(hold), "ratio_ok": True,
                "s1_pass_avg": pa, "s1_pass_min": pm, "sampling_weight": 1.0,
                "stratum_key": "s", "activity_band": "b", "matched": 1,
            })
        # licit: weighted mean = (0+0+2*3+2*3)/8 = 1.5, avg pass = 1/8
        for hold, pa, pm, w in [(0.0, 1, 1, 1.0), (0.0, 0, 1, 1.0), (2.0, 0, 0, 3.0), (2.0, 0, 0, 3.0)]:
            rows.append({
                "wallet_class": "licit", "log_hold": hold, "avg_hold": math.expm1(hold),
                "min_hold": math.expm1(hold), "ratio_ok": True,
                "s1_pass_avg": pa, "s1_pass_min": pm, "sampling_weight": w,
                "stratum_key": "s", "activity_band": "b", "matched": 1,
            })
        res = weighted_contrast(_frame(rows), n_boot=20, seed=1)
        mean_row = res[0]
        self.assertAlmostEqual(mean_row["mean_illicit"], 1.0, places=6)
        self.assertAlmostEqual(mean_row["mean_licit"], 1.5, places=6)
        self.assertAlmostEqual(mean_row["effect"], -0.5, places=6)
        self.assertAlmostEqual(mean_row["effect_ratio"], math.exp(-0.5), places=6)
        self.assertAlmostEqual(res[1]["effect"], -(1.0 / 8.0), places=6)


class TestThresholdSensitivity(unittest.TestCase):
    def test_monotone_in_threshold(self) -> None:
        rows = []
        for hold in [60.0, 300.0, 1800.0, 7200.0]:
            for arm in ("illicit", "licit"):
                rows.append({
                    "wallet_class": arm, "log_hold": math.log1p(hold), "avg_hold": hold,
                    "min_hold": hold, "ratio_ok": True, "s1_pass_avg": 0, "s1_pass_min": 0,
                    "sampling_weight": 1.0, "stratum_key": "s", "activity_band": "b", "matched": 1,
                })
        res = threshold_sensitivity(_frame(rows), thresholds=(180.0, 900.0, 3600.0, 86400.0))
        for arm in ("illicit", "licit"):
            arm_rows = [r for r in res if r["arm"] == arm]
            rates = [r["avg_pass_unweighted"] for r in arm_rows]
            self.assertEqual(rates, sorted(rates))
            self.assertAlmostEqual(rates[-1], 1.0)
        # at 180s only the 60s wallet passes
        ill_180 = next(r for r in res if r["arm"] == "illicit" and r["threshold_sec"] == 180.0)
        self.assertAlmostEqual(ill_180["avg_pass_unweighted"], 0.25)


class TestStratifiedContrast(unittest.TestCase):
    def test_band_signs_and_mh_row(self) -> None:
        rows = []
        # band A: illicit lower pass -> negative RD
        spec = {"A": (0, 4, 3, 4), "B": (3, 4, 0, 4)}
        for band, (pa, na, pc, nc) in spec.items():
            for i in range(na):
                rows.append({
                    "wallet_class": "illicit", "log_hold": 1.0, "avg_hold": 1.0,
                    "min_hold": 1.0, "ratio_ok": True, "s1_pass_avg": int(i < pa),
                    "s1_pass_min": int(i < pa), "sampling_weight": 1.0, "stratum_key": band,
                    "activity_band": band, "matched": 1,
                })
            for i in range(nc):
                rows.append({
                    "wallet_class": "licit", "log_hold": 1.0, "avg_hold": 1.0,
                    "min_hold": 1.0, "ratio_ok": True, "s1_pass_avg": int(i < pc),
                    "s1_pass_min": int(i < pc), "sampling_weight": 1.0, "stratum_key": band,
                    "activity_band": band, "matched": 1,
                })
        res = stratified_contrast(_frame(rows))
        bands = {r["activity_band"]: r for r in res if r["metric"] == "stratified_avg_pass"}
        self.assertLess(bands["A"]["risk_diff_illicit_minus_licit"], 0)
        self.assertGreater(bands["B"]["risk_diff_illicit_minus_licit"], 0)
        self.assertTrue(any(r["metric"] == "stratified_avg_pass_mh_pooled" for r in res))


class TestRunRobustness(unittest.TestCase):
    def test_writes_three_csvs(self) -> None:
        rows = []
        for i, hold in enumerate([60.0, 300.0, 1800.0, 7200.0, 60.0, 1800.0]):
            arm = "illicit" if i < 3 else "licit"
            rows.append({
                "wallet_class": arm, "log_hold": math.log1p(hold), "avg_hold": hold,
                "min_hold": hold, "ratio_ok": True,
                "s1_pass_avg": int(hold <= 900), "s1_pass_min": int(hold <= 900),
                "sampling_weight": 1.0, "stratum_key": "s", "activity_band": "b", "matched": 1,
            })
        with tempfile.TemporaryDirectory() as tmp:
            summary = run_h1_robustness(_frame(rows), Path(tmp), n_boot=20)
            self.assertEqual(len(summary["weighted"]), 3)
            self.assertTrue(summary["paths"]["weighted_contrast"].exists())
            self.assertTrue(summary["paths"]["stratified_contrast"].exists())
            self.assertTrue(summary["paths"]["threshold_sensitivity"].exists())
            self.assertGreaterEqual(summary["n_bands"], 1)


if __name__ == "__main__":
    unittest.main()
