# V3 Phase 8 Bounded Investigation Report (`E-39`) — CCR-Arm LoC Root Cause, Failure-Region Sizing & Single Fix Proposal

- **Status:** **`COMPLETE (DEV INVESTIGATION) — STOP FOR RESEARCHER REVIEW`**
- **Experiment ID:** `E-39` ([`E039_p8_root_cause_investigation`](../../experiments/E039_p8_root_cause_investigation/manifest.json), **`VALID (DEV)`**)
- **Date:** `2026-11-29`
- **Branch / Engine Commits (`codes/v3`):** Resumed Parts B–E at `e068d57`; Part E P6 verification & caching at `ae423bf`; refreshed Part A & manifest at `39c135f` (`git_dirty: false`)
- **Artifact Bundle:** [`codes/v3/experiments/E039_p8_root_cause_investigation/`](../../experiments/E039_p8_root_cause_investigation/manifest.json) (`45` files, `19.03 MB` decimal / `18.15 MiB`, **`0` `.pt` files**)
- **Governance & Isolation Compliance:**
  - Strictly `train` / `val` only (`E-37` `n_val = 60` `5100..5599`, `E-38` `n_val = 120` `5600..6599`, `Part B` local Sobol `7001..7064` + CMA-ES `7101..7164`, and `S0..S4` dev/val seeds `220..224`).
  - `locked_regions_accessed = false` (**zero** access to `test_ID`, `test_OOD`, `stress`, `test_reserve` / `10000..49999`) and `quarantined_100_109_touched = false`.
  - `src_files_modified = false` (**zero** edits to `codes/v3/src/`, `codes/v2/`, `H1–H8`, or NI/practicality margins).
  - [`D-28`](../../../../docs/research/DECISIONS.md) stays **`NOT APPROVED — HELD pending E-39 review`**; **zero** frozen-candidate Basilisk runs executed.

> [!IMPORTANT]
> **Explicit Narrative & Risk Disclosures (`V3-P8` Dev Evidence):**
> 1. **`E-38` Evidence Is `Branch B/C` (NOT Pure `Branch B`):** On `E-38` `val` (`n_val = 120`, `8` disjoint seeds), selected `A10_ccr_v3` (`A10b_asym_critic`) reaches overall **`GMR_reg = 1.0311`** vs matched `A7Z_zero_residual` (`1.0000`) and degrades on the `combined` stratum to **`GMR_reg = 1.2533`** with a catastrophic **`+64.904°`** single-episode tail (`65.547°` vs `A7Z` `0.643°`), while improving modestly in `nominal` (`0.9744`), `bias_stiction` (`0.9596`), `partial_eff` (`0.9973`), and `mismatch` (`0.9974`).
> 2. **`H1` (LoC Superiority vs `A4` / `A9`) Is at Risk on Dev Evidence:** Under fresh `200k` training (`E-38`), ungated `A4_unstructured_rl` (`0/960`), secondary `A4_unstructured_rl_eps0.06` (`0/960`), and CBF-RTA `A9_rl_rta` (`0/960`) all recorded **`0.0%` LoC** on `val`, whereas `A10b_asym_critic` recorded **`1/960` (`0.104%`)** and `A10a_clean_obs` recorded **`2/960` (`0.208%`)**.

---

## Executive Summary

`E-39` audited all **`11`** unique CCR-arm LoC episodes from `E-38` (`12` CSV rows in `E-38` because `A10_ccr_v3` is an exact alias of `A10b_asym_critic` on `seed=90007 val_combined_be132966b587`), sized the surrounding `combined` failure region (`4,224` episodes), explained `A7R` (`0.9441`) vs `A10b` (`1.0311`) and the `E-37 -> E-38` generalization gap (`3,660` episodes), and verified **one** candidate fix alongside its `"no fix"` alternative (`6,216` episodes + `2,000` P6 Lyapunov checks):

1. **Unified Root Cause (`11/11` LoCs = Isotropic RLS Covariance Collapse Under Constant Bias Cancellation):**
   Across **every single one (`11/11`)** of the CCR-arm LoC episodes (`max |replay - E-38| = 1.421e-14°`), the `OnlineCapabilityEstimator` (`capability.py:438-445`) applied **isotropic** forgetting (`P /= 0.992`) while the wheel was cancelling a constant additive bias (`u_eff ≈ -b = const`). Because `phi = [u_eff, 1]^T` stays collinear in a 1D subspace, scaling the orthogonal nullspace by `1/0.992` exponentially explodes covariance/gain on the healthy biased wheel and collapses its estimated effectiveness **`rls_g_bw -> 0.000`** (`min_rls_g_on_biased = 0.0` in **`11/11`** cases, true `g = 1.0`, `t_rls_g_collapse_s = 66.8–125.6 s`), triggering torque-allocation inversion and tumble.
2. **Why Deployment-Only ST-Outage / `gamma_obs` Gate Rules Do NOT Fix the Core LoCs:**
   In **`4/4`** full-gate core/clean/noise-trained LoC cases (`A10b s90007`, `A10a s90002`, `A10a s90008`, `A10-noise_trained s90005`), **even zeroing `tau_rl` over `[st_start, st_end] + 15 s` hold-off OR on `gamma_obs < 0.85` fails (`4/4` still lose control)** because the small bounded residual *before* `st_start` (`t_earliest_irrec = 42.0–43.8 s < st_start = 45.80–49.11 s` on `3` of the `4`; post-ST phase shift on `A10a s90002`) shifts the chaotic controller trajectory onto a collinear-excitation path where the RLS filter subsequently collapses `g_hat -> 0` *even with `mean ||tau_rl,gated|| = 0.0` throughout the entire ST outage* (`A10b s90007`: `tau_rl = 0` over `t = 44..88 s`, collapses at `t = 88.2->88.4 s`). Moreover, **`A7Z_zero_residual` (`tau_rl ≡ 0`) itself suffers `1/128` LoC (`26.701°`) in Part B** for the exact same reason.
