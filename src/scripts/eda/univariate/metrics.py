"""Full-frame DuckDB metrics for Lecture 02 univariate numerical and categorical EDA."""
from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd

from src.scripts.config import COHORT_ORDER, HOP_LEVELS, RULE_THRESHOLDS
from src.scripts.eda._shared.snapshot_io import TransformedSnapshot, query_full_frame


@dataclass(frozen=True)
class NumericalFeatureSpec:
    """Metadata describing one numerical feature analyzed in univariate EDA."""

    column: str
    label: str
    hypothesis: str
    scale: str
    threshold_value: float | None = None
    threshold_label: str | None = None
    eligibility_sql: str | None = None


UNIVARIATE_NUMERICAL_SPECS: tuple[NumericalFeatureSpec, ...] = (
    NumericalFeatureSpec(
        column="tx_lifetime_days",
        label="Tx Lifetime (days, raw)",
        hypothesis="H2",
        scale="raw",
        threshold_value=RULE_THRESHOLDS["h2_lifetime_days"],
        threshold_label="S2 <= 7d",
    ),
    NumericalFeatureSpec(
        column="log1p_tx_lifetime_days",
        label="log1p(Tx Lifetime days)",
        hypothesis="H2",
        scale="log1p",
        threshold_value=math.log1p(RULE_THRESHOLDS["h2_lifetime_days"]),
        threshold_label="log1p(7d)=2.08",
    ),
    NumericalFeatureSpec(
        column="burst_ratio_usdt",
        label="USDT 1h Burst Ratio (N>=5)",
        hypothesis="H2",
        scale="bounded_0_1",
        threshold_value=RULE_THRESHOLDS["h2_burst_ratio_usdt"],
        threshold_label="S2 >= 0.75",
        eligibility_sql="elig_h2_ge5 = TRUE",
    ),
    NumericalFeatureSpec(
        column="jaccard_index",
        label="TRX-Funder / USDT-Recipient Jaccard",
        hypothesis="H4",
        scale="bounded_0_1",
        threshold_value=RULE_THRESHOLDS["h4_jaccard_index"],
        threshold_label="S4 >= 0.50",
        eligibility_sql="elig_h4 = TRUE",
    ),
    NumericalFeatureSpec(
        column="cv_delta_t_all",
        label="Inter-Arrival CV (all tx, raw)",
        hypothesis="H6",
        scale="raw",
        threshold_value=RULE_THRESHOLDS["h6_cv_delta_t"],
        threshold_label="S6 < 0.15",
        eligibility_sql="elig_h6_all = TRUE",
    ),
    NumericalFeatureSpec(
        column="log1p_cv_delta_t_all",
        label="log1p(Inter-Arrival CV, all tx)",
        hypothesis="H6",
        scale="log1p",
        threshold_value=math.log1p(RULE_THRESHOLDS["h6_cv_delta_t"]),
        threshold_label="log1p(0.15)=0.14",
        eligibility_sql="elig_h6_all = TRUE",
    ),
    NumericalFeatureSpec(
        column="log1p_cv_delta_t_out",
        label="log1p(Inter-Arrival CV, OUT tx)",
        hypothesis="H6",
        scale="log1p",
        threshold_value=math.log1p(RULE_THRESHOLDS["h6_cv_delta_t"]),
        threshold_label="log1p(0.15)=0.14",
        eligibility_sql="elig_h6_out = TRUE",
    ),
    NumericalFeatureSpec(
        column="log1p_total_tx_count",
        label="log1p(Total Clean Tx Count)",
        hypothesis="shared",
        scale="log1p",
    ),
    NumericalFeatureSpec(
        column="log1p_usdt_volume",
        label="log1p(USDT Volume)",
        hypothesis="shared",
        scale="log1p",
    ),
)

PLOT_GRID_COLUMNS: tuple[str, ...] = (
    "log1p_tx_lifetime_days",
    "burst_ratio_usdt",
    "jaccard_index",
    "log1p_cv_delta_t_all",
    "log1p_cv_delta_t_out",
    "log1p_total_tx_count",
)


def compute_sturges_bins(sample_size: int, *, min_bins: int = 12, max_bins: int = 50) -> int:
    """Compute Lecture 02 Sturges bin count ``ceil(log2(n)) + 1`` clamped for legibility."""
    if sample_size <= 1:
        return min_bins
    raw_bins = math.ceil(math.log2(sample_size)) + 1
    return max(min_bins, min(raw_bins, max_bins))


