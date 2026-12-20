"""End-to-end Steps 4–8 hypothesis testing for H3 (Spraying & Funneling).

S3: fan-out (``out-degree > 7``) **or** fan-in (``in-degree >= 7``) in one
1.5 h window with amount ``CV < 0.05``. The windowed response is computed from
``clean_transactions`` for sampled wallets by ``data.load_h3_window_frame``; the
full-frame lifetime degrees/CV from ``wallet_features`` are reported as context.
"""
from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.scripts.eda._shared.snapshot_io import (
    TransformedSnapshot,
    load_transformed_snapshot,
    query_full_frame,
)
from src.scripts.eda._shared.style import (
    COHORT_COLORS,
    INK_PRIMARY,
    apply_theme,
    stamp_figure,
)
from src.scripts.hypothesis_testing.h3.data import load_h3_window_frame
from src.scripts.hypothesis_testing.shared import (
    Sampler,
    capped_sampler,
    cliffs_delta,
    resolve_sampler_output_dir,
    seed_cluster_bootstrap_diff,
    two_proportion_contrast,
    write_ht_csv,
    write_ht_manifest,
)
from src.scripts.hypothesis_testing.shared.cli import (
    add_sampler_args,
    sampler_from_args,
)
from src.scripts.output_utils import get_artifact_output_path, set_overwrite_outputs

ARMS_2: tuple[str, ...] = ("illicit", "licit")
RULE_CLASSES: tuple[str, ...] = ("illicit", "suspicious", "licit")
PROP_LABELS: tuple[tuple[str, str], ...] = (
    ("s3_pass", "s3_pass_windowed_any"),
    ("s3_pass_out", "s3_pass_fanout_gt7"),
    ("s3_pass_in", "s3_pass_fanin_ge7"),
)


def _oneway_icc(n: np.ndarray, mean: np.ndarray, var: np.ndarray) -> float:
    """Unbalanced one-way random-effects ICC from per-cluster summaries."""
    n = n.astype(float)
    k = int(n.size)
    total = float(n.sum())
    if k < 2 or total <= k:
        return float("nan")
    grand = float(np.sum(n * mean) / total)
    ss_between = float(np.sum(n * (mean - grand) ** 2))
    ss_within = float(np.sum((n - 1.0) * np.nan_to_num(var, nan=0.0)))
    ms_between = ss_between / (k - 1)
    ms_within = ss_within / (total - k)
    n0 = (total - float(np.sum(n**2)) / total) / (k - 1)
    denom = ms_between + (n0 - 1.0) * ms_within
    if denom <= 0 or ms_within <= 0:
        return float("nan")
    return (ms_between - ms_within) / denom


def _seed_icc_from_frame(frame: pd.DataFrame, value_col: str = "out_max_degree") -> dict[str, float]:
    """ICC of a windowed descriptor across suspicious seed clusters."""
    sub = frame[
        (frame["wallet_class"] == "suspicious")
        & frame["primary_seed_address"].notna()
        & pd.to_numeric(frame[value_col], errors="coerce").notna()
    ][["primary_seed_address", value_col]].copy()
    if sub.empty:
        return {"n_seeds": 0, "n_wallets": 0, "icc_oneway": float("nan"), "cluster_n_max": 0}
    agg = sub.groupby("primary_seed_address")[value_col].agg(["count", "mean", "var", "max"]).reset_index(drop=True)
    n = agg["count"].to_numpy(dtype=float)
    return {
        "n_seeds": len(agg),
        "n_wallets": int(n.sum()),
        "icc_oneway": _oneway_icc(n, agg["mean"].to_numpy(dtype=float), agg["var"].to_numpy(dtype=float)),
        "cluster_n_max": int(agg["count"].max()),
    }


def _full_frame_context(snapshot: TransformedSnapshot) -> pd.DataFrame:
    """Lifetime (naive) H3 counts for context; not the windowed response."""
    return query_full_frame(
        snapshot,
        """
        SELECT
            wallet_class,
            COUNT(*) FILTER (WHERE out_degree_usdt >= 8 OR in_degree_usdt >= 7)::BIGINT AS n_candidate,
            COUNT(*) FILTER (WHERE out_degree_usdt >= 8 AND amount_cv_usdt < 0.05)::BIGINT AS n_lifetime_out_smurf,
            COUNT(*) FILTER (WHERE in_degree_usdt >= 7 AND amount_cv_usdt < 0.05)::BIGINT AS n_lifetime_in_smurf
        FROM wallet_features
        GROUP BY wallet_class
        """,
    ).set_index("wallet_class")


