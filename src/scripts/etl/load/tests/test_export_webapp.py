"""Tests for src/scripts/etl/load/export_webapp.py."""

from __future__ import annotations

import json
import math
from pathlib import Path

import duckdb
import pytest

from src.scripts.etl.load.export_webapp import export_webapp_bundle
from src.scripts.statistical_learning.combined.main import (
    predict_combined_score,
    predict_combined_tier,
)


def _make_synthetic_snapshot(snapshot_dir: Path) -> None:
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    try:
        con.execute(
            f"""
            COPY (
                SELECT * FROM (VALUES
                    ('T_ILLICIT_1', 'illicit', NULL::SMALLINT, 'T_ILLICIT_1', 1, 25::BIGINT, 20::BIGINT, 5::BIGINT, 1000.0::DOUBLE, 1.0::DOUBLE, 120.0::DOUBLE, 0.98::DOUBLE, 0.85::DOUBLE, 0.85::DOUBLE, 3::BIGINT, 4::BIGINT, 1.33::DOUBLE, 0.02::DOUBLE, 0.6::DOUBLE, 0.1::DOUBLE, ln(26.0), ln(1001.0), ln(2.0), ln(1.1), ln(1.1), ln(121.0), true, true, true, true, true, 1.0::DOUBLE, '1.0', 1.0::DOUBLE, 1.0::DOUBLE, 1.0::DOUBLE),
                    ('T_SUSP_2', 'suspicious', 2::SMALLINT, 'T_ILLICIT_1', 1, 3::BIGINT, 3::BIGINT, 0::BIGINT, 50.0::DOUBLE, 10.0::DOUBLE, NULL::DOUBLE, NULL::DOUBLE, NULL::DOUBLE, 0.2::DOUBLE, 1::BIGINT, 2::BIGINT, 2.0::DOUBLE, 0.5::DOUBLE, NULL::DOUBLE, 2.5::DOUBLE, ln(4.0), ln(51.0), ln(11.0), ln(3.5), NULL::DOUBLE, NULL::DOUBLE, false, false, false, true, false, 0.0::DOUBLE, '0.0', 0.0::DOUBLE, 0.0::DOUBLE, 0.0::DOUBLE),
                    ('T_LICIT_3', 'licit', NULL::SMALLINT, NULL::VARCHAR, 0, 1::BIGINT, 0::BIGINT, 1::BIGINT, 0.0::DOUBLE, 0.0::DOUBLE, NULL::DOUBLE, NULL::DOUBLE, NULL::DOUBLE, NULL::DOUBLE, 0::BIGINT, 1::BIGINT, NULL::DOUBLE, NULL::DOUBLE, NULL::DOUBLE, NULL::DOUBLE, ln(2.0), 0.0::DOUBLE, 0.0::DOUBLE, NULL::DOUBLE, NULL::DOUBLE, NULL::DOUBLE, false, false, false, false, false, 0.0::DOUBLE, '0.0', 0.0::DOUBLE, 0.0::DOUBLE, 0.0::DOUBLE)
                ) AS t(
                    wallet_address, wallet_class, min_hop_level, primary_seed_address, seed_count,
                    total_tx_count, usdt_tx_count, trx_tx_count_excl_4444, usdt_volume, tx_lifetime_days,
                    min_passthrough_sec_usdt, in_out_vol_ratio_usdt, burst_ratio_usdt, burst_ratio_usdt_any,
                    in_degree_usdt, out_degree_usdt, fan_out_in_ratio_usdt, amount_cv_usdt, jaccard_index, cv_delta_t_all,
                    log1p_total_tx_count, log1p_usdt_volume, log1p_tx_lifetime_days, log1p_cv_delta_t_all, log1p_cv_delta_t_out, log1p_min_passthrough_sec_usdt,
                    elig_h1, elig_h2_ge5, elig_h4, elig_h6_all, elig_h6_out,
                    h1_pass_15m, h1_pass_15m_exact, h2_pass_ge5, h4_pass, h6_pass_all
                )
            ) TO '{snapshot_dir}/wallet_features.parquet' (FORMAT PARQUET)
            """
        )
        con.execute(
            f"""
            COPY (
                SELECT * FROM (VALUES
                    ('T_ILLICIT_1', TIMESTAMP '2026-11-01 00:00:00+00'),
                    ('T_SUSP_2', NULL::TIMESTAMPTZ),
                    ('T_LICIT_3', NULL::TIMESTAMPTZ)
                ) AS c(wallet_address, blacklisted_utc)
            ) TO '{snapshot_dir}/cohort_wallet.parquet' (FORMAT PARQUET)
            """
        )
    finally:
        con.close()


