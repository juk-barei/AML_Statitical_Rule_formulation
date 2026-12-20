"""Report and visualization generator for capped vs. full & parallelism benchmarks."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

STAGE_SUBPARTS: dict[str, tuple[str, ...]] = {
    "eda": ("univariate", "bivariate", "multivariate", "additional"),
    "ht": ("h2", "h4", "h6"),
    "stl": ("rule_based", "ml"),
}

STAGE_LABELS: dict[str, str] = {
    "eda": "EDA",
    "ht": "Hypothesis Testing",
    "stl": "Statistical Learning",
}


def record_key(stage: str, subpart: str, mode: str, n_jobs: int = 1) -> str:
    return f"{stage}:{subpart}:{mode}:j{n_jobs}"


def _fmt_num(val: float | None, suffix: str = "", decimals: int = 2) -> str:
    if val is None:
        return "—"
    return f"{val:.{decimals}f}{suffix}"


def _ratio(full_val: float | None, capped_val: float | None) -> float | None:
    if full_val is None or capped_val is None or capped_val <= 0:
        return None
    return full_val / capped_val


def _find_latest_record(records: dict[str, dict[str, Any]], stage: str, subpart: str, mode: str) -> dict[str, Any] | None:
    """Return the most recent ``ok`` record matching (stage, subpart, mode) across any n_jobs."""
    matches = [
        rec
        for rec in records.values()
        if rec.get("status") == "ok"
        and rec.get("stage") == stage
        and rec.get("subpart") == subpart
        and rec.get("mode") == mode
    ]
    if not matches:
        return None
    matches.sort(key=lambda r: str(r.get("recorded_at", "")))
    return matches[-1]


def build_comparison_rows(records: dict[str, dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Build subpart rows, stage summary rows, and overall summary from saved records."""
    subpart_rows: list[dict[str, Any]] = []
    stage_rows: list[dict[str, Any]] = []

    for stage, subparts in STAGE_SUBPARTS.items():
        stage_capped_time = 0.0
        stage_full_time = 0.0
        stage_capped_rss: list[float] = []
        stage_full_rss: list[float] = []
        has_capped = False
        has_full = False

        for subpart in subparts:
            c_rec = _find_latest_record(records, stage, subpart, "capped")
            f_rec = _find_latest_record(records, stage, subpart, "full")

            c_time = c_rec["wall_time_s"] if c_rec else None
            f_time = f_rec["wall_time_s"] if f_rec else None
            c_cpu = c_rec.get("cpu_time_s") if c_rec else None
            f_cpu = f_rec.get("cpu_time_s") if f_rec else None
            c_rss = c_rec["peak_rss_mb"] if c_rec else None
            f_rss = f_rec["peak_rss_mb"] if f_rec else None
            c_heap = c_rec.get("peak_heap_mb") if c_rec else None
            f_heap = f_rec.get("peak_heap_mb") if f_rec else None
            c_swap = c_rec.get("swap_delta_mb") if c_rec else None
            f_swap = f_rec.get("swap_delta_mb") if f_rec else None
            c_jobs = c_rec.get("n_jobs", 1) if c_rec else None
            f_jobs = f_rec.get("n_jobs", 1) if f_rec else None

            if c_time is not None:
                stage_capped_time += c_time
                has_capped = True
            if f_time is not None:
                stage_full_time += f_time
                has_full = True
            if c_rss is not None:
                stage_capped_rss.append(c_rss)
            if f_rss is not None:
                stage_full_rss.append(f_rss)

            subpart_rows.append(
                {
                    "level": "subpart",
                    "stage": stage,
                    "subpart": subpart,
                    "capped_n_jobs": c_jobs,
                    "full_n_jobs": f_jobs,
                    "capped_time_s": c_time,
                    "full_time_s": f_time,
                    "time_ratio": _ratio(f_time, c_time),
                    "capped_cpu_time_s": c_cpu,
                    "full_cpu_time_s": f_cpu,
                    "capped_peak_rss_mb": c_rss,
                    "full_peak_rss_mb": f_rss,
                    "rss_ratio": _ratio(f_rss, c_rss),
                    "capped_swap_delta_mb": c_swap,
                    "full_swap_delta_mb": f_swap,
                    "capped_peak_heap_mb": c_heap,
                    "full_peak_heap_mb": f_heap,
                }
            )

        s_c_time = stage_capped_time if has_capped else None
        s_f_time = stage_full_time if has_full else None
        s_c_rss = max(stage_capped_rss) if stage_capped_rss else None
        s_f_rss = max(stage_full_rss) if stage_full_rss else None

        stage_rows.append(
            {
                "level": "stage",
                "stage": stage,
                "subpart": "ALL",
                "capped_n_jobs": None,
                "full_n_jobs": None,
                "capped_time_s": s_c_time,
                "full_time_s": s_f_time,
                "time_ratio": _ratio(s_f_time, s_c_time),
                "capped_peak_rss_mb": s_c_rss,
                "full_peak_rss_mb": s_f_rss,
                "rss_ratio": _ratio(s_f_rss, s_c_rss),
            }
        )

    tot_c_time = sum(r["capped_time_s"] for r in stage_rows if r["capped_time_s"] is not None) if any(
        r["capped_time_s"] is not None for r in stage_rows
    ) else None
    tot_f_time = sum(r["full_time_s"] for r in stage_rows if r["full_time_s"] is not None) if any(
        r["full_time_s"] is not None for r in stage_rows
    ) else None
    tot_c_rss = max((r["capped_peak_rss_mb"] for r in stage_rows if r["capped_peak_rss_mb"] is not None), default=None)
    tot_f_rss = max((r["full_peak_rss_mb"] for r in stage_rows if r["full_peak_rss_mb"] is not None), default=None)

    overview = {
        "level": "overview",
        "stage": "ALL",
        "subpart": "ALL",
        "capped_time_s": tot_c_time,
        "full_time_s": tot_f_time,
        "time_ratio": _ratio(tot_f_time, tot_c_time),
        "capped_peak_rss_mb": tot_c_rss,
        "full_peak_rss_mb": tot_f_rss,
        "rss_ratio": _ratio(tot_f_rss, tot_c_rss),
    }
    return subpart_rows, stage_rows, overview