3. **Single Principled Fix Proposal (`kulhavy_rank1_directional_forgetting` in `capability.py`):**
   Replacing isotropic `P /= lam` with standard **Kulhavý (1987) rank-1 directional forgetting** strictly along `phi` (`0` new hyperparameters, `0` retraining, `0` changes to actor/gate/backbone/supervisor/rewards, applied uniformly to all arms):
   - Resolves **`11/11` Part A LoCs -> `0/11`** (`0.0615°–0.4453°` RMS; `A10b s90007`: `65.547° -> 0.085°`).
   - Resolves **`3,200/3,200` Part B combined episodes -> `0` LoCs** (`A10b` `0/1024`, `max = 0.244°`; `A10a` `0/1024`, `max = 0.228°`; `A7R` `0/1024`, `max = 0.233°`; `A7Z` `0/128`, `max = 0.232°`).
   - Resolves **`3,000/3,000` `E-38` `n_val = 120` episodes -> `0` LoCs and `0.0%` healthy-wheel collapse across every arm and stratum** (`A10b GMR = 0.9981`, `CVaR10 1.213° -> 0.146°`; `A10a GMR = 0.9402`, `CVaR10 1.639° -> 0.119°`; `A7Z CVaR10 0.561° -> 0.137°`).
   - Strictly **outside** `DeterministicAuthorityGate` (`||tau_rl,gated|| <= 0.01102 <= 0.015 N·m`; `2,000/2,000` ZOH & RK4 P6 Lyapunov checks pass with `min margin +0.000842` / `+0.000824`).
   - **Trade-off transparently disclosed:** On `S2_rw0_lock_val` (`220..224`, infeasible), `5/5` detections and `5/5` correct responses are preserved, while `M3` detection latency increases (`[48.6, 35.2, 98.0, 5.8, 92.2] s` vs `[5.0, 34.6, 36.6, 4.4, 69.8] s`). Clean **`"no fix"` alternative** is also provided below.

---

## 1. Part A — Forensic Root Cause of All 11 Unique CCR-Arm LoCs

- **Source Script & Artifacts:** [`run_p8_e39_root_cause_investigation.py`](../../scripts/run_p8_e39_root_cause_investigation.py), [`part_a_loc_root_cause.csv`](../../experiments/E039_p8_root_cause_investigation/analysis/part_a_loc_root_cause.csv), [`traces_loc_11/`](../../experiments/E039_p8_root_cause_investigation/traces_loc_11/), [`loc_root_cause_A10b_s90007.png`](../../experiments/E039_p8_root_cause_investigation/plots/loc_root_cause_A10b_s90007.png), [`loc_root_cause_all11.png`](../../experiments/E039_p8_root_cause_investigation/plots/loc_root_cause_all11.png).
- **Duplicate Row Verification:** `E-38` `raw_episodes.csv` contains `12` LoC rows across CCR arms because `A10_ccr_v3` and `A10b_asym_critic` refer to the identical selected policy (`seed = 90007`, `val_combined_be132966b587`), leaving **`11` unique CCR-arm LoC episodes**.
- **Bit-Identical Replay Verification:** Replaying all `11` episodes under the same RNG stream reproduced the stored `E-38` RMS attitude errors to **`max_abs_diff = 1.421e-14°`** (limit `<= 1.0e-6°`).

### 1.1 Per-Episode Forensic Timeline (`11/11` Cases)

| Arm (`Seed`) | Fault Sample | `eps_g` | Orig RMS (`°`) | `A7Z` RMS (`°`) | `[st_start, st_end]` (`s`) | `t_last_recov` / `t_earliest_irrec` (`s`) | Biased RW | `min g_bw` | `t_collapse` (`s`) | `t_M3` (`s`) | `t_mom_sat` (`s`) | `mean ||tau_rl||` ST |
|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| **`A10b` (`90007`)** | `val_combined_be132966b587` | `0.015` | `65.547` | `0.643` | `[49.11, 75.07]` | `43.4 / 43.6` | `RW1` | `0.000` | `88.4` | `55.4` | `None` | `0.000e+0` |
| `A10-eps0.025` (`90003`) | `val_combined_53bb2ce2b6e0` | `0.025` | `31.860` | `0.331` | `[40.70, 68.12]` | `72.6 / 72.8` | `RW2` | `0.000` | `92.0` | `47.0` | `None` | `3.987e-7` |
| `A10-no_G` (`90005`) | `val_combined_a5740dadeecb` | `0.015` | `34.925` | `0.453` | `[42.86, 70.90]` | `48.2 / 48.4` | `RW0` | `0.000` | `99.6` | `49.2` | `None` | `1.579e-6` |
| `A10-no_alpha` (`90005`) | `val_combined_e71174a6b016` | `0.015` | `26.899` | `0.256` | `[43.58, 69.73]` | `88.0 / 88.2` | `RW1` | `0.000` | `71.8` | `49.8` | `None` | `1.078e-5` |
| `A10-no_rho` (`90003`) | `val_combined_fdf2481c96ec` | `0.015` | `71.433` | `0.523` | `[47.69, 78.69]` | `93.4 / 93.6` | `RW2` | `0.000` | `94.4` | `54.0` | `None` | `1.117e-4` |
| `A10-no_rho` (`90006`) | `val_combined_b398d2471891` | `0.015` | `54.197` | `0.179` | `[49.53, 76.10]` | `97.2 / 97.4` | `RW0` | `0.000` | `77.0` | `55.8` | `None` | `2.651e-4` |
| `A10-no_sup` (`90001`) | `val_combined_bb08f8116f67` | `0.015` | `41.844` | `0.132` | `[48.00, 76.62]` | `55.2 / 55.4` | `RW2` | `0.000` | `104.4` | `54.2` | `None` | `1.848e-7` |
| `A10-no_sup` (`90002`) | `val_combined_5e22e3cb5bed` | `0.015` | `68.180` | `0.242` | `[41.00, 66.21]` | `44.6 / 44.8` | `RW0` | `0.000` | `73.4` | `47.4` | `None` | `2.608e-6` |
| **`A10-noise` (`90005`)** | `val_combined_5eaafe8a3c04` | `0.015` | `92.086` | `0.366` | `[48.68, 78.98]` | `42.0 / 42.2` | `RW0` | `0.000` | `66.8` | `55.0` | `138.6` | `0.000e+0` |
| **`A10a` (`90002`)** | `val_combined_4d1e9d42d85f` | `0.015` | `11.895` | `0.139` | `[41.52, 71.62]` | `98.4 / 98.6` | `RW0` | `0.000` | `125.6` | `47.8` | `None` | `0.000e+0` |
| **`A10a` (`90008`)** | `val_combined_0c3ee0d58c37` | `0.015` | `94.178` | `0.323` | `[45.80, 75.71]` | `43.6 / 43.8` | `RW0` | `0.000` | `72.8` | `52.0` | `None` | `0.000e+0` |

