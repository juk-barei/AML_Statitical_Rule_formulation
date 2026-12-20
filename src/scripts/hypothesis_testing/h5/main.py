"""H5 (seed proximity) — score distribution + within-suspicious proximity gradient.

S5 is a *scoring rule*: distance to a known illicit seed decays as
``2^(1-d)``. The snapshot only scores ``suspicious`` (hop 1–5); licit and
unlabeled have no hop by construction, so **no illicit-vs-licit score contrast is
defined**. This phase reports the score distribution and tests whether the
proximity ordering is coherent with the other rule flags (S1/H2/H3) inside
``suspicious``. The licit graph audit lives in Phase B (``graph.py``).
"""
from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.scripts.config import H5_GRADIENT_SAMPLE_PER_HOP, H5_H3_SAMPLE_PER_HOP
from src.scripts.eda._shared.snapshot_io import (
    TransformedSnapshot,
    load_transformed_snapshot,
)
from src.scripts.eda.bivariate.metrics import wilson_ci
from src.scripts.hypothesis_testing.h5.data import load_h5_frames
from src.scripts.hypothesis_testing.h5.trend import (
    cochran_armitage_trend,
    spearman_trend,
)
from src.scripts.hypothesis_testing.shared import (
    resolve_ht_output_dir,
    write_ht_csv,
    write_ht_manifest,
)
from src.scripts.output_utils import get_artifact_output_path, set_overwrite_outputs

HOP_LEVELS: tuple[int, ...] = (1, 2, 3, 4, 5)
BINARY_RESPONSES: tuple[tuple[str, str], ...] = (
    ("h1_pass_15m", "S1 MIN pass (h1_pass_15m)"),
    ("h2_pass_ge5", "S2 pass (h2_pass_ge5)"),
    ("s3_pass", "S3 windowed pass (s3_pass)"),
)
CONTINUOUS_RESPONSES: tuple[tuple[str, str], ...] = (
    ("log_avg_hold", "log1p(avg_hold_time_prop)"),
    ("total_tx_count", "total_tx_count"),
)


def _p(value: float) -> str:
    return "< 1e-300" if float(value) == 0.0 else f"= {float(value):.3e}"


def _hop_summary_binary(frame: pd.DataFrame, col: str) -> pd.DataFrame:
    rows = []
    for hop in HOP_LEVELS:
        sub = frame[(frame["min_hop_level"] == hop) & frame[col].notna()]
        n = len(sub)
        k = int((sub[col] >= 1.0).sum())
        lo, hi = wilson_ci(k, n) if n else (np.nan, np.nan)
        rows.append({"hop": hop, "n": n, "pass": k, "rate": (k / n if n else np.nan), "ci_low": lo, "ci_high": hi})
    return pd.DataFrame(rows)


def _hop_summary_continuous(frame: pd.DataFrame, col: str) -> pd.DataFrame:
    rows = []
    for hop in HOP_LEVELS:
        vals = pd.to_numeric(frame.loc[frame["min_hop_level"] == hop, col], errors="coerce").dropna().to_numpy(dtype=float)
        rows.append(
            {
                "hop": hop,
                "n": int(vals.size),
                "median": float(np.median(vals)) if vals.size else np.nan,
                "p25": float(np.percentile(vals, 25)) if vals.size else np.nan,
                "p75": float(np.percentile(vals, 75)) if vals.size else np.nan,
            }
        )
    return pd.DataFrame(rows)


def _binary_trend(frame: pd.DataFrame, col: str, *, n_boot: int, seed: int) -> dict[str, float]:
    sub = frame[frame[col].notna() & frame["min_hop_level"].notna()].copy()
    sub["y"] = (pd.to_numeric(sub[col], errors="coerce") >= 1.0).astype(float)
    clusters = sorted(sub["primary_seed_address"].dropna().unique())
    if not clusters:
        return {"z": np.nan, "p_value": np.nan, "p_boot": np.nan, "n": 0}
    # per-cluster per-hop counts/successes, so bootstrap is O(clusters * hops)
    hop_index = {h: i for i, h in enumerate(HOP_LEVELS)}
    c_index = {c: i for i, c in enumerate(clusters)}
    n_mat = np.zeros((len(clusters), len(HOP_LEVELS)))
    r_mat = np.zeros((len(clusters), len(HOP_LEVELS)))
    for (seed_id, hop), group in sub.groupby(["primary_seed_address", "min_hop_level"], sort=False):
        if seed_id not in c_index or int(hop) not in hop_index:
            continue
        i, j = c_index[seed_id], hop_index[int(hop)]
        n_mat[i, j] = float(len(group))
        r_mat[i, j] = float(group["y"].sum())
    x = np.array(HOP_LEVELS, dtype=float)
    obs = cochran_armitage_trend(x, r_mat.sum(axis=0), n_mat.sum(axis=0))
    rng = np.random.default_rng(seed)
    z_boot = np.empty(n_boot, dtype=float)
    for b in range(n_boot):
        idx = rng.integers(0, len(clusters), size=len(clusters))
        res = cochran_armitage_trend(x, r_mat[idx].sum(axis=0), n_mat[idx].sum(axis=0))
        z_boot[b] = res["z"]
    z_obs = float(obs["z"])
    z_boot = z_boot[np.isfinite(z_boot)]
    if z_boot.size == 0 or not np.isfinite(z_obs):
        p_boot = np.nan
    else:
        centered = z_boot - np.mean(z_boot)
        p_boot = float((np.sum(np.abs(centered) >= abs(z_obs)) + 1.0) / (z_boot.size + 1.0))
    return {"z": z_obs, "p_value": float(obs["p_value"]), "p_boot": p_boot, "n": len(sub)}


