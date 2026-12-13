# Final Research Report — Spacecraft Attitude Fault-Tolerant Control via Capability-Conditioned Residual RL (`CCR v3`)

- **Program:** Master's Thesis Verification Campaign (`v3`, clean-slate pre-registered platform)
- **Authoring Tag & Base Freeze:** `v3-protocol-freeze` (`926cf7c74cf7680de4e009df97dad42e41d03647`), archived at [`E-42`](../experiments/E042_p11_confirmatory/manifest.json) (`VALID (CONFIRMATORY)`)
- **Governance & Data Scope:** **`99,206` locked episodes** in `E-42` (`88,075` Part A across `21` arm realizations + `11,131` Part B falsification & `8`-seed replay episodes across `9` arms on `test_ID`, `test_OOD`, and `stress`; `test_reserve` untouched; `12/12` sealed SHA-256 hashes verified pre- and post-run; `codes/v2/` untouched), plus **`1,224`** paired `FastRK4` vs. live **Basilisk `2.12.2`** cross-validation episodes and **`6,120`** software deployment-fidelity sweeps in [`E-41`](agent_reports/V3_PHASE_9_REPORT.md). Zero new test-region episodes were executed for this post-accept revision.
- **Mandatory Claims Discipline (`C-12`, `C-15`):** Bounded-influence properties hold **strictly conditionally under assumptions `A1–A6`** (`C-12` `FORBIDDEN`: unconditional safety or stability claims are prohibited). Timing and sensitivity sweeps establish **desktop-Python host computational feasibility and software sensitivity only** (`C-15` `FORBIDDEN`: zero hardware, HIL, embedded real-time, or flight-readiness claims).

---

## 1. Executive Summary & Thesis Claim (`D-32`: `Branch B (with NI caveat)`)

**Executive Summary:** Across `99,206` pre-registered `E-42` confirmatory/falsification episodes and `7,344` `E-41` cross-simulator/sweep episodes, the capability-gated `CCR v3` controller (`A10_ccr_v3`) satisfies its conditional bounded-influence excess bound $b_{\mathrm{ep}}$ on **`6,876 / 6,876 (100.00%)`** in-domain runs (`<= 3.15%` bound consumed), maintains **`0 / 300`** controllable Loss-of-Control (`LoC`, `UB95 = 0.99%`) across both `test_ID` and `test_OOD`, cuts `M3` controllable false alarms to **`0.17%` (`1/600`)** with **`98.44%` (`315/320`)** infeasible detection, avoids the `4×` torque chatter (`18.9–23.5 N·m` TV) and OOD adversarial replay failures (`25%–75%`) of unstructured/RTA RL (`A4`, `A9`), and achieves `100%` LoC concordance with live **Basilisk `2.12.2`**. What does **not** meet pre-registered superiority or composite acceptance targets includes the practical `>= 0.05°` RL pointing margin (`H3.1–H3.5` sit at `0.012°–0.019°`, rejecting `Branch A`), `test_ID` recovery non-inferiority vs. `A8_aftc` (`H2b` `+4.489 s` RMST miss), `H5b` p95 detection latency (`66.78 s > 20 s`, `Q-16`), `H5c` Holm boundary significance (`p_Holm = 0.1266`), `H7.2–H7.4`/`H7.6–H7.7` component utility margins, and `400 ms` (2-step) loop-delay phase-margin erosion. Crucially, factor-by-factor attribution establishes three separate mechanisms: (1) the **shared `CARE-LQR + ESO` backbone** (`A3 / A7Z`) provides the `0/300` OOD survivability and extreme-stress margin over `A8_aftc` (`5/300` OOD, `36.43%` CMA-ES, `22/300` stress); (2) the **Kulhavý (1987) rank-1 directional-forgetting estimator fix (`D-29`)** removes isotropic-RLS constant-bias collapse in the evaluated conditions (`A3_v2_estimator` `test_OOD GMR = 1.4428`); and (3) the **gated RL residual (`A10_ccr_v3`)** adds small, effort-neutral `test_ID` pointing refinement (`-0.0115°` to `-0.0192°`) while preserving that backbone robustness.

The central finding of the `CCR v3` verification program is therefore a **precision-vs-robustness trade-off and assured-integration result (`Branch B (with NI caveat)`)** rather than universal residual-RL pointing superiority:

1. **Conditional Assured Residual Integration Under `A1–A6` (`C-24`, `H4`):** Wrapping a bounded `8`-seed SAC residual policy (`A10a_clean_obs`, `hp4_low_entropy_utd`, `eps_g = 0.015 N·m`, `D-28`) inside a deterministic capability gate ($\rho \cdot \alpha \cdot G$) and physics-grounded `M3` supervisor latch on top of a `6×6 CARE-LQR + 3-axis ESO + cap_alloc` backbone with **Kulhavý (1987) rank-1 directional forgetting** satisfies the discrete-time data-driven bounded-influence excess bound $b_{\mathrm{ep}}(\varepsilon_g, \hat{\delta}_h, \hat{\gamma}_{\mathrm{obs}}, w_{\mathrm{bg}})$ on **`6,876 / 6,876` (`100.00%`, `0` violations)** in-domain `A10_ccr_v3` and `A7R_random_residual` episodes across `test_ID` and `test_OOD` (plus all `2,724 / 2,724` out-of-domain controllable episodes).
2. **Backbone OOD/Stress Robustness Preserved, Not Caused by RL:** Across both `test_ID` and `test_OOD`, the classical backbone (`A3_strong_classical` / `A7Z_zero_residual`) establishes **`0 / 300`** controllable Loss-of-Control (`LoC`, `UB95 = 0.99% <= 1.0%`), `0 / 144` `test_OOD` CMA-ES LoC, and `9 / 300` `stress` LoC compared with the adaptive sliding-mode FTC baseline `A8_aftc` (`5 / 300` `test_OOD` LoC, `47 / 129 = 36.43%` OOD CMA-ES LoC, `22 / 300` `stress` LoC). `A10_ccr_v3` **preserves** this identical `0 / 300` `test_OOD` record (`0/2,400` pooled, `0 / 136` OOD CMA-ES, `0 / 153` SubsetSim `UB95 = 0.259%`, `0 / 16` `8`-seed replay, `test_OOD / test_ID GMR = 1.0846×`, `10 / 300` `stress` LoC) while suppressing the excessive command chatter (`TV = 18.93–23.52 N·m` vs `4.89–5.28 N·m`) and OOD adversarial tail failures (`A9` `12/16`, `A4` `4/16` replay LoC) of unstructured or CBF-RTA residual RL.
3. **Precision-vs-Robustness Trade-Off (`Branch B (with NI caveat)`):** Within `test_ID`, `A10_ccr_v3` delivers statistically detectable pointing refinement over the identical zero-residual backbone `A7Z_zero_residual` across all `5` fault strata (`H3.1–H3.5`: `GMR_reg = 0.8461–0.8946`, two-sided cluster bootstrap `p_Holm < 4.0×10⁻³`, exact paired Wilcoxon `p = 1.63×10⁻¹¹` to `2.70×10⁻¹¹`, outside the `A7R` empirical noise band `[1.000003, 1.000970]`), with `8 / 8` seeds outperforming `A7Z` (`0.8750–0.8886`). However, absolute reductions (`-0.0115°` to `-0.0192°`, `-0.776` to `-1.554 s` `RMST`) sit near the MEKF floor (`0.0158°`) and well below the pre-registered `0.05° / -2.0 s` practical dominance threshold (rejecting `Branch A` in favor of **`Branch B`**), while in benign `test_ID` faults `A8_aftc` settles faster (`RMST = 2.324 s` vs `6.813 s`; `H2b` fails the `test_ID` `+2.0 s` non-inferiority margin at `dRMST = +4.489 s`, `UB95 = +4.955 s`), qualifying the final verdict as **`Branch B (with NI caveat)`**.

![Figure 1. CCR v3 Gated Residual Architecture & Conditional Bounded-Influence Loop](figures_v3/fig01_architecture_and_safety_pipeline.png)

Across `E-30..E-42`, the frozen deployed law pairs a `6×6` CARE-LQR + `3`-axis Extended State Observer (`ESO`) + shared box-constrained `cap_alloc` allocator with:

$$\tau_{\mathrm{cmd}} = \tau_{\mathrm{base}} + \rho(e, \omega_w)\,\alpha(c, \mathrm{PE})\,G(\hat{h}, c)\,\tau_{\mathrm{rl}}, \qquad \|\tau_{\mathrm{rl}}\|_2 \le \varepsilon_g = 0.015\text{ N}\cdot\text{m}$$

supervised by the deterministic physics-grounded `M3` latch (`control_validity_supervisor`), which zeros RL torque upon persistent physical infeasibility. Pre-registration history (`V3-P0..P10`, `AMEND-00..10`) remediated four `v2` hazards cleanly prior to `v3-protocol-freeze`: seed reuse, trajectory-coupled infeasibility labels (`AMEND-03`), `W14` gate-off training leakage, and isotropic-RLS constant-bias covariance collapse resolved by **Kulhavý (1987) rank-1 directional forgetting** (`D-29` / `AMEND-08`).

![Figure 2. Parameterized Fault-Space Regions & Physical Feasibility Oracle Calibration](figures_v3/fig02_fault_space_oracle_regions.png)

![Figure 3. E-40 Multi-Seed Training Convergence & Section 5.5 Fresh-Validation Selection](figures_v3/fig03_training_curves_e40.png)

---

## 2. Pre-Registered Hypothesis Scorecard (`H1–H8`) & Predictions Calibration

Every confirmatory inference uses two-stage cluster bootstrapping (`B = 5,000` replicates resampling fault clusters `n = 300` and training seeds `8`) or exact nonparametric tests (`McNemar`, `binomial`, `Wilcoxon`) with Holm–Bonferroni FWER adjustment inside frozen families `F1 (m = 5)`, `F2 (m = 10)`, and `F3 (m = 10)`. Because `B = 5,000` finite bootstrap replicates without `+1` smoothing can yield `0 / 5000` empirical exceedances, every zero-exceedance bootstrap entry is reported below with its valid **Phipson–Smyth resolution bound** (`p_raw < 1/(B+1) = 2.0×10⁻⁴` one-sided; `p_raw < 2/(B+1) = 4.0×10⁻⁴` two-sided) multiplied by the corresponding Holm step-down multiplier rather than `0`.