### 1.2 Counterfactual & Deployment-Only Gate Ablations vs Kulhavý RLS Fix (`part_a_loc_root_cause.csv`)

| Counterfactual / Onboard Rule | Remaining LoCs (`/ 11`) | Full-Gate Core/Clean/Noise (`4` cases: `A10b`, `A10a×2`, `A10-noise`) | Ablation/eps0.025 (`7` cases) | Monotonicity Violations | Notes |
|---|---:|---:|---:|---:|---|
| **`zero_all`** (`tau_rl ≡ 0` all steps) | **`0 / 11`** (`0.132°–0.523°`) | `0 / 4` | `0 / 7` | `0` | Proves RL trigger shifted phase vs `A7Z`, enabling collapse |
| `window_st_only` (`tau_rl = 0` `[st_start, st_end]`) | `4 / 11` | **`4 / 4` STILL LoC** | `0 / 7` | `0` | Full-gate arms already had `alpha=0` or phase shifted before `st_start` |
| `window_st_plus_{5,10,15}s` | `4 / 11` | **`4 / 4` STILL LoC** | `0 / 7` | `0` | Post-ST reacquisition hold-off (`5–15 s`) does not rescue any of the `4` |
| `window_after_st` (`t >= st_end`) | `6 / 11` | `4 / 4` STILL LoC | `2 / 7` | `0` | — |
| `window_st_and_after` (`t >= st_start`) | `3 / 11` | `3 / 4` STILL LoC (`A10b`, `A10-noise`, `A10a 90008`) | `0 / 7` | `0` | Even zeroing forever from `st_start` fails on `3/4` because `t_irrec < st_start`! |
| **`onboard_st_hold{0,5,10,15}`** (`~st_valid \| rej + holdoff`) | `4 / 11` | **`4 / 4` STILL LoC** | `0 / 7` | `0` | Matches oracle ST windows; cannot fix `t_irrec < st_start` |
| **`onboard_gamma085`** (`gamma_obs < 0.85 -> alpha = 0`) | `4 / 11` | **`4 / 4` STILL LoC** | `0 / 7` | `0` | Fails on identical `4/4` cases (`11.895°–94.178°`) |
| `onboard_st_hold10_g080` | `4 / 11` | **`4 / 4` STILL LoC** | `0 / 7` | `0` | Combined ST hold-off + `gamma_obs < 0.80` still leaves `4/4` LoC |
| **`kulhavy_rls` (Rank-1 Directional Forgetting)** | **`0 / 11` (`0.0615°–0.4453°`)** | **`0 / 4` FIXED (`0.083°–0.149°`)** | **`0 / 7` FIXED (`0.062°–0.445°`)** | `—` (gate unchanged) | Fixes `11/11` LoCs; `A10b s90007`: **`65.547° -> 0.085°`** |

**Causal Mechanism Summary:**
1. In every case, wheel `biased_wheel_idx` is healthy (`g_true = 1.0`) with an additive bias of `0.025–0.030 N·m`, while another wheel suffers `0.285–0.910` effectiveness loss and the spacecraft experiences a `~25–30 s` star-tracker dropout.
2. During steady-state bias cancellation, commanded torque hovers at `u_eff ≈ -b_true`, making regressor `phi = [u_eff, 1]^T` nearly constant (rank-1). `OnlineCapabilityEstimator` (`capability.py:438-441`) runs `p_pred = p_pred / lam + diag(...)` isotropically across *both* eigenvalues of `P` whenever `|u_eff| >= _exc_thresh`. This inflates the unexcited direction orthogonally to `phi` by `1/0.992^k`, eventually collapsing **`g_hat_bw -> 0.000`** (`t_rls_g_collapse_s = 66.8–125.6 s`, `rls_g_bw_final = 3.0e-6 .. 6.1e-4`), corrupting `cap_alloc`, saturating attitude control, and causing LoC (only `1/11` hits momentum saturation `t_first_mom_sat_s = 138.6 s`; `10/11` tumble strictly via allocator gain inversion).
3. On `A10b s90007` (`val_combined_be132966b587`), `M3` latches `6.3 s` after `st_start` (`t = 55.4 s`) and **the full CCR gate already kept `tau_rl = 0` throughout the entire ST dropout** (`mean_rl_during_st_nm = 0.0`) and up to `t = 88 s`. Yet zeroing `tau_rl` up to `t = 43.4 s` recovers (`0.398°`), whereas allowing a small `<= 0.015 N·m` residual through `t = 43.6 s` shifts the pre-outage wheel excitation sequence just enough that isotropic RLS collapses at `t = 88.2->88.4 s` (`65.422°`). Hence **no deployment-only ST-outage or `gamma_obs` gate rule can cure this failure mode** (`4/4` full-gate LoCs remain even when zeroing all RL from `t >= st_start` on `3/4` cases!).

---

## 2. Part B — Failure-Region Sizing (`4,224` Episodes Across `128` Clusters)