def compute_numerical_summary(
    snapshot: TransformedSnapshot,
    *,
    specs: tuple[NumericalFeatureSpec, ...] = UNIVARIATE_NUMERICAL_SPECS,
) -> pd.DataFrame:
    """Compute exact full-frame Lecture 02 univariate numerical summaries in DuckDB."""
    columns_needed = [spec.column for spec in specs]
    snapshot.validate_columns("wallet_features", columns_needed)

    elig_by_col: dict[str, str] = {}
    union_queries: list[str] = []
    for spec in specs:
        col = spec.column
        elig_predicate = f"({spec.eligibility_sql}) AND {col} IS NOT NULL" if spec.eligibility_sql else f"{col} IS NOT NULL"
        elig_by_col[col] = elig_predicate
        union_queries.append(
            f"""
            SELECT
                '{spec.hypothesis}' AS hypothesis,
                '{col}' AS feature,
                '{spec.scale}' AS scale,
                COUNT(*)::BIGINT AS n_total,
                COUNT(*) FILTER (WHERE {elig_predicate})::BIGINT AS n_eligible,
                COUNT(*) FILTER (WHERE NOT ({elig_predicate}))::BIGINT AS n_missing,
                COUNT(*) FILTER (WHERE ({elig_predicate}) AND {col} = 0)::BIGINT AS zero_count,
                AVG({col}) FILTER (WHERE {elig_predicate})::DOUBLE AS mean,
                STDDEV_SAMP({col}) FILTER (WHERE {elig_predicate})::DOUBLE AS stddev,
                SKEWNESS({col}) FILTER (WHERE {elig_predicate})::DOUBLE AS skewness,
                MIN({col}) FILTER (WHERE {elig_predicate})::DOUBLE AS min_val,
                QUANTILE_CONT({col}, 0.10) FILTER (WHERE {elig_predicate})::DOUBLE AS p10,
                QUANTILE_CONT({col}, 0.25) FILTER (WHERE {elig_predicate})::DOUBLE AS q1,
                QUANTILE_CONT({col}, 0.50) FILTER (WHERE {elig_predicate})::DOUBLE AS median,
                QUANTILE_CONT({col}, 0.75) FILTER (WHERE {elig_predicate})::DOUBLE AS q3,
                QUANTILE_CONT({col}, 0.90) FILTER (WHERE {elig_predicate})::DOUBLE AS p90,
                QUANTILE_CONT({col}, 0.99) FILTER (WHERE {elig_predicate})::DOUBLE AS p99,
                MAX({col}) FILTER (WHERE {elig_predicate})::DOUBLE AS max_val
            FROM wallet_features
            """
        )

    summary = query_full_frame(snapshot, "\nUNION ALL\n".join(union_queries))
    summary["retained_share"] = summary["n_eligible"] / summary["n_total"].clip(lower=1)
    summary["zero_share"] = summary["zero_count"] / summary["n_eligible"].clip(lower=1)
    summary["iqr"] = summary["q3"] - summary["q1"]
    summary["tukey_upper_fence"] = summary["q3"] + 1.5 * summary["iqr"]

    # Second compact pass computes exact Tukey upper-outlier counts using full-frame fences.
    outlier_queries: list[str] = []
    for row in summary.itertuples(index=False):
        fence = row.tukey_upper_fence
        col = str(row.feature)
        if pd.isna(fence):
            outlier_queries.append(f"SELECT '{col}' AS feature, 0::BIGINT AS tukey_outlier_count")
        else:
            elig_predicate = elig_by_col[col]
            outlier_queries.append(
                f"""
                SELECT
                    '{col}' AS feature,
                    COUNT(*) FILTER (WHERE {elig_predicate} AND {col} > {float(fence)})::BIGINT AS tukey_outlier_count
                FROM wallet_features
                """
            )
    outliers = query_full_frame(snapshot, "\nUNION ALL\n".join(outlier_queries))
    merged = summary.merge(outliers, on="feature", how="left")
    merged["tukey_outlier_share"] = merged["tukey_outlier_count"] / merged["n_eligible"].clip(lower=1)
    return merged


