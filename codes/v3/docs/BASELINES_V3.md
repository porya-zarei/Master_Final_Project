# BASELINES_V3.md — V3 Controller Arms, Published Baselines (`A8`, `A9`), Physics `M3` & Fairness Checklist

**Phase:** `V3-P5` (`E-33`)  
**Scope:** Documents all `17` pre-registered protocol arms implemented in [`arms.py`](../src/adcs/control/arms.py), mathematical formulations and explicit deviations for [`A8_aftc`](../src/adcs/control/classical/aftc.py) and [`A9_rl_rta`](../src/adcs/control/safety/rta.py), the v3 physics-grounded `M3` infeasibility detector ([`symptoms.py`](../src/adcs/control/supervisor/symptoms.py), [`supervisor.py`](../src/adcs/control/supervisor/supervisor.py)), the `E-33` dev/`val` tuning & benchmark tables, and the signed **Fairness & Equal-Budget Checklist**.  
*(All evaluations in `E-33` used strictly dev `S0..S8` seeds `200..209` and `val` `FaultSpace` seeds `5000..5779`; zero `test_ID`, `test_OOD`, `stress`, `test_reserve`, or quarantined `100..109` seeds were accessed.)*

---

## 1. Unified Arm Factory (`src/adcs/control/arms.py`)

`V3_ARM_SPECS` and `build_v3_arm(...)` provide one common instantiation path for all `17` entries of [`RESEARCH_PROTOCOL_V3.md`](../RESEARCH_PROTOCOL_V3.md) §5 (`7` main comparison arms, `1` random-residual safety bound arm, `5` single-factor runtime ablations, `2` structural training ablations, and `2` screening `A10` candidates). Every deployable arm receives:
- Identical `MultiplicativeEKF`, `OnlineCapabilityEstimator` (RLS + directional forgetting), `FaultSymptomExtractor`, `ObservationBuilder` (onboard-only inputs; verified by zero-leakage unit tests), and shared capability-aware `ActuatorAllocator` (`default_cap_alloc`: `capability_aware=True`, `use_conservative_effectiveness=False`, `compensate_bias=True`, `mtq_assist_enabled=True`, `mtq_unload_gain=0.004`).
- Only **`A6_rl_oracle_gate`** receives `use_oracle_capability=True` and is tagged `deployable=False` (`PRIVILEGED`).
- Bit-identical backward compatibility checks verify **`A7Z_zero_residual == A3_strong_classical`** to `<= 1e-15` across controllable scenarios (`rms_median = 0.127614°` / `0.045958°` identically in `E-33`).

---

## 2. `A8_aftc` — Adaptive Sliding-Mode Fault-Tolerant Controller ([`aftc.py`](../src/adcs/control/classical/aftc.py))

### 2.1 Literature Grounding
Formulated for the rigid-body RW-actuated spacecraft from:
- **Xiao, Hu, & Zhang (2012)** (*IEEE TCST*, DOI `10.1109/TCST.2011.2169796`), rigid-body specialization (`eta = 0`) with smooth boundary layer and actuator saturation conditioning.
- **Cai, Liao, & Song (2008)** (*JGCD*, DOI `10.2514/1.31158`) & **Xiao et al. (2013)** (*IEEE TCST*, DOI `10.1109/TCST.2012.2237403`), indirect adaptive disturbance/fault-bias estimation (`d_hat`) + adaptive switching gain (`kappa`) with `sigma`-modification projection bounds.

### 2.2 Discrete-Time Control Equations (at `dt = 0.2 s`, `5 Hz`)
1. **Observability conditioning** (matching `A3` under star-tracker dropouts):
   - $\lambda_{\mathrm{eff}} = \lambda_{\mathrm{smc}}\,\mathrm{clip}(0.45 + 0.55\,\gamma_{\mathrm{obs}},\,0.45,\,1.0)$, $\quad k_{s,\mathrm{eff}} = k_{s,\mathrm{scale}}\,\mathrm{clip}(0.85 + 0.15\,\gamma_{\mathrm{obs}},\,0.85,\,1.0)$.
2. **Smooth eigenaxis-rate-saturated sliding vector** (`max_slew_rate_rad_s = 0.08 rad/s`, $\alpha = \lambda_{\mathrm{eff}} / \omega_{\max}$):
   $$\phi(e_\theta) = \frac{\tanh(\alpha \|e_\theta\|)}{\alpha}\,\frac{e_\theta}{\|e_\theta\|}, \qquad \dot{\phi} = \mathrm{sech}^2(\alpha\|e_\theta\|)(u^\top e_\omega)u + \frac{\tanh(\alpha\|e_\theta\|)}{\alpha\|e_\theta\|}\!\left(e_\omega - (u^\top e_\omega)u\right),$$
   with sliding manifold $s = e_\omega + \lambda_{\mathrm{eff}}\,\phi(e_\theta)$ and boundary-layer vector $\tanh(s / \phi_s)$.
