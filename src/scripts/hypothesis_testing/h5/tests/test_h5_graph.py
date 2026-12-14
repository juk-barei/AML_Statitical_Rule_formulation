"""Tests for the H5 transaction-graph BFS and specificity/holdout helpers."""
from __future__ import annotations

import unittest

import duckdb
import numpy as np
import pandas as pd

from src.scripts.hypothesis_testing.h5.graph import (
    _bfs,
    _holdout_rows,
    _specificity_rows,
)


def _conn_with_edges(edges: list[tuple[str, str]]) -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect(database=":memory:")
    conn.execute("CREATE TEMP TABLE h5_edges (from_address VARCHAR, to_address VARCHAR)")
    if edges:
        conn.executemany("INSERT INTO h5_edges VALUES (?, ?)", edges)
    return conn


class TestBfs(unittest.TestCase):
    def test_chain_depth_and_root(self) -> None:
        conn = _conn_with_edges([("S", "A"), ("A", "B"), ("B", "C"), ("C", "D"), ("D", "E")])
        try:
            seeds = pd.DataFrame({"wallet_address": ["S"]})
            table = _bfs(conn, seeds, "t", 4)
            got = conn.execute(f"SELECT wallet_address, d, root FROM {table}").fetchdf().set_index("wallet_address")
            self.assertEqual(int(got.loc["S", "d"]), 0)
            self.assertEqual(int(got.loc["A", "d"]), 1)
            self.assertEqual(int(got.loc["D", "d"]), 4)
            self.assertNotIn("E", got.index)  # depth cap
            self.assertEqual(got.loc["D", "root"], "S")
        finally:
            conn.close()

    def test_cycle_and_unreached(self) -> None:
        conn = _conn_with_edges([("X", "Y"), ("Y", "X")])
        try:
            seeds = pd.DataFrame({"wallet_address": ["X"]})
            table = _bfs(conn, seeds, "t", 3)
            got = conn.execute(f"SELECT wallet_address, d FROM {table}").fetchdf().set_index("wallet_address")
            self.assertEqual(int(got.loc["Y", "d"]), 1)
            self.assertEqual(int(got.loc["X", "d"]), 0)
            self.assertEqual(len(got), 2)
        finally:
            conn.close()

    def test_two_sources_nearest_root(self) -> None:
        conn = _conn_with_edges([("S1", "A"), ("A", "B"), ("S2", "B")])
        try:
            seeds = pd.DataFrame({"wallet_address": ["S1", "S2"]})
            table = _bfs(conn, seeds, "t", 3)
            got = conn.execute(f"SELECT wallet_address, d FROM {table}").fetchdf().set_index("wallet_address")
            self.assertEqual(int(got.loc["B", "d"]), 1)  # reached directly from S2
            self.assertEqual(int(got.loc["A", "d"]), 1)
        finally:
            conn.close()


class TestSpecificityAndHoldout(unittest.TestCase):
    def test_specificity_rows(self) -> None:
        combined = pd.DataFrame(
            {
                "wallet_address": ["a", "b", "c", "d"],
                "wallet_class": ["licit", "licit", "suspicious", "suspicious"],
                "d": [1.0, np.nan, 2.0, 5.0],
                "root": ["S", None, "S", "S"],
            }
        )
        rows = _specificity_rows(combined)
        licit1 = rows[(rows["class"] == "licit") & (rows["k"] == 1)].iloc[0]
        self.assertEqual(int(licit1["reached"]), 1)
        susp4 = rows[(rows["class"] == "suspicious") & (rows["k"] == 4)].iloc[0]
        self.assertEqual(int(susp4["reached"]), 1)  # d=5 not <=4
        far = rows[(rows["class"] == "suspicious") & (rows["k"] == ">4_or_unreached")].iloc[0]
        self.assertEqual(int(far["reached"]), 1)

    def test_holdout_rows(self) -> None:
        b = pd.DataFrame({"d": [1.0, 2.0, np.nan, 8.0], "root": ["S", "S", np.nan, "S"]})
        l = pd.DataFrame({"d": [np.nan] * 8, "root": [np.nan] * 8})
        rows = _holdout_rows(b, l, n_boot=20, seed=1)
        k1 = rows[rows["rule_name"] == "proximity_le_1"].iloc[0]
        self.assertEqual(int(k1["pass_a"]), 1)
        self.assertEqual(int(k1["n_a"]), 4)
        # B is closer than licit, so RD should be positive for k=2
        k2 = rows[rows["rule_name"] == "proximity_le_2"].iloc[0]
        self.assertGreater(k2["risk_diff_a_minus_b"], 0)


if __name__ == "__main__":
    unittest.main()
