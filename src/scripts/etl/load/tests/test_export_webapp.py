"""Tests for src/scripts/etl/load/export_webapp.py."""

from __future__ import annotations

import json
import math
from pathlib import Path

import duckdb
import pytest

from src.scripts.etl.load.export_webapp import export_webapp_bundle
from src.scripts.statistical_learning.rule_based.model import predict_wallet_from_rule_config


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


def test_export_webapp_bundle_matches_python_scoring(tmp_path: Path) -> None:
    snap = tmp_path / "phase1_transformed_test"
    _make_synthetic_snapshot(snap)

    rule_cfg_path = tmp_path / "rule_config.json"
    rule_cfg = {
        "thresholds": {
            "burst_threshold": 0.5,
            "lifetime_threshold_ge5": 1.5,
            "gas_jaccard_threshold": 0.0,
            "cv_dt_threshold_low": 1.0,
            "cv_dt_threshold_high": 0.8,
        },
        "weights": {
            "rule_h2_burst": 0.38,
            "rule_h2_short_lifetime_ge5": 0.23,
            "rule_h4_gas_overlap": 0.61,
            "rule_h6_band_cv_delta_t": 0.43,
        },
        "intercept": -5.7,
        "platt_calibration": {"slope": 0.76, "intercept": -1.37},
    }
    rule_cfg_path.write_text(json.dumps(rule_cfg), encoding="utf-8")

    out_dir = tmp_path / "webapp_out"
    manifest = export_webapp_bundle(
        snapshot_dir=snap,
        out_dir=out_dir,
        rule_config_path=rule_cfg_path,
        file_format="parquet",
    )

    assert manifest["files"]["wallet_serving.parquet"]["rows"] == 3
    assert (out_dir / "wallet_serving.sql").is_file()
    assert (out_dir / "manifest.json").is_file()
    assert (out_dir / "README.md").is_file()

    con = duckdb.connect()
    try:
        rows = con.execute(
            f"SELECT * FROM read_parquet('{out_dir}/wallet_serving.parquet') ORDER BY address"
        ).fetchall()
        cols = [d[0] for d in con.description]
    finally:
        con.close()

    assert "h1_pass_15m_exact" not in cols
    by_addr = {dict(zip(cols, r))["address"]: dict(zip(cols, r)) for r in rows}

    assert by_addr["T_ILLICIT_1"]["s5_score"] == 10.0
    assert by_addr["T_ILLICIT_1"]["s1_pass"] is True
    assert by_addr["T_SUSP_2"]["s5_score"] == pytest.approx(5.0)
    assert by_addr["T_LICIT_3"]["s5_score"] == 0.0

    for addr, row in by_addr.items():
        expected = predict_wallet_from_rule_config(row, rule_cfg)
        assert math.isclose(row["risk_score"], expected, rel_tol=1e-9, abs_tol=1e-12), addr