def _continuous_trend(frame: pd.DataFrame, col: str, *, n_boot: int, seed: int) -> dict[str, float]:
    sub = frame[frame[col].notna() & frame["min_hop_level"].notna()].copy()
    sub["y"] = pd.to_numeric(sub[col], errors="coerce")
    sub = sub[np.isfinite(sub["y"].to_numpy(dtype=float))].reset_index(drop=True)
    if sub.empty:
        return {"rho": np.nan, "p_value": np.nan, "p_boot": np.nan, "n": 0}
    x = sub["min_hop_level"].to_numpy(dtype=float)
    y = sub["y"].to_numpy(dtype=float)
    obs = spearman_trend(x, y)
    groups = [np.asarray(idx, dtype=int) for idx in sub.groupby("primary_seed_address", sort=False).indices.values()]
    if not groups:
        return {"rho": float(obs["rho"]), "p_value": float(obs["p_value"]), "p_boot": np.nan, "n": len(sub)}
    rng = np.random.default_rng(seed)
    boots = np.full(n_boot, np.nan, dtype=float)
    for b in range(n_boot):
        pick = rng.integers(0, len(groups), size=len(groups))
        idx = np.concatenate([groups[i] for i in pick])
        res = spearman_trend(x[idx], y[idx])
        boots[b] = res["rho"]
    boots = boots[np.isfinite(boots)]
    rho_obs = float(obs["rho"])
    p_boot = np.nan
    if boots.size and np.isfinite(rho_obs):
        centered = boots - np.mean(boots)
        p_boot = float((np.sum(np.abs(centered) >= abs(rho_obs)) + 1.0) / (boots.size + 1.0))
    return {"rho": rho_obs, "p_value": float(obs["p_value"]), "p_boot": p_boot, "n": len(sub)}


