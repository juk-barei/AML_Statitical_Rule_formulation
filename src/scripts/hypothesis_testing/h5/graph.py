"""H5 graph audit: transaction-graph distance to seeds (specificity + holdout).

The snapshot has no licit hop/score, so H5 cannot be an illicit-vs-licit score
test. This module supplies the licit counterfactual from the transaction graph:

1. **Specificity** — BFS from all illicit seeds (depth <= 4) and measure how
   often a licit sample is reachable. A score that only ``suspicious`` carries is
   non-specific if licit wallets are equally close.
2. **Seed-holdout** — split illicit seeds into A/B; BFS from **A only**; compare
   reachability of held-out illicit **B** against the licit sample. B never
   builds the proximity, so the test is not circular for B.

Edges are distinct undirected transfers from ``clean_transactions``
(``is_valid_for_features``, no self-loops). BFS keeps the first-reach distance
and the root (nearest A/B seed), so the holdout contrast can be cluster-aware.
"""
from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from src.scripts.config import H5_GRAPH_SEED, H5_LICIT_SAMPLE, H5_MAX_HOP
from src.scripts.eda._shared.snapshot_io import TransformedSnapshot, load_transformed_snapshot, open_snapshot_duckdb
from src.scripts.eda.bivariate.metrics import wilson_ci
from src.scripts.hypothesis_testing.shared import (
    resolve_ht_output_dir,
    two_proportion_contrast,
    write_ht_csv,
    write_ht_manifest,
)
from src.scripts.output_utils import get_artifact_output_path, set_overwrite_outputs

KS: tuple[int, ...] = tuple(range(1, H5_MAX_HOP + 1))


