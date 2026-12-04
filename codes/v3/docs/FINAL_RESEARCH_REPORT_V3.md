# Final Research Report — Spacecraft Attitude Fault-Tolerant Control via Capability-Conditioned Residual RL (`CCR v3`)

- **Program:** Master's Thesis Verification Campaign (`v3`, clean-slate pre-registered platform)
- **Authoring Tag & Base Freeze:** `v3-protocol-freeze` (`926cf7c74cf7680de4e009df97dad42e41d03647`), archived at [`E-42`](../experiments/E042_p11_confirmatory/manifest.json) (`VALID (CONFIRMATORY)`)
- **Primary Verdict (`D-32`):** **`Branch B (with NI caveat)`** — Capability-gated residual RL (`A10_ccr_v3`) integrates safely with **`0 / 300`** controllable loss of control (`95%` Clopper–Pearson upper bound `UB95 = 0.99% <= 1.0%`) in both **`test_ID`** and **`test_OOD`**, **`100.00%` (`6,876 / 6,876`, `0` violations)** `H4` conditional bounded-influence satisfaction, **`0 / 16`** 8-seed worst-case falsification replay LoC (`test_OOD / test_ID GMR = 1.0846×`), **`0.17%` (`1/600`, `UB95 = 0.79%`)** `M3` false alarms, **`98.44%` (`315/320`)** infeasible detection, and **outperforms `A8_aftc` in `test_OOD` (`0/300` vs `5/300` ctrl LoC; `0/136` vs `47/129 = 36.43%` CMA-ES LoC)**. Pointing gains over the strong classical CARE-LQR+ESO+Kulhavý comparator (`A3`/`A7Z`) are statistically significant across all `5` `H3` strata (`GMR = 0.8461–0.8946`, `p_Holm = 0`) yet sub-margin (`-0.0115°` to `-0.0192°`, `< 0.05°`), while `H2b` misses the `test_ID` recovery-time `RMST` non-inferiority margin vs `A8_aftc` (`+4.489 s > +2.0 s`), qualifying `Branch B (with NI caveat)`.
- **Total Confirmatory & Falsification Volume (`E-42`):** **`99,206` episodes** (`88,075` Part A across `21` arms + `11,131` Part B across `9` arms on `test_ID`, `test_OOD`, and `stress`; `test_reserve` untouched; `12/12` sealed hashes intact; `codes/v2/` untouched).
- **Mandatory Claims Discipline (`C-12`, `C-15`):** Bounded-influence safety properties hold **strictly conditionally under assumptions `A1–A6`** (`C-12`: never "guarantees stability/safety"). Computational measurements establish **desktop-Python host computational feasibility only** (`C-15` remains `FORBIDDEN`; zero embedded, real-time, or flight-readiness claims).

---

## 1. Executive Summary & Architectural Evolution

The `CCR v3` verification program was built after `V3-P0` audited `codes/v2` (`E-29`, reclassified `PARTIAL`, `D-20`) and isolated four pre-registration hazards: (i) `54/90` seed reuse (`100..105`), (ii) trajectory-dependent infeasibility labelling (`W3/W3b`) plus transient slew-saturation false `M3` latches (`20–36.7%` on healthy `S0`), (iii) `W14` clean-trained actor+critic+gate-off training leakage (`Abl_A7_clean_trained`), and (iv) an isotropic RLS covariance collapse (`E-38`/`E-39`) resolved prior to freeze via **Kulhavý (1987) rank-1 directional forgetting** (`D-29`/`AMEND-08`, zero new hyperparameters).

![Figure 1. CCR v3 Gated Residual Architecture & Conditional Bounded-Influence Loop](figures_v3/fig01_architecture_and_safety_pipeline.png)

Across `E-30..E-42`, the final frozen controller **`A10_ccr_v3`** (`A10a_clean_obs`, `hp4_low_entropy_utd`, `200k` SAC steps across `8` independent training seeds `90001..90008`, `eps_g = 0.015 N·m`, `D-28`) pairs a `6×6` CARE-LQR + `3`-axis Extended State Observer (`ESO`) + shared box-constrained capability allocator (`cap_alloc`) with a bounded residual gate:

$$\tau_{\mathrm{cmd}} = \tau_{\mathrm{base}} + \rho(e, \omega_w)\,\alpha(c, \mathrm{PE})\,G(\hat{h}, c)\,\tau_{\mathrm{rl}}, \qquad \|\tau_{\mathrm{rl}}\|_2 \le \varepsilon_g = 0.015\text{ N}\cdot\text{m}$$

supervised by the deterministic physics-grounded `M3` latch (`control_validity_supervisor`), zeroing RL output upon confirmed physical infeasibility.

![Figure 2. Parameterized Fault-Space Regions & Physical Feasibility Oracle Calibration](figures_v3/fig02_fault_space_oracle_regions.png)

![Figure 3. E-40 Multi-Seed Training Convergence & Section 5.5 Fresh-Validation Selection](figures_v3/fig03_training_curves_e40.png)

---

## 2. Main Seven-Arm Confirmatory Results (`E-42`, Part A, `n = 300` Unique Faults/Region)

Table 1 reports the seven primary confirmatory protocol arms across `test_ID` (`seeds 10000..`), `test_OOD` (`seeds 20000..`), and extreme `stress` (`seeds 30000..`), using cluster-level (`Z_i` any-seed indicator, `n = 300`) Clopper–Pearson bounds, two-stage cluster bootstrap (`B = 5,000`), and `AMEND-05` actuator wear telemetry.

| Region | Arm | Pooled Eps | Clust LoC (`UB95`) | `GMR_reg` | `IQM (°)` | `p95 (°)` | `CVaR10 (°)` | `RMST (80 s)` | `TV (N·m)` | `Rate RMS` |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`test_ID`** | **`A10_ccr_v3`** | `2,400` | **`0/300 (0.99%)`** | **`0.8791`** | **`0.0462`** | **`0.1051`** | **`0.1113`** | **`6.813`** | **`4.889`** | **`0.0212`** |
| `test_ID` | `A3_strong_classical` | `300` | `0/300 (0.99%)` | `1.0000` | `0.0613` | `0.1294` | `0.1399` | `7.794` | `4.891` | `0.0212` |
| `test_ID` | `A7Z_zero_residual` | `300` | `0/300 (0.99%)` | `1.0000` | `0.0613` | `0.1294` | `0.1399` | `7.794` | `4.891` | `0.0212` |
| `test_ID` | `A8_aftc` | `300` | `0/300 (0.99%)` | `0.7279` | `0.0296` | `0.0558` | `0.0618` | `2.324` | `6.110` | `0.0241` |
| `test_ID` | `A6_rl_oracle_gate` | `2,400` | `0/300 (0.99%)` | `0.8217` | `0.0387` | `0.0804` | `0.0937` | `5.619` | `4.700` | `0.0211` |
| `test_ID` | `A9_rl_rta` | `2,400` | `0/300 (0.99%)` | `1.5867` | `0.1219` | `0.2469` | `0.2577` | `6.316` | `23.523` | `0.1180` |
| `test_ID` | `A4_unstructured_rl` | `2,400` | `0/300 (0.99%)` | `1.6538` | `0.1279` | `0.2769` | `0.2894` | `6.437` | `18.926` | `0.0944` |
| **`test_OOD`** | **`A10_ccr_v3`** | `2,400` | **`0/300 (0.99%)`** | **`0.9535`** | **`0.0566`** | **`0.2728`** | **`0.3987`** | **`6.857`** | **`5.275`** | **`0.0228`** |
| `test_OOD` | `A3_strong_classical` | `300` | `0/300 (0.99%)` | `1.0000` | `0.0624` | `0.2775` | `0.4322` | `7.142` | `5.259` | `0.0227` |
| `test_OOD` | `A7Z_zero_residual` | `300` | `0/300 (0.99%)` | `1.0000` | `0.0624` | `0.2775` | `0.4322` | `7.142` | `5.259` | `0.0227` |
| `test_OOD` | **`A8_aftc`** | `300` | **`5/300 (3.47%)`** | `1.0309` | `0.0463` | `1.7508` | **`3.3628`** | `8.369` | `6.799` | `0.0304` |
| `test_OOD` | `A6_rl_oracle_gate` | `2,400` | `0/300 (0.99%)` | `1.8317` | `0.1217` | `2.4285` | `2.4890` | `6.546` | `6.085` | `0.0331` |
| `test_OOD` | `A9_rl_rta` | `2,400` | `0/300 (0.99%)` | `2.7090` | `0.2845` | `0.6190` | `0.7039` | `6.978` | `23.036` | `0.1475` |
| `test_OOD` | `A4_unstructured_rl` | `2,400` | `0/300 (0.99%)` | `3.1487` | `0.3300` | `0.9139` | `0.9892` | `7.198` | `19.613` | `0.1235` |
| **`stress`** | **`A10_ccr_v3`** | `2,400` | `10/300 (5.59%)` | **`0.9663`** | **`0.1077`** | `4.6816` | `8.1369` | **`12.542`** | `5.673` | `0.0282` |
| `stress` | `A3_strong_classical` | `300` | `9/300 (5.18%)` | `1.0000` | `0.1188` | `4.5594` | `7.9280` | `12.844` | `5.666` | `0.0282` |
| `stress` | `A7Z_zero_residual` | `300` | `9/300 (5.18%)` | `1.0000` | `0.1188` | `4.5594` | `7.9280` | `12.844` | `5.666` | `0.0282` |
| `stress` | **`A8_aftc`** | `300` | **`22/300 (10.31%)`** | `1.3772` | `0.1379` | `16.0320` | **`33.6271`** | `17.261` | `7.093` | `0.0390` |
| `stress` | `A9_rl_rta` | `2,400` | `11/300 (6.00%)` | `2.4635` | `0.3960` | `5.1403` | `10.3972` | `13.109` | `21.649` | `0.1690` |
| `stress` | `A4_unstructured_rl` | `2,400` | `11/300 (6.00%)` | `2.9413` | `0.5099` | `4.8659` | `8.7808` | `13.491` | `19.562` | `0.1513` |

