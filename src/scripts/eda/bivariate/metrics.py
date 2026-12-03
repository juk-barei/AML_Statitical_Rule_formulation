"""Pure statistical helpers and full-frame DuckDB queries for Lecture 02 bivariate EDA."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency

from src.scripts.config import COHORT_ORDER, HOP_LEVELS
from src.scripts.eda._shared.snapshot_io import TransformedSnapshot, query_full_frame

BIVARIATE_CORE_FEATURES: tuple[str, ...] = (
    "log1p_tx_lifetime_days",
    "burst_ratio_usdt",
    "jaccard_index",
    "log1p_cv_delta_t_all",
    "log1p_cv_delta_t_out",
    "log1p_total_tx_count",
    "log1p_usdt_volume",
)

RULE_PASS_SPECS: tuple[tuple[str, str, str], ...] = (
    ("H2", "h2_pass_ge5", "elig_h2_ge5"),
    ("H2", "h2_pass_any_usdt", "elig_h2_any"),
    ("H4", "h4_pass", "elig_h4"),
    ("H6", "h6_pass_all", "elig_h6_all"),
    ("H6", "h6_pass_out", "elig_h6_out"),
)


def wilson_ci(successes: int, total: int, *, z: float = 1.959963984540054) -> tuple[float, float]:
    """Compute exact Wilson score confidence interval for a binomial proportion."""
    if total <= 0:
        return (0.0, 0.0)
    p_hat = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p_hat + z2 / (2.0 * total)) / denom
    half_width = (z / denom) * math.sqrt((p_hat * (1.0 - p_hat) + z2 / (4.0 * total)) / total)
    return (max(0.0, center - half_width), min(1.0, center + half_width))


def chi2_cramers_v(contingency: np.ndarray) -> dict[str, float | int | bool]:
    """Compute Pearson chi-square, Cramér's V, and sparse-cell diagnostic."""
    arr = np.asarray(contingency, dtype=float)
    total = float(arr.sum())
    if arr.ndim != 2 or arr.shape[0] < 2 or arr.shape[1] < 2 or total <= 0:
        return {
            "chi2": float("nan"),
            "dof": 0,
            "p_value": float("nan"),
            "cramers_v": float("nan"),
            "min_expected": 0.0,
            "has_sparse_cells": True,
        }
    row_nonzero = arr.sum(axis=1) > 0
    col_nonzero = arr.sum(axis=0) > 0
    reduced = arr[np.ix_(row_nonzero, col_nonzero)]
    if reduced.shape[0] < 2 or reduced.shape[1] < 2:
        return {
            "chi2": 0.0,
            "dof": 0,
            "p_value": 1.0,
            "cramers_v": 0.0,
            "min_expected": 0.0,
            "has_sparse_cells": True,
        }
    chi2_stat, p_val, dof, expected = chi2_contingency(reduced, correction=False)
    min_dim = min(reduced.shape) - 1
    cramers_v = math.sqrt(chi2_stat / (total * max(min_dim, 1))) if total > 0 else 0.0
    min_expected = float(expected.min())
    return {
        "chi2": float(chi2_stat),
        "dof": int(dof),
        "p_value": float(p_val),
        "cramers_v": float(cramers_v),
        "min_expected": min_expected,
        "has_sparse_cells": bool(min_expected < 5.0),
    }


