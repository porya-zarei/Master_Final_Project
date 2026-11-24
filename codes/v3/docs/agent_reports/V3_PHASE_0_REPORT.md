# V3 Phase 0 Report — Audit, Freeze v2, Standalone Scaffold & D-20 Proposal

**Phase:** `V3-P0`  
**Status:** `COMPLETE` (awaiting HITL Gate #0 researcher sign-off)  
**Date:** `2026-11-24`  
**Branch / Freeze Tag:** Branch `v3` (branched from `master` tagged `v2-final` at `2d3e191`)

---

## 1. Status

`COMPLETE` — All V3-P0 deliverables are implemented, tested, and committed on branch `v3` with `codes/v1/` and `codes/v2/` untouched (`git diff v2-final -- codes/v1 codes/v2` empty). Execution pauses at **HITL Gate #0** per `AGENT_MISSION.md` §9, §13, and §19.

---

## 2. What Was Inspected / Implemented

- **Repository, Git & Environment Inspection:**
  - Verified clean `master` at `2d3e191`, created annotated tag `v2-final`, created branch `v3`, and committed 13 untracked reference PDFs in `papers/pdfs/` (`cbd89fd`).
  - Inspected `codes/v2/` source (`lqr.py`, `baselines.py`, `allocator.py`, `mekf.py`, `capability.py`, `gate.py`, `supervisor.py`, `symptoms.py`, `controller.py`, `policy.py`, `env.py`, `sac.py`, `runner.py`, `metrics.py`, `statistics.py`, `catalog.py`, `fast/backend.py`, `basilisk/backend.py`, `disturbances.py`, `config.py`, `run_phase9_10_experiments.py`), `spacecraft_config.yaml`, `configs/*.yaml`, `E001..E003` manifests and `analysis/*.csv`, and `docs/research/*.md`.
  - Audited host compute & software versions (`24` CPU cores, `15.4 GB` RAM with `~2.0 GB` available, Windows 11, Python `3.14.6`, PyTorch `2.12.1` CPU-only, NumPy `2.5.0`, SciPy `1.18.1`, Pandas `3.0.3`, Optuna `5.0.0`, Gymnasium `1.4.0`, pytest `9.2.0`, ruff `0.16.9`, `.venv_bsk` Python `3.11.15` + `Basilisk 2.12.2`; `mypy`, `cma`, `cvxpy` not installed).
- **Standalone `codes/v3/` Scaffold (`adcs-rl 0.2.0`):**
  - Moved `codes/v3/AGENT_MISSION_V3_FINAL.md` verbatim to `codes/v3/AGENT_MISSION.md` (SHA-256 `8c455027...`).
  - Copied `src/`, `configs/`, `tests/`, `scripts/`, `spacecraft_config.yaml` (byte-identical, SHA-256 `712d3eb7...`, `raw_hash = 00b08061...`), `CONTROL_ARCHITECTURE.md`, `RESEARCH_PROTOCOL.md`, `pyproject.toml`, `.gitignore`, and `docs/SIL_HIL_READINESS.md` from `codes/v2/` (omitting `experiments/`, `results/`, `.venv_bsk/`).
  - Bumped package version to `0.2.0` in `pyproject.toml`, `src/adcs/__init__.py`, `tests/unit/test_phase1_foundation.py`, and updated `codes/v3/README.md` for standalone 3-orthogonal-RW execution + read-only `.venv_bsk`.
- **Parity & Audit Deliverables:**
  - Verified bit-exact `A3_strong_classical` reproduction vs stored `E003` aggregates across 30 episodes (`S0, S4, S8` × seeds `100..109`).
  - Verified `0.000e+00` max discrepancy between `codes/v2` (`0.1.0`) and `codes/v3` (`0.2.0`) across 6 deterministic seed-100 episodes (`A3_S0`, `A3_S4`, `A3_S8`, `A7Z_lqr_S0`, `A7Z_lqr_S8`, `A7C_eso_S4`) and embedded golden values into standalone [`tests/regression/test_v2_parity_regression.py`](file:///E:/Education/Master/Final_Project/codes/v3/tests/regression/test_v2_parity_regression.py).
  - Authored [`codes/v3/docs/V3_AUDIT.md`](file:///E:/Education/Master/Final_Project/codes/v3/docs/V3_AUDIT.md) and appended `D-20` (`PROPOSED`) to [`docs/research/DECISIONS.md`](file:///E:/Education/Master/Final_Project/docs/research/DECISIONS.md) and updated [`docs/research/PROGRESS_LOG.md`](file:///E:/Education/Master/Final_Project/docs/research/PROGRESS_LOG.md).

---

## 3. Files Created / Changed

- **Created (`codes/v3/`):** Standalone copy of `codes/v2/` code, configs, tests, scripts (`80` files total), plus:
  - [`codes/v3/AGENT_MISSION.md`](file:///E:/Education/Master/Final_Project/codes/v3/AGENT_MISSION.md) (moved from `AGENT_MISSION_V3_FINAL.md`)
  - [`codes/v3/tests/regression/test_v2_parity_regression.py`](file:///E:/Education/Master/Final_Project/codes/v3/tests/regression/test_v2_parity_regression.py)
  - [`codes/v3/docs/V3_AUDIT.md`](file:///E:/Education/Master/Final_Project/codes/v3/docs/V3_AUDIT.md)
  - [`codes/v3/docs/agent_reports/V3_PHASE_0_REPORT.md`](file:///E:/Education/Master/Final_Project/codes/v3/docs/agent_reports/V3_PHASE_0_REPORT.md)
- **Modified in `codes/v3/`:** `pyproject.toml`, `src/adcs/__init__.py`, `tests/unit/test_phase1_foundation.py`, `README.md`.
- **Modified in `docs/research/`:** [`DECISIONS.md`](file:///E:/Education/Master/Final_Project/docs/research/DECISIONS.md) (`D-20` proposed), [`PROGRESS_LOG.md`](file:///E:/Education/Master/Final_Project/docs/research/PROGRESS_LOG.md).
- **Committed on branch `v3` (`cbd89fd`):** 13 user PDFs in `papers/pdfs/`.
- **Unmodified:** `codes/v1/`, `codes/v2/`, `CLAIMS_TABLE.md`, `EXPERIMENT_REGISTRY.md`, `MASTER_ROADMAP.md`, root `README.md` (outer claims/registry/doc updates deferred until HITL #0 sign-off on `D-20`).

---

## 4. Exact Commands Run

1. `codes/v2` verification (`task-63`):
   - `python -m ruff check --no-cache src tests scripts`
   - `python -m pytest -q -p no:cacheprovider`
   - `.venv_bsk\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/integration/test_phase3_basilisk.py`
2. `codes/v2` E003 determinism check (`task-138`):
   - `A3_strong_classical` across `S0_nominal_test`, `S4_rw_bias_stiction_test`, `S8_combined_rw_sensor_test` × seeds `100..109` vs `E003/analysis/summary_test_by_category.csv`.
3. Git freeze & PDF commit:
   - `git tag -a v2-final 2d3e191 -m "Freeze CCR v2 baseline (codes/v2 + archived codes/v1) prior to v3"`
   - `git checkout -b v3`
   - `git add papers/pdfs/; git commit -m "Add reference literature PDFs in papers/pdfs/"`
4. Cross-version parity (`task-211`):
   - Subprocess comparison of `codes/v2` (`0.1.0`) vs `codes/v3` (`0.2.0`) across 6 deterministic seed-100 episodes (`A3_S0`, `A3_S4`, `A3_S8`, `A7Z_lqr_S0`, `A7Z_lqr_S8`, `A7C_eso_S4`).
5. `codes/v3` full verification (`task-260`) & tool check:
   - `python -m mypy --version`
   - `python -m ruff check --no-cache src tests scripts`
   - `python -m pytest -v -p no:cacheprovider`
   - `..\v2\.venv_bsk\Scripts\python.exe -c "import sys; sys.path.insert(0, 'src'); import adcs; print('BSK_ADCS:', adcs.__file__, adcs.__version__)"`
   - `..\v2\.venv_bsk\Scripts\python.exe -m pytest -v -p no:cacheprovider tests/integration/test_phase3_basilisk.py`

---

## 5. Tests and Exact Pass / Fail Counts

| Target | Command / Scope | Outcome |
|---|---|---|
| `codes/v2` (`0.1.0`) | `ruff check --no-cache src tests scripts` | **All checks passed!** |
| `codes/v2` (`0.1.0`) | `pytest -q -p no:cacheprovider` (Python `3.14.6`) | **`47 passed, 2 skipped`** (`339.10 s`) |
| `codes/v2` (`.venv_bsk`) | `pytest -q -p no:cacheprovider tests/integration/test_phase3_basilisk.py` (`Basilisk 2.12.2`) | **`5 passed`** (`52.97 s`) |
| `codes/v3` (`0.2.0`) | `ruff check --no-cache src tests scripts` | **All checks passed!** |
| `codes/v3` (`0.2.0`) | `pytest -v -p no:cacheprovider` (Python `3.14.6`) | **`54 passed, 2 skipped`** (`250.57 s`, includes 7 new §6.8 parity tests) |
| `codes/v3` (`.venv_bsk`) | `..\v2\.venv_bsk\Scripts\python.exe` import check + `tests/integration/test_phase3_basilisk.py` | Loaded `codes\v3\src\adcs\__init__.py` (`0.2.0`); **`5 passed`** (`49.86 s`) |
| `mypy` check | `python -m mypy --version` | Not installed (`No module named mypy`) |

---

## 6. Results & Key Audit Findings

- **E003 Reproducibility (`task-138`, 30 `A3_strong_classical` episodes vs stored `summary_test_by_category.csv`):**
  - `S0_nominal_test`: mean `0.1414804738828349°` (diff `2.776e-17`), median `0.1443980994293986°` (diff `2.776e-17`), effort diff `2.220e-16`.
  - `S4_rw_bias_stiction_test`: mean `0.4903597308818782°` (`0.000e+00`), median `0.4851745196070226°` (`0.000e+00`), effort diff `0.000e+00`.
  - `S8_combined_rw_sensor_test`: mean `0.4036881825081357°` (`5.551e-17`), median `0.1660920664049378°` (`0.000e+00`), effort diff `0.000e+00`.
- **`v2` vs `v3` Cross-Version Parity (`task-211`, 6 seed-100 episodes):** `OVERALL_MAX_DIFF = 0.000e+00`.
- **Critical Discrepancies Resolved (`V3_AUDIT.md` §4 & §7):**
  1. **RW count:** Plant evaluated in `E001..E003` has **3 orthogonal RWs** (`spacecraft_config.yaml:70-73`), not 4-wheel pyramid as stated in `README.md:13`, `D-15`, `MASTER_ROADMAP.md:16`, `PROGRESS_LOG.md:12`, `PROJECT_BRIEF.md:2`.
  2. **Clean-trained semantics (`W14`):** `env.py:186-215` gives BOTH actor and critic noiseless truth states, AND `run_phase9_10_experiments.py:132-145` disables the entire `rho·alpha·G` gate + supervisor during training while deploying gated.
  3. **`C-16` false aero/SRP claim:** `disturbances.py` implements only gravity gradient + residual dipole; aero/SRP are unimplemented no-ops (`enabled: false`).
  4. **`C-21` overstated Basilisk scope:** `test_phase3_basilisk.py` only tested `A3_strong_classical` under centered dipole (`tau_c=0`), never `A7_ccr_v2_full` or degree-13 IGRF-14.
  5. **False-positive `M3` infeasibility latch on healthy `S0` (`task-211`):** `A7Z_lqr_S0` (`S0_nominal_test`, `seed=100`) and `A7Z_lqr_S8` returned `physically_infeasible=False` yet **`infeasibility_detected=True`** due to transient slew torque-request excess (`0.45 N·m` vs `0.15 N·m` box) tripping `supervisor.py:142` (`deficit > 0.35` for 12 steps).
  6. **Missing E003 checkpoints / `raw_episodes.csv`:** Only `manifest.json` and `analysis/*.csv` exist under `codes/v2/experiments/E00{1,2,3}_*/`.
  7. **Unused/drifted YAML configs:** `configs/{ccr_v2,controller_classical,sensors}.yaml` are never loaded by code.

---

## 7. Decisions and Deviations

- **`D-20` (`PROPOSED`, awaiting HITL #0):** Proposes reclassifying `E-29` (`E003`) to `PARTIAL` (design-informing; `54/90` test overlap `100..105`; `git_dirty: true`; `n_train = 3`), downgrading `C-09, C-13, C-19, C-20, C-22` to `PARTIAL`, narrowing `C-16` and `C-21` to `PARTIAL` with corrected scope, and issuing a 3-orthogonal-RW doc erratum for `D-15` and outer docs.
- **No deviations from V3-P0 plan**; User choices A1–A4 followed verbatim.

---

## 8. Risks, Blockers & Open Questions

1. **Missing E003 Policy Checkpoints (Blocker for zero-training P1):** V3-P1 (`AGENT_MISSION.md:210`) assumes existing E003 policies exist on disk. If user has no backup of `checkpoints/`, P1 (`E-30`) must retrain dev-seed v2-config policies before running the `A7` vs `A7Z`/`A7R` diagnostic.
2. **Low Available Host RAM (`~2.0 GB` free / 15.4 GB total):** Must pin `OMP_NUM_THREADS=1` / `OPENBLAS_NUM_THREADS=1` / `MKL_NUM_THREADS=1` and limit worker pools to avoid Windows commit-limit crashes.
3. **`S0` False-Alarm `M3` Bug (`supervisor.py:142`):** Must be addressed in P3/P5 before H5 infeasibility evaluation.
4. **Optional Tooling (`mypy`, `cma`, `cvxpy`):** `mypy` is absent in Python `3.14.6`; `cma` and `cvxpy` (useful later in P3/P7) are also absent (though `scipy` + `optuna 5.0.0` are installed).

---

## 9. Decision

**STOP at HITL Gate #0** per `AGENT_MISSION.md` §13 and §19. Do not proceed to `V3-P1` until researcher confirms:
1. Approval of `D-20` (`E-29` & `C-09, C-13, C-16, C-19, C-20, C-21, C-22` reclassifications + `D-15` 3-RW doc sync).
2. Whether E003 policy checkpoints exist externally or P1 should retrain dev-seed v2-config policies.
3. Whether to install `mypy` or rely on `ruff` + `pytest`.

---

## 10. Next Phase (`V3-P1`) Bounded Task & Prerequisites

- **Prerequisites:** HITL Gate #0 sign-off (`D-20` applied to `CLAIMS_TABLE.md`, `EXPERIMENT_REGISTRY.md`, `DECISIONS.md`, and root docs) + resolution of P1 policy source (backup checkpoints vs fresh dev-seed training).
- **Bounded Task (`V3-P1`):** Implement `A7Z_zero_residual` and `A7R_random_residual` config flags; evaluate `A3`, `A7_ccr_v2_eso`, `A7Z` (ESO & LQR), `A7_ccr_v2_full`, `Abl_A7_clean_trained`, `A7R` on `S0..S8` with disjoint dev seeds (never `100..109`); register as `E-30` (`DEV`); select provisional narrative branch (§1.3).