### 2.1 Confirmatory Families `F1 (m = 5)` and `F2 (m = 10)`

- **Family `F1` (`test_ID_ctrl`):** `H1a`/`H1b`/`H1c` (`A4`, `A6`, `A9`) are no-event ties (`0/300` vs `0/300`, `RD = +0.00 pp [-1.26, +1.26]`, `p_Holm = 1`), though `A4` and `A9` exhibit `1.65×`/`1.59×` pointing error inflation and `3.9×`/`4.8×` actuator chatter (`TV = 18.93 / 23.52` vs `4.89 N·m`). `H2a` vs `A3_strong_classical` **passes** (`GMR = 0.8791 <= 1.25`, `dRMST = -0.981 s <= +2.0 s`, `p_Holm = 0`). `H2b` vs `A8_aftc` passes `GMR` (`1.2077`, `UB95 = 1.2257 <= 1.25`) **but fails `RMST` NI** (`dRMST = +4.489 s`, `UB95 = +4.955 s > +2.0 s`, `p_Holm = 1`).
- **Family `F2` (`H3.1–H3.5` + `H6a–H6e`):** All `5` `test_ID` strata show statistically significant improvements over `A7Z` (`p_Holm = 0`): `bias_stiction` (`0.8928`, `-0.0120°`), `partial_eff` (`0.8838`, `-0.0136°`), `combined` (`0.8791`, `-0.0192°`), `mismatch` (`0.8946`, `-0.0115°`), `nominal` (`0.8461`, `-0.0189°`), against `A7R` empirical noise band `[1.000003, 1.000970]`. Every `8/8` `A10_ccr_v3` training seed beats `A7Z` (`0.8750–0.8886`). Because non-nominal `|dRMS|` sits below `0.05°`, Branch A is **not** triggered (`Branch B`). In `test_OOD`, `A10_ccr_v3` passes **`H6c` vs `A3`** (`0.9535`, `-0.285 s`) and **`H6d` vs `A8_aftc`** (`0/300` vs `5/300` LoC, `GMR = 0.9249`, `dRMST = -1.512 s`, **`NI_pass = True`**), with `test_OOD / test_ID GMR = 1.0846×` (mean RMS ratio `1.8836×`). In `stress`, `H6e` (`10/300`, `UB95 = 5.59%`) ties `A4` (`11/300`, `p_Holm = 1`) while cutting `CVaR10` vs `A8` (`8.14°` vs `33.63°`, `22/300` LoC).