def _combined_config() -> dict[str, object]:
    return {
        "intercept": -5.0,
        "activity_weights": {"tx_0_1": -0.2, "tx_2_4": 0.1, "tx_5_19": 0.2, "tx_20_plus": 0.5},
        "components": {
            "h1": {
                "enabled": True,
                "variable": "avg_hold_time_prop",
                "sign": ">=",
                "cutoff": 100.0,
                "weight": 1.2,
            },
            "h3": {
                "enabled": True,
                "kind": "lifetime_topology_proxy",
                "not_s3": True,
                "variable": "in_degree_usdt",
                "bands": {
                    "tx_0_1": {"variable": "in_degree_usdt", "sign": ">=", "cutoff": 1.0, "weight": 0.0},
                    "tx_2_4": {"variable": "in_degree_usdt", "sign": ">=", "cutoff": 1.0, "weight": 0.1},
                    "tx_5_19": {"variable": "in_degree_usdt", "sign": ">=", "cutoff": 2.0, "weight": 0.2},
                    "tx_20_plus": {"variable": "in_degree_usdt", "sign": ">=", "cutoff": 3.0, "weight": 0.8},
                },
            },
            "h2_burst": {
                "enabled": True,
                "variable": "burst_ratio_usdt",
                "sign": ">=",
                "cutoff": 0.5,
                "weight": 0.2,
            },
            "h2_short_lifetime": {
                "enabled": True,
                "variable": "log1p_tx_lifetime_days",
                "bands": ["tx_5_19", "tx_20_plus"],
                "sign": "<=",
                "cutoff": 1.5,
                "weight": 0.15,
            },
            "h4_gas_overlap": {
                "enabled": True,
                "variable": "jaccard_index",
                "sign": ">",
                "cutoff": 0.0,
                "weight": 0.3,
            },
            "h6_band_cv": {
                "enabled": True,
                "variable": "log1p_cv_delta_t_all",
                "low_bands": ["tx_2_4", "tx_5_19"],
                "high_band": "tx_20_plus",
                "low_cutoff": 1.0,
                "high_cutoff": 0.8,
                "weight": 0.25,
            },
            "h5": {"in_model": False, "rule": "h5_proximity_le2", "variable": "graph_distance_hops", "cutoff_hops": 2},
        },
        "platt_calibration": {"slope": 1.1, "intercept": -0.2},
        "operating_points": {
            "high": {"threshold": 0.5},
            "medium": {"threshold": 0.25},
            "low": {"threshold": 0.1},
        },
    }


def _make_native_h1_snapshot(snapshot_dir: Path) -> None:
    """Create the synthetic snapshot with ETL-promoted avg_hold_time_prop."""
    _make_synthetic_snapshot(snapshot_dir)
    features = snapshot_dir / "wallet_features.parquet"
    tmp = snapshot_dir / "wallet_features_native_h1.tmp.parquet"
    con = duckdb.connect()
    try:
        con.execute(
            f"""
            COPY (
                SELECT *,
                    CASE wallet_address
                        WHEN 'T_ILLICIT_1' THEN 10000.0::DOUBLE
                        WHEN 'T_SUSP_2' THEN 50.0::DOUBLE
                        ELSE NULL::DOUBLE
                    END AS avg_hold_time_prop
                FROM read_parquet('{features}')
            ) TO '{tmp}' (FORMAT PARQUET)
            """
        )
    finally:
        con.close()
    tmp.replace(features)


def _make_hold_time(path: Path) -> None:
    con = duckdb.connect()
    try:
        con.execute(
            f"""
            COPY (
                SELECT * FROM (VALUES
                    ('T_ILLICIT_1', 10000.0::DOUBLE),
                    ('T_SUSP_2', 50.0::DOUBLE),
                    ('T_LICIT_3', NULL::DOUBLE)
                ) AS t(wallet_address, avg_hold_time_prop)
            ) TO '{path}' (FORMAT PARQUET)
            """
        )
    finally:
        con.close()


def _make_h5_distance(path: Path) -> None:
    con = duckdb.connect()
    try:
        con.execute(
            f"""
            COPY (
                SELECT * FROM (VALUES
                    ('T_ILLICIT_1', 2),
                    ('T_SUSP_2', 3),
                    ('T_LICIT_3', NULL)
                ) AS t(wallet_address, graph_distance_hops)
            ) TO '{path}' (FORMAT PARQUET)
            """
        )
    finally:
        con.close()