def compute_monthly_tx_timeseries(snapshot: TransformedSnapshot) -> pd.DataFrame:
    """Aggregate monthly valid transaction counts and volumes by token in DuckDB."""
    snapshot.validate_columns(
        "clean_transactions",
        ["block_timestamp", "token_symbol", "amount", "is_valid_for_features"],
    )
    sql = """
        SELECT
            DATE_TRUNC('month', block_timestamp)::DATE AS month_start,
            token_symbol,
            COUNT(*)::BIGINT AS tx_count,
            SUM(amount)::DOUBLE AS total_amount
        FROM clean_transactions
        WHERE is_valid_for_features = TRUE
          AND block_timestamp IS NOT NULL
          AND token_symbol IN ('TRX', 'USDT')
        GROUP BY 1, 2
        ORDER BY 1, 2
    """
    monthly = query_full_frame(snapshot, sql)
    monthly["month_start"] = pd.to_datetime(monthly["month_start"])
    return monthly


def compute_categorical_frequencies(snapshot: TransformedSnapshot) -> pd.DataFrame:
    """Compute exact Lecture 02 frequency tables for canonical categorical/ordinal variables."""
    snapshot.validate_columns(
        "wallet_features",
        ["wallet_class", "min_hop_level", "elig_h4", "out_degree_usdt", "trx_tx_count"],
    )
    snapshot.validate_columns(
        "clean_transactions",
        ["token_symbol", "is_valid_for_features"],
    )

    wallet_sql = """
        WITH cohort_freq AS (
            SELECT
                'wallet_class' AS variable,
                'nominal' AS var_type,
                wallet_class AS category,
                COUNT(*)::BIGINT AS count
            FROM wallet_features
            GROUP BY wallet_class
        ),
        hop_freq AS (
            SELECT
                'min_hop_level_suspicious' AS variable,
                'ordinal' AS var_type,
                'hop_' || CAST(CAST(min_hop_level AS INTEGER) AS VARCHAR) AS category,
                COUNT(*)::BIGINT AS count
            FROM wallet_features
            WHERE wallet_class = 'suspicious' AND min_hop_level IS NOT NULL
            GROUP BY CAST(min_hop_level AS INTEGER)
        ),
        funding_freq AS (
            SELECT
                'funding_pattern' AS variable,
                'nominal' AS var_type,
                CASE
                    WHEN elig_h4 = TRUE THEN 'both_trx_funder_and_usdt_out'
                    WHEN out_degree_usdt > 0 THEN 'usdt_out_only'
                    WHEN trx_tx_count > 0 THEN 'trx_activity_only'
                    ELSE 'no_trx_or_usdt_out'
                END AS category,
                COUNT(*)::BIGINT AS count
            FROM wallet_features
            GROUP BY 3
        ),
        token_freq AS (
            SELECT
                'token_symbol_valid_tx' AS variable,
                'nominal' AS var_type,
                COALESCE(token_symbol, 'MISSING') AS category,
                COUNT(*)::BIGINT AS count
            FROM clean_transactions
            WHERE is_valid_for_features = TRUE
            GROUP BY 3
        )
        SELECT * FROM cohort_freq
        UNION ALL SELECT * FROM hop_freq
        UNION ALL SELECT * FROM funding_freq
        UNION ALL SELECT * FROM token_freq
    """
    freq = query_full_frame(snapshot, wallet_sql)

    ordered_parts: list[pd.DataFrame] = []
    cohort_rank = {name: idx for idx, name in enumerate(COHORT_ORDER)}
    hop_rank = {f"hop_{hop}": idx for idx, hop in enumerate(HOP_LEVELS)}

    for variable_name, group_frame in freq.groupby("variable", sort=False):
        part = group_frame.copy()
        if variable_name == "wallet_class":
            part["_order"] = part["category"].map(lambda val: cohort_rank.get(str(val), 99))
            part = part.sort_values("_order")
        elif variable_name == "min_hop_level_suspicious":
            part["_order"] = part["category"].map(lambda val: hop_rank.get(str(val), 99))
            part = part.sort_values("_order")
        else:
            part = part.sort_values("count", ascending=False)
        total = max(int(part["count"].sum()), 1)
        part["denominator"] = total
        part["share"] = part["count"] / total
        part["cumulative_share"] = part["share"].cumsum() if part["var_type"].iloc[0] == "ordinal" else pd.NA
        part["is_mode"] = part["count"] == part["count"].max()
        ordered_parts.append(part.drop(columns=["_order"], errors="ignore"))

    return pd.concat(ordered_parts, ignore_index=True)