![Figure 4. test_ID Confirmatory Pointing Performance & H3.1–H3.5 Stratified Forest Plot](figures_v3/fig04_confirmatory_id_pointing_and_strata.png)

![Figure 5. Out-of-Distribution (test_OOD) & Extreme Stress Generalization](figures_v3/fig05_ood_and_stress_robustness.png)

![Figure 6. Recovery-Time Kaplan–Meier Curves & Non-Inferiority Margin Evaluation](figures_v3/fig06_recovery_km_and_rmst.png)

---

## 3. Conditional Bounded-Influence Gate (`H4`) & Physical Infeasibility Supervisor (`F3: H5a–H5c`)

- **Deterministic `H4` Gate (`AMEND-06` Per-Episode Bound $b_{\mathrm{ep}}$):** Across all `9,600` `A10_ccr_v3` and `A7R` `test_ID` + `test_OOD` controllable episodes, **`6,876 / 6,876 (100.00%)`** in-domain episodes (`1,933/1,933` ID `A10`, `1,940/1,940` ID `A7R`, `1,499/1,499` OOD `A10`, `1,504/1,504` OOD `A7R`) — plus all `2,724/2,724` out-of-domain episodes — satisfy `observed_excess <= b_ep` (`0` violations; `A10` in-domain max excess `+0.0005°` ID, `+0.0718°` OOD). Combined with `E-34`/`E-39b` (`0/2,000` sampled ZOH and RK4 Lyapunov checks), **`C-24` is upgraded to `SUPPORTED (conditional on A1–A6)`** (`C-12` stays strictly `FORBIDDEN`).
- **Infeasibility Monitoring (`H5a–H5c` on Pooled `ID + OOD`):**
  - **`H5a` Controllable False Alarms:** Any-seed `1/600` (**`0.17%`**, `CP UB95 = 0.79%`, pooled `0.167%`, worst-seed `0.17%`, `p_Holm = 7.016e-12`) — cleanly beats pre-fix `v2` (`20–39.6%`) and `< 2%` target.
  - **`H5b` Infeasible Sensitivity & Latency (`n = 320` clusters):** Majority detection **`315/320` (`98.44%`, `p_Holm = 4.851e-09`)** (`test_ID` `214/217 = 98.62%`, `test_OOD` `101/103 = 98.06%`), median latency `4.00 s`, **but `p95 = 66.78 s > 20.0 s` (`test_ID 64.60 s`, `test_OOD 68.71 s`)** — confirming pre-registered Kulhavý slow-decay trade-off (`Q-16`).
  - **`H5c` Boundary Sign Discrimination (`n = 177`):** `AUC(bnd sign) = 0.8529 [0.7938, 0.9069]` (`raw_p = 0.0422`, **`p_Holm = 0.1266 > 0.05`** vs null `0.80`); global separation `AUC(inf vs ctrl) = 0.9992`.
  - **Infeasible Graceful Degradation (`AMEND-05`, `320` infeasible clusters):** `infeasible_no_loc_pooled` is `14.61%` (`A10`), `14.37%` (`A3`/`A7Z`), `16.25%` (`A8`), `14.22%` (`A9`), `12.70%` (`A4`).

![Figure 7. H4 Conditional Bounded-Influence Gate Verification Across 4,800 A10 Episodes](figures_v3/fig07_h4_bounded_influence_gate.png)

![Figure 8. M3 Physical Infeasibility Supervisor Diagnostics (H5a–H5c)](figures_v3/fig08_h5_m3_infeasibility_roc_and_latency.png)

---

## 4. `H7` Component Ablations, Part B Adversarial Falsification & Sim-to-Sim Verification

