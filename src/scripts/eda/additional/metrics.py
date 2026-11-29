"""Full-frame DuckDB metrics for threshold sweeps, artifact sensitivities, activity stratification, and n-flow."""
from __future__ import annotations

import pandas as pd

from src.scripts.config import COHORT_ORDER
from src.scripts.eda._shared.snapshot_io import TransformedSnapshot, query_full_frame

SWEEP_GRIDS: dict[str, tuple[float, ...]] = {
    "h2_lifetime_days": (1.0, 3.0, 7.0, 14.0, 30.0, 90.0, 180.0),
    "h2_burst_ratio_usdt": (0.25, 0.40, 0.50, 0.60, 0.75, 0.90),
    "h4_jaccard_index": (0.05, 0.10, 0.25, 0.50, 0.75, 0.90),
    "h6_cv_delta_t_all": (0.10, 0.15, 0.25, 0.50, 1.00, 2.00),
}


def compute_threshold_sweeps(snapshot: TransformedSnapshot) -> pd.DataFrame:
    """Compute exact full-frame pass rates across candidate S2/S4/S6 thresholds by cohort."""
    snapshot.validate_columns(
        "wallet_features",
        [
            "wallet_class",
            "tx_lifetime_days",
            "burst_ratio_usdt",
            "elig_h2_ge5",
            "jaccard_index",
            "elig_h4",
            "cv_delta_t_all",
            "elig_h6_all",
        ],
    )
    queries: list[str] = []
    for cutoff in SWEEP_GRIDS["h2_lifetime_days"]:
        queries.append(
            f"""
            SELECT 'h2_lifetime_days' AS sweep_name, {cutoff}::DOUBLE AS threshold, wallet_class,
                   COUNT(*) FILTER (WHERE elig_h2_ge5 = TRUE)::BIGINT AS n_eligible,
                   COUNT(*) FILTER (WHERE elig_h2_ge5 = TRUE AND tx_lifetime_days <= {cutoff} AND burst_ratio_usdt >= 0.75)::BIGINT AS n_pass
            FROM wallet_features GROUP BY wallet_class
            """
        )
    for cutoff in SWEEP_GRIDS["h2_burst_ratio_usdt"]:
        queries.append(
            f"""
            SELECT 'h2_burst_ratio_usdt' AS sweep_name, {cutoff}::DOUBLE AS threshold, wallet_class,
                   COUNT(*) FILTER (WHERE elig_h2_ge5 = TRUE)::BIGINT AS n_eligible,
                   COUNT(*) FILTER (WHERE elig_h2_ge5 = TRUE AND burst_ratio_usdt >= {cutoff})::BIGINT AS n_pass
            FROM wallet_features GROUP BY wallet_class
            """
        )
    for cutoff in SWEEP_GRIDS["h4_jaccard_index"]:
        queries.append(
            f"""
            SELECT 'h4_jaccard_index' AS sweep_name, {cutoff}::DOUBLE AS threshold, wallet_class,
                   COUNT(*) FILTER (WHERE elig_h4 = TRUE)::BIGINT AS n_eligible,
                   COUNT(*) FILTER (WHERE elig_h4 = TRUE AND jaccard_index >= {cutoff})::BIGINT AS n_pass
            FROM wallet_features GROUP BY wallet_class
            """
        )
    for cutoff in SWEEP_GRIDS["h6_cv_delta_t_all"]:
        queries.append(
            f"""
            SELECT 'h6_cv_delta_t_all' AS sweep_name, {cutoff}::DOUBLE AS threshold, wallet_class,
                   COUNT(*) FILTER (WHERE elig_h6_all = TRUE)::BIGINT AS n_eligible,
                   COUNT(*) FILTER (WHERE elig_h6_all = TRUE AND cv_delta_t_all < {cutoff})::BIGINT AS n_pass
            FROM wallet_features GROUP BY wallet_class
            """
        )
    sweeps = query_full_frame(snapshot, "\nUNION ALL\n".join(queries))
    cohort_rank = {name: idx for idx, name in enumerate(COHORT_ORDER)}
    sweeps["pass_rate"] = sweeps["n_pass"] / sweeps["n_eligible"].clip(lower=1)
    sweeps["_rank"] = sweeps["wallet_class"].map(lambda val: cohort_rank.get(str(val), 99))
    return sweeps.sort_values(["sweep_name", "_rank", "threshold"]).drop(columns=["_rank"]).reset_index(drop=True)


