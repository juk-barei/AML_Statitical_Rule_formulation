"""Train-fold-only preprocessing for Statistical Learning (no test-fold leakage)."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

CONTINUOUS_FEATURES: tuple[str, ...] = (
    "log1p_total_tx_count",
    "log1p_usdt_volume",
    "log1p_tx_lifetime_days",
    "burst_ratio_usdt",
    "burst_ratio_usdt_any",
    "jaccard_index",
    "log1p_cv_delta_t_all",
    "log1p_cv_delta_t_out",
    "in_degree_usdt",
    "out_degree_usdt",
    "fan_out_in_ratio_usdt",
    "amount_cv_usdt",
    "log1p_min_passthrough_sec_usdt",
    "in_out_vol_ratio_usdt",
)

ELIGIBILITY_FLAGS: tuple[str, ...] = (
    "elig_h1",
    "elig_h2_ge5",
    "elig_h4",
    "elig_h6_all",
    "elig_h6_out",
)

ACTIVITY_BANDS: tuple[str, ...] = ("tx_0_1", "tx_2_4", "tx_5_19", "tx_20_plus")
STL_METADATA_COLUMNS: tuple[str, ...] = (
    "total_tx_count",
    "usdt_tx_count",
    "primary_seed_address",
)


def derive_stl_stratification_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Derive ``activity_band`` and ``has_usdt`` from raw tx counts when absent.

    ``wallet_features.parquet`` does not materialize ``activity_band``; deriving it
    explicitly prevents silent fallback to ``tx_0_1`` in band-conditioned rules
    and interaction terms. Raises ``ValueError`` if ``activity_band`` is absent
    and ``total_tx_count`` is also missing.
    """
    out = df.copy()
    if "activity_band" not in out.columns:
        if "total_tx_count" not in out.columns:
            raise ValueError(
                "Cannot derive 'activity_band': 'total_tx_count' is missing from DataFrame."
            )
        tx = pd.to_numeric(out["total_tx_count"], errors="coerce").fillna(0).to_numpy(dtype=np.int64)
        out["activity_band"] = np.select(
            [tx <= 1, (tx >= 2) & (tx <= 4), (tx >= 5) & (tx <= 19)],
            ["tx_0_1", "tx_2_4", "tx_5_19"],
            default="tx_20_plus",
        )
    if "has_usdt" not in out.columns and "usdt_tx_count" in out.columns:
        usdt = pd.to_numeric(out["usdt_tx_count"], errors="coerce").fillna(0).to_numpy(dtype=np.int64)
        out["has_usdt"] = usdt > 0
    return out

DERIVED_FEATURES: tuple[str, ...] = (
    "has_gas_overlap",
    "band_tx_2_4",
    "band_tx_5_19",
    "band_tx_20_plus",
    "band_tx_2_4_x_log1p_tx_lifetime_days",
    "band_tx_5_19_x_log1p_tx_lifetime_days",
    "band_tx_20_plus_x_log1p_tx_lifetime_days",
    "band_tx_5_19_x_log1p_cv_delta_t_all",
    "band_tx_20_plus_x_log1p_cv_delta_t_all",
)

ALL_MODEL_FEATURES: tuple[str, ...] = CONTINUOUS_FEATURES + ELIGIBILITY_FLAGS + DERIVED_FEATURES


def _weighted_quantile(values: np.ndarray, weights: np.ndarray, q: float) -> float:
    """Compute weighted quantile in [0, 1] for 1D finite values."""
    order = np.argsort(values, kind="mergesort")
    v = values[order]
    w = weights[order]
    total_w = float(np.sum(w))
    if total_w <= 0.0:
        return float(np.quantile(v, q))
    cdf = (np.cumsum(w) - 0.5 * w) / total_w
    return float(np.interp(q, cdf, v))


def _extract_continuous_matrix(df: pd.DataFrame, cols: Sequence[str]) -> np.ndarray:
    """Extract continuous columns, filling any absent column with 0.0 for backward compatibility."""
    n = len(df)
    out = np.zeros((n, len(cols)), dtype=float)
    for j, col in enumerate(cols):
        if col in df.columns:
            out[:, j] = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)
    return out


