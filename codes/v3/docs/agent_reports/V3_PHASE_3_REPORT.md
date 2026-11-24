# V3 Phase 3 Report — Trajectory-Independent Physical Feasibility Oracle (`E-31`, `AMEND-01`)

**Phase:** `V3-P3`  
**Status:** `COMPLETE`  
**Date:** `2026-11-24`  
**Registry ID / Amendment ID:** `E-31` (`VALID (DEV)`) / `AMEND-01` (enacted approved `D-22`)  
**Branch / Simulation Commit:** `v3` (`a9bd6bf`, `git_dirty: false` recorded in `E031/manifest.json`)

---

## 1. Status

`COMPLETE` — Enacted approved **`D-22`** (`in force`, HITL Gate #1), implemented the trajectory-independent physical feasibility oracle [`feasibility.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/evaluation/feasibility.py), instrumented [`metrics.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/evaluation/metrics.py) and [`runner.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/evaluation/runner.py) behind backward-compatible flags, verified `ruff` (`0` errors), `mypy` (`0` errors across `54` files), and full `pytest` (**`66 passed, 2 skipped`** including `5/5` new oracle tests and `7/7` v2 parity regression tests), executed **`E-31`** (`290` oracle+LP validation samples + `90` paired closed-loop episodes, **`100.0%` non-boundary analytic-vs-LP agreement `286/286`**), filled `[PLACEHOLDER — P3_ORACLE_BAND]` in [`RESEARCH_PROTOCOL_V3.md`](file:///E:/Education/Master/Final_Project/codes/v3/RESEARCH_PROTOCOL_V3.md) (`AMEND-01`), and verified `v1/v2` immutability. Ready to proceed directly to **`V3-P4`**.

---

## 2. What Was Implemented

- **Trajectory-Independent Physical Feasibility Oracle ([`feasibility.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/evaluation/feasibility.py)):**
  - `PhysicalFeasibilityOracle` reconstructs ONLY the paired initial Keplerian orbit anomaly `nu0`, attitude offset vector, rate error, and wheel momentum from `(ScenarioSpec, seed)` without ever instantiating `FastSimulatorBackend`, `SensorSuite`, `MEKF`, or any controller (`zero` trajectory dependence).
  - **Analytic margin trace (`m_torque_trace[k]` & `m_momentum_trace[k]`):** Across the Keplerian/IGRF-14 LVLH reference orbit (`dt_oracle_s = 1.0 s`), computes exact post-fault RW torque intervals (modeling locks, stuck torque, effectiveness scaling, bias clipping, Coulomb+stiction friction) and MTQ orthogonal-to-**B** torque intervals across `26` unit directions on `S^2`, compared against reference disturbances (GG, residual dipole, `extra_disturbance_body_nm`), `GG` envelope variation, and post-fault envelope damping torque demand; integrates external and stuck-wheel momentum impulses via trapezoidal rule against wheel momentum limits (`±6.0 N·m·s`) + MTQ unloading capacity + unavoidable initial rate/slew reserve; tracks time-averaged and minimum RW effective rank.
  - **Best-Case Finite-Horizon Trajectory Optimization Check (`_solve_best_case_trajectory_lp`):** Sparse `scipy.optimize.linprog` (`HiGHS`) over two horizons: (1) initial-to-deadline minimax recovery `[0, min(T_ep, t_onset + 80 s)]`, and (2) post-fault envelope-edge perturbation rejection `[eval_start, T_ep]` obeying linearized dynamics, true faulted actuator boxes, friction shrinkage, and hard momentum walls `[-h_max, +h_max]`.
  - **Labels & onset:** `controllable` (`m > 0.05`), `boundary` (`|m| <= 0.05`), `infeasible` (`m < -0.05`), plus sustained negative-margin onset `oracle_infeas_onset_s`. Works identically for 3-orthogonal and 4-pyramid RW geometries.
- **Backward-Compatible Evaluation Instrumentation ([`metrics.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/evaluation/metrics.py), [`runner.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/evaluation/runner.py)):**
  - Added `log_level: Literal["summary", "diagnostic", "full"]`, `v3_window_mode: bool`, and `compute_feasibility_oracle: bool` to `EpisodeRunner.run_episode(...)` (evaluating the oracle strictly off-loop — zero fields ever exposed to controllers).
  - Added `15` evaluation/telemetry fields to `EpisodeMetrics` (`oracle_label`, `oracle_margin`, `oracle_torque_margin`, `oracle_momentum_margin`, `oracle_time_avg_rw_rank`, `oracle_infeas_onset_s`, `m3_first_latch_time_s`, `m3_auth_infeas_latch_time_s`, `infeas_detection_latency_s`, `m3_entry_count`, `m3_fraction`, `rl_active_fraction`, `mean_rl_raw_norm_nm`, `max_rl_gated_norm_nm`, `rta_intervention_fraction`) and `authority_infeasible`, `oracle_margin_t` to `EpisodeStepRecord`.
  - Implemented `v3_window_mode=True` steady evaluation (`t >= max(40 s, fault_onset + 20 s)`) and post-recovery divergence check (`t >= fault_onset + recovery_time + 5 s`), keeping `v3_window_mode=False` bit-identical to `v2`.
- **Unit & Validation Suites:**
  - [`test_feasibility_oracle.py`](file:///E:/Education/Master/Final_Project/codes/v3/tests/feasibility/test_feasibility_oracle.py) (`5` tests: catalog feasible/infeasible agreement with LP, effectiveness/stuck/momentum monotonicity, zero controller dependence & zero leakage spy check, `v3_window_mode` + runner M3/oracle instrumentation, and 4-wheel pyramid generalization).
  - [`validate_feasibility_oracle.py`](file:///E:/Education/Master/Final_Project/codes/v3/scripts/validate_feasibility_oracle.py) (`E-31` clean-tree validation runner).

---

## 3. Files Created / Changed

- **Stage A (`a9bd6bf`):**
  - [`docs/research/DECISIONS.md`](file:///E:/Education/Master/Final_Project/docs/research/DECISIONS.md) (enacted `D-22` `in force`)
  - [`codes/v3/src/adcs/evaluation/feasibility.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/evaluation/feasibility.py)
  - [`codes/v3/src/adcs/evaluation/__init__.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/evaluation/__init__.py)
  - [`codes/v3/src/adcs/evaluation/metrics.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/evaluation/metrics.py)
  - [`codes/v3/src/adcs/evaluation/runner.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/evaluation/runner.py)
  - [`codes/v3/tests/feasibility/test_feasibility_oracle.py`](file:///E:/Education/Master/Final_Project/codes/v3/tests/feasibility/test_feasibility_oracle.py)
  - [`codes/v3/scripts/validate_feasibility_oracle.py`](file:///E:/Education/Master/Final_Project/codes/v3/scripts/validate_feasibility_oracle.py)
- **Stage B (`E-31` Validation, `AMEND-01`, Registry & Report):**
  - [`codes/v3/experiments/E031_p3_feasibility_validation/`](file:///E:/Education/Master/Final_Project/codes/v3/experiments/E031_p3_feasibility_validation/manifest.json) (`manifest.json`, `catalog_validation.csv`, `stratified_sweep_validation.csv`, `confusion_analytic_vs_lp.csv`, `confusion_v3_oracle_vs_v2_heuristic.csv`, `threshold_sensitivity.csv`)
  - [`codes/v3/RESEARCH_PROTOCOL_V3.md`](file:///E:/Education/Master/Final_Project/codes/v3/RESEARCH_PROTOCOL_V3.md) (filled `[PLACEHOLDER — P3_ORACLE_BAND]`)
  - [`codes/v3/PROTOCOL_AMENDMENTS.md`](file:///E:/Education/Master/Final_Project/codes/v3/PROTOCOL_AMENDMENTS.md) (`AMEND-01`)
  - [`docs/research/EXPERIMENT_REGISTRY.md`](file:///E:/Education/Master/Final_Project/docs/research/EXPERIMENT_REGISTRY.md) (`E-31`)
  - [`docs/research/PROGRESS_LOG.md`](file:///E:/Education/Master/Final_Project/docs/research/PROGRESS_LOG.md)
  - [`codes/v3/docs/agent_reports/V3_PHASE_3_REPORT.md`](file:///E:/Education/Master/Final_Project/codes/v3/docs/agent_reports/V3_PHASE_3_REPORT.md)

---

## 4. Exact Commands Run

1. **Clean-tree `E-31` validation on commit `a9bd6bf` (`task-676`, `236.08 s`):**
   ```powershell
   $env:PYTHONPATH = 'E:\Education\Master\Final_Project\codes\v3\src'
   python E:\Education\Master\Final_Project\codes\v3\scripts\validate_feasibility_oracle.py --out-dir E:\Education\Master\Final_Project\codes\v3\experiments\E031_p3_feasibility_validation --workers 4
   ```
2. **Protocol SHA-256, static, type, full pytest, and immutability verification (`task-692`):**
   ```powershell
   Get-FileHash -Algorithm SHA256 E:\Education\Master\Final_Project\codes\v3\RESEARCH_PROTOCOL_V3.md | Format-List
   python -m ruff check --no-cache E:\Education\Master\Final_Project\codes\v3\src E:\Education\Master\Final_Project\codes\v3\tests E:\Education\Master\Final_Project\codes\v3\scripts
   python -m mypy --config-file E:\Education\Master\Final_Project\codes\v3\pyproject.toml E:\Education\Master\Final_Project\codes\v3\src
   python -m pytest -v -p no:cacheprovider -c E:\Education\Master\Final_Project\codes\v3\pyproject.toml E:\Education\Master\Final_Project\codes\v3\tests
   git -C E:\Education\Master\Final_Project diff v2-final -- codes/v1 codes/v2
   ```

---

## 5. Tests & Exact Pass/Fail Counts

- **`RESEARCH_PROTOCOL_V3.md` SHA-256 (`AMEND-01`):** `8a24ded15ce87d65382a02348cfc779db206ab0e55d469b29850d5f3f0e0c859`
- **`ruff check --no-cache`:** **`All checks passed!`** (`RUFF_EXIT=0`)
- **`mypy`:** **`Success: no issues found in 54 source files`** (`MYPY_EXIT=0`)
- **`pytest`:** **`66 passed, 2 skipped`** in `587.20s (0:09:47)` (`PYTEST_EXIT=0`; `5/5` new feasibility oracle tests, `7/7` P1 tests, and `7/7` v2 parity regression tests passed; `2` skipped are live Basilisk tests in Python `3.14.6`)
- **`git diff v2-final -- codes/v1 codes/v2`:** **empty** (`V2DIFF_EXIT=0`)

---

## 6. Results (`E-31` / `E031_p3_feasibility_validation`, `DEV`)

### 6.1 Analytic Oracle vs Two-Horizon Sparse LP Confusion (`290` Dev Samples)

| Scope | `n` | Oracle Ctrl & LP Feas | Oracle Non-Ctrl & LP Infeas | Oracle Ctrl / LP Infeas | Oracle Non-Ctrl / LP Feas | Agreement |
|---|---:|---:|---:|---:|---:|---:|
| **`non_boundary_only` (`\|m\| > 0.05`)** | `286` | `199` | `87` | **`0`** | **`0`** | **`100.0%`** |
| `all_samples` (`4` boundary treated as non-ctrl) | `290` | `199` | `88` | `0` | `3` | `98.97%` |

- The `4` boundary samples (`strat_bias_eff_372`: `m = -0.0379, LP=False`; `strat_bias_eff_385`: `+0.0476, LP=True`; `strat_mom_407`: `+0.0025, LP=True`; `strat_mom_415`: `+0.0427, LP=True`) all match `sign(m) > 0 ⇔ lp_combined_feasible` (`290/290`).
- **Catalog validation (`170` samples):** All `13` controllable catalog scenarios × `10` seeds = `130/130 controllable`; all `4` infeasible (`S2_rw0_lock_val`, `S2_rw1_stuck_torque_test`, `S3_momentum_sat_val`, `S3_momentum_sat_test`) × `10` seeds = `40/40 infeasible`.
- **Stratified breakdown (`120` samples):** `eff_loss` (`24 ctrl / 1 inf`), `stuck_torque` (`20 inf`), `lock` (`5` windowed `ctrl` / `10` persistent `inf`), `bias_eff_combo` (`19 ctrl / 2 bnd / 9 inf`), `momentum_dist` (`21 ctrl / 2 bnd / 7 inf`).

### 6.2 Boundary Band `delta_b` Sensitivity (`threshold_sensitivity.csv`)

| `delta_b` | `n_controllable` | `n_boundary` (`%`) | `n_infeasible` | Non-Boundary LP Agreement |
|---:|---:|---:|---:|---:|
| `0.02` | `201` | `1` (`0.34%`) | `88` | `100.0%` |
| `0.04` | `201` | `2` (`0.69%`) | `87` | `100.0%` |
| **`0.05` (frozen `AMEND-01`)** | **`199`** | **`4` (`1.38%`)** | **`87`** | **`100.0%`** |
| `0.08` | `197` | `6` (`2.07%`) | `87` | `100.0%` |
| `0.10` | `195` | `9` (`3.10%`) | `86` | `100.0%` |

### 6.3 Closed-Loop `S0..S8` Test Anchors (`90` Dev Episodes on Seeds `210..214`)

- **P3 vs legacy `v2` label agreement:** `100.0%` (`90/90`).
- **`A7Z_eso` `M3` telemetry insight (`infeas_detection_latency_s`):** On `S2_rw1_stuck_torque_test`, `A7Z_eso` detects infeasibility cleanly at `+3.8 s .. +4.2 s` after `oracle_infeas_onset_s`. On `S0_nominal_test`, `2/5` dev seeds (`211, 212` = `40%`) falsely trigger `authority_infeasible`, and on `S3_momentum_sat_test` `M3` fires `-22.6..-29.6 s` *before* physical momentum saturation (`~44 s`), confirming that `supervisor.py:142` triggers on transient large-angle slew saturation (`V3-P5` target fix).

---

## 7. Decisions & Deviations

- **Enacted `D-22` (`in force`):** Researcher approved HITL Gate #1 (`RESEARCH_PROTOCOL_V3.md` `DRAFT v0` + continuous `P3 → P4 → P5 → P6` run to HITL Gate #2).
- **`AMEND-01`:** Filled `[PLACEHOLDER — P3_ORACLE_BAND]` in `RESEARCH_PROTOCOL_V3.md` (`delta_b = 0.05`).
- **Minor fix from initial P3 test run:** Fixed `rw_stuck_torque(0.0)` monotonicity test case (stuck at zero differs from un-faulted nominal) and expanded all-zero default `initial_wheel_momentum_nms` length `(3,)` cleanly to `(n_rw,)` in `feasibility.py` so 4-wheel configs work seamlessly.

---

## 8. Risks, Blockers, Open Questions

- No blockers remain for `V3-P4`.
- Open placeholders remaining strictly pre-freeze: `P4_REGION_BOUNDS`, `P6_RESIDUAL_BUDGET_AND_LYAPUNOV`, `P8_FROZEN_CANDIDATES`.
- Existing `supervisor.py:142` false-alarm bug on `S0`/`S3` transients is quantified by the new instrumentation and scheduled for `V3-P5` fix behind a v3 config flag.

---

## 9. Decision

**PROCEED to `V3-P4`** (Parameterized `FaultSpace`, disjoint `train/val/test_ID/test_OOD/stress/test_reserve` region partitions, cryptographic test-lock, and regional oracle label distribution).

---

## 10. Next Phase Bounded Task & Prerequisites (`V3-P4`)

- **Task (`AGENT_MISSION.md` §9 `V3-P4`):** Implement `codes/v3/src/adcs/faults/space.py` (`FaultSpace` with deterministic `random/sobol/lhs` sampling, stable `fault_sample_id` hashes, disjoint `train/val/test_ID/test_OOD/stress/test_reserve` partitions, quarantined `100..109` rejection, cryptographic §6.1 test-lock requiring `v3-protocol-freeze` tag + manifest hash + clean tree + `docs/research/TEST_UNLOCK.json` + one-shot `TEST_ACCESS_LOG.md`), fill `[PLACEHOLDER — P4_REGION_BOUNDS]` (`AMEND-02`), and report non-test oracle label distributions.
- **Prerequisite:** Clean commit of `V3-P3` Stage B on branch `v3`.