3. **Conditional `sigma`-modified Lyapunov adaptive laws** (frozen/leaked when `not estimator_out.valid` or $\gamma_{\mathrm{obs}} < 0.35$, masked on saturated axes `_sat_mask` and projected off latched dead wheel axis `dead_axis` to prevent integrator windup):
   $$\dot{\hat{d}} = \gamma_d s_{\mathrm{eff}} - \sigma_d \hat{d} \quad (\text{clipped to } \pm 0.85\,\tau_{\max}),$$
   $$\dot{\kappa}_i = \gamma_\kappa\!\left(|s_{\mathrm{eff},i}|\tanh\frac{|s_{\mathrm{eff},i}|}{\phi_s} - \sigma_\kappa(\kappa_i - \kappa_{\mathrm{init}})\right) \quad (\text{clipped to } [\kappa_{\mathrm{init}}, \kappa_{\max}]).$$
4. **Total requested body torque:**
   $$\tau_{\mathrm{base}} = \hat{\omega}\times(J\hat{\omega} + A_{\mathrm{rw}}\hat{h}) - \lambda_{\mathrm{eff}} J \dot{\phi} - k_{s,\mathrm{eff}} J s - \hat{d}_{\mathrm{eff}} - \kappa \odot \tanh(s / \phi_s)_{\mathrm{eff}},$$
   augmented on `dead_axis` via the shared underactuated MTQ fallback (`apply_underactuated_magnetic_axis_law`) and allocated through the shared capability-aware `ActuatorAllocator` (`cap_alloc`).

### 2.3 Explicit Deviations from Continuous-Time Literature
1. Rigid-body kinematics only (`eta == 0`), matching `spacecraft_reference_001`.
2. Eigenaxis-rate saturation `phi_sat` (`0.08 rad/s`) + analytical Jacobian `phi_dot` added so `35°–60°` slews match `A3`'s slew envelope without sliding-surface overshoot.
3. Discretized at `5 Hz` (`dt = 0.2 s`) with anti-windup conditional masking and `gamma_obs` leakage during star-tracker outages.
4. Torque allocation uses the identical `ActuatorAllocator` (`cap_alloc`) shared with `A3`, `A7Z`, `A9`, and `A10` rather than a custom pseudo-inverse.

### 2.4 `E-33` `val`-Only 12-Configuration Tuning Result (`n = 60` `val` controllable, seeds `5000..`)
Pre-declared lexicographic selection rule: lowest `loc_rate_pct` -> lowest `gmr_reg_vs_a3` (`delta_floor = 0.05°`) -> lowest `rmst_80s`. Zero test seeds used.

| Config ID | Parameters Changed vs `c01_default` (`lam=0.18, ks=0.18, gd=1.6, gk=0.25, bl=0.008`) | `LoC %` | `GMR vs A3` | `RMST (80 s)` | `RMS Med (°)` | `RMS p95 (°)` | `RW Effort (Nms)` |
|---|---|---:|---:|---:|---:|---:|---:|
| `A3_ref` | Classical LQR + ESO reference | `0.00%` | `1.000` | `5.86 s` | `0.0417°` | `0.468°` | `3.104` |
| `c01_default` | Baseline AFTC config | `0.00%` | `0.878` | `3.94 s` | `0.0318°` | `0.541°` | `4.199` |
| `c02_tight_bl` | `bl = 0.005` | `0.00%` | `0.818` | `3.94 s` | `0.0303°` | `0.505°` | `4.119` |
| `c03_wide_bl` | `bl = 0.015` | `0.00%` | `0.883` | `3.95 s` | `0.0355°` | `0.638°` | `4.316` |
| `c04_slow_adapt` | `gd = 0.8, gk = 0.15` | `0.00%` | `0.903` | **`3.78 s`** | `0.0315°` | `0.636°` | `3.940` |
| `c05_fast_adapt` | `gd = 2.5, gk = 0.30` | `0.00%` | `0.788` | `4.16 s` | `0.0325°` | `0.393°` | `4.207` |
| `c06_fast_tight` | `gd = 2.5, gk = 0.30, bl = 0.005` | `0.00%` | `0.843` | `4.13 s` | `0.0311°` | `0.392°` | `4.211` |
| `c07_lam14_nom` | `lam = 0.14` | `0.00%` | `0.845` | `4.46 s` | `0.0381°` | `0.470°` | `3.786` |
| `c08_lam14_fast` | `lam = 0.14, gd = 2.5, gk = 0.15, bl = 0.005` | `0.00%` | `0.858` | `4.93 s` | `0.0428°` | `0.468°` | `3.938` |
| `c09_lam22_nom` | `lam = 0.22` | `0.00%` | `0.773` | `4.11 s` | `0.0315°` | `0.357°` | `4.453` |
| **`c10_lam22_fast`** *(LOCKED)* | **`lam = 0.22, gd = 2.5, gk = 0.30, bl = 0.005`** | **`0.00%`** | **`0.721`** | **`3.95 s`** | **`0.0306°`** | **`0.193°`** | `4.449` |
| `c11_lam22_wide` | `lam = 0.22, gd = 0.8, gk = 0.15, bl = 0.015` | `0.00%` | `0.905` | `4.22 s` | `0.0347°` | `0.827°` | `4.278` |
| `c12_ks22_fast` | `ks = 0.22, gd = 2.5, gk = 0.30, bl = 0.005` | `0.00%` | `0.783` | `4.10 s` | `0.0306°` | `0.378°` | `4.123` |

