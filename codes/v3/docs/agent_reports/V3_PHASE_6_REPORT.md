# V3 Phase 6 Report — Bounded-Influence & Practical-ISS Theory (`V3-P6`)

- **Date:** `2026-11-25`
- **Branch / Stage A Commits:** `v3` (`b8ce5b7`, `1482686`)
- **Experiment ID / Status:** `E-34` ([`E034_p6_bounded_influence`](../../experiments/E034_p6_bounded_influence/manifest.json)) — **`VALID (DEV)`** (`git_dirty: false` during run, `1,382.30 s` on `10` workers)
- **Classification Decision (`THEORY_STATUS`):** **`LOCAL_PRACTICAL_ISS_CONDITIONAL`** (conditional on actuator feasibility & `V(x_0) <= c_envelope_2deg`; see [`D-23`](../../../../docs/research/DECISIONS.md))
- **Status:** **`COMPLETE — PAUSED AT HITL GATE #2`**

> **Erratum (`2026-11-25`, logged in [`D-24`](../../../../docs/research/DECISIONS.md)):** Corrected three post-compaction drafting slips in the initial `a1487d1` report: (1) line 14 sample period/controller chain (`dt = 0.2 s` / `CARE-LQR + ESO + cap_alloc`, not `0.5 s` / `PI/PD`); (2) lines 47–48 per-`eps_g` cell counts (`0/160` per column, `0/480` pooled across all three `eps_g` levels); and (3) line 88 erroneous `(RL curriculum & PPO residual)` wording replaced with the actual `V3-P7` falsification engine (`PPO` is strictly out of scope per researcher instruction).

---

## 1. Objective & Scope

Execute `V3-P6` per [`AGENT_MISSION.md`](../../AGENT_MISSION.md) using only development and `VAL` seeds (zero locked `test_*`, `stress`, `reserve`, or quarantined `100..109` seeds touched):
1. Derive a physically faithful local practical-ISS bounded-influence analysis for the actual discrete-time (`dt = 0.2 s`, `5 Hz` control / `100 Hz` RK4 plant) `A10_ccr_v3` architecture (`CARE-LQR + ESO + RLS + box-constrained cap_alloc + M3 supervisor + rho·alpha·G gated residual ||tau_rl_gated||_2 <= eps_g`).
2. Tightly calibrate the closed-loop quadratic Lyapunov matrix `P_6` and inscribed sublevel set `Omega_c = {x : x^T P_6 x <= c_envelope_2deg}` shared with [`rta.py`](../../src/adcs/control/safety/rta.py) (`A9_rl_rta`).
3. Verify discrete-time ZOH linear and full-nonlinear RK4 Lyapunov dissipation across sampled states inside `Omega_c`, audit empirical disturbance/estimation assumptions (`A1`–`A4`) on `30` dev episodes, quantify the `eps_g` vs analytical error-bound trade-off, and benchmark `1,540` adversarial closed-loop episodes (`A10_ccr_v3`, `A10-no_rho`, `A9_rl_rta`) across `eps_g ∈ {0.015, 0.025, 0.060} N·m`.
4. Fill `[PLACEHOLDER — P6_RESIDUAL_BUDGET_AND_LYAPUNOV]` in [`RESEARCH_PROTOCOL_V3.md`](../../RESEARCH_PROTOCOL_V3.md) via [`AMEND-04`](../../PROTOCOL_AMENDMENTS.md), record [`D-23`](../../../../docs/research/DECISIONS.md) & draft [`C-24`](../../../../docs/research/CLAIMS_TABLE.md), and pause cleanly at **HITL Gate #2**.

---

## 2. Code Deliverables (Stage A — Committed in `b8ce5b7` & `1482686`)

