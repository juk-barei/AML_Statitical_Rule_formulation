"""Post-matching balance diagnostics, Love plot, and before/after contrast table.

Produces three artifacts in ``outputs/hypothesis_testing/after_resampling/shared/``:
1. ``balance.csv`` — per-stratum and overall covariate balance (``before_population``,
   ``before_capped``, ``after_matched``) using ATT-convention SMD and variance ratios.
2. ``balance_love.png`` — Love plot of ``|SMD|`` with ``0.05`` and ``0.10`` thresholds.
3. ``before_after_contrast.csv`` — thin join of ``before_resampling`` vs.
   ``after_resampling`` effect sizes labeled with ``estimand="ATT (unweighted matched sample)"``.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import duckdb
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.scripts.eda._shared.snapshot_io import TransformedSnapshot
from src.scripts.hypothesis_testing.resampling.strata import (
    all_stratum_keys,
    sql_activity_band_case,
)

BALANCE_CSV = "balance.csv"
LOVE_PLOT_PNG = "balance_love.png"
BEFORE_AFTER_CSV = "before_after_contrast.csv"

COVARIATES: tuple[str, ...] = (
    "log1p_total_tx_count",
    "log1p_usdt_tx_count",
    "era_days_since_epoch",
)


def _att_smd(mean_t: float, mean_c: float, sd_t: float) -> float:
    """ATT standardized mean difference: (mean_treated - mean_control) / sd_treated."""
    if not (math.isfinite(mean_t) and math.isfinite(mean_c) and math.isfinite(sd_t)):
        return float("nan")
    if sd_t == 0.0:
        return 0.0 if mean_t == mean_c else float("nan")
    return (mean_t - mean_c) / sd_t


def _var_ratio(sd_t: float, sd_c: float) -> float:
    if not (math.isfinite(sd_t) and math.isfinite(sd_c)) or sd_c == 0.0:
        return float("nan")
    return (sd_t ** 2) / (sd_c ** 2)


def _query_balance_stats(
    snapshot: TransformedSnapshot,
    matched_parquet: Path,
    *,
    seed: int = 42,
    capped_licit_n: int = 20_000,
    min_tx_count: int = 0,
) -> pd.DataFrame:
    """Compute per-stratum and overall balance stats via DuckDB."""
    con = duckdb.connect()
    try:
        con.execute("SET preserve_insertion_order = false")
        wf = snapshot.table_path("wallet_features").as_posix().replace("'", "''")
        mc = matched_parquet.as_posix().replace("'", "''")
        band_sql = sql_activity_band_case("total_tx_count")

        has_tx = "clean_transactions" in snapshot.table_paths
        if has_tx:
            tx = snapshot.table_path("clean_transactions").as_posix().replace("'", "''")
            con.execute(
                f"""
                CREATE TEMP TABLE _target_wallets AS
                SELECT DISTINCT wallet_address
                FROM read_parquet('{wf}')
                WHERE wallet_class IN ('illicit', 'licit')
                  AND total_tx_count >= {int(min_tx_count)}
                """
            )
            con.execute(
                f"""
                CREATE TEMP TABLE wallet_era AS
                WITH tx_base AS (
                    SELECT from_address, to_address, EPOCH(block_timestamp) AS ts_epoch
                    FROM read_parquet('{tx}')
                    WHERE is_valid_for_features
                )
                SELECT address AS wallet_address, MIN(ts_epoch) / 86400.0 AS era_days_since_epoch
                FROM (
                    SELECT t.from_address AS address, t.ts_epoch
                    FROM tx_base t
                    INNER JOIN _target_wallets tw ON t.from_address = tw.wallet_address
                    UNION ALL
                    SELECT t.to_address AS address, t.ts_epoch
                    FROM tx_base t
                    INNER JOIN _target_wallets tw ON t.to_address = tw.wallet_address
                )
                GROUP BY address
                """
            )
        else:
            con.execute(
                "CREATE TEMP TABLE wallet_era (wallet_address VARCHAR, era_days_since_epoch DOUBLE)"
            )

        con.execute(
            f"""
            CREATE TEMP TABLE base_pop AS
            SELECT
                w.wallet_address,
                w.wallet_class,
                ({band_sql}) || '__usdt_' || CASE WHEN w.usdt_tx_count > 0 THEN 'true' ELSE 'false' END AS stratum_key,
                LN(1.0 + w.total_tx_count) AS log1p_total_tx_count,
                LN(1.0 + w.usdt_tx_count) AS log1p_usdt_tx_count,
                e.era_days_since_epoch
            FROM read_parquet('{wf}') w
            LEFT JOIN wallet_era e USING (wallet_address)
            WHERE w.wallet_class IN ('illicit', 'licit')
              AND w.total_tx_count >= {int(min_tx_count)}
            """
        )

        con.execute(
            f"""
            CREATE TEMP TABLE capped_licit AS
            SELECT *
            FROM base_pop
            WHERE wallet_class = 'licit'
            ORDER BY md5(wallet_address || ':' || {int(seed)}), wallet_address
            LIMIT {int(capped_licit_n)}
            """
        )

        con.execute(
            f"""
            CREATE TEMP TABLE after_matched AS
            SELECT
                m.wallet_address,
                m.wallet_class,
                m.stratum_key,
                b.log1p_total_tx_count,
                b.log1p_usdt_tx_count,
                b.era_days_since_epoch
            FROM read_parquet('{mc}') m
            JOIN base_pop b USING (wallet_address)
            WHERE m.wallet_class IN ('illicit', 'licit')
            """
        )

        def _agg(table: str, cls: str, group_overall: bool) -> pd.DataFrame:
            grp = "'overall' AS stratum_key" if group_overall else "stratum_key"
            gb = "" if group_overall else "GROUP BY stratum_key"
            return con.execute(
                f"""
                SELECT
                    {grp},
                    COUNT(*)::BIGINT AS n,
                    AVG(log1p_total_tx_count) AS mean_tx,
                    STDDEV_SAMP(log1p_total_tx_count) AS sd_tx,
                    AVG(log1p_usdt_tx_count) AS mean_usdt,
                    STDDEV_SAMP(log1p_usdt_tx_count) AS sd_usdt,
                    AVG(era_days_since_epoch) AS mean_era,
                    STDDEV_SAMP(era_days_since_epoch) AS sd_era
                FROM {table}
                WHERE wallet_class = '{cls}'
                {gb}
                """
            ).df()

        il_s = _agg("base_pop", "illicit", False).set_index("stratum_key")
        il_o = _agg("base_pop", "illicit", True).set_index("stratum_key")
        il = pd.concat([il_s, il_o])

        pop_s = _agg("base_pop", "licit", False).set_index("stratum_key")
        pop_o = _agg("base_pop", "licit", True).set_index("stratum_key")
        pop = pd.concat([pop_s, pop_o])

        cap_s = _agg("capped_licit", "licit", False).set_index("stratum_key")
        cap_o = _agg("capped_licit", "licit", True).set_index("stratum_key")
        cap = pd.concat([cap_s, cap_o])

        aft_s = _agg("after_matched", "licit", False).set_index("stratum_key")
        aft_o = _agg("after_matched", "licit", True).set_index("stratum_key")
        aft = pd.concat([aft_s, aft_o])

        rows: list[dict[str, Any]] = []
        for key in [*all_stratum_keys(), "overall"]:
            if key not in il.index:
                continue
            r_il = il.loc[key]
            row: dict[str, Any] = {
                "stratum_key": key,
                "n_illicit": int(r_il["n"]),
                "n_licit_before_pop": int(pop.loc[key, "n"]) if key in pop.index else 0,
                "n_licit_before_capped": int(cap.loc[key, "n"]) if key in cap.index else 0,
                "n_licit_after": int(aft.loc[key, "n"]) if key in aft.index else 0,
            }
            for suffix, mean_col, sd_col in (
                ("log1p_total_tx_count", "mean_tx", "sd_tx"),
                ("log1p_usdt_tx_count", "mean_usdt", "sd_usdt"),
                ("era_days_since_epoch", "mean_era", "sd_era"),
            ):
                mt, st = float(r_il[mean_col]), float(r_il[sd_col])
                for arm_name, df_arm in (
                    ("before_pop", pop),
                    ("before_capped", cap),
                    ("after", aft),
                ):
                    if key in df_arm.index:
                        mc_val = float(df_arm.loc[key, mean_col])
                        sc_val = float(df_arm.loc[key, sd_col])
                    else:
                        mc_val, sc_val = float("nan"), float("nan")
                    row[f"smd_{suffix}_{arm_name}"] = _att_smd(mt, mc_val, st)
                    row[f"var_ratio_{suffix}_{arm_name}"] = _var_ratio(st, sc_val)
            rows.append(row)
        return pd.DataFrame(rows)
    finally:
        con.close()


def write_love_plot(balance_df: pd.DataFrame, out_path: Path) -> Path:
    """Render an absolute-SMD Love plot from the ``overall`` row of ``balance_df``."""
    overall_rows = balance_df.loc[balance_df["stratum_key"] == "overall"]
    if overall_rows.empty:
        raise ValueError("balance_df must contain a row with stratum_key == 'overall' to plot balance Love plot.")
    overall = overall_rows.iloc[0]
    y = np.arange(len(COVARIATES))
    fig, ax = plt.subplots(figsize=(8, 4.2), dpi=150)

    for arm, label, marker in (
        ("before_pop", "Before (population)", "o"),
        ("before_capped", "Before (capped 20k)", "s"),
        ("after", "After (2D CEM matched, ATT)", "D"),
    ):
        vals = [abs(float(overall[f"smd_{cov}_{arm}"])) for cov in COVARIATES]
        ax.scatter(vals, y, label=label, marker=marker, s=64)

    ax.axvline(0.10, color="crimson", linestyle="--", linewidth=1.0, label="|SMD| = 0.10")
    ax.axvline(0.05, color="darkorange", linestyle=":", linewidth=1.0, label="|SMD| = 0.05")
    ax.set_yticks(y)
    ax.set_yticklabels(COVARIATES)
    ax.set_xlabel("|Standardized Mean Difference| (ATT: treated SD)")
    ax.set_title("Covariate Balance Before vs. After 2D CEM Matching")
    ax.legend(loc="lower right", frameon=True, fontsize=8)
    ax.grid(axis="x", alpha=0.25)
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path)
    plt.close(fig)
    return out_path


def _resolve_tabular_csv(directory: Path, stem: str) -> Path | None:
    from src.scripts.output_utils import get_tabular_output_path

    user_path = get_tabular_output_path(directory, stem)
    if user_path.exists():
        return user_path
    matches = sorted(directory.glob(f"*_{stem}.csv"))
    if matches:
        return matches[-1]
    legacy = directory / f"{stem}.csv"
    return legacy if legacy.exists() else None


def _before_dirs_for_hyp(ht_root: Path, hyp: str, before_mode: str | None) -> list[tuple[str, Path]]:
    """Return ``(before_mode, dir_path)`` candidates for ``before_resampling``."""
    base = ht_root / "before_resampling"
    if before_mode is not None:
        return [(before_mode, base / before_mode / hyp)]
    candidates: list[tuple[str, Path]] = []
    for mode_name in ("full", "capped"):
        cand = base / mode_name / hyp
        if cand.exists():
            candidates.append((mode_name, cand))
    if not candidates and (base / hyp).exists():
        candidates.append(("default", base / hyp))
    return candidates


def _contrast_join_keys(dfb: pd.DataFrame, dfa: pd.DataFrame) -> str | list[str]:
    """Select the semantic row key (never timestamp/username metadata)."""
    if "metric" in dfb.columns and "metric" in dfa.columns:
        return "metric"
    if "contrast" in dfb.columns and "contrast" in dfa.columns:
        if "response" in dfb.columns and "response" in dfa.columns:
            return ["contrast", "response"]
        return "contrast"
    meta_cols = {"timestamp", "username", "overwritten"}
    non_meta = [c for c in dfb.columns if c not in meta_cols and c in dfa.columns]
    return non_meta[0] if non_meta else dfb.columns[0]


def build_before_after_contrast(
    ht_root: Path,
    *,
    before_mode: str | None = None,
) -> pd.DataFrame:
    """Join ``before_resampling/{full,capped}/<h>`` vs. ``after_resampling/<h>`` ``effects*.csv``."""
    rows: list[dict[str, Any]] = []
    for hyp in ("h2", "h4", "h6"):
        aft_dir = ht_root / "after_resampling" / hyp
        before_dirs = _before_dirs_for_hyp(ht_root, hyp, before_mode)
        for mode_label, bef_dir in before_dirs:
            for fname in ("effects.csv", "effects_conditional_positive.csv"):
                stem = Path(fname).stem
                bp = _resolve_tabular_csv(bef_dir, stem)
                ap = _resolve_tabular_csv(aft_dir, stem)
                if bp is None or ap is None:
                    continue
                dfb, dfa = pd.read_csv(bp), pd.read_csv(ap)
                if "overwritten" in dfb.columns:
                    dfb = dfb[dfb["overwritten"].astype(str).str.lower() != "true"]
                if "overwritten" in dfa.columns:
                    dfa = dfa[dfa["overwritten"].astype(str).str.lower() != "true"]
                if dfb.empty or dfa.empty:
                    continue
                join_keys = _contrast_join_keys(dfb, dfa)
                key_list = [join_keys] if isinstance(join_keys, str) else list(join_keys)
                if "timestamp" in dfb.columns:
                    dfb = dfb.sort_values("timestamp").drop_duplicates(subset=key_list, keep="last")
                if "timestamp" in dfa.columns:
                    dfa = dfa.sort_values("timestamp").drop_duplicates(subset=key_list, keep="last")
                merged = dfb.merge(dfa, on=join_keys, suffixes=("_before", "_after"))
                primary_key = join_keys[0] if isinstance(join_keys, list) else join_keys
                for _, r in merged.iterrows():
                    resp = r.get("response", "")
                    metric_label = f"{r[primary_key]} ({resp})" if resp else str(r[primary_key])
                    rows.append(
                        {
                            "hypothesis": hyp.upper(),
                            "before_mode": mode_label,
                            "source_file": fname,
                            "metric": metric_label,
                            "cliffs_delta_before": r.get("cliffs_delta_before", np.nan),
                            "cliffs_delta_after": r.get("cliffs_delta_after", np.nan),
                            "omega2_before": r.get("omega_squared_before", r.get("omega2_before", np.nan)),
                            "omega2_after": r.get("omega_squared_after", r.get("omega2_after", np.nan)),
                            "estimand_after": "ATT (unweighted matched sample)",
                        }
                    )
    return pd.DataFrame(rows)


def write_balance_diagnostics(
    snapshot: TransformedSnapshot,
    matched_parquet: Path,
    out_dir: Path,
    *,
    seed: int = 42,
    ht_root: Path | None = None,
    min_tx_count: int = 0,
) -> dict[str, Path]:
    """Generate ``balance.csv``, ``balance_love.png``, and ``before_after_contrast.csv``."""
    from src.scripts.hypothesis_testing.shared.proportions import write_ht_csv
    from src.scripts.output_utils import get_artifact_output_path

    out_dir.mkdir(parents=True, exist_ok=True)
    bal_df = _query_balance_stats(snapshot, matched_parquet, seed=seed, min_tx_count=min_tx_count)
    bal_path = write_ht_csv(out_dir, "balance", bal_df)

    love_path = write_love_plot(bal_df, get_artifact_output_path(out_dir, "balance_love", "png"))

    root = ht_root or out_dir.parent.parent
    contrast_df = build_before_after_contrast(root)
    contrast_path = write_ht_csv(out_dir, "before_after_contrast", contrast_df)

    return {
        "balance": bal_path,
        "love_plot": love_path,
        "before_after_contrast": contrast_path,
    }