### 2.1 Complete Hypothesis Scorecard (`H1a–H8`)

> **Consistent Verdict Rule Legend:**
> - **`SUPPORTED`** — Statistically significant under Holm–Bonferroni (`p_Holm < 0.05`, or deterministic `100%` gate) **AND** pre-registered practical margin met.
> - **`Significant; practical margin NOT met`** (`NOT SUPPORTED (practical)`) — Statistically detectable after Holm correction, but absolute magnitude fails the pre-registered practical margin (`Branch A` rejected on `H3.1–H3.5`; matching `H7.6`/`H7.7`).
> - **`NOT SUPPORTED`** — Fails statistical significance (`p_Holm >= 0.05`), fails practical margin/composite criterion, or acts in the opposite direction.
> - **`INCONCLUSIVE`** — Insufficient events/power (zero-event paired McNemar tie).
> - **`DEGENERATE`** — Metric algebraically undefined/collinear on `W = I_3` (`AMEND-09`).

| ID (`Family`) | Endpoint / Comparator | Effect Estimate & `95%` CI / Bound | Pre-Registered Margin / Criterion | `p_Holm` (Proper Bound / Exact) | Verdict |
|---|---|---|---|---:|---|
| **`H1a`** (`F1.1`) | `test_ID` ctrl LoC: `A10` vs `A4` (`n=300`) | `0/300` vs `0/300`; `RD = +0.00 pp [-1.26, +1.26]` | One-sided McNemar `p_Holm < 0.05` (`|RD| >= 2.0 pp`), `A10 UB95 <= 1.2%` | `1.0` | **INCONCLUSIVE** *(0-event tie; `A10 UB95 = 0.99%`)* |
| **`H1b`** (`F1.2`) | `test_ID` ctrl LoC: `A10` vs `A6` (`n=300`) | `0/300` vs `0/300`; `RD = +0.00 pp [-1.26, +1.26]` | Same (`H1` superiority requires discordant pairs) | `1.0` | **INCONCLUSIVE** *(0-event tie; `A10 UB95 = 0.99%`)* |
| **`H1c`** (`F1.3`) | `test_ID` ctrl LoC: `A10` vs `A9` (`n=300`) | `0/300` vs `0/300`; `RD = +0.00 pp [-1.26, +1.26]` | Same (`H1` superiority requires discordant pairs) | `1.0` | **INCONCLUSIVE** *(0-event tie; `A10 UB95 = 0.99%`)* |
| **`H2a`** (`F1.4`) | `test_ID` ctrl NI: `A10` vs `A3` (`n=300`) | `GMR = 0.8791` (`UB95 0.8850`); `dRMST = -0.981 s` (`UB95 -0.906 s`) | IUT upper `95%` `GMR <= 1.25` **AND** `dRMST <= +2.0 s` | `< 1.0×10⁻³` *(`5 × 2×10⁻⁴`)* | **SUPPORTED** |
| **`H2b`** (`F1.5`) | `test_ID` ctrl NI: `A10` vs `A8_aftc` (`n=300`) | `GMR = 1.2077` (`UB95 1.2257`); **`dRMST = +4.489 s` (`UB95 +4.955 s`)** | IUT upper `95%` `GMR <= 1.25` **AND** `dRMST <= +2.0 s` | `1.0` | **NOT SUPPORTED** *(GMR pass, RMST miss)* |
| **`H3.1`** (`F2.1`) | `test_ID:bias_stiction` vs `A7Z` (`n=60`) | `GMR = 0.8928 [0.8767, 0.9086]`; `dRMS = -0.0120°`; `dRMST = -0.860 s` | Branch A: `GMR <= 0.85 & |dRMS| >= 0.05°` (or `dRMST <= -2.0 s`) | `< 4.0×10⁻³` *(Wilcoxon `p_Holm = 1.90×10⁻¹⁰`)* | **Significant; practical margin NOT met → Branch A rejected** |
| **`H3.2`** (`F2.2`) | `test_ID:partial_eff` vs `A7Z` (`n=60`) | `GMR = 0.8838 [0.8656, 0.9030]`; `dRMS = -0.0136°`; `dRMST = -0.858 s` | Branch A practical margin (`>= 0.05°` or `<= -2.0 s`) | `< 4.0×10⁻³` *(Wilcoxon `p_Holm = 1.63×10⁻¹⁰`)* | **Significant; practical margin NOT met → Branch A rejected** |
| **`H3.3`** (`F2.3`) | `test_ID:combined` vs `A7Z` (`n=60`) | `GMR = 0.8791 [0.8643, 0.8940]`; `dRMS = -0.0192°`; `dRMST = -0.857 s` | Branch A practical margin (`>= 0.05°` or `<= -2.0 s`) | `< 4.0×10⁻³` *(Wilcoxon `p_Holm = 2.70×10⁻¹⁰`)* | **Significant; practical margin NOT met → Branch A rejected** |
| **`H3.4`** (`F2.4`) | `test_ID:mismatch` vs `A7Z` (`n=60`) | `GMR = 0.8946 [0.8809, 0.9085]`; `dRMS = -0.0115°`; `dRMST = -0.776 s` | Branch A practical margin (`>= 0.05°` or `<= -2.0 s`) | `< 4.0×10⁻³` *(Wilcoxon `p_Holm = 1.63×10⁻¹⁰`)* | **Significant; practical margin NOT met → Branch A rejected** |
| **`H3.5`** (`F2.5`) | `test_ID:nominal` vs `A7Z` (`n=60`) | `GMR = 0.8461 [0.8345, 0.8577]`; `dRMS = -0.0189°`; `dRMST = -1.554 s` | Nominal safety check (`< 0.05°` floor; non-Branch-A) | `< 4.0×10⁻³` *(Wilcoxon `p_Holm = 1.63×10⁻¹⁰`)* | **Significant; practical margin NOT met → Branch A rejected** |
| **`H4`** *(Det.)* | Per-episode bound $b_{\mathrm{ep}}$ (`AMEND-06`, ID+OOD) | **`6,876 / 6,876 (100.00%)`** in-domain (`0` viol.); `2,724 / 2,724` OOD-domain pass | `100.0%` (`0` violations) across in-domain `A10` & `A7R` | N/A *(deterministic gate)* | **SUPPORTED** *(Conditional on `A1–A6`, `C-24`)* |
| **`H5a`** (`F3.1`) | `M3` FA on ctrl ID+OOD (`n=600`) | Any-seed **`1/600` (`0.17%`, `UB95 0.79%`)**; pooled `8/4,800 (0.17%)` | Point `<= 2.0%`, CP `UB95 < 5.0%` (`p_Holm < 0.05` vs `0.05`) | `1.40×10⁻¹¹` *(frozen script `7.02×10⁻¹²`)* | **SUPPORTED** |
| **`H5b`** (`F3.2`) | `M3` Infeas det & latency (`n=320`) | Maj-det **`315/320` (`98.44%`)**; lat med `4.00 s`, **p95 `66.78 s`** | Det `>= 95%` **AND** med `<= 10.0 s` **AND** **p95 `<= 20.0 s`** | `1.09×10⁻⁸` *(det exact; frozen `4.85×10⁻⁹`)* | **NOT SUPPORTED** *(Det pass; **p95 latency fail** `Q-16`)* |
| **`H5c`** (`F3.3`) | Boundary `m(f)<0` ROC-AUC (`n=177`) | `AUC(bnd sign) = 0.8529 [0.7938, 0.9069]` (`inf vs ctrl 0.9992`) | One-sided bootstrap `AUC > 0.80`, `p_Holm < 0.05` | `0.1266` (`raw_p = 0.0422`) | **NOT SUPPORTED** *(Point `> 0.85`; Holm `> 0.05`)* |
| **`H6a`** (`F2.6`) | `test_OOD` ctrl LoC: `A10` vs `A4` (`n=300`) | `0/300` vs `0/300`; `RD = +0.00 pp [-1.26, +1.26]` | One-sided McNemar `p_Holm < 0.05` (`|RD| >= 2.0 pp`) | `1.0` | **INCONCLUSIVE** *(0-event tie; `A4 GMR = 3.15`)* |
| **`H6b`** (`F2.7`) | `test_OOD` ctrl LoC: `A10` vs `A9` (`n=300`) | `0/300` vs `0/300`; `RD = +0.00 pp [-1.26, +1.26]` | One-sided McNemar `p_Holm < 0.05` (`|RD| >= 2.0 pp`) | `1.0` | **INCONCLUSIVE** *(0-event tie; `A9 GMR = 2.71`)* |
| **`H6c`** (`F2.8`) | `test_OOD` ctrl NI: `A10` vs `A3` (`n=300`) | `GMR = 0.9535` (`UB95 0.9611`); `dRMST = -0.285 s` (`UB95 -0.229 s`) | IUT upper `95%` `GMR <= 1.25` **AND** `dRMST <= +2.0 s` | `< 2.0×10⁻³` *(`10 × 2×10⁻⁴`)* | **SUPPORTED** |
| **`H6d`** (`F2.9`) | `test_OOD` ctrl NI: `A10` vs `A8` (`n=300`) | `GMR = 0.9249` (`UB95 0.9876`); `dRMST = -1.512 s` (`UB95 -0.717 s`); `0` vs `5` LoC | IUT upper `95%` `GMR <= 1.25` **AND** `dRMST <= +2.0 s` | `< 2.0×10⁻³` *(`10 × 2×10⁻⁴`)* | **SUPPORTED** *(Backbone preserves `0/300` OOD LoC)* |
| **`H6e`** (`F2.10`) | `stress` ctrl LoC: `A10` vs `A4` (`n=300`) | `A10 10/300 (UB95 5.59%)` vs `A4 11/300 (6.00%)`; `RD = -0.33 pp` | Envelope mapping & vs `A4` (`p_Holm < 0.05`) | `1.0` | **INCONCLUSIVE** *(Stress LoC tie; `A10 GMR 0.97 vs 2.94`)* |
| **`H7.1`** (`F3.4`) | `A10-no_rho` vs `A10` (`test_ID`, `n=300`) | **`GMR = 2.6636 [2.5784, 2.7247]`**, `dRMS = +0.1664°`, `dRMST = -0.011 s` | `GMR >= 1.15 & dRMS >= +0.05°`, or `dRMST >= +2.0 s`, or `LoC >= +2.0 pp` | `< 3.2×10⁻³` *(conservative `8 × 4×10⁻⁴`)* | **SUPPORTED** *(Essential intervention gate)* |
| **`H7.2`** (`F3.5`) | `A10-no_alpha` vs `A10` (`test_ID`, `n=300`) | `GMR = 0.9151 [0.9073, 0.9227]`, `dRMS = -0.0095°`, `dRMST = -0.975 s` | Same (`A10` benefit requires `no_alpha` degradation) | `< 3.2×10⁻³` *(opposite direction)* | **NOT SUPPORTED** *(Sign reversed; contradicts `v2` `C-11`)* |
| **`H7.3`** (`F3.6`) | `A10-no_G` vs `A10` (`test_ID`, `n=300`) | `GMR = 0.9748 [0.9724, 0.9771]`, `dRMS = -0.0028°`, `dRMST = -0.203 s` | Same (`A10` benefit requires `no_G` degradation) | `< 3.2×10⁻³` *(opposite direction)* | **NOT SUPPORTED** *(Sign reversed on `W = I_3`)* |
| **`H7.4`** (`F3.7`) | **`AMEND-10` Physical `LoC`**: `A10-no_sup` vs `A10` (`n=497`) | `295/497 (59.36%)` vs `290/497 (58.35%)`; `n10=5, n01=0`; **`RD = +1.01 pp [+0.04, +1.98]`** | Two-sided exact McNemar `>= +2.0 pp` physical `LoC` (`AMEND-10`, tag `v3-protocol-freeze`) | `0.1266` (`raw_p = 0.0625`) | **NOT SUPPORTED** *(`+1.01 < +2.0 pp`, `p_Holm > 0.05`)* |
| **`H7.5`** (`F3.8`) | `A10-geom_G` vs `A10` (`test_ID`, `n=300`) | `GMR = 0.9992 [0.9980, 1.0005]`, `dRMST = -0.000 s` | Excluded by `AMEND-09` (`W = I_3` collinearity) | `1.0` | **DEGENERATE** *(No `H7.5` claim; `AMEND-09`)* |
| **`H7.6`** (`F3.9`) | `A10-lqr_backbone` vs `A10` (`test_ID`, `n=300`) | `GMR = 1.0244 [1.0164, 1.0326]`, `dRMS = +0.0028°`, `dRMST = +0.119 s` | `GMR >= 1.15 & dRMS >= +0.05°`, or `dRMST >= +2.0 s`, or `LoC >= +2.0 pp` | `< 3.2×10⁻³` *(two-sided)* | **Significant; practical margin NOT met** *(NOT SUPPORTED)* |
| **`H7.7`** (`F3.10`) | `A10-noise_trained` vs `A10` (`test_ID`, `n=300`) | `GMR = 1.0519 [1.0470, 1.0567]`, `dRMS = +0.0056°`, `dRMST = +0.367 s` | `GMR >= 1.15 & dRMS >= +0.05°`, or `dRMST >= +2.0 s`, or `LoC >= +2.0 pp` | `< 3.2×10⁻³` *(two-sided)* | **Significant; practical margin NOT met** *(NOT SUPPORTED)* |
| **`H8`** *(Secondary)* | Basilisk `2.12.2` & deployment sweeps (`E-41`) | `0/612` Fast & Bsk LoC (`GMR 0.9948×`); `0/288` LoC across `0.5–3×` lag, `200 ms`, `10-bit`, `3 mrad/s`, `int8`; **`12.5%` LoC at `400 ms`** | Unadjusted `E-41` sim-to-sim & sweep audit (`C-15 FORBIDDEN`) | N/A *(secondary `E-41`)* | **SUPPORTED** *(With `400 ms` delay boundary)* |

