# V3 Phase 4 Report — Parameterized Fault Space, Disjoint Regions & Cryptographic Test-Lock (`E-32`, `AMEND-02`)

**Phase:** `V3-P4`  
**Status:** `COMPLETE`  
**Date:** `2026-11-24`  
**Registry ID / Amendment ID:** `E-32` (`VALID (DEV)`) / `AMEND-02`  
**Branch / Audit Commit:** `v3` (`fb0eb29` Stage A, `8dfaef9` audit script parallel fix, `git_dirty: false`)

---

## 1. Status

`COMPLETE` — Implemented the 18-dimensional parameterized fault space [`space.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/faults/space.py), researcher unlock helper [`unlock_test.py`](file:///E:/Education/Master/Final_Project/codes/v3/scripts/unlock_test.py), and [`TEST_ACCESS_LOG.md`](file:///E:/Education/Master/Final_Project/docs/research/TEST_ACCESS_LOG.md); passed `ruff` (`0` errors), `mypy` (`0` errors across `55` source files), and full `pytest` (**`76 passed, 2 skipped`**, including `5/5` fault-space tests and `5/5` isolated temp-repo cryptographic test-lock tests); ran **`E-32`** (`4,000` dev-seed oracle audits, `git_dirty: false`, `90.09 s`); documented [`FAULT_REGION_MAP_V3.md`](file:///E:/Education/Master/Final_Project/codes/v3/docs/FAULT_REGION_MAP_V3.md); filled `[PLACEHOLDER — P4_REGION_BOUNDS]` in [`RESEARCH_PROTOCOL_V3.md`](file:///E:/Education/Master/Final_Project/codes/v3/RESEARCH_PROTOCOL_V3.md) (`AMEND-02`); and verified `v1/v2` immutability. Ready to proceed directly to **`V3-P5`**.

---

## 2. What Was Implemented

- **Parameterized `FaultSpace` & `FaultSample` ([`space.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/faults/space.py)):**
  - Maps `u ∈ [0, 1]^18` deterministically under `random`, `sobol` (`scipy.stats.qmc.Sobol`), or `lhs` (`LatinHypercube`) to `FaultSample` (`fault_sample_id` SHA-256) and `160.0 s` `ScenarioSpec` across `7` strata (`nominal`, `bias_stiction`, `partial_eff`, `combined`, `mismatch`, `hard_infeas_probe`, `mixed`).
  - Supports abrupt/ramped severity, persistent/windowed/intermittent durations, distinct multi-wheel placement for `combined` faults (plus second-fault transitions & star-tracker dropout), and 4 boundary-crossing sub-families in `hard_infeas_probe`.
  - Strictly partitions parameter bounds across `train`/`test_ID`, `val`, `test_OOD` (including held-out primary wheel `{2}` and `3`-fault `combined`), `stress`, and `test_reserve`, with quarantined `100..109` and cross-region seed rejection.