def write_csv_report(
    out_path: Path,
    subpart_rows: list[dict[str, Any]],
    stage_rows: list[dict[str, Any]],
    overview: dict[str, Any],
    *,
    timestamp: str | None = None,
    overwrite: bool = False,
) -> None:
    from src.scripts.output_utils import append_csv_rows

    fieldnames = (
        "level",
        "stage",
        "subpart",
        "capped_n_jobs",
        "full_n_jobs",
        "capped_time_s",
        "full_time_s",
        "time_ratio",
        "capped_cpu_time_s",
        "full_cpu_time_s",
        "capped_peak_rss_mb",
        "full_peak_rss_mb",
        "rss_ratio",
        "capped_swap_delta_mb",
        "full_swap_delta_mb",
        "capped_peak_heap_mb",
        "full_peak_heap_mb",
    )
    all_rows = [{k: row.get(k, "") for k in fieldnames} for row in (overview, *stage_rows, *subpart_rows)]
    append_csv_rows(out_path, all_rows, timestamp=timestamp, overwrite=overwrite)


def _extract_env_context(records: dict[str, dict[str, Any]], env_meta: dict[str, Any] | None) -> dict[str, Any]:
    ctx = dict(env_meta or {})
    for rec in records.values():
        if rec.get("status") == "ok":
            for k in ("os", "os_release", "cpu_count", "total_ram_gb"):
                if ctx.get(k) is None and rec.get(k) is not None:
                    ctx[k] = rec.get(k)
    return ctx


