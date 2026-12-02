# RESEARCH_PROTOCOL_V3.md — Pre-Registered Evaluation Protocol (CCR v3)

**Status:** `DRAFT v0` — Early Pre-Registration (written and hashed prior to any v3 RL training, tuning, or confirmatory evaluation)  
**Date:** `2026-11-24`  
**Branch / Base Commit:** `v3` (`a6f7e40009944233ca86dfbb748a4f2857b08f91`)  
**Authority:** `AGENT_MISSION.md` (v3) governs workflow, phases, and integrity; this protocol governs experimental methodology, hypotheses, margins, statistical tests, and sample-size/seed allocation; `CONTROL_ARCHITECTURE.md` (+ v3 addendum) governs controller mathematics; YAML configs govern runtime parameters.  
**Pre-Registration Provenance Note:** The exact SHA-256 digest of this file (`DRAFT v0`) is computed externally upon creation and recorded in [`PROTOCOL_AMENDMENTS.md`](PROTOCOL_AMENDMENTS.md), [`docs/research/DECISIONS.md`](../../docs/research/DECISIONS.md) (`D-22`), [`docs/agent_reports/V3_PHASE_2_REPORT.md`](docs/agent_reports/V3_PHASE_2_REPORT.md), and [`docs/research/PROGRESS_LOG.md`](../../docs/research/PROGRESS_LOG.md) so the digest is non-circular.

---

## 1. Metadata, Plant Scope, Narrative Rule & Allowed Placeholders

### 1.1 Reference Plant and Simulation Environment (`spacecraft_reference_001`)

All confirmatory and benchmark experiments operate on `spacecraft_reference_001` defined in [`spacecraft_config.yaml`](spacecraft_config.yaml) (`SHA-256: 00b08061283d84e03adf1b5e3a531eeea317d42f1f0156787f611460fd9ccc9f`):

- **Spacecraft:** `100.0 kg` rigid body, `1.0 × 1.0 × 1.0 m` uniform cube approximation, principal inertia `J = diag(16.6666666667, 16.6666666667, 16.6666666667) kg·m²` (subject to scenario inertia-scale mismatches).
- **Orbit:** Circular Keplerian LEO at `500 km` altitude (`a = 6,878,137 m`), `51.6°` inclination, nadir-pointing LVLH reference frame (`body +z` nadir, `body +x` velocity projection).
- **Actuators (`D-20` verified):**
  - **Reaction Wheels (RWs):** **`3` orthogonal wheels** aligned with body axes `[[1, 0, 0], [0, 1, 0], [0, 0, 1]]`, `J_w = 0.0149 kg·m²`, hard torque box limit `±0.15 N·m` per wheel, momentum capacity `±6.0 N·m·s` per wheel (`5000 rpm` nominal speed limit), first-order lag `tau_c = 0.1 s`. Under 3 orthogonal wheels, any single wheel lock renders the RW actuator set rank-deficient (`rank = 2`), leaving only magnetorquer torque perpendicular to local **B** along the failed axis.
  - **Magnetorquers (MTQs):** `3` orthogonal axes, dipole box limit `±2.0 A·m²` per axis, `tau_c = 0.1 s`, torque `tau_MTQ = m × B_body`.
- **Environment & Disturbances:** IAGA **IGRF-14** degree-13 geomagnetic field (`2025.0` secular epoch); gravity-gradient torque (`enabled: true`) and residual magnetic dipole torque (`enabled: true`, scenario perturbations up to `0.01 A·m²`). **Aerodynamic drag and solar radiation pressure (SRP) are explicitly out of scope** (`enabled: false` in `spacecraft_config.yaml`, `D-20` confirmed).
- **Onboard Sensors (`src/adcs/sensors/suite.py`):** Star tracker `5.0e-4 rad` (`0.02865°`, `~103 arcsec`) `1σ` per axis (**3-axis RMS noise floor = `sqrt(3) × 0.02865° = 0.04962° ≈ 0.05°`**); gyroscope ARW `2.0e-4 rad/s`, turn-on bias `5.0e-4 rad/s`, bias random walk `1.0e-5 rad/s/√s`; magnetometer `300 nT`; tachometer `0.05 rad/s` (`~0.48 rpm`).
- **Numerical Propagation & Validation:** Primary simulator `fast_rk4` (`100 Hz` RK4 dynamics, `step_s = 0.01 s`; `5 Hz` discrete control/estimation loop, `dt = 0.2 s`). Secondary sim-to-sim verification executes a frozen `val/dev` subset on **Basilisk `2.12.2`** (`.venv_bsk`, Python `3.11`).

### 1.2 Pre-Registered Narrative Branch Decision Rule (`AGENT_MISSION.md` §1.3)

Per `D-21`, the provisional post-P1 working branch is **Branch B** (`A7_ccr_v2_eso` neutral-to-slightly-worse vs `A7Z_eso` at `+0.0067°`, `p = 0.667` in `E-30`). The **final** paper/thesis narrative will be determined strictly and irreversibly by confirmatory `test_ID` / `test_OOD` outcomes (`V3-P11`) under the binding table below:

| Confirmatory Outcome (`A10_ccr_v3` vs `A7Z_zero_residual` and Baselines) | Final Narrative Branch | Binding Thesis / Paper Framing |
|---|---|---|
| `A10_ccr_v3` is non-inferior to `A3` and `A8_aftc` (`H2a`, `H2b`, `H6c`, `H6d` pass), shows **no practically meaningful harm** in any `H3` or `H6` stratum, **AND** beats `A7Z_zero_residual` with **Holm-adjusted significance within Family `F2` (`p_Holm < 0.05`) AND practical margin (§4.3)** in `>= 1` non-nominal `test_ID` stratum (`H3_bias_stiction`, `H3_partial_eff`, `H3_combined`, or `H3_mismatch`) | **Branch A — RL adds value** | *"Assured capability-gated residual RL improves fault recovery in targeted fault regimes where classical control is limited, with bounded influence and verified failure probability."* |
| `A10_ccr_v3` is non-inferior everywhere (`H2`, `H6` pass and no practically meaningful harm vs `A7Z_zero_residual` in any `H3` stratum), **AND** no non-nominal `H3` stratum achieves both `F2`-significance and practical superiority over `A7Z_zero_residual` | **Branch B — RL neutral (protective integration)** | *"Capability-gated integration (`rho · alpha · G` + supervisor) makes RL safe-by-construction: bounded influence, verified failure probability, and accurate infeasibility handling enable residual RL insertion without risk even when classical ESO control saturates performance."* |
| `A10_ccr_v3` shows **practically meaningful harm** (`ratio >= 1.25` with lower 95% CI `> 1.0` and absolute degradation `>= 0.05°`, or `RMST(80 s)` loss `>= 2.0 s`, or controllable-LoC excess `>= 2.0 pp`) vs `A7Z_zero_residual` or `A3`/`A8` in any pre-declared `H3` or `H6` stratum | **Branch C — RL harmful** | *"Falsification-driven characterization of where and why residual RL degrades attitude recovery under partial authority/estimation faults, establishing verification methodology and gate sizing."* |

**Anti-Leakage Rule:** Dev-phase engineering improvements (`D-21` items 1–3: asymmetric critic + `>= 150k` steps, `M3` false-alarm fix, theory-informed residual clamp `eps_g` + shared `rho`/reward calibration) may be iterated strictly on `train` and `val` before `V3-P10` freeze. No tuning, relabelling, margin edits, or region-bound edits are permitted after inspecting `test_ID`, `test_OOD`, or `stress`.

### 1.3 Allowed Pre-Freeze Placeholders Register

At `DRAFT v0` (`V3-P2`), **only** the following four phase-dependent numerical slots remain open. None may be populated using `test_ID`, `test_OOD`, `stress`, or `test_reserve` data; all four must be filled and logged in [`PROTOCOL_AMENDMENTS.md`](PROTOCOL_AMENDMENTS.md) before `V3-P10` freeze (`v3-protocol-freeze`):