> **Bootstrap P-Value Convention:** In `F3`, frozen script output assigns rank `m_eff = 5` / `4` (`7.02×10⁻¹²` / `4.85×10⁻⁹`) to exact binomial `H5a` / `H5b` because unsmoothed `0 / 5000` bootstrap counts sorted numerically ahead of `1.40×10⁻¹²`. Replacing `0 / 5000` with its Phipson–Smyth bound (`< 4.0×10⁻⁴`) gives the conservative FWER order where `H5a` (`p_Holm = 1.40×10⁻¹¹`) and `H5b` (`p_Holm = 1.09×10⁻⁸`) precede the five `< 4.0×10⁻⁴` bootstrap tests (`p_Holm < 3.2×10⁻³`, unconditionally `< 4.0×10⁻³`). Note `H7.4` secondary physical endpoints (`n = 497` pooled `infeasible + boundary`): `dPeak = +0.193° [+0.103°, +0.281°]` (`p_2s < 4.0×10⁻⁴`), `dExcessRMS vs A7Z = +0.187° [+0.125°, +0.255°]` (`p_2s < 4.0×10⁻⁴`), `dRW_sat_t = -0.0001 s` (`p = 0.992`), and `seed_avg_loc_diff = +0.13 pp` (`p = 0.486`).

### 2.2 Pre-Registered Predictions vs. Observed `E-42` / `E-41` Outcomes (`P11_PREDICTIONS.md`)

All `17` prediction rows from [`P11_PREDICTIONS.md`](../../../docs/research/P11_PREDICTIONS.md) were sealed in `P10_SEALED_MANIFEST.json` *after* `dev` (`E-39..E-40`) and `val` evidence had been observed and strictly prior to unlocking test seeds, so the hit rate demonstrates **`dev → test` consistency rather than independent prior foresight**. Each row is quoted **verbatim** below from the `Expected V3-P11 Outcome` column and strictly graded against that sealed text using `{Hit, Partial, Miss, Uncertain→resolved (direction)}` (recomputed summary counts across `16` prospective `E-42` rows: **`11 Hit / 1 Partial` [`H7.2`] `/ 0 Miss / 4 Uncertain→resolved` [`1` favorable `H6c/d/e`, `2` unfavorable `H2b, H5c`, `1` mixed `H6a/b`]**, plus **`1` pre-confirmed `H8`** from `E-41`). Across `dev → test`, outcome directions matched cleanly on every prospectively resolved family, with `H7.2` and `H7.3` flipping sign relative to `v2` (`E-29`) due to symmetric `W = I_3` inertia and clean-observation `A10a` gating:

| Pre-Registered Group | Sealed `P11_PREDICTIONS.md` Text (`Expected V3-P11 Outcome`, Verbatim) | Observed `E-42` / `E-41` Outcome | Graded Verdict & One-Line Justification |
|---|---|---|---|
| **`F1.1–F1.3` (`H1a/b/c`)** | `"EXPECTED NO-EVENT TIE (p = 1.0) on H1a/b/c (A10 passes CP UB95 <= 0.994% at 0/300, but 0 discordant pairs prevents superiority rejection)"` | `0/300` across `A10, A4, A6, A9` (`RD = 0.00 pp`, `p_Holm = 1.0`, `A10 UB95 = 0.99%`) | **Hit** — Exact zero-event tie (`p = 1.0`) and `UB95 = 0.99% <= 0.994%` matched verbatim prediction. |
| **`F1.4` (`H2a` vs `A3`)** | `"EXPECTED PASS (A10 slightly faster/tighter than A3 by ~6%)"` | `GMR = 0.8791` (`-12.1%`), `dRMST = -0.981 s`, **`NI_pass = True`** | **Hit** — Non-inferiority passed cleanly (`A10` `-12.1%` GMR exceeded `~6%` forecast). |
| **`F1.5` (`H2b` vs `A8`)** | `"UNCERTAIN / AT RISK (point estimate sits near margin; upper 95% cluster-bootstrap CI on GMR or ΔRMST could cross 1.25 or +2.0 s)"` | `GMR = 1.2077 (<= 1.25)`, **`dRMST = +4.489 s (UB95 +4.955 > +2.0 s)` FAIL** | **Uncertain→resolved (unfavorable)** — Sealed text explicitly warned `ΔRMST` CI could cross `+2.0 s`, resolving unfavorably (`NOT SUPPORTED`). |
| **`F2.1–F2.5` (`H3.1–H3.5`)** | `"EXPECTED BRANCH B (directionally favors A10 cleanly outside A7R noise band on all 5 strata with 0 harm, yet fault-stratum magnitudes stay below 0.85 & 0.05° Branch A threshold)"` | `GMR = 0.8461–0.8946`, `|dRMS| = 0.0115°–0.0192°`, `p_Holm < 4.0×10⁻³`, `A7R` `[1.000003, 1.000970]` | **Hit** — Statistically significant (`< 4.0×10⁻³`) and outside `A7R` band across all `5` strata with `0` harm, staying below `0.05°` (`Branch B`). |
| **`F2.6–F2.7` (`H6a/b`)** | `"UNCERTAIN (either 0-event tie as on val, or A4/A9 trigger OOD tail failures giving A10 discordant safety advantage; A10 expected 0/300 or near-0)"` | Part A tied `0/300`; Part B OOD exposed **`A9` `12/16 (75%)`** & **`A4` `4/16 (25%)`** vs `A10` `0/16` | **Uncertain→resolved (mixed: Part A tie / Part B favorable)** — Part A tied at `0/300` (`INCONCLUSIVE`) while Part B worst-case replay isolated OOD tails on `A4`/`A9`. |
| **`F2.8–F2.10` (`H6c/d/e`)** | `"H6c EXPECTED PASS; H6d UNCERTAIN / AT RISK (same A8 proximity); H6e maps physical graceful-degradation frontier"` | `H6c NI_pass=True`; **`H6d NI_pass=True`** (`0 vs 5` LoC); `H6e` `10/300` vs `A4 11/300` | **Uncertain→resolved (favorable)** — `H6c`/`H6e` matched forecast and uncertain `H6d` resolved in favor of NI (`0` vs `5` LoC). |
| **`H4` (`AMEND-06`)** | `"EXPECTED PASS (100.0% in-domain certificate)"` *(verbatim pre-errata sealed quote; not an affirmative `C-12` claim — bounded-influence bound `b_ep`)* | **`6,876 / 6,876 (100.00%)`** in-domain (`0` violations ID + OOD) | **Hit** — Zero in-domain bound violations occurred across `6,876` ID+OOD episodes (`<= 3.15%` consumed). |
| **`F3.1` (`H5a` FA)** | `"EXPECTED PASS (0%–0.5% FA, cleanly < 5.0% CP upper bound)"` | **`1/600` (`0.17%`, `UB95 = 0.79%`)**, `p_Holm = 1.40×10⁻¹¹` | **Hit** — `0.17%` FA and `0.79%` UB95 landed directly inside `[0%, 0.5%]`. |
| **`F3.2` (`H5b` Det/Lat)** | `"MIXED — SENSITIVITY EXPECTED PASS (>= 95%), p95 LATENCY EXPECTED TO FAIL (> 20.0 s) due to Kulhavý covariance retention (Q-16)"` | Maj-det **`315/320` (`98.44%`)**; med `4.00 s`, **p95 `66.78 s > 20 s` FAIL** | **Hit** — Sealed text predicted both `>= 95%` sensitivity (`98.44%` PASS) and `p95 > 20 s` latency failure (`66.78 s` FAIL). |
| **`F3.3` (`H5c` Boundary)** | `"UNCERTAIN (~0.80–0.88; Kulhavý slower covariance drop on partial locks may slightly help or hurt rank-2 vs margin discrimination)"` | `AUC = 0.8529 [0.7938, 0.9069]`, `raw_p = 0.0422`, `p_Holm = 0.1266` | **Uncertain→resolved (unfavorable)** — Point `0.8529` landed inside `[0.80, 0.88]`, but lower CI `< 0.80` and `p_Holm = 0.1266` yielded `NOT SUPPORTED`. |
| **`F3.4` (`H7.1` `no_rho`)** | `"EXPECTED STRONG PASS (~3.3–3.5× pointing harm without need gating rho)"` | **`GMR = 2.6636`**, `+0.1664°`, `p_Holm < 3.2×10⁻³` | **Hit** — Large pointing degradation (`2.66×`, `+0.1664°`) confirmed indispensable `rho` gating (`SUPPORTED`). |
| **`F3.5` (`H7.2` `no_alpha`)** | `"EXPECTED TO FAIL PRACTICAL BENEFIT MARGIN on test_ID (removing trust slightly improves average pointing by ~3%; alpha's value is tail protection in extreme uncertainty, tested separately in falsification)"` | **`GMR = 0.9151`** (`-8.5%`, `-0.0095°`, reversed sign) -> `NOT SUPPORTED`; Part B OOD `0/16` vs `0/16` | **Partial** — Verdict (`NOT SUPPORTED`) and reversed sign matched, but `GMR` drop (`-8.5%`) exceeded the `~3%` forecast and Part B OOD replay showed `0/16` vs `0/16` LoC (`no_alpha` only elevated extreme-case CMA-ES max to `7.21°`). |
| **`F3.6` (`H7.3` `no_G`)** | `"EXPECTED TO FAIL PRACTICAL BENEFIT MARGIN on test_ID (average pointing difference < 2% and favors no_G slightly; G exists for per-axis fault-transient attenuation)"` | **`GMR = 0.9748`** (`-2.5%`, `-0.0028°`, reversed sign) -> `NOT SUPPORTED` | **Hit** — Failed practical benefit margin with reversed pointing sign (`GMR = 0.9748`, `A10-no_G` CMA-ES max `2.626°` vs `2.380°`) as predicted. |
| **`F3.7` (`H7.4` Physical)** | `"EXPECTED TO FAIL >= +2.0 pp LoC MARGIN at eps_g = 0.015 N·m (small residual ceiling limits divergence gap on single-run infeasible episodes; secondary peak_deg/rw_sat_time_s may show small adverse shifts without crossing LoC threshold)"` | **`RD = +1.01 pp [+0.04, +1.98]` (`p_Holm = 0.1266`)** `NOT SUPPORTED`; secondary `dPeak +0.193°`, `dExcess +0.187°` | **Hit** — Primary `LoC` failed `>= +2.0 pp` (`AMEND-10`) while secondary `peak_deg` worsened (`+0.193°`) with negligible `dRW_sat_t`, matching verbatim prediction. |
| **`F3.8` (`H7.5` `geom_G`)** | `"N/A — DEGENERATE (0.000 diff by construction)"` | `GMR = 0.9992` -> `DEGENERATE` (`AMEND-09`) | **Hit** — Algebraically degenerate on `W = I_3` (`AMEND-09`) as declared. |
| **`F3.9–F3.10` (`H7.6–H7.7`)** | `"EXPECTED DIRECTIONALLY CONSISTENT (A10 best) BUT BELOW PRACTICAL MARGIN overall (though lqr_backbone degrades notably on disturbance-heavy combined strata)"` | `lqr_backbone 1.0244` (`+0.0028°`), `noise_trained 1.0519` (`+0.0056°`) -> below `1.15 / 0.05°` margin | **Hit** — Both favored `A10` directionally while staying strictly below the `1.15× / 0.05°` practical margin. |
| **`H8` (`V3-P9`)** | `"ALREADY CONFIRMED PASS (E-41)"` | Verified in `E-41` (`1,224` Fast/Bsk + `6,120` `H8` eps) | *(Pre-confirmed `E-41`)* — Excluded from `E-42` prospective tally (`100%` Fast/Bsk concordance). |

---

## 3. Main 6-Arm Confirmatory Results (`E-42`, Part A, `n = 300` Unique Faults/Region)

Because `A3_strong_classical` (`tau_rl` absent) and `A7Z_zero_residual` (`tau_rl ≡ 0`) invoke the bit-identical `CARE-LQR + ESO + Kulhavý RLS + cap_alloc` trajectory across all `300` clusters in `test_ID`, `test_OOD`, and `stress` (`GMR = 1.0000`, `IQM`, `p95`, `CVaR10`, `RMST`, `TV`, and `LoC` identical to `1e-15`), they are merged into a single **`A3 / A7Z (Backbone)`** row in Table 1 (`6` main protocol arms total).

| Region | Arm (`6`-Arm Main Set) | Pooled Eps | Clust LoC (`UB95`) | `GMR_reg` | `IQM (°)` | `p95 (°)` | `CVaR10 (°)` | `RMST (80 s)` | `TV (N·m)` | `Rate RMS` |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`test_ID`** | **`A10_ccr_v3`** | `2,400` | **`0/300 (0.99%)`** | **`0.8791`** | **`0.0462`** | **`0.1051`** | **`0.1113`** | **`6.813`** | **`4.889`** | **`0.0212`** |
| `test_ID` | `A3 / A7Z (Backbone)` | `300` | `0/300 (0.99%)` | `1.0000` | `0.0613` | `0.1294` | `0.1399` | `7.794` | `4.891` | `0.0212` |
| `test_ID` | `A8_aftc` | `300` | `0/300 (0.99%)` | `0.7279` | `0.0296` | `0.0558` | `0.0618` | `2.324` | `6.110` | `0.0241` |
| `test_ID` | `A6_rl_oracle_gate` *(priv.)* | `2,400` | `0/300 (0.99%)` | `0.8217` | `0.0387` | `0.0804` | `0.0937` | `5.619` | `4.700` | `0.0211` |
| `test_ID` | `A9_rl_rta` | `2,400` | `0/300 (0.99%)` | `1.5867` | `0.1219` | `0.2469` | `0.2577` | `6.316` | `23.523` | `0.1180` |
| `test_ID` | `A4_unstructured_rl` | `2,400` | `0/300 (0.99%)` | `1.6538` | `0.1279` | `0.2769` | `0.2894` | `6.437` | `18.926` | `0.0944` |
| **`test_OOD`** | **`A10_ccr_v3`** | `2,400` | **`0/300 (0.99%)`** | **`0.9535`** | **`0.0566`** | **`0.2728`** | **`0.3987`** | **`6.857`** | **`5.275`** | **`0.0228`** |
| `test_OOD` | `A3 / A7Z (Backbone)` | `300` | `0/300 (0.99%)` | `1.0000` | `0.0624` | `0.2775` | `0.4322` | `7.142` | `5.259` | `0.0227` |
| `test_OOD` | **`A8_aftc`** | `300` | **`5/300 (3.47%)`** | `1.0309` | `0.0463` | `1.7508` | **`3.3628`** | `8.369` | `6.799` | `0.0304` |
| `test_OOD` | `A6_rl_oracle_gate` *(priv.)* | `2,400` | `0/300 (0.99%)` | `1.8317` | `0.1217` | `2.4285` | `2.4890` | `6.546` | `6.085` | `0.0331` |
| `test_OOD` | `A9_rl_rta` | `2,400` | `0/300 (0.99%)` | `2.7090` | `0.2845` | `0.6190` | `0.7039` | `6.978` | `23.036` | `0.1475` |
| `test_OOD` | `A4_unstructured_rl` | `2,400` | `0/300 (0.99%)` | `3.1487` | `0.3300` | `0.9139` | `0.9892` | `7.198` | `19.613` | `0.1235` |
| **`stress`** | **`A10_ccr_v3`** | `2,400` | `10/300 (5.59%)` | **`0.9663`** | **`0.1077`** | `4.6816` | `8.1369` | **`12.542`** | `5.673` | `0.0282` |
| `stress` | `A3 / A7Z (Backbone)` | `300` | `9/300 (5.18%)` | `1.0000` | `0.1188` | `4.5594` | `7.9280` | `12.844` | `5.666` | `0.0282` |
| `stress` | **`A8_aftc`** | `300` | **`22/300 (10.31%)`** | `1.3772` | `0.1379` | `16.0320` | **`33.6271`** | `17.261` | `7.093` | `0.0390` |
| `stress` | `A9_rl_rta` | `2,400` | `11/300 (6.00%)` | `2.4635` | `0.3960` | `5.1403` | `10.3972` | `13.109` | `21.649` | `0.1690` |
| `stress` | `A4_unstructured_rl` | `2,400` | `11/300 (6.00%)` | `2.9413` | `0.5099` | `4.8659` | `8.7808` | `13.491` | `19.562` | `0.1513` |

