# Adaptive Visualization Modes Design (`audit` vs. `publication`)
<!-- Last updated: 2026-12-15 | Edit count: 1 -->

## 1. Purpose and Epistemic Separation

Diagnostic pipeline plots and formal presentation figures serve different roles, unified under a **two-mode** Single-Source-of-Truth (SSOT) architecture:

- **`audit` mode (Engineering & Reproducibility):** Preserves raw schema identifiers (`log1p_cv_delta_t_all`), snapshot IDs, `PARTIAL SNAPSHOT` alerts, and exact scientific-notation test statistics (`p = 6.20e-193`) for debugging and appendix archival.
- **`publication` mode (Capstone Reports & Academic Papers):** Used for both the Capstone Word report and IEEE/academic papers. Outputs both **`300 DPI` PNG** (for Word) and **vector PDF** (`pdf.fonttype = 42`, `ps.fonttype = 42`, zero Type-3 bitmap fonts, for LaTeX/IEEE). Replaces raw column names with mathematical notation ($\ln(1 + \text{CV}_{\Delta t})$), uses concise objective academic titles (not casual takeaway sentences), formats boundary $p$-values ($p < 0.001$), and omits internal debug footers.

---

## 2. Single-Source-of-Truth (SSOT) Architecture

1. **Data Layer:** Plots read directly from verified pipeline CSVs (`outputs/eda/...`, `outputs/hypothesis_testing/after_resampling/...`).
2. **Theme & Typography Layer (`viz_modes.py`):**
   - `get_rc_theme(mode)` returns a Matplotlib `rcParams` dictionary applied via `with plt.rc_context(...)`.
   - `DISPLAY_LABELS` maps internal column names to mathematical notation.
   - `format_p_value(p, mode)` renders exact `p = 6.20e-193` in `audit` mode and `p < 0.001` in `publication` mode.
3. **Export Layer (`save_figure(fig, out_dir, stem, mode)`):**
   - Writes user-scoped, timestamped artifacts via `output_utils.get_artifact_output_path(...)` under `outputs/viz/{audit,publication}/`.
   - `audit` $\rightarrow$ `PNG (180 DPI)` with provenance footer.
   - `publication` $\rightarrow$ `PNG (300 DPI)` + `PDF (vector, fonttype=42)` without debug footer.

---

## 3. Colorblind-Safe Semantic Palette

All modes follow `docs/dev/eda/profile/color-theory-and-visual-encoding.md`:
- **Illicit (`illicit`):** `#C83E2B` (Warm Vermilion)
- **Suspicious (`suspicious`):** `#D9822B` (Warm Amber-Ochre)
- **Licit (`licit`):** `#1F6F8B` (Cool Deep Cerulean)
- **Before Resampling / Unstratified:** `#5B4B8A` (Orthogonal Plum — prevents semantic drift with `suspicious`)
- **Primary Ink / Metadata / Grid:** `#1F2933` / `#52606D` / `#E5E9EF`

---

## 4. Pipeline-Step Alignment in Report (`VI.2`)

Each step of the DPA pipeline in Section VI.2 is paired with its supporting figure:
- **Section V.2 (Blueprint):** Unified Hypothesis Testing Decision Diagram (`Figure 2`).
- **Section VI.2 — EDA:** Zero-Inflation and Skewness Diagnostics (`Figure 3`) + Three-Arm Normality & Variance Assumption Diagnostics (`Figure 4`).
- **Section VI.2 — Resampling:** `H2` Simpson's Paradox & Activity-Band Stratification (`Figure 5`).
- **Section VI.2 — Hypothesis Testing:** `H4` Two-Part Hurdle & Pass-Rate Contrast (`Figure 6`) + Before-vs.-After Resampling Effect-Size Shifts (`Figure 7`).
- **Appendices (`Appendix A`):** Raw multi-panel `audit` Q–Q + Brown–Forsythe grids (`Figure A1`, `Figure A2`).
