"""DuckDB imperative shell for building, persisting, and sampling matched cohorts.


Reads frozen transformed Parquet snapshots (`TransformedSnapshot`) and never
touches L0 mirror tables (`illicit.*`, `licit.*`). Uses portable MD5 digest
ordering (`md5(key || ':' || seed)`) rather than DuckDB's version-dependent
`hash()` function so draws are bit-identical across platforms and upgrades.
"""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from src.scripts.config import BANNED_ANALYSIS_COLUMNS, COHORT_ORDER
from src.scripts.eda._shared.snapshot_io import (
    TransformedSnapshot,
    WalletSample,
    open_snapshot_duckdb,
)
from src.scripts.hypothesis_testing.resampling.design import (
    SamplingDesign,
    StratumQuota,
    allocate_cem_quotas,
    compute_cluster_sampling_weight,
    validate_sample_budget,
)
from src.scripts.hypothesis_testing.resampling.strata import (
    sql_activity_band_case,
    sql_has_usdt_expr,
    sql_stratum_key_expr,
)
from src.scripts.hypothesis_testing.shared.proportions import resolve_ht_output_dir
from src.scripts.hypothesis_testing.shared.sampling import Sampler, SampleRequest

RESAMPLING_EXTRA_COLUMNS: tuple[str, ...] = (
    "activity_band",
    "has_usdt",
    "stratum_key",
    "sampling_weight",
)
MATCHED_PARQUET_NAME = "matched_cohort.parquet"
MANIFEST_NAME = "sampling_manifest.json"
NFLOW_NAME = "nflow.csv"


@dataclass(frozen=True)
class MatchedCohort:
    """Materialized tripartite matched cohort with provenance manifest and n-flow."""

    wallets: pd.DataFrame
    snapshot_id: str
    design: SamplingDesign
    quotas: tuple[StratumQuota, ...]
    nflow: pd.DataFrame
    manifest: Mapping[str, Any]


def _analytical_wallet_columns(
    snapshot: TransformedSnapshot,
    conn: duckdb.DuckDBPyConnection,
) -> tuple[str, ...]:
    """Return all hygiene-validated analytical columns of ``wallet_features``."""
    declared = list(snapshot.table_columns.get("wallet_features", ()))
    if not declared:
        desc = conn.execute("DESCRIBE wallet_features").fetch_df()
        declared = [str(c) for c in desc["column_name"].tolist()]
    candidates = [
        c
        for c in declared
        if c not in BANNED_ANALYSIS_COLUMNS and not c.endswith("_exact")
    ]
    for required in ("wallet_address", "wallet_class", "total_tx_count", "usdt_tx_count"):
        if required not in candidates:
            raise ValueError(
                f"wallet_features in snapshot {snapshot.snapshot_id!r} missing required "
                f"resampling column {required!r}."
            )
    return snapshot.validate_columns("wallet_features", candidates)