*(Note: `A6_rl_oracle_gate` was not part of the `stress_ctrl` matrix; `test_ID` zero-crossing rates are `0.643` for `A10` / `A3` / `A7Z`, `1.203` for `A8`, `1.347` for `A9`, and `1.178` for `A4`.)*

### 3.1 Paired Exact McNemar LoC Contrasts (OOD & Stress Attribution)

1. **`test_OOD` `LoC` (`A10_ccr_v3` vs `A8_aftc` & Backbone Identity, `n = 300`):**
   - `A10_ccr_v3` vs `A8_aftc`: `0/300` vs `5/300` (`n11 = 0, n10 = 0, n01 = 5, n00 = 295`, `RD = -1.67 pp [-3.84, -0.08]`), exact one-sided McNemar `p = 0.03125`, exact two-sided `p = 0.0625`, official 9-comparator Holm `mcnemar_p_holm = 0.28125`.
   - `A3 / A7Z` vs `A8_aftc`: **identical** paired discordant counts (`n11 = 0, n10 = 0, n01 = 5, n00 = 295`, `RD = -1.67 pp`, one-sided `p = 0.03125`, two-sided `p = 0.0625`).
   - **Attribution Conclusion:** Avoiding `A8_aftc`'s `5/300` OOD loss-of-control failures is a property of the **shared CARE-LQR+ESO+Kulhavý backbone**, NOT a unique effect of the RL residual term. Relative to `A3 / A7Z`, `A10_ccr_v3` preserves zero OOD LoC (`0/300` vs `0/300`) while adding modest pointing/recovery gains (`GMR_reg = 0.9535 [0.9438, 0.9626]`, `dRMST = -0.285 s`) and passing `H6d` OOD NI against `A8_aftc` (`GMR_reg = 0.9249 [0.8484, 0.9997]`, `dRMST = -1.512 s [-2.614, -0.584]`, `p_Holm < 2.0×10⁻³`).
2. **`stress` `LoC` (`A10_ccr_v3` vs `A7Z_zero_residual` / `A3` & `A8_aftc`, `n = 300`):**
   - `A10_ccr_v3` vs `A7Z_zero_residual` (`A3`): `10/300 (3.33%)` vs `9/300 (3.00%)` any-seed cluster LoC — exact paired discordant table **`n11 = 9, n10 = 1, n01 = 0, n00 = 290`** (`RD = +0.33 pp [-1.09, +1.90]`, one-sided `p = 1.0`, two-sided `p = 1.0`, `mcnemar_p_holm = 1.0`). Pooled across all `8` training seeds, `A10_ccr_v3` has `76/2,400 (3.17%)` stress LoC vs `9/300 (3.00%)` for `A7Z`.
   - **Exact Single Discordant Cluster:** `stress_combined_21882f8caecd` (`combined` stratum), where `A7Z` sits immediately below the `8.0°` steady-RMS ceiling (`7.927°`, `LoC = False`), whereas `6/8` `A10_ccr_v3` seeds cross `8.0°` (`[5.771°, 6.842°, 9.193°, 9.737°, 10.106°, 13.285°, 13.623°, 14.538°]`, `steady_rms_exceeded`).
   - Against `A8_aftc` in `stress`: `A10` vs `A8` = `10/300` vs `22/300` (`n11 = 10, n10 = 0, n01 = 12, n00 = 278`, `RD = -4.00 pp [-6.83, -1.76]`, `p_1s = 2.44×10⁻⁴`, `p_2s = 4.88×10⁻⁴`, `mcnemar_p_holm = 1.22×10⁻³`), while `A7Z` vs `A8` = `9/300` vs `22/300` (`n11 = 9, n10 = 0, n01 = 13, n00 = 278`, `RD = -4.33 pp`, `p_1s = 1.22×10⁻⁴`, `p_2s = 2.44×10⁻⁴`) — again confirming backbone-driven extreme-fault survivability.

![Figure 4. test_ID Confirmatory Pointing Performance & H3.1–H3.5 Stratified Forest Plot](figures_v3/fig04_confirmatory_id_pointing_and_strata.png)

![Figure 5. Out-of-Distribution (test_OOD) & Extreme Stress Generalization](figures_v3/fig05_ood_and_stress_robustness.png)

![Figure 6. Recovery-Time Kaplan–Meier Curves & Non-Inferiority Margin Evaluation](figures_v3/fig06_recovery_km_and_rmst.png)

---

## 4. `H4` Gate, `H5` Supervisor, `H7` Ablations, Part B Falsification & `E-41` Sim-to-Sim

### 4.1 Deterministic `H4` Gate (`AMEND-06` Per-Episode Bound) & `F3` `M3` Supervisor (`H5a–H5c`)

- **`H4` (`AMEND-06`):** Across `9,600` `test_ID + test_OOD` controllable episodes (`4,800` `A10_ccr_v3` + `4,800` `A7R_random_residual`), **`6,876 / 6,876 (100.00%)`** in-domain episodes (`1,933/1,933` ID `A10`, `1,940/1,940` ID `A7R`, `1,499/1,499` OOD `A10`, `1,504/1,504` OOD `A7R`) and all `2,724 / 2,724` out-of-domain episodes satisfy `observed_excess <= b_ep` (`0` violations; `A10` in-domain max excess `+0.00054°` ID, `+0.07185°` OOD). Combined with `E-34`/`E-39b` (`0/2,000` sampled ZOH/RK4 Lyapunov checks), **`C-24` is `SUPPORTED (conditional on A1–A6)`**.
- **`H5a` Controllable False Alarms (`n = 600` pooled ID+OOD):** Any-seed `1/600` (**`0.17%`**, `CP UB95 = 0.79%`, pooled `8/4,800 = 0.167%`, exact binomial `p_raw = 1.40×10⁻¹²`, conservative `p_Holm = 1.40×10⁻¹¹`, frozen script `7.02×10⁻¹²`) — resolves `v2`'s `20–36.7%` healthy slew false-latch defect.
- **`H5b` Infeasible Sensitivity & Latency (`n = 320` pooled ID+OOD):** Majority detection **`315/320` (`98.44%`, pooled `2,522/2,560 = 98.52%`, exact binomial `p_raw = 1.21×10⁻⁹`, conservative `p_Holm = 1.09×10⁻⁸`)** with `AUC(inf vs ctrl) = 0.9992`. Median latency `4.00 s` passes `<= 10.0 s`, **but `p95 = 66.78 s > 20.0 s` (`test_ID 64.60 s`, `test_OOD 68.71 s`)**, rendering composite `H5b` **`NOT SUPPORTED`** (`Q-16`). Archived `E-39b` dev pre/post-fix checks (`val_infeasible_30` p95 rising from `12.75 s` to `52.71 s`; `S2_rw0_lock_val` median `34.60 s -> 48.60 s`, p95 `63.16 s -> 96.84 s`) support the **hypothesis** that slower Kulhavý covariance decay under weakly excited dead wheels drives the locked `E-42` `66.78 s` p95 tail (no pre-fix locked `E-42` probe baseline exists).
- **`H5c` Boundary Sign Discrimination (`n = 177`):** `AUC(bnd sign) = 0.8529 [0.7938, 0.9069]`, `AUC(inf vs bnd) = 0.8084`; `raw_p = 0.0422`, **`p_Holm = 0.1266 > 0.05`** (`NOT SUPPORTED` vs `AUC > 0.80` after Holm correction).
- **Graceful Degradation on `320` Infeasible Probe Clusters (`AMEND-05`):** Pooled `infeasible_no_loc_pct` is `14.61%` (`A10_ccr_v3`), `14.45%` (`A10-no_supervisor`), `14.37%` (`A3 / A7Z`), `16.25%` (`A8_aftc`), `14.22%` (`A9_rl_rta`), and `12.70%` (`A4_unstructured_rl`).

![Figure 7. H4 Conditional Bounded-Influence Gate Verification Across 4,800 A10 Episodes](figures_v3/fig07_h4_bounded_influence_gate.png)

![Figure 8. M3 Physical Infeasibility Supervisor Diagnostics (H5a–H5c)](figures_v3/fig08_h5_m3_infeasibility_roc_and_latency.png)

### 4.2 Component Ablations (`H7.1–H7.7`) & `AMEND-10` Non-Circular `H7.4`