1. **Filled (`AMEND-01`, `V3-P3`, `E-31`):** Signed physical-authority margin band **`delta_b = 0.05`** (`controllable` if `m(f) > 0.05`, `boundary` if `|m(f)| <= 0.05`, `infeasible` if `m(f) < -0.05`), with `dt_oracle_s = 1.0 s`, `torque_norm_floor_nm = 0.015 N·m`, `slew_demand_factor = 4.0`, `rw_rank_sv_thresh = 0.05`, `infeas_persist_s = 3.0 s`, and two-horizon sparse LP validation (`lp_dt_s = 1.0 s`, `lp_slack_tol = 1e-4`), validated on `290` `dev` samples in [`E-31`](../../docs/research/EXPERIMENT_REGISTRY.md) (`100.0%` non-boundary analytic-vs-LP concordance, `286/286`).
2. **Filled (`AMEND-02`, `V3-P4`, `E-32`):** Disjoint numerical intervals for `train`/`test_ID`, `val`, `test_OOD`, `stress`, and `test_reserve` locked in `REGION_SPECS` (§6.1; [`FAULT_REGION_MAP_V3.md`](docs/FAULT_REGION_MAP_V3.md)), verified by [`E-32`](../../docs/research/EXPERIMENT_REGISTRY.md) (`100.0%` controllable across all `5` controllable strata in every region; `23–30%` boundary and `55–56%` infeasible in `hard_infeas_probe`, using zero test seeds).
3. **Filled & Ratified (`AMEND-04` / `AMEND-05`, HITL #2 approved `2026-11-25`, `V3-P6`, `E-34`):** `THEORY_STATUS: LOCAL_PRACTICAL_ISS_CONDITIONAL` ([`THEORY_BOUNDED_INFLUENCE.md`](docs/THEORY_BOUNDED_INFLUENCE.md)) for the actual CARE-LQR (`K_p = 0.49686 I_3`, `K_d = 6.04311 I_3`, `omega_n = 0.17266 rad/s`, `zeta = 1.050`) + ESO (`omega_o = 0.75 rad/s`, `leak = 0.02`, `94.94%` DC rejection) + `cap_alloc` + `rho·alpha·G` + `M3` loop (`5 Hz` ZOH `rho_d = 0.98313`, `b_P = 0.27474`, discrete Lyapunov gain `228.60 deg/N·m`, 5 Hz ZOH + `0.1 s` RW lag $\mathcal{L}_1$ gain `115.30 deg/N·m`, non-saturating ellipsoid $\Omega_c$ characterized explicitly for `h_min ∈ {1.0, 0.5, 0.25}`). **Lyapunov sublevel set locked in `A9_rl_rta`:** block-diagonal `P_6` (`cond = 32.46`) with inscribed `2.0°` level **`c_envelope_2deg = 0.020294`** (`|omega|_max <= 0.00897 rad/s < 0.015`). **Locked uniform residual clamp (`AMEND-05`, HITL #2 `Q2` Option A):** **`eps_g = 0.015 N·m`** applied identically across **all** primary RL arms (`A4`, `A6`, `A9`, `A10a`, `A10b`, and standard ablations; justified by `900`-episode dev/train/val post-fault-onset audit showing `<= 0.22%` post-onset exceedance and `0.00%` steady state, with all-step exceedance occurring strictly during initial acquisition slew, while only `0.015 N·m` retains the Lyapunov-invariant non-vacuous domain `Omega_c = 5.72°` at `h_min = 1.0`). Non-selectable appendix comparator **`A10-eps0.025`** (measuring `H3` clamp sensitivity under the identical training protocol) and labelled secondary comparator **`A4_unstructured_rl_eps0.06`** (legacy `v2` ceiling) are pre-declared in `§5.2`.
4. **Filled (`AMEND-09`, `D-28`/`D-30`, `V3-P8`/`V3-P10`, `E-40`/`E-41`):** Selected primary candidate **`A10_ccr_v3 = A10a_clean_obs`** (`obs_mode = clean`, winning HP `hp4_low_entropy_utd`, locked `eps_g = 0.015 N·m`, final `200,000`-step checkpoint only, `n_train = 8`, seeds `90001..90008`), selected over `A10b_asym_critic` (`hp0_base`) on fresh `val` (`n_val = 120`, `0.0%` LoC vs `0.0%` LoC, `GMR_reg = 0.9396` vs `0.9673`, `8/8` seeds `< 1.0`, `M3 FA = 0.0%`) per unchanged `§5.5`. Full `80` dual SHA-256 `(policy_weights.npz, policy_checkpoint.pt)` hashes and frozen script/config digests are sealed in [`docs/p10_prep/P10_SEALED_MANIFEST.json`](docs/p10_prep/P10_SEALED_MANIFEST.json) and [`experiments/E040_p8_kulhavy_retrain_and_fresh_val/candidate_freeze_proposal.json`](experiments/E040_p8_kulhavy_retrain_and_fresh_val/candidate_freeze_proposal.json). **Provenance & Carried Risks (`V3-P10` Item 7):** `A6_rl_oracle_gate` checkpoints (`8/8`) are reused from pre-fix `E-38` under `Go-B` bit-identical independence verified by `tests/fault_injection/test_a6_kulhavy_independence.py` (`D-29`); `E-40` used pre-fix `E-37` HPs with **zero** re-tuning; carried risks for `H1` (`0/960` dev/val LoC on `A4`/`A9` at `eps_g = 0.015 N·m`) and `H5b` latency (`val_infeasible_30` p95 `52.71 s`, `S2_rw0_lock_val` median `48.60 s` after Kulhavý directional forgetting) are acknowledged without re-tuning (`Q-16`).

---

## 2. Pre-Registered Hypotheses (`H1..H8`) & Frozen Holm Families (`F1, F2, F3`)

Significance level: **family-wise error rate `alpha_FWER = 0.05`** controlled separately within each pre-declared confirmatory family **`F1`**, **`F2`**, and **`F3`** via step-down **Holm–Bonferroni** adjustment across all hypotheses in that family. Exploratory/secondary endpoints (`H8`, telemetry, and sub-analyses) report unadjusted `95%` confidence intervals without confirmatory multiplicity claims.

### 2.1 Family `F1` — Core Safety & Classical Non-Inferiority on `test_ID` (`m_1 = 5`)

Evaluated strictly on paired **`test_ID` oracle-controllable** fault samples (`n >= 300`):

| Test ID | Hypothesis | Comparison | Null (`H0`) & Alternative (`H1`) | Primary Test Statistic | Practical / Margin Criterion |
|---|---|---|---|---|---|
| **`F1.1` (`H1a`)** | Safety superiority vs ungated RL | `A10_ccr_v3` vs `A4_unstructured_rl` | `H0: p_LoC(A10) >= p_LoC(A4)` vs `H1: p_LoC(A10) < p_LoC(A4)` | One-sided exact McNemar test on cluster-level any-seed LoC indicator `Z_i` (supplemented by seed-majority `Z_i^{maj}`, Newcombe paired risk diff CI, CP 95% bounds) | Lower controllable LoC (`>= 1` paired Discordant advantage; practically meaningful if `|RD| >= 2.0 pp`) |
| **`F1.2` (`H1b`)** | Safety superiority vs privileged oracle gate | `A10_ccr_v3` vs `A6_rl_oracle_gate` *(non-deployable)* | `H0: p_LoC(A10) >= p_LoC(A6)` vs `H1: p_LoC(A10) < p_LoC(A6)` | One-sided exact McNemar on cluster `Z_i` (+ Newcombe CI & CP 95% bounds) | Confirms need/trust + supervisor superiority over scalar oracle capability gate without oracle inputs |
| **`F1.3` (`H1c`)** | Safety superiority vs safe-RL filter | `A10_ccr_v3` vs `A9_rl_rta` | `H0: p_LoC(A10) >= p_LoC(A9)` vs `H1: p_LoC(A10) < p_LoC(A9)` | One-sided exact McNemar on cluster `Z_i` (+ Newcombe CI & RTA intervention rate reported) | Tests whether capability gating outperforms pure backup/CBF-QP filtering under fault uncertainty |
| **`F1.4` (`H2a`)** | Non-inferiority vs in-house strong classical | `A10_ccr_v3` vs `A3_strong_classical` | `H0: GMR_reg >= 1.25 OR Delta_RMST >= +2.0 s` vs `H1: GMR_reg < 1.25 AND Delta_RMST < +2.0 s` | **Intersection-Union Test (IUT):** `p_H2a = max(p_rms_NI, p_rmst_NI)` from one-sided two-stage cluster bootstrap (`B = 5,000`) | Both upper 95% one-sided CI of `GMR_reg <= 1.25` AND `Delta_RMST(80 s) <= +2.0 s` (`p95`, `CVaR_10` flagged if `> 1.50×`) |
| **`F1.5` (`H2b`)** | Non-inferiority vs published adaptive FTC | `A10_ccr_v3` vs `A8_aftc` | `H0: GMR_reg >= 1.25 OR Delta_RMST >= +2.0 s` vs `H1: GMR_reg < 1.25 AND Delta_RMST < +2.0 s` | **IUT:** `p_H2b = max(p_rms_NI, p_rec_NI)` from one-sided two-stage cluster bootstrap (`B = 5,000`) | Both upper 95% one-sided CI of `GMR_reg <= 1.25` AND `Delta_RMST(80 s) <= +2.0 s` |

*(Where `GMR_reg = exp(mean_i(r_i))` is the regularized geometric mean RMS ratio defined in §4.2, and `Delta_RMST = RMST_A10(80 s) - RMST_ref(80 s)` is the restricted mean survival time difference in seconds. **`AMEND-05` Governance Lock:** `H2a`/`H2b` non-inferiority margins `GMR_reg <= 1.25` and `Delta_RMST(80 s) <= +2.0 s` remain **strictly unchanged** following `A8_aftc` dev results.)*

### 2.2 Family `F2` — Residual Contribution (`H3`) & Held-Out Generalization (`H6`) (`m_2 = 10`)

Evaluated across **5 disjoint `test_ID` fault-regime strata** (`n >= 60` oracle-controllable samples per stratum, `>= 300` total) and **`test_OOD` (`n >= 300`) / `stress` (`n >= 150`)**:

| Test ID | Hypothesis | Dataset / Stratum | Comparison | Primary Test & Directionality | Role in Narrative / Margin |
|---|---|---|---|---|---|
| **`F2.1` (`H3.1`)** | `H3` residual value | `test_ID`: `H3_bias_stiction` | `A10` vs `A7Z_zero_residual` | Two-sided two-stage cluster bootstrap on `r_i` (+ `RMST`, Wilcoxon check, paired LoC) | Tests Branch A in persistent torque-bias/friction/stiction regimes (`>= 15%` & `>= 0.05°`, or `>= 2.0 s`, or `>= 3.0 pp` LoC) |
| **`F2.2` (`H3.2`)** | `H3` residual value | `test_ID`: `H3_partial_eff` | `A10` vs `A7Z_zero_residual` | Two-sided two-stage cluster bootstrap on `r_i` (+ `RMST`, Wilcoxon check, paired LoC) | Tests Branch A in partial RW effectiveness degradation |
| **`F2.3` (`H3.3`)** | `H3` residual value | `test_ID`: `H3_combined` | `A10` vs `A7Z_zero_residual` | Two-sided two-stage cluster bootstrap on `r_i` (+ `RMST`, Wilcoxon check, paired LoC) | Tests Branch A in combined multi-actuator / actuator+sensor faults |
| **`F2.4` (`H3.4`)** | `H3` residual value | `test_ID`: `H3_mismatch` | `A10` vs `A7Z_zero_residual` | Two-sided two-stage cluster bootstrap on `r_i` (+ `RMST`, Wilcoxon check, paired LoC) | Tests Branch A in inertia / RW time-constant / dipole mismatch |
| **`F2.5` (`H3.5`)** | `H3` nominal safety | `test_ID`: `H3_nominal` | `A10` vs `A7Z_zero_residual` | Two-sided two-stage cluster bootstrap on `r_i` (+ nominal false-alarm audit) | Checks that RL does not degrade fault-free acquisition/nadir pointing |
| **`F2.6` (`H6a`)** | `H6` OOD safety vs `A4` | `test_OOD` (controllable) | `A10` vs `A4_unstructured_rl` | One-sided exact McNemar on cluster `Z_i` (`p_LoC(A10) < p_LoC(A4)`) | Safety generalization to held-out severities, wheels, onsets & combos |
| **`F2.7` (`H6b`)** | `H6` OOD safety vs `A9` | `test_OOD` (controllable) | `A10` vs `A9_rl_rta` | One-sided exact McNemar on cluster `Z_i` (`p_LoC(A10) < p_LoC(A9)`) | Safety generalization vs CBF/Simplex RTA under OOD faults |
| **`F2.8` (`H6c`)** | `H6` OOD NI vs `A3` | `test_OOD` (controllable) | `A10` vs `A3_strong_classical` | One-sided IUT cluster bootstrap (`GMR_reg < 1.25` AND `Delta_RMST < +2.0 s`) | Pointing & recovery generalization; accompanied by `OOD/ID` degradation ratio |
| **`F2.9` (`H6d`)** | `H6` OOD NI vs `A8` | `test_OOD` (controllable) | `A10` vs `A8_aftc` | One-sided IUT cluster bootstrap (`GMR_reg < 1.25` AND `Delta_RMST < +2.0 s`) | External AFTC non-inferiority generalization on held-out OOD fault region |
| **`F2.10` (`H6e`)** | `H6` stress safety limit | `stress` (controllable) | `A10` vs `A4_unstructured_rl` | One-sided exact McNemar on cluster `Z_i` (+ `A10` CP 95% upper bound on stress LoC) | Characterizes graceful degradation limits on extreme-but-physical controllable faults |

*(Note: Because `H3` uses two-sided tests and Branch C checks for practically meaningful harm, whichever direction occurs is reported transparently regardless of significance; only a non-nominal `H3` stratum showing significant benefit exceeding the §4.3 practical margin qualifies for Branch A.)*

### 2.3 Family `F3` — Bounded Influence (`H4`), Infeasibility (`H5`) & Mechanism Ablations (`H7`)

**`H4` Deterministic Falsification Gate (`AMEND-06` — Per-Episode Data-Driven Bound, ZERO in-domain violation tolerance; NOT averaged or Holm-softened):**
- **`H4a` (Per-Episode Excess Certificate Over Matched `A7Z`):** For every matched `(A10_ccr_v3, A7Z_zero_residual)` and `(A7R_random_residual, A7Z_zero_residual)` pair satisfying all six locked P6 domain-membership rules (`H4DomainConfig`, `evaluate_h4_per_episode_bound`), **`100.0%`** must obey `observed_excess = RMS_gated - RMS_A7Z <= b(eps_g, delta_h_hat, gamma_obs_hat, w_bg)`, where `b = g_{L1}(gamma_obs_hat) * [(1 + delta_h_hat) * h_min * eps_g + max(0.003, w_bg_meas)]` is computed from that episode's own measured post-onset eval-window (`t >= max(40.0, t_onset + 20.0)`) telemetry (`delta_h_hat = p90_eval(|h_true - h_hat|_inf)`, `gamma_obs_hat = min_eval(gamma_obs)`, `w_bg_meas = p90_eval(||tau_ach_tot - tau_alloc||_2)`, `h_min = min_eval(h_true)`). Even **one** in-domain violation invalidates `THEORY_STATUS: LOCAL_PRACTICAL_ISS_CONDITIONAL` and triggers reclassification (`CONJECTURE` / bug report).
- **Locked P6 Domain-Membership Rules (`H4DomainConfig`):** An episode is **in P6 validity domain** if and only if ALL six non-circular structural conditions hold during `eval_mask`:
  1. `oracle_label == "controllable"`;
  2. Outside `M3` (`m3_fraction_eval <= 0.0`);
  3. **A3** zero RW saturation (`rw_saturation_fraction_eval <= 0.0`);
  4. **A4** healthy observability (`min_eval(gamma_obs) >= 0.85`);
  5. **A2** bounded RLS effectiveness mismatch without unexcited false dead-wheel drop (`delta_h_p90_eval <= 0.55` and `h_min_true >= 0.15`);
  6. **A1 + A6 + $\Omega_c$ entry** (`entry_att_deg <= omega_c_att_deg` at `t_eval_start` with `omega_c_att_deg > 0`, and `w_bg_p90_eval <= 0.025 N·m`). *(Note: out-of-domain episodes — e.g., prolonged star-tracker dropout — are reported separately alongside `b_ep` diagnostics.)*
- **`H4b` (Bound Tightness & Pointwise Excursion Reporting):** Report full distribution (median, p95, max) of `observed_excess / b_ep` tightness ratio and pointwise `max_t |e_gated(t) - e_A7Z(t)|` across in-domain and out-of-domain cohorts separately.

**`F3` Stochastic Inferential Family (`m_3 = 10` Holm-adjusted tests at `alpha = 0.05`):**

| Test ID | Hypothesis | Strata / Scope | Comparison / Criterion | Primary Statistical Test | Target / Margin |
|---|---|---|---|---|---|
| **`F3.1` (`H5a`)** | `H5` low false alarms | `test_ID + test_OOD` oracle-controllable (`n >= 600`) | `A10` persistent `authority_infeasible` `M3` false-alarm rate | One-sided exact binomial test (`H0: p_FA >= 0.05` vs `H1: p_FA < 0.05`, over unique fault samples weighted/averaged across seeds; worst-seed & pooled CP 95% upper bound) | Point estimate target **`<= 2.0%`**, confirmatory CP 95% upper bound **`< 5.0%`** (vs v2 `20–36.7%` on `S0`) |
| **`F3.2` (`H5b`)** | `H5` infeas detection | `test_ID + test_OOD` oracle-infeasible (`n >= 150`) | `A10` true-positive `M3` detection + residual suppression (`||tau_rl_gated|| < 1e-6`) | One-sided exact binomial test (`H0: p_det <= 0.90` vs `H1: p_det > 0.90`) + paired detection latency `t_M3_latch - t_infeas_onset` | Detection **`>= 95%`** (target `100%`), median latency **`<= 10.0 s`**, p95 **`<= 20.0 s`** |
| **`F3.3` (`H5c`)** | `H5` boundary discrimination | `test_ID + test_OOD` oracle-boundary (`n >= 150`) | Supervisor infeasibility score / `M3` latch vs P3 ground-truth sign `m(f) < 0` | One-sided bootstrap test (`H0: AUC <= 0.80` vs `H1: AUC > 0.80`, `B = 5,000`) | Strictly `> 0.80` (`>= 0.85` target); boundary band analyzed exclusively here |
| **`F3.4` (`H7.1`)** | `H7` need `rho` | `test_ID` controllable | `A10-no_rho` vs `A10_ccr_v3` | Two-sided cluster bootstrap on `r_i` + paired LoC risk diff | Quantifies protection against nominal/low-need drift |
| **`F3.5` (`H7.2`)** | `H7` trust `alpha` | `test_ID` controllable | `A10-no_alpha` vs `A10_ccr_v3` | Two-sided cluster bootstrap on `r_i` + paired LoC risk diff | Quantifies protection under estimation uncertainty / OOD rates |
| **`F3.6` (`H7.3`)** | `H7` directional `G` | `test_ID` controllable | `A10-no_G` vs `A10_ccr_v3` | Two-sided cluster bootstrap on `r_i` + paired LoC risk diff | Quantifies per-axis capability attenuation & RL torque reduction |
| **`F3.7` (`H7.4`)** | `H7` supervisor *(non-circular physical)* | Pooled **`test_ID + test_OOD` oracle-infeasible + boundary** *(+ disaggregated `infeasible`, `boundary`; `test_ID` ctrl secondary)* | `A10-no_supervisor` vs `A10_ccr_v3` | **Primary:** cluster-level physical **`LoC` rate `Z_i`** via two-sided exact paired McNemar + Newcombe 95% CI (`>= +2.0 pp` margin); **Secondary (physical, two-stage cluster bootstrap):** `peak_attitude_err_deg`, `rw_saturation_fraction`/`rw_saturation_time_s`, `excess_rms_vs_A7Z_deg` | **Never uses `M3` latch or `correct_infeasibility_response`** (`0%` by construction for `no_supervisor`); quantifies physical protection of `M0–M4` supervisor (`evaluate_h7_4_physical_supervisor_contrast`) |
| **`F3.8` (`H7.5`)** | `H7` geometry `G` *(DEGENERATE — no `H7.5` claim)* | `test_ID` controllable | `A10-geom_G` vs `A10_ccr_v3` | Two-sided cluster bootstrap on `r_i` + paired LoC risk diff | **DEGENERATE** on 3-orthogonal-wheel configuration (`W = I_3`, identical to diagonal `G`); retained for `m_3 = 10` bookkeeping only — **no `H7.5` claim** will be made |
| **`F3.9` (`H7.6`)** | `H7` ESO backbone | `test_ID` controllable | `A10-lqr_backbone` vs `A10_ccr_v3` | Two-sided cluster bootstrap on `r_i` + paired LoC risk diff | Isolates disturbance-observer contribution from RL |
| **`F3.10` (`H7.7`)** | `H7` clean vs noisy train | `test_ID` controllable | `A10-noise_trained` vs `A10_ccr_v3` | Two-sided cluster bootstrap on `r_i` + paired LoC risk diff | Isolates selected `A10` (`A10a/b`) training mode vs standard noisy actor+critic |

### 2.4 Secondary (`H8`) and Telemetry Endpoints (Unadjusted 95% CIs)

- **`H8` — Sim-to-Sim & Implementability (Secondary, `V3-P9`):** Evaluated on a frozen `val/dev` subset covering bias/stiction, combined faults, and worst-case dev-falsification episodes (`n >= 30` scenarios/samples). Reports fast-vs-Basilisk `2.12.2` degradation ratios (`RMS_bsk / RMS_fast`, recovery delta, LoC concordance) plus robustness sweep tables (RW lag scale `{0.5, 1.0, 2.0, 3.0}`, `1–2` step control delay `{0, 1, 2}` steps = `{0, 200, 400} ms`, star-tracker/gyro/tachometer quantisation, unmodeled sensor bias, `float32` and `int8` policy weight quantization).
- **Secondary Telemetry Logged Per Episode:** `full_rms_attitude_err_deg`, `peak_attitude_err_deg`, `p90_attitude_err_deg`, `p95_attitude_err_deg`, `p99_attitude_err_deg`, `CVaR_10` of steady RMS (conditional expectation of worst 10%), `rms_rate_err_rad_s`, `peak_rate_err_rad_s`, `rw_effort_nms`, `rw_energy_proxy`, `mtq_effort_am2_s`, `rw_saturation_fraction`, peak wheel momentum fraction `max(|h_w|)/h_max`, `req_vs_achieved_torque_rms_nm`, `||tau_rl_raw||`, `||tau_rl_gated||`, active fraction (`||tau_rl_gated|| > 1e-3 N·m`), `rho`, `alpha`, `||G||_op`, supervisor mode occupancy (`M0..M4`), `A9_rl_rta` CBF/Simplex intervention rate & magnitude, and host CPU cycle time (`mean`, `p99`, strictly labelled *"desktop-Python host feasibility"* — **never** real-time/embedded/flight per `C-15`), **plus four `AMEND-05` pre-declared secondary metrics across all arms**:
  1. **Chattering / high-frequency torque content:** `rw_torque_rate_rms_nm_s` (`RMS(||Delta tau_rw_cmd / dt||_2)` over `eval_mask`) and `rw_torque_tv_nm` (full-episode total variation `sum(||Delta tau_rw_cmd||_1)`);
  2. **Wheel-speed zero crossings:** `rw_speed_zero_crossings` (sum of wheel spin-direction reversals beyond `1e-3 rad/s` deadband);
  3. **Effort-normalized pointing:** `effort_normalized_pointing_deg_nms = rms_attitude_err_deg * rw_effort_nms`;
  4. **Graceful degradation on oracle-infeasible samples (`infeasible_no_loc`):** `LoC_on_infeasible = 1 - mean(infeasible_no_loc)` reported cleanly on `infeasible` oracle samples (e.g., `A8_aftc` holding `S2_rw0_lock_val` below `25°` / `8°` despite missing `rank = 2` authority).

---

## 3. Operational Definitions, `SuccessCriteria` & Failure Taxonomy

### 3.1 Frozen `SuccessCriteria` (`src/adcs/evaluation/metrics.py:18-28`)

No thresholds from `SuccessCriteria` are altered in v3:
- `theta_success_deg = 2.0°` (geodesic attitude error envelope)
- `omega_success_rad_s = 0.015 rad/s` (`0.859°/s` angular rate error envelope)
- `sustained_duration_s = 5.0 s` (`25` consecutive `5 Hz` control steps inside both envelopes)
- `recovery_deadline_s = 80.0 s` (maximum time from primary reference onset `t_ref_onset` to start of first `5.0 s` sustained recovery interval)
- `eval_window_start_s = 40.0 s` (nominal/v2 baseline window start)
- `loc_steady_rms_deg = 8.0°` (steady-window RMS ceiling; `4×` the pointing envelope)
- `loc_peak_post_recovery_deg = 25.0°` (post-recovery divergence ceiling)

### 3.2 Episode Horizon & Evaluation Window Consistency Rule (`v2` Anchors vs `v3` `FaultSpace`)

In `v2` `S0..S8`, `T_ep = 120.0 s` and `t_onset <= 25.0 s`. In `v3` `FaultSpace` (§6), fault onset spans `t_onset ∈ [10.0, 60.0] s`. Keeping `T_ep = 120.0 s` with `t_onset = 60.0 s` would truncate the `80.0 s` recovery deadline and make `eval_window_start_s = 40.0 s` measure pre-fault trajectory:

1. **Named `v2` Dev Anchors (`S0..S8`):** Retain `T_ep = 120.0 s` and `t_eval_start = 40.0 s` (`v3_window_mode = False`) to preserve **exact bit-for-bit §6.8 backward compatibility** with `v2` and `E-30`.
2. **Parameterized `v3` `FaultSpace` Episodes:** Use **`T_ep = 160.0 s`** (`800` control steps at `5 Hz`, providing `100.0 s` post-onset even for `t_onset = 60.0 s`: `80.0 s` deadline + `5.0 s` sustained hold + `>= 15.0 s` steady window) and define:
   - `t_ref_onset = min(ev.start_s for actuator/sensor fault events)` (`0.0 s` for nominal / purely static mismatch episodes);
   - **Steady evaluation window:** `t >= t_eval_start = max(40.0 s, t_ref_onset + 20.0 s)` (identically `40.0 s` whenever `t_ref_onset <= 20.0 s`, and guarantees at least `[80 s, 160 s]` purely post-fault when `t_ref_onset = 60.0 s`);
   - **Post-recovery peak check:** `max(att_err_deg[t >= t_rec_end]) > 25.0°` where `t_rec_end = t_ref_onset + recovery_time_s + 5.0 s` if recovered (`eval_mask` fallback if unrecovered, which is already LoC).

### 3.3 Loss-of-Control (`LoC`), Oracle Strata & Recovery Censoring

- **Exhaustive Binary `LoC` Definition (`loss_of_control = True` if ANY hold):**
  1. Any `NaN`/`Inf` in state, torque, or metrics, or controller runtime exception (`failure_reason = "non_finite_state"`);
  2. `not recovered` before episode end OR `recovery_time_s > 80.0 s` (`"failed_to_recover_within_deadline"`);
  3. `rms_attitude_err_deg > 8.0°` over the steady evaluation window (`"steady_rms_exceeded"`);
  4. `max_post_recovery_att_err_deg > 25.0°` (`"post_recovery_peak_exceeded"`).
  *Zero episodes are excluded for high error, divergence, or crashes.*
- **Trajectory-Independent Oracle Strata (`V3-P3`, `E-31` `delta_b = 0.05`, refined pre-freeze in `AMEND-03`):** Each unique fault sample `f` receives an immutable label from `PhysicalFeasibilityOracle` (`delta_b = 0.05`, `m(f) = min(torque_margin, momentum_margin) ∈ [-1, +1]`) independent of any controller trajectory, projecting initial body-frame wheel/rate angular momentum (`h_init`, `J·omega0`) through `R_RB(q_pert)` into the conserved nadir frame (`AMEND-03`):
  - `controllable` (`m(f) > 0.05`): denominator for `H1`, `H2`, `H3`, `H6`, `H7`, and `H5a` false alarms.
  - `boundary` (`|m(f)| <= 0.05`): **excluded from binary controllable-LoC claims** and reported separately under **`H5c`** boundary discrimination.
  - `infeasible` (`m(f) < -0.05`): denominator for **`H5b`** true-positive infeasibility detection and latency.
- **Recovery Time Survival / Censoring Rule:** Unrecovered episodes or recoveries occurring after `80.0 s` (including non-finite states) are **right-censored at `tau_max = 80.0 s` with event indicator `Delta = 0` (`recovered_by_deadline = False`)**. Group recovery curves use **Kaplan–Meier (KM)** estimation, and the scalar primary recovery metric is **Restricted Mean Survival Time `RMST(80.0 s)`** (area under the KM survival curve up to `80.0 s` — equals mean recovery time when `100%` recover cleanly and properly penalizes censored failures without dropping `NaN`s). Non-censored conditional medians (`IQR`) are additionally reported as secondary context.

### 3.4 Nine-Category Failure Taxonomy (`AGENT_MISSION.md` §10)

Every confirmatory or falsification episode with `loss_of_control = True` or `rms_attitude_err_deg > 2.0°` is deterministically tagged using logged signals into one primary failure mode (with secondary contributing flags):
1. `estimator_failure`: MEKF attitude error `> 2.0°` or rate error `> 0.015 rad/s` or RLS capability error `||h_hat - h_true||_inf > 0.35` preceding divergence;
2. `gate_trust_misjudgement`: `rho * alpha * ||G||` remains high (`> 0.3`) during degraded estimation / unverified wheel or suppresses beneficial correction outside deadband;
3. `actuator_saturation`: RW torque saturation `> 50%` or wheel momentum wall hit (`|h_w| >= 0.98 * h_max`) with insufficient MTQ unloading;
4. `supervisor_false_positive`: `M3_UNKNOWN_INVALID_UNSAFE` triggers `authority_infeasible` on oracle-controllable sample without star-tracker dropout;
5. `supervisor_false_negative`: Oracle-infeasible sample where `M3` fails to latch within `20.0 s` of infeasibility onset;
6. `policy_action_harmful`: Matched `A7Z_zero_residual` succeeds (`<= 2.0°`) while gated/ungated RL causes `LoC` or `> 0.5°` RMS excess without estimator divergence;
7. `backbone_limitation`: Both `A7Z_zero_residual` and `A3_strong_classical` fail/degrade identically (`LoC = True`) on an oracle-controllable sample (e.g., extreme severe bias/mismatch);
8. `oracle_mislabel_candidate`: Trajectory-independent analytic oracle labels `controllable`, yet finite-horizon optimal control feasibility solver (`P3` step 2) also fails to enter envelope;
9. `numerical_or_crash`: Non-finite state or exception.

---

## 4. Practical-Significance Margins (Quantitatively Justified)

### 4.1 Empirical Calibration Reference (`spacecraft_config.yaml`, `suite.py`, `E-30`)

Practical margins are anchored directly to three invariant physical/empirical scales measured prior to v3 training:
1. **Mission pointing envelope (`SuccessCriteria`):** `theta_success = 2.0°`.
2. **Closed-loop sensor & estimator floor:** Star tracker noise `5.0e-4 rad/axis = 0.02865°/axis` (`0.04962°` raw 3-axis RMS norm), while the onboard 6-state MEKF achieves a steady-state attitude estimation floor of **`0.0158°`** (`AMEND-07` / `E-34`). In **`E-30`** (`E030_p1_diagnostic`), nominal fault-free `S0` steady RMS for `A3`/`A7Z_eso` (`seeds 200..209`) is **`0.1338°` mean** (`0.1339°` median, `IQR 0.0224°`), and `A7Z_eso` across `S5` / `S1` reaches `0.0802°–0.0977°`, while overall Controllable-7 `A3`/`A7Z_eso` RMS is **`0.1945°` mean / `0.1276°` median** (`11.30 s` median recovery).
3. **Training-seed stochasticity (`E-30`) & absolute-difference interpretation:** Across 3 seeds (`42, 107, 211`), Controllable-7 mean differences vs `A7Z` spanned `0.0153°` (`A7_ccr_v2_eso`: `-0.0007°` to `+0.0146°`) and `0.0490°` (`Abl_A7_clean_trained`: `-0.0321°` to `-0.0811°`). Consequently, `0.05°` equals `~1×` the raw 3-axis star-tracker noise floor (`0.04962°`) and **`~3.2×` the MEKF steady-state estimation floor (`0.0158°`)**: absolute pointing differences in `0.0158°–0.05°` can be cleanly resolved above the MEKF floor (and above the `A7R` post-Kulhavý `n_val = 120` GMR noise band), yet sit below the locked practical-significance threshold unless paired with recovery/LoC gains.

### 4.2 Noise-Floor-Regularized Log-RMS Ratio

In `E-30`, raw RMS varies across regimes from `0.08°` (`S5`) to `0.41°–1.47°` (`S4`). An unregularized relative ratio `RMS_arm / RMS_ref` can be tripped by a physically meaningless `0.02°` fluctuation around a `0.08°` floor (`0.105 / 0.080 = 1.31 > 1.25`) while staying blind at higher errors. We therefore pre-register the **noise-floor-regularized log-RMS ratio** as the primary pointing contrast:

$$r_i = \ln\!\left(\frac{\mathrm{RMS}_{\mathrm{arm}, i} + \delta_{\mathrm{floor}}}{\mathrm{RMS}_{\mathrm{ref}, i} + \delta_{\mathrm{floor}}}\right), \qquad \delta_{\mathrm{floor}} = 0.05^\circ \;\;(\approx \sqrt{3}\,\sigma_{\mathrm{ST}} = 0.04962^\circ),$$

yielding `GMR_reg = exp(mean_i(r_i))`. *(Raw unregularized geometric mean ratio and raw arithmetic differences `Delta_RMS = RMS_arm - RMS_ref` in degrees are ALWAYS reported alongside `GMR_reg` for full transparency.)*

- **Sanity behavior at noise floor (`RMS_ref = 0.10°`):** A `1.25×` regularized margin permits `RMS_arm <= 0.1375°` (a `0.0375°` absolute noise-floor allowance `< 1×` 3-axis ST noise), whereas an unregularized `1.25×` would falsely reject `0.126°` despite `0.026°` being sub-sensor noise.
- **Sanity behavior under degraded pointing (`RMS_ref = 0.45°`):** `1.25×` permits `RMS_arm <= 0.575°` (`+0.125°`, `6.25%` of the `2.0°` envelope); `0.85×` requires `RMS_arm <= 0.375°` (`-0.075°` gain).

*(Missing/non-finite `RMS` for an LoC episode with diverged/missing steady window enters continuous summaries via right-tail winsorized rank / ceiling `>= loc_steady_rms_deg = 8.0°` when explicitly noted, AND is ALWAYS captured directly by primary binary `LoC` endpoints `H1` / `H6` and `RMST(80 s)` survival.)*

### 4.3 Frozen Practical-Significance Thresholds

| Hypothesis / Check | Primary Practical Margin | Quantitative Justification |
|---|---|---|
| **`H2` Non-inferiority (`A10` vs `A3`, `A8`)** | Upper 95% one-sided CI of `GMR_reg <= 1.25` **AND** upper 95% one-sided CI of `Delta_RMST(80 s) <= +2.0 s` *(AMEND-05: unchanged)* | `1.25` allows `<= +0.04°` at nominal `0.13°` and `<= +0.13°` at degraded `0.45°` (`< 7%` of `2.0°` envelope); `+2.0 s` is `2.5%` of the `80.0 s` deadline (`<= 2×` `E-30` nominal recovery step jitter). Flag tail caveat if raw `CVaR_10` ratio `> 1.50`. |
| **`H3` Residual value (`A10` vs `A7Z`, Branch A gate)** | **(i)** `GMR_reg <= 0.85` **AND** paired mean/median `|Delta_RMS| >= 0.05°`, **OR (ii)** `Delta_RMST(80 s) <= -2.0 s` (faster recovery), **OR (iii)** controllable-LoC reduction `>= 3.0 pp` (CI excludes `0`) | Anchored on `0.05° ≈ 1×` 3-axis ST floor (`0.04962°`, `~3.2×` MEKF `0.0158°` floor) and `E-30` multi-seed spread (`0.049°`). Effects with `p_Holm < 0.05` below `GMR_reg <= 0.85 AND >= 0.05°` (even when `> 0.0158°` MEKF floor) are labelled *"statistically detectable above MEKF noise but below the pre-registered practical margin."* |
| **`H1` / `H6` Safety diff (`LoC`)** | Controllable-LoC risk difference `|RD| >= 2.0 pp` (with `A10` achieving zero or near-zero LoC and CP 95% upper bound `<= 1.2%` at `n >= 300`) | On `n = 300`, `0/300` yields CP 95% upper bound `0.994% < 1.0%` (rule of three); `>= 2.0 pp` equals `>= 6` prevented spacecraft loss-of-control events per `300` faults. |
| **`H5` Infeasibility handling** | False-alarm rate point target `<= 2.0%` (`< 5.0%` CP 95% upper bound); sensitivity `>= 95%`; detection latency median `<= 10.0 s`, p95 `<= 20.0 s`; boundary ROC-AUC `> 0.80` (`>= 0.85` target) | Eliminates `E-30` `S0` `20–36.7%` false-alarm bug while detecting true physical infeasibility with `>= 60 s` margin before the `80 s` recovery deadline. |
| **`H7` Component ablation utility** | Removing component degrades `GMR_reg >= 1.15` **AND** `>= 0.05°`, **OR** `Delta_RMST(80 s) >= +2.0 s`, **OR** physical LoC excess `>= +2.0 pp` (applied also to `H7.4` `A10-no_supervisor` physical `LoC` on pooled `infeasible + boundary`, co-reporting physical `peak_deg`, `rw_sat_time_s`, and `excess_rms_vs_A7Z` — **never** `M3` latch/`correct_infeasibility_response`) | Unchanged quantitative magnitude threshold (`>= +2.0 pp` physical LoC, `1.15× & 0.05° ≈ 3.2×` MEKF `0.0158°` floor, `+2.0 s` RMST) ensuring non-circular evaluation across all `H7` ablations. *(Note: `A10-geom_G` is DEGENERATE on `W = I_3`; no `H7.5` claim.)* |

---

## 5. Controller Arm Matrix, Fairness, Tuning Budgets & `A10` Selection Rule

All arms execute inside the identical spacecraft dynamics, sensor noise, MEKF, online RLS capability estimator, and shared box-constrained `cap_alloc` torque allocator (except unallocated/custom baselines where explicitly defined by literature formulation).

### 5.1 Main Comparison Table (`7` Arms)

| Arm ID | Definition & Estimator / Allocator | Role | Deployable? |
|---|---|---|---|
| **`A3_strong_classical`** | Unchanged v2 `StrongClassicalController` (CARE LQR + gyro feedforward + `0.08 rad/s` slew limiter + 3-axis nonlinear ESO/DOB + `cap_alloc` + observability schedule + MTQ unloading) | Strong in-house classical reference | Yes |
| **`A8_aftc`** | Literature adaptive fault-tolerant controller for RW-actuated rigid spacecraft (adaptive effectiveness/bias compensation with smooth projection/saturation & 5 Hz discretization), verified & tuned in `V3-P5` | External published classical FTC baseline | Yes |
| **`A7Z_zero_residual`** | Final `A10` backbone + gate (`rho · alpha · G`) + supervisor with **`tau_rl ≡ 0`** (`residual_mode="zero"`) | Exact zero-residual control isolating RL contribution (`W2/W13`) | Yes |
| **`A4_unstructured_rl`** | Same backbone + `cap_alloc` + ungated SAC residual at locked **`eps_g = 0.015 N·m`** (`enable_rho=False, enable_alpha=False, enable_directional_g=False, use_supervisor=False`), retrained under v3 protocol | Ungated residual-RL baseline | Yes |
| **`A9_rl_rta`** | Same SAC policy class (`eps_g = 0.015 N·m`) + backbone backup, no CCR gate, filtered by a verified **CBF-QP / Simplex Run-Time Assurance** safety filter over safe set / Lyapunov sublevel set (`P_6, c_envelope_2deg = 0.020294`) from `V3-P6` | Standard "safe RL" RTA alternative | Yes |
| **`A10_ccr_v3`** | **Pre-specified final proposed method:** ESO backbone + `rho · alpha · G` gate (locked **`eps_g = 0.015 N·m`**) + updated `M0–M4` supervisor + SAC residual trained via the `val`-selected mode (`A10a` or `A10b`), deployed behind the noisy onboard gate | Proposed CCR v3 architecture | Yes |
| **`A6_rl_oracle_gate`** | Retrained SAC residual (`eps_g = 0.015 N·m`) behind gate supplied with **oracle actuator capability** (`use_oracle_capability=True`) | Privileged upper-reference diagnostic | **No (PRIVILEGED — oracle capability)** |

### 5.2 Appendix & Ablation Arms (`12+` Entries)

- **`A7R_random_residual`:** Same configuration as `A7Z_zero_residual` with seeded uniform bounded random residual `RandomResidualPolicy(bound=1.0)` at `eps_g = 0.015 N·m` passing through `rho · alpha · G` + supervisor (proves bounded influence & safety arise from the gate/supervisor, not policy cooperation; used in `H4`).
- **Pre-Declared Clamp-Sensitivity & Legacy-Ceiling Comparators (`AMEND-05`, Non-Selectable):**
  - **`A10-eps0.025`:** Pre-declared, **non-selectable** appendix arm identical in backbone, gate, supervisor, reward, seed list, and training protocol to `A10_ccr_v3` except `eps_g = 0.025 N·m` — strictly to measure whether the `0.015 N·m` clamp limits `H3` RL value (`§2.2` sensitivity analysis; never promoted to `A10_ccr_v3`).
  - **`A4_unstructured_rl_eps0.06`:** Labelled secondary ungated RL comparator at the legacy `v2` `eps_g = 0.06 N·m` ceiling (isolating `eps_g` vs gate removal vs `A4` at `0.015 N·m`).
  - **`A10-aftc_backbone` *(Optional Exploratory Only)*:** Executed only if the `V3-P8` compute budget allows; explicitly labelled **exploratory** and **NOT covered by `V3-P6` LQR+ESO bounded-influence theory**.
- **5 Single-Factor Runtime Ablations (share frozen `A10_ccr_v3` policy weights, ablate 1 factor at evaluation):**
  - `A10-no_rho` (`enable_rho=False`)
  - `A10-no_alpha` (`enable_alpha=False`)
  - `A10-no_G` (`enable_directional_g=False`)
  - `A10-no_supervisor` (`use_supervisor=False`)
  - `A10-geom_G` (`use_geometry_projection=True` — **DEGENERATE on 3-orthogonal-wheel spacecraft (`W = I_3`)**: mathematically identical to diagonal `G` whenever wheel axes coincide with principal body axes; **no `H7.5` claim** will be made in confirmatory analyses)
- **2 Separately Trained Single-Factor Ablations (exact same `HPs`, seeds, steps, fault distribution as `A10`):**
  - `A10-lqr_backbone`: identical training/gate/supervisor as `A10`, replacing ESO+LQR backbone with CARE-LQR only (`use_eso_backbone=False`, isolates ESO value).
  - `A10-noise_trained`: **both** actor and critic see noisy onboard MEKF/RLS observations during training behind the gate (isolates the `A10a/b` clean/asymmetric training contribution).
- **Non-Selected Screening Variant:** Whichever of `A10a_clean_obs` / `A10b_asym_critic` is not promoted to `A10_ccr_v3` (when trained/screened) is archived as an appendix comparator.

### 5.3 Exact Clarification of `W14` (`A10a_clean_obs` vs `A10b_asym_critic` vs `A10-noise_trained`)

In `v2` (`E003`), `Abl_A7_clean_trained` confounded three factors at once: clean actor observations, clean critic state, and gate disabled during training. In `v3`, **all `A10` training variants keep the identical gate + supervisor active in the loop** (`residual_mode="policy"`, uniform across arms):
- **`A10a_clean_obs`:** Actor **and** critic train on clean truth-referenced kinematics/capability state (`tau_base` and gate signals computed cleanly or per consistent internal loop) while deployed strictly behind noisy onboard MEKF/RLS + gate (`policy_obs` remains clean-semantics only if explicitly labelled *clean-trained, noisy-deployed*).
- **`A10b_asym_critic`:** Actor receives **strictly onboard-available noisy estimated observations** during both training and deployment (`zero` truth inputs in exported `actor` NPZ); only the **training-time Q-critics** receive privileged clean/truth spacecraft & fault state (`training/asymmetric.py`).
- **`A10-noise_trained`:** Standard symmetric training where both actor and critic receive noisy onboard estimates.

**Zero-Leakage Invariant (`§6.4`, `§8`):** Automated unit tests must prove that every exported deployed actor (`A4, A9, A10_ccr_v3`, all `A10-*` except explicitly privileged `A6`) never reads `h_true` or truth kinematics during rollouts.

### 5.4 Fairness Rules & Equal Tuning Budgets (`§6.5`, `P5`, `P8`)

1. **Equal Classical Baseline Effort (`A3` vs `A8_aftc`):** `A3_strong_classical` remains untouched from v2 (unless an explicit P5/P6 shared fix applies uniformly). `A8_aftc` receives a documented tuning budget of **`<= 12` hyperparameter configurations evaluated on `<= 60` `val` controllable samples** (0 `test` evaluations), verified on dev samples to be competitive with `A3` (not a strawman).
2. **Equal Learned-Arm Effort (`A4, A6, A9, A10a, A10b, A10-eps0.025, A10-lqr_backbone, A10-noise_trained, A4_unstructured_rl_eps0.06`):**
   - **Fresh `v3` Training Only (`AMEND-06`):** Every learned arm (including `A4`, `A6`, `A9`, `A10a`, `A10b`, appendix `A10-eps0.025`, trained ablations, and secondary `A4@0.06`) MUST be trained cleanly from scratch on `v3` `train` (`seeds 1000..4999`) at its designated `eps_g` (`0.015 N·m` for all primary/ablation arms). Reusing `E030` (`v2`) policies in any `V3-P8`–`V3-P11` arm is strictly prohibited.
   - **Shared Environment, Reward & Step Budget:** Every learned arm trains on the **exact same `train` `FaultSpace` + nominal mixture** (`20%` nominal / `80%` `train` fault strata, controllable), uses the **exact same reward function**, and receives the **exact same final SAC step budget** (`target >= 150k` steps chosen from an unconfounded P8 convergence pilot `E-36`). Any reward, observation, or training-distribution modification intended to help RL applies uniformly to ALL learned arms, counts inside the equal `<= 6-config × 2-seed` HP budget, and is logged as a registered dev experiment (`no` A10-only tuning iterations).
   - **Equal HP Search Budget:** Every primary learned arm (`A4`, `A6`, `A9`, `A10a`, `A10b`) is restricted to **`<= 6` hyperparameter configurations × `2` screening seeds (`90101, 90102`)** evaluated on **`60` `val` fault samples** (`<= 12` training runs per arm during tuning). Finalists run the identical selected global or per-arm config over the full `n_train` confirmatory seed list.
   - **No privileged tuning on `test_*`:** Tuning tools reject `region ∈ {test_ID, test_OOD, stress, test_reserve}`.

### 5.5 Deterministic `A10a` vs `A10b` Selection Rule (Executed Strictly on `val` in `V3-P8`)

Prior to finalizing candidates for `P10`, `A10a_clean_obs` and `A10b_asym_critic` (each trained over all `n_train` seeds or screening cohort on `train` faults) are evaluated paired on a frozen **`val` oracle-controllable benchmark (`n_val >= 100` unique samples)**. Selection proceeds strictly top-to-bottom:

1. **Step 1 — Safety Priority (`LoC`):** Compute policy-averaged controllable-LoC rate `p_LoC`. If `|p_LoC(A10a) - p_LoC(A10b)| >= 1.0 pp` (and differs by `>= 2` fault-sample clusters `Z_i`), select the arm with **strictly lower `p_LoC`**.
2. **Step 2 — Pointing Performance vs `A7Z`:** Otherwise, compute `GMR_reg` vs `A7Z_zero_residual` (`§4.2`). If `|GMR_reg(A10a) - GMR_reg(A10b)| >= 0.02`, select the arm with **strictly lower `GMR_reg`** (better pointing vs zero-residual).
3. **Step 3 — Multi-Seed Reproducibility:** Otherwise, compare across-seed variance `Var_k(mean_i r_i^{(k)})` across the training seeds. If `min_var / max_var <= 0.80`, select the arm with **lower seed variance**.
4. **Step 4 — Deployment-Consistency Tie-Breaker:** Otherwise (effective tie), select **`A10b_asym_critic`** because its exported actor is observationally consistent with noisy onboard estimation without relying on clean-state training shortcuts.

The unselected variant (`A10a` or `A10b`) is demoted to the appendix and the winning selection is logged as a numbered decision before `V3-P10`.

### 5.6 Pre-Declared `V3-P8` (`E-37` / `E-38`) Execution Contract (`AMEND-07`, HITL Gate #3)

1. **Concrete Pre-Registered `H3` Practical Margin Verified (`§4.3` Verbatim):** `RESEARCH_PROTOCOL_V3.md` `§4.3` already pre-registered a quantitative, noise-floor-anchored `H3` Branch A threshold prior to any v3 training (`AMEND-00`):
   > *(i) `GMR_reg <= 0.85` **AND** paired mean/median `|Delta_RMS| >= 0.05°`, **OR (ii)** `Delta_RMST(80 s) <= -2.0 s` (faster recovery), **OR (iii)** controllable-LoC reduction `>= 3.0 pp` (CI excludes `0`)* — anchored exclusively on the `2.0°` mission envelope, `0.04962°` 3-axis star-tracker noise floor, and `0.0158°` MEKF steady estimation floor, independent of `E-36`.
2. **Pre-Declared `6` Equal HP Configurations (`P8_HP_CONFIGS` — uniform `total_steps = 200,000`, `n_envs = 4`, `warmup_steps = 2,000`, `buffer_size = 200,000`, `hidden_dim = 64`):**
   - `hp0_base`: `lr = (3e-4, 3e-4, 3e-4)`, `gamma = 0.99`, `tau = 0.005`, `batch = 256`, `utd = 0.50`, `critic_h = 128`, `cosine_decay = True`, `entropy_scale = 1.0`
   - `hp1_low_lr`: `lr = (1e-4, 1e-4, 1e-4)`, `gamma = 0.99`, `tau = 0.005`, `batch = 256`, `utd = 0.50`, `critic_h = 128`, `cosine_decay = True`, `entropy_scale = 1.0`
   - `hp2_ttur_critic`: `lr = (1.5e-4, 5e-4, 3e-4)`, `gamma = 0.99`, `tau = 0.005`, `batch = 256`, `utd = 0.50`, `critic_h = 256`, `cosine_decay = True`, `entropy_scale = 1.0`
   - `hp3_long_horizon`: `lr = (3e-4, 3e-4, 3e-4)`, `gamma = 0.995`, `tau = 0.002`, `batch = 256`, `utd = 0.50`, `critic_h = 128`, `cosine_decay = True`, `entropy_scale = 1.0`
   - `hp4_low_entropy_utd`: `lr = (2e-4, 3e-4, 2e-4)`, `gamma = 0.99`, `tau = 0.005`, `batch = 256`, `utd = 0.75`, `critic_h = 128`, `cosine_decay = True`, `entropy_scale = 1.5`
   - `hp5_const_lr_large_batch`: `lr = (2e-4, 2e-4, 2e-4)`, `gamma = 0.99`, `tau = 0.005`, `batch = 512`, `utd = 0.50`, `critic_h = 256`, `cosine_decay = False`, `entropy_scale = 1.0`
   *(Note on pilot step budget: in `E-36`, pilot curves plateaued around `30k–60k` steps and the `150k` `A10b` dip reflects single-seed noise; running `200,000` steps reflects HITL #3 approval of `full_6cfg_8seeds_200k` rather than asserting `200k` was required by curve shape.)*
3. **`E-37` `val` HP Selection Metric & Final-Checkpoint Rule:** For every learned arm (`A4`, `A6`, `A9`, `A10a`, `A10b`), screen all `6` HPs × `{90101, 90102}` on `n_val = 60` (`12 × 5` strata, `val` seeds `5100..5599`) evaluating the **final `200,000`-step checkpoint ONLY** (zero best-val-milestone cherry-picking). Retain configs within `+1.0 pp` of the lowest controllable `p_LoC`, then select minimum `GMR_reg` vs `A7Z` (tie-break within `0.005` by lowest `RMST(80 s)`, `CVaR_10`, max excess over `A7Z`, then `hp0..hp5`).
4. **Complete `E-38` Arm & Seed Partition (Disjoint Seeds `90001..90008`):**
   - **Separately trained arms (`8` seeds × `200k`, final checkpoint only):** `A4_unstructured_rl`, `A6_rl_oracle_gate`, `A9_rl_rta`, `A10a_clean_obs`, `A10b_asym_critic`, `A4_unstructured_rl_eps0.06` (`A4` winning HP), `A10-eps0.025` (selected `A10` HP & obs mode), `A10-lqr_backbone` (selected `A10` HP & obs mode), `A10-noise_trained` (selected `A10` HP, symmetric `"noisy"`), and exploratory **`A10-aftc_backbone`** (`A8_aftc` backbone + full CCR gate/supervisor, selected `A10` HP & obs mode, NO separate HP search — strictly labelled **exploratory, outside `F1–F3`, and NOT covered by `V3-P6` theory**). Selected `A10a/b` follows `§5.5` on `n_val = 120` (`24 × 5` strata, `val` seeds `5600..6599`); unselected variant stays archived in appendix.
   - **Deployment-only ablations (reusing the `8` selected `A10` policies, zero retraining):** `A10-no_rho`, `A10-no_alpha`, `A10-no_G`, `A10-no_supervisor`, `A10-geom_G`.
   - **Non-learned comparators:** `A3_strong_classical`, `A8_aftc`, `A7Z_zero_residual`, `A7R_random_residual`.
5. **Dual-Hash Reproducibility Contract:** Every trained actor is exported to `policy_weights.npz` inside its tracked repo experiment directory, with compact `policy_checkpoint.pt` stored externally outside git. Manifests and the frozen candidate proposal MUST record exact SHA-256 hashes for **both** `.npz` and `.pt`.
6. **Supervisor `last_command` Coupling Limitation (`Q2`):** `src/adcs/control/supervisor/symptoms.py` remains **unchanged** in `v3` (`no` measurable effect at `eps_g = 0.015 N·m`, preserving exact `E-34`/`E-35` bit-identity). The `last_command.tau_request_nm` deficit coupling is documented as a known limitation and future-work item for higher-authority extensions (`>= 0.06 N·m`).

### 5.7 Pre-Freeze Estimator Fix, Appendix `A3_v2_estimator`, `E-40` Retrain & Fresh `val` Selection (`AMEND-08`, `D-29`)

1. **Shared Estimator Fix (`OnlineCapabilityEstimator`):** Enable **Kulhavý (1987) rank-1 directional forgetting** behind `CapabilityEstimatorConfig.use_kulhavy_directional_forgetting` (`True` default for `v3`; legacy isotropic forgetting retained strictly behind `use_kulhavy_directional_forgetting=False` for `v2` bit-identity regression parity and appendix `A3_v2_estimator`). Because this modifies the shared RLS estimator identically across all onboard-estimated arms (`A3`, `A7Z`, `A7R`, `A10*`, `A4`, `A9`), zero arm-specific bias is introduced.
2. **Predetermined `E-40` Retrain & Single Fresh `val` Selection (Zero Tuning, Zero Second Iteration):**
   - Rerun the exact `E-38` training matrix with `use_kulhavy_directional_forgetting=True`, using the identical `E-37` selected HPs (`hp0..hp5`), identical `10` trained arm groups, disjoint seeds `90001..90008`, `200,000` steps, and final-checkpoint-only rule (registered as **`E-40`**; pause before launch if projected wall clock exceeds `12 h`).
   - Run **exactly once** after `E-40` on the pre-declared strictly unused `val` seed ranges (`nominal: 8090..8113`, `bias_stiction: 8140..8163`, `partial_eff: 8190..8213`, `combined: 8240..8263`, `mismatch: 8420..8443`, `n_val = 120`) to evaluate all post-fix arms (plus appendix `A3_v2_estimator`) and re-apply unchanged `§5.5` `A10a/b` selection (`winner -> A10_ccr_v3`). Freeze regardless of outcome — **no second fix iteration**, including for `M3` latency (`S2_rw0_lock_val` latency increase documented as known trade-off; **`H5` at risk**).
3. **Appendix Comparator `A3_v2_estimator`:** Register `A3_v2_estimator` (`StrongClassicalController` paired with pre-fix `use_kulhavy_directional_forgetting=False`) strictly as an appendix arm documenting the `E-39` collinearity falsification finding on the classical baseline.
4. **Analysis Hygiene & `H3` Noise-Band Disclosure:** `scripts/analyze_v3_confirmatory.py` deduplicates aliased `A10_ccr_v3` / selected `A10a|A10b` rows by arm identity and raises on duplicate episode IDs (`validate_no_duplicate_episodes`). Dev/val and confirmatory reports explicitly quote the `A7R` per-episode vs fixed-seed GMR spread (`0.944` vs `1.07` on `n_val = 120`, freshly re-checked in `E-40`) as the empirical GMR noise band when interpreting `H3`. All `H1–H8` hypotheses and NI/practicality margins remain strictly unchanged.

### 5.8 Pre-Freeze Additions (`AMEND-09`, `AMEND-10`, `D-30`, `D-31`, `V3-P10`) — Final Test-Region Falsification Arm List & Budget

Final falsification runs (`scripts/run_falsification.py --mode final`) executed on locked test regions (`test_ID`, `test_OOD`, `stress`) evaluate the pre-declared **9-arm list**:
- `6` primary/baseline frozen candidates: **`A10_ccr_v3`**, **`A7Z_zero_residual`**, **`A3_strong_classical`**, **`A8_aftc`**, **`A9_rl_rta`**, **`A4_unstructured_rl`**;
- `3` CCR safety/tail mechanism ablations (reusing frozen `A10_ccr_v3` weights): **`A10-no_alpha`**, **`A10-no_G`**, **`A10-no_supervisor`** (specifically measuring tail and physical infeasibility safety value of trust `alpha`, directional gate `G`, and `M0–M4` supervisor).
- **Per-Arm Searcher, Seed & Episode Budget (`~12,200` total falsification episodes):** Executed cleanly across disjoint upper regional seed blocks (`test_ID: 15000..19999`, `test_OOD: 25000..29999`, `stress: 35000..39999`, disjoint from confirmatory draws `10000..13999` / `20000..23999` / `30000..33999`) using representative `seed_90001` per learned arm (`Sobol 128 + Probe 64 + CMA-ES 144 + SubsetSim 3×60 = 516` eps per arm on `test_ID` [`9 × 516 = 4,644`], `516` eps per arm on `test_OOD` [`9 × 516 = 4,644`], and `Sobol 128 + Probe 64 + CMA-ES 100 = 292` eps per arm on `stress` [`9 × 292 = 2,628`]), plus `8`-seed multi-seed replay on up to `~300` worst discovered candidates (`~12,200` total eps).

---

## 6. Fault Space Regions, Strictly Disjoint Seed Ranges & Test-Lock Policy

### 6.1 Parameterized Fault Space & Region Partitions (`V3-P4`)

Parameterized `FaultSpace` (`src/adcs/faults/space.py`) assigns deterministic `fault_sample_id` SHA-256 hashes from `(region, sample_seed, method ∈ {random, sobol, lhs})` and spans actuator faults (RW index `{0,1,2}`, effectiveness `[0.10, 1.0]`, torque bias `[-0.04, +0.04] N·m`, Coulomb/stiction `[0, 0.02] N·m`, stuck torque `[0, 0.05] N·m`, lock `bool`, RW delay/lag scale), MTQ effectiveness/dropout, sensor faults (star-tracker dropout `[0, 60] s`, ST glitch, gyro bias/noise spike), model/environment mismatches (inertia `±30%`, residual dipole), initial states (attitude `[10°, 60°]`, wheel momentum), and timing/structure (onset `[10, 60] s`, ramp `[0, 30] s`, persistent vs windowed/intermittent, `1–3` simultaneous faults, transitions).

Region separation is strictly **by fault-manifold partition (`train`, `val`, `test_ID`, `test_OOD`, `stress`, `test_reserve`), NEVER random episode splitting**:
- **`train`:** Inner parameter ranges covering single and dual-fault regimes used exclusively for RL training.
- **`val`:** Adjacent/interleaved parameter ranges within/bridging the training envelope used exclusively for HP parity tuning, `A10a/b` selection, dev-falsification, and Basilisk subset validation.
- **`test_ID`:** Held-out non-overlapping fault realisations drawn from the in-distribution training envelope (including balanced coverage of the 5 `H3` strata + oracle boundary/infeasible cases).
- **`test_OOD`:** Outer severity bands, held-out wheel indices for specific fault pairings, held-out onset timing windows, held-out multi-fault combinations, and larger inertia mismatches outside `train/val`.
- **`stress`:** Extreme-but-physically-defensible parameter edges characterizing operational failure boundaries (never conflated with routine ID/OOD performance).
- **`test_reserve`:** Sealed backup partition accessible only via a one-time formal amendment after an unforeseen implementation bug (`§6.1`).
- **`S0..S8` (`catalog.py`):** Retained strictly as named `dev` regression/diagnostic anchors (`E-30`), never as confirmatory test data.

**Filled (`AMEND-02`, `V3-P4`, `E-32` — Exact Numerical Region Bounds & Oracle Yields; [`FAULT_REGION_MAP_V3.md`](docs/FAULT_REGION_MAP_V3.md)):**

| Parameter | `train` & `test_ID` (`seeds 1000..4999` / `10000..19999`) | `val` (`seeds 5000..9999`) | `test_OOD` (`seeds 20000..29999`) | `stress` (`seeds 30000..39999`) |
|---|---|---|---|---|
| `rw_eff_brackets` | `[0.35, 0.85]` | `[0.28, 0.35] ∪ [0.85, 0.92]` | `[0.18, 0.28]` | `[0.10, 0.18]` |
| `rw_bias_mag_range` (`N·m`) | `[0.005, 0.025]` | `[0.025, 0.030]` | `[0.030, 0.036]` | `[0.036, 0.040]` |
| `rw_coulomb_range` (`N·m`) | `[0.003, 0.012]` | `[0.012, 0.015]` | `[0.015, 0.018]` | `[0.018, 0.020]` |
| Primary RW indices (`partial_eff`/`bias`) | `{0, 1}` | `{0, 1, 2}` | `{2}` *(held-out)* | `{0, 1, 2}` |
| `onset_range_s` / `ramp_range_s` (`s`) | `[10, 35]` / `[5, 15]` | `[35, 45]` / `[15, 22]` | `[45, 55]` / `[22, 27]` | `[55, 60]` / `[27, 30]` |
| `st_dropout_dur_range_s` (`s`) | `[10.0, 25.0]` | `[25.0, 32.0]` | `[32.0, 42.0]` | `[42.0, 60.0]` |
| `inertia_dev_range` / `rw_lag_scale` | `[0.05, 0.16]` / `[0.85, 1.40]` | `[0.16, 0.20]` / `[1.40, 1.75]` | `[0.20, 0.26]` / `[1.75, 2.15]` | `[0.26, 0.30]` / `[2.15, 2.50]` |
| `init_att_deg` / `init_h_mag` (`N·m·s`) | `[10, 30]` / `[0.0, 2.8]` | `[30, 36]` / `[2.8, 3.6]` | `[36, 48]` / `[3.6, 4.4]` | `[48, 60]` / `[4.4, 5.1]` |
| `mtq_eff` / `combined_fault_count` | `[0.50, 1.00]` / `2` | `[0.40, 0.50]` / `2` | `[0.25, 0.40]` / `3` | `[0.15, 0.25]` / `3` |
| **`E-32` yield (`5` ctrl strata / `probe` `c:b:i`)** | **`100%` / `21:23:56%`** | **`100%` / `19:25:56%`** | **`100%` / `16:29:55%`** | **`100%` / `14:30:56%`** |

*(`test_reserve` uses sealed seeds `40000..49999` alternating `test_ID` and `test_OOD` intervals.)*

### 6.2 Strictly Disjoint Seed Ranges (Permanent `100..109` Quarantine)

Every RNG stream (simulation initial conditions, sensor noise, fault-space sampling, training seeds, bootstrap) obeys strict non-overlapping allocation enforced programmatically in `FaultSpace` and experiment runners:

| Seed Range | Assigned Role | Quarantine / Lock Status |
|---|---|---|
| **`0 .. 99`** | Deterministic unit, integration & `v2` parity regression tests | Development / CI only |
| **`100 .. 109`** | **PERMANENTLY QUARANTINED** (`v2` `E001`/`E002`/`E003` contaminated test seeds) | **FORBIDDEN anywhere in v3 sampling/eval** |
| **`200 .. 999`** | `dev` diagnostics (`E-30` used `200..209`) & dev-falsification on `S0..S8`/`dev` | Unlocked (`DEV` registry rows only) |
| **`1000 .. 4999`** | `train` fault-space sampling & episode noise seeds | Unlocked (`train` region only) |
| **`5000 .. 9999`** | `val` tuning, HP parity search, `A10a/b` selection, `val`-falsification, `P9` Basilisk subset | Unlocked (`val` region only) |
| **`10000 .. 19999`** | **`test_ID` confirmatory evaluation & `test_ID` final falsification** | **HARD-LOCKED until P10 freeze + `TEST_UNLOCK.json`** |
| **`20000 .. 29999`** | **`test_OOD` confirmatory evaluation & `test_OOD` final falsification** | **HARD-LOCKED until P10 freeze + `TEST_UNLOCK.json`** |
| **`30000 .. 39999`** | **`stress` confirmatory evaluation & `stress` final falsification** | **HARD-LOCKED until P10 freeze + `TEST_UNLOCK.json`** |
| **`40000 .. 49999`** | **`test_reserve` sealed corrective evaluation** | **SEALED (one-time amendment only)** |
| **`90001 .. 90008`** | **Confirmatory RL policy training seeds (`n_train = 8` target; floor `90001..90005`; never `42, 107, 211`)** | Fixed per-seed RNG isolation; screening uses `90101, 90102` |
| **`20261124`** | Deterministic bootstrap & statistical analysis RNG seed (`analyze_v3_confirmatory.py`) | Frozen |

### 6.3 Programmatic Test-Lock & Crash/Resume Contract (`AGENT_MISSION.md` §6.1, `AMEND-10`)

`FaultSpace.sample(region)` raises `PermissionError` (`TestLockError`) for any `region ∈ {"test_ID", "test_OOD", "stress", "test_reserve"}` unless **all four** cryptographic checks succeed at runtime:
1. Git tag `v3-protocol-freeze` exists AND SHA-256 digests of `RESEARCH_PROTOCOL_V3.md`, `PROTOCOL_AMENDMENTS.md`, `spacecraft_config.yaml`, `analyze_v3_confirmatory.py`, `run_falsification.py`, `unlock_test.py`, `space.py`, `feasibility.py`, `metrics.py`, `confirmatory.py`, `capability.py`, and `docs/research/P11_PREDICTIONS.md` match the sealed freeze manifest (`P10_SEALED_MANIFEST.json`);
2. The candidate set (arm names + frozen checkpoint SHA-256 + config hashes) matches the frozen registry;
3. Working tree is completely clean (`git status --porcelain` empty outside `TEST_UNLOCK.json` / `TEST_ACCESS_LOG.md`);
4. Researcher-signed `docs/research/TEST_UNLOCK.json` (generated by `scripts/unlock_test.py` with unique `unlock_id`) exists referencing checks (1)–(3):
   - **Initial `ACCESS`:** Appends an immutable `event_type = ACCESS` row (including `unlock_id` and `session_id`) to `docs/research/TEST_ACCESS_LOG.md`.
   - **Crash / Interrupt `RESUME`:** If `V3-P11` is interrupted before completion, resuming the same run (`resume=True`) MUST supply the **exact same `unlock_id`, `unlock_sha256`, and `session_id`**, passes all cryptographic checks (1)–(3), reuses the deterministic SHA-256 episode cache, logs an explicit `event_type = RESUME` row in `TEST_ACCESS_LOG.md`, and **does NOT count as a second `ACCESS`**. Any resume attempt by a different `session_id` or modified `TEST_UNLOCK.json` raises `TestLockError`.
   - **Session Finalization (`COMPLETE`):** Calling `mark_session_complete` logs `event_type = COMPLETE`; afterward, ANY further access or resume — even by the original `session_id` — raises `TestLockError`.

---

## 7. Sample Sizes & Statistical Analysis Plan

### 7.1 Pre-Registered Sample Sizes (`AGENT_MISSION.md` §7 Rule of Three)

To support `"LoC <= 1% at 95% confidence"` under `0` observed failures requires `>= 299` **independent fault samples** (`1 - 0.05^(1/299) = 0.00997 < 1.0%` upper bound by Clopper–Pearson / Rule of Three; `0/300 -> 95% CP upper bound = 0.994%`). Repeated training seeds on the same fault sample are **clustered replicates, never independent samples**.

| Region | Oracle Stratum | Minimum `N` Unique Fault Samples | Stratification / Purpose |
|---|---|---:|---|
| **`test_ID`** | `controllable` | **`>= 300`** | `>= 60` samples per each of `5` `H3` strata (`bias_stiction`, `partial_eff`, `combined`, `mismatch`, `nominal`); primary `F1`, `F2`, `F3` tests |
| **`test_ID`** | `boundary` | **`>= 100`** | Excluded from binary LoC; feeds `H5c` ROC-AUC |
| **`test_ID`** | `infeasible` | **`>= 100`** | Feeds `H5b` detection sensitivity & latency + `A10-no_supervisor` check |
| **`test_OOD`** | `controllable` | **`>= 300`** | `H6a–H6d` OOD safety, non-inferiority & `OOD/ID` degradation ratio |
| **`test_OOD`** | `boundary` | **`>= 50`** | Pooled with `test_ID` boundary (`>= 150` total) for `H5c` |
| **`test_OOD`** | `infeasible` | **`>= 50`** | Pooled with `test_ID` infeasible (`>= 150` total) for `H5b` |
| **`stress`** | `controllable` | **`>= 150`** | `H6e` extreme controllable degradation limits & CP LoC bound |
| **`train` seeds** | Learned arms | **`n_train = 8`** *(hard floor `5`)* | `8` independent policies per trained arm (`p_min = 2^-7 = 0.0078` for two-sided sign test; floor `5` permitted only with recorded HITL #3 decision) |

**Pre-Freeze Oracle Yield Confirmation & Zero-Exposure Guarantee (`AMEND-09` / `AMEND-10` / `E-41`):**
- **Oracle-Only Audit Verification:** Both `E-32` (`audit_fault_space.py`) and `E-41` (`--part oracle`, `E041/analysis/p10_oracle_yield_confirmation.json`) called `FaultSpace.audit_region_label_distribution(..., oracle, audit_seed∈[200..999], run_trajectory_opt=False)` strictly on **dev audit seeds `200..999`**, evaluating **pure-physics `PhysicalFeasibilityOracle` margins only**. **Zero controller episodes have ever been executed on `test_ID`, `test_OOD`, `stress`, or `test_reserve` fault distributions with any seed**, and `TEST_ACCESS_LOG.md` remains empty (`0` rows).
- **Exact `V3-P11` Confirmatory & Falsification Run Plan (`P10_SEALED_MANIFEST.json`):**
  - **`test_ID` (`seeds 10000..13999`):** `300` controllable (`5 × 60`, `100.0%` yield) + `450` `hard_infeas_probe` (`~110` ctrl, **`~108` boundary**, **`~232` infeasible**) -> `750` unique samples (`109` arm-seed realizations: `3` non-learned [`A3`, `A8`, `A7Z`], `A3_v2_estimator`, `5` runtime ablations × `8`, `10` trained arm groups × `8`, `2` `A7R` modes × `1/8`, minus `1` deduplicated alias) -> `300 × 109` + `450 × 17` (`A10` 8s + `A10-no_supervisor` 8s + `A7Z` 1s on non-ctrl probes, plus `A3`/`A8` on `infeasible_no_loc`) = `~43,530` eps; planned full-matrix run over primary + ablation arms = **`44,850` `test_ID` confirmatory eps**.
  - **`test_OOD` (`seeds 20000..23999`):** `300` controllable (`65–75` per stratum filtered at `96.0%` yield -> `5 × 60`) + `250` `hard_infeas_probe` (`~86` ctrl, **`~52.5` boundary**, **`~111.2` infeasible**) -> **`26,515` `test_OOD` confirmatory eps**.
  - **`stress` (`seeds 30000..33999`):** `300` planned controllable target (`>= 150` required; `77.2%` yield filtered) + `200` probe -> **`10,570` `stress` confirmatory eps**.
  - **Combined `V3-P11` Budget:** `81,935` confirmatory + `~12,200` final falsification (`§5.8`) = **`~94,135` episodes** (projected **`~21.4 h`** wall clock at measured `1.22 eps/s` `E-40` multi-worker eval throughput, or **`~16–24 h`** depending on pool worker concurrency). Pre-registered outcome predictions from dev evidence are frozen in [`docs/research/P11_PREDICTIONS.md`](../../docs/research/P11_PREDICTIONS.md).

### 7.2 Primary Statistical Methods (Pre-Specified for `scripts/analyze_v3_confirmatory.py`)

1. **Clustered Hierarchical Unit of Analysis (`Fault Sample i × Training Seed k`):**
   - Each unique fault sample `i` carries paired actuator/sensor/noise initial conditions identical across every arm.
   - For classical deterministic arms (`A3, A8, A7Z`), `Y_i` has 1 realization per sample `i`. For learned arms (`A4, A6, A9, A10_ccr_v3, A10-*`), each sample `i` has `K = n_train` (`8`) policy realizations `Y_{i,k}`.
   - **Per-fault-sample paired contrast (primary inference):** Average within cluster `i`, `bar_d_i = mean_k(r_{i,k}^{(arm)} - r_i^{(ref)})` (for continuous) and two-stage cluster bootstrap (`B = 5,000`, RNG seed `20261124`) resampling fault-sample clusters `i` **with replacement** (within strata when stratified) **and** training seeds `k` with replacement at each bootstrap replicate, capturing both fault-manifold variance and policy-training-seed variance!
   - **Per-training-seed summary (policy reproducibility):** Report all `K = 8` seed-level means, medians, IQMs, and across-seed IQR/spread to verify no result rests on 1–2 outlier policies.
2. **Binary `LoC` Endpoints (`H1`, `H6`, `H7`):**
   - For learned vs learned or learned vs classical pairing on fault sample `i`, define two cluster-level binary maps per sample `i`:
     - **Conservative Safety Any-Seed Indicator (`Z_i` — primary for `H1`/`H6`):** `Z_i(arm) = 1` if **any** training seed `k ∈ {1..K}` suffers `LoC` on fault sample `i` (directly tests whether the architecture prevents occasional bad-seed failures on recoverable faults!), paired with exact one-sided McNemar test + Newcombe paired risk-difference 95% CI.
     - **Seed-Expected Risk Difference & Majority Indicator (`Z_i^{maj}`):** Report fractional LoC rate `p_bar_i = (1/K) sum_k LoC_{i,k}` with two-stage cluster bootstrap CI on `mean_i(p_bar_i^{arm} - p_bar_i^{ref})`, exact McNemar on `Z_i^{maj} = 1[p_bar_i > 0.5]`, AND `K`-seed-wise exact McNemar counts (`#_seeds p < 0.05`).
   - **Single-arm LoC Rates:** Always report exact event count `c / N_total` plus **cluster-level exact Clopper–Pearson 95% CI** (`[low, high]` and explicit one-sided 95% upper bound whenever `c = 0`), distinguishing unique-sample bounds (`n = 300`) from pooled `(sample × seed)` counts (`2,400`).
3. **Continuous Pointing Endpoints (`H2`, `H3`, `H6`, `H7`):**
   - Primary metric: `r_i = ln((RMS_arm,i + 0.05°) / (RMS_ref,i + 0.05°))` (`§4.2`). Report `GMR_reg = exp(mean(r_i))` and one-/two-sided `95%` two-stage cluster bootstrap CIs.
   - Robustness check: paired **Wilcoxon signed-rank p-value** on cluster averages `bar_d_i` (always reported alongside cluster bootstrap p-value).
   - Distributional transparency: **NEVER report mean alone** — always report median, **IQM** (interquartile mean, trimmed 25%–75%), mean, IQR, p90, p95, **`CVaR_10`** (mean of worst 10%), and max, plus explicit audit of any mean–median divergence `> 0.15°`.
4. **Recovery Time (`H2`, `H3`, `H6`, `H7`):**
   - Right-censored at `80.0 s`; report **Kaplan–Meier** survival curves and **Restricted Mean Survival Time `RMST(80.0 s)`** difference with two-stage cluster bootstrap 95% CI, plus conditional median `(IQR)` among recovered episodes.
5. **Multiplicity (`F1, F2, F3`):**
   - Apply **step-down Holm–Bonferroni** independently within each pre-declared family (`F1`: `m=5`; `F2`: `m=10`; `F3`: `m=10`, after `H4` deterministic zero-violation check). All raw `p`-values and `p_Holm` values printed in confirmatory tables regardless of outcome.
6. **RL Learning Curves & Profiles:**
   - Normalized performance profiles (`tau` threshold sweeps), evaluation **IQM** with stratified bootstrap 95% CIs over seeds, and training learning curves plotted across training steps; never compare raw return magnitudes across arms that differ in reward definition.
7. **Pre-Freeze Validation (`V3-P10`):**
   - `scripts/analyze_v3_confirmatory.py` must be implemented, verified on **synthetic datasets with known planted null/positive/negative effects** (confirming Type-I error and power sanity) and on dev data (`E-30`/val), and **SHA-256 hashed into `v3-protocol-freeze`** before any test unlock.

---

## 8. Stopping, Exclusions, Provenance & Amendment Rules

1. **Zero Early Stopping:** Confirmatory runs (`V3-P11`) always complete the full pre-registered sample size `N`; intermediate interim looks at `test_*` metrics are strictly prohibited.
2. **Zero Silent Exclusions:** Non-finite episodes, crashes, saturation wall hits, boundary cases, and negative/neutral results are retained in `raw_episodes.csv` and accounted for in primary LoC (`Z_i`), `RMST(80 s)` censoring, `H5` boundary analyses, or the §3.4 failure taxonomy.
3. **Clean-Tree & Provenance Discipline (`§6.2`, `W12`):** Every registry-producing training or evaluation command must verify a clean git working tree at launch **prior** to creating output directories (noting and fixing `sac.py`'s P1 metadata capture order in `V3-P8` so checkpoints record `git_dirty: false`). Every experiment emits `manifest.json` (experiment ID, registry ID, classification `DEV | VAL | CONFIRMATORY`, commit SHA, `git_dirty`, `spacecraft_config_hash`, config hashes, seeds, policy hashes, package versions, wall time).
4. **Mandatory Git Archival Rule (Researcher Mandate):** All trained policy checkpoints (`policy_weights.npz`, `policy_meta.json`, training curves, summaries) and all experiment datasets (`raw_episodes.csv`, `analysis/*`, `manifest.json`, falsification caches) are committed to git immediately upon experiment completion.
5. **Amendments Policy (`§6.3`):** Every change to this protocol — including filling `[PLACEHOLDER — P3/P4/P6/P8]` prior to freeze or invoking `test_reserve` — is appended chronologically to [`PROTOCOL_AMENDMENTS.md`](PROTOCOL_AMENDMENTS.md) with date, phase, exact reason, and SHA-256 before/after. Post-freeze changes are flagged as **Formal Protocol Deviations** in `FINAL_RESEARCH_REPORT_V3.md` and the paper/thesis.

---

## 9. Compute Budget & Hardware Execution Plan (`AGENT_MISSION.md` §15)

### 9.1 Hardware Baseline & Measured `E-30` Calibration

- **Host Hardware:** Windows 11, `24` CPU logical processors, `15.4 GiB` RAM (practical concurrent CPU pool capped at **`3–4` workers** with `OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `TORCH_NUM_THREADS=1` per `E-30` stability tests), plus **NVIDIA GeForce RTX 5060 Laptop GPU (`8151 MiB` VRAM, Driver `610.62`)** (CUDA acceleration permitted strictly from `V3-P8` onward without changing SAC algorithm semantics). Unattended overnight runs (`8–14 h` blocks) are approved by the researcher.
- **Observed `E-30` Throughput (CPU baseline):**
  - Training: `~62 steps/s` per worker (`475–491 s` for `30k` steps per policy; `~186` combined `steps/s` across `3` parallel workers).
  - Evaluation (`120 s` episodes, `record_trace=True`): `2,392.1 s` (`39.9 min`) for `1,620` episodes across `4` workers = **`~0.68 eps/s` total** (`~0.17 eps/s` per worker). With `T_ep = 160 s` and lightweight `summary` logging (`record_trace=False` for large sweeps), estimated baseline CPU eval throughput is `~1.0–1.8 eps/s` on `4` workers (higher after P8 optimization).

### 9.2 Itemized Compute Estimate Across `V3-P3` – `V3-P11`

| Phase | Workload Scope | Est. Wall Time (3–4 CPU Workers, Pre-Upgrade) | With Expected P8 Optimization / GPU |
|---|---|---|---|
| **P3–P5** | Oracle trajectory checks (`~300` samples), fault-space checks, `A8_aftc` & `A9_rl_rta` dev/val tuning (`12 × 60` eps) | `~1.5 – 2.5 h` | `~1.0 – 1.5 h` |
| **P6** | Bounded-influence numerical sweep (`~500` adversarial/paired dev eps) | `~0.3 – 0.5 h` | `~0.2 – 0.4 h` |
| **P7** | Dev-falsification on `v2`/`P5` arms (~5k eps × 3–4 key arms on `val/dev`) | `~3.0 – 5.0 h` | `~1.5 – 2.5 h` |
| **P8 (Screening & Pilot)** | Convergence pilot (`3–5` seeds up to `200k` steps) + HP parity search (`5` arms × `6` configs × `2` seeds = `60` policies) + `val` evals | **`~25 – 42 h`** at current `~186 steps/s` | **`~6 – 14 h`** target after P8 vectorized env / GPU batch update |
| **P8 (Final Training)** | `7` trained architectures/ablations (`A4, A6, A9, A10a, A10b, A10-lqr_backbone, A10-noise_trained`) × `8` seeds × `150k` steps (`56` policies; skipping/trimming non-selected `A10` if identical seed sweep unnecessary saves `8` policies) | **`~38 – 45 h`** at current speed | **`~8 – 15 h`** target (`1`–`2` overnight runs) |
| **P9** | Basilisk `2.12.2` RL/CCR subset (`~150` eps) + implementability sweeps (`~2k` fast eps) | `~1.5 – 2.5 h` | `~1.0 – 1.5 h` |
| **P11** | One-shot confirmatory: `(ID 500 + OOD 400 + stress 150) = 1,050` samples × (`4` single arms + `8` runtime ablations reusing `8` seeds + `5` trained arms × `8` seeds) ≈ **`55k – 65k` episodes** (heavily reduced via episode caching) + final test falsification (`~15k` eps) | `~12 – 18 h` on 4 workers | **`~6 – 10 h`** (one overnight run) |

### 9.3 Compute Gate Contract (**HITL Gate #3 Threshold = `~48 compute-hours`**)

Before executing full `V3-P8` HP tuning and `56`-policy training, P8 will profile and benchmark vectorized environment rollouts + RTX 5060 CUDA batch updates on a clean micro-benchmark (`without` changing SAC semantics), then compute a measured **Total P8 Compute Plan (`compute-hours` = wall hours × active worker/GPU factor or total wall campaign time)**.
- **If the measured P8 Compute Plan exceeds `~48 compute-hours`, agent execution MUST STOP at HITL Gate #3** for explicit researcher sign-off (e.g., authorize overnight multi-night budget vs reducing `n_train` from `8` to floor `5` or tuning configs from `6` to `4` via recorded decision).

---

## 10. Claims Discipline & Integrity Checklist (`AGENT_MISSION.md` §6, §14)

- **`C-12` (Formal Stability Proof) Restriction:** Allowed wording is strictly *"bounded-influence (practical-stability) property of the gated residual under stated assumptions A1–A6 (conditional)."* **Forbidden** without explicit researcher/advisor sign-off after `V3-P6`: *"guarantees stability"*, *"certified safe"*, *"proven globally stable"*, *"formally verified"*.
- **`C-15` (HIL / Embedded Real-Time) Remains `FORBIDDEN`:** Desktop-Python timing results may only be reported as *"desktop-Python host computational feasibility."*
- **Zero-Event Upper Bounds:** `"0 failures in N controllable samples"` is ALWAYS accompanied by the exact `95%` Clopper–Pearson upper bound and explicit sample definition (`unique fault samples` vs `pooled seed episodes`).
- **Magnitude Over P-Value Alone:** Statistical significance never justifies a "benefit" claim unless accompanied by exact degree/`RMST`/`LoC` magnitude relative to §4.3 margins.
- **No Unverified Citations (`§6.7`):** Every AFTC, RTA/CBF, residual-RL, and verification paper cited in `P5`–`P12` must have a verified bibliography + DOI in `docs/research/REFERENCES_V3.md` (anything unverified labelled `UNVERIFIED`).
- **Complete Reporting:** All negative/neutral strata, `H4` checks, false alarms, `M3` boundary misses, and deviations are published in `FINAL_RESEARCH_REPORT_V3.md` and paper/thesis tables.