def compute_group_numeric_summary(
    snapshot: TransformedSnapshot,
    features: tuple[str, ...] = ("log1p_tx_lifetime_days", "burst_ratio_usdt", "log1p_cv_delta_t_all", "log1p_cv_delta_t_out"),
) -> pd.DataFrame:
    """Compute full-frame DuckDB numeric summaries by canonical 4-arm ``wallet_class``."""
    snapshot.validate_columns("wallet_features", ["wallet_class", *features])
    union_parts = [
        f"""
        SELECT
            wallet_class,
            '{col}' AS feature,
            COUNT(*)::BIGINT AS n_cohort,
            COUNT({col})::BIGINT AS n_eligible,
            COUNT(*) FILTER (WHERE {col} = 0)::BIGINT AS zero_count,
            AVG({col})::DOUBLE AS mean,
            STDDEV_SAMP({col})::DOUBLE AS stddev,
            QUANTILE_CONT({col}, 0.25)::DOUBLE AS q1,
            QUANTILE_CONT({col}, 0.50)::DOUBLE AS median,
            QUANTILE_CONT({col}, 0.75)::DOUBLE AS q3,
            QUANTILE_CONT({col}, 0.90)::DOUBLE AS p90
        FROM wallet_features
        GROUP BY wallet_class
        """
        for col in features
    ]
    summary = query_full_frame(snapshot, "\nUNION ALL\n".join(union_parts))
    cohort_rank = {name: idx for idx, name in enumerate(COHORT_ORDER)}
    summary["retained_share"] = summary["n_eligible"] / summary["n_cohort"].clip(lower=1)
    summary["zero_share"] = summary["zero_count"] / summary["n_eligible"].clip(lower=1)
    summary["_rank"] = summary["wallet_class"].map(lambda val: cohort_rank.get(str(val), 99))
    return summary.sort_values(["feature", "_rank"]).drop(columns=["_rank"]).reset_index(drop=True)


def compute_hop_numeric_summary(
    snapshot: TransformedSnapshot,
    features: tuple[str, ...] = ("log1p_tx_lifetime_days", "log1p_cv_delta_t_all"),
) -> pd.DataFrame:
    """Compute nested hop-depth summaries strictly inside ``wallet_class = 'suspicious'``."""
    snapshot.validate_columns("wallet_features", ["wallet_class", "min_hop_level", *features])
    union_parts = [
        f"""
        SELECT
            CAST(min_hop_level AS INTEGER) AS min_hop_level,
            '{col}' AS feature,
            COUNT(*)::BIGINT AS n_hop,
            COUNT({col})::BIGINT AS n_eligible,
            AVG({col})::DOUBLE AS mean,
            STDDEV_SAMP({col})::DOUBLE AS stddev,
            QUANTILE_CONT({col}, 0.25)::DOUBLE AS q1,
            QUANTILE_CONT({col}, 0.50)::DOUBLE AS median,
            QUANTILE_CONT({col}, 0.75)::DOUBLE AS q3
        FROM wallet_features
        WHERE wallet_class = 'suspicious'
          AND min_hop_level IS NOT NULL
        GROUP BY CAST(min_hop_level AS INTEGER)
        """
        for col in features
    ]
    summary = query_full_frame(snapshot, "\nUNION ALL\n".join(union_parts))
    return summary[summary["min_hop_level"].isin(HOP_LEVELS)].sort_values(["feature", "min_hop_level"]).reset_index(drop=True)


