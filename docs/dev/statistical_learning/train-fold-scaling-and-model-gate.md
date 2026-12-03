# Statistical Learning — Gate, Scaling Boundary, and Feature Plan
<!-- Created: 2026-11-30 | Last updated: 2026-12-03 | Edit count: 2 -->

> [!NOTE]
> **Status (2026-12-03):** The gate described below is now **open and implemented** downstream of `after_resampling` (`outputs/hypothesis_testing/after_resampling/{h2,h4,h6}/`). See [`architecture-and-model-plan.md`](architecture-and-model-plan.md) and [`src/scripts/statistical_learning/README.md`](../../../src/scripts/statistical_learning/README.md) for the implemented `shared/`, `rule_based/`, and `ml/` modules. This document is preserved for the stateless/stateful scaling boundary and design rationale.

- **Scope:** What `src/scripts/statistical_learning/` is for, why it is currently blocked, the stateless/stateful transform boundary with ETL, and the model-design inputs already fixed by hypothesis testing. First note in `docs/dev/statistical_learning/`.
- **Primary references:** `src/scripts/statistical_learning/README.md`, `tasks/statistical_learning/README.md`, `docs/dev/hypothesis_testing/general/workflow-and-hypothesis-boundary.md` §3–4, `docs/context/final_report.md`.

---

## 1. The gate: nothing runs yet

`src/scripts/statistical_learning/` contains only its `README.md`. The block is
deliberate (`README.md:3`): a model fitted on a hypothesis that is still moving is not
worth the row. Unblock condition (`tasks/statistical_learning/README.md:6-8`): H2, H4,
H6 each have a confirmed effect, a known direction, and a validated assumption set, with
final results in `outputs/hypothesis_testing/`.

Current reality: all three Phase-1 hypotheses returned **`contradict`** as written
(`docs/context/final_report.md:13-15`) — the literature heuristics failed, but the
testing surfaced *redesigned* metrics with large effects. The gate therefore opens only
after the redesigned rules (below) pass the same 8-step workflow, and the
`after_resampling` arm confirms them on a comparable sampling frame (see
[`../hypothesis_testing/general/seed-cluster-resampling.md`](../hypothesis_testing/general/seed-cluster-resampling.md)).

The same gate also forbids threshold fine-tuning — ROC/PR optimization, Youden's J
cutoffs, rule weights `w₁…w₆`, and the composite score `R(A) = min(10, Σ wᵢSᵢ)` are all
Phase-2 work (`workflow-and-hypothesis-boundary.md:107-113`). Reason: an optimizer run on
unstratified lifetime data would select a cutoff that calls *longer*-lived wallets
illicit, latching onto transaction volume rather than AML behavior
(`workflow-and-hypothesis-boundary.md:119-123`). Prove separation first, calibrate
cutoffs second.

## 2. The scaling boundary: stateless in ETL, stateful here

The transform pipeline deliberately stops at **stateless** feature engineering
(`AGENTS.md`, transform sections): `log1p` in `etl/transform/features/` is a fixed
function — any row can be transformed alone, forever, and the frozen snapshot stays
valid.

Stateful scaling — standardization, normalization, Winsorization — learns parameters
from the data (mean/SD, quantiles). Fit on the full frame it leaks test information into
features; fit once and frozen it cannot serve new wallets consistently. So it lives
**here**, fit on **train folds only** inside each cross-validation split.

Scenario: Winsorizing `tx_lifetime_days` at the 99th percentile computed over all
9.88M wallets bakes the test wallets' own extreme values into the cap the model trains
with. The same cap computed inside fold 1's training partition is an honest estimate of
what production scoring would know. The train-fold-only rule is not hygiene — it is the
difference between measuring the model and measuring the leakage.

## 3. Data and split rules (already fixed)

From `src/scripts/statistical_learning/README.md:17-22`:

- **No raw mirror reads.** Models read frozen Parquet from
  `outputs/etl/load/<snapshot>/` (`cohort_wallet.parquet`, `wallet_features`) or DuckDB
  over it — a result must be reproducible against a fixed row set.
- **Cluster-aware splits.** `suspicious` is graph-derived; split by `primary_seed_address`
  so one seed never spans train and test. This is the cross-validation analog of the
  seed-cluster bootstrap — the same dependence handled at model-evaluation time.
- **No pooling across frames.** Keep `illicit` / `suspicious` / `licit` / `unlabeled`
  separate; arms with different sampling frames are never merged.
- **Provenance beside every metric:** snapshot id, row counts, and split design.
- **Outputs:** `outputs/statistical_learning/<hypothesis>/` — design matrix definition,
  fitted summary, CV/holdout metrics, feature importance, supporting figures.

## 4. Feature inputs the hypothesis phase already redesigned

The Phase-1 verdicts fix the candidate feature set (`final_report.md:17-21`):

| From | Failed rule | Redesigned signal for modelling |
| --- | --- | --- |
| H2 | `lifetime ≤ 7d AND burst ≥ 0.75` | **Activity-conditioned lifetime** — sign reverses inside activity bands (`δ = −0.402` in `tx_2_4`); band membership itself is a feature |
| H4 | `Jaccard ≥ 0.50` | **`P(J > 0)` hurdle / `any_gas_overlap`** — 2.5× higher in illicit (24.59% vs. 9.58%); or asymmetric funder-overlap fraction that survives denominator dilution |
| H6 | `CV(Δt) < 0.15` | **Session-segmented inter-arrival CV** (session break `τ = 1h`) — full-history CV measures dormancy, not bot cadence |

## 5. What is still missing

- The redesigned H2/H4/H6 metrics must pass Steps 1–8 (including the
  `after_resampling` run) before the gate opens.
- No task table exists in `tasks/statistical_learning/` — it is written when the gate
  opens, not before.
- No modelling code, scaler utilities, or CV splitter exist yet under
  `src/scripts/statistical_learning/`; the seed-grouped CV splitter is the first
  component to build, since every later design choice depends on it.
