"""Tests for shared lie-factor and geometric-bin helpers."""
from __future__ import annotations

import math
import unittest

from src.scripts.eda._shared.lie_factor import (
    bar_height_lie_factor,
    bin_width_lie_factors,
    geometric_bin_edges,
    lie_factor,
)


class TestLieFactor(unittest.TestCase):
    def test_geometric_bins_are_fixed_percentage_increases(self) -> None:
        edges = geometric_bin_edges(1.0, 1000.0, ratio=1.10)
        self.assertAlmostEqual(edges[0], 1.0)
        self.assertGreaterEqual(edges[-1], 1000.0)
        for left, right in zip(edges[:-1], edges[1:], strict=True):
            self.assertAlmostEqual(right / left, 1.10, places=10)

    def test_geometric_bins_on_log_axis_have_lie_factor_one(self) -> None:
        edges = geometric_bin_edges(0.01, 10000.0, ratio=1.10)
        visual_widths = [
            math.log10(right) - math.log10(left)
            for left, right in zip(edges[:-1], edges[1:], strict=True)
        ]
        factors = bin_width_lie_factors(edges, visual_widths)
        for value in factors:
            self.assertAlmostEqual(value, 1.0, places=10)

    def test_linear_bins_on_log_axis_are_detected(self) -> None:
        edges = (1.0, 2.0, 4.0, 16.0)
        visual_widths = [
            math.log10(right) - math.log10(left)
            for left, right in zip(edges[:-1], edges[1:], strict=True)
        ]
        factors = bin_width_lie_factors(edges, visual_widths)
        self.assertTrue(any(abs(value - 1.0) > 1e-9 for value in factors))

    def test_zero_baseline_bar_heights_are_honest(self) -> None:
        self.assertAlmostEqual(
            bar_height_lie_factor(100.0, 110.0, 100.0, 110.0),
            1.0,
            places=12,
        )

    def test_truncated_axis_exaggerates(self) -> None:
        # Data grows 100 -> 110 (10%). A chart whose baseline is 80 shows
        # heights 20 -> 30 (50% visual growth), so lie factor = 5.
        self.assertAlmostEqual(
            bar_height_lie_factor(100.0, 110.0, 20.0, 30.0),
            5.0,
            places=12,
        )

    def test_zero_data_effect_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            lie_factor(0.0, 0.5)


if __name__ == "__main__":
    unittest.main()