`DEFAULT_TUNED_AFTC_CONFIG` is locked to `c10_lam22_fast` (`0.721×` regularized RMS ratio vs `A3`, `3.95 s` vs `5.86 s` `RMST`, `0.193°` vs `0.468°` `p95`, with `~1.43×` higher wheel effort than `A3`).

---

## 3. `A9_rl_rta` — CBF-QP / Simplex Run-Time Assurance ([`rta.py`](../src/adcs/control/safety/rta.py))

Grounded in **Ames et al. (2017)** (`10.1109/TAC.2016.2638961`), **Hobbs et al. (2023)** (`10.1109/MCS.2023.3234380`), **McQuinn et al. (2024)** (`10.1109/AERO58975.2024.10521346`), and **Sha (2001)** (`10.1109/MS.2001.936213`):
- **Backup controller (`u_bak`):** Identical ESO+LQR+`cap_alloc` classical backbone (`CCR` minus RL/gate).
- **Safe constraints intersected with onboard estimated torque box `[\tau_{\mathrm{lo}}, \tau_{\mathrm{hi}}]`:**
  1. **Lyapunov sublevel barrier** $h_V(x) = c_{\max} - x^\top P x$ (solved offline via `solve_continuous_lyapunov(A_cl.T, -Q_v)` with `Q_v = diag(1,1,1,10,10,10)`; provisionally anchored at `ref_angle_deg = 6.0°`, updated in `V3-P6` prior to `V3-P8` training).
  2. **Angular rate barrier** $h_\omega(\omega_e) = \omega_{\max}^2 - \|\omega_e\|^2$ (`max_rate_err_rad_s = 0.095 rad/s`).
  3. **Per-wheel momentum barriers** $h_{m,i}(h_{w,i}) = (0.92\,h_{\max})^2 - h_{w,i}^2$.
- **Minimum-norm QP & Simplex fallback:** Because $u_{\mathrm{bak}}$ is always box-admissible, setting $b_{\mathrm{eff},j} = \max(b_j, a_j^\top u_{\mathrm{bak}})$ guarantees mutual feasibility of all linear halfspaces intersected with the torque box (`CBFQPFilter.filter` uses Boyle–Dykstra cyclic projection + exact backup-segment ray-clamp achieving `<= 1e-13` residual barrier violation; falls back via Simplex switch to `u_bak` on invalid/stale estimator/capability or $\gamma_{\mathrm{obs}} < 0.25$).
- Exposes identical `build_observation_and_context` / `apply_raw_action` methods as `CCRController` for uniform P8 SAC training.

---

## 4. Physics-Grounded `M3` Authority-Infeasibility Detector (`symptoms.py`, `supervisor.py`)

