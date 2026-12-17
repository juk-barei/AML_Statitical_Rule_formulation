"""Full-frame DuckDB metrics for threshold sweeps, artifact sensitivities, activity stratification, and n-flow."""
from __future__ import annotations

import math

import pandas as pd

from src.scripts.config import COHORT_ORDER, RULE_THRESHOLDS
from src.scripts.eda._shared.snapshot_io import (
    TransformedSnapshot,
    open_snapshot_duckdb,
    query_full_frame,
)


def _query_mode_frame(snapshot: TransformedSnapshot, sql: str, *, mode: str) -> pd.DataFrame:
    if mode != "full":
        return query_full_frame(snapshot, sql)
    conn = open_snapshot_duckdb(snapshot)
    try:
        return conn.execute(sql).fetch_df()
    finally:
        conn.close()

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
                   COUNT(*) FILTER (WHERE elig_h2_ge5 = TRUE AND tx_lifetime_days <= 7.0 AND burst_ratio_usdt >= {cutoff})::BIGINT AS n_pass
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


def compute_h2_simpson_paradox_metrics(snapshot: TransformedSnapshot) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute H2 activity-stratified lifetime/burst metrics and volume-lifetime scatter sample.

    Directly addresses Critic Insight 1: Simpson's Paradox for H2.
    Unstratified licit median lifetime (15.91d) is artificially dragged down by 83.2% 0/1-tx
    wallets, whereas within matched activity bands, illicit wallets live significantly shorter.
    """
    snapshot.validate_columns(
        "wallet_features",
        [
            "wallet_address",
            "wallet_class",
            "total_tx_count",
            "tx_lifetime_days",
            "log1p_tx_lifetime_days",
            "burst_ratio_usdt",
            "log1p_total_tx_count",
        ],
    )
    strat_sql = """
        SELECT
            wallet_class,
            CASE
                WHEN total_tx_count <= 1 THEN '01_tx_0_1'
                WHEN total_tx_count BETWEEN 2 AND 4 THEN '02_tx_2_4'
                WHEN total_tx_count BETWEEN 5 AND 19 THEN '03_tx_5_19'
                WHEN total_tx_count BETWEEN 20 AND 99 THEN '04_tx_20_99'
                ELSE '05_tx_100_plus'
            END AS activity_band,
            COUNT(*)::BIGINT AS n_wallets,
            QUANTILE_CONT(tx_lifetime_days, 0.50)::DOUBLE AS median_lifetime_days,
            QUANTILE_CONT(log1p_tx_lifetime_days, 0.25)::DOUBLE AS q25_log1p_lifetime,
            QUANTILE_CONT(log1p_tx_lifetime_days, 0.50)::DOUBLE AS median_log1p_lifetime,
            QUANTILE_CONT(log1p_tx_lifetime_days, 0.75)::DOUBLE AS q75_log1p_lifetime,
            QUANTILE_CONT(burst_ratio_usdt, 0.50)::DOUBLE AS median_burst_ratio
        FROM wallet_features
        GROUP BY wallet_class, activity_band
        ORDER BY activity_band, wallet_class
    """
    strat_df = query_full_frame(snapshot, strat_sql)
    cohort_rank = {name: idx for idx, name in enumerate(COHORT_ORDER)}
    strat_df["_rank"] = strat_df["wallet_class"].map(lambda val: cohort_rank.get(str(val), 99))
    strat_df = strat_df.sort_values(["activity_band", "_rank"]).drop(columns=["_rank"]).reset_index(drop=True)

    scatter_sql = """
        SELECT
            wallet_class,
            log1p_total_tx_count,
            log1p_tx_lifetime_days
        FROM wallet_features
        WHERE log1p_tx_lifetime_days IS NOT NULL
          AND wallet_class IN ('illicit', 'licit', 'suspicious')
        QUALIFY ROW_NUMBER() OVER (PARTITION BY wallet_class ORDER BY md5(wallet_address || ':42')) <= 10000
    """
    scatter_df = query_full_frame(snapshot, scatter_sql)
    return strat_df, scatter_df


def compute_h6_sessionization_metrics(
    snapshot: TransformedSnapshot,
    *,
    sample_wallets_per_cohort: int = 1500,
    mode: str = "capped",
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Compute H6 inter-arrival gap bimodal distribution, session break sensitivity curve, and session CV scatter.

    Directly addresses Critic Insight 2: Sessionization in H6.
    Full-history lifetime aggregation treats multi-week operational pauses as single deltas,
    inflating illicit CV to 3.551. Session-level segmentation reveals true intra-campaign automation.
    """
    snapshot.validate_columns(
        "wallet_features",
        ["wallet_address", "wallet_class", "cv_delta_t_all", "log1p_cv_delta_t_all", "total_tx_count"],
    )
    snapshot.validate_columns(
        "clean_transactions",
        ["from_address", "to_address", "block_timestamp", "tx_hash", "is_valid_for_features"],
    )

    gap_sql = """
        WITH all_events AS (
            SELECT tx.from_address AS wallet_address, wf.wallet_class, tx.block_timestamp, tx.tx_hash
            FROM clean_transactions tx
            JOIN wallet_features wf ON tx.from_address = wf.wallet_address
            WHERE tx.is_valid_for_features = TRUE
              AND wf.wallet_class IN ('illicit', 'licit')
            UNION ALL
            SELECT tx.to_address AS wallet_address, wf.wallet_class, tx.block_timestamp, tx.tx_hash
            FROM clean_transactions tx
            JOIN wallet_features wf ON tx.to_address = wf.wallet_address
            WHERE tx.is_valid_for_features = TRUE
              AND wf.wallet_class IN ('illicit', 'licit')
        ),
        raw_gaps AS (
            SELECT
                wallet_class,
                epoch(block_timestamp) - epoch(LAG(block_timestamp) OVER (PARTITION BY wallet_address ORDER BY block_timestamp ASC, tx_hash ASC)) AS delta_t
            FROM all_events
        ),
        filtered_gaps AS (
            SELECT wallet_class, delta_t, log10(GREATEST(delta_t, 1.0)) AS log10_delta_t
            FROM raw_gaps
            WHERE delta_t IS NOT NULL AND delta_t > 0
        ),
        binned AS (
            SELECT
                wallet_class,
                round(log10_delta_t, 1) as log10_bin,
                count(*)::BIGINT as count
            FROM filtered_gaps
            GROUP BY wallet_class, log10_bin
        )
        SELECT
            wallet_class,
            log10_bin,
            count,
            count::DOUBLE / sum(count) over (partition by wallet_class) * 100.0 as pct_gaps
        FROM binned
        ORDER BY wallet_class, log10_bin
    """
    gap_df = query_full_frame(snapshot, gap_sql)

    sample_filter = (
        ""
        if mode == "full"
        else f"QUALIFY wallet_class = 'illicit' OR ROW_NUMBER() OVER (PARTITION BY wallet_class ORDER BY md5(wallet_address || ':42')) <= {sample_wallets_per_cohort}"
    )

    from src.scripts.eda._shared.snapshot_io import open_snapshot_duckdb

    # Materialize ordered_tx ONCE and evaluate each tau sequentially so DuckDB never replicates 6x in memory
    con = open_snapshot_duckdb(snapshot)
    try:
        con.execute(
            f"""
            CREATE TEMP TABLE _h6_ordered_tx AS
            WITH sample_w AS (
                SELECT wallet_address, wallet_class, cv_delta_t_all
                FROM wallet_features
                WHERE wallet_class IN ('illicit', 'licit')
                  AND total_tx_count >= 5
                {sample_filter}
            ),
            all_events AS (
                SELECT tx.from_address AS wallet_address, w.wallet_class, w.cv_delta_t_all AS lifetime_cv, tx.block_timestamp, tx.tx_hash
                FROM clean_transactions tx
                JOIN sample_w w ON tx.from_address = w.wallet_address
                WHERE tx.is_valid_for_features = TRUE
                UNION ALL
                SELECT tx.to_address AS wallet_address, w.wallet_class, w.cv_delta_t_all AS lifetime_cv, tx.block_timestamp, tx.tx_hash
                FROM clean_transactions tx
                JOIN sample_w w ON tx.to_address = w.wallet_address
                WHERE tx.is_valid_for_features = TRUE
            ),
            ordered AS (
                SELECT
                    wallet_address,
                    wallet_class,
                    lifetime_cv,
                    epoch(block_timestamp) AS ts,
                    tx_hash,
                    epoch(block_timestamp) - epoch(LAG(block_timestamp) OVER (PARTITION BY wallet_address ORDER BY block_timestamp ASC, tx_hash ASC)) AS delta_t
                FROM all_events
            )
            SELECT wallet_address, wallet_class, lifetime_cv, ts, tx_hash, delta_t
            FROM ordered
            WHERE delta_t IS NOT NULL AND delta_t > 0
            """
        )
        sens_frames: list[pd.DataFrame] = []
        for tau_sec, tau_label in (
            (1800, "30m"),
            (3600, "1h"),
            (7200, "2h"),
            (14400, "4h"),
            (28800, "8h"),
            (86400, "24h"),
        ):
            sens_frames.append(
                con.execute(
                    f"""
                    WITH sessions AS (
                        SELECT
                            wallet_address, wallet_class, delta_t,
                            SUM(CASE WHEN delta_t > {tau_sec} THEN 1 ELSE 0 END) OVER (PARTITION BY wallet_address ORDER BY ts ASC, tx_hash ASC) AS session_id
                        FROM _h6_ordered_tx
                    ),
                    session_stats AS (
                        SELECT
                            wallet_address, wallet_class, session_id,
                            STDDEV(delta_t) / NULLIF(AVG(delta_t), 0) AS session_cv
                        FROM sessions
                        GROUP BY wallet_address, wallet_class, session_id
                        HAVING COUNT(*) >= 3 AND STDDEV(delta_t) IS NOT NULL
                    )
                    SELECT
                        {tau_sec} AS tau_sec,
                        '{tau_label}' AS tau_label,
                        wallet_class,
                        COUNT(*)::BIGINT AS n_sessions,
                        QUANTILE_CONT(session_cv, 0.50)::DOUBLE AS median_session_cv,
                        ROUND((COUNT(*) FILTER (WHERE session_cv < 0.15)::DOUBLE / GREATEST(COUNT(*), 1) * 100.0), 2) AS robotic_share_pct
                    FROM session_stats
                    GROUP BY wallet_class
                    ORDER BY wallet_class
                    """
                ).fetch_df()
            )
        sens_df = pd.concat(sens_frames, ignore_index=True) if sens_frames else pd.DataFrame()
        scatter_df = con.execute(
            """
            WITH sessions AS (
                SELECT
                    wallet_address, wallet_class, lifetime_cv, delta_t,
                    SUM(CASE WHEN delta_t > 3600 THEN 1 ELSE 0 END) OVER (PARTITION BY wallet_address ORDER BY ts ASC, tx_hash ASC) AS session_id
                FROM _h6_ordered_tx
                WHERE lifetime_cv IS NOT NULL
            ),
            session_cvs AS (
                SELECT
                    wallet_address, wallet_class, lifetime_cv, session_id,
                    STDDEV(delta_t) / NULLIF(AVG(delta_t), 0) AS session_cv
                FROM sessions
                GROUP BY wallet_address, wallet_class, lifetime_cv, session_id
                HAVING COUNT(*) >= 3 AND STDDEV(delta_t) IS NOT NULL
            )
            SELECT
                wallet_address,
                wallet_class,
                lifetime_cv,
                AVG(session_cv)::DOUBLE AS mean_session_cv
            FROM session_cvs
            GROUP BY wallet_address, wallet_class, lifetime_cv
            """
        ).fetch_df()
    finally:
        con.close()
    return gap_df, sens_df, scatter_df


