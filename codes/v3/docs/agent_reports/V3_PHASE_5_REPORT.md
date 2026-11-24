# V3 Phase 5 Report — Arms, Published Baselines (`A8`, `A9`), Physics `M3` Fix & `E-33` (`AMEND-03`)

**Phase:** `V3-P5`  
**Status:** `COMPLETE`  
**Date:** `2026-11-24`  
**Registry ID / Amendment ID:** `E-33` (`VALID (DEV)`) / `AMEND-03`  
**Branch / Clean Code Commits:** `v3` (`4a26c98` Stage A code/tests, `d8ed35c` `tune_and_benchmark_p5.py` clean `E-33` base, `git_dirty: false`)

---

## 1. Status

`COMPLETE` — Implemented all `17` v3 protocol arms behind a unified factory [`arms.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/arms.py), published adaptive sliding-mode FTC baseline [`aftc.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/classical/aftc.py) (`A8_aftc`), CBF-QP + Simplex Run-Time Assurance filter [`rta.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/safety/rta.py) (`A9_rl_rta`), physics-grounded v3 `M3` infeasibility detection ([`symptoms.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/supervisor/symptoms.py), [`supervisor.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/supervisor/supervisor.py)), nadir-frame momentum fix [`AMEND-03`](file:///E:/Education/Master/Final_Project/codes/v3/PROTOCOL_AMENDMENTS.md) in [`feasibility.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/evaluation/feasibility.py), verified `21`-entry bibliography [`REFERENCES_V3.md`](file:///E:/Education/Master/Final_Project/docs/research/REFERENCES_V3.md), [`BASELINES_V3.md`](file:///E:/Education/Master/Final_Project/codes/v3/docs/BASELINES_V3.md) with signed Fairness Checklist, and executed `E-33` (`3,640` dev/`val` episodes, `git_dirty: false`). Locked `A8_aftc = c10_lam22_fast`, verified `ruff` (`0` errors), `mypy` (`0` errors across `58` files), full `pytest` (**`84 passed, 2 skipped`**, `589.59 s`), and empty `v2-final` diff. Ready to proceed directly to **`V3-P6`**.

---

## 2. What Was Implemented

- **Unified 17-Arm Factory (`arms.py`):** `V3_ARM_SPECS` and `build_v3_arm` instantiate all `7` main arms, `A7R`, `5` single-factor runtime ablations, `2` structural training ablations, and `2` `A10` candidates on identical `MEKF`, `OnlineCapabilityEstimator`, `ObservationBuilder`, and `default_cap_alloc` (`A6_rl_oracle_gate` tagged `deployable=False`).
- **`A8_aftc` (`classical/aftc.py`):** Rigid-body adaptive sliding-mode FTC (Xiao, Hu & Zhang 2012, DOI `10.1109/TCST.2011.2169796`; Cai, Liao & Song 2008, DOI `10.2514/1.31158`) with `phi_sat` (`0.08 rad/s`), analytical `phi_dot`, conditional `sigma`-modified `d_hat` and `kappa` adaptation, boundary-layer `tanh(s/phi_s)`, anti-windup saturation masking, star-tracker dropout leakage, shared `cap_alloc`, and dead-wheel MTQ fallback.
- **`A9_rl_rta` (`safety/rta.py`):** Minimum-norm CBF-QP (Boyle–Dykstra projection + exact backup-segment ray-clamp `<= 1e-13`) + Simplex switch (Ames et al. 2017; Hobbs et al. 2023; McQuinn et al. 2024; Sha 2001) enforcing Lyapunov sublevel barrier (`c_max`, provisional `6°` until `V3-P6`), rate barrier (`0.095 rad/s`), and per-wheel momentum barriers (`0.92 * h_max`), exposing identical SAC training hooks as `CCRController`.
- **Physics `M3` Fix (`symptoms.py`, `supervisor.py`, `controller.py`, `metrics.py`, `runner.py`):** Opt-in `use_v3_physics_infeasibility=True` flag (`False` preserves `v2` parity) computing inertial total angular momentum conservation (`H_tot_I` over `8–10 s`), decoupled signed torque/momentum margins, nominal RW singular value (`0.08`), dual fast/momentum vs `26 s` (`130`-step) wall persistence timers, and slow-EMA continuous `infeasibility_score` (`max_infeasibility_score` telemetry).
- **`AMEND-03` (`feasibility.py`):** Projected `h_init` and `J·omega0` through `R_RB(quat_from_rotvec(theta_vec0))` into the nadir frame before cumulative momentum-budget & LP checks (`E-31` re-verified at `286/286 = 100.00%`).
- **Tests (`test_v3_arms_and_baselines.py`) & Benchmark (`tune_and_benchmark_p5.py`):** Added `8` targeted tests covering all `17` arms, `A7Z == A3` bit-identity (`<= 1e-15`), `A7R` gate clamping/M3 zeroing, `200`-state `A9` barrier + Simplex + `S3` closed-loop logging, `16`-arm zero-oracle-leakage, `A8_aftc` competence, and `M3` `S0/S2/S3` guarantees.

---

## 3. Files Created / Changed

- **Stage A (`4a26c98`, `d8ed35c`):**
  - [`codes/v3/src/adcs/control/classical/aftc.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/classical/aftc.py) & [`classical/__init__.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/classical/__init__.py)
  - [`codes/v3/src/adcs/control/safety/rta.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/safety/rta.py) & [`safety/__init__.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/safety/__init__.py)
  - [`codes/v3/src/adcs/control/arms.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/arms.py) & [`control/__init__.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/__init__.py)
  - [`codes/v3/src/adcs/control/supervisor/symptoms.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/supervisor/symptoms.py) & [`supervisor.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/supervisor/supervisor.py)
  - [`codes/v3/src/adcs/control/residual_rl/controller.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/residual_rl/controller.py)
  - [`codes/v3/src/adcs/evaluation/feasibility.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/evaluation/feasibility.py), [`metrics.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/evaluation/metrics.py) & [`runner.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/evaluation/runner.py)
  - [`codes/v3/tests/arms/test_v3_arms_and_baselines.py`](file:///E:/Education/Master/Final_Project/codes/v3/tests/arms/test_v3_arms_and_baselines.py)
  - [`codes/v3/scripts/tune_and_benchmark_p5.py`](file:///E:/Education/Master/Final_Project/codes/v3/scripts/tune_and_benchmark_p5.py)
- **Stage B (`E-33`, Locked Config, Docs & Registry):**
  - [`codes/v3/experiments/E033_p5_baselines_and_m3/`](file:///E:/Education/Master/Final_Project/codes/v3/experiments/E033_p5_baselines_and_m3/manifest.json) (`manifest.json`, `metrics/raw_episodes.csv`, `analysis/*.csv`, `analysis/aftc_selected_config.json`, `analysis/m3_h5_dev_audit.json`)
  - [`codes/v3/src/adcs/control/arms.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/arms.py) (`DEFAULT_TUNED_AFTC_CONFIG` locked to `c10_lam22_fast`)
  - [`docs/research/REFERENCES_V3.md`](file:///E:/Education/Master/Final_Project/docs/research/REFERENCES_V3.md)
  - [`codes/v3/docs/BASELINES_V3.md`](file:///E:/Education/Master/Final_Project/codes/v3/docs/BASELINES_V3.md)
  - [`codes/v3/RESEARCH_PROTOCOL_V3.md`](file:///E:/Education/Master/Final_Project/codes/v3/RESEARCH_PROTOCOL_V3.md) & [`codes/v3/PROTOCOL_AMENDMENTS.md`](file:///E:/Education/Master/Final_Project/codes/v3/PROTOCOL_AMENDMENTS.md) (`AMEND-03`)
  - [`docs/research/EXPERIMENT_REGISTRY.md`](file:///E:/Education/Master/Final_Project/docs/research/EXPERIMENT_REGISTRY.md) (`E-33`) & [`docs/research/PROGRESS_LOG.md`](file:///E:/Education/Master/Final_Project/docs/research/PROGRESS_LOG.md)
  - [`codes/v3/docs/agent_reports/V3_PHASE_5_REPORT.md`](file:///E:/Education/Master/Final_Project/codes/v3/docs/agent_reports/V3_PHASE_5_REPORT.md)

---

## 4. Exact Commands Run

1. **Clean-tree `E-33` campaign on commit `d8ed35c` (`task-1245`, `2,900.97 s`):**
   ```powershell
   $env:PYTHONPATH = 'E:\Education\Master\Final_Project\codes\v3\src'; $env:OMP_NUM_THREADS='1'; $env:OPENBLAS_NUM_THREADS='1'; $env:MKL_NUM_THREADS='1'
   python E:\Education\Master\Final_Project\codes\v3\scripts\tune_and_benchmark_p5.py --out-dir E:\Education\Master\Final_Project\codes\v3\experiments\E033_p5_baselines_and_m3 --workers 10
   ```
2. **Protocol SHA-256, lint, type-check, full test suite, and immutability diff (`task-1275`):**
   ```powershell
   Get-FileHash -Algorithm SHA256 E:\Education\Master\Final_Project\codes\v3\RESEARCH_PROTOCOL_V3.md | Format-List
   python -m ruff check --no-cache E:\Education\Master\Final_Project\codes\v3
   python -m mypy --config-file E:\Education\Master\Final_Project\codes\v3\pyproject.toml E:\Education\Master\Final_Project\codes\v3\src
   python -m pytest -v -p no:cacheprovider -c E:\Education\Master\Final_Project\codes\v3\pyproject.toml E:\Education\Master\Final_Project\codes\v3\tests
   git -C E:\Education\Master\Final_Project diff v2-final -- codes/v1 codes/v2
   ```

---

## 5. Tests & Exact Pass/Fail Counts

- **`RESEARCH_PROTOCOL_V3.md` SHA-256 (`AMEND-03`):** `f7d23feecce22672d39f4cb1e03fada78063d453977c78ddce50ed75258f866c`
- **`ruff check --no-cache`:** **`All checks passed!`** (exit `0`)
- **`mypy`:** **`Success: no issues found in 58 source files`** (exit `0`)
- **Full `pytest`:** **`84 passed, 2 skipped`** in **`589.59s (0:09:49)`** (exit `0`; `8/8` new P5 arm/baseline/leakage/RTA/M3 tests pass; `6/6` v2 parity regression tests pass; `2` skipped are `.venv_bsk` Basilisk tests in Python `3.14.6`)
- **`git diff v2-final -- codes/v1 codes/v2`:** **empty** (exit `0`)

---

## 6. Results (`E-33`, `3,640` Dev/Val Episodes, `git_dirty: false`)

- **`A8_aftc` `val` Tuning (`n = 60` × `12` configs + `A3`):** `c10_lam22_fast` selected cleanly (`0.00%` LoC, `GMR_vs_A3 = 0.721`, `RMST = 3.95 s` vs `5.86 s`, `RMS med = 0.0306°`, `p95 = 0.193°`, `4.449 N·m·s` RW effort vs `3.104 N·m·s`).
- **`S0..S8` & `val` Benchmark (smoke policy `E030/seed_42`):** `A8_aftc` achieves `0.0%` LoC (`0.0397°` / `0.0322°` med, `GMR = 0.548` / `0.785`); `A10_ccr_v3` & `A7R` hold `0.0%` controllable LoC (`130/130`); `A7Z == A3` (`GMR = 1.000`, `0.0%` LoC); ungated `A4` (`73.3%` `val` LoC) and provisional-`c_max=6°` `A9_rl_rta` (`66.7%` `val` LoC, `21.6–30.2%` RTA intervention) motivate P6 `(P, c)` tightening + P8 training.
- **`M3` H5 Dev Audit:** `S0` FA = **`0.0%` (`0/10`)**; `val` ctrl FA = **`0.0%` (`0/60`)**; `S2/S3` det = **`100.0%` (`30/30`)**; `val` infeasible det = **`100.0%` (`30/30`)** at **`4.00 s` median / `13.48 s` p95** latency; `val` boundary ROC-AUC = **`0.8133`** (`15` neg / `15` pos).

---

## 7. Decisions & Deviations

- **`AMEND-03`:** Refined `PhysicalFeasibilityOracle` to rotate initial wheel & rate momentum through `R_RB(q_pert)` into nadir frame before momentum-budget/LP checks (`286/286 = 100.00%` post-fix `E-31` concordance).
- **Deviation (`tune_and_benchmark_p5.py`):** Fixed `"S7_inertia_mismatch_test"` catalog key typo and added per-worker caching (`_init_worker`, commit `d8ed35c`) before clean `E-33` execution.

---

## 8. Risks, Blockers, Open Questions

- Zero blockers for `V3-P6`. Next open pre-freeze items: `P6_RESIDUAL_BUDGET_AND_LYAPUNOV` (bounded-influence derivation + `eps_g` decision + tight `(P, c)` for `A9_rl_rta`) and `P8_FROZEN_CANDIDATES`.

---

## 9. Decision

**PROCEED to `V3-P6`** (Bounded-Influence Theory, Numerical Verification & Lyapunov Sublevel Set -> **HITL Gate #2**).

---

## 10. Next Phase Bounded Task & Prerequisites (`V3-P6`)

- **Task (`AGENT_MISSION.md` §9 `V3-P6`):** Derive local/practical ISS bounded-influence theory for the actual LQR+ESO+`cap_alloc`+gate+supervisor code (`docs/THEORY_BOUNDED_INFLUENCE.md`), implement `scripts/verify_bounded_influence.py` (`E-34`), propose `eps_g` budget decision & tight `(P, c)` for `A9_rl_rta`, fill `[PLACEHOLDER — P6_RESIDUAL_BUDGET_AND_LYAPUNOV]` (`AMEND-04`), draft `C-24+` claims, commit cleanly, and **PAUSE at HITL Gate #2**.
- **Prerequisite:** Clean commit of `V3-P5` Stage B on branch `v3`.
