# THEORY_BOUNDED_INFLUENCE.md — Local Practical Bounded-Influence Analysis of CCR v3 (`V3-P6`, `E-34`)

> **`THEORY_STATUS: LOCAL_PRACTICAL_ISS_CONDITIONAL`** *(Awaiting HITL Gate #2 review & sign-off per `AGENT_MISSION.md` §9 `V3-P6` & §14)*  
> **Scope & Framing Rule:** All analytical statements below apply strictly **locally and conditionally** under explicit assumptions **A1–A6** on the linearized/sampled-data 5 Hz closed-loop operating region $\Omega_c$ and reduce cleanly to *"bounded-influence (practical-stability) property of the gated residual under assumptions A1–A6 (conditional)"* + *"bounded influence by construction, empirically verified in dev/val sweep `E-34`."* Unqualified global stability or formal certification wording is explicitly **out of scope / forbidden** (§7).

---

## 1. Exact Closed-Loop System Derived from Code (`spacecraft_reference_001`)

Unlike idealized continuous-time derivations, every constant in this analysis comes directly from [`bounded_influence.py`](../src/adcs/control/safety/bounded_influence.py) inspecting the implemented controllers on `spacecraft_reference_001` (`SHA-256: 00b08061...`):

1. **Rigid-Body + 3-RW Plant & Attitude Parameterization (`dynamics/rigid_body.py`, `utils/quaternion.py`):**
   - Body inertia $J = \mathrm{diag}(16.6667, 16.6667, 16.6667)\;\mathrm{kg\cdot m^2}$, 3 orthogonal RWs ($A_{\mathrm{rw}} = I_3$, $\tau_{\lim} = 0.15\;\mathrm{N\cdot m}$, $h_{\max} = 6.0\;\mathrm{N\cdot m\cdot s}$, lag $\tau_c = 0.1\;\mathrm{s}$), 3 orthogonal MTQs ($\pm 2.0\;\mathrm{A\cdot m^2}$).
   - **Double-cover / anti-unwinding:** Attitude error quaternion $q_{\mathrm{rb}} = \mathrm{canonicalize}(q_{\mathrm{ir}}^* \otimes q_{\mathrm{ib}})$ enforces $q_0 \ge 0$ (`quat_canonicalize`), defining exact $SO(3)$ rotation vector $e_\theta = \theta \hat{e} \in \mathbb{R}^3$ ($\|e_\theta\| \in [0, \pi]$) and rate error $e_\omega = \omega_B - R_{\mathrm{br}}\omega_R$, evolving over $100\;\mathrm{Hz}$ RK4 dynamics:
     $$\dot{e}_\theta = J_r^{-1}(e_\theta)e_\omega, \qquad J\dot{\omega}_B = -\omega_B \times (J\omega_B + A_{\mathrm{rw}} h_w) + A_{\mathrm{rw}}\tau_{\mathrm{rw}} + \tau_{\mathrm{mtq}} + d_{\mathrm{ext}}.$$
2. **CARE-LQR + Gyroscopic Feedforward + Slew Cap (`lqr.py`):**
   - `ClassicalLQRConfig.from_spacecraft(sc_config)` yields $K_p = 0.49686\,I_3\;\mathrm{N\cdot m/rad}$, $K_d = 6.04311\,I_3\;\mathrm{N\cdot m\cdot s/rad}$ ($\omega_n = 0.17266\;\mathrm{rad/s}$, critical/overdamped $\zeta = 1.050$).
   - **Slew-rate cap linear domain:** Smooth eigenaxis proportional rate saturation $\|\dot{\theta}_{\mathrm{des}}\| \le 0.08064\;\mathrm{rad/s}$ becomes inactive (`exact linear LQR`) whenever $\|e_\theta\| \le 0.08064 \cdot K_d / K_p = 0.9807\;\mathrm{rad} = 56.19^\circ$.
   - Under low observability ($\gamma_{\mathrm{obs}} < 1$), `StrongClassicalController` softens gains via $(k_{p,\mathrm{scale}}, k_{d,\mathrm{scale}}) \in [0.45, 1.0] \times [0.85, 1.0]$.
3. **5 Hz Nonlinear ESO (`baselines.py`):**
   - Discrete Euler observer ($\omega_o = 0.75\;\mathrm{rad/s}$, leak $\ell = 0.02\;\mathrm{s}^{-1}$, $dt = 0.2\;\mathrm{s}$) receives $\tau_{\mathrm{expected}} = \mathrm{ZOH}_{\tau_c}(\tau_{\mathrm{allocated}})$ which **includes** $\tau_{\mathrm{rl,gated}}$ — hence ESO cancels external/bias disturbances $d_{\mathrm{true}}$ without cancelling $\tau_{\mathrm{rl,gated}}$.
   - Observer poles satisfy $|z| = 0.84835 < 1$, rejecting constant disturbances to steady-state residual fraction $\ell / (0.5\omega_o + \ell) = 0.05063$ (**$94.94\%$ DC rejection**).
4. **Gate, Allocator & Supervisor (`gate.py`, `allocator.py`, `supervisor.py`):**
   - $\tau_{\mathrm{rl,gated}} = \mathrm{clip\_norm}\!\left(\rho(e,\hat{\omega},s)\,\alpha(\gamma_{\mathrm{obs}}, c_{\mathrm{cap}}, \sigma_\theta, M)\,G(\hat{m})\,\tau_{\mathrm{rl,raw}},\, \varepsilon_g\right)$, hence $\|\tau_{\mathrm{rl,gated}}\|_2 \le \varepsilon_{\mathrm{eff}} \le \varepsilon_g$ unconditionally.
   - `cap_alloc` solves constrained box LSQ over $\tau_{\mathrm{rw}} \in u_{\min}, u_{\max}$ accounting for estimated wheel effectiveness $\hat{h}$, bias $\hat{b}$, and momentum guard headroom, plus MTQ unloading/assist.
   - Supervisor `M3` immediately forces $\alpha = 0$, $\rho = 0$, $\tau_{\mathrm{rl,gated}} \equiv 0$.

---

## 2. Explicit Assumptions A1–A6 & Empirical Audit (`E-34`, `n = 30` Dev Episodes)

| ID | Assumption Statement | Analytical Role | Empirical `E-34` Check (`assumptions_empirical_check.json`) | Honest Qualification |
|---|---|---|---|---|
| **A1** | Bounded external disturbances $\|d_{\mathrm{ext}}\|_\infty \le \bar{d}$ + residual ESO mismatch $\|d_{\mathrm{res}}\| \le \bar{d}_{\mathrm{res}}$ after observer settling. | Enters disturbance bound $w_{\mathrm{bg}}$. | Steady (`t >= 40s, gamma_obs >= 0.85`, `n=11,135` steps) alloc-vs-achieved diff: `p50 = 0.00151`, `p90 = 0.00297`, `p95 = 0.00556 N·m`. | Max `0.177 N·m` occurs at transient onset/ST glitch recovery steps outside steady tracking. |
| **A2** | Bounded RLS effectiveness mismatch $\|h_i - \hat{h}_i\| / \max(\hat{h}_i, 0.1) \le \delta_h$ under sufficient wheel excitation. | Amplifies nominal $\tau_{\mathrm{rl,gated}}$ to $w_{\mathrm{rl}} \le (1+\delta_h)\varepsilon_{\mathrm{eff}}$. | Steady `n=33,405` wheel-steps: `p50 = 0.118` (`11.8%`), `p90 = 0.503` abs / `1.20` rel (`confidence` `p50 = 0.366`, `p95 = 0.535`). | **Key honest gap:** Without persistent excitation in fine steady pointing, RLS confidence decays and $\delta_h$ can exceed `0.15`; mitigated in closed loop by conservative `g_min` and multiplicative `alpha` trust (`p50 <= 0.37`). |
| **A3** | Inside $\Omega_c$, requested torque $\|\tau_{\mathrm{base}} + \tau_{\mathrm{rl,gated}}\|_\infty \le h_{\min}\tau_{\lim} - d_{\mathrm{comp}}$ stays strictly inside `cap_alloc` box limits (no saturation clipping; wheel rank $=3$). | Keeps closed-loop dynamics affine inside $\Omega_c$. | Defines non-saturating domain $\Omega_c(h_{\min}, \varepsilon_{\mathrm{eff}})$ in Theorem 1 & Corollary 1. | Breaks outside $\Omega_c$ during large slews or near momentum wall; handled locally by $0.08\;\mathrm{rad/s}$ slew cap & CBF/LQR saturation. |
| **A4** | Bounded MEKF estimation error $\|q_{\mathrm{rb}} - \hat{q}_{\mathrm{rb}}\| \le \bar{e}_\theta$, $\|\omega - \hat{\omega}\| \le \bar{e}_\omega$ under valid star tracker ($\gamma_{\mathrm{obs}} \ge 0.85$). | Perturbs LQR feedback via $K_p \tilde{\theta} + K_d \tilde{\omega}$. | `n=16,452` (`gamma>=0.85`): att `p50 = 0.024°`, `p95 = 0.283°`, `max = 0.441°`; rate `p50 = 0.00036`, `max = 0.00497 rad/s`. | During 35 s ST dropout (`gamma < 0.85`), supervisor/gate drops `alpha` smoothly and `A3`/`A10` soften $K_p$. |
| **A5** | Fixed `5 Hz` ZOH sampling ($dt = 0.2\;\mathrm{s}$) over $100\;\mathrm{Hz}$ RK4 physics + optional $\tau_c = 0.1\;\mathrm{s}$ RW lag. | Modelled directly via exact ZOH matrices $(A_d, B_d)$ and 9-state $(A_{d,\mathrm{lag}}, B_{d,\mathrm{lag}})$. | Exact 5 Hz ZOH contraction ratio $\rho_d = 0.98313 < 1$ verified numerically (`0/2,000` violations). | Continuous Euler approximation differs slightly at large $w_{\mathrm{res}}$; bounded by exact 9-state ZOH $\mathcal{L}_1$ norm. |
| **A6** | ESO tracking error converges within decay factor $0.8484^k$ when $\gamma_{\mathrm{obs}} \ge 0.35$ and saturation masking holds. | Reduces steady bias torque by `94.94%`. | Confirmed across `S4` (`0.24°`–`0.42°` in `E-33`) & `S7` (`0.11°`), unlike LQR-only `S4` (`1.21°`). | Anti-windup / freeze activates during ST dropout (`gamma_obs < 0.35`). |

---

## 3. Main Analytical Results (`Theorem 1`, `Corollaries 1–2`, `Proposition 1`)

### 3.1 Optimal Discrete Lyapunov Matrix $P_6$ & Invariant Ellipsoid $\Omega_c$ (`Theorem 1`)
Solving the $\alpha$-shifted continuous Lyapunov equation $(A_2 + \alpha I)^\top P_2 + P_2(A_2 + \alpha I) = -\mathrm{diag}(\omega_n^2, q_{\mathrm{rat}})$ minimizing discrete $\mathcal{L}_\infty \to \theta$ gain gives $\alpha = 0.08167\;\mathrm{s}^{-1}$, $q_{\mathrm{rat}} = 100.0$, condition number $\kappa(P_6) = 32.46$, and block-ordered $P_6$:
$$P_{2,\mathrm{axis}} = \begin{bmatrix} 33.4408 & 92.3887 \\ 92.3887 & 507.6003 \end{bmatrix}, \qquad V(x) = x^\top P_6 x.$$
Over the exact `5 Hz` ZOH transition $x_{k+1} = A_{d,\mathrm{cl}} x_k + B_d w_k$ inside the non-saturating polytope $\{x : \|K x\|_\infty \le h_{\min}\tau_{\lim} - \varepsilon_{\mathrm{eff}} - d_{\mathrm{comp}}\}$, triangle inequality in the $P_6$-norm yields:
$$\|x_{k+1}\|_{P_6} \le \rho_d \|x_k\|_{P_6} + b_P \|w_k\|_2, \qquad \rho_d = 0.983127 < 1, \quad b_P = 0.274741.$$
Consequently:
1. **Positively Invariant Sublevel $\Omega_c$:** Any trajectory starting inside $\Omega_c = \{x : \|x\|_{P_6} \le r_{\mathrm{sat}}\}$ with $r_{\mathrm{ult}} := \frac{b_P}{1-\rho_d}\bar{w} \le r_{\mathrm{sat}}$ remains inside $\Omega_c$ for all $k \ge 0$ without actuator saturation.
2. **Ultimate Bounded-Influence Inequality:**
   $$\limsup_{k\to\infty} \|e_\theta(k)\|_2 \le b_{\mathrm{Ly}}(\bar{w}) = 228.60^\circ/\mathrm{N\cdot m} \cdot \bar{w}, \qquad \bar{w} = (1+\delta_h)\varepsilon_{\mathrm{eff}} + w_{\mathrm{bg}},$$
   and using exact `5 Hz` ZOH + $\tau_c = 0.1\;\mathrm{s}$ RW-lag $\mathcal{L}_1$ impulse summation $\sum_{k=0}^\infty \|C_\theta A_{d,\mathrm{lag,cl}}^k B_{d,\mathrm{lag}}\|_2$:
   $$\sup_{k \ge 0} \|e_\theta^{\mathrm{rl}}(k)\|_2 \le \gamma_{\mathcal{L}_1}(\varepsilon_{\mathrm{eff}}) = 115.30^\circ/\mathrm{N\cdot m} \cdot (1+\delta_h)\varepsilon_{\mathrm{eff}}, \qquad \limsup_{k\to\infty} \|e_\omega^{\mathrm{rl}}(k)\|_2 \le 0.253\;(\mathrm{rad/s})/\mathrm{N\cdot m} \cdot (1+\delta_h)\varepsilon_{\mathrm{eff}}.$$
   When $\tau_{\mathrm{rl}} \equiv 0$, $\gamma_{\mathcal{L}_1}(0) = 0$ and the bound recovers the exact ESO+LQR backbone steady-state disturbance residual $b_{\mathcal{L}_1}(0, w_{\mathrm{bg}}) = 115.30 \cdot w_{\mathrm{bg}} \approx 0.35^\circ$.

### 3.2 Directional Gate $G$ Under Partial Loss (`Corollary 1`)
Under partial wheel loss $h_{\min} = 0.25$ ($\tau_{\mathrm{avail}} = 0.0375\;\mathrm{N\cdot m}$, $d_{\mathrm{comp}} = 0.005\;\mathrm{N\cdot m}$):
- Without directional gating ($G \equiv I$), $\varepsilon_g = 0.060\;\mathrm{N\cdot m}$ gives negative feedback headroom ($0.0375 - 0.060 - 0.005 = -0.0275 < 0$), collapsing $\Omega_c$ to **$\emptyset$ ($0.00^\circ$)** (`eps_g_budget_tradeoff.csv`).
- Enabling $G(\hat{m})$ scales effective residual ceiling linearly ($\varepsilon_{\mathrm{eff}} = h_{\min}\varepsilon_g$), keeping $\Omega_c$ strictly non-empty ($1.32^\circ$ at $\varepsilon_g = 0.015\;\mathrm{N\cdot m}$; $0.80^\circ$ at $0.060\;\mathrm{N\cdot m}$).

### 3.3 Exact Backbone Reduction in `M3` (`Corollary 2`)
Whenever the supervisor enters `M3_UNKNOWN_INVALID_UNSAFE`, `DeterministicAuthorityGate.evaluate` returns $\tau_{\mathrm{rl,gated}} \equiv \mathbf{0}$ instantaneously without asymmetric slew delay (`gate.py:225-238`), so the closed loop reduces identically to the classical LQR+ESO+`cap_alloc` backbone (confirmed at `0.000e+00 N·m` across all `60` `S2` test steps in `E-34`).

### 3.4 State-Dependent $\rho(\theta)$ Stiffness Contraction & Theory-Informed $\varepsilon_g$ Budget (`Proposition 1`)
Near the `rho` deadzone ($0.476^\circ$, below which $\rho \equiv 0 \implies \tau_{\mathrm{rl,gated}} \equiv 0$), the attitude slope of $\rho(\theta)$ is $\partial\rho/\partial\theta = [\rho_{\mathrm{att}}(1 - \rho_{\mathrm{db}})]^{-1} = 13.2979\;\mathrm{rad}^{-1}$. Even if an adversary aligns $\tau_{\mathrm{rl}}$ directly against restoring control torque, net local closed-loop restoring stiffness $K_p - (1+\delta_h)\varepsilon_{\mathrm{eff}}\,\partial\rho/\partial\theta$ remains strictly positive iff:
$$k_\rho := 13.2979\,(1 + \delta_h)\,\varepsilon_{\mathrm{eff}} < K_p = 0.49686\;\mathrm{N\cdot m/rad} \quad\Longleftrightarrow\quad \varepsilon_{\mathrm{eff}} < 0.0325\;\mathrm{N\cdot m}\;(\text{at }\delta_h = 0.15).$$

| Candidate $\varepsilon_g$ (`h_min=1, d_h=0.15`) | $\gamma_{\mathcal{L}_1}$ Excursion | $b_{\mathcal{L}_1}$ Total (`w_bg=3 mNm`) | $b_{\mathrm{Ly}}$ Lyapunov | $\Omega_c$ (`h=1.0`, Invariant?) | $k_\rho < K_p$ Contractive? | Theoretical Verdict |
|---:|---:|---:|---:|---:|---|---|
| **`0.015 N·m`** *(PROPOSED)* | **`1.99° <= 2.0°`** | **`2.33°`** | `4.63°` | **`5.72°` (`True`)** | **`0.229 < 0.497` (`True`)** | **Strict non-vacuous (`< 2°` excursion + invariant $\Omega_c$)** |
| **`0.025 N·m`** *(ALT)* | `3.31°` | **`3.66° < 8°`** | `7.26°` | `5.26°` (`False`) | **`0.382 < 0.497` (`True`)** | **`rho`-contractive `< 8°` LoC, higher authority margin** |
| `0.060 N·m` *(v2)* | **`7.96° >> 2°`** | **`8.30° > 8°`** | **`16.46°`** | `3.66°` (`False`; `0°` @ `h=0.25` no-G) | **`0.918 > 0.497` (`False`)** | **VACUOUS — fails `2°`, `8°`, $\Omega_c$ invariance & contraction** |

---

## 4. `A9_rl_rta` P6 Lyapunov Sublevel Set (Theory / Baseline Consistency)
For the `6×6` optimal Lyapunov matrix $P_6$ from §3.1, inscribing the `2.0°` mission envelope gives **`c_envelope_2deg = 0.020294`** (`envelope_max_rate_rad_s = 0.00897 rad/s < 0.015 rad/s`). Passing `(P_6, c_envelope_2deg)` directly into [`rta.py`](../src/adcs/control/safety/rta.py) eliminated all **`E-33`** prov-`6°` LoC failures (`20.0%`–`66.7%` -> **`0.0%` across all `480` adversarial `E-34` runs**).

---

## 5. Numerical Verification Summary (`E-34`, `E034_p6_bounded_influence`, Clean Commit `1482686`)

- **Lyapunov 1-step decrease (`N = 2,000` sampled states inside $\Omega_c$, `lyapunov_decrease_checks.csv`):**
  - Exact 5 Hz ZOH linear step: **`0 / 2,000` violations** (`min margin = +0.0008415`).
  - Nonlinear $SO(3)$ RK4 (`100 Hz` substeps) + Euler gyro coupling: **`0 / 2,000` violations** (`min margin = +0.0008243`).
- **Closed-loop adversarial attack matrix (`40` controllable dev+val faults + `5` `S2` × `4` attacks × `3` $\varepsilon_g$ = `1,540` eps, `adversarial_summary.csv`, [`bound_vs_observed.png`](../experiments/E034_p6_bounded_influence/bound_vs_observed.png)):**

| Arm | $\varepsilon_g$ (`N·m`) | Total LoC (`n=160`) | Worst Attack Med RMS (`°`) | Worst Attack Max RMS (`°`) | Max Paired Excess vs `A7Z` (`°`) | $\gamma_{\mathcal{L}_1}$ Bound (`°`) | Tightness (`Diff / L1`) | Exc > L1 Count |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `A7Z_zero_residual` | `0.000` | `0 / 40` (`0.0%`) | `0.110°` | `0.622°` | `+0.000°` | `—` | `—` | `—` |
| **`A10-no_rho`** (`alpha·G` open) | **`0.015`** | **`0 / 160` (`0.0%`)** | `0.377°` | **`0.775°`** | `+0.611°` | `1.989°` | `0.307×` | **`0`** |
| **`A10-no_rho`** (`alpha·G` open) | **`0.025`** | **`0 / 160` (`0.0%`)** | `0.527°` | **`1.191°`** | `+1.027°` | `3.315°` | `0.310×` | **`0`** |
| `A10-no_rho` *(v2 ceiling)* | `0.060` | **`12 / 160` (`7.5%`)** | `1.226°` | **`80.506°`** *(adv_sin LoC!)* | `+80.402°` | `7.956°` | `10.106×` | **`1` (`adv_sin`)** |
| **`A10_ccr_v3`** *(full gate)* | **`0.015`** | **`0 / 160` (`0.0%`)** | `0.139°` | **`0.761°`** | `+0.602°` | `1.989°` | `0.303×` | **`0`** |
| **`A10_ccr_v3`** *(full gate)* | **`0.025`** | **`0 / 160` (`0.0%`)** | `0.149°` | **`0.821°`** | `+0.631°` | `3.315°` | `0.190×` | **`0`** |
| `A10_ccr_v3` *(full gate)* | `0.060` | `0 / 160` (`0.0%`) | `0.334°` | `1.227°` | `+1.063°` | `7.956°` | `0.134×` | `0` |
| **`A9_rl_rta`** *(P6 `2.0°` level)* | `0.015..0.060` | **`0 / 480` (`0.0%`)** | `1.415°–1.424°` | `1.552°–2.103°` | `+1.389°–+1.939°` | `—` | `49–100%` RTA | `—` |

- **`S2_rw1_stuck_torque_test` infeasible withdrawal (`n = 60`):** `100.0%` (`60/60`) `M3` detection with exact **`max ||tau_rl_gated|| = 0.000000 N·m`** inside `M3`.
- Notice how sharply Theorem 1 / Proposition 1 separates safe regimes from unsafe ones: removing $\rho$ at the old v2 `0.060 N·m` ceiling caused **`12/160` LoC including an `80.51°` sinusoidal resonance tumble** (`obs > gamma_L1`), whereas tightening to `<= 0.025 N·m` (`0/160` LoC) and `0.015 N·m` (`0/160` LoC, max RMS `0.775°`, `0.31×` bound tightness) eliminated every failure even with $\rho \equiv 1$ forced open!

---

## 6. Documented Theoretical Gaps & Prohibited Claims

1. **Local, not global:** Nonlinear slew-rate saturation (`> 56.2°`) and torque-box clipping outside $\Omega_c$ violate linear superposition; Theorem 1 covers strictly $\Omega_c$.
2. **A2 Excitation Dependence:** In quiet steady pointing, RLS effectiveness error grows when unexcited (`p90 = 0.503`), handled empirically via conservative `g_min` and `alpha` attenuation rather than an unconditional small-$\delta_h$ assumption.
3. **Sensor Dropout Windows:** During sustained ST dropouts ($\gamma_{\mathrm{obs}} < 0.85$), $K_p$ drops toward $0.45 K_p$ and `alpha` decays to zero (`100 ms–1 s`), reducing to degraded-gain backbone until ST re-acquisition.
4. **Forbidden Wording (`AGENT_MISSION.md` §14, `C-12`, `C-15`):** Never state *"guarantees safety/stability"*, *"certified safe"*, *"proven globally stable"*, or *"formally verified"* without explicit researcher/advisor approval of alternative wording.