- **`H7.1` Need Gate `rho` (`A10-no_rho` vs `A10`):** Removing `rho` degrades `test_ID` pointing severely (`GMR = 2.6636 [2.5784, 2.7247]`, `dRMS = +0.1664°`, `p_Holm < 3.2×10⁻³`) — confirming `rho` is indispensable to avoid nominal/settled RL harm.
- **`H7.2` Trust Gate `alpha` & `H7.3` Directional Gate `G`:** Removing `alpha` (`GMR = 0.9151 [0.9073, 0.9227]`, `dRMS = -0.0095°`, `dRMST = -0.975 s`) or `G` (`GMR = 0.9748 [0.9724, 0.9771]`, `dRMS = -0.0028°`, `dRMST = -0.203 s`) slightly *reduces* average pointing RMS in `test_ID` (`p_Holm < 3.2×10⁻³` in the opposite direction) and likewise in `test_OOD` (`A10-no_alpha` `GMR = 0.9372`, `A10-no_G` `0.9462` vs `A10` `0.9535`), though `A10-no_G` increases OOD `CMA-ES` max RMS (`2.626°` vs `2.380°`). **`H7.2` contradicts `v2` (`E-29` `Abl_A7_no_alpha` `+0.1579°` claim)** and both `H7.2` and `H7.3` are **`NOT SUPPORTED`** on pointing RMS.
- **`H7.4` (`AMEND-10` Frozen Physical Primary Endpoint, `v3-protocol-freeze`):** On pooled `test_ID + test_OOD` oracle `infeasible + boundary` (`n = 497`: `320` infeasible + `177` boundary), **`AMEND-10` (tag `v3-protocol-freeze`) replaced the circular `M3`-latch (`10.0 pp`) endpoint with cluster-level physical `LoC` (`Z_i`) via two-sided exact paired McNemar (`>= +2.0 pp` margin)**. Observed: `295/497 (59.36%)` for `A10-no_supervisor` vs `290/497 (58.35%)` for `A10_ccr_v3` (`n10 = 5, n01 = 0`, **`RD = +1.01 pp [+0.04, +1.98]`**, `p_raw = 0.0625`, **`p_Holm = 0.1266 > 0.05`**). Because `+1.01 pp` fails both `>= +2.0 pp` (`AMEND-10`, `v3-protocol-freeze`) and legacy `10.0 pp` margins and `p_Holm > 0.05`, **`H7.4` is `NOT SUPPORTED`**. Secondary physical metrics show modest protective reductions (`dPeak = +0.193° [+0.103°, +0.281°]`, `p_2s < 4.0×10⁻⁴`; `dExcessRMS vs A7Z = +0.187° [+0.125°, +0.255°]`, `p_2s < 4.0×10⁻⁴`; `infeasible` subset `dPeak = +0.283°`), with zero RW-saturation change (`dRW_sat_t = -0.0001 s`, `p = 0.992`).
- **`H7.5` (`A10-geom_G`), `H7.6` (`A10-lqr_backbone`), `H7.7` (`A10-noise_trained`):** `A10-geom_G` (`GMR = 0.9992`, `p_Holm = 1.0`) is **`DEGENERATE`** on `W = I_3` (`AMEND-09`). `A10-lqr_backbone` (`GMR = 1.0244`, `+0.0028°`, `p_Holm < 3.2×10⁻³`) and `A10-noise_trained` (`GMR = 1.0519`, `+0.0056°`, `p_Holm < 3.2×10⁻³`) favor the ESO backbone and clean-obs training directionally, but sit strictly below the pre-registered `1.15× & 0.05°` practical utility margin (**`NOT SUPPORTED`**).

### 4.3 Part B Adversarial Falsification (`11,131` Episodes) & `E-41` Sim-to-Sim / `H8` Sweeps

| Region | Cohort | `A10_ccr_v3` | `A3 / A7Z` | `A8_aftc` | `A9_rl_rta` | `A4` | `A10-no_alpha` / `no_G` / `no_sup` |
|---|---|---|---|---|---|---|---|
| **`test_ID`** | `Sobol/CMA/Subset/Probe` | **`0%` LoC** (`max 0.248°`; Subset `UB95=0.110%`) | `0%` (`0.110%`) | `0%` (`0.094%`) | `0%` (`0.158%`) | `0%` (`0.110%`) | `0%` (`0.098–0.100%`) |
| `test_ID` | `8`-seed replay (`16` eps/arm) | **`0/16` (`0.0%`)**, `0.064°` mean | `—` | `—` | `0/16` (`0.200°`) | `0/16` (`0.214°`) | `0/16` (`0.051–0.062°`) |
| **`test_OOD`** | `Sobol (120)` / `Subset (150–153)` | **`0/120`, `0/153` (`UB95=0.259%`)** | `0/120`, `0/153` (`0.246%`) | **`1/120`, `1/150` (`UB95=1.170%`)** | `0/120`, `0/152` (`0.195%`) | `0/120`, `0/151` (`0.129%`) | `0/120`, `0/153` (`0.211–0.259%`) |
| **`test_OOD`** | `CMA-ES` (`129–144` ctrl) | **`0/136` (`0.0%`)**, `max 2.38°` | `0/144` (`0.0%`), `1.78°` | **`47/129 (36.43%)`**, `max 73.05°` | **`2/141 (1.42%)`**, `max 10.34°` | `0/135` (`0.0%`), `7.21°` | `0/143`, `0/143` (`2.63°`), `0/138` |
| **`test_OOD`** | **`8`-seed replay (`test_OOD` worst)** | **`0/16` (`0.0%`)**, `2.38°` (`47.71°` pk) | `—` | `(18/18 est. fail)` | **`12/16 (75.0%)`**, `9.00°` | **`4/16 (25.0%)`**, `6.07°` | **`0/16` (`0.0%`)**, `1.23–2.53°` |
| **`stress`** | `CMA-ES` (`66–91` ctrl) | `18/78 (23.08%)`, `68.80°` | `7/66 (10.61%)` | `6/82 (7.32%)`, `20.12°` | `4/80 (5.00%)` | `29/91 (31.87%)`, `88.67°` | `22/73 (30.14%)` (all three) |
| `stress` | `Sobol (90)` / `Probe (25)` | `2/90 (2.22%)`, `1/25 (4.0%)` | `2/90`, `1/25` | **`6/90 (6.67%)`, `2/25 (8.0%)`** | `2/90`, `1/25` | `2/90`, `1/25` | `2/90`, `1/25` (all three) |

- **`E-41` Basilisk `2.12.2` & `H8` Software Sensitivity (`V3-P9`):** Across `612` paired `FastRK4` vs `Basilisk 2.12.2` episodes (`1,224` total runs on the `n = 36` `val/dev` panel incl. `dev_worst_6`), **`0/612` LoC in both simulators** (`100.0%` concordance; `A10` `GMR_reg = 0.9948×`, max `1.0782×` vs `A9 2.09×` and `A4 1.81×`). Across `6,120` `H8` sweeps, `A10_ccr_v3` sustains `0/288` LoC across `0.5–3.0×` RW lag, `1`-step (`200 ms`) delay (`0.9736×`), `10/12/16-bit` quantisation (`<= 1.0539×`), `<= 3 mrad/s` unmodeled gyro bias (`<= 0.9996×`), and `int8` policy weights (`0.9996×`), while `400 ms` (`2`-step) delay induces `12.5%` LoC (`A10`) / `11.1%` (`A3 / A7Z`). Desktop-Python cycle timing (`C-15 FORBIDDEN`): `1.891 ms` mean / `3.293 ms` p99 (`E-41`), `1.816 ms` mean (`E-42` `test_ID`).

![Figure 9. H7 Component Ablations & AMEND-05 Actuator Wear Pareto Frontier](figures_v3/fig09_h7_ablation_and_wear_tradeoff.png)

![Figure 10. Part B 9-Arm Adversarial Falsification Summary Across Locked Regions](figures_v3/fig10_partB_adversarial_falsification.png)

![Figure 11. Basilisk 2.12.2 Cross-Simulator Parity & H8 Deployment-Fidelity Sensitivity](figures_v3/fig11_sim2sim_basilisk_and_h8_sweeps.png)

![Figure 12. Deterministic Replay Traces of E-42 OOD Contrast & Infeasible Safe-Mode Latch](figures_v3/fig12_case_study_trajectories.png)

---

## 5. Post-Hoc Descriptive Analyses *(Exploratory — Derived Strictly From Archived `E-42` Data)*

> **Governance Note:** All tables and telemetry summaries in this section are **post-hoc descriptive analyses** computed offline from frozen `E-42` CSVs (and `E-40` `val` where noted) without altering any confirmatory test decision or running any new test episodes.

### 5.1 `H4` Bound Tightness Ratio Distribution (`observed_excess / b_ep_deg`)

To evaluate how tight or conservative the conditional per-episode bounded-influence bound $b_{\mathrm{ep}}(\varepsilon_g, \hat{\delta}_h, \hat{\gamma}_{\mathrm{obs}}, w_{\mathrm{bg}})$ is across archived episodes (`H4`), we compute the dimensionless tightness ratio $\eta = (\mathrm{RMS}_{\mathrm{arm}} - \mathrm{RMS}_{\mathrm{A7Z}}) / b_{\mathrm{ep,deg}}$ ($\eta \le 1$ is required for $b_{\mathrm{ep}}$ satisfaction; $\eta \le 0$ means the residual arm improved pointing over `A7Z`):

| Region | Arm | Domain Cohort | `n` | `b_ep` (`°`) `p05 / Med / p95 / Max` | Tightness Ratio `p05 / p25 / Med / p75 / p95 / Max` | `% <= 0` | `% <= 0.05` |
|---|---|---|---:|---|---|---:|---:|
| `test_ID` | `A10_ccr_v3` | In-domain (`A1–A6`) | `1,933` | `1.628 / 2.222 / 2.508 / 2.674` | `-0.0158 / -0.0097 / -0.0064 / -0.0031 / -0.0005 / +0.0003` | `99.22%` | `100.00%` |
| `test_ID` | `A10_ccr_v3` | Out-of-domain | `467` | `1.429 / 2.936 / 4.425 / 4.648` | `-0.0218 / -0.0099 / -0.0051 / -0.0019 / -0.0001 / +0.0042` | `95.72%` | `100.00%` |
| `test_ID` | `A7R_random` | In-domain (`A1–A6`) | `1,940` | `1.655 / 2.214 / 2.508 / 2.656` | `-0.0009 / -0.0002 / +0.0000 / +0.0002 / +0.0008 / +0.0035` | `48.92%` | `100.00%` |
| `test_ID` | `A7R_random` | Out-of-domain | `460` | `1.424 / 2.955 / 4.416 / 4.648` | `-0.0010 / -0.0002 / -0.0000 / +0.0002 / +0.0008 / +0.0025` | `51.30%` | `100.00%` |
| `test_OOD` | `A10_ccr_v3` | In-domain (`A1–A6`) | `1,499` | `0.951 / 2.412 / 2.508 / 2.508` | `-0.0295 / -0.0115 / -0.0004 / -0.0000 / +0.0003 / +0.0315` | `79.12%` | `100.00%` |
| `test_OOD` | `A10_ccr_v3` | Out-of-domain | `901` | `0.988 / 2.161 / 2.855 / 3.067` | `-0.0055 / -0.0019 / -0.0004 / +0.0006 / +0.0032 / +0.0725` | `62.15%` | `99.89%` |
| `test_OOD` | `A7R_random` | In-domain (`A1–A6`) | `1,504` | `0.934 / 2.410 / 2.508 / 2.508` | `-0.0018 / -0.0001 / -0.0000 / +0.0001 / +0.0020 / +0.0095` | `59.38%` | `100.00%` |
| `test_OOD` | `A7R_random` | Out-of-domain | `896` | `0.990 / 2.171 / 2.850 / 3.040` | `-0.0026 / -0.0008 / -0.0001 / +0.0001 / +0.0012 / +0.0109` | `63.62%` | `100.00%` |

