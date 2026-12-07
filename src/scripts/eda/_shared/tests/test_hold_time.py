"""Tests for pure S1 holding-time matching (FIFO and proportional)."""
from __future__ import annotations

import math
import random
import unittest

from src.scripts.eda._shared.hold_time import (
    HoldEvent,
    compute_wallet_hold_time,
)


def _ordered(events: list[HoldEvent]) -> list[HoldEvent]:
    indexed = list(enumerate(events))
    indexed.sort(key=lambda item: (float(item[1][0]), 0 if item[1][1] == "IN" else 1, item[0]))
    return [(float(ts), direction, float(amount)) for _, (ts, direction, amount) in indexed]


def _naive(events: list[HoldEvent], method: str) -> tuple[float, float, int, int]:
    ordered = _ordered(events)
    pool: list[list[float]] = []
    outs: list[tuple[float, float]] = []
    n_unmatched = 0
    for ts, direction, amount in ordered:
        if direction == "IN":
            pool.append([ts, amount])
            continue
        if amount <= 0.0 or not pool:
            outs.append((amount, math.nan))
            n_unmatched += 1
            continue
        total = sum(item[1] for item in pool)
        if total <= 0.0:
            outs.append((amount, math.nan))
            n_unmatched += 1
            continue
        matched = min(amount, total)
        weighted = 0.0
        if method == "fifo":
            remaining = matched
            while remaining > 1e-9 and pool:
                head = pool[0]
                take = min(remaining, head[1])
                weighted += take * (ts - head[0])
                head[1] -= take
                remaining -= take
                if head[1] <= 1e-9:
                    pool.pop(0)
        else:
            for item in pool:
                share = item[1] / total
                chunk = matched * share
                weighted += chunk * (ts - item[0])
                item[1] -= chunk
            pool = [item for item in pool if item[1] > 1e-9]
        outs.append((amount, weighted / matched))

    valid = [(amount, hold) for amount, hold in outs if not math.isnan(hold)]
    if valid:
        total_weight = sum(amount for amount, _ in valid)
        avg = sum(amount * hold for amount, hold in valid) / total_weight if total_weight else math.nan
        holds = sorted(hold for _, hold in valid)
        mid = len(holds) // 2
        median = holds[mid] if len(holds) % 2 else (holds[mid - 1] + holds[mid]) / 2.0
    else:
        avg = math.nan
        median = math.nan
    return avg, median, len(valid), n_unmatched


class TestHoldTime(unittest.TestCase):
    def test_single_in_out(self) -> None:
        events = [(0.0, "IN", 100.0), (60.0, "OUT", 100.0)]
        for method in ("prop", "fifo"):
            result = compute_wallet_hold_time(events, method=method)
            self.assertAlmostEqual(result.avg_hold_time, 60.0)
            self.assertAlmostEqual(result.median_hold_time, 60.0)
            self.assertEqual(result.n_in, 1)
            self.assertEqual(result.n_out, 1)
            self.assertEqual(result.n_out_matched, 1)
            self.assertEqual(result.n_out_unmatched, 0)
            self.assertAlmostEqual(result.pct_vol_unspent_at_cutoff, 0.0)

    def test_fifo_vs_proportional_diverge(self) -> None:
        events = [(0.0, "IN", 100.0), (100.0, "IN", 100.0), (200.0, "OUT", 100.0)]
        fifo = compute_wallet_hold_time(events, method="fifo")
        prop = compute_wallet_hold_time(events, method="prop")
        self.assertAlmostEqual(fifo.avg_hold_time, 200.0)
        self.assertAlmostEqual(prop.avg_hold_time, 150.0)

    def test_amount_weighted_mean_vs_median(self) -> None:
        events = [(0.0, "IN", 300.0), (10.0, "OUT", 100.0), (20.0, "OUT", 200.0)]
        for method in ("prop", "fifo"):
            result = compute_wallet_hold_time(events, method=method)
            self.assertAlmostEqual(result.avg_hold_time, (100 * 10 + 200 * 20) / 300)
            self.assertAlmostEqual(result.median_hold_time, 15.0)

    def test_same_timestamp_is_zero_hold(self) -> None:
        events = [(5.0, "OUT", 100.0), (5.0, "IN", 100.0)]
        for method in ("prop", "fifo"):
            result = compute_wallet_hold_time(events, method=method)
            self.assertEqual(result.n_out_matched, 1)
            self.assertEqual(result.n_zero_hold, 1)
            self.assertAlmostEqual(result.avg_hold_time, 0.0)

    def test_unmatched_out_is_nan(self) -> None:
        events = [(10.0, "OUT", 50.0), (20.0, "IN", 100.0), (30.0, "OUT", 50.0)]
        for method in ("prop", "fifo"):
            result = compute_wallet_hold_time(events, method=method)
            self.assertEqual(result.n_out, 2)
            self.assertEqual(result.n_out_unmatched, 1)
            self.assertEqual(result.n_out_matched, 1)
            self.assertAlmostEqual(result.avg_hold_time, 10.0)

    def test_prefunded_excess_is_counted(self) -> None:
        events = [(0.0, "IN", 40.0), (10.0, "OUT", 100.0)]
        for method in ("prop", "fifo"):
            result = compute_wallet_hold_time(events, method=method)
            self.assertEqual(result.n_out_partial, 1)
            self.assertAlmostEqual(result.excess_out_vol, 60.0)
            self.assertAlmostEqual(result.matched_vol, 40.0)
            self.assertAlmostEqual(result.avg_hold_time, 10.0)

    def test_no_out(self) -> None:
        result = compute_wallet_hold_time([(0.0, "IN", 100.0)])
        self.assertTrue(result.no_out)
        self.assertEqual(result.n_out, 0)
        self.assertTrue(math.isnan(result.avg_hold_time))
        self.assertAlmostEqual(result.pct_vol_unspent_at_cutoff, 1.0)

    def test_invalid_method_rejected(self) -> None:
        with self.assertRaises(ValueError):
            compute_wallet_hold_time([], method="lifo")

    def test_negative_amount_rejected(self) -> None:
        with self.assertRaises(ValueError):
            compute_wallet_hold_time([(0.0, "IN", -1.0)])

    def test_parity_with_naive_reference(self) -> None:
        rng = random.Random(20261206)
        for _ in range(200):
            events: list[HoldEvent] = []
            for _ in range(rng.randint(1, 8)):
                events.append(
                    (
                        float(rng.randint(0, 50)),
                        "IN",
                        float(rng.randint(1, 500)),
                    )
                )
            for _ in range(rng.randint(1, 8)):
                events.append(
                    (
                        float(rng.randint(0, 50)),
                        "OUT",
                        float(rng.randint(1, 500)),
                    )
                )
            for method in ("prop", "fifo"):
                got = compute_wallet_hold_time(events, method=method)
                exp_avg, exp_median, exp_matched, exp_unmatched = _naive(events, method)
                self.assertEqual(got.n_out_matched, exp_matched)
                self.assertEqual(got.n_out_unmatched, exp_unmatched)
                if math.isnan(exp_avg):
                    self.assertTrue(math.isnan(got.avg_hold_time))
                else:
                    self.assertAlmostEqual(got.avg_hold_time, exp_avg, places=6)
                    self.assertAlmostEqual(got.median_hold_time, exp_median, places=6)


if __name__ == "__main__":
    unittest.main()