- **Source Files:** [`part_b_failure_region_summary.csv`](../../experiments/E039_p8_root_cause_investigation/analysis/part_b_failure_region_summary.csv), [`part_b_overlap.json`](../../experiments/E039_p8_root_cause_investigation/analysis/part_b_overlap.json), [`part_b_cmaes_trace.csv`](../../experiments/E039_p8_root_cause_investigation/analysis/part_b_cmaes_trace.csv), [`failure_region_sizing.png`](../../experiments/E039_p8_root_cause_investigation/plots/failure_region_sizing.png).
- **Sampling Design (Strictly Controllable `val combined`):** `64` local Sobol neighbors (within ±20% normalized box around the failing cluster, seeds `7001..7064`) + `64` local CMA-ES candidates targeting `A10b s90007` (8 gens × 8 pop, seeds `7101..7164`) = **`128` independent fault clusters** evaluated across `A10b` (8 seeds), `A10a` (8 seeds), `A6_rl_oracle_gate` (8 seeds), `A7R_random_residual` (8 seeds + seed 0), and `A7Z_zero_residual` (`128 × 33 = 4,224` episodes).

| Arm Group (`Part B: 128 val combined clusters`) | `n_ep` | Ep LoC (`k/n`, rate) | Ep 95% CP CI (`UB95`) | `k_clusters` (`/128`) | Cluster Rate (`UB95`) | Med / p95 / Max RMS (`°`) |
|---|---:|---|---|---:|---|---:|
| **`A10b_asym_critic`** (pooled `8` seeds) | `1,024` | **`7 / 1024` (`0.684%`)** | `[0.275%, 1.403%]` (`1.280%`) | `6 / 128` | `4.688%` (`9.042%`) | `0.199 / 0.616 / 94.272` |
| `  └─ Sobol (64)` / `CMA-ES (64)` | `512 / 512` | `3 / 512` / `4 / 512` | `UB95: 1.507% / 1.779%` | `3 / 64` / `3 / 64` | `4.688% / 4.688%` | `max: 87.741 / 94.272` |
| `  └─ Per-seed LoC count (128 clusters each)` | `8 × 128` | `s90004/05/07: 0`; `s90001/03/06: 1`; `s90002/08: 2` | per-seed `0/128` `UB95 = 2.313%` | `5` single-seed + `1` two-seed | — | CMA-ES `s90007` target: `0/64` LoC (`max 1.355°`) |
| **`A10a_clean_obs`** (pooled `8` seeds) | `1,024` | **`2 / 1024` (`0.195%`)** | `[0.024%, 0.704%]` (`0.614%`) | `2 / 128` | `1.563%` (`4.837%`) | `0.216 / 0.659 / 45.553` |
| **`A7R_random_residual`** (pooled `8` fixed seeds) | `1,024` | **`3 / 1024` (`0.293%`)** | `[0.060%, 0.854%]` (`0.755%`) | `3 / 128` | `2.344%` (`5.946%`) | `0.206 / 0.619 / 61.544` |
| `A7R_random_residual` (`seed 0` only) | `128` | `0 / 128` (`0.000%`) | `[0.000%, 2.841%]` (`2.313%`) | `0 / 128` | `0.000%` (`2.313%`) | `0.209 / 0.652 / 1.390` |
| **`A7Z_zero_residual`** (`tau_rl ≡ 0`) | `128` | **`1 / 128` (`0.781%`)** | `[0.020%, 4.276%]` (`3.652%`) | `1 / 128` | `0.781%` (`3.652%`) | `0.250 / 0.603 / 26.701` |
| **`A6_rl_oracle_gate`** *(privileged oracle capability)* | `1,024` | **`0 / 1024` (`0.000%`)** | `[0.000%, 0.360%]` (`0.292%`) | `0 / 128` | `0.000%` (`2.313%`) | `0.065 / 0.117 / 0.173` |

- **Structural vs Policy-Specific Conclusion:** The failure region is **structural (onboard RLS collinearity instability coupled with chaotic closed-loop trajectory sensitivity), NOT policy-specific**:
  1. `A7Z_zero_residual` (`tau_rl ≡ 0`) itself suffers `1/128` LoC (`26.701°` Sobol) in the exact same neighborhood.
  2. `A7R_random_residual` (pure random bounded noise through the full gate) fails `3/1024` (`max 61.544°`), on seeds `4, 5, 7`.
  3. Among `A10b`'s `6` failing clusters across `1,024` episodes (`8` seeds), `5/6` fail on only `1/8` seeds and `1/6` fails on `2/8` seeds; local CMA-ES explicitly optimizing against `A10b s90007` found `0/64` LoCs (`max 1.355°`) even while other policies hit `94.272°` on those samples; and **`Jaccard(A10b_failing_clusters, A10a_failing_clusters) = 0.0`**.
  4. Privileged **`A6_rl_oracle_gate`** (using true `h` and `b`) achieves **`0/1024` LoCs** (`UB95 = 0.292%`, `max = 0.173°`) on the identical `128` clusters.

---

## 3. Part C — `A7R` (`0.944`) vs `A10b` (`1.031`) Excitation, RLS Error & Stiction Analysis

