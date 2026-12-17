"""Unit tests for descriptive S1 preparation metrics (pure helpers)."""
from __future__ import annotations

import math
import unittest

import numpy as np
import pandas as pd

from src.scripts.eda.additional.s1_prep import (
    _mde_d,
    _mde_rd,
    _oneway_icc,
    compute_s1_hold_time_variants,
    compute_s1_n_out_distribution,
    compute_s1_unspent,
)


def _frame() -> pd.DataFrame:
    rows = [
        # illicit: avg holds 0, 600, 1200; n_out small
        {"wallet_class": "illicit", "n_out": 1, "avg_hold_time_prop": 0.0, "median_hold_time_prop": 0.0,
         "min_hold_time_prop": 0.0, "avg_hold_time_fifo": 0.0, "median_hold_time_fifo": 0.0, "min_hold_time_fifo": 0.0,
         "pct_vol_unspent_at_cutoff": 0.0},
        {"wallet_class": "illicit", "n_out": 2, "avg_hold_time_prop": 600.0, "median_hold_time_prop": 500.0,
         "min_hold_time_prop": 100.0, "avg_hold_time_fifo": 700.0, "median_hold_time_fifo": 600.0, "min_hold_time_fifo": 50.0,
         "pct_vol_unspent_at_cutoff": 0.7},
        {"wallet_class": "illicit", "n_out": 5, "avg_hold_time_prop": 1200.0, "median_hold_time_prop": 1000.0,
         "min_hold_time_prop": 200.0, "avg_hold_time_fifo": 1300.0, "median_hold_time_fifo": 1100.0, "min_hold_time_fifo": 150.0,
         "pct_vol_unspent_at_cutoff": 0.95},
        # licit: all fast
        {"wallet_class": "licit", "n_out": 1, "avg_hold_time_prop": 60.0, "median_hold_time_prop": 60.0,
         "min_hold_time_prop": 60.0, "avg_hold_time_fifo": 60.0, "median_hold_time_fifo": 60.0, "min_hold_time_fifo": 60.0,
         "pct_vol_unspent_at_cutoff": 0.1},
        {"wallet_class": "licit", "n_out": 3, "avg_hold_time_prop": 120.0, "median_hold_time_prop": 120.0,
         "min_hold_time_prop": 120.0, "avg_hold_time_fifo": 120.0, "median_hold_time_fifo": 120.0, "min_hold_time_fifo": 120.0,
         "pct_vol_unspent_at_cutoff": 0.2},
    ]
    return pd.DataFrame(rows)


class TestS1Prep(unittest.TestCase):
    def test_hold_time_variants(self) -> None:
        variants = compute_s1_hold_time_variants(_frame())
        self.assertEqual(len(variants), 2 * 6)  # 2 cohorts x 6 variants
        illicit = variants[(variants["wallet_class"] == "illicit") & (variants["variant"] == "prop_mean")].iloc[0]
        self.assertEqual(int(illicit["n_matched"]), 3)
        self.assertAlmostEqual(float(illicit["share_le_15m"]), 2.0 / 3.0, places=6)
        self.assertAlmostEqual(float(illicit["share_le_3m"]), 1.0 / 3.0, places=6)
        # median/min: per-wallet ratios 500/100 and 1000/200 -> median 5.0 (0/0 dropped)
        self.assertAlmostEqual(float(illicit["median_over_min_median"]), 5.0, places=6)

    def test_n_out_distribution(self) -> None:
        dist = compute_s1_n_out_distribution(_frame())
        for cohort in ("illicit", "licit"):
            total = dist[dist["wallet_class"] == cohort]["share"].sum()
            self.assertAlmostEqual(float(total), 1.0, places=6)

    def test_unspent(self) -> None:
        unspent = compute_s1_unspent(_frame()).set_index("wallet_class")
        self.assertAlmostEqual(float(unspent.loc["illicit", "mean_unspent"]), (0 + 0.7 + 0.95) / 3.0, places=6)
        self.assertAlmostEqual(float(unspent.loc["illicit", "share_gt_50"]), 2.0 / 3.0, places=6)

    def test_icc_and_mde(self) -> None:
        # Two well-separated clusters should give positive ICC.
        icc = _oneway_icc(
            cluster_n=np.array([10.0, 10.0]),
            cluster_mean=np.array([0.0, 10.0]),
            cluster_var=np.array([1.0, 1.0]),
        )
        self.assertGreater(icc, 0.5)
        # MDE d shrinks with larger n.
        small = _mde_d(100, 100)
        large = _mde_d(10_000, 10_000)
        self.assertLess(large, small)
        self.assertTrue(math.isfinite(_mde_rd(0.1, 0.05, 1000, 1000)))


if __name__ == "__main__":
    unittest.main()