- [`bounded_influence.py`](../../src/adcs/control/safety/bounded_influence.py) (exported via [`safety/__init__.py`](../../src/adcs/control/safety/__init__.py)):
  - `BoundedInfluenceModel`, `build_bounded_influence_model`, `evaluate_eps_g_budget`.
  - Computes nominal LQR gains (`kp_diag = 0.49686`, `kd_diag = 6.04311`, `wn = 0.17266 rad/s`, `zeta = 1.050`), discrete-time P6 Lyapunov matrix (`cond_p6 = 32.459`, `alpha_lyap = 0.08167 /s`, `rho_d_zoh = 0.983127`, `b_p_zoh = 0.274741`), analytical steady error sensitivities (`lyap_att_deg_per_nm = 228.600`, `l1_att_deg_per_nm = 115.304`), inscribed sublevel set (`c_envelope_2deg = 0.020294317888421357`, `envelope_max_rate_rad_s = 0.008973 < 0.015`), ESO discrete pole (`eso_eig_mag = 0.84835`, `eso_dc_residual_fraction = 0.05063`), and gating curve (`rho_slope_per_rad = 13.2979`, `rho_deadzone_deg = 0.4756°`).
- [`rta.py`](../../src/adcs/control/safety/rta.py): Updated `compute_closed_loop_lyapunov_matrix(ref_angle_deg=2.0)` so `A9_rl_rta` enforces the `V(x) <= c_envelope_2deg` (`2.0°`) sublevel set computed with `P_6`.
- [`test_bounded_influence_p6.py`](../../tests/controller/test_bounded_influence_p6.py): `5` unit/integration tests checking algebraic `P_6` consistency, inscribed level set bounds, ZOH contraction, ESO attenuation, and `evaluate_eps_g_budget`.
- [`verify_bounded_influence.py`](../../scripts/verify_bounded_influence.py): Full `E-34` verification driver (Lyapunov sampling, dev empirical assumption audit, `eps_g` budget table, `1,540`-episode adversarial stress benchmark, and `bound_vs_observed.png`).

---

## 3. Numerical Verification Results (`E-34` — `VALID (DEV)`)

| Check | Sample Scope | Observed Result |
|---|---|---|
| Discrete ZOH Lyapunov dissipation | `n_samples = 2,000` in `Omega_c` | `linear_zoh_violations = 0` (`min_margin = +0.0008415`) |
| Full Nonlinear RK4 Lyapunov dissipation | `n_samples = 2,000` in `Omega_c` | `nonlinear_rk4_violations = 0` (`min_margin = +0.0008243`) |
| Empirical `A4` MEKF estimation error | `30` dev episodes | `p50 = 0.024°`, `p95 = 0.283°`, `max = 0.441°` (`gamma >= 0.85` held) |
| Empirical `A1/A3` steady torque residual | `30` dev episodes | `p50 = 0.00151 N·m`, `p90 = 0.00297 N·m`, `p95 = 0.00556 N·m` |
| Empirical `A2` RLS steady mismatch | `30` dev episodes | `p50 = 0.118`, `p90 = 0.503` (confidence `p50 = 0.366` when unexcited; documented explicitly in `THEORY_BOUNDED_INFLUENCE.md`) |

### Adversarial Closed-Loop Stress Suite (`1,540` Episodes: `40` Controllable + `5` `S2` per Cell)

| Arm | `eps_g = 0.015 N·m` | `eps_g = 0.025 N·m` | `eps_g = 0.060 N·m` (Vacuous Envelope) | `S2` `M3` Feasibility Alert |
|---|---|---|---|---|
| `A10-no_rho` | `0/160` LoC (`rms_max = 0.775° <= 1.989°`) | `0/160` LoC (`rms_max = 1.191° <= 3.315°`) | **`12/160` LoC** (incl. **`80.506°`** `adv_sin` divergence) | — |
| `A10_ccr_v3` | `0/160` LoC (`rms_max = 0.761°`, `0/480` pooled) | `0/160` LoC (`rms_max = 0.821°`, `0/480` pooled) | `0/160` LoC (`rms_max = 1.227°`, `0/480` pooled) | **`60/60` (`100.0%`)**, `max_rl = 0.0` |
| `A9_rl_rta` (`P_6` `2.0°`) | **`0/160` LoC** (`0/480` pooled) | **`0/160` LoC** (`0/480` pooled) | **`0/160` LoC** (`0/480` pooled) | — (down from `66.7%` `val` LoC in `E-33`) |

Visual summary figure archived at [`bound_vs_observed.png`](../../experiments/E034_p6_bounded_influence/bound_vs_observed.png).

---

## 4. Key Findings & `eps_g` Operating-Point Trade-Off (`D-23` Proposed)