def _snapshot_dtype_summary(snapshot_dir: Path | None = None) -> tuple[int, list[tuple[str, int, float]]] | None:
    try:
        import duckdb

        from src.scripts.eda._shared.snapshot_io import load_transformed_snapshot

        snap = load_transformed_snapshot(snapshot_dir)
        wf_path = snap.table_path("wallet_features")
        n_rows = int(snap.table_rows.get("wallet_features") or 0)
        escaped = str(wf_path).replace("'", "''")
        conn = duckdb.connect(database=":memory:")
        try:
            schema_rows = conn.execute(f"DESCRIBE SELECT * FROM read_parquet('{escaped}')").fetchall()
            if n_rows <= 0:
                cnt_row = conn.execute(f"SELECT COUNT(*)::BIGINT FROM read_parquet('{escaped}')").fetchone()
                n_rows = int(cnt_row[0]) if cnt_row else 0
        finally:
            conn.close()

        bytes_per_type = {
            "DOUBLE": 8,
            "BIGINT": 8,
            "INTEGER": 4,
            "SMALLINT": 2,
            "BOOLEAN": 1,
            "TIMESTAMP": 8,
            "TIMESTAMP WITH TIME ZONE": 8,
            "VARCHAR": 48,
        }
        by_dtype: dict[str, list[float]] = {}
        for col_row in schema_rows:
            dt_str = str(col_row[1])
            b = bytes_per_type.get(dt_str.upper(), 8)
            est_mb = (n_rows * b) / (1024.0 * 1024.0)
            if dt_str not in by_dtype:
                by_dtype[dt_str] = [0, 0.0]
            by_dtype[dt_str][0] += 1
            by_dtype[dt_str][1] += est_mb
        rows = sorted(((k, int(v[0]), v[1]) for k, v in by_dtype.items()), key=lambda x: x[2], reverse=True)
        return n_rows, rows
    except Exception:  # noqa: BLE001 — optional diagnostic summary; never fail benchmark report
        return None