- **Source Files:** [`part_c_a7r_vs_a10b_summary.csv`](../../experiments/E039_p8_root_cause_investigation/analysis/part_c_a7r_vs_a10b_summary.csv), [`a7r_vs_a10b_excitation_stiction.png`](../../experiments/E039_p8_root_cause_investigation/plots/a7r_vs_a10b_excitation_stiction.png), [`run_p8_e38_multiseed_and_selection.py`](../../scripts/run_p8_e38_multiseed_and_selection.py#L322-L327).
- **Finding 1 — `E-38` `A7R` (`0.9441`) Was a Per-Episode RNG-Seed Draw Artifact:** In [`run_p8_e38_multiseed_and_selection.py:322-327`](../../scripts/run_p8_e38_multiseed_and_selection.py#L322-L327), `A7R_random_residual` logged `train_seed = 0` while passing **`random_seed = fs.sample_seed`** per episode (`GMR = 0.9441`). Evaluating `A7R` deterministically with fixed `random_seed = 0` (`GMR = 1.0716`) or pooled across `8` fixed seeds `0..7` (`GMR = 1.0661`, `960` eps) eliminates the illusory advantage over `A10b` (`1.0311`, `1.0007` excl. its single LoC row):

| Arm (`E-38 n_val=120`) | Stratum | `n` (`LoC`) | `GMR vs A7Z` | Med / p95 / `CVaR10` (`°`) | `eff_rmse` post | `delta_h_mean` (`p90`) | `min_rls_g_healthy` | Healthy `g`-Collapse Rate (`k/n`) | Stiction Stuck Frac | RW Zero Crossings |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|
| **`A7Z_zero_residual`** | `nominal` | `24 (0)` | `1.0000` | `0.112 / 0.138 / 0.145` | `0.1637` | `0.1937 (0.2266)` | `0.921` | `0.0%` (`0/24`) | `0.000017` | `0.292` |
| `A7R_pooled_8seeds` | `nominal` | `192 (0)` | `1.0002` | `0.113 / 0.140 / 0.147` | `0.1614` | `0.1925 (0.2243)` | `0.920` | `0.0%` (`0/192`) | `0.000030` | `0.292` |
| `A10b_asym_critic` (`8s`) | `nominal` | `192 (0)` | **`0.9744`** | `0.110 / 0.143 / 0.146` | `0.1636` | `0.1932 (0.2250)` | `0.922` | `0.0%` (`0/192`) | `0.000020` | `0.292` |
| **`A7Z_zero_residual`** | `bias_stiction` | `24 (0)` | `1.0000` | `0.049 / 0.576 / 0.565` | `0.1762` | `0.2214 (0.2470)` | `0.473` | **`37.5%` (`9/24`)** | `0.000215` | `0.375` |
| `A7R_pooled_8seeds` | `bias_stiction` | `192 (0)` | `0.9935` | `0.048 / 0.489 / 0.512` | `0.1826` | `0.2246 (0.2463)` | `0.483` | **`40.6%` (`78/192`)** | `0.000212` | `0.375` |
| `A10b_asym_critic` (`8s`) | `bias_stiction` | `192 (0)` | **`0.9596`** | `0.044 / 0.506 / 0.510` | `0.1822` | `0.2266 (0.2482)` | `0.463` | **`44.3%` (`85/192`)** | `0.000242` | `0.396` |
| **`A7Z_zero_residual`** | `partial_eff` | `24 (0)` | `1.0000` | `0.035 / 0.042 / 0.042` | `0.2984` | `0.4378 (0.5302)` | `0.999` | `0.0%` (`0/24`) | `0.000069` | `0.417` |
| `A7R_pooled_8seeds` | `partial_eff` | `192 (0)` | `0.9997` | `0.035 / 0.043 / 0.043` | `0.2995` | `0.4397 (0.5386)` | `0.998` | `0.0%` (`0/192`) | `0.000069` | `0.417` |
| `A10b_asym_critic` (`8s`) | `partial_eff` | `192 (0)` | **`0.9973`** | `0.035 / 0.042 / 0.042` | `0.3004` | `0.4421 (0.5461)` | `1.004` | `0.0%` (`0/192`) | `0.000081` | `0.438` |
| **`A7Z_zero_residual`** | `combined` | `24 (0)` | `1.0000` | `0.249 / 0.689 / 0.774` | `0.2693` | `0.3793 (0.5390)` | `0.008` | **`95.8%` (`23/24`)** | `0.000070` | `0.542` |
| `A7R_pooled_8seeds` | `combined` | `192 (0)` | `1.3864` | `0.373 / 0.975 / 1.032` | `0.2719` | `0.3785 (0.5515)` | `0.009` | **`96.9%` (`186/192`)** | `0.000076` | `0.688` |
| `A10b_asym_critic` (`8s`) | `combined` | `192 (1)` | `1.2533` (`1.079`*) | `0.180 / 0.668 / 4.159` | `0.2913` | `0.4121 (0.5721)` | `0.014` | **`96.9%` (`186/192`)** | `0.000134` | `0.635` |
| **`A7Z_zero_residual`** | `mismatch` | `24 (0)` | `1.0000` | `0.033 / 0.043 / 0.044` | `0.1684` | `0.2152 (0.2220)` | `1.044` | `0.0%` (`0/24`) | `0.000091` | `0.500` |
| `A7R_pooled_8seeds` | `mismatch` | `192 (0)` | `0.9999` | `0.033 / 0.044 / 0.044` | `0.1633` | `0.2060 (0.2153)` | `1.047` | `0.0%` (`0/192`) | `0.000089` | `0.500` |
| `A10b_asym_critic` (`8s`) | `mismatch` | `192 (0)` | **`0.9974`** | `0.032 / 0.044 / 0.044` | `0.1662` | `0.2101 (0.2185)` | `1.043` | `0.0%` (`0/192`) | `0.000091` | `0.500` |
| `A7Z_zero_residual` | **OVERALL** | `120 (0)` | `1.0000` | `0.049 / 0.504 / 0.561` | `0.2152` | `0.2895 (0.3530)` | `0.689` | `26.7%` (`32/120`) | `0.000093` | `0.425` |
| `A7R_seed0_e38` (fixed `0`) | **OVERALL** | `120 (0)` | `1.0716` | `0.050 / 0.576 / 0.698` | `0.2160` | `0.2895 (0.3556)` | `0.682` | `28.3%` (`34/120`) | `0.000088` | `0.442` |
| `A7R_pooled_8seeds` | **OVERALL** | `960 (0)` | `1.0661` | `0.048 / 0.508 / 0.616` | `0.2157` | `0.2883 (0.3552)` | `0.691` | `27.5%` (`264/960`) | `0.000095` | `0.454` |
| **`A10b_asym_critic` (`8s`)** | **OVERALL** | `960 (1)` | `1.0311` (`1.0007`*) | `0.046 / 0.468 / 1.213` | `0.2207` | `0.2968 (0.3620)` | `0.689` | `28.2%` (`271/960`) | `0.000113` | `0.452` |

*\*`A10b_excl_loc_row`: drops only the single LoC observation row `s90007 val_combined_be132966b587` (`191`/`959` rows).*

- **Excitation & Stiction Conclusion:** Random gated noise (`A7R`, `0.000547 N·m` mean vs `0.000606 N·m` for `A10b`) **fails to prevent isotropic RLS collinearity collapse**: healthy-wheel `g_hat < 0.05` collapse occurs in **`95.8%–96.9%`** of `combined` episodes and **`37.5%–44.3%`** of `bias_stiction` episodes across all three arms (`A7Z`, `A7R`, `A10b`), while `0.0%` occur in `nominal`, `partial_eff`, or `mismatch`. Nor does `A7R` reduce `stiction_stuck_frac` (`0.000095` vs `0.000093` `A7Z`) or improve `rls_info_min_sv` (`0.404` vs `0.470` `A7Z` in `combined`).

---

## 4. Part D — Generalization Gap, `A10-aftc_backbone` vs `A8`, & Labelled Secondary/Exploratory Metrics

- **Source Files:** [`part_d_summary.json`](../../experiments/E039_p8_root_cause_investigation/analysis/part_d_summary.json), [`part_d_aftc_vs_a8.csv`](../../experiments/E039_p8_root_cause_investigation/analysis/part_d_aftc_vs_a8.csv), [`part_d_info_gap_a6_vs_a10.csv`](../../experiments/E039_p8_root_cause_investigation/analysis/part_d_info_gap_a6_vs_a10.csv), [`part_d_precision_safety_tradeoff.csv`](../../experiments/E039_p8_root_cause_investigation/analysis/part_d_precision_safety_tradeoff.csv).

### 4.1 `E-37` -> `E-38` Generalization Gap (2×2 Cross-Panel Evaluation, `1,620` Episodes)

| Policy Cohort | Eval Panel | `n_rows` (`LoC`) | `GMR vs A7Z` | `GMR excl. LoC clusters` | Per-Seed `GMR` Range |
|---|---|---:|---:|---:|---:|
| `E-37 A10b / hp0_base` (`2` seeds: `90101..90102`) | `E-37 val` (`n=60`) | `120 (0)` | `0.9230` | `0.9230` | `0.8952 .. 0.8992` |
| `E-37 A10b / hp0_base` (`2` seeds: `90101..90102`) | `E-38 val` (`n=120`) | `240 (1)` | **`1.0788`** | **`1.0309`** | `0.9876 .. 1.0855` |
| `E-37 A10a / hp4` (`2` seeds: `90101..90102`) | `E-37 val` (`n=60`) | `120 (0)` | `0.8919` | `0.8919` | `0.8533 .. 0.8777` |
| `E-37 A10a / hp4` (`2` seeds: `90101..90102`) | `E-38 val` (`n=120`) | `240 (0)` | **`1.0109`** | **`1.0109`** | `0.9687 .. 0.9808` |
| `E-38 A10b / hp0_base` (`8` seeds: `90001..90008`) | `E-37 val` (`n=60`) | `480 (0)` | **`0.9695`** | **`0.9695`** | `0.8488 .. 0.9618` |
| `E-38 A10b / hp0_base` (`8` seeds: `90001..90008`) | `E-38 val` (`n=120`) | `960 (1)` | **`1.0311`** | **`1.0100`** | `0.9108 .. 1.0208` |
| `E-38 A10a / hp4` (`8` seeds: `90001..90008`) | `E-37 val` (`n=60`) | `480 (0)` | **`0.9734`** | **`0.9734`** | `0.8571 .. 1.0059` |
| `E-38 A10a / hp4` (`8` seeds: `90001..90008`) | `E-38 val` (`n=120`) | `960 (2)` | **`1.0586`** | **`1.0100`** | `0.9345 .. 1.0406` |

- **Two Drivers Documented:** (1) **Finite-`val` HP screening optimism** (`n_val = 60`, `2` seeds): `E-37`'s winning 2-seed cohorts score `0.9230` (`A10b`) / `0.8919` (`A10a`) on `E-37 val`, whereas `8` independent `E-38` seeds score `0.9695` / `0.9734` on that same `E-37` panel; and (2) **Panel composition + arithmetic-mean-before-log LoC amplification**: on `E-38` `n_val = 120`, excluding LoC clusters keeps both 8-seed arms near neutral (`1.0100`), whereas one single-seed `65.55°` collapse inside a 8-seed cluster mean lifts cluster GMR from `1.0100` to `1.0311` (and for 2 seeds on `E-37 A10b`, from `1.0309` to `1.0788`).

### 4.2 Exploratory `A10-aftc_backbone` Relative to `A8_aftc` (`E-38` `n_val = 120`)

| Stratum | `A10-aftc` LoC | `A8` LoC | `A10-aftc / A8` GMR Ratio | `A10-aftc / A7Z` GMR | `A10-aftc` Med (`°`) | `A8` Med (`°`) | `A10-aftc` p95 (`°`) | `A8` p95 (`°`) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `nominal` | `0` | `0` | **`1.0000×`** | `0.4766` | `0.0286` | `0.0286` | `0.0335` | `0.0332` |
| `bias_stiction` | `0` | `0` | **`1.2337×`** | `0.8973` | `0.0400` | `0.0431` | `0.3831` | `0.3050` |
| `partial_eff` | `0` | `0` | **`0.9994×`** | `0.9920` | `0.0297` | `0.0298` | `0.0483` | `0.0475` |
| `combined` | `0` | `0` | **`1.2531×`** | `0.8462` | `0.1204` | `0.1041` | `0.4581` | `0.4551` |
| `mismatch` | `0` | `0` | **`0.9997×`** | `0.9445` | `0.0286` | `0.0286` | `0.0329` | `0.0330` |
| **`OVERALL`** | `0` | `0` | **`1.0909×`** | `0.8055` | `0.0315` | `0.0315` | `0.3642` | `0.3267` |

Exploratory `A10-aftc_backbone` (outside `F1–F3`, non-P6) preserves `0/960` LoC and tracks `A8_aftc` cleanly in `nominal` (`1.0000×`), `partial_eff` (`0.9994×`), and `mismatch` (`0.9997×`), while adding `+23.4%` (`bias_stiction`) and `+25.3%` (`combined`) log-RMS ratio (`1.0909×` overall) relative to `A8`.

### 4.3 Labelled Secondary / Exploratory Endpoints (`NOT H1–H7 Primary Endpoints`)

- **Secondary/Exploratory — Observable vs Privileged Information Gap (`A6_rl_oracle_gate` vs `A10b_asym_critic`, [`part_d_info_gap_a6_vs_a10.csv`](../../experiments/E039_p8_root_cause_investigation/analysis/part_d_info_gap_a6_vs_a10.csv)):** `A10b / A6` GMR ratio is `1.4795×` (`nominal`), `0.7218×` (`bias_stiction`, where `A10b` med `0.0442°` vs `A6` `0.1523°`), `1.0491×` (`partial_eff`), **`3.2041×` (`combined`**, `0.1801°` vs `0.0638°` med; `4.159°` vs `0.111°` `CVaR10`), `1.0244×` (`mismatch`), and **`1.2975×` overall**.
- **Secondary/Exploratory — Precision–Safety Trade-Off (`IQM + 2.0 * LoC_rate`, [`part_d_precision_safety_tradeoff.csv`](../../experiments/E039_p8_root_cause_investigation/analysis/part_d_precision_safety_tradeoff.csv)):** Representative dev values on `E-38 n=120`: `A8_aftc` `0.0343`, `A10-aftc_backbone` `0.0346`, `A6` `0.0496`, `A7R` `0.0674`, `A10-geom_G` `0.0687`, `A3/A7Z` `0.0709`, `A10-lqr_backbone` `0.0785`, `A4` `0.2278`, `A9` `0.2351`, `A10b` `0.2739`, `A4@0.06` `0.4356`, `A10a` `0.4824`, `A10-no_supervisor` `0.4826`, `A10-no_rho` `0.6248`.

---

## 5. Part E — Single Principled Fix Proposal (vs `"No Fix"` Option) & P6 Verification

### 5.1 Proposed Fix (ONE Proposal): Kulhavý (1987) Rank-1 Directional Forgetting in `OnlineCapabilityEstimator`

- **Exact Code Change (Unapplied — Awaiting Researcher Approval):**
  In [`capability.py`](../../src/adcs/estimation/capability.py#L428-L450), replace the isotropic scalar covariance scaling (`p_pred = p_pred / lam + diag(...)` on `excited` axes) inside `OnlineCapabilityEstimator.estimate()` with standard **Kulhavý (1987) rank-1 directional forgetting** restricted strictly to the 1D excited subspace spanned by regressor `phi` (`phi = [u_eff_i, 0]` dead-wheel, `[u_eff_i, 1]` excited, `[0, 1]` unexcited):
  $$\mathbf{p}_\phi = P \boldsymbol{\phi}, \qquad d = \boldsymbol{\phi}^\top \mathbf{p}_\phi > 10^{-18} \implies P_{\text{pred}} = P + \frac{1 - \lambda}{\lambda} \frac{\mathbf{p}_\phi \mathbf{p}_\phi^\top}{d} + \operatorname{diag}(q_g \mathbf{1}_{\text{excited}}, q_b).$$
- **Zero New Hyperparameters, Zero Retraining, Equal Treatment Across Arms:** Reuses existing `forgetting_factor = 0.992`, `process_noise_gain`, and `_q_bias`; leaves all `80` trained `E-38` actors, `A9_rl_rta`, `A8_aftc`, backbones, rewards, `DeterministicAuthorityGate`, and supervisor unchanged, and applies uniformly to every RLS-using arm (`A3`, `A7Z`, `A7R`, `A10*`, `A4`, `A9`).
- **Why Gate-Only ST-Outage / Hold-Off Was NOT Proposed Instead:** Per Part A (§1.2) and Part B (§2), ST-outage/hold-off/`gamma_obs` gate rules fail on **`4/4`** full-gate core LoCs (`A10b s90007`, `A10a s90002`, `A10a s90008`, `A10-noise s90005`) and cannot eliminate `A7Z`'s `1/128` isotropic-RLS LoC.

### 5.2 Verification Results (`part_e_fix_verification.json`, `6,216` Episodes + `2,000` P6 Lyapunov Checks)

1. **Part A (`11` LoC cases):** **`0 / 11` LoC** (down from `11/11`; RMS `0.0615°–0.4453°`; **`A10b s90007`: `65.547° -> 0.085°`**).
2. **Part B (`3,200` combined episodes across `128` clusters, [`part_e_fixed_on_part_b_summary.csv`](../../experiments/E039_p8_root_cause_investigation/analysis/part_e_fixed_on_part_b_summary.csv)):**
   - **`A10b_asym_critic` (`8` seeds):** **`0 / 1,024` LoC** (`UB95 = 0.292%`), med `0.100°`, p95 `0.177°`, **`max = 0.244°`** (down from `94.272°`!).
   - **`A10a_clean_obs` (`8` seeds):** **`0 / 1,024` LoC** (`UB95 = 0.292%`), med `0.101°`, p95 `0.172°`, **`max = 0.228°`**.
   - **`A7R_random_residual` (`8` seeds):** **`0 / 1,024` LoC** (`UB95 = 0.292%`), med `0.100°`, p95 `0.176°`, **`max = 0.233°`**.
   - **`A7Z_zero_residual` (`128` eps):** **`0 / 128` LoC** (`UB95 = 2.313%`), med `0.102°`, p95 `0.178°`, **`max = 0.232°`** (down from `26.701°`!).
3. **`E-38` `n_val = 120` Panel Re-Check (`3,000` episodes, [`part_e_fixed_on_e38_120_summary.csv`](../../experiments/E039_p8_root_cause_investigation/analysis/part_e_fixed_on_e38_120_summary.csv)):**

| Arm (`E-38 n=120` under Kulhavý RLS) | `n_rows` | LoC | `GMR vs A7Z` | Med / IQM / p95 / `CVaR10` (`°`) | `eff_rmse` | `delta_h_mean` (`p90`) | Healthy `g`-Collapse | `max ||tau_rl||` (`N·m`) |
|---|---:|---:|---:|---|---:|---:|---:|---:|
| **`A7Z_zero_residual`** | `120` | **`0`** | `1.0000` | `0.0407 / 0.0513 / 0.1326 / 0.1374` | `0.1790` | `0.2636 (0.3097)` | **`0.0%` (`0/120`)** | `0.00000` |
| **`A10b_asym_critic`** (`8` seeds) | `960` | **`0`** | **`0.9981`** | `0.0406 / 0.0496 / 0.1429 / 0.1457` | `0.1773` | `0.2608 (0.3075)` | **`0.0%` (`0/960`)** | `0.01095` |
| **`A10a_clean_obs`** (`8` seeds) | `960` | **`0`** | **`0.9402`** | `0.0391 / 0.0456 / 0.1142 / 0.1190` | `0.1739` | `0.2571 (0.3038)` | **`0.0%` (`0/960`)** | `0.01102` |
| **`A7R_random_residual`** (`8` fixed seeds) | `960` | **`0`** | **`0.9987`** | `0.0406 / 0.0510 / 0.1340 / 0.1372` | `0.1714` | `0.2552 (0.3019)` | **`0.0%` (`0/960`)** | `0.01096` |

   *(Stratum note under Kulhavý RLS: `A10a` reaches `nominal GMR = 0.7994`, `combined = 0.9653`; `A10b` reaches `nominal = 0.9924`, `bias_stiction = 0.9991`, `combined = 0.9989`, `partial_eff = 1.0011`, `mismatch = 0.9991`; baseline `A7Z` itself improves dramatically on `bias_stiction` med `0.049° -> 0.036°` / `CVaR10 0.565° -> 0.044°` and `combined` med `0.249° -> 0.093°` / `CVaR10 0.774° -> 0.143°`.)*

4. **`V3-P6` Bounded-Influence & Clamp Verification (`part_e_fix_verification.json`):**
   - `rls_change_strictly_outside_gate = true`; `max ||tau_rl,gated|| = 0.01000 N·m` (Part B) and `0.01102 N·m` (`E-38` 120) `<= eps_g = 0.015 N·m` (`all_eps_g_0015_within_clamp = true`).
   - `2,000 / 2,000` ZOH Lyapunov checks pass (`zoh_min_margin = +0.0008415`, `all_zoh_pass = true`) and `2,000 / 2,000` nonlinear RK4 checks pass (`rk4_min_margin = +0.0008243`, `all_rk4_pass = true`), while tightening empirical RLS `delta_h_p90` (`0.362 -> 0.308` for `A10b`).
5. **Regression Check on `S0`, `S1`, `S4`, and Infeasible `S2_rw0_lock_val` (`part_e_s0_s4_regression.csv`):**
   - `S0_nominal_val` (`220`): `0.0810° -> 0.0811°`, `0` FA, `0` LoC.
   - `S1_rw2_severe25_test` (`220`): `0.0681° -> 0.0683°`, `0` FA, `0` LoC.
   - `S4_rw_bias_stiction_test` (`220`): **`0.5967° -> 0.0806°`**, spurious `M3` entry **`1 -> 0`**.
   - `S2_rw0_lock_val` (`220..224`, oracle-infeasible): **`5/5` detected & `5/5` correct M3 response** in both variants; however, detection latency increases (`ORIG: [5.0, 34.6, 36.6, 4.4, 69.8] s` vs `KULHAVY: [48.6, 35.2, 98.0, 5.8, 92.2] s`, `RMS` `[13.10°, 16.75°, 0.62°, 14.37°, 5.49°]` vs `[13.11°, 16.82°, 0.74°, 14.25°, 5.51°]`) because isotropic covariance inflation previously accelerated deficit growth on `S2`.

### 5.3 Trade-Offs, Pre-Declared Validation Seed Range & `"No Fix"` Alternative

- **Disclosed Trade-Offs of Kulhavý RLS Fix:**
  1. It modifies the shared `OnlineCapabilityEstimator` rather than `gate.py` alone (so `A3`, `A7Z`, and all RLS-based arms also benefit, lifting `A7Z` baseline `CVaR10` from `0.561° -> 0.137°`), while slightly delaying `M3` detection latency on infeasible `S2_rw0_lock_val` (though remaining `5/5` detected).
  2. Evaluated with frozen `E-38` actors without retraining, `A10b` moves from `Branch B/C` (`1/960` LoC, `1.0311`) to **`0/960` LoC and `0.9981` (`Branch B`)**, whereas unselected `A10a` improves to `0/960` LoC and `0.9402`. Because [`D-28`](../../../../docs/research/DECISIONS.md) is **NOT APPROVED**, `A10b_asym_critic` remains the current pre-registered `§5.5` winner unless you explicitly direct otherwise at approval.
- **Alternative — `"No Fix"` Option:** Leave `capability.py` completely untouched, accept [`D-28`](../../../../docs/research/DECISIONS.md) and freeze the `E-38` candidate set as-is, and report the isotropic-RLS `combined` tail (`1/960` `A10b` LoC, `2/960` `A10a` LoC, `1/128` `A7Z` LoC), `Branch B/C` characterization, and `H1` dev risk transparently into `V3-P9` / `V3-P11`.
- **Pre-Declared Unused `val` Seed Range for the Single Post-Approval Run (`n_val = 120 = 24 × 5` strata):**
  Declared in advance inside [`manifest.json`](../../experiments/E039_p8_root_cause_investigation/manifest.json) and untouched in `E-36`..`E-39`:
  - `nominal`: `8090..8113` · `bias_stiction`: `8140..8163` · `partial_eff`: `8190..8213` · `combined`: `8240..8263` · `mismatch`: `8420..8443`

---

**STOP — Awaiting Researcher Decision Before Any `codes/v3/src/` Edit, Re-Evaluation, or Candidate Freeze (`D-28` stays HELD):**
1. **Option 1 (Approve `kulhavy_rank1_directional_forgetting` Fix):** Authorize applying the rank-1 directional forgetting update in `capability.py`, running **one** verification evaluation on the pre-declared unused `val` seed range (`8090..8443`), and then freezing immediately regardless of outcome.
2. **Option 2 (`"No Fix"`):** Reject code changes, approve `D-28` as-is (`A10b_asym_critic` + isotropic RLS), and proceed to `V3-P9`/`V3-P10` freeze.