def build_matched_cohort(
    snapshot: TransformedSnapshot,
    design: SamplingDesign | None = None,
    *,
    threads: int | None = None,
) -> MatchedCohort:
    """Construct the tripartite matched cohort from a frozen transformed snapshot."""
    if design is None:
        design = SamplingDesign()
    band_sql = sql_activity_band_case("total_tx_count")
    usdt_sql = sql_has_usdt_expr("usdt_tx_count")
    key_sql = sql_stratum_key_expr("total_tx_count", "usdt_tx_count")
    tx_gate_sql = f"COALESCE(total_tx_count, 0) >= {int(design.min_tx_count)}"

    conn = open_snapshot_duckdb(snapshot, threads=threads)
    try:
        base_cols = _analytical_wallet_columns(snapshot, conn)
        select_cols_sql = ", ".join(f"wf.{c}" for c in base_cols)

        # 1. Full-universe n-flow baseline across all 4 canonical cohorts.
        univ_df = conn.execute(
            f"""
            SELECT
                wallet_class,
                COUNT(*)::BIGINT AS n_universe,
                COUNT(*) FILTER (WHERE {tx_gate_sql})::BIGINT AS n_after_tx_gate
            FROM wallet_features
            GROUP BY wallet_class
            """
        ).fetch_df()
        univ_map: dict[str, tuple[int, int]] = {c: (0, 0) for c in COHORT_ORDER}
        for row in univ_df.itertuples(index=False):
            univ_map[str(row.wallet_class)] = (int(row.n_universe), int(row.n_after_tx_gate))

        # 2. Exact 2D stratum counts for illicit & licit after explicit min_tx_count gate.
        strata_df = conn.execute(
            f"""
            SELECT
                {key_sql} AS stratum_key,
                COUNT(*) FILTER (WHERE wallet_class = 'illicit')::BIGINT AS n_illicit,
                COUNT(*) FILTER (WHERE wallet_class = 'licit')::BIGINT AS n_licit
            FROM wallet_features
            WHERE wallet_class IN ('illicit', 'licit') AND ({tx_gate_sql})
            GROUP BY 1
            """
        ).fetch_df()
        il_counts = {str(r.stratum_key): int(r.n_illicit) for r in strata_df.itertuples(index=False)}
        li_counts = {str(r.stratum_key): int(r.n_licit) for r in strata_df.itertuples(index=False)}
        quotas = allocate_cem_quotas(il_counts, li_counts, design)

        # 3. Suspicious seed-cluster inventory & deterministic whole-seed selection.
        has_seed_col = "primary_seed_address" in base_cols
        if has_seed_col:
            seed_summary = conn.execute(
                f"""
                WITH susp AS (
                    SELECT primary_seed_address
                    FROM wallet_features
                    WHERE wallet_class = 'suspicious' AND ({tx_gate_sql})
                ),
                by_seed AS (
                    SELECT primary_seed_address, COUNT(*)::BIGINT AS sz
                    FROM susp
                    WHERE primary_seed_address IS NOT NULL
                    GROUP BY primary_seed_address
                )
                SELECT
                    (SELECT COUNT(*) FROM susp WHERE primary_seed_address IS NULL)::BIGINT AS n_null_seed_wallets,
                    COUNT(*)::BIGINT AS n_total_seeds,
                    COALESCE(SUM(sz), 0)::BIGINT AS n_seeded_wallets,
                    COUNT(*) FILTER (WHERE sz <= {int(design.max_cluster_size)})::BIGINT AS n_eligible_seeds,
                    COALESCE(SUM(sz) FILTER (WHERE sz <= {int(design.max_cluster_size)}), 0)::BIGINT AS n_eligible_wallets,
                    COUNT(*) FILTER (WHERE sz > {int(design.max_cluster_size)})::BIGINT AS n_mega_seeds,
                    COALESCE(SUM(sz) FILTER (WHERE sz > {int(design.max_cluster_size)}), 0)::BIGINT AS n_mega_wallets
                FROM by_seed
                """
            ).fetch_df().iloc[0]
            n_null_seed_wallets = int(seed_summary["n_null_seed_wallets"])
            n_total_seeds = int(seed_summary["n_total_seeds"])
            n_eligible_seeds = int(seed_summary["n_eligible_seeds"])
            n_eligible_seed_wallets = int(seed_summary["n_eligible_wallets"])
            n_mega_seeds = int(seed_summary["n_mega_seeds"])
            n_mega_wallets = int(seed_summary["n_mega_wallets"])
            n_drawn_seeds = min(int(design.n_suspicious_seeds), n_eligible_seeds) if design.n_suspicious_seeds > 0 else 0
        else:
            n_null_seed_wallets = 0
            n_total_seeds = 0
            n_eligible_seeds = 0
            n_eligible_seed_wallets = 0
            n_mega_seeds = 0
            n_mega_wallets = 0
            n_drawn_seeds = 0

        susp_weight = compute_cluster_sampling_weight(n_eligible_seeds, n_drawn_seeds)

        # Register CEM quota table in DuckDB for single-pass exact draw.
        quota_frame = pd.DataFrame(
            [
                {
                    "stratum_key": q.stratum_key,
                    "n_licit_target": q.n_licit_target,
                    "weight_illicit": q.weight_illicit,
                    "weight_licit": q.weight_licit,
                }
                for q in quotas
            ]
        )
        conn.register("_cem_quotas", quota_frame)

        susp_union_sql = ""
        if n_drawn_seeds > 0:
            susp_union_sql = f"""
            UNION ALL
            SELECT
                {select_cols_sql},
                {band_sql} AS activity_band,
                {usdt_sql} AS has_usdt,
                {key_sql} AS stratum_key,
                CAST({susp_weight!r} AS DOUBLE) AS sampling_weight
            FROM wallet_features wf
            JOIN (
                SELECT primary_seed_address
                FROM (
                    SELECT
                        primary_seed_address,
                        ROW_NUMBER() OVER (
                            ORDER BY md5(primary_seed_address || ':{int(design.seed)}'), primary_seed_address
                        ) AS _seed_rk
                    FROM (
                        SELECT
                            primary_seed_address,
                            COUNT(*)::BIGINT AS _sz
                        FROM wallet_features
                        WHERE wallet_class = 'suspicious'
                          AND ({tx_gate_sql})
                          AND primary_seed_address IS NOT NULL
                        GROUP BY primary_seed_address
                    )
                    -- Filter out mega-clusters BEFORE assigning seed rank so all n_drawn_seeds slots are filled
                    WHERE _sz <= {int(design.max_cluster_size)}
                )
                WHERE _seed_rk <= {n_drawn_seeds}
            ) _sel_seeds
              ON wf.primary_seed_address = _sel_seeds.primary_seed_address
            WHERE wf.wallet_class = 'suspicious' AND ({tx_gate_sql})
            """

        draw_sql = f"""
        WITH illicit_draw AS (
            SELECT
                {select_cols_sql},
                {band_sql} AS activity_band,
                {usdt_sql} AS has_usdt,
                {key_sql} AS stratum_key,
                q.weight_illicit AS sampling_weight
            FROM wallet_features wf
            JOIN _cem_quotas q ON ({key_sql}) = q.stratum_key
            WHERE wf.wallet_class = 'illicit' AND ({tx_gate_sql})
        ),
        licit_ranked AS (
            SELECT
                {select_cols_sql},
                {band_sql} AS activity_band,
                {usdt_sql} AS has_usdt,
                {key_sql} AS stratum_key,
                ROW_NUMBER() OVER (
                    PARTITION BY {key_sql}
                    ORDER BY md5(wf.wallet_address || ':{int(design.seed)}'), wf.wallet_address
                ) AS _rk
            FROM wallet_features wf
            WHERE wf.wallet_class = 'licit' AND ({tx_gate_sql})
        ),
        licit_draw AS (
            SELECT
                {", ".join(f"lr.{c}" for c in base_cols)},
                lr.activity_band,
                lr.has_usdt,
                lr.stratum_key,
                q.weight_licit AS sampling_weight
            FROM licit_ranked lr
            JOIN _cem_quotas q ON lr.stratum_key = q.stratum_key
            WHERE lr._rk <= q.n_licit_target
        )
        SELECT * FROM illicit_draw
        UNION ALL
        SELECT * FROM licit_draw
        {susp_union_sql}
        ORDER BY wallet_class, wallet_address
        """

        # Pre-check row count before materializing into pandas.
        total_rows = int(conn.execute(f"SELECT COUNT(*) FROM ({draw_sql})").fetchone()[0])
        validate_sample_budget(total_rows, design)
        wallets_df = conn.execute(draw_sql).fetch_df()

        # Verify whole-seed integrity: zero partial suspicious seeds allowed.
        if n_drawn_seeds > 0:
            conn.register("_drawn_wallets", wallets_df[["wallet_address", "wallet_class", "primary_seed_address"]])
            partial_seeds = int(
                conn.execute(
                    f"""
                    WITH drawn_counts AS (
                        SELECT primary_seed_address, COUNT(*)::BIGINT AS n_drawn
                        FROM _drawn_wallets
                        WHERE wallet_class = 'suspicious'
                        GROUP BY primary_seed_address
                    ),
                    pop_counts AS (
                        SELECT primary_seed_address, COUNT(*)::BIGINT AS n_pop
                        FROM wallet_features
                        WHERE wallet_class = 'suspicious' AND ({tx_gate_sql})
                        GROUP BY primary_seed_address
                    )
                    SELECT COUNT(*)
                    FROM drawn_counts d
                    JOIN pop_counts p USING (primary_seed_address)
                    WHERE d.n_drawn != p.n_pop
                    """
                ).fetchone()[0]
            )
            if partial_seeds != 0:
                raise AssertionError(
                    f"Seed-cluster integrity violation: {partial_seeds} seeds were partially sampled."
                )
    finally:
        conn.close()

    # Verify exact CEM n-flow conservation.
    obs_class = wallets_df["wallet_class"].value_counts().to_dict() if not wallets_df.empty else {}
    n_il_out = int(obs_class.get("illicit", 0))
    n_li_out = int(obs_class.get("licit", 0))
    n_su_out = int(obs_class.get("suspicious", 0))
    expected_il = sum(q.n_illicit_target for q in quotas)
    expected_li = sum(q.n_licit_target for q in quotas)
    if n_il_out != expected_il or n_li_out != expected_li:
        raise AssertionError(
            f"CEM quota conservation failed: illicit {n_il_out}!={expected_il}, licit {n_li_out}!={expected_li}"
        )
    if n_drawn_seeds > 0 and has_seed_col:
        obs_seeds = int(wallets_df.loc[wallets_df["wallet_class"] == "suspicious", "primary_seed_address"].nunique())
        if obs_seeds != n_drawn_seeds:
            raise AssertionError(
                f"Suspicious seed-cluster draw count mismatch: drawn {obs_seeds} != expected {n_drawn_seeds}"
            )

    nflow_df = _build_nflow_table(
        univ_map=univ_map,
        quotas=quotas,
        design=design,
        n_null_seed_wallets=n_null_seed_wallets,
        n_mega_seeds=n_mega_seeds,
        n_mega_wallets=n_mega_wallets,
        n_eligible_seeds=n_eligible_seeds,
        n_eligible_seed_wallets=n_eligible_seed_wallets,
        n_drawn_seeds=n_drawn_seeds,
        n_susp_drawn_wallets=n_su_out,
        susp_weight=susp_weight,
    )

    manifest: dict[str, Any] = {
        "source_snapshot": snapshot.snapshot_id,
        "estimand": "ATT (unweighted matched sample)",
        "method": "Tripartite: illicit 100% census + licit 2D CEM (activity_band x has_usdt) + suspicious whole-seed cluster draw",
        "hash_ordering": "md5(entity_id || ':' || seed) ASC, entity_id ASC",
        "duckdb_version": duckdb.__version__,
        **design.config_dict(),
        "cohort_counts": {
            "illicit": n_il_out,
            "licit": n_li_out,
            "suspicious": n_su_out,
            "unlabeled": 0,
        },
        "suspicious_cluster_summary": {
            "n_total_seeds": n_total_seeds,
            "n_eligible_seeds": n_eligible_seeds,
            "n_mega_seeds_excluded": n_mega_seeds,
            "n_mega_wallets_excluded": n_mega_wallets,
            "n_null_seed_wallets_excluded": n_null_seed_wallets,
            "n_sampled_seeds": n_drawn_seeds,
            "n_sampled_wallets": n_su_out,
            "cluster_sampling_weight": susp_weight,
        },
        "strata_counts": {q.stratum_key: q.to_manifest_entry() for q in quotas},
        "total_sample_size": len(wallets_df),
        "created_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }

    return MatchedCohort(
        wallets=wallets_df,
        snapshot_id=snapshot.snapshot_id,
        design=design,
        quotas=quotas,
        nflow=nflow_df,
        manifest=manifest,
    )


def _build_nflow_table(
    *,
    univ_map: Mapping[str, tuple[int, int]],
    quotas: Sequence[StratumQuota],
    design: SamplingDesign,
    n_null_seed_wallets: int,
    n_mega_seeds: int,
    n_mega_wallets: int,
    n_eligible_seeds: int,
    n_eligible_seed_wallets: int,
    n_drawn_seeds: int,
    n_susp_drawn_wallets: int,
    susp_weight: float,
) -> pd.DataFrame:
    """Build explicit wallet_class × filter n-flow table without silent drops."""
    rows: list[dict[str, Any]] = []
    for arm in COHORT_ORDER:
        n_univ, n_tx = univ_map.get(arm, (0, 0))
        rows.append(
            {
                "wallet_class": arm,
                "stage": "01_universe",
                "stratum_key": "ALL",
                "n_in": n_univ,
                "n_out": n_univ,
                "n_excluded": 0,
                "sampling_weight": 1.0,
                "note": "Frozen L3 wallet_features universe",
            }
        )
        if arm == "unlabeled":
            rows.append(
                {
                    "wallet_class": arm,
                    "stage": "02_cohort_scope",
                    "stratum_key": "ALL",
                    "n_in": n_univ,
                    "n_out": 0,
                    "n_excluded": n_univ,
                    "sampling_weight": 0.0,
                    "note": "Held out of 3-arm matched case-control design (never pooled into licit)",
                }
            )
            continue
        rows.append(
            {
                "wallet_class": arm,
                "stage": "02_min_tx_gate",
                "stratum_key": "ALL",
                "n_in": n_univ,
                "n_out": n_tx,
                "n_excluded": n_univ - n_tx,
                "sampling_weight": 1.0,
                "note": f"total_tx_count >= {design.min_tx_count}",
            }
        )

    for q in quotas:
        rows.append(
            {
                "wallet_class": "illicit",
                "stage": "03_census_2d_stratum",
                "stratum_key": q.stratum_key,
                "n_in": q.n_illicit_pop,
                "n_out": q.n_illicit_target,
                "n_excluded": 0,
                "sampling_weight": q.weight_illicit,
                "note": "100% rare-case census",
            }
        )
        note = (
            f"2D CEM capped at population ({q.n_licit_desired} desired)"
            if q.quota_capped
            else f"2D CEM ratio={design.matching_ratio:g}"
        )
        rows.append(
            {
                "wallet_class": "licit",
                "stage": "03_cem_2d_stratum",
                "stratum_key": q.stratum_key,
                "n_in": q.n_licit_pop,
                "n_out": q.n_licit_target,
                "n_excluded": q.n_licit_pop - q.n_licit_target,
                "sampling_weight": q.weight_licit,
                "note": note,
            }
        )

    _, susp_after_tx = univ_map.get("suspicious", (0, 0))
    rows.append(
        {
            "wallet_class": "suspicious",
            "stage": "03_seed_cluster_gate",
            "stratum_key": "ALL",
            "n_in": susp_after_tx,
            "n_out": n_eligible_seed_wallets,
            "n_excluded": n_null_seed_wallets + n_mega_wallets,
            "sampling_weight": 1.0,
            "note": (
                f"primary_seed_address not null (excl {n_null_seed_wallets}) & "
                f"cluster_size <= {design.max_cluster_size} (excl {n_mega_seeds} mega-seeds / {n_mega_wallets} wallets)"
            ),
        }
    )
    rows.append(
        {
            "wallet_class": "suspicious",
            "stage": "04_whole_seed_draw",
            "stratum_key": "PRIMARY_SEED_CLUSTER",
            "n_in": n_eligible_seed_wallets,
            "n_out": n_susp_drawn_wallets,
            "n_excluded": n_eligible_seed_wallets - n_susp_drawn_wallets,
            "sampling_weight": susp_weight,
            "note": f"Whole-seed draw: {n_drawn_seeds} / {n_eligible_seeds} eligible seeds (100% of wallets per drawn seed)",
        }
    )
    return pd.DataFrame(rows)


def _resolve_latest_artifact(directory: Path, stem: str, ext: str) -> Path | None:
    """Resolve the newest timestamped artifact for ``stem.ext`` (or legacy exact path)."""
    from src.scripts.output_utils import get_username

    clean_ext = ext.lstrip(".")
    user = get_username()
    user_matches = sorted(directory.glob(f"*_{user}_{stem}.{clean_ext}"))
    if user_matches:
        return user_matches[-1]
    any_matches = sorted(directory.glob(f"*_{stem}.{clean_ext}"))
    if any_matches:
        return any_matches[-1]
    legacy = directory / f"{stem}.{clean_ext}"
    return legacy if legacy.exists() else None


def write_matched_cohort(
    cohort: MatchedCohort,
    out_dir: Path | None = None,
) -> dict[str, Path]:
    """Write ``matched_cohort.parquet``, ``sampling_manifest.json``, and ``nflow.csv``."""
    from src.scripts.hypothesis_testing.shared.proportions import write_ht_csv
    from src.scripts.output_utils import (
        get_artifact_output_path,
        get_timestamp_str,
        with_user_metadata,
    )

    target = (
        Path(out_dir)
        if out_dir is not None
        else resolve_ht_output_dir("shared", stage="after_resampling")
    )
    target.mkdir(parents=True, exist_ok=True)
    ts = get_timestamp_str()
    parquet_path = get_artifact_output_path(target, "matched_cohort", "parquet", timestamp=ts)
    manifest_path = get_artifact_output_path(target, "sampling_manifest", "json", timestamp=ts)

    conn = duckdb.connect(database=":memory:")
    try:
        conn.register("_matched_cohort", cohort.wallets)
        escaped = str(parquet_path.resolve()).replace("'", "''")
        conn.execute(
            f"COPY _matched_cohort TO '{escaped}' (FORMAT PARQUET, COMPRESSION ZSTD)"
        )
    finally:
        conn.close()

    manifest_payload = with_user_metadata(dict(cohort.manifest), timestamp=ts)
    manifest_path.write_text(
        json.dumps(manifest_payload, indent=2) + "\n",
        encoding="utf-8",
    )
    nflow_path = write_ht_csv(target, "nflow", cohort.nflow)
    return {
        "parquet": parquet_path,
        "manifest": manifest_path,
        "nflow": nflow_path,
    }


def _resolve_latest_paired_artifacts(directory: Path) -> tuple[Path | None, Path | None]:
    """Resolve the newest matching ``(sampling_manifest.json, matched_cohort.parquet)`` pair."""
    mpath = _resolve_latest_artifact(directory, "sampling_manifest", "json")
    ppath = _resolve_latest_artifact(directory, "matched_cohort", "parquet")
    if mpath is None or ppath is None:
        return mpath, ppath
    m_prefix = mpath.name.removesuffix("_sampling_manifest.json")
    p_prefix = ppath.name.removesuffix("_matched_cohort.parquet")
    if m_prefix != p_prefix:
        paired_parquet = directory / f"{m_prefix}_matched_cohort.parquet"
        if paired_parquet.exists():
            return mpath, paired_parquet
    return mpath, ppath
def _manifest_matches_design(manifest: Mapping[str, Any], design: SamplingDesign) -> bool:
    cfg = design.config_dict()
    return all(manifest.get(k) == v for k, v in cfg.items())


def matched_sampler(
    *,
    design: SamplingDesign | None = None,
    cohort_dir: Path | None = None,
) -> Sampler:
    """Return a ``Sampler`` that serves ``SampleRequest`` draws from the matched cohort.

    - If ``cohort_dir`` is provided explicitly, ``sampling_manifest.json`` and
      ``matched_cohort.parquet`` in ``cohort_dir`` are required and verified
      against ``snapshot.snapshot_id`` (raising ``ValueError`` on mismatch).
    - If ``cohort_dir`` is ``None``, reuses the materialized artifact in
      ``outputs/hypothesis_testing/after_resampling/shared/`` when its snapshot
      and design parameters match; otherwise materializes ``build_matched_cohort``
      in memory so synthetic fixtures and custom seeds work without side effects.
    """
    if design is None:
        design = SamplingDesign()
    cached_cohort: dict[str, MatchedCohort] = {}

    def _draw(snapshot: TransformedSnapshot, request: SampleRequest) -> WalletSample:
        invalid_cohorts = [c for c in request.cohorts if c not in COHORT_ORDER]
        if invalid_cohorts:
            raise ValueError(f"Unknown cohorts {invalid_cohorts}; expected subset of {COHORT_ORDER}")
        requested_cohorts = tuple(dict.fromkeys(request.cohorts))

        req_cols = list(request.columns)
        for must_have in ("wallet_address", "wallet_class"):
            if must_have not in req_cols:
                req_cols.insert(0, must_have)
        validated_cols = snapshot.validate_columns("wallet_features", req_cols)

        parquet_source: Path | None = None
        seed_used = int(design.seed)

        if cohort_dir is not None:
            cdir = Path(cohort_dir)
            mpath, ppath = _resolve_latest_paired_artifacts(cdir)
            if mpath is None or ppath is None:
                raise FileNotFoundError(
                    f"Matched cohort artifacts missing in {cdir}; expected {MANIFEST_NAME} and {MATCHED_PARQUET_NAME}."
                )
            manifest = json.loads(mpath.read_text(encoding="utf-8"))
            src_snap = str(manifest.get("source_snapshot", ""))
            if src_snap != snapshot.snapshot_id:
                raise ValueError(
                    f"Matched cohort source_snapshot {src_snap!r} does not match "
                    f"analysis snapshot {snapshot.snapshot_id!r}."
                )
            parquet_source = ppath.resolve()
            seed_used = int(manifest.get("seed", design.seed))
        else:
            default_dir = resolve_ht_output_dir("shared", stage="after_resampling")
            mpath, ppath = _resolve_latest_paired_artifacts(default_dir)
            if mpath is not None and ppath is not None:
                manifest = json.loads(mpath.read_text(encoding="utf-8"))
                if (
                    str(manifest.get("source_snapshot", "")) == snapshot.snapshot_id
                    and _manifest_matches_design(manifest, design)
                ):
                    parquet_source = ppath.resolve()

        cohort_literals = ", ".join(f"'{c}'" for c in requested_cohorts)
        filter_clauses = [f"wallet_class IN ({cohort_literals})"]
        if request.where_sql and request.where_sql.strip():
            filter_clauses.append(f"({request.where_sql.strip()})")
        where_clause = " AND ".join(filter_clauses)
        select_list = ", ".join(validated_cols)

        conn = open_snapshot_duckdb(snapshot)
        try:
            # Exact full-frame eligible counts from the frozen snapshot.
            full_df = conn.execute(
                f"""
                SELECT wallet_class, COUNT(*)::BIGINT AS n_full
                FROM wallet_features
                WHERE {where_clause}
                GROUP BY wallet_class
                """
            ).fetch_df()
            full_counts: dict[str, int] = {c: 0 for c in requested_cohorts}
            for row in full_df.itertuples(index=False):
                full_counts[str(row.wallet_class)] = int(row.n_full)

            if parquet_source is not None:
                escaped = str(parquet_source).replace("'", "''")
                conn.execute(
                    f"CREATE TEMP VIEW _matched_view AS SELECT * FROM read_parquet('{escaped}')"
                )
            else:
                if snapshot.snapshot_id not in cached_cohort:
                    cached_cohort[snapshot.snapshot_id] = build_matched_cohort(snapshot, design)
                conn.register("_matched_df", cached_cohort[snapshot.snapshot_id].wallets)
                conn.execute("CREATE TEMP VIEW _matched_view AS SELECT * FROM _matched_df")

            view_cols = {row[0] for row in conn.execute("DESCRIBE _matched_view").fetchall()}
            carried = [
                c for c in RESAMPLING_EXTRA_COLUMNS
                if c in view_cols and c not in validated_cols
            ]
            select_list = ", ".join([*validated_cols, *carried])

            sampled_df = conn.execute(
                f"""
                SELECT {select_list}
                FROM _matched_view
                WHERE {where_clause}
                ORDER BY wallet_class, wallet_address
                """
            ).fetch_df()
        finally:
            conn.close()

        sample_counts: dict[str, int] = {c: 0 for c in requested_cohorts}
        if not sampled_df.empty:
            vc = sampled_df["wallet_class"].value_counts()
            for c in requested_cohorts:
                sample_counts[c] = int(vc.get(c, 0))

        weights: dict[str, float] = {
            c: (full_counts[c] / sample_counts[c]) if sample_counts[c] > 0 else 0.0
            for c in requested_cohorts
        }
        max_arm = max(sample_counts.values(), default=0)

        return WalletSample(
            wallets=sampled_df,
            snapshot_id=snapshot.snapshot_id,
            seed=seed_used,
            strata_column="wallet_class",
            illicit_census=True,
            max_per_stratum=max_arm,
            full_counts_by_stratum=full_counts,
            sample_counts_by_stratum=sample_counts,
            sampling_weights_by_stratum=weights,
            where_sql=request.where_sql,
            mode="matched",
        )

    cfg = design.config_dict()
    if cohort_dir is not None:
        cfg["cohort_dir"] = str(cohort_dir)
    return Sampler(
        name="matched",
        output_stage="after_resampling",
        draw_fn=_draw,
        config=cfg,
    )