def write_markdown_report(
    out_path: Path,
    subpart_rows: list[dict[str, Any]],
    stage_rows: list[dict[str, Any]],
    overview: dict[str, Any],
    records: dict[str, dict[str, Any]],
    *,
    snapshot_dir: Path | None = None,
    env_meta: dict[str, Any] | None = None,
) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    completed_ok = sum(1 for r in records.values() if r.get("status") == "ok")

    lines: list[str] = [
        "# Benchmark Report: `capped` vs. `full` Mode",
        "",
        f"**Recorded Units:** {completed_ok}",
        "",
        "## 1. Executive Overview",
        "",
        "| Scope | Capped Time (s) | Full Time (s) | Time Ratio (Full/Capped) | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio (Full/Capped) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        f"| **Total Pipeline** | {_fmt_num(overview['capped_time_s'])} | {_fmt_num(overview['full_time_s'])} | {_fmt_num(overview['time_ratio'], 'x')} | {_fmt_num(overview['capped_peak_rss_mb'])} | {_fmt_num(overview['full_peak_rss_mb'])} | {_fmt_num(overview['rss_ratio'], 'x')} |",
        "",
        "## 2. Stage-Level Summary",
        "",
        "| Stage | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in stage_rows:
        label = STAGE_LABELS.get(r["stage"], r["stage"])
        lines.append(
            f"| {label} | {_fmt_num(r['capped_time_s'])} | {_fmt_num(r['full_time_s'])} | {_fmt_num(r['time_ratio'], 'x')} | {_fmt_num(r['capped_peak_rss_mb'])} | {_fmt_num(r['full_peak_rss_mb'])} | {_fmt_num(r['rss_ratio'], 'x')} |"
        )

    lines.extend(
        [
            "",
            "## 3. Subpart-Level Breakdown",
            "",
            "| Stage | Subpart | n_jobs (C/F) | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | Swap Delta (C/F MB) |",
            "| --- | --- | :---: | ---: | ---: | ---: | ---: | ---: | :---: |",
        ]
    )
    for r in subpart_rows:
        jobs_str = f"{r['capped_n_jobs'] or '—'} / {r['full_n_jobs'] or '—'}"
        swap_str = f"{_fmt_num(r['capped_swap_delta_mb'])} / {_fmt_num(r['full_swap_delta_mb'])}"
        lines.append(
            f"| {STAGE_LABELS.get(r['stage'], r['stage'])} | `{r['subpart']}` | {jobs_str} | {_fmt_num(r['capped_time_s'])} | {_fmt_num(r['full_time_s'])} | {_fmt_num(r['time_ratio'], 'x')} | {_fmt_num(r['capped_peak_rss_mb'])} | {_fmt_num(r['full_peak_rss_mb'])} | {swap_str} |"
        )

    ctx = _extract_env_context(records, env_meta)
    lines.extend(["", "## 4. Hardware, OS, Swap & RAM Latency Context", ""])
    lines.append(
        "| OS | CPU Cores | Total RAM (GB) | Swap Total (MB) | RAM Latency (ns/hop) |"
    )
    lines.append("| --- | ---: | ---: | ---: | ---: |")
    os_str = f"{ctx.get('os', '—')} {ctx.get('os_release', '')}".strip()
    lines.append(
        f"| {os_str} | {ctx.get('cpu_count', '—')} | {_fmt_num(ctx.get('total_ram_gb'))} | {_fmt_num(ctx.get('swap_total_mb'))} | {_fmt_num(ctx.get('ram_latency_ns'))} |"
    )
    lines.append("")

    dtype_info = _snapshot_dtype_summary(snapshot_dir)
    if dtype_info is not None:
        n_wallets, dtype_rows = dtype_info
        lines.extend(
            [
                f"**Full Snapshot Wallets (`n_wallets`):** {n_wallets:,}",
                "",
                "| Dtype | Columns | Memory (MB) |",
                "| --- | ---: | ---: |",
            ]
        )
        for dt_name, col_cnt, mem_mb in dtype_rows:
            lines.append(f"| `{dt_name}` | {col_cnt} | {mem_mb:.2f} |")
        lines.append("")

    # Parallelism comparison table if multiple n_jobs exist for any (stage, subpart, mode)
    par_recs = [r for r in records.values() if r.get("status") == "ok" and r.get("stage") == "stl"]
    if len({r.get("n_jobs", 1) for r in par_recs}) > 1:
        lines.extend(
            [
                "## 5. CPU Parallelism Comparison (`stl`)",
                "",
                "| Subpart | Mode | `n_jobs` | Wall Time (s) | CPU Time (s) | Peak RSS (MB) | Child Peak RSS (MB) |",
                "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for r in sorted(par_recs, key=lambda x: (x.get("subpart", ""), x.get("mode", ""), int(x.get("n_jobs", 1)))):
            lines.append(
                f"| `{r['subpart']}` | `{r['mode']}` | {r.get('n_jobs', 1)} | {_fmt_num(r.get('wall_time_s'))} | {_fmt_num(r.get('cpu_time_s'))} | {_fmt_num(r.get('peak_rss_mb'))} | {_fmt_num(r.get('child_peak_rss_mb'))} |"
            )
        lines.append("")

    lines.extend(
        [
            "## 6. When to Use `full` vs. Fall Back to `capped`",
            "",
            "* **Use `full` mode when:**",
            "  * Producing final, publication-grade / audit-grade statistics, exact population quantiles, or full-frame ML training.",
            "  * Available physical RAM comfortably exceeds `Full Peak RAM (MB)` without spilling into disk swap (`Swap Delta ≈ 0`).",
            "* **Fall back to `capped` mode when:**",
            "  * Iterating rapidly during development, debugging, or feature experimentation.",
            "  * Running on memory-constrained machines where `full` mode spills into swap or risks OOM.",
            "  * Horvitz-Thompson (HT) weighted stratified estimates are sufficient.",
            "",
        ]
    )
    out_path.write_text("\n".join(lines), encoding="utf-8")


def plot_overview(out_path: Path, stage_rows: list[dict[str, Any]]) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    labels = [STAGE_LABELS.get(r["stage"], r["stage"]) for r in stage_rows]
    c_times = [r["capped_time_s"] or 0.0 for r in stage_rows]
    f_times = [r["full_time_s"] or 0.0 for r in stage_rows]
    c_rss = [r["capped_peak_rss_mb"] or 0.0 for r in stage_rows]
    f_rss = [r["full_peak_rss_mb"] or 0.0 for r in stage_rows]

    x = np.arange(len(labels))
    width = 0.36

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.8))

    bars1_c = ax1.bar(x - width / 2, c_times, width, label="capped", color="#4C78A8")
    bars1_f = ax1.bar(x + width / 2, f_times, width, label="full", color="#F58518")
    ax1.bar_label(bars1_c, fmt="%.1f", padding=3, fontsize=8)
    ax1.bar_label(bars1_f, fmt="%.1f", padding=3, fontsize=8)
    ax1.set_title("Total Wall-Clock Time by Stage")
    ax1.set_ylabel("Time (seconds)")
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels)
    ax1.margins(y=0.12)
    ax1.legend()
    ax1.grid(axis="y", linestyle="--", alpha=0.4)

    bars2_c = ax2.bar(x - width / 2, c_rss, width, label="capped", color="#4C78A8")
    bars2_f = ax2.bar(x + width / 2, f_rss, width, label="full", color="#F58518")
    ax2.bar_label(bars2_c, fmt="%.0f", padding=3, fontsize=8)
    ax2.bar_label(bars2_f, fmt="%.0f", padding=3, fontsize=8)
    ax2.set_title("Max Peak RAM (RSS) by Stage")
    ax2.set_ylabel("Peak RSS (MB)")
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels)
    ax2.margins(y=0.12)
    ax2.legend()
    ax2.grid(axis="y", linestyle="--", alpha=0.4)

    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def plot_breakdown(out_path: Path, subpart_rows: list[dict[str, Any]]) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    labels = [f"{r['stage']}/{r['subpart']}" for r in subpart_rows]
    c_times = [r["capped_time_s"] or 0.0 for r in subpart_rows]
    f_times = [r["full_time_s"] or 0.0 for r in subpart_rows]
    c_rss = [r["capped_peak_rss_mb"] or 0.0 for r in subpart_rows]
    f_rss = [r["full_peak_rss_mb"] or 0.0 for r in subpart_rows]

    y = np.arange(len(labels))
    height = 0.36

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, max(5.0, len(labels) * 0.65)))

    bars1_c = ax1.barh(y - height / 2, c_times, height, label="capped", color="#4C78A8")
    bars1_f = ax1.barh(y + height / 2, f_times, height, label="full", color="#F58518")
    ax1.bar_label(bars1_c, fmt="%.1f", padding=3, fontsize=8)
    ax1.bar_label(bars1_f, fmt="%.1f", padding=3, fontsize=8)
    ax1.set_title("Wall-Clock Time by Subpart")
    ax1.set_xlabel("Time (seconds)")
    ax1.set_yticks(y)
    ax1.set_yticklabels(labels)
    ax1.invert_yaxis()
    ax1.margins(x=0.15)
    ax1.legend()
    ax1.grid(axis="x", linestyle="--", alpha=0.4)

    bars2_c = ax2.barh(y - height / 2, c_rss, height, label="capped", color="#4C78A8")
    bars2_f = ax2.barh(y + height / 2, f_rss, height, label="full", color="#F58518")
    ax2.bar_label(bars2_c, fmt="%.0f", padding=3, fontsize=8)
    ax2.bar_label(bars2_f, fmt="%.0f", padding=3, fontsize=8)
    ax2.set_title("Peak RAM (RSS) by Subpart")
    ax2.set_xlabel("Peak RSS (MB)")
    ax2.set_yticks(y)
    ax2.set_yticklabels(labels)
    ax2.invert_yaxis()
    ax2.margins(x=0.15)
    ax2.legend()
    ax2.grid(axis="x", linestyle="--", alpha=0.4)

    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def plot_parallelism(out_path: Path, records: dict[str, dict[str, Any]]) -> bool:
    """Plot wall time and peak RSS across different ``n_jobs`` values when >1 exist."""
    par_recs = [r for r in records.values() if r.get("status") == "ok" and r.get("stage") == "stl"]
    distinct_jobs = sorted({int(r.get("n_jobs", 1)) for r in par_recs})
    if len(distinct_jobs) <= 1:
        return False

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.8))
    series = (
        ("rule_based", "capped", "#4C78A8", "--"),
        ("rule_based", "full", "#F58518", "--"),
        ("ml", "capped", "#4C78A8", "-"),
        ("ml", "full", "#F58518", "-"),
    )
    for subpart, mode, color, linestyle in series:
        pts = sorted(
            (r for r in par_recs if r.get("subpart") == subpart and r.get("mode") == mode),
            key=lambda x: int(x.get("n_jobs", 1)),
        )
        if not pts:
            continue
        xs = [int(p.get("n_jobs", 1)) for p in pts]
        times = [float(p["wall_time_s"]) for p in pts]
        rss = [float(p["peak_rss_mb"]) for p in pts]
        label = f"{subpart} ({mode})"
        ax1.plot(xs, times, marker="o", linestyle=linestyle, label=label, color=color)
        ax2.plot(xs, rss, marker="o", linestyle=linestyle, label=label, color=color)

    ax1.set_title("STL Wall-Clock Time vs. CPU Workers (n_jobs)")
    ax1.set_xlabel("n_jobs")
    ax1.set_ylabel("Time (seconds)")
    ax1.set_xticks(distinct_jobs)
    ax1.legend()
    ax1.grid(True, linestyle="--", alpha=0.4)

    ax2.set_title("STL Peak RSS vs. CPU Workers (n_jobs)")
    ax2.set_xlabel("n_jobs")
    ax2.set_ylabel("Peak RSS (MB)")
    ax2.set_xticks(distinct_jobs)
    ax2.legend()
    ax2.grid(True, linestyle="--", alpha=0.4)

    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return True