def build_edges(conn: duckdb.DuckDBPyConnection, *, no_dust: bool = False) -> int:
    """Distinct directed valid edges as an in-memory temp table ``h5_edges``."""
    extra = ""
    if no_dust:
        extra = " AND NOT is_1sun_dust AND NOT is_trx_4444_artifact"
    conn.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE h5_edges AS
        SELECT DISTINCT from_address, to_address
        FROM clean_transactions
        WHERE is_valid_for_features
          AND from_address IS NOT NULL
          AND to_address IS NOT NULL
          AND from_address <> to_address
          {extra}
        """
    )
    return int(conn.execute("SELECT COUNT(*) FROM h5_edges").fetchone()[0])


def _bfs(conn: duckdb.DuckDBPyConnection, seeds: pd.DataFrame, name: str, max_depth: int) -> str:
    """Iterative first-reach BFS; returns the ``<name>_dist(wallet,d,root)`` table."""
    seed_table = f"_{name}_seeds"
    dist_table = f"{name}_dist"
    front_table = f"{name}_front"
    conn.register(seed_table, seeds[["wallet_address"]].drop_duplicates())
    conn.execute(f"DROP TABLE IF EXISTS {dist_table}")
    conn.execute(f"CREATE TEMP TABLE {dist_table} (wallet_address VARCHAR, d INTEGER, root VARCHAR)")
    conn.execute(f"INSERT INTO {dist_table} SELECT wallet_address, 0, wallet_address FROM {seed_table}")
    conn.execute(f"DROP TABLE IF EXISTS {front_table}")
    conn.execute(f"CREATE TEMP TABLE {front_table} AS SELECT wallet_address, wallet_address AS root FROM {seed_table}")
    for depth in range(1, max_depth + 1):
        new_table = f"{name}_new_{depth}"
        conn.execute(f"DROP TABLE IF EXISTS {new_table}")
        conn.execute(
            f"""
            CREATE TEMP TABLE {new_table} AS
            WITH nbr AS (
                SELECT e.to_address AS n, f.root AS root
                FROM h5_edges e JOIN {front_table} f ON e.from_address = f.wallet_address
                UNION ALL
                SELECT e.from_address AS n, f.root AS root
                FROM h5_edges e JOIN {front_table} f ON e.to_address = f.wallet_address
            ),
            dedup AS (SELECT n, MIN(root) AS root FROM nbr GROUP BY n)
            SELECT dedup.n AS wallet_address, dedup.root
            FROM dedup ANTI JOIN {dist_table} d ON dedup.n = d.wallet_address
            """
        )
        conn.execute(f"INSERT INTO {dist_table} SELECT wallet_address, {depth}, root FROM {new_table}")
        conn.execute(f"DROP TABLE {front_table}")
        conn.execute(f"ALTER TABLE {new_table} RENAME TO {front_table}")
    return dist_table


def _targets(conn: duckdb.DuckDBPyConnection, wallet_class: str, n: int, seed: int) -> pd.DataFrame:
    return conn.execute(
        f"""
        SELECT wallet_address, wallet_class
        FROM wallet_features
        WHERE wallet_class = '{wallet_class}'
        ORDER BY md5(wallet_address || ':{int(seed)}'), wallet_address
        LIMIT {int(n)}
        """
    ).fetchdf()


def _illicit_split(conn: duckdb.DuckDBPyConnection, seed: int) -> pd.DataFrame:
    return conn.execute(
        f"""
        SELECT wallet_address,
               MOD(hash(wallet_address || ':{int(seed)}'), 2) AS split
        FROM cohort_wallet
        WHERE wallet_class = 'illicit'
        """
    ).fetchdf()


def _label(conn: duckdb.DuckDBPyConnection, dist_table: str, targets: pd.DataFrame, alias: str) -> pd.DataFrame:
    conn.register(f"_{alias}", targets[["wallet_address", "wallet_class"]].drop_duplicates())
    return conn.execute(
        f"""
        SELECT t.wallet_address, t.wallet_class, d.d, d.root
        FROM _{alias} t LEFT JOIN {dist_table} d USING(wallet_address)
        """
    ).fetchdf()


def _combine_distance(conn: duckdb.DuckDBPyConnection, a: pd.DataFrame, b: pd.DataFrame) -> pd.DataFrame:
    conn.register("_a", a)
    conn.register("_b", b)
    return conn.execute(
        """
        SELECT a.wallet_address, a.wallet_class,
               CASE WHEN a.d IS NULL THEN b.d WHEN b.d IS NULL THEN a.d
                    WHEN a.d <= b.d THEN a.d ELSE b.d END AS d,
               CASE WHEN a.d IS NULL THEN b.root WHEN b.d IS NULL THEN a.root
                    WHEN a.d <= b.d THEN a.root ELSE b.root END AS root
        FROM _a a LEFT JOIN _b b USING(wallet_address)
        """
    ).fetchdf()


def _specificity_rows(combined: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for cls in sorted(combined["wallet_class"].unique()):
        sub = combined[combined["wallet_class"] == cls]
        n = int(len(sub))
        d = pd.to_numeric(sub["d"], errors="coerce").to_numpy(dtype=float)
        for k in KS:
            reached = int(np.sum(np.isfinite(d) & (d <= k)))
            lo, hi = wilson_ci(reached, n) if n else (np.nan, np.nan)
            rows.append({"class": cls, "k": k, "n": n, "reached": reached, "rate": (reached / n if n else np.nan), "ci_low": lo, "ci_high": hi})
        far = ~(np.isfinite(d) & (d <= float(KS[-1])))
        rows.append({"class": cls, "k": f">{KS[-1]}_or_unreached", "n": n, "reached": int(np.sum(far)), "rate": float(np.mean(far)), "ci_low": np.nan, "ci_high": np.nan})
    return pd.DataFrame(rows)


def _bootstrap_rd(b_df: pd.DataFrame, l_df: pd.DataFrame, k: int, *, n_boot: int, seed: int) -> dict[str, float]:
    """Cluster bootstrap by nearest seed root; unreached wallets share a sentinel."""
    def prep(df: pd.DataFrame) -> pd.DataFrame:
        d = pd.to_numeric(df["d"], errors="coerce").to_numpy(dtype=float)
        reached = (np.isfinite(d) & (d <= k)).astype(float)
        root = df["root"].fillna("__unreached__").astype(str).to_numpy()
        out = pd.DataFrame({"root": root, "reached": reached})
        return out.groupby("root")["reached"].agg(["sum", "count"]).reset_index()

    b = prep(b_df).rename(columns={"sum": "b_r", "count": "b_n"}).set_index("root")
    l = prep(l_df).rename(columns={"sum": "l_r", "count": "l_n"}).set_index("root")
    merged = b.join(l, how="outer").fillna(0.0)
    roots = merged.index.to_numpy()
    if roots.size == 0:
        return {"boot_rd_ci_low": np.nan, "boot_rd_ci_high": np.nan, "p_boot": np.nan}
    br, bn = merged["b_r"].to_numpy(), merged["b_n"].to_numpy()
    lr, ln = merged["l_r"].to_numpy(), merged["l_n"].to_numpy()
    obs = (br.sum() / max(bn.sum(), 1.0)) - (lr.sum() / max(ln.sum(), 1.0))
    rng = np.random.default_rng(seed)
    boots = np.empty(n_boot, dtype=float)
    for i in range(n_boot):
        idx = rng.integers(0, roots.size, size=roots.size)
        boots[i] = (br[idx].sum() / max(bn[idx].sum(), 1.0)) - (lr[idx].sum() / max(ln[idx].sum(), 1.0))
    boots = boots[np.isfinite(boots)]
    centered = boots - np.mean(boots)
    p = float((np.sum(np.abs(centered) >= abs(obs)) + 1.0) / (boots.size + 1.0)) if boots.size else np.nan
    lo, hi = np.percentile(boots, [2.5, 97.5]) if boots.size else (np.nan, np.nan)
    return {"boot_rd_ci_low": float(lo), "boot_rd_ci_high": float(hi), "p_boot": p}


def _holdout_rows(b_df: pd.DataFrame, l_df: pd.DataFrame, *, n_boot: int, seed: int) -> pd.DataFrame:
    rows = []
    for k in KS:
        bd = pd.to_numeric(b_df["d"], errors="coerce").to_numpy(dtype=float)
        ld = pd.to_numeric(l_df["d"], errors="coerce").to_numpy(dtype=float)
        b_reached = int(np.sum(np.isfinite(bd) & (bd <= k)))
        l_reached = int(np.sum(np.isfinite(ld) & (ld <= k)))
        row = two_proportion_contrast(
            b_reached, int(len(b_df)), l_reached, int(len(l_df)),
            label_a="held_out_illicit_B", label_b="licit_sample",
            rule_name=f"proximity_le_{k}", scope="seed_holdout",
        )
        if k == H5_MAX_HOP:
            row.update(_bootstrap_rd(b_df, l_df, k, n_boot=n_boot, seed=seed))
        rows.append(row)
    return pd.DataFrame(rows)


def _spec_rate(spec: pd.DataFrame, cls: str, k: int) -> float:
    row = spec[(spec["class"] == cls) & (spec["k"] == k)]
    return float(row["rate"].iloc[0]) * 100.0 if not row.empty else float("nan")


def _hold_row(holdout: pd.DataFrame, k: int) -> pd.Series:
    return holdout[holdout["rule_name"] == f"proximity_le_{k}"].iloc[0]


def _hold_rate(holdout: pd.DataFrame, k: int, arm: str) -> float:
    col = "rate_a" if arm == "a" else "rate_b"
    return float(_hold_row(holdout, k)[col]) * 100.0


def _hold_rd(holdout: pd.DataFrame, k: int) -> float:
    return float(_hold_row(holdout, k)["risk_diff_a_minus_b"]) * 100.0


def _hold_ci(holdout: pd.DataFrame, k: int, col: str) -> float:
    return float(_hold_row(holdout, k)[col]) * 100.0


def _hold_p(holdout: pd.DataFrame, k: int) -> float:
    return float(_hold_row(holdout, k)["p_value_fisher"])


def run_h5_graph_pipeline(
    *,
    snapshot: TransformedSnapshot | None = None,
    out_dir: Path | None = None,
    licit_sample: int = H5_LICIT_SAMPLE,
    max_depth: int = H5_MAX_HOP,
    seed: int = H5_GRAPH_SEED,
    n_boot: int = 500,
    no_dust: bool = False,
    verbose: bool = True,
) -> dict[str, Any]:
    """Run the specificity and seed-holdout graph audits and write outputs."""
    snapshot = snapshot if snapshot is not None else load_transformed_snapshot()
    out_dir = out_dir if out_dir is not None else resolve_ht_output_dir("h5", stage="before_resampling")
    out_dir.mkdir(parents=True, exist_ok=True)

    conn = open_snapshot_duckdb(snapshot)
    try:
        n_edges = build_edges(conn, no_dust=no_dust)
        if verbose:
            print(f"[ht.h5.graph] edges={n_edges:,} (no_dust={no_dust})")
        split = _illicit_split(conn, seed)
        a_seeds = split[split["split"] == 0][["wallet_address"]]
        b_seeds = split[split["split"] == 1][["wallet_address"]]
        if verbose:
            print(f"[ht.h5.graph] seed split A={len(a_seeds):,} B={len(b_seeds):,}")

        dist_a = _bfs(conn, a_seeds, "h5_a", max_depth)
        dist_b = _bfs(conn, b_seeds, "h5_b", max_depth)
        if verbose:
            print(f"[ht.h5.graph] reached A={conn.execute(f'SELECT COUNT(*) FROM {dist_a}').fetchone()[0]:,} "
                  f"B={conn.execute(f'SELECT COUNT(*) FROM {dist_b}').fetchone()[0]:,}")

        licit = _targets(conn, "licit", licit_sample, seed)
        susp = _targets(conn, "suspicious", licit_sample, seed)
        spec_targets = pd.concat([licit, susp], ignore_index=True)
        spec = _combine_distance(
            conn,
            _label(conn, dist_a, spec_targets, "spec_a"),
            _label(conn, dist_b, spec_targets, "spec_b"),
        )
        spec_df = _specificity_rows(spec)

        b_targets = split[split["split"] == 1][["wallet_address"]]
        b_targets = b_targets.assign(wallet_class="illicit")
        b_lab = _label(conn, dist_a, b_targets, "hold_b")
        l_lab = _label(conn, dist_a, licit, "hold_l")
        holdout_df = _holdout_rows(b_lab, l_lab, n_boot=n_boot, seed=seed)
    finally:
        conn.close()

    spec_csv = write_ht_csv(out_dir, "graph_specificity", spec_df)
    hold_csv = write_ht_csv(out_dir, "holdout_proximity", holdout_df)

    licit_k = spec_df[(spec_df["class"] == "licit") & (spec_df["k"] == max_depth)]
    susp_k = spec_df[(spec_df["class"] == "suspicious") & (spec_df["k"] == max_depth)]
    hold4 = holdout_df[holdout_df["rule_name"] == f"proximity_le_{max_depth}"].iloc[0]
    licit_rate = float(licit_k["rate"].iloc[0]) if not licit_k.empty else float("nan")
    susp_rate = float(susp_k["rate"].iloc[0]) if not susp_k.empty else float("nan")
    verdict = "descriptive"
    verdict_md = f"""# H5 Graph Audit — Seed Holdout & Licit Specificity