def compute_h3_rolling_window_metrics(
    snapshot: TransformedSnapshot,
    *,
    sample_wallets_per_cohort: int = 1500,
    mode: str = "capped",
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Compute H3 degree velocity, smurfing motif trigger counts, and real peeling hub event timeline.

    Directly addresses Critic Insight 3: Rolling Windowing in H3.
    Lifetime degree confuses long-lived retail merchants with 90-minute rapid smurfing bursts.
    Rolling window evaluation isolates high-velocity counterparty fan-outs with identical amounts.
    """
    snapshot.validate_columns(
        "wallet_features",
        ["wallet_address", "wallet_class", "out_degree_usdt", "amount_cv_usdt", "elig_h3"],
    )
    snapshot.validate_columns(
        "clean_transactions",
        ["from_address", "to_address", "token_symbol", "amount", "block_timestamp", "is_valid_for_features"],
    )

    deg_filter = (
        ""
        if mode == "full"
        else f"QUALIFY wallet_class = 'illicit' OR ROW_NUMBER() OVER (PARTITION BY wallet_class ORDER BY md5(wallet_address || ':42')) <= {sample_wallets_per_cohort}"
    )
    deg_sql = f"""
        WITH sample_w AS (
            SELECT wallet_address, wallet_class, out_degree_usdt as lifetime_degree, amount_cv_usdt as lifetime_amount_cv
            FROM wallet_features
            WHERE wallet_class IN ('illicit', 'licit')
              AND elig_h3 = TRUE
              AND out_degree_usdt >= 2
            {deg_filter}
        ),
        usdt_tx AS (
            SELECT
                tx.from_address as wallet_address,
                w.wallet_class,
                w.lifetime_degree,
                w.lifetime_amount_cv,
                tx.to_address,
                tx.amount,
                epoch(tx.block_timestamp) as ts
            FROM clean_transactions tx
            JOIN sample_w w ON tx.from_address = w.wallet_address
            WHERE tx.is_valid_for_features = TRUE
              AND tx.token_symbol = 'USDT'
        ),
        windows AS (
            SELECT
                t1.wallet_address,
                t1.wallet_class,
                t1.lifetime_degree,
                t1.lifetime_amount_cv,
                t1.ts as window_start,
                COUNT(DISTINCT t2.to_address) as window_degree,
                COUNT(t2.to_address) as window_tx_count,
                STDDEV(t2.amount) / NULLIF(AVG(t2.amount), 0) as window_amount_cv
            FROM usdt_tx t1
            JOIN usdt_tx t2
              ON t1.wallet_address = t2.wallet_address
             AND t2.ts BETWEEN t1.ts AND t1.ts + 5400
            GROUP BY t1.wallet_address, t1.wallet_class, t1.lifetime_degree, t1.lifetime_amount_cv, t1.ts
        )
        SELECT
            wallet_address,
            wallet_class,
            lifetime_degree,
            lifetime_amount_cv,
            MAX(window_degree)::BIGINT as max_window_degree,
            MIN(window_amount_cv)::DOUBLE as min_window_amount_cv
        FROM windows
        GROUP BY wallet_address, wallet_class, lifetime_degree, lifetime_amount_cv
    """
    deg_df = _query_mode_frame(snapshot, deg_sql, mode=mode)

    motif_sql = """
        SELECT
            wallet_class,
            COUNT(*)::BIGINT as n_wallets,
            COUNT(*) FILTER (WHERE lifetime_degree >= 7 AND lifetime_amount_cv < 0.05)::BIGINT as n_naive_smurf,
            COUNT(*) FILTER (WHERE max_window_degree >= 7 AND min_window_amount_cv < 0.05)::BIGINT as n_window_smurf,
            ROUND(COUNT(*) FILTER (WHERE lifetime_degree >= 7 AND lifetime_amount_cv < 0.05)::DOUBLE / GREATEST(COUNT(*), 1) * 100.0, 2) as pct_naive_smurf,
            ROUND(COUNT(*) FILTER (WHERE max_window_degree >= 7 AND min_window_amount_cv < 0.05)::DOUBLE / GREATEST(COUNT(*), 1) * 100.0, 2) as pct_window_smurf
        FROM deg_df
        GROUP BY wallet_class
    """
    import duckdb

    conn = duckdb.connect(database=":memory:")
    try:
        conn.register("deg_df", deg_df)
        motif_df = conn.execute(motif_sql).df()
    finally:
        conn.close()

    timeline_sql = """
        SELECT
            from_address,
            CASE
                WHEN from_address = 'TQj7KsZtKUajkAL4F9B5ussRgJb45NCQZ5' THEN 'Illicit Peeling Hub (TQj7Ks...)'
                ELSE 'Licit Merchant (TJyAeR...)'
            END AS wallet_label,
            block_timestamp,
            (epoch(block_timestamp) - epoch(MIN(block_timestamp) OVER (PARTITION BY from_address))) / 60.0 AS elapsed_minutes,
            amount,
            to_address
        FROM clean_transactions
        WHERE from_address IN ('TQj7KsZtKUajkAL4F9B5ussRgJb45NCQZ5', 'TJyAeRmWTLNcn3PSZdqib7EYzKy6mfW2vG')
          AND is_valid_for_features = TRUE
          AND token_symbol = 'USDT'
        ORDER BY from_address, block_timestamp
    """
    timeline_df = query_full_frame(snapshot, timeline_sql)
    return deg_df, motif_df, timeline_df


S1_VOLUME_SPECS: tuple[tuple[str, str], ...] = (
    ("in_vol", "usdt_in_volume"),
    ("out_vol", "usdt_out_volume"),
)


def compute_s1_volume_diagnostics(snapshot: TransformedSnapshot) -> dict[str, pd.DataFrame]:
    """Compute full-frame S1 volume composition and positive-value summary per cohort.

    ``wallet_features.usdt_in_volume`` / ``usdt_out_volume`` are NULL when the
    wallet has no valid USDT flow in that direction. The composition frame keeps
    that distinction visible via ``n_null`` / ``n_zero`` / ``n_positive``; the
    positive summary uses only values ``> 0``. The per-wallet volume curve is in
    :func:`compute_s1_volume_rank_curve`.
    """
    snapshot.validate_columns(
        "wallet_features",
        ["wallet_class", "usdt_in_volume", "usdt_out_volume"],
    )

    summary_sql = """
        SELECT
            wallet_class,
            COUNT(*)::BIGINT AS n_wallets,
            COUNT(*) FILTER (WHERE usdt_in_volume IS NULL)::BIGINT AS in_null,
            COUNT(*) FILTER (WHERE usdt_in_volume = 0)::BIGINT AS in_zero,
            COUNT(*) FILTER (WHERE usdt_in_volume > 0)::BIGINT AS in_positive,
            MIN(usdt_in_volume) FILTER (WHERE usdt_in_volume > 0)::DOUBLE AS in_min,
            MAX(usdt_in_volume) FILTER (WHERE usdt_in_volume > 0)::DOUBLE AS in_max,
            AVG(usdt_in_volume) FILTER (WHERE usdt_in_volume > 0)::DOUBLE AS in_mean,
            QUANTILE_CONT(usdt_in_volume, 0.25) FILTER (WHERE usdt_in_volume > 0)::DOUBLE AS in_p25,
            QUANTILE_CONT(usdt_in_volume, 0.50) FILTER (WHERE usdt_in_volume > 0)::DOUBLE AS in_median,
            QUANTILE_CONT(usdt_in_volume, 0.75) FILTER (WHERE usdt_in_volume > 0)::DOUBLE AS in_p75,
            QUANTILE_CONT(usdt_in_volume, 0.90) FILTER (WHERE usdt_in_volume > 0)::DOUBLE AS in_p90,
            QUANTILE_CONT(usdt_in_volume, 0.99) FILTER (WHERE usdt_in_volume > 0)::DOUBLE AS in_p99,
            COUNT(*) FILTER (WHERE usdt_out_volume IS NULL)::BIGINT AS out_null,
            COUNT(*) FILTER (WHERE usdt_out_volume = 0)::BIGINT AS out_zero,
            COUNT(*) FILTER (WHERE usdt_out_volume > 0)::BIGINT AS out_positive,
            MIN(usdt_out_volume) FILTER (WHERE usdt_out_volume > 0)::DOUBLE AS out_min,
            MAX(usdt_out_volume) FILTER (WHERE usdt_out_volume > 0)::DOUBLE AS out_max,
            AVG(usdt_out_volume) FILTER (WHERE usdt_out_volume > 0)::DOUBLE AS out_mean,
            QUANTILE_CONT(usdt_out_volume, 0.25) FILTER (WHERE usdt_out_volume > 0)::DOUBLE AS out_p25,
            QUANTILE_CONT(usdt_out_volume, 0.50) FILTER (WHERE usdt_out_volume > 0)::DOUBLE AS out_median,
            QUANTILE_CONT(usdt_out_volume, 0.75) FILTER (WHERE usdt_out_volume > 0)::DOUBLE AS out_p75,
            QUANTILE_CONT(usdt_out_volume, 0.90) FILTER (WHERE usdt_out_volume > 0)::DOUBLE AS out_p90,
            QUANTILE_CONT(usdt_out_volume, 0.99) FILTER (WHERE usdt_out_volume > 0)::DOUBLE AS out_p99
        FROM wallet_features
        GROUP BY wallet_class
    """
    raw = query_full_frame(snapshot, summary_sql)

    cohort_rank = {name: idx for idx, name in enumerate(COHORT_ORDER)}
    feature_rank = {feature: idx for idx, (feature, _) in enumerate(S1_VOLUME_SPECS)}

    composition_rows: list[dict[str, object]] = []
    summary_rows: list[dict[str, object]] = []
    for row in raw.itertuples(index=False):
        for feature, column in S1_VOLUME_SPECS:
            prefix = "in" if column == "usdt_in_volume" else "out"
            n_wallets = int(row.n_wallets)
            n_null = int(getattr(row, f"{prefix}_null"))
            n_zero = int(getattr(row, f"{prefix}_zero"))
            n_positive = int(getattr(row, f"{prefix}_positive"))
            composition_rows.append(
                {
                    "feature": feature,
                    "wallet_class": str(row.wallet_class),
                    "n_wallets": n_wallets,
                    "n_null": n_null,
                    "n_zero": n_zero,
                    "n_positive": n_positive,
                    "zero_share": (n_null + n_zero) / max(n_wallets, 1),
                    "positive_share": n_positive / max(n_wallets, 1),
                }
            )
            summary_rows.append(
                {
                    "feature": feature,
                    "wallet_class": str(row.wallet_class),
                    "n_wallets": n_wallets,
                    "n_null": n_null,
                    "n_zero": n_zero,
                    "n_positive": n_positive,
                    "zero_share": (n_null + n_zero) / max(n_wallets, 1),
                    "positive_share": n_positive / max(n_wallets, 1),
                    "positive_min": getattr(row, f"{prefix}_min"),
                    "positive_max": getattr(row, f"{prefix}_max"),
                    "positive_mean": getattr(row, f"{prefix}_mean"),
                    "positive_p25": getattr(row, f"{prefix}_p25"),
                    "positive_median": getattr(row, f"{prefix}_median"),
                    "positive_p75": getattr(row, f"{prefix}_p75"),
                    "positive_p90": getattr(row, f"{prefix}_p90"),
                    "positive_p99": getattr(row, f"{prefix}_p99"),
                }
            )

    composition = pd.DataFrame(composition_rows)
    summary = pd.DataFrame(summary_rows)
    composition["_feature_rank"] = composition["feature"].map(feature_rank)
    composition["_cohort_rank"] = composition["wallet_class"].map(cohort_rank)
    composition = (
        composition.sort_values(["_feature_rank", "_cohort_rank"])
        .drop(columns=["_feature_rank", "_cohort_rank"])
        .reset_index(drop=True)
    )
    summary["_feature_rank"] = summary["feature"].map(feature_rank)
    summary["_cohort_rank"] = summary["wallet_class"].map(cohort_rank)
    summary = (
        summary.sort_values(["_feature_rank", "_cohort_rank"])
        .drop(columns=["_feature_rank", "_cohort_rank"])
        .reset_index(drop=True)
    )

    composition["lie_factor_bar"] = 1.0
    summary["lie_factor_bar"] = 1.0

    return {"composition": composition, "summary": summary}


S1_RANK_POINTS: int = 200


def compute_s1_volume_rank_curve(
    snapshot: TransformedSnapshot,
    *,
    n_points: int = S1_RANK_POINTS,
) -> pd.DataFrame:
    """Return a bounded wallet-percentile -> USDT volume curve per cohort.

    Positive wallets only. Percentile ``0`` is the smallest positive volume and
    ``100`` is the largest. Values are quantiles of the per-wallet stored volume;
    the raw USDT volume and its ``log10`` are both returned.
    """
    if n_points < 2:
        raise ValueError("n_points must be >= 2.")

    diagnostics = compute_s1_volume_diagnostics(snapshot)
    summary = diagnostics["summary"]
    percentiles = [i / (n_points - 1) for i in range(n_points)]
    percentile_literals = ", ".join(repr(value) for value in percentiles)

    rows: list[dict[str, object]] = []
    for feature, column in S1_VOLUME_SPECS:
        quantile_sql = f"""
            SELECT
                wallet_class,
                quantile_cont({column}, [{percentile_literals}]) AS quantiles
            FROM wallet_features
            WHERE {column} > 0
            GROUP BY wallet_class
        """
        quantiles = query_full_frame(snapshot, quantile_sql)

        feature_summary = summary[summary["feature"] == feature].set_index("wallet_class")
        for cohort in COHORT_ORDER:
            if cohort not in quantiles["wallet_class"].values:
                continue
            values = quantiles.loc[
                quantiles["wallet_class"] == cohort, "quantiles"
            ].iloc[0]
            volumes = [float(value) for value in values]
            if len(volumes) != len(percentiles):
                raise ValueError(
                    f"Expected {len(percentiles)} quantiles for {feature}/{cohort}, "
                    f"got {len(volumes)}."
                )
            stats = feature_summary.loc[cohort]
            for percentile, volume in zip(percentiles, volumes, strict=True):
                rows.append(
                    {
                        "feature": feature,
                        "wallet_class": cohort,
                        "percentile": float(percentile),
                        "volume": volume,
                        "log10_volume": math.log10(volume),
                        "n_positive": int(stats["n_positive"]),
                        "positive_median": float(stats["positive_median"]),
                        "positive_p90": float(stats["positive_p90"]),
                        "positive_max": float(stats["positive_max"]),
                    }
                )

    curve = pd.DataFrame(rows)
    if curve.empty:
        return curve

    feature_rank = {feature: idx for idx, (feature, _) in enumerate(S1_VOLUME_SPECS)}
    cohort_rank = {name: idx for idx, name in enumerate(COHORT_ORDER)}
    curve["_feature_rank"] = curve["feature"].map(feature_rank)
    curve["_cohort_rank"] = curve["wallet_class"].map(cohort_rank)
    curve = (
        curve.sort_values(["_feature_rank", "_cohort_rank", "percentile"])
        .drop(columns=["_feature_rank", "_cohort_rank"])
        .reset_index(drop=True)
    )
    return curve


S1_RATIO_COLUMN: str = "in_out_vol_ratio_usdt"
S1_RATIO_DISPLAY_LO: float = 0.01
S1_RATIO_DISPLAY_HI: float = 100.0
S1_RATIO_HIST_BINS: int = 28
S1_RATIO_ECDF_POINTS: int = 200


def compute_s1_ratio_diagnostics(snapshot: TransformedSnapshot) -> dict[str, pd.DataFrame]:
    """Describe S1's out/in USDT volume ratio per cohort (``out / in``, both > 0).

    Eligibility is ``in_out_vol_ratio_usdt IS NOT NULL AND > 0`` (the ETL guard is
    "both directions > 0"), so every share/quantile denominator is the eligible
    count for that cohort -- not the whole cohort (which includes both-directions
    -positive failures). The ratio has a large point mass at exactly ``1.0`` (wallets
    that spend what they receive) and a heavy right tail, so the histogram bins and
    ECDF grid are computed in ``log10`` space over a fixed display window and the
    out-of-window shares are reported separately.

    Returns ``summary`` (per cohort), ``histogram`` (per cohort x log bin), and
    ``ecdf`` (per cohort x probability grid).
    """
    snapshot.validate_columns("wallet_features", ["wallet_class", S1_RATIO_COLUMN])
    col = S1_RATIO_COLUMN
    threshold = float(RULE_THRESHOLDS["h1_min_out_in_ratio"])
    lo = S1_RATIO_DISPLAY_LO
    hi = S1_RATIO_DISPLAY_HI
    lo_log = math.log10(lo)
    hi_log = math.log10(hi)
    step = (hi_log - lo_log) / S1_RATIO_HIST_BINS

    summary_sql = f"""
        WITH eligible AS (
            SELECT wallet_class, {col} AS r
            FROM wallet_features
            WHERE {col} IS NOT NULL AND {col} > 0
        )
        SELECT
            wallet_class,
            COUNT(*)::BIGINT AS n_eligible,
            MIN(r)::DOUBLE AS min_val,
            QUANTILE_CONT(r, 0.05)::DOUBLE AS p05,
            QUANTILE_CONT(r, 0.25)::DOUBLE AS p25,
            QUANTILE_CONT(r, 0.50)::DOUBLE AS p50,
            QUANTILE_CONT(r, 0.75)::DOUBLE AS p75,
            QUANTILE_CONT(r, 0.95)::DOUBLE AS p95,
            QUANTILE_CONT(r, 0.99)::DOUBLE AS p99,
            MAX(r)::DOUBLE AS max_val,
            AVG(r)::DOUBLE AS mean,
            AVG(CASE WHEN r >= {threshold} THEN 1.0 ELSE 0.0 END)::DOUBLE AS share_ge_threshold,
            AVG(CASE WHEN r >= 1.0 THEN 1.0 ELSE 0.0 END)::DOUBLE AS share_ge_1,
            AVG(CASE WHEN r = 1.0 THEN 1.0 ELSE 0.0 END)::DOUBLE AS share_eq_1,
            AVG(CASE WHEN r < 0.5 THEN 1.0 ELSE 0.0 END)::DOUBLE AS share_lt_05,
            AVG(CASE WHEN r > 2.0 THEN 1.0 ELSE 0.0 END)::DOUBLE AS share_gt_2,
            AVG(CASE WHEN r < {lo} THEN 1.0 ELSE 0.0 END)::DOUBLE AS share_below_window,
            AVG(CASE WHEN r > {hi} THEN 1.0 ELSE 0.0 END)::DOUBLE AS share_above_window
        FROM eligible
        GROUP BY wallet_class
    """
    summary = query_full_frame(snapshot, summary_sql)

    cohort_rank = {name: idx for idx, name in enumerate(COHORT_ORDER)}
    if not summary.empty:
        summary["_cohort_rank"] = summary["wallet_class"].map(cohort_rank)
        summary = (
            summary.sort_values("_cohort_rank")
            .drop(columns="_cohort_rank")
            .reset_index(drop=True)
        )

    histogram_sql = f"""
        WITH eligible AS (
            SELECT wallet_class, {col} AS r
            FROM wallet_features
            WHERE {col} IS NOT NULL AND {col} > 0
              AND {col} >= {lo} AND {col} <= {hi}
        ),
        binned AS (
            SELECT
                wallet_class,
                LEAST(GREATEST(FLOOR((LOG10(r) - {lo_log}) / {step}), 0), {S1_RATIO_HIST_BINS - 1})::INT AS bin_idx,
                r
            FROM eligible
        )
        SELECT wallet_class, bin_idx, COUNT(*)::BIGINT AS count
        FROM binned
        GROUP BY wallet_class, bin_idx
        ORDER BY wallet_class, bin_idx
    """
    hist_raw = query_full_frame(snapshot, histogram_sql)
    n_by_cohort = (
        summary.set_index("wallet_class")["n_eligible"].to_dict() if not summary.empty else {}
    )
    count_lookup = {
        (str(row.wallet_class), int(row.bin_idx)): int(row.count)
        for row in hist_raw.itertuples(index=False)
    }

    histogram_rows: list[dict[str, object]] = []
    for cohort in COHORT_ORDER:
        n_eligible = int(n_by_cohort.get(cohort, 0))
        if n_eligible <= 0:
            continue
        for bin_idx in range(S1_RATIO_HIST_BINS):
            left = 10.0 ** (lo_log + bin_idx * step)
            right = 10.0 ** (lo_log + (bin_idx + 1) * step)
            count = count_lookup.get((cohort, bin_idx), 0)
            histogram_rows.append(
                {
                    "wallet_class": cohort,
                    "bin_idx": bin_idx,
                    "bin_left": left,
                    "bin_right": right,
                    "bin_center": math.sqrt(left * right),
                    "count": count,
                    "share": count / n_eligible,
                    "n_eligible": n_eligible,
                }
            )
    histogram = pd.DataFrame(histogram_rows)

    probabilities = [i / S1_RATIO_ECDF_POINTS for i in range(S1_RATIO_ECDF_POINTS + 1)]
    probability_literals = ", ".join(repr(value) for value in probabilities)
    ecdf_sql = f"""
        SELECT
            wallet_class,
            quantile_cont({col}, [{probability_literals}]) AS quantiles
        FROM wallet_features
        WHERE {col} IS NOT NULL AND {col} > 0
        GROUP BY wallet_class
    """
    ecdf_raw = query_full_frame(snapshot, ecdf_sql)
    ecdf_rows: list[dict[str, object]] = []
    for row in ecdf_raw.itertuples(index=False):
        cohort = str(row.wallet_class)
        values = [float(value) for value in row.quantiles]
        if len(values) != len(probabilities):
            raise ValueError(
                f"Expected {len(probabilities)} quantiles for {cohort}, got {len(values)}."
            )
        for probability, ratio in zip(probabilities, values, strict=True):
            ecdf_rows.append(
                {
                    "wallet_class": cohort,
                    "probability": probability,
                    "ratio": ratio,
                    "log10_ratio": math.log10(ratio),
                }
            )
    ecdf = pd.DataFrame(ecdf_rows)
    if not ecdf.empty:
        ecdf["_cohort_rank"] = ecdf["wallet_class"].map(cohort_rank)
        ecdf = (
            ecdf.sort_values(["_cohort_rank", "probability"])
            .drop(columns="_cohort_rank")
            .reset_index(drop=True)
        )

    return {"summary": summary, "histogram": histogram, "ecdf": ecdf}
