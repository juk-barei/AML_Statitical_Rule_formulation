"""Train-fold-only preprocessing for Statistical Learning (no test-fold leakage)."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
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
    out = df.copy(deep=False)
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


def coerce_finite_float(value: object, default: float) -> float:
    """Convert a scalar value to finite float, returning ``default`` for missing/non-numeric/non-finite inputs."""
    if value is None or isinstance(value, bool):
        return float(int(value)) if isinstance(value, bool) else default
    try:
        out = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return out if np.isfinite(out) else default


def resolve_activity_band(features: Mapping[str, object]) -> str:
    """Resolve ``activity_band`` from a wallet dict, deriving from ``total_tx_count`` when absent."""
    raw_band = features.get("activity_band")
    if isinstance(raw_band, str) and raw_band.strip():
        return raw_band.strip()
    tx_val = coerce_finite_float(features.get("total_tx_count"), 0.0)
    if tx_val <= 1.0:
        return "tx_0_1"
    if tx_val <= 4.0:
        return "tx_2_4"
    if tx_val <= 19.0:
        return "tx_5_19"
    return "tx_20_plus"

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


def _weighted_quantiles_batch(values: np.ndarray, weights: np.ndarray, qs: Sequence[float] | np.ndarray) -> np.ndarray:
    """Sort once and compute multiple weighted quantiles in [0, 1] for 1D finite values."""
    order = np.argsort(values, kind="mergesort")
    v = values[order]
    w = weights[order]
    total_w = float(np.sum(w))
    if total_w <= 0.0:
        return np.asarray(np.quantile(v, qs), dtype=float)
    cdf = (np.cumsum(w) - 0.5 * w) / total_w
    return np.asarray(np.interp(qs, cdf, v), dtype=float)


def _weighted_quantile(values: np.ndarray, weights: np.ndarray, q: float) -> float:
    """Compute weighted quantile in [0, 1] for 1D finite values."""
    return float(_weighted_quantiles_batch(values, weights, [q])[0])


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

    def _prepare_weights(self, n_rows: int, sample_weight: np.ndarray | None) -> np.ndarray:
        if sample_weight is None:
            return np.ones(n_rows, dtype=float)
        w = np.asarray(sample_weight, dtype=float)
        return np.where(np.isfinite(w) & (w > 0.0), w, 0.0)

    def _fit_on_continuous(
        self,
        x_cont: np.ndarray,
        df: pd.DataFrame,
        w: np.ndarray,
        *,
        in_place: bool = False,
    ) -> np.ndarray:
        _, n_cols = x_cont.shape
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
                low_v, high_v = _weighted_quantiles_batch(finite, fw, (self.low_q, self.high_q))
                clip_low[j] = float(low_v)
                clip_high[j] = float(high_v)
                clipped = np.clip(finite, clip_low[j], clip_high[j])
                medians[j] = _weighted_quantile(clipped, fw, 0.5)

        self.clip_low_ = clip_low
        self.clip_high_ = clip_high
        self.medians_ = medians

        imputed = self._clip_and_impute(x_cont, in_place=in_place)
        self.means_, self.stds_ = _weighted_mean_std(imputed, w)

        flags = _extract_flag_matrix(df, self.flag_cols)
        self.flag_means_, self.flag_stds_ = _weighted_mean_std(flags, w)

        derived = _extract_derived_matrix(df, imputed, self.continuous_cols)
        self.derived_means_, self.derived_stds_ = _weighted_mean_std(derived, w)
        return imputed

    def fit(self, df: pd.DataFrame, sample_weight: np.ndarray | None = None) -> FoldPreprocessor:
        x_cont = _extract_continuous_matrix(df, self.continuous_cols)
        w = self._prepare_weights(x_cont.shape[0], sample_weight)
        self._fit_on_continuous(x_cont, df, w, in_place=True)
        return self

    def _clip_and_impute(self, x_cont: np.ndarray, *, in_place: bool = False) -> np.ndarray:
        assert self.clip_low_ is not None and self.clip_high_ is not None and self.medians_ is not None
        out = x_cont if in_place else x_cont.copy()
        for j in range(out.shape[1]):
            col = out[:, j]
            bad = ~np.isfinite(col)
            if np.any(bad):
                col[bad] = self.medians_[j]
            np.clip(col, self.clip_low_[j], self.clip_high_[j], out=col)
        return out

    def _assemble_design_matrix(self, df: pd.DataFrame, imputed: np.ndarray) -> np.ndarray:
        assert self.means_ is not None and self.stds_ is not None
        n_rows = imputed.shape[0]
        n_cont = imputed.shape[1]
        n_flags = len(self.flag_cols)
        n_derived = len(DERIVED_FEATURES)
        out = np.empty((n_rows, n_cont + n_flags + n_derived), dtype=float)

        # Write standardized blocks directly into the preallocated design matrix to avoid hstack peak copies
        cont_view = out[:, :n_cont]
        np.subtract(imputed, self.means_, out=cont_view)
        np.divide(cont_view, self.stds_, out=cont_view)

        if n_flags > 0:
            flags = _extract_flag_matrix(df, self.flag_cols)
            flag_view = out[:, n_cont : n_cont + n_flags]
            if self.flag_means_ is not None and self.flag_stds_ is not None:
                np.subtract(flags, self.flag_means_, out=flag_view)
                np.divide(flag_view, self.flag_stds_, out=flag_view)
            else:
                flag_view[:] = flags

        derived = _extract_derived_matrix(df, imputed, self.continuous_cols)
        derived_view = out[:, n_cont + n_flags :]
        if self.derived_means_ is not None and self.derived_stds_ is not None:
            np.subtract(derived, self.derived_means_, out=derived_view)
            np.divide(derived_view, self.derived_stds_, out=derived_view)
        else:
            derived_view[:] = derived
        return out

    def transform(self, df: pd.DataFrame) -> np.ndarray:
        if self.means_ is None or self.stds_ is None:
            raise RuntimeError("FoldPreprocessor must be fit() before transform().")
        x_cont = _extract_continuous_matrix(df, self.continuous_cols)
        imputed = self._clip_and_impute(x_cont, in_place=True)
        return self._assemble_design_matrix(df, imputed)

    def fit_transform(self, df: pd.DataFrame, sample_weight: np.ndarray | None = None) -> np.ndarray:
        x_cont = _extract_continuous_matrix(df, self.continuous_cols)
        w = self._prepare_weights(x_cont.shape[0], sample_weight)
        imputed = self._fit_on_continuous(x_cont, df, w, in_place=True)
        return self._assemble_design_matrix(df, imputed)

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
    if n == 0:
        return np.empty(0, dtype=int)

    if "primary_seed_address" in df.columns and "wallet_address" in df.columns:
        groups = df["primary_seed_address"].fillna(df["wallet_address"]).astype(str)
    elif "wallet_address" in df.columns:
        groups = df["wallet_address"].astype(str)
    else:
        groups = pd.Series(np.arange(n).astype(str))

    y_arr = np.asarray(y, dtype=np.int64)
    _, y_codes = np.unique(y_arr, return_inverse=True)
    if "activity_band" in df.columns:
        band_codes, _ = pd.factorize(df["activity_band"].astype(str).to_numpy(), sort=True)
    else:
        band_codes = np.zeros(n, dtype=np.int64)
    if "has_usdt" in df.columns:
        has_usdt_arr = pd.to_numeric(df["has_usdt"], errors="coerce").fillna(1).to_numpy(dtype=np.int64)
    else:
        has_usdt_arr = np.ones(n, dtype=np.int64)
    _, u_codes = np.unique(has_usdt_arr, return_inverse=True)
    n_b = int(band_codes.max(initial=0)) + 1
    n_u = int(u_codes.max(initial=0)) + 1
    combined = (y_codes * n_b + band_codes) * n_u + u_codes
    _, stratum_ids = np.unique(combined, return_inverse=True)
    n_strata = int(stratum_ids.max(initial=-1)) + 1

    group_codes, _ = pd.factorize(groups, sort=False)
    group_counts = np.bincount(group_codes)
    is_multi = group_counts[group_codes] > 1

    rng = np.random.default_rng(seed)
    fold_stratum_counts = np.zeros((k_folds, n_strata), dtype=np.int64)
    fold_totals = np.zeros(k_folds, dtype=np.int64)
    folds = np.empty(n, dtype=int)

    # Multi-row groups (e.g., seeded laundering clusters) must stay intact; balance greedily first
    multi_rows = np.flatnonzero(is_multi)
    if multi_rows.size > 0:
        multi_group_map: dict[int, list[int]] = {}
        for idx in multi_rows.tolist():
            multi_group_map.setdefault(int(group_codes[idx]), []).append(idx)
        multi_keys = list(multi_group_map.keys())
        rng.shuffle(multi_keys)

        multi_info: list[tuple[int, int, int]] = []
        for g_code in multi_keys:
            idxs = multi_group_map[g_code]
            dom_st = int(np.argmax(np.bincount(stratum_ids[idxs], minlength=n_strata)))
            multi_info.append((dom_st, -len(idxs), g_code))
        multi_info.sort(key=lambda item: (item[0], item[1]))

        for dom_st, _, g_code in multi_info:
            idxs = multi_group_map[g_code]
            best_fold = min(
                range(k_folds),
                key=lambda f: (int(fold_stratum_counts[f, dom_st]), int(fold_totals[f])),
            )
            folds[idxs] = best_fold
            st_counts = np.bincount(stratum_ids[idxs], minlength=n_strata)
            fold_stratum_counts[best_fold] += st_counts
            fold_totals[best_fold] += len(idxs)

    # Singleton groups cannot leak across folds; distribute per stratum in C-speed slices
    single_rows = np.flatnonzero(~is_multi)
    if single_rows.size > 0:
        single_strata = stratum_ids[single_rows]
        for st in range(n_strata):
            st_rows = single_rows[single_strata == st]
            if st_rows.size == 0:
                continue
            rng.shuffle(st_rows)
            pos = 0
            # Water-fill any deficit left by multi-row groups so folds equalize in <= k_folds steps
            order = sorted(range(k_folds), key=lambda f: (int(fold_stratum_counts[f, st]), int(fold_totals[f])))
            for level in range(1, k_folds):
                target = int(fold_stratum_counts[order[level], st])
                for f in order[:level]:
                    need = target - int(fold_stratum_counts[f, st])
                    if need > 0 and pos < st_rows.size:
                        take = min(need, st_rows.size - pos)
                        folds[st_rows[pos : pos + take]] = f
                        fold_stratum_counts[f, st] += take
                        fold_totals[f] += take
                        pos += take
                if pos >= st_rows.size:
                    break
            if pos < st_rows.size:
                rem = st_rows[pos:]
                rr_order = sorted(range(k_folds), key=lambda f: (int(fold_stratum_counts[f, st]), int(fold_totals[f])))
                for offset, f in enumerate(rr_order):
                    sl = rem[offset::k_folds]
                    if sl.size > 0:
                        folds[sl] = f
                        fold_stratum_counts[f, st] += sl.size
                        fold_totals[f] += sl.size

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
    valid_clause = "WHERE COALESCE(is_valid_for_features, TRUE)" if "is_valid_for_features" in table_cols else ""
    con = duckdb.connect(database=":memory:")
    try:
        con.execute("SET preserve_insertion_order = false")
        con.register("stl_wallets", df[["wallet_address"]].drop_duplicates())
        escaped = str(clean_path).replace("'", "''")
        ts_df = con.execute(
            f"""
            WITH tx AS (
                SELECT from_address, to_address, EPOCH(block_timestamp) AS ts
                FROM read_parquet('{escaped}')
                {valid_clause}
            ),
            ev AS (
                SELECT t.from_address AS wallet_address, t.ts
                FROM tx t
                INNER JOIN stl_wallets w ON t.from_address = w.wallet_address
                UNION ALL
                SELECT t.to_address AS wallet_address, t.ts
                FROM tx t
                INNER JOIN stl_wallets w ON t.to_address = w.wallet_address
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
    ts_map = ts_df.set_index("wallet_address")["first_tx_ts"]
    out = df.copy(deep=False)
    out["first_tx_ts"] = out["wallet_address"].map(ts_map).to_numpy(dtype=float)
    return out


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