<!-- Created: 2026-12-13 | Edit count: 1 -->

- **Snapshot:** `{snapshot.snapshot_id}`; edges from `clean_transactions` (`is_valid_for_features`, no self-loops; no_dust={no_dust}).
- **Graph:** `{n_edges:,}` distinct directed edges; undirected BFS depth <= `{max_depth}`.
- **Seed split:** illicit seeds A `{len(a_seeds):,}` / B `{len(b_seeds):,}` (deterministic hash, seed={seed}); BFS from **A only** for the holdout test.
- **Specificity (all seeds = A ∪ B), reachable within k hops:**

| k | licit | suspicious |
| ---: | ---: | ---: |
| 1 | {_spec_rate(spec_df, 'licit', 1):.3f}% | {_spec_rate(spec_df, 'suspicious', 1):.3f}% |
| 2 | {_spec_rate(spec_df, 'licit', 2):.3f}% | {_spec_rate(spec_df, 'suspicious', 2):.3f}% |
| 3 | {_spec_rate(spec_df, 'licit', 3):.3f}% | {_spec_rate(spec_df, 'suspicious', 3):.3f}% |
| 4 | {_spec_rate(spec_df, 'licit', 4):.3f}% | {_spec_rate(spec_df, 'suspicious', 4):.3f}% |