def compute_trx_and_h4_dust_sensitivities(snapshot: TransformedSnapshot) -> pd.DataFrame:
    """Compare baseline vs excl_4444/no-dust TRX metrics and baseline vs no-dust H4 Jaccard."""
    snapshot.validate_columns(
        "wallet_features",
        [
            "wallet_address",
            "wallet_class",
            "trx_volume",
            "trx_volume_excl_4444",
            "trx_tx_count",
            "trx_tx_count_excl_4444",
            "trx_tx_count_nodust",
            "elig_h4",
            "jaccard_index",
            "h4_pass",
        ],
    )
    snapshot.validate_columns(
        "clean_transactions",
        ["from_address", "to_address", "token_symbol", "is_valid_for_features", "is_1sun_dust"],
    )

    trx_sql = """
        SELECT
            'trx_sensitivity' AS section,
            wallet_class,
            COUNT(*)::BIGINT AS n_cohort,
            COUNT(trx_volume)::BIGINT AS n_trx_baseline,
            COUNT(trx_volume_excl_4444)::BIGINT AS n_trx_excl_4444,
            COUNT(*) FILTER (WHERE trx_tx_count_nodust > 0)::BIGINT AS n_trx_nodust,
            QUANTILE_CONT(trx_volume, 0.50)::DOUBLE AS median_trx_vol_baseline,
            QUANTILE_CONT(trx_volume_excl_4444, 0.50)::DOUBLE AS median_trx_vol_excl_4444,
            AVG(trx_tx_count)::DOUBLE AS mean_trx_tx_baseline,
            AVG(trx_tx_count_nodust)::DOUBLE AS mean_trx_tx_nodust
        FROM wallet_features
        GROUP BY wallet_class
    """
    trx_df = query_full_frame(snapshot, trx_sql)

    # Compute H4 Jaccard excluding 1-SUN TRX dust directly from clean_transactions in DuckDB.
    h4_nodust_sql = """
        WITH trx_funders AS (
            SELECT DISTINCT to_address AS wallet_address, from_address AS counterparty
            FROM clean_transactions
            WHERE is_valid_for_features = TRUE
              AND token_symbol = 'TRX'
              AND is_1sun_dust = FALSE
              AND from_address IS NOT NULL
              AND to_address IS NOT NULL
              AND from_address <> to_address
        ),
        usdt_recipients AS (
            SELECT DISTINCT from_address AS wallet_address, to_address AS counterparty
            FROM clean_transactions
            WHERE is_valid_for_features = TRUE
              AND token_symbol = 'USDT'
              AND from_address IS NOT NULL
              AND to_address IS NOT NULL
              AND from_address <> to_address
        ),
        funder_cnt AS (
            SELECT wallet_address, COUNT(*)::BIGINT AS n_funders FROM trx_funders GROUP BY wallet_address
        ),
        recip_cnt AS (
            SELECT wallet_address, COUNT(*)::BIGINT AS n_recips FROM usdt_recipients GROUP BY wallet_address
        ),
        inter_cnt AS (
            SELECT f.wallet_address, COUNT(*)::BIGINT AS n_inter
            FROM trx_funders f
            INNER JOIN usdt_recipients u
              ON f.wallet_address = u.wallet_address AND f.counterparty = u.counterparty
            GROUP BY f.wallet_address
        ),
        nodust_jaccard AS (
            SELECT
                fc.wallet_address,
                COALESCE(ic.n_inter, 0)::DOUBLE / (fc.n_funders + rc.n_recips - COALESCE(ic.n_inter, 0))::DOUBLE AS jaccard_nodust
            FROM funder_cnt fc
            INNER JOIN recip_cnt rc ON fc.wallet_address = rc.wallet_address
            LEFT JOIN inter_cnt ic ON fc.wallet_address = ic.wallet_address
        )
        SELECT
            'h4_dust_sensitivity' AS section,
            wf.wallet_class,
            COUNT(*) FILTER (WHERE wf.elig_h4 = TRUE)::BIGINT AS n_elig_baseline,
            COUNT(*) FILTER (WHERE wf.elig_h4 = TRUE AND wf.jaccard_index > 0)::BIGINT AS n_pos_baseline,
            COUNT(*) FILTER (WHERE wf.elig_h4 = TRUE AND wf.h4_pass = 1)::BIGINT AS n_pass_baseline,
            COUNT(nj.jaccard_nodust)::BIGINT AS n_elig_nodust,
            COUNT(*) FILTER (WHERE nj.jaccard_nodust > 0)::BIGINT AS n_pos_nodust,
            COUNT(*) FILTER (WHERE nj.jaccard_nodust >= 0.50)::BIGINT AS n_pass_nodust
        FROM wallet_features wf
        LEFT JOIN nodust_jaccard nj ON wf.wallet_address = nj.wallet_address
        GROUP BY wf.wallet_class
    """
    h4_df = query_full_frame(snapshot, h4_nodust_sql)
    h4_df["pos_rate_baseline"] = h4_df["n_pos_baseline"] / h4_df["n_elig_baseline"].clip(lower=1)
    h4_df["pos_rate_nodust"] = h4_df["n_pos_nodust"] / h4_df["n_elig_nodust"].clip(lower=1)
    h4_df["pass_rate_baseline"] = h4_df["n_pass_baseline"] / h4_df["n_elig_baseline"].clip(lower=1)
    h4_df["pass_rate_nodust"] = h4_df["n_pass_nodust"] / h4_df["n_elig_nodust"].clip(lower=1)

    combined = pd.concat([trx_df, h4_df], ignore_index=True)
    cohort_rank = {name: idx for idx, name in enumerate(COHORT_ORDER)}
    combined["_rank"] = combined["wallet_class"].map(lambda val: cohort_rank.get(str(val), 99))
    return combined.sort_values(["section", "_rank"]).drop(columns=["_rank"]).reset_index(drop=True)