def _extract_derived_matrix(df: pd.DataFrame, x_cont_imputed: np.ndarray, cont_cols: Sequence[str]) -> np.ndarray:
    """Build H4 hurdle, activity_band one-hots, and H2/H6 band interactions."""
    n = len(df)
    col_idx = {c: i for i, c in enumerate(cont_cols)}
    jaccard = x_cont_imputed[:, col_idx["jaccard_index"]] if "jaccard_index" in col_idx else np.zeros(n)
    lifetime = x_cont_imputed[:, col_idx["log1p_tx_lifetime_days"]] if "log1p_tx_lifetime_days" in col_idx else np.zeros(n)
    cv_all = x_cont_imputed[:, col_idx["log1p_cv_delta_t_all"]] if "log1p_cv_delta_t_all" in col_idx else np.zeros(n)

    has_gas_overlap = (jaccard > 0.0).astype(float)
    if "activity_band" in df.columns:
        bands = df["activity_band"].astype(str).to_numpy()
    else:
        bands = np.full(n, "tx_0_1", dtype=object)

    b_2_4 = (bands == "tx_2_4").astype(float)
    b_5_19 = (bands == "tx_5_19").astype(float)
    b_20p = (bands == "tx_20_plus").astype(float)

    return np.column_stack(
        [
            has_gas_overlap,
            b_2_4,
            b_5_19,
            b_20p,
            b_2_4 * lifetime,
            b_5_19 * lifetime,
            b_20p * lifetime,
            b_5_19 * cv_all,
            b_20p * cv_all,
        ]
    )


def _extract_flag_matrix(df: pd.DataFrame, flag_cols: Sequence[str]) -> np.ndarray:
    """Extract binary eligibility flag columns as float array."""
    if not flag_cols:
        return np.empty((len(df), 0), dtype=float)
    return np.column_stack(
        [
            pd.to_numeric(df[c], errors="coerce").fillna(0.0).to_numpy(dtype=float)
            if c in df.columns
            else np.zeros(len(df), dtype=float)
            for c in flag_cols
        ]
    )