- **Seed-holdout (BFS from A only):** held-out illicit B vs licit sample, RD = `P(d<=k|B) - P(d<=k|licit)`:

| k | B rate | licit rate | RD (Newcombe 95% CI) | Fisher p |
| ---: | ---: | ---: | --- | ---: |
| 1 | {_hold_rate(holdout_df, 1, 'a'):.3f}% | {_hold_rate(holdout_df, 1, 'b'):.3f}% | {_hold_rd(holdout_df, 1):+.3f}pp [{_hold_ci(holdout_df, 1, 'rd_ci_low'):+.3f}, {_hold_ci(holdout_df, 1, 'rd_ci_high'):+.3f}] | {_hold_p(holdout_df, 1):.2e} |
| 2 | {_hold_rate(holdout_df, 2, 'a'):.3f}% | {_hold_rate(holdout_df, 2, 'b'):.3f}% | {_hold_rd(holdout_df, 2):+.3f}pp [{_hold_ci(holdout_df, 2, 'rd_ci_low'):+.3f}, {_hold_ci(holdout_df, 2, 'rd_ci_high'):+.3f}] | {_hold_p(holdout_df, 2):.2e} |
| 3 | {_hold_rate(holdout_df, 3, 'a'):.3f}% | {_hold_rate(holdout_df, 3, 'b'):.3f}% | {_hold_rd(holdout_df, 3):+.3f}pp [{_hold_ci(holdout_df, 3, 'rd_ci_low'):+.3f}, {_hold_ci(holdout_df, 3, 'rd_ci_high'):+.3f}] | {_hold_p(holdout_df, 3):.2e} |
| 4 | {_hold_rate(holdout_df, 4, 'a'):.3f}% | {_hold_rate(holdout_df, 4, 'b'):.3f}% | {_hold_rd(holdout_df, 4):+.3f}pp [{_hold_ci(holdout_df, 4, 'rd_ci_low'):+.3f}, {_hold_ci(holdout_df, 4, 'rd_ci_high'):+.3f}] | {_hold_p(holdout_df, 4):.2e} |