1. **`eps_g = 0.060 N·m` is non-tight ("vacuous" in the `P_6` local bound):** At `0.060 N·m`, `A10-no_rho` suffers `12/160` LoC (`80.506°` sinusoidal adversarial divergence).
2. **`eps_g = 0.015 N·m` and `0.025 N·m` both stay well inside the local practical-ISS regime:** Both keep `A10-no_rho` at `0/160` LoC (`0.775° <= 1.989°` and `1.191° <= 3.315°`), while `rho`-gating on `A10_ccr_v3` reduces worst-case steady RMS across all adversaries (`0.761°` at `0.015` and `0.821°` at `0.025`, and suppresses even the `0.060 N·m` adversary down to `1.227°` / `0/480` LoC).
3. **`P_6` tight sublevel fix rescues `A9_rl_rta`:** Tightening `rta.py` to `c_envelope_2deg = 0.020294` eliminates the `E-33` `val` RTA destabilization (`0/480` LoC across all three `eps_g` levels), avoiding any Straw-Man critique against `A9_rl_rta`.
4. **Honest classification (`THEORY_STATUS: LOCAL_PRACTICAL_ISS_CONDITIONAL`):** No global unconstrained claim is made; all conclusions explicitly state dependence on actuator feasibility (`A1`–`A3`), MEKF estimation convergence (`A4`), and entry into `Omega_c`.

---

## 5. Protocol Governance & Documentation Updates

- [`RESEARCH_PROTOCOL_V3.md`](../../RESEARCH_PROTOCOL_V3.md): Filled `[PLACEHOLDER — P6_RESIDUAL_BUDGET_AND_LYAPUNOV]` strictly pre-freeze; verified post-edit `SHA-256`: `5a068660322b0813b582a846954308046cd46620dd05d3f6e3ba5b67489bfddc`.
- [`PROTOCOL_AMENDMENTS.md`](../../PROTOCOL_AMENDMENTS.md): Logged `AMEND-04` (`f7d23fee... -> 5a068660...`).
- [`THEORY_BOUNDED_INFLUENCE.md`](../THEORY_BOUNDED_INFLUENCE.md): Full derivation, assumption checks, discrete ZOH/RK4 verification, and honest failure modes.
- [`DECISIONS.md`](../../../../docs/research/DECISIONS.md) (`D-23` `PROPOSED — awaiting HITL #2`), [`CLAIMS_TABLE.md`](../../../../docs/research/CLAIMS_TABLE.md) (draft `C-24`), [`EXPERIMENT_REGISTRY.md`](../../../../docs/research/EXPERIMENT_REGISTRY.md) (`E-34`), [`PROGRESS_LOG.md`](../../../../docs/research/PROGRESS_LOG.md).

---

## 6. Verification Status (Observed After Last Code & Protocol Edit)

| Check | Outcome | Details |
|---|---|---|
| `ruff check --no-cache` | **PASS** | `All checks passed!` |
| `mypy` (`codes/v3/src`) | **PASS** | `Success: no issues found in 59 source files` |
| `pytest` (`codes/v3/tests`) | **PASS** | `89 passed, 2 skipped, 1 warning in 611.97s (0:10:11)` (`2` skipped = `.venv_bsk` Basilisk tests) |
| `v2-final` immutability diff (`codes/v1`, `codes/v2`) | **PASS** | Empty diff (exit `0`) |
| Test/stress/reserve seed isolation | **PASS** | Zero locked or quarantined (`100..109`) seeds touched |

---

## 7. Open Questions for HITL Gate #2

1. Approve **`V3-P3`..`V3-P6`** (`AMEND-01..04`, `E-31..E-34`) and close **`D-23`** (`LOCAL_PRACTICAL_ISS_CONDITIONAL`)?
2. Lock RL residual clamp **`eps_g`** for `V3-P7`/`V3-P8` (`0.015 N·m` strict bound vs `0.025 N·m` higher authority, vs sweeping `0.015`/`0.025` across `train/val` before freeze)?
3. Approve draft **`C-24`** wording for paper claims (`CLAIMS_TABLE.md`) and authorize proceeding to **`V3-P7`** (Falsification engine — adversarial & rare-event verification on `train`/`val` only)?