def compute_h4_hurdle_summary(snapshot: TransformedSnapshot) -> pd.DataFrame:
    """Compute H4 zero-vs-nonzero hurdle rates and conditional positive quantiles by cohort."""
    snapshot.validate_columns("wallet_features", ["wallet_class", "elig_h4", "jaccard_index"])
    sql = """
        SELECT
            wallet_class,
            COUNT(*) FILTER (WHERE elig_h4 = TRUE)::BIGINT AS n_eligible,
            COUNT(*) FILTER (WHERE elig_h4 = TRUE AND jaccard_index > 0)::BIGINT AS n_positive,
            COUNT(*) FILTER (WHERE elig_h4 = TRUE AND jaccard_index = 0)::BIGINT AS n_zero,
            QUANTILE_CONT(jaccard_index, 0.25) FILTER (WHERE elig_h4 = TRUE AND jaccard_index > 0)::DOUBLE AS pos_q1,
            QUANTILE_CONT(jaccard_index, 0.50) FILTER (WHERE elig_h4 = TRUE AND jaccard_index > 0)::DOUBLE AS pos_median,
            QUANTILE_CONT(jaccard_index, 0.75) FILTER (WHERE elig_h4 = TRUE AND jaccard_index > 0)::DOUBLE AS pos_q3,
            QUANTILE_CONT(jaccard_index, 0.90) FILTER (WHERE elig_h4 = TRUE AND jaccard_index > 0)::DOUBLE AS pos_p90
        FROM wallet_features
        GROUP BY wallet_class
    """
    hurdle = query_full_frame(snapshot, sql)
    cohort_rank = {name: idx for idx, name in enumerate(COHORT_ORDER)}
    hurdle["nonzero_rate"] = hurdle["n_positive"] / hurdle["n_eligible"].clip(lower=1)
    hurdle["zero_rate"] = hurdle["n_zero"] / hurdle["n_eligible"].clip(lower=1)
    ci_bounds = [
        wilson_ci(int(row.n_positive), int(row.n_eligible))
        for row in hurdle.itertuples(index=False)
    ]
    hurdle["nonzero_ci_low"] = [bounds[0] for bounds in ci_bounds]
    hurdle["nonzero_ci_high"] = [bounds[1] for bounds in ci_bounds]
    hurdle["_rank"] = hurdle["wallet_class"].map(lambda val: cohort_rank.get(str(val), 99))
    return hurdle.sort_values("_rank").drop(columns=["_rank"]).reset_index(drop=True)


def compute_rule_pass_crosstabs(snapshot: TransformedSnapshot) -> pd.DataFrame:
    """Compute exact 4-arm rule pass crosstabs with Wilson 95% CIs, chi-square, and Cramér's V."""
    needed = ["wallet_class"] + [col for _, pass_col, elig_col in RULE_PASS_SPECS for col in (pass_col, elig_col)]
    snapshot.validate_columns("wallet_features", needed)
    union_parts = [
        f"""
        SELECT
            '{hyp}' AS hypothesis,
            '{pass_col}' AS rule_flag,
            wallet_class,
            COUNT(*) FILTER (WHERE {elig_col} = TRUE)::BIGINT AS n_eligible,
            COUNT(*) FILTER (WHERE {elig_col} = TRUE AND {pass_col} = 1)::BIGINT AS n_pass,
            COUNT(*) FILTER (WHERE {elig_col} = TRUE AND {pass_col} = 0)::BIGINT AS n_fail
        FROM wallet_features
        GROUP BY wallet_class
        """
        for hyp, pass_col, elig_col in RULE_PASS_SPECS
    ]
    raw_ct = query_full_frame(snapshot, "\nUNION ALL\n".join(union_parts))
    cohort_rank = {name: idx for idx, name in enumerate(COHORT_ORDER)}

    enriched_parts: list[pd.DataFrame] = []
    for _, grp in raw_ct.groupby("rule_flag", sort=False):
        part = grp.copy()
        part["_rank"] = part["wallet_class"].map(lambda val: cohort_rank.get(str(val), 99))
        part = part.sort_values("_rank").drop(columns=["_rank"])
        part["pass_rate"] = part["n_pass"] / part["n_eligible"].clip(lower=1)
        cis = [wilson_ci(int(r.n_pass), int(r.n_eligible)) for r in part.itertuples(index=False)]
        part["ci_low"] = [b[0] for b in cis]
        part["ci_high"] = [b[1] for b in cis]

        matrix = part[["n_pass", "n_fail"]].to_numpy(dtype=float)
        assoc = chi2_cramers_v(matrix)
        part["chi2"] = assoc["chi2"]
        part["dof"] = assoc["dof"]
        part["p_value"] = assoc["p_value"]
        part["cramers_v"] = assoc["cramers_v"]
        part["min_expected_cell"] = assoc["min_expected"]
        part["has_sparse_cells"] = assoc["has_sparse_cells"]
        enriched_parts.append(part)

    return pd.concat(enriched_parts, ignore_index=True)