- **Single-Factor Ablations (`H7.1–H7.7`) & Wear Trade-Off:** Removing `rho` (`H7.1`, `A10-no_rho`) blows up `GMR = 2.6636` (`+0.1664°`, `p_Holm = 0`). Clean-observation training (`H7.7`, `1.0519`) and ESO backbone (`H7.6`, `1.0244`) deliver statistically significant (`p_Holm = 0`) sub-margin improvements (`+0.0056°` / `+0.0028°`). Removing `alpha` (`H7.2`, `0.9151`, `-0.0095°`) or `G` (`H7.3`, `0.9748`, `-0.0028°`) marginally improves `test_ID` average pointing on symmetric inertia (`W = I_3`, where `H7.5 A10-geom_G` is degenerate `0.9992`), though `A10-no_G` raises Part B OOD `CMA-ES` max RMS (`2.626°` vs `2.380°`). Non-circular physical **`H7.4`** (`497` pooled `infeasible + boundary` clusters) shows `RD = +1.01 pp [+0.04, +1.98]` (`5` discordant `no_sup`-worse vs `0`, `raw_p = 0.0625`, `p_Holm = 0.1266`) alongside significant reductions in peak attitude error (`+0.193°`, `p = 0`) and excess RMS (`+0.187°`, `p = 0`).
- **Part B 9-Arm Adversarial Falsification (`11,131` episodes):** On `test_ID`, all `9` arms hold `0%` LoC (`A10` SubsetSim `UB95 = 0.110%`, `0/16` replay LoC). On **`test_OOD`**, **`A10_ccr_v3` preserves `0/136` `CMA-ES`**, `0/120` `Sobol`, `0/153` `SubsetSim` (`UB95 = 0.259%`), and **`0/16` 8-seed replay LoC** (`max 2.38°` RMS / `47.71°` peak), whereas **`A8_aftc` fails `47/129 (36.43%)` `CMA-ES`** + `1/120` `Sobol` + `1/150` `SubsetSim` (`UB95 = 1.170%`), **`A9_rl_rta` fails `2/141` `CMA-ES` and `12/16 (75.0%)` 8-seed replay**, and **`A4` fails `4/16 (25.0%)` 8-seed replay**. Under `stress` `CMA-ES`, `A10_ccr_v3` (`18/78 = 23.08%`) outperforms `A10-no_*` ablations (`22/73 = 30.14%`) and `A4` (`29/91 = 31.87%`); taxonomy classifies failures predominantly under `estimator_failure` under extreme faults.
- **`E-41` Basilisk `2.12.2` & `H8` Software Sensitivity:** Across `612` paired `FastRK4` vs `Basilisk 2.12.2` runs (`1,224` eps, `n = 36` panel incl. `dev_worst_6`), `0/612` LoC in both simulators (`100%` concordance; `A10` `GMR_reg = 0.9948×`, max `1.0782×`). Across `6,120` `H8` episodes, `A10` preserves `0/288` LoC across `0.5–3.0×` RW lag, `200 ms` delay, `10–16-bit` quantisation, `<= 3 mrad/s` gyro bias, and `int8` policy weights (`0.9996×`), while `400 ms` loop delay erodes LQR/ESO phase margin (`12.5%` `A10`, `11.1%` `A3`/`A7Z` LoC). Host desktop-Python cycle timing (`C-15`): `1.891 ms` mean / `3.293 ms` p99 (`E-41`), `1.816 ms` mean (`E-42` `test_ID`).

![Figure 9. H7 Component Ablations & AMEND-05 Actuator Wear Pareto Frontier](figures_v3/fig09_h7_ablation_and_wear_tradeoff.png)

![Figure 10. Part B 9-Arm Adversarial Falsification Summary Across Locked Regions](figures_v3/fig10_partB_adversarial_falsification.png)

![Figure 11. Basilisk 2.12.2 Cross-Simulator Parity & H8 Deployment-Fidelity Sensitivity](figures_v3/fig11_sim2sim_basilisk_and_h8_sweeps.png)

![Figure 12. Deterministic Replay Traces of E-42 OOD Contrast & Infeasible Safe-Mode Latch](figures_v3/fig12_case_study_trajectories.png)

---

## 5. Appendix: Full Ablation, Pre-Fix Estimator & Exploratory Arm Table (`test_ID_ctrl`)