- **Cryptographic §6.1 Test-Lock (`TestLockGuard` + [`unlock_test.py`](file:///E:/Education/Master/Final_Project/codes/v3/scripts/unlock_test.py)):**
  - Blocks `sample("test_ID" | "test_OOD" | "stress" | "test_reserve")` unless git tag `v3-protocol-freeze` exists, working tree is clean (ignoring only `TEST_UNLOCK.json` & `TEST_ACCESS_LOG.md`), `freeze_manifest_hashes` SHA-256 digests match disk bytes, `TEST_UNLOCK.json` registers non-empty `candidates`, `test_reserve` carries `reserve_amendment_id`, and `(candidate_set_id, region)` has zero prior rows in [`TEST_ACCESS_LOG.md`](file:///E:/Education/Master/Final_Project/docs/research/TEST_ACCESS_LOG.md) (one-shot lock).
- **Tests & Audit Script:**
  - [`test_fault_space.py`](file:///E:/Education/Master/Final_Project/codes/v3/tests/faultspace/test_fault_space.py) (`5` tests: determinism across all 3 methods, quarantined/cross-region seed rejection, strict disjointness & inertia triangle inequality, `FaultInjector` + oracle export across all 6 concrete strata, and direct `decode_unit_vector` check).
  - [`test_test_lock.py`](file:///E:/Education/Master/Final_Project/codes/v3/tests/integrity/test_test_lock.py) (`5` isolated temp-repo tests: locked refusal, missing/tampered freeze tag & SHA-256 rejection, dirty-tree rejection, single-shot logging & second-access refusal with backtick-safe log parsing, `test_reserve` amendment requirement).
  - [`audit_fault_space.py`](file:///E:/Education/Master/Final_Project/codes/v3/scripts/audit_fault_space.py) (`E-32` dev-seed distribution audit + `region_map.png`).

---

## 3. Files Created / Changed

- **Stage A (`fb0eb29`, `8dfaef9`):**
  - [`codes/v3/src/adcs/faults/space.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/faults/space.py)
  - [`codes/v3/src/adcs/faults/__init__.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/faults/__init__.py)
  - [`codes/v3/scripts/unlock_test.py`](file:///E:/Education/Master/Final_Project/codes/v3/scripts/unlock_test.py)
  - [`codes/v3/scripts/audit_fault_space.py`](file:///E:/Education/Master/Final_Project/codes/v3/scripts/audit_fault_space.py)
  - [`codes/v3/tests/faultspace/test_fault_space.py`](file:///E:/Education/Master/Final_Project/codes/v3/tests/faultspace/test_fault_space.py)
  - [`codes/v3/tests/integrity/test_test_lock.py`](file:///E:/Education/Master/Final_Project/codes/v3/tests/integrity/test_test_lock.py)
  - [`docs/research/TEST_ACCESS_LOG.md`](file:///E:/Education/Master/Final_Project/docs/research/TEST_ACCESS_LOG.md)
- **Stage B (`E-32` Audit, `AMEND-02`, Docs & Report):**
  - [`codes/v3/experiments/E032_p4_fault_space_audit/`](file:///E:/Education/Master/Final_Project/codes/v3/experiments/E032_p4_fault_space_audit/manifest.json) (`manifest.json`, `region_label_distribution.csv`, `region_bounds.json`, `region_map.png`)
  - [`codes/v3/docs/FAULT_REGION_MAP_V3.md`](file:///E:/Education/Master/Final_Project/codes/v3/docs/FAULT_REGION_MAP_V3.md)
  - [`codes/v3/RESEARCH_PROTOCOL_V3.md`](file:///E:/Education/Master/Final_Project/codes/v3/RESEARCH_PROTOCOL_V3.md) (filled `[PLACEHOLDER — P4_REGION_BOUNDS]`)
  - [`codes/v3/PROTOCOL_AMENDMENTS.md`](file:///E:/Education/Master/Final_Project/codes/v3/PROTOCOL_AMENDMENTS.md) (`AMEND-02`)
  - [`docs/research/EXPERIMENT_REGISTRY.md`](file:///E:/Education/Master/Final_Project/docs/research/EXPERIMENT_REGISTRY.md) (`E-32`)
  - [`docs/research/PROGRESS_LOG.md`](file:///E:/Education/Master/Final_Project/docs/research/PROGRESS_LOG.md)
  - [`codes/v3/docs/agent_reports/V3_PHASE_4_REPORT.md`](file:///E:/Education/Master/Final_Project/codes/v3/docs/agent_reports/V3_PHASE_4_REPORT.md)

---

## 4. Exact Commands Run

1. **Clean-tree `E-32` audit on commit `8dfaef9` (`task-787`, `90.09 s`):**
   ```powershell
   $env:PYTHONPATH = 'E:\Education\Master\Final_Project\codes\v3\src'
   python E:\Education\Master\Final_Project\codes\v3\scripts\audit_fault_space.py --out-dir E:\Education\Master\Final_Project\codes\v3\experiments\E032_p4_fault_space_audit --workers 4
   ```
2. **Protocol SHA-256, static, type, full pytest, and immutability verification (`task-800`):**
   ```powershell
   Get-FileHash -Algorithm SHA256 E:\Education\Master\Final_Project\codes\v3\RESEARCH_PROTOCOL_V3.md | Format-List
   python -m ruff check --no-cache E:\Education\Master\Final_Project\codes\v3\src E:\Education\Master\Final_Project\codes\v3\tests E:\Education\Master\Final_Project\codes\v3\scripts
   python -m mypy --config-file E:\Education\Master\Final_Project\codes\v3\pyproject.toml E:\Education\Master\Final_Project\codes\v3\src
   python -m pytest -v -p no:cacheprovider -c E:\Education\Master\Final_Project\codes\v3\pyproject.toml E:\Education\Master\Final_Project\codes\v3\tests
   git -C E:\Education\Master\Final_Project diff v2-final -- codes/v1 codes/v2
   ```

---

## 5. Tests & Exact Pass/Fail Counts

- **`RESEARCH_PROTOCOL_V3.md` SHA-256 (`AMEND-02`):** `eb66af05f5bceeeb25f57e66569c19474fbf9e8335d4d9ff5cee57f650adb546`
- **`ruff check --no-cache`:** **`All checks passed!`** (`RUFF_EXIT=0`)
- **`mypy`:** **`Success: no issues found in 55 source files`** (`MYPY_EXIT=0`)
- **`pytest`:** **`76 passed, 2 skipped`** in `677.78s (0:11:17)` (`PYTEST_EXIT=0`; all `10/10` P4 faultspace + test-lock tests, all `5/5` P3 oracle tests, all `7/7` P1 tests, and all `7/7` v2 parity regression tests passed; `2` skipped are live Basilisk tests in Python `3.14.6`)
- **`git diff v2-final -- codes/v1 codes/v2`:** **empty** (`V2DIFF_EXIT=0`)

---

## 6. Results (`E-32`, `4,000` Dev-Seed Oracle Checks)

- **Controllable strata (`nominal`, `bias_stiction`, `partial_eff`, `combined`, `mismatch`, `5×100` per region):** **`100.0%` (`500/500`)** controllable across ALL five regions (`train`, `val`, `test_ID`, `test_OOD`, `stress`).
- **`hard_infeas_probe` (`100` per region, `ctrl / bnd / inf`):** `train` & `test_ID` (`21% / 23% / 56%`), `val` (`19% / 25% / 56%`), `test_OOD` (`16% / 29% / 55%`), `stress` (`14% / 30% / 56%`).
- **`mixed` (`200` per region):** `91.5% / 2.5% / 6.0%` (`train, val, test_ID, test_OOD`), `91.0% / 3.0% / 6.0%` (`stress`), with smooth monotone median margin progression `+0.712 → +0.437 → +0.297 → +0.167`.

---

## 7. Decisions & Deviations

- **`AMEND-02`:** Filled `[PLACEHOLDER — P4_REGION_BOUNDS]` in `RESEARCH_PROTOCOL_V3.md` strictly using zero test-region simulations.
- **Pre-commit bugfixes caught by P4 unit tests:** (1) `_run_git` `.strip()` trimmed leading space on first `git status --porcelain` line (`' M '` -> `'M '`), resolved by `.rstrip("\r\n")`; (2) `_read_logged_pairs` stripped markdown backticks `` ` `` before comparing `(candidate_set_id, region)` for one-shot enforcement; (3) updated `Axes.boxplot(..., tick_labels=...)` for Matplotlib `3.11.2` and parallelized `audit_fault_space.py` (`4` workers, `240s -> 90.09s`).

---

## 8. Risks, Blockers, Open Questions

- Zero blockers remain for `V3-P5`.
- Remaining open protocol placeholders strictly pre-freeze: `P6_RESIDUAL_BUDGET_AND_LYAPUNOV`, `P8_FROZEN_CANDIDATES`.

---

## 9. Decision

**PROCEED to `V3-P5`** (Verified literature baseline `A8_aftc`, RTA/CBF safety filter `A9_rl_rta`, `M3` false-alarm supervisor fix behind v3 flag, fairness checklist, and `REFERENCES_V3.md`).

---

## 10. Next Phase Bounded Task & Prerequisites (`V3-P5`)

- **Task (`AGENT_MISSION.md` §9 `V3-P5`):** Research/verify real DOIs in `papers/pdfs/` + literature for `A8_aftc` & `A9_rl_rta` (`docs/research/REFERENCES_V3.md`), implement `src/adcs/control/classical/aftc.py` and `src/adcs/control/safety/rta.py`, implement the `D-21` #2 `M3` supervisor false-alarm fix behind a config flag, verify dev performance/non-strawman parity on `A8_aftc` & `A9_rl_rta`, and run zero-leakage/safety-filter/fairness unit tests.
- **Prerequisite:** Clean commit of `V3-P4` Stage B on branch `v3`.