- **Seed-holdout at k={max_depth} (primary), cluster bootstrap by nearest A seed:** RD = `{hold4['risk_diff_a_minus_b']*100:+.3f}pp` (bootstrap 95% CI `[{hold4.get('boot_rd_ci_low', float('nan'))*100:+.3f}, {hold4.get('boot_rd_ci_high', float('nan'))*100:+.3f}]`, `p_boot = {hold4.get('p_boot', float('nan')):.4f}`).
- **Reading:** proximity is highly specific at **1–2 hops** (held-out illicit ≈{_hold_rate(holdout_df, 2, 'a'):.1f}% vs licit ≈{_hold_rate(holdout_df, 2, 'b'):.1f}% at k=2), but the graph **saturates by 4 hops** (licit ≈{_spec_rate(spec_df, 'licit', 4):.1f}%), so the rule's `d<=4` cap is **non-specific**; `d<=2` is the usable band.
- **Status:** **`{verdict}`** — a graph audit of proximity, not a validation of the S5 score on licit (licit remains unscored).
"""
    verdict_path = get_artifact_output_path(out_dir, "graph_verdict", "md")
    verdict_path.write_text(verdict_md, encoding="utf-8")

    artifacts = [
        {"file": spec_csv.name, "step": 5},
        {"file": hold_csv.name, "step": 5},
        {"file": verdict_path.name, "step": 8},
    ]
    manifest_path = write_ht_manifest(
        "h5",
        out_dir,
        snapshot_id=snapshot.snapshot_id,
        artifacts=artifacts,
        extra={"audit": "graph", "no_dust": no_dust, "max_depth": max_depth, "seed": seed, "n_edges": n_edges},
        name="graph_manifest",
    )
    if verbose:
        print(f"[ht.h5.graph] holdout RD={hold4['risk_diff_a_minus_b']*100:+.3f}pp "
              f"licit_le{max_depth}={licit_rate*100:.3f}% manifest={manifest_path}")
    return {"specificity": spec_df, "holdout": holdout_df, "manifest_path": str(manifest_path)}


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Frozen transformed snapshot directory (default: latest).")
    parser.add_argument("--output-dir", type=Path, default=None, help="Output directory (default: before_resampling/h5).")
    parser.add_argument("--licit-sample", type=int, default=H5_LICIT_SAMPLE, help="Licit wallets sampled for the specificity/holdout tests.")
    parser.add_argument("--max-depth", type=int, default=H5_MAX_HOP, help="BFS depth cap (hops).")
    parser.add_argument("--seed", type=int, default=H5_GRAPH_SEED, help="Seed split and bootstrap seed.")
    parser.add_argument("--n-boot", type=int, default=500, help="Cluster-bootstrap resamples for the holdout RD.")
    parser.add_argument("--no-dust", action="store_true", help="Exclude 1-SUN dust and 4444 artifacts from graph edges.")
    parser.add_argument("--overwrite", action="store_true", help="Mark prior output rows/artifacts overwritten instead of appending duplicates.")
    parser.add_argument("--quiet", action="store_true", help="Suppress progress output.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.overwrite:
        set_overwrite_outputs(True)
    snapshot = load_transformed_snapshot(args.snapshot_dir)
    if not args.quiet:
        print(f"[ht.h5.graph] Options: snapshot={snapshot.snapshot_id} licit_sample={args.licit_sample} "
              f"max_depth={args.max_depth} seed={args.seed} n_boot={args.n_boot} no_dust={args.no_dust} overwrite={args.overwrite}")
    run_h5_graph_pipeline(
        snapshot=snapshot,
        out_dir=args.output_dir,
        licit_sample=args.licit_sample,
        max_depth=args.max_depth,
        seed=args.seed,
        n_boot=args.n_boot,
        no_dust=args.no_dust,
        verbose=not args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