def test_export_webapp_bundle_matches_combined_python_scoring(tmp_path: Path) -> None:
    snap = tmp_path / "phase1_transformed_test"
    _make_synthetic_snapshot(snap)

    cfg_path = tmp_path / "combined_score_config.json"
    cfg = _combined_config()
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

    h1_path = tmp_path / "h1_hold_time.parquet"
    _make_hold_time(h1_path)
    h5_path = tmp_path / "h5_distance.parquet"
    _make_h5_distance(h5_path)

    out_dir = tmp_path / "webapp_out"
    manifest = export_webapp_bundle(
        snapshot_dir=snap,
        out_dir=out_dir,
        combined_config_path=cfg_path,
        h1_hold_time_path=h1_path,
        h5_distance_path=h5_path,
        file_format="parquet",
    )

    assert manifest["files"]["wallet_serving.parquet"]["rows"] == 3
    assert manifest["combined_config"] == cfg_path.name
    assert verify_manifest_files(out_dir, manifest)

    con = duckdb.connect()
    try:
        rows = con.execute(
            f"SELECT * FROM read_parquet('{out_dir}/wallet_serving.parquet') ORDER BY address"
        ).fetchall()
        cols = [d[0] for d in con.description]
    finally:
        con.close()

    assert "h1_pass_15m_exact" not in cols
    for expected_col in (
        "avg_hold_time_prop",
        "risk_score",
        "risk_tier",
        "combined_h2_burst_pass",
        "combined_h2_short_lifetime_pass",
        "combined_h4_gas_overlap_pass",
        "combined_h6_band_cv_pass",
        "hong_h1_long_hold_pass",
        "hong_h3_lifetime_proxy",
        "graph_distance_hops",
        "h5_proximity_le2",
    ):
        assert expected_col in cols

    by_addr = {dict(zip(cols, r))["address"]: dict(zip(cols, r)) for r in rows}
    assert by_addr["T_ILLICIT_1"]["avg_hold_time_prop"] == pytest.approx(10000.0)
    assert by_addr["T_LICIT_3"]["avg_hold_time_prop"] is None
    assert by_addr["T_ILLICIT_1"]["h5_proximity_le2"] is True
    assert by_addr["T_SUSP_2"]["h5_proximity_le2"] is False
    assert by_addr["T_LICIT_3"]["h5_proximity_le2"] is None

    for addr, row in by_addr.items():
        expected = predict_combined_score(row, cfg)
        assert math.isclose(row["risk_score"], expected, rel_tol=1e-9, abs_tol=1e-12), addr
        assert row["risk_tier"] == predict_combined_tier(expected, cfg), addr


def test_export_webapp_bundle_uses_native_wallet_features_h1(tmp_path: Path) -> None:
    snap = tmp_path / "phase1_transformed_test"
    _make_native_h1_snapshot(snap)
    cfg_path = tmp_path / "combined_score_config.json"
    cfg = _combined_config()
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

    out_dir = tmp_path / "webapp_out_native"
    manifest = export_webapp_bundle(
        snapshot_dir=snap,
        out_dir=out_dir,
        combined_config_path=cfg_path,
        h1_hold_time_path=None,
        file_format="parquet",
    )
    assert manifest["h1_source"] == "wallet_features.avg_hold_time_prop"

    con = duckdb.connect()
    try:
        rows = con.execute(
            f"SELECT * FROM read_parquet('{out_dir}/wallet_serving.parquet') ORDER BY address"
        ).fetchall()
        cols = [d[0] for d in con.description]
    finally:
        con.close()
    by_addr = {dict(zip(cols, r))["address"]: dict(zip(cols, r)) for r in rows}
    assert by_addr["T_ILLICIT_1"]["avg_hold_time_prop"] == pytest.approx(10000.0)
    assert by_addr["T_ILLICIT_1"]["hong_h1_long_hold_pass"] is True
    assert by_addr["T_LICIT_3"]["hong_h1_long_hold_pass"] is False
    for addr, row in by_addr.items():
        expected = predict_combined_score(row, cfg)
        assert math.isclose(row["risk_score"], expected, rel_tol=1e-9, abs_tol=1e-12), addr


def verify_manifest_files(out_dir: Path, manifest: dict[str, object]) -> bool:
    files = manifest["files"]
    assert isinstance(files, dict)
    assert "wallet_serving.parquet" in files
    assert "wallet_serving.sql" in files
    assert "README.md" in files
    assert (out_dir / "manifest.json").is_file()
    assert all((out_dir / name).is_file() for name in files)
    return True