def run_h5_pipeline(
    *,
    snapshot: TransformedSnapshot | None = None,
    artifact_path: Path | None = None,
    out_dir: Path | None = None,
    seed: int = 42,
    n_boot: int = 500,
    gradient_per_hop: int = H5_GRADIENT_SAMPLE_PER_HOP,
    h3_per_hop: int = H5_H3_SAMPLE_PER_HOP,
    verbose: bool = True,
) -> dict[str, Any]:
    """Score distribution + ordered gradient; writes CSVs, verdict, and manifest."""
    snapshot = snapshot if snapshot is not None else load_transformed_snapshot()
    out_dir = out_dir if out_dir is not None else resolve_ht_output_dir("h5", stage="before_resampling")
    out_dir.mkdir(parents=True, exist_ok=True)

    frames = load_h5_frames(
        snapshot,
        artifact_path=artifact_path,
        seed=seed,
        gradient_per_hop=gradient_per_hop,
        h3_per_hop=h3_per_hop,
        verbose=verbose,
    )
    score_dist = frames["score_distribution"]
    frame = frames["gradient"]
    score_csv = write_ht_csv(out_dir, "score_distribution", score_dist)

    grad_rows: list[dict[str, Any]] = []
    trend_rows: list[dict[str, Any]] = []
    for col, label in BINARY_RESPONSES:
        summary = _hop_summary_binary(frame, col)
        for r in summary.to_dict(orient="records"):
            grad_rows.append({"response": label, "kind": "binary", **r})
        tr = _binary_trend(frame, col, n_boot=n_boot, seed=seed)
        trend_rows.append({"response": label, "kind": "binary_cochran_armitage", **tr})
    for col, label in CONTINUOUS_RESPONSES:
        summary = _hop_summary_continuous(frame, col)
        for r in summary.to_dict(orient="records"):
            grad_rows.append({"response": label, "kind": "continuous", "pass": np.nan, "rate": np.nan,
                              "ci_low": np.nan, "ci_high": np.nan, **r})
        tr = _continuous_trend(frame, col, n_boot=n_boot, seed=seed)
        trend_rows.append({"response": label, "kind": "continuous_spearman", **tr})

    grad_df = pd.DataFrame(grad_rows)
    trend_df = pd.DataFrame(trend_rows)
    grad_csv = write_ht_csv(out_dir, "gradient", grad_df)
    trend_csv = write_ht_csv(out_dir, "gradient_trend", trend_df)

    def _sign_text(stat: float) -> str:
        if not np.isfinite(stat) or stat == 0:
            return "no monotone trend"
        return "increases with distance" if stat > 0 else "decreases with distance"

    trend_md = "\n".join(
        f"- `{r['response']}` ({r['kind']}): "
        + (
            f"z = `{r['z']:+.3f}`, p {_p(r['p_value'])}, cluster-bootstrap p {_p(r['p_boot'])} "
            if r["kind"].startswith("binary")
            else f"Spearman ρ = `{r['rho']:+.3f}`, p {_p(r['p_value'])}, cluster-bootstrap p {_p(r['p_boot'])} "
        )
        + f"({_sign_text(r.get('rho', r.get('z', float('nan'))))}; n={int(r['n']):,})"
        for r in trend_rows
    )

    verdict = "descriptive"
    verdict_md = f"""# H5 Verdict — Seed Proximity (`S5: 2^(1-d)`, d=1..4; 0 if d>4)
<!-- Created: 2026-12-13 | Edit count: 1 -->

- **Snapshot:** `{snapshot.snapshot_id}` (`wallet_features` + `clean_wallet_hops` + local hold-time artifact).
- **Score:** normalized `2^(1-d)` (from `10·2^(1-d)`); hop-0 seeds = 1.0; licit/unlabeled **unscored by construction**.
- **Coverage:** only `suspicious` hop 1–5 is scored; there is **no licit proximity score**, so no illicit-vs-licit score contrast is defined.
- **Gradient sample:** `{len(frame):,}` suspicious wallets (`{gradient_per_hop:,}/hop`), seed-clustered by `primary_seed_address`; H3 windowed response on `{int(frame['h3_sampled'].sum()):,}` candidates.
- **Caveat:** S1/H2/H3 are not validated risk labels; this gradient tests **ordering coherence**, not ground truth.
- **Ordered trends (hop 1 → 5):**
{trend_md}
- **Rule status:** **`{verdict}`** — proximity is a scoring rule, not a two-arm discriminator on this snapshot. Phase B adds the transaction-graph specificity audit and the seed-holdout proximity test against licit.
"""
    verdict_path = get_artifact_output_path(out_dir, "verdict", "md")
    verdict_path.write_text(verdict_md, encoding="utf-8")

    artifacts = [
        {"file": score_csv.name, "step": 4},
        {"file": grad_csv.name, "step": 5},
        {"file": trend_csv.name, "step": 7},
        {"file": verdict_path.name, "step": 8},
    ]
    manifest_path = write_ht_manifest(
        "h5",
        out_dir,
        snapshot_id=snapshot.snapshot_id,
        artifacts=artifacts,
        extra={"status": verdict, "test_seed": seed, "n_boot": n_boot, "artifact": frames["artifact"]},
    )
    if verbose:
        print(f"[ht.h5] status={verdict} rows={len(frame):,} manifest={manifest_path}")
    return {
        "status": verdict,
        "score_distribution": score_dist,
        "gradient": grad_df,
        "trend": trend_df,
        "manifest_path": str(manifest_path),
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Frozen transformed snapshot directory (default: latest).")
    parser.add_argument("--artifact-path", type=Path, default=None, help="Hold-time wallet artifact (.parquet); default: newest local.")
    parser.add_argument("--output-dir", type=Path, default=None, help="Output directory (default: before_resampling/h5).")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic sample and bootstrap seed.")
    parser.add_argument("--n-boot", type=int, default=500, help="Seed-cluster bootstrap resamples for the gradient.")
    parser.add_argument("--gradient-per-hop", type=int, default=H5_GRADIENT_SAMPLE_PER_HOP, help="Suspicious wallets sampled per hop level.")
    parser.add_argument("--h3-per-hop", type=int, default=H5_H3_SAMPLE_PER_HOP, help="H3 windowed-response candidates sampled per hop level.")
    parser.add_argument("--graph", action="store_true", help="Also run the transaction-graph specificity + seed-holdout audit (Phase B).")
    parser.add_argument("--licit-sample", type=int, default=100_000, help="Licit wallets sampled for the graph audit.")
    parser.add_argument("--max-depth", type=int, default=4, help="BFS depth cap for the graph audit.")
    parser.add_argument("--no-dust", action="store_true", help="Exclude 1-SUN dust/4444 edges from the graph audit.")
    parser.add_argument("--overwrite", action="store_true", help="Mark prior output rows/artifacts overwritten instead of appending duplicates.")
    parser.add_argument("--quiet", action="store_true", help="Suppress progress output.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.overwrite:
        set_overwrite_outputs(True)
    snapshot = load_transformed_snapshot(args.snapshot_dir)
    if not args.quiet:
        print(
            f"[ht.h5] Options: snapshot={snapshot.snapshot_id} seed={args.seed} n_boot={args.n_boot} "
            f"gradient_per_hop={args.gradient_per_hop} h3_per_hop={args.h3_per_hop} overwrite={args.overwrite}"
        )
    run_h5_pipeline(
        snapshot=snapshot,
        artifact_path=args.artifact_path,
        out_dir=args.output_dir,
        seed=args.seed,
        n_boot=args.n_boot,
        gradient_per_hop=args.gradient_per_hop,
        h3_per_hop=args.h3_per_hop,
        verbose=not args.quiet,
    )
    if args.graph:
        from src.scripts.hypothesis_testing.h5.graph import run_h5_graph_pipeline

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