def generate_reports(
    output_dir: Path,
    records: dict[str, dict[str, Any]],
    *,
    run_id: str,
    compare: bool = False,
    snapshot_dir: Path | None = None,
    env_meta: dict[str, Any] | None = None,
    overwrite: bool = False,
) -> dict[str, Path]:
    from src.scripts.output_utils import (
        get_artifact_output_path,
        get_tabular_output_path,
    )

    subpart_rows, stage_rows, overview = build_comparison_rows(records)
    suffix = "_compare" if compare else ""
    csv_path = get_tabular_output_path(output_dir / "tables", f"benchmark_breakdown{suffix}")
    md_path = get_artifact_output_path(
        output_dir / "reports", f"benchmark_summary{suffix}", "md", timestamp=run_id, overwrite=overwrite
    )

    write_csv_report(csv_path, subpart_rows, stage_rows, overview, timestamp=run_id, overwrite=overwrite)
    write_markdown_report(
        md_path, subpart_rows, stage_rows, overview, records, snapshot_dir=snapshot_dir, env_meta=env_meta
    )
    paths: dict[str, Path] = {
        "csv": csv_path,
        "md": md_path,
    }
    modes_present = {r.get("mode") for r in records.values() if r.get("status") == "ok"}
    if compare or ("capped" in modes_present and "full" in modes_present):
        overview_png = get_artifact_output_path(
            output_dir / "plots", f"benchmark_overview{suffix}", "png", timestamp=run_id, overwrite=overwrite
        )
        breakdown_png = get_artifact_output_path(
            output_dir / "plots", f"benchmark_breakdown{suffix}", "png", timestamp=run_id, overwrite=overwrite
        )
        plot_overview(overview_png, stage_rows)
        plot_breakdown(breakdown_png, subpart_rows)
        paths["overview_png"] = overview_png
        paths["breakdown_png"] = breakdown_png
    par_stl_jobs = {
        int(r.get("n_jobs", 1))
        for r in records.values()
        if r.get("status") == "ok" and r.get("stage") == "stl"
    }
    if len(par_stl_jobs) > 1:
        parallel_png = get_artifact_output_path(
            output_dir / "plots", f"benchmark_parallelism{suffix}", "png", timestamp=run_id, overwrite=overwrite
        )
        if plot_parallelism(parallel_png, records):
            paths["parallel_png"] = parallel_png
    return paths