def compute_activity_band_stratification(snapshot: TransformedSnapshot) -> pd.DataFrame:
    """Compare H2/H6 medians across cohorts within matched total-tx activity bands."""
    snapshot.validate_columns(
        "wallet_features",
        ["wallet_class", "total_tx_count", "log1p_tx_lifetime_days", "burst_ratio_usdt", "log1p_cv_delta_t_all"],
    )
    sql = """
        WITH banded AS (
            SELECT
                wallet_class,
                CASE
                    WHEN total_tx_count <= 1 THEN '01_tx_0_1'
                    WHEN total_tx_count BETWEEN 2 AND 4 THEN '02_tx_2_4'
                    WHEN total_tx_count BETWEEN 5 AND 19 THEN '03_tx_5_19'
                    WHEN total_tx_count BETWEEN 20 AND 99 THEN '04_tx_20_99'
                    ELSE '05_tx_100_plus'
                END AS activity_band,
                log1p_tx_lifetime_days,
                burst_ratio_usdt,
                log1p_cv_delta_t_all
            FROM wallet_features
        )
        SELECT
            activity_band,
            wallet_class,
            COUNT(*)::BIGINT AS n_wallets,
            COUNT(log1p_tx_lifetime_days)::BIGINT AS n_lifetime,
            QUANTILE_CONT(log1p_tx_lifetime_days, 0.50)::DOUBLE AS median_log1p_lifetime,
            QUANTILE_CONT(burst_ratio_usdt, 0.50)::DOUBLE AS median_burst_ratio,
            COUNT(log1p_cv_delta_t_all)::BIGINT AS n_cv_all,
            QUANTILE_CONT(log1p_cv_delta_t_all, 0.50)::DOUBLE AS median_log1p_cv_all
        FROM banded
        GROUP BY activity_band, wallet_class
        ORDER BY activity_band, wallet_class
    """
    frame = query_full_frame(snapshot, sql)
    cohort_rank = {name: idx for idx, name in enumerate(COHORT_ORDER)}
    frame["_rank"] = frame["wallet_class"].map(lambda val: cohort_rank.get(str(val), 99))
    return frame.sort_values(["activity_band", "_rank"]).drop(columns=["_rank"]).reset_index(drop=True)