**Interpretation:** Across all `6,876` in-domain episodes (`test_ID` & `test_OOD`, `A10` and `A7R`), at most **`3.15%`** of the theoretical bound (`max ratio = +0.0315`) is ever consumed (`p95 <= +0.0020`). Even across all `2,724` out-of-domain episodes (e.g., temporary star-tracker dropout or high RLS estimation spread), `99.89%–100.00%` stay below `0.05` (`5%` of $b_{\mathrm{ep}}$), with a global worst ratio of `+0.0725`. The bound is mathematically sound (`100%` satisfied) and deliberately conservative because worst-case ISS gain $L_V$ (`g_{L1}`) bounds full peak $\varepsilon_g$ without crediting $\rho \cdot \alpha$ duty-cycle attenuation (`16.6%–24.2%` active fraction).

### 5.2 Hypothesized `A6_rl_oracle_gate` `test_OOD` Collapse & Confounds *(Post-Hoc Hypothesis)*

Although `A6_rl_oracle_gate` achieves the lowest `test_ID` pointing ratio (`GMR = 0.8217`) among gated RL arms, it degrades severely in `test_OOD` (`GMR = 1.8317`, `p95 = 2.4285°`, `max = 3.3663°`, vs `A10_ccr_v3` `GMR = 0.9535`, `p95 = 0.2728°`). Per-stratum `partA_test_OOD_ctrl.csv` telemetry is summarized below alongside the competing structural confounds:

| `test_OOD` Stratum | `A6_rl_oracle_gate` `GMR_reg` / `p95 (°)` / `alpha` / `rho` / `||tau_rl|| (N·m)` | `A10_ccr_v3` `GMR_reg` / `p95 (°)` / `alpha` / `||tau_rl|| (N·m)` |
|---|---|---|
| **`nominal`** | `0.6755` / `0.5611°` / `alpha 0.9917` / `rho 0.2145` / `0.00305` | `0.8190` / `0.6539°` / `alpha 0.4622` / `0.00124` |
| **`mismatch`** | `0.9818` / `0.0435°` / `alpha 0.9917` / `rho 0.2128` / `0.00302` | `0.9875` / `0.0436°` / `alpha 0.4627` / `0.00121` |
| **`partial_eff`** | `0.9118` / `0.0374°` / `alpha 0.9040` / `rho 0.2167` / `0.00308` | `0.9923` / `0.0495°` / `alpha 0.4578` / `0.00126` |
| **`bias_stiction`** | **`3.0634`** / `0.3729°` / **`alpha 0.8552`** / `rho 0.3684` / **`0.00440`** | `0.9908` / `0.0599°` / `alpha 0.4464` / `0.00125` |
| **`combined`** | **`11.1319`** / **`2.9423°`** / **`alpha 0.6896`** / `rho 0.4294` / **`0.00504`** | `0.9913` / `0.2564°` / `alpha 0.3070` / `0.00128` |
| **`ALL test_OOD`** | **`1.8317`** / `2.4285°` / `alpha 0.8864` / `rho 0.2883` / `0.00372` (`act 41.99%`) | **`0.9535`** / `0.2728°` / `alpha 0.4272` / `0.00125` (`act 24.16%`) |

**Post-Hoc Hypothesis & Confounds (Non-Causal):** We hypothesize — strictly as an observational hypothesis rather than an established causal decomposition — that elevated OOD error in `A6_rl_oracle_gate` coincides with high `alpha` (`0.8864` vs `0.4272` in `A10`, `3.0×–4.0×` larger gated residual torque `0.00372–0.00504 N·m` vs `0.00125–0.00128 N·m`) under OOD `bias_stiction` and `combined` extrapolations. However, three experimental confounds prevent isolating `alpha` as the sole cause in `E-42`: (1) **pre-fix weights** — per `D-29` (`Go-B`), `A6` reuses pre-Kulhavý `E-38` policies; (2) **hyperparameter mismatch** — `A6` selected `hp5_const_lr_large_batch` in `E-37`, whereas `A10_ccr_v3` uses `hp4_low_entropy_utd`; and (3) **oracle `alpha`** — ground-truth `h_true` prevents conservative transient attenuation during estimator uncertainty. Isolating oracle `alpha` cleanly would require re-training `A6` under matched `hp4` post-Kulhavý weights, which sits outside frozen `E-42`.

### 5.3 `A10-aftc_backbone` Telemetry & Scope Disclosure

`A10-aftc_backbone` (an exploratory hybrid outside `F1–F3` and outside `P6` bounded-influence theory) was executed in locked `E-42` `partA_test_ID_ctrl.csv` (`2,400` episodes, plus `960` episodes in `E-40` `val`) and achieves **`GMR_reg = 0.7278`** (`med 0.0295°`, `IQM 0.0296°`, `p95 0.0563°`, `RMST 2.329 s`, `TV 6.107 N·m`) — virtually identical to standalone **`A8_aftc`** (`GMR_reg = 0.7279`, `med 0.0294°`, `IQM 0.0296°`, `p95 0.0558°`, `RMST 2.324 s`, `TV 6.110 N·m`). Logged gate telemetry in `partA_test_ID_ctrl.csv` explains this near-identity:

| `test_ID_ctrl` Arm | Eps | `med (°)` | `p95 (°)` | `mean_rho` | `p95_rho` | `mean_alpha` | `mean(rho·alpha)` | `mean ||tau_rl_raw||` | `mean ||tau_rl_gated||` | `rl_active_frac` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`A8_aftc`** *(standalone)* | `300` | `0.0294` | `0.0558` | `0.0000` | `0.0000` | `0.0000` | `0.0000` | `0.00000 N·m` | `0.00000 N·m` | `0.00%` |
| **`A10-aftc_backbone`** *(exploratory)* | `2,400` | `0.0295` | `0.0563` | **`0.0807`** | `0.1055` | `0.4221` | **`0.0341`** | `0.01022 N·m` | **`0.00045 N·m`** | **`8.10%`** |
| **`A10_ccr_v3`** *(primary LQR+ESO)* | `2,400` | `0.0460` | `0.1051` | `0.1490` | `0.1740` | `0.4136` | `0.0618` | `0.01181 N·m` | `0.00073 N·m` | `16.58%` |

Because `A8_aftc` already holds steady pointing errors inside or near the `rho` deadzones (`mean_rho` drops by nearly half from `0.1490` to `0.0807`, `rl_active_fraction` drops from `16.58%` to `8.10%`, and effective residual torque drops to `0.45 mN·m` despite comparable raw SAC proposals `10.22 mN·m`), the CCR gate automatically stands down and leaves the adaptive sliding-mode backbone unaltered in `test_ID`.

> **Transparent Scope Disclosure (No New Test Runs):** `A10-aftc_backbone` was **not** included in frozen `E-42` `partA_test_OOD_ctrl.csv` or `partA_stress_ctrl.csv` (nor in `probe` CSVs); it appears only in `E-42` `test_ID_ctrl` and `E-40` `val` (`960` eps: `GMR = 0.8289` vs `A8_aftc` `0.8285`). Consistent with the locked zero-new-test-runs rule, no post-hoc `test_OOD` or `stress` episodes were executed for `A10-aftc_backbone`, and whether the `rho`-gated hybrid would inherit or mitigate `A8_aftc`'s `5/300` `test_OOD` / `36.43%` CMA-ES estimator sensitivity remains untested.

---

## 6. Auxiliary, Pre-Fix & Clamp-Sensitivity Arms (`test_ID_ctrl`)