Replaces the legacy `v2` trajectory-heuristic `authority_deficit_norm > 0.35` rule (`20–40%` spurious false alarms on `S0` in `E-30`/`E-31` and premature `S3` slew trips) behind explicit opt-in flag `SupervisorConfig.use_v3_physics_infeasibility = True` (`False` by default -> `0.000e+00` `v2` parity):
1. **Decoupled signed torque margin (`min_signed_torque_margin_norm`):** $\mu_{\tau,i} = (\hat{e}_{\mathrm{nom},i}\tau_{\lim} - |\hat{b}_i + \hat{d}_i| + \mathrm{mtq}_i)/\tau_{\lim}$, independent of momentum-limit guard tapering, plus nominal wheel-matrix minimum singular value `min_nominal_rw_sv` (`threshold = 0.08`, aligned with `allocator.py` dead-wheel latch).
2. **Inertial total angular momentum conservation estimator:** Computes $\mathbf{H}_{\mathrm{tot}}^{I} = R_{IB}(\hat{q}_{ib})(J\hat{\omega} + A_{\mathrm{rw}}\hat{h}_w)$ over an `8–10 s` deque when $\gamma_{\mathrm{obs}} \ge 0.70$ to estimate true external torque $\dot{\hat{h}}_{\mathrm{ext}}$ (eliminating internal slew-exchange confusion), projecting $h_{\mathrm{proj},i} = |\hat{h}_{w,i}| + 35.0\max(0, \mathrm{sgn}(\hat{h}_{w,i})\dot{\hat{h}}_{\mathrm{ext},i} - \max(\mathrm{mtq}_i, 0.002))$.
3. **Dual persistence & continuous boundary score:** Separates torque/rank/overflow timers (`v3_persist_infeasible_steps = 15` = `3.0 s`, `v3_persist_mom_steps = 25` = `5.0 s`) from wheel-wall-blocked deficit (`v3_persist_wall_steps = 130` = `26.0 s`, preventing false trips on `5–15 s` large-angle stress slews while latching sustained `S3` saturation cleanly after `~22.7 s >= 12 s`), paired with slow-EMA smoothed continuous `infeasibility_score ∈ [0, 1]`.

---

## 5. `E-33` Pre-P8 Benchmark & `M3` H5 Dev Audit (`E033_p5_baselines_and_m3`, Smoke Policy `E030/seed_42`)