def _weighted_mean_std(matrix: np.ndarray, weights: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Compute column-wise weighted means and SDs with zero-variance guard."""
    if matrix.shape[1] == 0:
        return np.empty(0, dtype=float), np.empty(0, dtype=float)
    w_sum = float(np.sum(weights))
    if w_sum > 0.0:
        means = np.average(matrix, axis=0, weights=weights)
        var = np.average((matrix - means) ** 2, axis=0, weights=weights)
        stds = np.sqrt(var)
    else:
        means = np.mean(matrix, axis=0)
        stds = np.std(matrix, axis=0)
    return means, np.where(stds > 1e-12, stds, 1.0)


@dataclass
class FoldPreprocessor:
    """Fit-on-train-only Winsorizer, median imputer, and standardizer across all predictors."""

    continuous_cols: tuple[str, ...] = CONTINUOUS_FEATURES
    flag_cols: tuple[str, ...] = ELIGIBILITY_FLAGS
    low_q: float = 0.005
    high_q: float = 0.995
    clip_low_: np.ndarray | None = None
    clip_high_: np.ndarray | None = None
    medians_: np.ndarray | None = None
    means_: np.ndarray | None = None
    stds_: np.ndarray | None = None
    flag_means_: np.ndarray | None = None
    flag_stds_: np.ndarray | None = None
    derived_means_: np.ndarray | None = None
    derived_stds_: np.ndarray | None = None

    def fit(self, df: pd.DataFrame, sample_weight: np.ndarray | None = None) -> FoldPreprocessor:
        x_cont = _extract_continuous_matrix(df, self.continuous_cols)
        n_rows, n_cols = x_cont.shape
        if sample_weight is None:
            w = np.ones(n_rows, dtype=float)
        else:
            w = np.asarray(sample_weight, dtype=float)
            w = np.where(np.isfinite(w) & (w > 0.0), w, 0.0)

        clip_low = np.zeros(n_cols, dtype=float)
        clip_high = np.zeros(n_cols, dtype=float)
        medians = np.zeros(n_cols, dtype=float)

        for j in range(n_cols):
            col = x_cont[:, j]
            mask = np.isfinite(col)
            finite = col[mask]
            if finite.size == 0:
                clip_low[j], clip_high[j], medians[j] = 0.0, 0.0, 0.0
            else:
                fw = w[mask]
                clip_low[j] = _weighted_quantile(finite, fw, self.low_q)
                clip_high[j] = _weighted_quantile(finite, fw, self.high_q)
                clipped = np.clip(finite, clip_low[j], clip_high[j])
                medians[j] = _weighted_quantile(clipped, fw, 0.5)

        self.clip_low_ = clip_low
        self.clip_high_ = clip_high
        self.medians_ = medians

        imputed = self._clip_and_impute(x_cont)
        self.means_, self.stds_ = _weighted_mean_std(imputed, w)

        flags = _extract_flag_matrix(df, self.flag_cols)
        self.flag_means_, self.flag_stds_ = _weighted_mean_std(flags, w)

        derived = _extract_derived_matrix(df, imputed, self.continuous_cols)
        self.derived_means_, self.derived_stds_ = _weighted_mean_std(derived, w)
        return self

    def _clip_and_impute(self, x_cont: np.ndarray) -> np.ndarray:
        assert self.clip_low_ is not None and self.clip_high_ is not None and self.medians_ is not None
        out = x_cont.copy()
        for j in range(out.shape[1]):
            col = out[:, j]
            bad = ~np.isfinite(col)
            if np.any(bad):
                col[bad] = self.medians_[j]
            out[:, j] = np.clip(col, self.clip_low_[j], self.clip_high_[j])
        return out

    def transform(self, df: pd.DataFrame) -> np.ndarray:
        if self.means_ is None or self.stds_ is None:
            raise RuntimeError("FoldPreprocessor must be fit() before transform().")
        x_cont = _extract_continuous_matrix(df, self.continuous_cols)
        imputed = self._clip_and_impute(x_cont)
        scaled = (imputed - self.means_) / self.stds_
        derived = _extract_derived_matrix(df, imputed, self.continuous_cols)
        if self.derived_means_ is not None and self.derived_stds_ is not None:
            derived = (derived - self.derived_means_) / self.derived_stds_
        if not self.flag_cols:
            return np.hstack([scaled, derived])
        flags = _extract_flag_matrix(df, self.flag_cols)
        if self.flag_means_ is not None and self.flag_stds_ is not None:
            flags = (flags - self.flag_means_) / self.flag_stds_
        return np.hstack([scaled, flags, derived])

    def fit_transform(self, df: pd.DataFrame, sample_weight: np.ndarray | None = None) -> np.ndarray:
        return self.fit(df, sample_weight=sample_weight).transform(df)

    @property
    def feature_names(self) -> tuple[str, ...]:
        return self.continuous_cols + self.flag_cols + DERIVED_FEATURES


def stratified_group_kfold_indices(
    df: pd.DataFrame,
    y: np.ndarray,
    *,
    k_folds: int = 5,
    seed: int = 42,
) -> np.ndarray:
    """Assign deterministic StratifiedGroupKFold IDs 0..k_folds-1.

    Groups by COALESCE(primary_seed_address, wallet_address) so seeded wallets
    never leak across folds, and stratifies by y × activity_band × has_usdt.
    """
    n = len(df)
    if "primary_seed_address" in df.columns and "wallet_address" in df.columns:
        groups = df["primary_seed_address"].fillna(df["wallet_address"]).astype(str).to_numpy()
    elif "wallet_address" in df.columns:
        groups = df["wallet_address"].astype(str).to_numpy()
    else:
        groups = np.arange(n, dtype=str)

    band = df["activity_band"].astype(str).to_numpy() if "activity_band" in df.columns else np.full(n, "all", dtype=object)
    has_usdt = df["has_usdt"].astype(int).to_numpy() if "has_usdt" in df.columns else np.ones(n, dtype=int)
    strata = np.array([f"{int(yi)}|{bi}|{ui}" for yi, bi, ui in zip(y, band, has_usdt)], dtype=object)

    # Map each group to its dominant stratum and size
    group_to_idx: dict[str, list[int]] = {}
    for idx, g in enumerate(groups):
        group_to_idx.setdefault(g, []).append(idx)

    rng = np.random.default_rng(seed)
    group_keys = list(group_to_idx.keys())
    rng.shuffle(group_keys)

    # Sort groups by (stratum, -size) for balanced greedy assignment
    def _group_stratum(idxs: list[int]) -> str:
        vals, counts = np.unique(strata[idxs], return_counts=True)
        return str(vals[int(np.argmax(counts))])

    group_keys.sort(key=lambda g: (_group_stratum(group_to_idx[g]), -len(group_to_idx[g])))

    fold_stratum_counts: list[dict[str, int]] = [{} for _ in range(k_folds)]
    fold_totals = np.zeros(k_folds, dtype=int)
    folds = np.empty(n, dtype=int)

    for g in group_keys:
        idxs = group_to_idx[g]
        st = _group_stratum(idxs)
        best_fold = min(
            range(k_folds),
            key=lambda f: (fold_stratum_counts[f].get(st, 0), fold_totals[f]),
        )
        for idx in idxs:
            folds[idx] = best_fold
        fold_stratum_counts[best_fold][st] = fold_stratum_counts[best_fold].get(st, 0) + len(idxs)
        fold_totals[best_fold] += len(idxs)

    return folds


def attach_first_tx_ts(df: pd.DataFrame, snapshot: object) -> pd.DataFrame:
    """Ensure ``first_tx_ts`` is populated, falling back to ``clean_transactions.parquet`` via DuckDB.

    When a frozen snapshot predates the L3 ``first_tx_ts`` column, queries
    ``MIN(EPOCH(block_timestamp))`` per wallet from ``clean_transactions.parquet``
    so ``temporal_era_split`` remains active without forcing a full ETL re-run.
    """
    if "first_tx_ts" in df.columns:
        ts = pd.to_numeric(df["first_tx_ts"], errors="coerce")
        if ts.notna().sum() >= 10 and ts.nunique() > 1:
            return df
    table_paths = getattr(snapshot, "table_paths", {})
    clean_path = table_paths.get("clean_transactions")
    if clean_path is None or "wallet_address" not in df.columns:
        return df

    import duckdb

    table_cols = getattr(snapshot, "table_columns", {}).get("clean_transactions", ())
    valid_clause = "WHERE COALESCE(t.is_valid_for_features, TRUE)" if "is_valid_for_features" in table_cols else ""
    con = duckdb.connect(database=":memory:")
    try:
        con.register("stl_wallets", df[["wallet_address"]].drop_duplicates())
        escaped = str(clean_path).replace("'", "''")
        ts_df = con.execute(
            f"""
            WITH ev AS (
                SELECT t.from_address AS wallet_address, EPOCH(t.block_timestamp) AS ts
                FROM read_parquet('{escaped}') t
                INNER JOIN stl_wallets w ON t.from_address = w.wallet_address
                {valid_clause}
                UNION ALL
                SELECT t.to_address AS wallet_address, EPOCH(t.block_timestamp) AS ts
                FROM read_parquet('{escaped}') t
                INNER JOIN stl_wallets w ON t.to_address = w.wallet_address
                {valid_clause}
            )
            SELECT wallet_address, MIN(ts)::DOUBLE PRECISION AS first_tx_ts
            FROM ev
            GROUP BY wallet_address
            """
        ).fetchdf()
    finally:
        con.close()

    if ts_df.empty:
        return df
    out = df.drop(columns=["first_tx_ts"], errors="ignore")
    return out.merge(ts_df, on="wallet_address", how="left")


def temporal_era_split(
    df: pd.DataFrame,
    *,
    train_frac: float = 0.8,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Return (train_mask, test_mask) for forward-time / era-disjoint validation, or None if no time column."""
    for col in ("first_tx_ts", "last_tx_ts", "tx_era"):
        if col in df.columns:
            ts = pd.to_numeric(df[col], errors="coerce")
            if ts.notna().sum() >= 10 and ts.nunique() > 1:
                cutoff = float(ts.quantile(train_frac))
                train_mask = (ts <= cutoff).to_numpy()
                test_mask = (ts > cutoff).to_numpy()
                if np.any(train_mask) and np.any(test_mask):
                    return train_mask, test_mask
    return None