def compute_unified_phase1_nflow(snapshot: TransformedSnapshot) -> pd.DataFrame:
    """Reconcile exact Phase-1 n-flow denominators across wallet_features.parquet."""
    snapshot.validate_columns(
        "wallet_features",
        [
            "wallet_class",
            "tx_lifetime_days",
            "elig_h2_ge5",
            "elig_h2_any",
            "elig_h4",
            "elig_h6_all",
            "elig_h6_out",
        ],
    )
    sql = """
        WITH base AS (
            SELECT wallet_class, COUNT(*)::BIGINT AS n_universe FROM wallet_features GROUP BY wallet_class
        ),
        gates AS (
            SELECT '01_universe' AS gate_id, 'shared' AS hypothesis, wallet_class, COUNT(*)::BIGINT AS n_eligible FROM wallet_features GROUP BY wallet_class
            UNION ALL
            SELECT '02_h2_lifetime_ge2tx', 'H2', wallet_class, COUNT(*) FILTER (WHERE tx_lifetime_days IS NOT NULL)::BIGINT FROM wallet_features GROUP BY wallet_class
            UNION ALL
            SELECT '03_h2_burst_ge5_usdt', 'H2', wallet_class, COUNT(*) FILTER (WHERE elig_h2_ge5 = TRUE)::BIGINT FROM wallet_features GROUP BY wallet_class
            UNION ALL
            SELECT '04_h2_burst_any_usdt', 'H2', wallet_class, COUNT(*) FILTER (WHERE elig_h2_any = TRUE)::BIGINT FROM wallet_features GROUP BY wallet_class
            UNION ALL
            SELECT '05_h4_both_sets_nonempty', 'H4', wallet_class, COUNT(*) FILTER (WHERE elig_h4 = TRUE)::BIGINT FROM wallet_features GROUP BY wallet_class
            UNION ALL
            SELECT '06_h6_cv_all_ge5tx', 'H6', wallet_class, COUNT(*) FILTER (WHERE elig_h6_all = TRUE)::BIGINT FROM wallet_features GROUP BY wallet_class
            UNION ALL
            SELECT '07_h6_cv_out_ge5tx', 'H6', wallet_class, COUNT(*) FILTER (WHERE elig_h6_out = TRUE)::BIGINT FROM wallet_features GROUP BY wallet_class
        )
        SELECT
            g.gate_id,
            g.hypothesis,
            g.wallet_class,
            b.n_universe,
            g.n_eligible,
            (b.n_universe - g.n_eligible)::BIGINT AS n_dropped,
            g.n_eligible::DOUBLE / GREATEST(b.n_universe, 1) AS retained_share
        FROM gates g
        INNER JOIN base b ON g.wallet_class = b.wallet_class
    """
    nflow = query_full_frame(snapshot, sql)
    cohort_rank = {name: idx for idx, name in enumerate(COHORT_ORDER)}
    nflow["_rank"] = nflow["wallet_class"].map(lambda val: cohort_rank.get(str(val), 99))
    return nflow.sort_values(["gate_id", "_rank"]).drop(columns=["_rank"]).reset_index(drop=True)