### 5.1 Controllable Benchmark Summary (`S0, S1, S4..S8` `n=70` & `val` FaultSpace `n=60`)
| Arm | `S0..S8` LoC | `S0..S8` Med (`°`) | `S0..S8` `GMR` | `S0..S8` `RMST` | `val` LoC | `val` Med (`°`) | `val` `GMR` | `val` `RMST` | `RTA %` | Effort (`val` Nms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`A8_aftc`** (`c10`) | **`0.0%`** | **`0.0397°`** | **`0.548`** | **`5.13 s`** | **`0.0%`** | **`0.0322°`** | **`0.785`** | **`4.15 s`** | `0.0%` | `4.509` |
| **`A3_strong_classical`** | `0.0%` | `0.1276°` | `1.000` | `13.89 s` | `0.0%` | `0.0460°` | `1.000` | `5.88 s` | `0.0%` | `3.078` |
| **`A7Z_zero_residual`** | `0.0%` | `0.1276°` | `1.000` | `13.89 s` | `0.0%` | `0.0460°` | `1.000` | `5.88 s` | `0.0%` | `3.078` |
| **`A10_ccr_v3`** *(smoke pol)* | `0.0%` | `0.1238°` | `0.964` | `12.88 s` | `0.0%` | `0.0428°` | `1.007` | `5.55 s` | `0.0%` | `3.153` |
| **`A7R_random_residual`** | `0.0%` | `0.1308°` | `0.975` | `13.97 s` | `0.0%` | `0.0467°` | `1.054` | `5.92 s` | `0.0%` | `3.129` |
| **`A6_rl_oracle_gate`** *(PRIV)* | `14.3%` | `0.3680°` | `2.614` | `26.15 s` | `38.3%` | `1.5921°` | `10.736` | `41.49 s` | `0.0%` | `4.033` |
| **`A4_unstructured_rl`** | `15.7%` | `2.0408°` | `9.233` | `26.38 s` | `73.3%` | `3.7701°` | `28.961` | `63.49 s` | `0.0%` | `6.795` |
| **`A9_rl_rta`** *(prov `c_max=6°`)* | `20.0%` | `2.6181°` | `11.968` | `28.77 s` | `66.7%` | `4.0208°` | `29.123` | `60.67 s` | `21.6–30.2%` | `8.144` |
| `A10-no_rho` | `0.0%` | `0.4627°` | `2.407` | `12.92 s` | `0.0%` | `0.7902°` | `6.081` | `5.55 s` | `0.0%` | `3.180` |
| `A10-no_alpha` | `0.0%` | `0.2079°` | `1.448` | `15.67 s` | `0.0%` | `0.2355°` | `2.120` | `9.85 s` | `0.0%` | `3.353` |
| `A10-no_G` | `0.0%` | `0.1347°` | `0.989` | `13.07 s` | `0.0%` | `0.0611°` | `1.014` | `5.56 s` | `0.0%` | `3.179` |
| `A10-no_supervisor` | `0.0%` | `0.1186°` | `0.923` | `12.82 s` | `0.0%` | `0.0442°` | `0.976` | `5.52 s` | `0.0%` | `3.167` |
| `A10-geom_G` | `0.0%` | `0.1272°` | `0.931` | `12.83 s` | `0.0%` | `0.0421°` | `0.949` | `5.56 s` | `0.0%` | `3.132` |

*Diagnostic insight:* With the `30k`-step un-retrained v2 smoke policy, `A10_ccr_v3` and `A7R` hold `0.0%` controllable LoC across all `130` controllable dev+val episodes (`~1.30 ms/step`), whereas ungated `A4` (`73.3%` `val` LoC) and provisionally wide `A9_rl_rta` (`c_max = 6°` lets policies hover at `2°–4°` steady state -> `66.7%` `val` LoC with `21.6%` RTA intervention) suffer severe degradation — directly motivating `V3-P6` sublevel tightening (`A9`) and `V3-P8` retraining. On `S2`/`S3` (`n = 30`), `A7Z`, `A7R`, `A10_ccr_v3`, and `A6` achieve `100.0%` `M3` detection (`A10-no_supervisor` = `0.0%`).

### 5.2 `M3` H5 Dev Audit (`m3_h5_dev_audit.json`, `A10_ccr_v3`)
- **`S0_nominal_test` (`n = 10`, seeds `200..209`) false alarms:** **`0.0%` (`0/10`)** *(eliminated `20–40%` bug from `E-30`/`E-31`)*
- **`S2`/`S3` dev infeasible (`n = 30`) detection & withdrawal:** **`100.0%` (`30/30`)**, median `M3` latch `27.1 s` (`S2`), `22.7 s` (`S3` — physically sustained after wall exhaustion, `>= 12.0 s` requirement)
- **`val` controllable (`n = 60`, `12 × 5` strata) false alarms:** **`0.0%` (`0/60`)** (`H5a` target `<= 2.0%`)
- **`val` infeasible (`n = 30`) detection & withdrawal:** **`100.0%` (`30/30`)**, median latency **`4.00 s`**, p95 latency **`13.48 s`** (`H5b` targets: `>= 95%`, med `<= 10.0 s`, p95 `<= 20.0 s`)
- **`val` boundary (`n = 30`, `15` `m < 0` vs `15` `m >= 0`) ROC-AUC:** **`0.8133`** (`H5c` target `> 0.80`)

---

## 6. Signed Fairness & Equal-Budget Checklist (`V3-P5` Exit Gate)

| Fairness Axis | Requirement (`AGENT_MISSION.md` §8 & `RESEARCH_PROTOCOL_V3.md` §5) | Verification Status |
|---|---|---|
| **Shared Dynamics, Orbit & Sensors** | All 17 arms execute inside identical `FastSimulatorBackend` (100 Hz RK4, IGRF-14, GG + dipole, lag), `SensorSuite`, and `MultiplicativeEKF`. | **VERIFIED** (`EpisodeRunner`) |
| **Shared Allocator & Actuator Limits** | All arms use identical `default_cap_alloc()` over `±0.15 N·m` RW / `±2.0 A·m²` MTQ (`±6.0 N·m·s`). | **VERIFIED** (`arms.py`) |
| **Zero Oracle Capability Leakage** | `16/16` deployable arms run with `use_oracle_capability=False`; unit test `test_zero_oracle_leakage_across_all_deployable_arms` alters hidden oracle health and asserts `0.000e+00` output difference. | **VERIFIED** (`test_v3_arms_and_baselines.py`) |
| **Classical Tuning Budget Parity (`A8_aftc`)** | Pre-declared `12` configs × `60` `val` controllable samples (`seeds 5000..`); locked `c10_lam22_fast` before P6–P12 with zero test access. | **VERIFIED** (`E-33`, `aftc_val_tuning.csv`) |
| **RL Tuning & Action-Scale Parity (`V3-P8` ready)** | Identical residual bound `eps_g` (`0.06 N·m`, subject to `V3-P6` decision), identical observation space (`30-dim`, onboard-only for actor), and identical `P8` HP search budget planned across `A4, A6, A9, A10a, A10b`. | **READY / ENFORCED** (`rta.py`, `arms.py`, `P8` protocol) |
