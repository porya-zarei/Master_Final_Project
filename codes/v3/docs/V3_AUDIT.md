# V3-P0 Codebase & Evidence Audit (`codes/v3/`)

**Date:** 2026-11-24  
**Auditor:** Neon (with Argon & Hydrogen V3-P0 audit streams)  
**Baseline Freeze:** Git tag `v2-final` at commit `2d3e191` (`master`); active development on branch `v3` (`adcs-rl 0.2.0`)  
**Authoritative Source:** Repository files under `codes/v2/` (immutable) and `codes/v3/` (standalone scaffold)

---

## 1. Repository Map & Lineage

| Artifact / Directory | Version / Status | Role & Provenance |
|---|---|---|
| [`codes/v1/`](file:///E:/Education/Master/Final_Project/codes/v1/) | Archived (`D-15`), immutable | Original `satellite_adcs` NumPy/SB3 prototype + Phase A–D.3 scripts (`E-01..E-24`) + abandoned `simulation/` `bsk_rl` draft. |
| [`codes/v2/`](file:///E:/Education/Master/Final_Project/codes/v2/) | Frozen at tag `v2-final` (`2d3e191`), immutable | `adcs-rl 0.1.0`; `E001`, `E002`, `E003` manifests & `analysis/*.csv`, `.venv_bsk` (`Basilisk 2.12.2`), `FINAL_RESEARCH_REPORT.md`, `PHASE_3_REPORT.md`, `SIL_HIL_READINESS.md`. |
| [`codes/v3/`](file:///E:/Education/Master/Final_Project/codes/v3/) | Active (`adcs-rl 0.2.0`, branch `v3`) | Standalone v3 platform copied cleanly from `codes/v2` (omitting `experiments/`, `results/`, `.venv_bsk/`), with `AGENT_MISSION.md` and `tests/regression/test_v2_parity_regression.py`. |
| [`docs/research/`](file:///E:/Education/Master/Final_Project/docs/research/) | Shared living governance | `MASTER_ROADMAP.md`, `PROGRESS_LOG.md`, `DECISIONS.md` (through `D-19`, plus proposed `D-20`), `EXPERIMENT_REGISTRY.md` (`E-01..E-29`), `CLAIMS_TABLE.md` (`C-01..C-23`), `OPEN_QUESTIONS.md` (`Q-01..Q-15`; next free ID is **`Q-16`**). |
| [`papers/pdfs/`](file:///E:/Education/Master/Final_Project/papers/pdfs/) | Committed on branch `v3` (`cbd89fd`) | 13 reference PDFs tracked cleanly on `v3` for later literature verification. |

### `codes/v3/` Standalone Layout (`80` files post-P0 scaffolding)
- **Root:** `AGENT_MISSION.md`, `CONTROL_ARCHITECTURE.md`, `RESEARCH_PROTOCOL.md`, `spacecraft_config.yaml` (byte-identical to `codes/v2`), `pyproject.toml` (`version = "0.2.0"`, `pythonpath = ["src"]`), `README.md`, `.gitignore`.
- **`configs/`:** `ccr_v2.yaml`, `controller_classical.yaml`, `sensors.yaml`, `igrf14coeffs.txt`.
- **`src/adcs/`:**
  - `interfaces/`: `types.py`, `protocols.py`
  - `utils/`: `config.py`, `logging.py`, `quaternion.py`, `seeding.py`
  - `dynamics/`: `orbit.py`, `magnetic_field.py`, `disturbances.py`
  - `actuators/`: `models.py`
  - `sensors/`: `suite.py`
  - `estimation/`: `mekf.py`, `capability.py`
  - `control/`: `reference/nadir.py`, `classical/{lqr.py,baselines.py}`, `allocation/allocator.py`, `supervisor/{symptoms.py,supervisor.py}`, `safety/gate.py`, `residual_rl/{policy.py,controller.py}`
  - `faults/`: `catalog.py`
  - `simulation/`: `fast/backend.py`, `basilisk/backend.py`, `comparison.py`
  - `training/`: `env.py`, `sac.py`
  - `evaluation/`: `runner.py`, `metrics.py`, `statistics.py`, `plots.py`, `profiling.py`
- **`tests/`:** `unit/test_phase1_foundation.py`, `physics/{test_phase2_physics.py,test_igrf14_and_config_generality.py,test_stage1_invariants.py}`, `controller/{test_phase4_classical.py,test_phase6_classical_baselines.py,test_gate_and_supervisor_c3_c4.py}`, `fault_injection/test_phase5_estimation_faults_capability.py`, `integration/{test_phase3_basilisk.py,test_phase7_8_rl_and_ccr.py}`, `regression/{test_phase9_10_eval_and_profiling.py,test_v2_parity_regression.py}`.
- **`scripts/`:** `run_phase9_10_experiments.py`, `live_3d_basilisk_demo.py`, `templates/live_3d_studio_template.html`.
- **`docs/`:** `SIL_HIL_READINESS.md`, `V3_AUDIT.md`, `agent_reports/V3_PHASE_0_REPORT.md`.

---

## 2. Environment, Compute Resources & Reproducibility Hashes

- **Host OS & Hardware:** Windows 11 (`Windows-11-10.0.26300-SP0`), `24` physical / `24` logical CPU cores, `15.4 GB` total RAM (**only `~2.0 GB` available RAM observed during P0**; consistent with Windows commit-limit crashes documented in `PROGRESS_LOG.md:98` and `codes/v1/README.md:87`). **Operational constraint for P1/P7/P8:** always pin `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1` and cap multiprocessing pool workers conservatively.
- **Primary Python Environment (`C:\Python314\python.exe`):** Python `3.14.6`, PyTorch `2.12.1` (**CUDA: False, CPU-only**), NumPy `2.5.0`, SciPy `1.18.1`, Pandas `3.0.3`, Gymnasium `1.4.0`, Optuna `5.0.0`, Matplotlib `3.11.2`, PyYAML `6.0.3`, pytest `9.2.0`, ruff `0.16.9`.
- **Missing Optional Tools:** `mypy` is **not installed** (`No module named mypy`); `cma` and `cvxpy` were not listed in `pip list` (only `scipy.optimize` / `optuna 5.0.0` are currently available in Python 3.14).
- **Basilisk Environment (`codes/v2/.venv_bsk/Scripts/python.exe`):** Python `3.11.15`, AVS Lab `Basilisk 2.12.2`. Verified `adcs` is **not** installed inside `.venv_bsk` (`find_spec('adcs') is None`), so invoking `..\v2\.venv_bsk\Scripts\python.exe` from `codes/v3/` with `pythonpath = ["src"]` cleanly imports `codes/v3/src/adcs` (`0.2.0`) read-only without touching `codes/v2`.
- **Canonical Hashes:**
  - `codes/v3/AGENT_MISSION.md` (verbatim from `AGENT_MISSION_V3_FINAL.md`) SHA-256: `8c4550274cbe311dcbd197a1b7e859bafc72ec83b49510063ef80a91f03d12c6`
  - `spacecraft_config.yaml` file SHA-256 (byte-identical `v2 == v3`): `712d3eb7739aa2492af434ddbf3a161ec298be3e9796be75d2f1981b9b72f496`
  - `SpacecraftConfig.raw_hash` (`sha256_canonical(raw_yaml)`): `00b08061283d84e03adf1b5e3a531eeea317d42f1f0156787f611460fd9ccc9f` (matches `E001`, `E002`, `E003` manifests).

---

## 3. Reconstructed v2 Architecture (From Source)

### 3.1 Reference Plant, Actuators & Disturbances
- **Bus (`spacecraft_config.yaml:16-107`):** `mass_kg = 100.0`, `dimensions_m = [1.0, 1.0, 1.0]`, uniform-cube `J = diag(16.6667, 16.6667, 16.6667)` kg·m², `500 km` circular LEO (`i = 51.6°`), `5 Hz` control (`dt = 0.2 s`), `100 Hz` RK4 (`step_s = 0.01 s`).
- **Actuators (`spacecraft_config.yaml:70-107`, `actuators/models.py:75-243`):**
  - **3 orthogonal RWs** (`axis_matrix_body = I_3`, `I_w = 0.0149 kg·m²`, `tau_lim = 0.15 N·m`, `h_lim = 6.0 N·m·s`, `omega_max = 5000 rpm`, `tau_c = 0.1 s` first-order lag). Motor target clips command to `±0.15 N·m`, applies `eff * cmd + bias`, zeroes locked wheels, clips again to `±0.15 N·m`, then integrates electrical lag `tau_elec`. Mechanical friction (`viscous * w + coulomb * tanh(w / 0.05)`) and stiction deadband (`|w| < 1e-3` and `|tau_elec| <= stiction_band`) are applied **post-clip** (`models.py:132-149`), followed by the momentum wall (`models.py:162-181`).
  - **3 orthogonal MTQs** (`±2.0 A·m²`, `tau_c = 0.1 s`, `tau_MTQ = (A_mtq @ m) x B_body`).
- **Geomagnetic Field & Disturbances (`fast/backend.py:70-86, 180-197`, `dynamics/disturbances.py:11-41`):** Degree-13 IAGA `IGRF-14` (`configs/igrf14coeffs.txt`), gravity-gradient torque (`3*mu/r^3 * (r_hat_B x J r_hat_B)`), and residual magnetic dipole (`m_res x B_body`, nominal `[0, 0, 0]`, overridden in `S7`). **Aerodynamic and SRP physics are unimplemented and disabled in config.**

### 3.2 Sensors, MEKF (B1) & Online Capability / AMS (B3)
- **Sensors (`sensors/suite.py:15-189`):** Gyro ARW `2e-4 rad/s`, turn-on bias std `5e-4 rad/s`, bias RW `1e-5 rad/s/sqrt(s)`; ST noise `5e-4 rad`; magnetometer noise `3e-7 T`; RW tachometer noise `0.05 rad/s` at `5 Hz`.
- **MEKF (`estimation/mekf.py:29-330`):** 6-state `[delta_theta(3), delta_b_g(3)]`, exponential attitude propagation, second-order `Phi = I + F*dt + 0.5*F^2*dt^2`, discrete `Q_d` scaled with `dt` (`lines 215-222`), Chi² gate `maha2 <= 25.0`, kinematic consistency re-acquisition after `>= 3` consistent frames following `> 2.0 s` outage (`lines 258-286`), Joseph covariance update (`lines 296-298`). **`mekf.py` does NOT call IGRF-14** (`mag_valid` only populates `sensor_status["magnetometer"]`). Observability confidence `gamma_obs = clip(f_cov * f_age * f_innov * f_sens, 0, 1)` with `f_sens = 1.0` (gyro+ST), `0.65` (gyro only), `0.35` (ST only) (`lines 97-131`).
- **Online Capability (`estimation/capability.py:317-579`):** Per-wheel 2-parameter RLS/KF `theta_i = [g_i, b_i]` comparing ZOH first-order lagged motor command `u_avg` against tachometer difference `tau_meas = -I_w * (w_k - w_{k-1})/dt` (skipped when pinned on momentum wall, `lines 425-427`). Applies directional forgetting (`forgetting_factor = 0.96`) ONLY to `P[0,0]` when excited (`|u_eff| >= 0.05 * tau_lim`), abrupt fault covariance boost (`|resid| > 0.16 * tau_lim`), and 3-step dead-wheel disambiguation (`lines 466-483`). Conservative lower bound `g_min = clip(g_hat - 2*g_std, 0, 1)`; unexcited wheels (`> 10 s`, flagged `unverified_unexcited`) have `conf_i` capped at `0.85` (`lines 519-520`). Directional margins `m_dir_xyz[ax] = min(h_cons(+e_ax), h_cons(-e_ax)) / h_nom(e_ax)` (`lines 132-143`); `effective_rank = sum(svd(A_rw * g_min) > 0.05)` (`lines 146-151`).

### 3.3 Classical Backbones (`A0–A3`) & Allocator (B9)
- **Auto-scaled CARE-LQR (`control/classical/lqr.py:46-103, 197-268`):** `ClassicalLQRConfig.from_spacecraft` targets `wn = clip(1.82 * sqrt(tau_lim / j_mean), 0.05, 0.8)` (`~0.1727 rad/s`), `zeta = 1.05`, `max_slew_rate = 0.08064 rad/s`, `max_torque_request = 3 * tau_lim = 0.45 N·m`; includes gyroscopic feedforward `w_est x (J w_est + A_rw h_w)` and `ki_attitude = 0.0`.
- **Arm progression (`lqr.py`, `baselines.py:40-405`):**
  - `A0_classical_lqr`: LQR + nominal `AllocationConfig(capability_aware=False, mtq_unload_gain=0.002)`.
  - `A1_classical_oracle_alloc`: LQR + `cap_alloc` (`capability_aware=True, compensate_bias=True, mtq_unload_gain=0.004`) using `OracleCapabilityEstimator`.
  - `A2_classical_dob_eso`: LQR - `d_hat` from 3-axis nonlinear ESO (`omega_o = 0.75 rad/s`, `leak = 0.02 rad/s`, `disturbance_limit = 0.12 N·m`, frozen when `gamma_obs < 0.35`, `baselines.py:50-123`) + nominal allocator.
  - `A3_strong_classical`: LQR+ESO + `cap_alloc` (`use_conservative_effectiveness=False`) + observability gain schedule (`kp_scale = clip(0.45 + 0.55*gamma_obs, 0.45, 1.0)`, `kd_scale = clip(0.85 + 0.15*gamma_obs, 0.85, 1.0)`) + 5-step latched underactuated dead-axis magnetic braking (`lqr.py:106-154`).
- **Allocator (`control/allocation/allocator.py:104-394`):** Projected Gauss-Seidel box LSQ (`<= 30` iters) for RWs + MTQ deficit assist + momentum unloading (`mtq_unload_gain=0.004`), switching to decoupled 2-RW + 3-MTQ mode when `svd(A_rw * eff)[2] < 0.08`.

### 3.4 Residual Policy (B6), Deterministic Gate (B7) & Supervisor (B2/B4/B8)
- **30-dim Observation (`control/residual_rl/policy.py:38-119`):** `[rotvec/0.5(3), rate_err/0.05(3), tau_base/tau_lim(3), prev_rl_gated/action_scale(3), h_body/((sum|A_rw|)*h_lim)(3), mag_body/5e-5(3), margins(3), body_g_hat(3), gamma_obs(1), cap_conf(1), resid_ema(3), att_std_rms/0.02(1)]`.
- **Action & Scaling (`policy.py:141-166`, `controller.py:90-109, 286-318`):** `30 -> 64 (ReLU) -> 64 (ReLU) -> 3 (tanh)` MLP (`6,339` params), scaled by `action_scale_nm = 0.4 * tau_lim = 0.06 N·m`. Inside `gate.evaluate` (`gate.py:267-274`), `raw` is L2-clamped to `max_residual_torque_nm = 0.06 N·m` (= **40.0% of single-wheel `0.15 N·m` authority**), multiplied by `rho * alpha * g_vec`, clamped again to `0.06 N·m`, added to `tau_base`, norm-clipped to `0.45 N·m`, and passed to `cap_alloc`.
- **Gate (`control/safety/gate.py:35-292`):**
  - **Need `rho`:** `att_excess = max(0, |e| - 0.0035)`, `rate_excess = max(0, ||w_e|| - 0.0012)`, `resid_excess = max(0, max_resid - 0.045)`; `score = att/0.08 + rate/0.015 + resid/0.35`; `rho = clip((score - 0.06)/0.94, 0, 1)`.
  - **Trust `alpha`:** `alpha_target = t_mode * min(gamma_obs, t_cov) * cap_conf * t_ood` (`0` if invalid/stale), asymmetrically slew-limited (instant drop to `0` on `<= 0` or `M3`; down `2.5 /s`; up `0.35 /s` only when valid & fresh).
  - **Directional `G`:** diagonal `clip(directional_margin_xyz, 0, 1)^1.0`; `geom_G` (`use_geometry_projection=True`) evaluates `h_cons(v_hat)/h_nom(v_hat)` along `tau_rl_raw` and broadcasts as scalar `np.full(3, g_scalar)`.
- **Supervisor (`control/supervisor/{symptoms,supervisor}.py`):** 12-dim symptom vector `s`; modes `M0(1.0), M1(0.6), M2(0.85), M3(0.0), M4(0.5)`. Immediate `M3` on hard-unsafe (`gamma_obs < 0.25`, `age > 15 s`, invalid/stale, `rank == 0`, bad policy); latched `M3` on `authority_infeasible` (`deficit > 0.35` or `(rank < 3 and deficit > 0.175)` for `12` steps, clearing only when `_infeasible_count == 0`) or `10` steps of contradictory evidence (`resid > 0.45 and cap_conf < 0.25`). Re-entry `M3 -> M4` after `10` steps with `gamma_obs >= 0.65`.

### 3.5 Training (`env.py`, `sac.py`) & Evaluation (`runner.py`, `metrics.py`, `statistics.py`, `catalog.py`)
- **Training (`training/env.py:100-178, 350-364`, `sac.py:172-325`):** `80 s` episodes across 6 random regimes (`20%` S0, `25%` S1 `eff in [0.45,0.80]`, `23%` S4 bias/friction/stiction, `14%` S7 inertia/dipole/lag, `10%` S6 ST dropout, `8%` S3 high initial momentum + mild disturbance); initial offset `5–30°`, rate `0.002–0.025 rad/s`. Reward sums `-2.5*log1p(att/0.03) - 4.0*rate - 0.0216*||rl_raw_n||^2 - 0.15*sat - 0.12*||rl_diff_n|| - 0.05*||da||^2` (`-25` on tumble termination). Custom PyTorch SAC (`buffer=50k`, `batch=128`, `lr=3e-4` with cosine actor decay, `gamma=0.99`, `tau=0.005`, auto entropy target `-3`).
- **Evaluation (`evaluation/{runner,metrics,statistics}.py`, `faults/catalog.py`):** `EpisodeRunner` executes paired seeds via `EpisodeSeedBundle` on 17 `S0..S8` scenarios (`2` train, `6` val, `9` test; `duration_s = 120.0`). `SuccessCriteria`: `2.0°`, `0.015 rad/s` sustained `5.0 s`, `80.0 s` recovery deadline, steady window `t >= 40.0 s`, LoC if unrecovered or `steady_rms > 8.0°` or (`fault_onset < 40 s` and `post_recovery_peak > 25.0°`). `statistics.py` averages across `train_seed` per `(scenario_id, seed)`, runs 5,000-sample 1-stage bootstrap CIs, two-sided `wilcoxon` on `|diff| > 1e-12`, and step-down Holm–Bonferroni per call.

---

## 4. Discrepancies Resolved & Documentation Errors Found

| # | Discrepancy / Claim Checked | Source-Code Truth (with File/Line Evidence) | Impact on v3 / `D-20` |
|---|---|---|---|
| **1** | **Wheel-count mismatch (§2 #1):** `README.md:13`, `PROJECT_BRIEF.md:2`, `DECISIONS.md:23` (`D-15`), `MASTER_ROADMAP.md:16`, `PROGRESS_LOG.md:12` state *"4-wheel pyramid RW"*. *(Note: `codes/v2/README.md` does NOT mention 4-wheel pyramid.)* | `spacecraft_config.yaml:70-73` specifies **`count: 3`**, **`configuration: orthogonal`**, `axis_matrix_body = I_3`. `E001/E002/E003` manifests record `spacecraft_config_hash = 00b08061...`, confirming all confirmatory runs used **3 orthogonal RWs**. 4-wheel pyramid was only tested in `tests/physics/test_igrf14_and_config_generality.py:196-219`. | **Resolved (User A2):** Primary v3 plant remains 3 orthogonal RWs (preserving §6.8 bit-exact parity); fix `D-15` & outer docs erratum. Note: with 3 orthogonal wheels, 1 lock makes RW set rank-deficient (`rank < 3`). |
| **2** | **What "clean-trained" actually was (§2 #2, W14):** `FINAL_RESEARCH_REPORT.md:263` & `CLAIMS_TABLE.md:38` (`C-22`) attribute `Abl_A7_clean_trained` gains to *"clean-state critic targets"* or *"a cleaner/lighter regime distribution"*. | `training/env.py:186-215` + `sac.py:218-260`: `clean_state_training=True` substitutes noiseless `truth` into BOTH `meas` and `est_out`, so **BOTH actor and critic** see noiseless truth (and sensor dropouts are bypassed). Worse, `run_phase9_10_experiments.py:132-145` sets `GateConfig(enable_rho=False, enable_alpha=False, enable_directional_g=False, use_supervisor=False)` during training, while `Abl_A7_clean_trained` (`line 292-294`) deploys with `GateConfig()` **all True**. | **Resolved:** E003 `Abl_A7_clean_trained` confounded actor+critic clean state with ungated training. In v3 (`§8`), `A10a_clean_obs` and `A10b_asym_critic` are cleanly separated (`training/asymmetric.py`) with identical gate-in-loop rules. |
| **3** | **`C-16` & `MASTER_ROADMAP.md:16` FALSE:** Claim `codes/v2` actively integrates *aerodynamic drag and solar radiation pressure (SRP)*. | `spacecraft_config.yaml:127-132` sets `aerodynamic.enabled: false (model: TBD)` & `solar_radiation_pressure.enabled: false (model: TBD)`. `utils/config.py:392-393` parses the booleans, **but** `dynamics/disturbances.py:1-41` implements ONLY gravity gradient & residual dipole, and `fast/backend.py:70-75, 180-197` + `basilisk/backend.py:360-373` never read aero/SRP flags (silent no-ops). | **Include in `D-20`:** Downgrade/correct `C-16` to gravity gradient + residual dipole (plus degree-13 IGRF-14) ONLY; forbid aero/SRP claims unless implemented. |
| **4** | **`C-21` OVERSTATED:** `CLAIMS_TABLE.md:37` claims Basilisk 2.12.2 cross-validated degree-13 IGRF-14 and `A7_ccr_v2_full`. | `tests/integration/test_phase3_basilisk.py:153-297` ONLY ran `StrongClassicalController` (`A3`) with centered dipole (`auto_load_igrf14=False`) and `tau_c = 0.0` (`R2, R3, R5, R7`). Neither `A7_ccr_v2_full` nor degree-13 IGRF-14 ran in Basilisk (`basilisk/backend.py:405-412` uses `MagneticFieldCenteredDipole`). | **Include in `D-20`:** Narrow `C-21` to `PARTIAL` / accurate scope (`fast_rk4` vs Basilisk 2.12.2 plant + `A3` under centered dipole & `tau_c=0`); RL/CCR Basilisk transfer deferred to V3-P9. |
| **5** | **E003 policy checkpoints & `raw_episodes.csv` absent from disk:** | `codes/v2/experiments/E00{1,2,3}_*/` on disk contain ONLY `manifest.json` and `analysis/*.csv`; neither `checkpoints/` (`policy_weights.npz`) nor `metrics/raw_episodes.csv` exist anywhere in the repo. | **Action needed at HITL #0:** Check if user has backups of E003 checkpoints; otherwise V3-P1 (`E-30`) must first retrain dev-seed v2-config policies before comparing `A7` vs `A7Z`/`A7R`. |
| **6** | **Dead/drifted YAML configs:** §2 implies `configs/ccr_v2.yaml` governs runtime parameters. | `configs/{ccr_v2,controller_classical,sensors}.yaml` are never imported anywhere in `src/`, `tests/`, or `scripts/`. `ccr_v2.yaml` omits `rho_resid_noise_floor`, `rho_att_deadzone_rad`, `rho_rate_deadzone_rad_s`, `infeasible_deficit_thresh`, `persist_infeasible_steps`, and disagrees with `sac.py`/`run_phase9_10_experiments.py` on `total_steps`/`warmup_steps`. | In v3 P2/P5, wire validated YAML configs directly into `run_v3_*.py` so configs truly govern experiments. |
| **7** | **Minor §2–§3 inaccuracies:** | (a) §2 cites `mekf.py (MEKF, IGRF-14 deg-13)` — IGRF-14 is in `dynamics/magnetic_field.py`, not `mekf.py`. (b) §2 says latest open question is `Q-14` — `Q-15` already exists (`OPEN_QUESTIONS.md:22`), so next free ID is **`Q-16`**. (c) §2 says `M3` latches — `M3` exits to `M4` after 10 steps of `gamma_obs >= 0.65` on sensor recovery (`supervisor.py:208-216`). (d) §3 W5 cites `summary_test_by_category.csv`, whereas `no_G` (`+0.0007°`) and `no_supervisor` (`+0.0048°`) diffs live in `paired_test_controllable_ablations_vs_A7.csv:10-11`. | Corrected in v3 docs and P0 audit. |

---

## 5. Verification of v2 Weaknesses (`W1–W16` in `AGENT_MISSION.md` §3)

| ID | Weakness | Verified File / Line / Data Evidence |
|---|---|---|
| **W1** | Test-set reuse / leakage | `E001/manifest.json:27,44-60` & `E002/manifest.json:20-23` both evaluated `eval_seeds = [100..105]` on all 9 `*_test` scenarios; `E003/manifest.json:58-70` reused `[100..109]` (`54/90` = 60% overlap) after `E001/E002`-driven code changes (`A7_ccr_v2_eso`, RLS fix, `S0` variance fix). |
| **W2** | No zero-residual control | `ZeroResidualPolicy` exists (`policy.py:122-127`) and `CCRController` accepts `policy=None`, yet `run_phase9_10_experiments.py:488-504` omits `A7Z`. |
| **W3** | Trajectory-dependent infeasibility | `runner.py:183-191` evaluates `oracle_cap` on episode's own `wheel_momentum_nms`/`b_field_body_t`; `metrics.py:106-108` uses `min_oracle_rank < 3` or `>= max(50, 0.40*n)` zero-margin steps; `run_phase9_10_experiments.py:547-564` relabels from `A1`/`A3` trajectories (`S2`, `S3` only). |
| **W3b** | 100% infeas. response tautological | `metrics.py:115-118` checks `rl_torque_norm_nm[infeas_mask] < 1e-6`, which `gate.py:225-238` guarantees by forcing `tau_rl_gated = 0` on `M3`. Latency & controllable false-alarm rate unmeasured (and see false-alarm bug in §7!). |
| **W4** | "0.00% LoC" lacks CI; clustered | `failure_breakdown_heldout.csv:9-11`: `0 / 210` (`3` policies × `7` scenarios × `10` seeds) with no Clopper–Pearson CI upper bound (3 policies are not 210 independent fault draws). |
| **W5** | Significance ≠ practical relevance | `paired_test_controllable_ablations_vs_A7.csv:10-11`: `Abl_A7_no_G` `mean_diff = +0.000694°` (`p_Holm = 0.00939`); `Abl_A7_no_supervisor` `median_diff = +0.004806°` (`p_Holm = 0.01312`). `summary_test_by_category.csv:125,130`: `A3` `S8` mean `0.4037°` (`std=0.6526°`) vs median `0.1661°` (outlier-driven `3.29×` mean ratio vs `1.41×` median ratio). |
| **W6** | Statistical unit & Holm families | `statistics.py:120-134, 154-166`: 1-stage percentile bootstrap over `n_pairs = 70` (ignores `n_train = 3` seed variance); `apply_holm_bonferroni` applied ad-hoc per CSV table (`run_phase9_10_experiments.py:334-367`). |
| **W7** | Under-trained RL / HP parity | `E003/manifest.json:50`: `30,000` steps; no convergence curves or equal HP tuning budget across arms. |
| **W8** | Best arm post-hoc | `Abl_A7_clean_trained` (`C-22`) is worse on mean RMS than `A3` (`0.2780°` vs `0.2315°`, `paired_test_controllable_vs_A3.csv:15` `mean_diff = +0.0465°`, `CI [-0.0619°, +0.1628°]`). |
| **W9** | No external literature baselines | `eval_arms` has only in-house `A0..A3`; no published adaptive FTC (`A8`) or RL+RTA/CBF (`A9`). |
| **W10** | No Basilisk RL/CCR runs | `test_phase3_basilisk.py:142,242,297` runs `A3` only; no implementability/delay/quantisation sweeps. |
| **W11** | 15-arm table sprawl | `eval_arms` mixes 4 classical, 4 RL, 6 ablations, plus `A7_ccr_v2_eso` into one 15-row matrix. |
| **W12** | Reproducibility hygiene | `E001/manifest.json:67` & `E003/manifest.json:107` record `"git_dirty": true`. |
| **W13** | RL value unestablished | `summary_heldout_controllable.csv:9-10`: `mean_rl_torque_nm = 0.00259–0.00268 N·m` (`< 2%` of `0.15 N·m`); `no_rho`, `no_alpha`, `A6`, `A4` all degrade when RL gets more authority; `A7_ccr_v2_eso` vs `A3` `p_Holm = 0.6591` (`30%` win rate). |
| **W14** | "Clean-trained" ambiguous | Resolved in §4 #2 (both actor & critic clean + gate disabled during training). |
| **W15** | Sparse 9-scenario test catalog | `catalog.py:136-343`: fixed 9 `test` scenarios; `S5` and `S8` have zero `train`/`val` examples. |
| **W16** | No worst-case theory | `0.06 N·m` clamp = `40%` of RW limit; no bounded-influence/ISS analysis when `M3` is inactive. |

---

## 6. Verified v2 Results, Determinism Reproduction & Test Status

### 6.1 Baseline v2 Suite Verification (`codes/v2/`, immutable)
- `python -m ruff check --no-cache src tests scripts`: **All checks passed!**
- `python -m pytest -q -p no:cacheprovider` (Python `3.14.6`): **`47 passed, 2 skipped`** (`test_phase3_basilisk.py` live tests skipped without Basilisk) in `339.10 s` (`0:05:39`).
- `.\.venv_bsk\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/integration/test_phase3_basilisk.py` (Python `3.11.15`, `Basilisk 2.12.2`): **`5 passed`** in `52.97 s`.

### 6.2 Bit-Exact E003 & v2-vs-v3 Determinism Reproduction
1. **E003 Stored-Aggregate Reproduction (`codes/v2`, `A3_strong_classical`, 30 episodes = `S0_nominal_test`, `S4_rw_bias_stiction_test`, `S8_combined_rw_sensor_test` × seeds `100..109` vs `E003/analysis/summary_test_by_category.csv`):**
   - `S0_nominal_test`: stored mean `0.1414804738828349` vs reproduced `0.1414804738828349` (`diff = 2.776e-17`); median `diff = 2.776e-17`; effort `diff = 2.220e-16`; `0` LoC.
   - `S4_rw_bias_stiction_test`: stored mean `0.4903597308818782`, median `0.4851745196070226` — **`diff = 0.000e+00`** on mean, median, effort; `0` LoC.
   - `S8_combined_rw_sensor_test`: stored mean `0.4036881825081356` vs reproduced `0.4036881825081357` (`diff = 5.551e-17`); median `0.1660920664049378` (`diff = 0.000e+00`); effort `diff = 0.000e+00`; `0` LoC.
2. **Cross-Version `codes/v2` (`0.1.0`) vs `codes/v3` (`0.2.0`) Episode Parity (6 deterministic episodes @ `seed=100`):**
   - Cases: `A3_S0`, `A3_S4`, `A3_S8`, `A7Z_lqr` (`use_eso_backbone=False`, `ZeroResidualPolicy`) on `S0` & `S8`, `A7C_eso` (`use_eso_backbone=True`, `[0.5, -0.3, 0.2]`) on `S4`.
   - Observed max numeric discrepancy across all 6 episodes × all deterministic `EpisodeMetrics` fields: **`0.000e+00`** (with exact boolean/string/integer equality). Golden values frozen in [`tests/regression/test_v2_parity_regression.py`](file:///E:/Education/Master/Final_Project/codes/v3/tests/regression/test_v2_parity_regression.py).

### 6.3 Standalone `codes/v3` Verification Status (`adcs-rl 0.2.0`)
- `python -m ruff check --no-cache src tests scripts`: **All checks passed!**
- `python -m pytest -v -p no:cacheprovider` (Python `3.14.6`): **`54 passed, 2 skipped`** (`250.57 s`; `47` baseline tests + `7` standalone §6.8 parity/hash tests in `test_v2_parity_regression.py`; live Basilisk skipped in Py3.14).
- `..\v2\.venv_bsk\Scripts\python.exe` import check: `BSK_ADCS: E:\Education\Master\Final_Project\codes\v3\src\adcs\__init__.py 0.2.0` (confirms `.venv_bsk` runs `codes/v3/src/adcs` cleanly).
- `..\v2\.venv_bsk\Scripts\python.exe -m pytest -v -p no:cacheprovider tests/integration/test_phase3_basilisk.py` (Python `3.11.15`, `Basilisk 2.12.2`): **`5 passed`** in `49.86 s`.
- `python -m mypy --version`: `No module named mypy` (not installed in system Python 3.14.6; documented in `V3_PHASE_0_REPORT.md`).

---

## 7. Technical Debt, Confirmed Bugs & Edge Cases

1. **[CRITICAL — EMPIRICALLY CONFIRMED IN P0] False-Positive `infeasibility_detected=True` on Healthy `S0` and Controllable `S8`:**
   - In `supervisor.py:142-151`, `authority_deficit_norm > 0.35` for `persist_infeasible_steps = 12` (`2.4 s`) latches `_infeasible_latched = True` (`authority_infeasible = True`), clearing ONLY when `_infeasible_count == 0`. During large nominal slews (`35°` in `S0_nominal_test`), `tau_base` hits `_max_tau_req = 0.45 N·m` while physical RWs saturate at `0.15 N·m`, producing `deficit = (0.45 - 0.15)/0.15 = 2.0 > 0.35` and latching `M3`!
   - **Observed in `task-211`:** `A7Z_lqr_S0` (`S0_nominal_test`, `seed=100`, `physically_infeasible=False`) and `A7Z_lqr_S8` (`S8_combined_rw_sensor_test`, `seed=100`, `physically_infeasible=False`) BOTH returned **`infeasibility_detected = True`** (`gate_reject_count = 416` and `428`)! Hidden in E003 because `statistics.py:228-239` computes `infeasibility_detected_pct` only over `infeas_df` and `run_phase9_10_experiments.py:560` masks `correct_infeasibility_response` by `physically_infeasible`. **Must be fixed/calibrated before H5 in P3/P5!**
2. **Dead-wheel `bias_body` leak in decoupled 2-RW + 3-MTQ mode (`allocator.py:284, 293`):** `allocator.py:254-255` avoids subtracting `bias_body` from MTQ `dead_axis`, yet `rw_target` and `tau_rw_alloc` use unprojected `bias_body`, leaking phantom bias onto `dead_axis` and corrupting `tau_allocated_nm` / `infeasible_residual_nm`.
3. **MEKF `_innov_ema` dropout freeze (`mekf.py:308-310`):** `self._innov_ema = max(self._innov_ema, 0.0)` is a no-op; pre-dropout glitches remain un-decayed through ST outages.
4. **All-or-nothing tachometer guard in `FaultSymptomExtractor` (`symptoms.py:71, 105`):** `all(rw_speed_valid)` freezes `_resid_ema` across all 3 axes if a single wheel tachometer drops out.
5. **5 Hz tachometer differentiation noise floor (`capability.py:429`):** Finite difference `I_w * 0.05 / 0.2 = 0.00373 N·m` (std `~0.0053 N·m`) limits low-excitation identifiability and risks tripping `abrupt_thresh` (`0.16 * tau_lim`) on tach noise spikes.
6. **Non-conservative allocator effectiveness (`controller.py:66`, `baselines.py:261`):** `use_conservative_effectiveness = False` across `A1`, `A3`, `CCRController` trusts point `g_hat` even under high uncertainty.
7. **Pre-fault false `recovered=True` (`metrics.py:176-183`):** Searches for a `5 s` in-envelope window immediately from `fault_onset_s` (`t = 25 s` in `S2` when the bus is already settled), marking ~30% of `S2` runs `recovered=True` (`0 s`) despite `104°` LoC; `statistics.py:72` also suffers survivorship bias by dropping `recovered=False` rows instead of censoring at `recovery_deadline_s`.
8. **Fixed steady-state window (`metrics.py:158`):** `eval_window_start_s = 40.0` overlaps active ST dropouts (`S6: 25..60 s`, `S8: 35..55 s`).
9. **RK4 momentum-wall substep asymmetry (`fast/backend.py:375-414`):** `_h_w` is clipped only after the RK4 step, while intermediate RK4 stages pass unclipped `h` to `apply_momentum_wall`.
10. **Basilisk truth torque & fault gaps (`basilisk/backend.py:220-237, 390, 509-513`):** Lacks `set_fault_state`, RW lock/stuck/friction/lag/delay, MTQ faults, and degree-13 IGRF-14; computes `rw_tau_achieved_nm` analytically rather than from Basilisk's effector state.
11. **`geom_G` isotropic broadcast (`gate.py:169-175`):** Collapses directional projection to `np.full(3, g_scalar)` (and falls back to per-axis margins if `||tau_rl_raw|| <= 1e-9`).
12. **Dead YAML configs (`configs/*.yaml`) & silent aero/SRP no-ops (`config.py:392-393` vs `fast/backend.py:70-75`):** Discussed in §4 #3 & #6.

---

## 8. Component Reuse Classification & Updated Risk Register

| Component | Classification | v3 Action |
|---|---|---|
| `ClassicalLQRController`, `StrongClassicalController` | **Reusable as-is** | Keep `A3` frozen for §6.8 backward compatibility. |
| `FastSimulatorBackend`, `Orbit`, `MagneticField`, `SensorSuite` | **Reusable as-is** | Keep default physics bit-identical; optionally fail fast if unimplemented aero/SRP flags set `True`. |
| `ActuatorAllocator`, `MEKF`, `OnlineCapabilityEstimator`, `ControlValiditySupervisor`, `FaultSymptomExtractor`, `DeterministicAuthorityGate`, `CCRController` | **Needs versioned change (behind v3 flags)** | Fix `S0` false-alarm `authority_infeasible` latch, `dead_axis` `bias_body` leak, `MEKF` dropout decay, `symptoms` per-wheel tach validity, support P6 `max_residual_torque_nm` budget, `A7Z`, `A7R`, `A9_rl_rta`, and YAML-driven config hashing. |
| `ADCSResidualEnv`, `sac.py`, `EpisodeRunner`, `metrics.py`, `statistics.py`, `BasiliskBackend` | **Needs versioned change** | Vectorise/speed up RL training (P8), add `asymmetric.py`, fix `recovered`/censoring & separate P3 oracle labels in `metrics.py`, add `BasiliskBackend` RL runner & fault adapters (P9). |
| **Missing for v3** | **Missing** | `evaluation/feasibility.py` (P3), `faults/space.py` + test-lock (P4), `control/classical/aftc.py` (`A8`, P5), `control/safety/rta.py` (`A9`, P5), `THEORY_BOUNDED_INFLUENCE.md` + verifier (P6), `evaluation/falsification/` (P7), `RESEARCH_PROTOCOL_V3.md` + `analyze_v3_confirmatory.py` (P2/P10). |

**Key P0-Identified Risks:** (1) Missing E003 policy checkpoints require P1 dev training unless backups exist; (2) 2 GB free RAM / Windows commit limit requires `OMP_NUM_THREADS=1` & low worker counts; (3) `S0` false-positive `M3` latch (`supervisor.py:142`) threatens H5 false-alarm endpoint unless addressed cleanly in P5/P3.

---

## 9. Proposed `D-20` Reclassification Package (HITL Gate #0)

All numbers from `E003_ccr_v2_confirmatory` are **reproducible and retained verbatim** (`§6.2`), **except** their evidentiary status must be reclassified per `AGENT_MISSION.md` §9 (P0) and the factual inaccuracies uncovered in §4:

| Target ID | Current Status | Proposed `D-20` Status & Exact Caveat / Correction |
|---|---|---|
| **`E-29` (`E003`)** | `VALID (D-17, D-18 caveats)` | **`PARTIAL` (Design-informing exploratory benchmark; NOT confirmatory):** `54/90` (`60%`) test `(scenario, seed)` pairs (`100..105`) reused from `E001`/`E002` after post-pilot fixes; `git_dirty: true`; `n_train = 3 < 5`; raw checkpoints & `raw_episodes.csv` absent from repo. |
| **`C-09`** | `REFUTED universal / PARTIAL regime` | **`PARTIAL`:** Retain exact numerical contrast (`E-29` design-informing); add test-reuse leakage (`54/90`), `n_train = 3`, and `Abl_A7_clean_trained` gate-off-during-training confound. |
| **`C-13`** | `SUPPORTED on S0–S8` | **`PARTIAL`:** Downgrade to `PARTIAL` (`E-29` tested 9 hand-picked `S0..S8` scenarios reused from `E001/E002`, `S5`/`S8` absent from train/val, `n_train = 3`, clean-trained confound). |
| **`C-16`** | `SUPPORTED` (claims GG + aero + SRP + dipole) | **`PARTIAL` (Scope narrowed — ERRATUM):** Code actively models ONLY gravity gradient, residual dipole (`S7`), and degree-13 IGRF-14; **aerodynamic drag and SRP are unimplemented no-ops (`enabled: false`)** — update claim text immediately upon approval. |
| **`C-19`** | `SUPPORTED (D-17 caveat)` | **`PARTIAL`:** Downgrade from `SUPPORTED` to `PARTIAL` due to `E001/E002` test-pair overlap (`54/90`), `n_train = 3`, `git_dirty: true`, and sub-2° practical margin caveat on `no_G`/`no_supervisor`. |
| **`C-20`** | `SUPPORTED` (`100%` M3 response) | **`PARTIAL`:** Downgrade to `PARTIAL` — `S2`/`S3` labels depend on trajectory-coupled heuristic (`W3`), response is tautological once `M3` latches (`W3b`), and `task-211` proved `authority_infeasible` also false-alarms on healthy `S0`/`S8` (`infeasibility_detected=True` on `physically_infeasible=False`). |
| **`C-21`** | `SUPPORTED` (claims IGRF-14 + `A7_ccr_v2_full` in Basilisk) | **`PARTIAL` (Scope narrowed — ERRATUM):** Basilisk 2.12.2 (`E-27`) validated `fast_rk4` plant & **`A3_strong_classical` ONLY**, under **centered dipole** (`auto_load_igrf14=False`) and `tau_c=0.0`; neither `A7_ccr_v2_full` nor degree-13 IGRF-14 ran in Basilisk (`W10`). |
| **`C-22`** | `PARTIAL / SUPPORTED discovery` | **`PARTIAL`:** Post-hoc promotion from ablation list (`W8`); `n_train = 3`; mean RMS (`0.2780°`) worse than `A3` (`0.2315°`); training disabled both sensor noise and the entire gate+supervisor (`W14`); `E001/E002` test reuse. |
| **Doc Errata (`D-15`, `README`, `MASTER_ROADMAP`, `PROJECT_BRIEF`)** | Claims "4-wheel pyramid RW" | Correct `D-15` and root docs to **3 orthogonal RWs (`spacecraft_config.yaml:71-73`)** and remove false aero/SRP active claims upon HITL #0 approval. |