| Group / Category | Arm | Eps | Clust LoC | `GMR_reg` (`E-42`) | `IQM (°)` | `p95 (°)` | `RMST (s)` | `TV (N·m)` | Role / Notes |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| Primary Proposed | `A10_ccr_v3` | `2,400` | `0/300` | `0.8791` | `0.0462` | `0.1051` | `6.813` | `4.889` | Frozen `A10a_clean_obs` (`hp4`, `8/8` seeds `< 1.0`, `1.816 ms` cycle) |
| Unselected Variant | `A10b_asym_critic` | `2,400` | `0/300` | `0.9214` | `0.0507` | `0.1120` | `7.167` | `4.887` | Asymmetric critic (`E-40` runner-up, `D-28`) |
| Exploratory *(non-P6)* | `A10-aftc_backbone` | `2,400` | `0/300` | `0.7278` | `0.0296` | `0.0563` | `2.329` | `6.107` | Mirrors `A8` (`0.7279`, `6.110 N·m`); `test_ID` & `val` only |
| Pre-Fix Classical (`D-29`) | `A3_v2_estimator` | `300` | `0/300` | `1.0699` | `0.0637` | `0.2067` | `7.801` | `4.765` | Isotropic RLS; degrades to `1.4428` (`CVaR10 1.50°`) in `test_OOD` |
| Empirical Noise | `A7R_random_residual` | `2,400` | `0/300` | `1.0000` | `0.0613` | `0.1314` | `7.790` | `5.400` | Noise band `[1.000003, 1.000970]` (`sample_seed` `1.0010`) |
| Clamp Sensitivity | `A10-eps0.025` | `2,400` | `0/300` | `0.8377` | `0.0413` | `0.0884` | `6.277` | `4.932` | Non-invariant $\Omega_c$ clamp sensitivity (`D-25`) |
| Secondary Ungated | `A4_unstructured_rl_eps0.06` | `2,400` | `0/300` | `2.5746` | `0.2187` | `0.5778` | `3.933` | `68.529` | Vacuous clamp: `14×` torque chatter blow-up (`rateRMS = 0.339`) |
| `H7.1` Ablation | `A10-no_rho` | `2,400` | `0/300` | `2.3416` (`2.664×`) | `0.2065` | `0.3896` | `6.802` | `5.035` | Confirms `rho` prevents nominal/settled harm (`p_Holm < 3.2×10⁻³`) |
| `H7.2` Ablation | `A10-no_alpha` | `2,400` | `0/300` | `0.8045` (`0.915×`) | `0.0376` | `0.0802` | `5.838` | `4.913` | Lower ID/OOD RMS (`H7.2` `NOT SUPPORTED`; contradicts `v2` `C-11`) |
| `H7.3` Ablation | `A10-no_G` | `2,400` | `0/300` | `0.8570` (`0.975×`) | `0.0436` | `0.0947` | `6.610` | `4.888` | Slightly lower ID RMS; higher OOD CMA-ES max (`2.626°` vs `2.380°`) |
| `H7.4` Ablation | `A10-no_supervisor` | `2,400` | `0/300` | `0.8445` | `0.0421` | `0.0922` | `6.368` | `4.893` | Probe physical `LoC` `+1.01 pp` (`p_Holm = 0.1266`); `dPeak +0.193°` |
| `H7.5` *(Degenerate)* | `A10-geom_G` | `2,400` | `0/300` | `0.8784` (`0.999×`) | `0.0462` | `0.1027` | `6.813` | `4.887` | Degenerate on symmetric `W = I_3` (`AMEND-09`) |
| `H7.6` Ablation | `A10-lqr_backbone` | `2,400` | `0/300` | `0.9005` (`1.024×`) | `0.0493` | `0.1025` | `6.932` | `4.350` | Directionally favors ESO (`+0.0028°`), `< 1.15 / 0.05°` margin |
| `H7.7` Ablation | `A10-noise_trained` | `2,400` | `0/300` | `0.9247` (`1.052×`) | `0.0514` | `0.1114` | `7.180` | `4.889` | Directionally favors clean-obs (`+0.0056°`), `< 1.15 / 0.05°` margin |

---

## 7. Limitations & Threats to Validity

1. **Sub-Noise-Floor Pointing Gains & Sensor/Estimator Floors:** On `spacecraft_reference_001`, raw 3-axis RMS star-tracker noise is **`3-axis RMS = 0.0496° (√3·σ_ST, 0.02865°/axis)`** and the onboard 6-state **MEKF steady-state estimation floor is `0.0158°`**. All `test_ID` stratified `H3` reductions (`0.0115°–0.0192°`, i.e., `0.012°–0.019°`) sit at or near the `0.0158°` MEKF floor and far below star-tracker `3-axis RMS = 0.0496°` noise and the pre-registered `0.05°` practical margin (`Branch A` rejected), while remaining smaller than standalone `A8_aftc` in-domain precision (`0.0296°` IQM, `2.324 s` RMST).
2. **Single Spacecraft Bus & Three-Orthogonal-Wheel Configuration (`W = I_3`):** Results apply to one rigid `100 kg` cubic bus with `3` orthogonal wheels aligned to principal axes. Algebraic collinearity renders `A10-geom_G` (`H7.5`) degenerate against diagonal `G`, and rank-2 actuator failure leaves zero RW nullspace (precluding 4-wheel pyramid reallocation).
3. **Single Orbit and Restricted Disturbance Model:** All runs use one circular `500 km` / `51.6°` Keplerian LEO orbit with gravity-gradient and residual magnetic dipole (`<= 0.01 A·m²`) torques under IGRF-14; aerodynamic drag, solar radiation pressure (`enabled: false`), and flexible solar-array modes are outside this study.
4. **Fixed Hyperparameter Budget (`6` Configs × `2` Seeds) & Pre-Fix `E-37` Selection:** Equal-budget SAC screening was locked in `E-37` (`6` configs × `2` seeds) under isotropic RLS prior to the `E-39`/`D-29` Kulhavý fix (and `A6_rl_oracle_gate` reused `E-38` `Go-B` weights), with zero post-fix hyperparameter re-tuning to prevent adaptive overfitting.
5. **Falsification Counts Are Targeted Search Outcomes, Not Probabilities:** `Part B` CMA-ES (`36.43%` `A8` OOD LoC, `23.08%` `A10` stress CMA-ES LoC) and `8`-seed worst-case replay rates (`A9 75%`, `A4 25%`) reflect adversarial optimization against worst-case regions of the controllable manifold, not unconditional probability estimates under uniform fault priors (for which Sobol / SubsetSim `UB95` bounds apply).
6. **Conservatism of the `H4` Bound (`<= 3.15%` Consumed):** Across all `6,876` in-domain episodes, observed excess uses at most `3.15%` (`+0.0315`) of $b_{\mathrm{ep}}$. While confirming mathematical soundness (`100.0%` satisfaction), worst-case peak $\varepsilon_g$ L1 gain bounds without $\rho\cdot\alpha$ duty-cycle credit make the bound too conservative for tight performance budgeting.
7. **Single-Cluster Stress Dominance (`stress_combined_21882f8caecd`):** The `A10_ccr_v3` vs `A7Z` stress LoC difference (`10/300` vs `9/300`, `p = 1.0`) is driven by a single borderline cluster (`stress_combined_21882f8caecd`), where `A7Z` finishes at `7.927°` (just under `8.0°`) while `6/8` `A10` seeds exceed `8.0°`.
8. **`H5b` Detection Latency Trade-Off (`66.78 s` p95, `Q-16`):** Kulhavý rank-1 directional forgetting removes isotropic-RLS bias-cancellation collapse in the evaluated conditions (`A3_v2_estimator` `test_OOD` `GMR = 1.4428`); archived `E-39b` dev pre/post-fix checks (`val_infeasible_30` p95 `12.75 s -> 52.71 s`; `S2_rw0_lock_val` med `34.60 s -> 48.60 s`, p95 `63.16 s -> 96.84 s`) support the **hypothesis** that slower `rls_g` covariance decay on weakly excited dead wheels contributes to the locked `E-42` `H5b` `66.78 s` p95 tail (no pre-fix locked `E-42` probe run exists; `Q-16`).
9. **`400 ms` (2-Step) Delay Sensitivity Belongs to the Backbone (`H8`):** In `E-41` software sweeps (`0/288` LoC through `200 ms`), adding a `2`-step (`400 ms`) loop delay induces `12.5%` LoC on `A10_ccr_v3` and `11.1%` on standalone `A3 / A7Z` (vs `0.0%` on `A8_aftc`), showing phase-margin erosion in the shared `CARE-LQR+ESO` backbone.
10. **Simulation-Only `float64` Host Execution (`C-15 FORBIDDEN`):** Confirmatory `E-42` and Basilisk `E-41` trajectories executed solely on a desktop Windows host in `float64` Python (`1.891 ms` mean cycle time, `E-41`). Bridging to target execution (deterministic C99 `float32` parity, external SIL lockstep under packet delay/jitter/loss, and target-board timing) is addressed sequentially by the Part C `PIL`-readiness package (`codes/v3/docs/pil/`) while `C-15` remains `FORBIDDEN` until real hardware HITL testing exists.

---

## 8. Conclusion & Future Work

The pre-registered `CCR v3` verification campaign (`99,206` confirmatory/falsification episodes in `E-42` + `7,344` Basilisk/`H8` episodes in `E-41`) establishes a reproducible methodology for **conditional assured integration (`A1–A6`, `C-24`)** of residual reinforcement learning inside a spacecraft attitude fault-tolerant control loop (**`Branch B (with NI caveat)`**, `D-32`). Specifically, `0/300` OOD LoC and `9/300` vs. `22/300` extreme-stress LoC relative to adaptive sliding-mode FTC (`A8_aftc`) are properties of the **CARE-LQR + ESO + Kulhavý backbone (`A3 / A7Z`)**; the gated `8`-seed SAC layer (`A10_ccr_v3`, `eps_g = 0.015 N·m`) **preserves** that backbone survivability (`0/300` ID & OOD LoC, `0/16` OOD replay LoC), delivers statistically detectable but sub-noise-floor `test_ID` pointing refinement (`-0.012°` to `-0.019°`, `< 0.05°`), maintains `100.00%` (`6,876/6,876`) in-domain `H4` bound compliance, and suppresses both the `4×` torque chatter (`18.9–23.5 N·m`) and OOD adversarial replay failures (`25%–75%`) of `A4`/`A9` in the evaluated conditions.

### Future Work
1. **Tightening `H4` via $\rho \cdot \alpha$ Duty-Cycle Credit:** Incorporate measured gate attenuation (`16.6%–24.2%` active duty cycle) into the discrete Lyapunov / L1 excess theorem to tighten $b_{\mathrm{ep}}$ well below its present `<= 3.15%` utilization ceiling.
2. **Dual-Rate `M3` Supervisor & Estimator (`Q-16`):** Decouple fast sliding-window residual fault detection (`<= 10 s` p95 latency target) from slow Kulhavý parameter identification without reintroducing false alarms (`<= 0.5%` FA).
3. **Four-Wheel Pyramid Geometry (`W` Over-Actuated):** Extend CCR gating and directional support projection `G` (`H7.5`) to a non-collinear 4-wheel pyramid where nullspace momentum management and fault redistribution are active.
4. **`SIL → PIL → HIL` Engineering Progression (`Q-15`, Part C):** Execute the staged `V4` validation roadmap ([`V4_PIL_HIL_MISSION_DRAFT.md`](pil/V4_PIL_HIL_MISSION_DRAFT.md)) building on Part C (`src/adcs/deploy/`, `embedded/` C99, `sil/` lockstep harness, `ICD_V3.md`).
5. **Graceful-Degradation Objectives Beyond the Infeasible Boundary:** Formulate degraded-mission spin/sun-safe targets for oracle-infeasible rank-2 faults where full 3-axis pointing is physically unachievable.
6. **Multi-Configuration & Multi-Orbit Generalization:** Evaluate diverse bus inertias, inclinations, aerodynamic/SRP disturbances, and non-isotropic actuation.