| Group / Category | Arm | Eps | Clust LoC | `GMR_reg` (`E-42`) | `IQM (°)` | `p95 (°)` | `RMST (s)` | `TV (N·m)` | Role / Notes |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| Primary Reference | `A10_ccr_v3` | `2,400` | `0/300` | `0.8791` | `0.0462` | `0.1051` | `6.813` | `4.889` | Frozen `A10a_clean_obs` (`hp4`, `8/8` seeds `< 1.0`) |
| Unselected Variant | `A10b_asym_critic` | `2,400` | `0/300` | `0.9214` | `0.0507` | `0.1120` | `7.167` | `4.887` | Asymmetric critic (`E-40` runner-up, `D-28`) |
| Exploratory *(non-P6)* | `A10-aftc_backbone` | `2,400` | `0/300` | `0.7278` | `0.0296` | `0.0563` | `2.329` | `6.107` | Outside `F1–F3`; mirrors `A8` (`0.7279`, `6.110 N·m`) |
| Pre-Fix Classical (`D-29`) | `A3_v2_estimator` | `300` | `0/300` | `1.0699` | `0.0637` | `0.2067` | `7.801` | `4.765` | Isotropic RLS; degrades to `1.4428` (`CVaR10 1.50°`) in OOD |
| Empirical Noise | `A7R_random_residual` | `2,400` | `0/300` | `1.0000` | `0.0613` | `0.1314` | `7.790` | `5.400` | Band `[1.000003, 1.000970]` (`sample_seed` `1.0010`) |
| Clamp / Secondary | `A10-eps0.025` | `2,400` | `0/300` | `0.8377` | `0.0413` | `0.0884` | `6.277` | `4.932` | Non-invariant $\Omega_c$ clamp sensitivity (`D-25`) |
| Secondary Ungated | `A4_unstructured_rl_eps0.06` | `2,400` | `0/300` | `2.5746` | `0.2187` | `0.5778` | `3.933` | `68.529` | Vacuous clamp: `14×` torque chatter blow-up |
| `H7.1` Ablation | `A10-no_rho` | `2,400` | `0/300` | `2.3416` (`2.664×`) | `0.2065` | `0.3896` | `6.802` | `5.035` | Confirms `rho` gate prevents nominal/settled harm |
| `H7.2` Ablation | `A10-no_alpha` | `2,400` | `0/300` | `0.8045` (`0.915×`) | `0.0376` | `0.0802` | `5.838` | `4.913` | Slightly lower ID RMS; `H7.2` negative vs A10 |
| `H7.3` Ablation | `A10-no_G` | `2,400` | `0/300` | `0.8570` (`0.975×`) | `0.0436` | `0.0947` | `6.610` | `4.888` | Slightly lower ID RMS; higher OOD CMA-ES max (`2.63°`) |
| `H7.4` Ablation | `A10-no_supervisor` | `2,400` | `0/300` | `0.8445` | `0.0421` | `0.0922` | `6.368` | `4.893` | Physical probe contrast: `+1.01 pp` LoC, `+0.193°` peak |
| `H7.5` *(Degenerate)* | `A10-geom_G` | `2,400` | `0/300` | `0.8784` (`0.999×`) | `0.0462` | `0.1027` | `6.813` | `4.887` | Degenerate on symmetric `W = I_3` (`AMEND-09`) |
| `H7.6` Ablation | `A10-lqr_backbone` | `2,400` | `0/300` | `0.9005` (`1.024×`) | `0.0493` | `0.1025` | `6.932` | `4.350` | Modest ESO benefit (`+0.0028°` vs `A10`, `p_Holm=0`) |
| `H7.7` Ablation | `A10-noise_trained` | `2,400` | `0/300` | `0.9247` (`1.052×`) | `0.0514` | `0.1114` | `7.180` | `4.889` | Clean-obs advantage (`+0.0056°` vs `A10`, `p_Holm=0`) |

*(Complete negative-endpoint disclosure: `H2b` RMST NI fail `+4.489 s`, `H5b` p95 latency fail `66.78 s`, `H5c` post-Holm `p = 0.1266`, `H7.2/3/4` sub-margin effects, and `H7.5` degeneracy are reported verbatim above and in [`V3_PHASE_11_REPORT.md`](agent_reports/V3_PHASE_11_REPORT.md). Pre-freeze amendments `AMEND-00..10` and `D-20..D-32` remain recorded chronologically without retrospective editing of locked `H1–H8` criteria.)*
