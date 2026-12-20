<!-- Created: 2026-12-20 | Last updated: 2026-12-20 | Edit count: 1 -->
# Scoring Contracts — Combined Phase-1 Score & Hong H1/H3/H5 Arm

- **Status:** implemented, validated on `phase1_transformed_transform_20261127T224625Z`, provisional.
- **Related:** [`team_guides.md`](team_guides.md), [`handoff_webapp.md`](handoff_webapp.md), [`statistical_learning.md`](statistical_learning.md).

---

## 1. Combined Phase-1 All-Rule Score (`statistical_learning/combined/`)

The **single Phase-1 serving score** for the web app (`export_webapp.py` + `wallet_serving`). Merges **H1/H3** (Hong) with **H2/H4/H6** rule indicators (Hok `rule_config.json` fixed thresholds). **H5 is separate (`d <= 2`)**; Hok's Phase-2 ML model (`ml_model.json`) is **not** included.

```text
R_all(A) = β0 + Σ_b a_b·B_b(A) + w1·S_h1(A) + Σ_b w3,b·S_h3,b(A)
         + w2b·S_h2_burst(A) + w2lt·S_h2_short_lifetime(A)
         + w4·S_h4_gas_overlap(A) + w6·S_h6_band_cv(A)

risk_score = p_all(A) = Platt_all(R_all(A)) ∈ [0, 1]
risk_tier  = low | medium | high | none
h5_proximity_le2 = 1[graph_distance_hops <= 2]   # separate rule; NULL if unknown
```

| Component | Definition | Missing Behavior |
| --- | --- | --- |
| `B_b` | STL bands from `total_tx_count`: `tx_0_1` (`<=1`), `tx_2_4` (`2–4`), `tx_5_19` (`5–19`), `tx_20_plus` (`>=20`) | `0` → `tx_0_1` |
| `S_h1` | `1[avg_hold_time_prop >= τ_h1]` (learned long-hold ≈2.4–2.5 h; **not S1**) | `0` |
| `S_h3,b` | `1[in_degree_usdt >= τ_h3,b]` inside band `b` (**lifetime proxy, not S3**) | `0` |
| `S_h2_burst` | `1[burst_ratio_usdt >= 0.5]` | `0` |
| `S_h2_short_lifetime` | `1[band in {tx_5_19, tx_20_plus} and log1p_tx_lifetime_days <= 1.5]` | `0` |
| `S_h4_gas_overlap` | `1[jaccard_index > 0.0]` | `0` |
| `S_h6_band_cv` | `1[finite log1p_cv_delta_t_all and ((band in {tx_2_4, tx_5_19} and CV >= 1.0) or (band == tx_20_plus and CV <= 0.8))]` | `0` |
| `S_h5` | Separate `d <= 2` rule; **never** inside `R_all` | `NULL` / unknown |

### Snapshot Results (Weighted OOF, Seed-Grouped CV)

| Model | Capped PR-AUC | Full PR-AUC | Capped Recall@1% FPR | Full Recall@1% FPR |
| --- | ---: | ---: | ---: | ---: |
| Activity-only baseline | 0.1927 | 0.1918 | 0.7416 | 0.7416 |
| Hong H1+H3 only | 0.4167 | 0.4385 | 0.8113 | 0.8105 |
| Hok rule-only (H2/H4/H6) | 0.0582 | 0.0593 | 0.3894 | 0.4017 |
| **Combined all-rule** | **0.4338** | **0.4574** | **0.8146** | **0.8156** |

- Operating tiers (full): `high >= 0.3227`, `medium >= 0.2196`, `low >= 0.0589`.
- **Do not hardcode parameters** — read from `outputs/statistical_learning/combined/full/2026-12-16_12-46-14_kimhong_combined_score_config.json` and assert `snapshot_id` matches `wallet_serving.snapshot_id`.
- **Acceptance test vector (full config):** `total_tx_count=150, avg_hold_time_prop=10000, in_degree_usdt=3, burst_ratio_usdt=0.8, log1p_tx_lifetime_days=1.0, jaccard_index=0.2, log1p_cv_delta_t_all=0.5, graph_distance_hops=2` → `predict_combined_score ≈ 0.8348`, `tier = "high"`, `h5_proximity = True`.

---

## 2. Standalone Hong H1/H3/H5 Arm (`statistical_learning/hong/`)

Separate arm explaining **H1/H3/H5** without touching Hok's `rule_based/` or `ml/` artifacts (`hong_score_config.json`).

- **H1:** learned long-hold (`avg_hold_time_prop >= 9,059.9 s` capped / `>= 8,513.4 s` full; opposite S1's `<= 15m`).
- **H3:** band-conditioned `in_degree_usdt` lifetime proxy (`tx_0_1 >= 1`, `tx_2_4 >= 1`, `tx_5_19 >= 2`, `tx_20_plus >= 3`). **Not S3.**
- **H5:** separate `h5_proximity_le2` (`d <= 2`). Deprecated draft fields `s1_pass`, `s3_pass`, and `s5_score` must not be used as the serving score.
- Full PR-AUC: `0.1918` (activity-only) → `0.3400` (+H1) → **`0.4378`** (+H1+H3).

---

## Verification

```bash
python -m src.scripts.statistical_learning.combined.main --mode capped --overwrite
python -m src.scripts.statistical_learning.combined.main --mode full --overwrite
python -m unittest src.scripts.statistical_learning.combined.tests.test_combined

python -m src.scripts.statistical_learning.hong.main --mode capped --overwrite
python -m src.scripts.statistical_learning.hong.main --mode full --overwrite
python -m unittest src.scripts.statistical_learning.hong.tests.test_hong
```