def _nflow(frame: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for arm in RULE_CLASSES:
        sub = frame[frame["wallet_class"] == arm]
        n = len(sub)
        rows.append(
            {
                "wallet_class": arm,
                "n_candidate": n,
                "n_out_events_gt0": int((sub["out_events"] > 0).sum()),
                "n_in_events_gt0": int((sub["in_events"] > 0).sum()),
                "n_pass_out": int(sub["s3_pass_out"].sum()),
                "n_pass_in": int(sub["s3_pass_in"].sum()),
                "n_pass_any": int(sub["s3_pass"].sum()),
                "pass_rate_any": (float(sub["s3_pass"].mean()) if n else float("nan")),
                "median_out_max_degree": float(sub["out_max_degree"].median()) if n else float("nan"),
                "median_in_max_degree": float(sub["in_max_degree"].median()) if n else float("nan"),
            }
        )
    return pd.DataFrame(rows)


def _proportion_rows(frame: pd.DataFrame, scope: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    il = frame[frame["wallet_class"] == "illicit"]
    li = frame[frame["wallet_class"] == "licit"]
    for col, rule_name in PROP_LABELS:
        rows.append(
            two_proportion_contrast(
                int(il[col].sum()), len(il),
                int(li[col].sum()), len(li),
                rule_name=rule_name, scope=scope,
            )
        )
    return rows


def _plot_contrast(prop_df: pd.DataFrame, out_dir: Path, sampler_name: str, snapshot: TransformedSnapshot) -> Path:
    apply_theme()
    rows = prop_df[prop_df["scope"] != "suspicious_descriptive"].reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(9.6, 4.8))
    x = np.arange(len(rows))
    width = 0.34
    il = rows["rate_a"].to_numpy() * 100.0
    li = rows["rate_b"].to_numpy() * 100.0
    ax.bar(x - width / 2, il, width=width * 0.92, color=COHORT_COLORS["illicit"], label="illicit")
    ax.bar(x + width / 2, li, width=width * 0.92, color=COHORT_COLORS["licit"], label="licit")
    for xi, row in zip(x, rows.to_dict(orient="records"), strict=True):
        ax.text(xi, max(row["ci_a_high"], row["ci_b_high"]) * 100.0 + 0.15,
                f"RD={row['risk_diff_a_minus_b']*100:+.2f}pp", ha="center", va="bottom", fontsize=8.0, color=INK_PRIMARY)
    ax.set_xticks(x)
    ax.set_xticklabels([r["rule_name"].replace("s3_", "") for r in rows.to_dict(orient="records")], fontsize=9.0)
    ax.set_ylabel("Share of candidate wallets (%)")
    ax.set_title("H3 Windowed S3 Pass Rates (illicit vs licit)", loc="left")
    ax.legend(loc="upper right", fontsize=8.5)
    ax.grid(axis="x", visible=False)
    stamp_figure(
        fig,
        title="H3 Verdict: Spraying & Funneling",
        subtitle="Same-window degree + amount CV; USDT valid transactions.",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"Sampler: {sampler_name} | candidate = out_degree>=8 or in_degree>=7",
        is_partial=snapshot.is_partial,
        top=0.82,
        bottom=0.16,
    )
    png = get_artifact_output_path(out_dir, "h3_window_pass_contrast", "png")
    fig.savefig(png, dpi=170, bbox_inches="tight")
    plt.close(fig)
    return png


def run_h3_pipeline(
    *,
    snapshot: TransformedSnapshot | None = None,
    sampler: Sampler | None = None,
    out_dir: Path | None = None,
    seed: int = 42,
    n_boot: int = 1_000,
    verbose: bool = True,
) -> dict[str, Any]:
    """Execute Steps 4–8 for H3 and write artifacts + verdict into ``out_dir``."""
    snapshot = snapshot if snapshot is not None else load_transformed_snapshot()
    sampler = sampler if sampler is not None else capped_sampler(seed=seed)
    out_dir = out_dir if out_dir is not None else resolve_sampler_output_dir("h3", sampler)
    out_dir.mkdir(parents=True, exist_ok=True)

    context = _full_frame_context(snapshot)
    context_csv = write_ht_csv(out_dir, "full_frame_context", context.reset_index())

    frame = load_h3_window_frame(snapshot, sampler=sampler, verbose=verbose)
    scope = "matched" if sampler.output_stage == "after_resampling" else f"sample:{sampler.name}"

    nflow_csv = write_ht_csv(out_dir, "nflow", _nflow(frame))

    dep = _seed_icc_from_frame(frame)
    dep_csv = write_ht_csv(out_dir, "seed_dependence", pd.DataFrame([dep]))

    prop_rows = _proportion_rows(frame, scope)
    susp = frame[frame["wallet_class"] == "suspicious"][["primary_seed_address", "out_max_degree"]].rename(
        columns={"primary_seed_address": "primary_seed_address", "out_max_degree": "value"}
    )
    boot_susp = seed_cluster_bootstrap_diff(
        frame.loc[frame["wallet_class"] == "illicit", "out_max_degree"].to_numpy(dtype=float),
        susp,
        value_col="value",
        n_boot=n_boot,
        seed=seed,
    )
    il_deg = frame.loc[frame["wallet_class"] == "illicit", "out_max_degree"].to_numpy(dtype=float)
    li_deg = frame.loc[frame["wallet_class"] == "licit", "out_max_degree"].to_numpy(dtype=float)
    cd = cliffs_delta(il_deg, li_deg, n_boot=n_boot, seed=seed)
    effects_df = pd.DataFrame(
        [
            {
                "contrast": "illicit_vs_licit_out_max_degree",
                "response": "max_window_out_degree",
                "cliffs_delta": cd["cliffs_delta"],
                "cliffs_ci_low": cd["ci_low"],
                "cliffs_ci_high": cd["ci_high"],
                "cliffs_magnitude": cd["magnitude"],
                "boot_mean_diff": boot_susp["mean_diff"],
                "boot_ci_low": boot_susp["ci_low"],
                "boot_ci_high": boot_susp["ci_high"],
                "boot_p": boot_susp["p_boot_two_sided"],
            }
        ]
    )
    effects_csv = write_ht_csv(out_dir, "effects", effects_df)

    prop_df = pd.DataFrame(prop_rows)
    prop_csv = write_ht_csv(out_dir, "proportions", prop_df)
    png = _plot_contrast(prop_df, out_dir, sampler.name, snapshot) if not prop_df.empty else None

    combined = prop_rows[0]
    out_row = prop_rows[1]
    in_row = prop_rows[2]
    support = (combined["risk_diff_a_minus_b"] > 0) and (combined["p_value_fisher"] < 0.05)
    verdict = "support" if support else "contradict"
    if combined["risk_diff_a_minus_b"] > 0:
        direction = (
            "illicit wallet candidates pass the **windowed** S3 gate more often than licit, "
            "in the direction the rule predicts"
        )
    else:
        direction = (
            "illicit wallet candidates do **not** pass the windowed S3 gate more often than licit "
            "(opposite the spraying/funneling premise)"
        )
    context_note = ""
    if not context.empty:
        try:
            context_note = (
                f" Lifetime context (`wallet_features`, not windowed): candidate "
                f"illicit `{int(context.loc['illicit', 'n_candidate']):,}`, licit `{int(context.loc['licit', 'n_candidate']):,}`; "
                f"lifetime smurfers illicit `{int(context.loc['illicit', 'n_lifetime_out_smurf']):,}` / licit "
                f"`{int(context.loc['licit', 'n_lifetime_out_smurf']):,}` (fan-out)."
            )
        except KeyError:
            context_note = ""
    verdict_md = f"""# H3 Verdict — Spraying & Funneling (`S3: (out>7 OR in>=7) AND CV<0.05 in 1.5h`)
<!-- Created: 2026-12-13 | Edit count: 1 -->

- **Snapshot:** `{snapshot.snapshot_id}` (`wallet_features` + `clean_transactions`; USDT valid only).
- **Scope:** `{scope}`; candidate wallets = `out_degree_usdt >= 8 OR in_degree_usdt >= 7`.
- **Window:** `[t, t + 5400s)` anchored at each event; degree and CV are evaluated **in the same window**.
- **Sample:** `{len(frame):,}` candidate wallets ({', '.join(f"{c}: {int((frame['wallet_class']==c).sum()):,}" for c in RULE_CLASSES)}).{context_note}
- **Binary S3 contrasts (illicit vs licit):**
  - `s3_pass` (any): illicit `{combined['pass_a']:,}/{combined['n_a']:,} ({combined['rate_a']*100:.2f}%)` vs licit `{combined['pass_b']:,}/{combined['n_b']:,} ({combined['rate_b']*100:.2f}%)`, RD = `{combined['risk_diff_a_minus_b']*100:+.2f}pp` (95% CI `[{combined['rd_ci_low']*100:+.2f}, {combined['rd_ci_high']*100:+.2f}]`), Fisher `p {_p(combined['p_value_fisher'])}`.
  - `s3_pass_out` (fan-out `>7`): illicit `{out_row['rate_a']*100:.2f}%` vs licit `{out_row['rate_b']*100:.2f}%`, RD = `{out_row['risk_diff_a_minus_b']*100:+.2f}pp`.
  - `s3_pass_in` (fan-in `>=7`): illicit `{in_row['rate_a']*100:.2f}%` vs licit `{in_row['rate_b']*100:.2f}%`, RD = `{in_row['risk_diff_a_minus_b']*100:+.2f}pp`.
- **Windowed degree effect size:** Cliff's `δ = {cd['cliffs_delta']:+.3f}` (95% CI `[{cd['ci_low']:+.3f}, {cd['ci_high']:+.3f}]`, `{cd['magnitude']}`).
- **Seed-cluster dependence (`suspicious`, `out_max_degree`):** `n_seeds = {dep['n_seeds']:,}`, `ICC = {dep['icc_oneway']:.4f}`, `max_cluster = {dep['cluster_n_max']:,}`; bootstrap illicit − suspicious = `{boot_susp['mean_diff']:+.3f}` (95% CI `[{boot_susp['ci_low']:+.3f}, {boot_susp['ci_high']:+.3f}]`, `p = {boot_susp['p_boot_two_sided']:.4f}`).
- **Rule Verdict:** **`{verdict}`** — {direction}. Windowed smurfing is rare; report the exact rates and do not overstate a weak separation.
"""
    verdict_path = get_artifact_output_path(out_dir, "verdict", "md")
    verdict_path.write_text(verdict_md, encoding="utf-8")

    artifacts = [
        {"file": context_csv.name, "step": 4},
        {"file": dep_csv.name, "step": 4},
        {"file": nflow_csv.name, "step": 4},
        {"file": prop_csv.name, "step": 5},
        {"file": effects_csv.name, "step": 7},
        {"file": verdict_path.name, "step": 8},
    ]
    if png is not None:
        artifacts.append({"file": png.name, "step": 7})
    manifest_path = write_ht_manifest(
        "h3",
        out_dir,
        snapshot_id=snapshot.snapshot_id,
        artifacts=artifacts,
        extra={"verdict": verdict, "test_seed": seed, **sampler.manifest_fields()},
    )
    if verbose:
        print(
            f"[ht.h3] verdict={verdict} pass_il={combined['rate_a']*100:.2f}% "
            f"pass_li={combined['rate_b']*100:.2f}% RD={combined['risk_diff_a_minus_b']*100:+.2f}pp "
            f"manifest={manifest_path}"
        )
    return {
        "verdict": verdict,
        "nflow": frame,
        "proportions": prop_df,
        "effects": effects_df,
        "manifest_path": str(manifest_path),
    }


def _p(value: float) -> str:
    return "< 1e-300" if float(value) == 0.0 else f"= {float(value):.3e}"


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Frozen transformed snapshot directory (default: latest).")
    parser.add_argument("--output-dir", type=Path, default=None, help="Replaces outputs/hypothesis_testing/<stage>.")
    parser.add_argument("--n-boot", type=int, default=1_000, help="Bootstrap resamples for Cliff's delta and the seed-cluster bootstrap.")
    parser.add_argument("--overwrite", action="store_true", help="Mark prior output rows/artifacts overwritten instead of appending duplicates.")
    add_sampler_args(parser)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.overwrite:
        set_overwrite_outputs(True)
    snapshot = load_transformed_snapshot(args.snapshot_dir)
    sampler = sampler_from_args(args)
    if not getattr(args, "quiet", False):
        print(f"[ht.h3] Options: snapshot={snapshot.snapshot_id} sampler={args.sampler} seed={args.seed} n_boot={args.n_boot} overwrite={args.overwrite}")
    run_h3_pipeline(
        snapshot=snapshot,
        sampler=sampler,
        out_dir=args.output_dir,
        seed=args.seed,
        n_boot=args.n_boot,
        verbose=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
