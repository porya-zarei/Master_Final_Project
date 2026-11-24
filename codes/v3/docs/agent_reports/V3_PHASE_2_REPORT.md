# V3 Phase 2 Report — Early Pre-Registration Protocol Draft (`RESEARCH_PROTOCOL_V3.md`, HITL Gate #1)

**Phase:** `V3-P2`  
**Status:** `COMPLETE` *(paused at HITL Gate #1 awaiting researcher sign-off on `D-22` / protocol hash)*  
**Date:** `2026-11-24`  
**Decision ID:** `D-22` (`PROPOSED — awaiting HITL #1`)  
**Branch / Base Commit:** `v3` (`a6f7e40009944233ca86dfbb748a4f2857b08f91`)

---

## 1. Status

`COMPLETE` — Authored and externally hashed [`RESEARCH_PROTOCOL_V3.md`](file:///E:/Education/Master/Final_Project/codes/v3/RESEARCH_PROTOCOL_V3.md) (`DRAFT v0`, `SHA-256: a11abc959494f7092d881948688257bcc9ee988a8d637ba931979558a84d2972`) prior to any v3 RL training, hyperparameter tuning, or test-region work; initialized [`PROTOCOL_AMENDMENTS.md`](file:///E:/Education/Master/Final_Project/codes/v3/PROTOCOL_AMENDMENTS.md) (`AMEND-00`); proposed **`D-22`** in [`DECISIONS.md`](file:///E:/Education/Master/Final_Project/docs/research/DECISIONS.md); updated [`PROGRESS_LOG.md`](file:///E:/Education/Master/Final_Project/docs/research/PROGRESS_LOG.md); and verified zero code regressions (`ruff`, `mypy`, `61 passed, 2 skipped` in `pytest`, `v1/v2` diff empty). **Stopped at HITL Gate #1** per [`AGENT_MISSION.md`](file:///E:/Education/Master/Final_Project/codes/v3/AGENT_MISSION.md) §13 prior to starting **`V3-P3`**.

---

## 2. What Was Inspected / Implemented

- **Inspected Prior to Authoring (zero source edits in `src/`):**
  - [`AGENT_MISSION.md`](file:///E:/Education/Master/Final_Project/codes/v3/AGENT_MISSION.md) (§1.3, §6–§11, §13–§15), [`RESEARCH_PROTOCOL.md`](file:///E:/Education/Master/Final_Project/codes/v3/RESEARCH_PROTOCOL.md) (v2 baseline), [`spacecraft_config.yaml`](file:///E:/Education/Master/Final_Project/codes/v3/spacecraft_config.yaml), [`suite.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/sensors/suite.py), [`metrics.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/evaluation/metrics.py), [`catalog.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/faults/catalog.py), and `E-30` outputs ([`summary_overall_controllable7.csv`](file:///E:/Education/Master/Final_Project/codes/v3/experiments/E030_p1_diagnostic/analysis/summary_overall_controllable7.csv), [`summary_by_category.csv`](file:///E:/Education/Master/Final_Project/codes/v3/experiments/E030_p1_diagnostic/analysis/summary_by_category.csv), [`paired_diagnostic_vs_zero.csv`](file:///E:/Education/Master/Final_Project/codes/v3/experiments/E030_p1_diagnostic/analysis/paired_diagnostic_vs_zero.csv), [`m3_false_alarm_audit.csv`](file:///E:/Education/Master/Final_Project/codes/v3/experiments/E030_p1_diagnostic/analysis/m3_false_alarm_audit.csv)).
- **Drafted [`RESEARCH_PROTOCOL_V3.md`](file:///E:/Education/Master/Final_Project/codes/v3/RESEARCH_PROTOCOL_V3.md) (`DRAFT v0`, Sections 1–10):**
  1. Reference plant (`spacecraft_reference_001`, 3 orthogonal RWs, `0.15 N·m`, IGRF-14, aero/SRP explicitly out of scope per `D-20`), binding §1.3 narrative decision rule (Branch A / Branch B / Branch C), and the 4 allowed pre-freeze placeholder slots (`P3_ORACLE_BAND`, `P4_REGION_BOUNDS`, `P6_RESIDUAL_BUDGET_AND_LYAPUNOV`, `P8_FROZEN_CANDIDATES`).
  2. Formal pre-registered hypothesis table (`H1..H8`) with frozen step-down Holm–Bonferroni families: **`F1`** (`m = 5`: `H1a/b/c`, `H2a/b` on `test_ID`), **`F2`** (`m = 10`: `5` `H3` `test_ID` strata + `5` `H6a–e` OOD/stress tests), **`F3`** (`m = 10` stochastic null tests: `H5a/b/c` + `7` `H7` ablations, paired with `0`-violation deterministic `H4a/b` falsification), plus unadjusted secondary `H8` (Basilisk + implementability).
  3. Frozen `SuccessCriteria` (`2.0°`, `0.015 rad/s`, `5.0 s`, `80.0 s`, `40.0 s`, `8.0°`, `25.0°`), backward-compatible `v3` `FaultSpace` horizon (`T_ep = 160.0 s`, `t_eval_start = max(40.0 s, t_ref_onset + 20.0 s)` for `t_onset ∈ [10, 60] s`), KM/`RMST(80.0 s)` recovery censoring, and 9-category failure taxonomy.
  4. Quantitatively justified practical-significance margins grounded in the `2.0°` envelope, star-tracker 3-axis RMS noise floor (`sqrt(3) × 0.02865° = 0.04962° ≈ 0.05°`), `E-30` nominal `S0` closed-loop floor (`0.1338°`), and `E-30` 3-seed spread (`0.0153°–0.0490°`), defining `r_i = ln((RMS_arm + 0.05°) / (RMS_ref + 0.05°))` as primary contrast (`GMR_reg <= 1.25` & `Delta_RMST <= +2.0 s` for `H2`; `GMR_reg <= 0.85` & `|Delta_RMS| >= 0.05°` or `Delta_RMST <= -2.0 s` or `>= 3.0 pp` LoC reduction for `H3`).
  5. Full 7-arm main table + 10-entry appendix/ablation spec, explicit `W14` (`A10a` vs `A10b` vs `A10-noise_trained`) separation, equal HP tuning budgets, and deterministic lexicographic `A10a` vs `A10b` `val` selection rule.
  6. Disjoint `FaultSpace` partitions, cryptographic test-lock preconditions, and disjoint seed map quarantining `100..109` permanently and reserving `90001..90008` for RL training.
  7. Sample sizes (`>= 300` controllable samples each for `test_ID` & `test_OOD`, `>= 150` `stress`, `>= 150` each boundary & infeasible pooled), cluster-level `Z_i` / `Z_i^{maj}` / two-stage cluster bootstrap (`B = 5,000`, seed `20261124`), Wilcoxon robustness checks, Clopper–Pearson upper bounds, and pre-freeze `analyze_v3_confirmatory.py` testing.
  8. Zero early stopping, zero silent exclusions, clean-tree enforcement, mandatory git archival rule, and amendment log.
  9. `E-30`-calibrated compute budget + RTX 5060 P8 optimization target + binding **`HITL Gate #3` trigger at `~48 compute-hours`**.
  10. Claims discipline (`C-12` restricted, `C-15` strictly `FORBIDDEN`, verified references only).

---

## 3. Files Created / Changed

- Created: [`codes/v3/RESEARCH_PROTOCOL_V3.md`](file:///E:/Education/Master/Final_Project/codes/v3/RESEARCH_PROTOCOL_V3.md) (`DRAFT v0`)
- Created: [`codes/v3/PROTOCOL_AMENDMENTS.md`](file:///E:/Education/Master/Final_Project/codes/v3/PROTOCOL_AMENDMENTS.md) (`AMEND-00`)
- Created: [`codes/v3/docs/agent_reports/V3_PHASE_2_REPORT.md`](file:///E:/Education/Master/Final_Project/codes/v3/docs/agent_reports/V3_PHASE_2_REPORT.md)
- Updated: [`docs/research/DECISIONS.md`](file:///E:/Education/Master/Final_Project/docs/research/DECISIONS.md) (appended `D-22`)
- Updated: [`docs/research/PROGRESS_LOG.md`](file:///E:/Education/Master/Final_Project/docs/research/PROGRESS_LOG.md) (prepended `V3-P2` entry)

---

## 4. Exact Commands Run

```powershell
Get-FileHash -Algorithm SHA256 E:\Education\Master\Final_Project\codes\v3\RESEARCH_PROTOCOL_V3.md | Format-List
git -C E:\Education\Master\Final_Project config core.autocrlf
python -m ruff check --no-cache E:\Education\Master\Final_Project\codes\v3\src E:\Education\Master\Final_Project\codes\v3\tests E:\Education\Master\Final_Project\codes\v3\scripts
python -m mypy --config-file E:\Education\Master\Final_Project\codes\v3\pyproject.toml E:\Education\Master\Final_Project\codes\v3\src
python -m pytest -v -p no:cacheprovider -c E:\Education\Master\Final_Project\codes\v3\pyproject.toml E:\Education\Master\Final_Project\codes\v3\tests
git -C E:\Education\Master\Final_Project diff v2-final -- codes/v1 codes/v2
```

---

## 5. Tests & Exact Pass/Fail Counts

- **`RESEARCH_PROTOCOL_V3.md` SHA-256:** `a11abc959494f7092d881948688257bcc9ee988a8d637ba931979558a84d2972` (`git config core.autocrlf = true`, verified unchanged post-commit)
- **`ruff check --no-cache`:** **`All checks passed!`** (`RUFF_EXIT=0`)
- **`mypy`:** **`Success: no issues found in 53 source files`** (`MYPY_EXIT=0`)
- **`pytest`:** **`61 passed, 2 skipped`** in `627.70s (0:10:27)` (`PYTEST_EXIT=0`; `2` skipped are live Basilisk tests in Python `3.14.6`; all `7/7` P1 tests and `7/7` v2 parity regression tests passed)
- **`git diff v2-final -- codes/v1 codes/v2`:** **empty** (`V2DIFF_EXIT=0`)

---

## 6. Results

No new simulations were executed in `V3-P2` (protocol pre-registration phase prior to training). Protocol margins and noise regularization were calibrated directly from observed `E-30` (`DEV`, [`manifest.json`](file:///E:/Education/Master/Final_Project/codes/v3/experiments/E030_p1_diagnostic/manifest.json)) and sensor/evaluator constants (`0.04962°` 3-axis ST floor, `0.1338°` `S0` floor, `0.1945°` Controllable-7 classical RMS, `11.30 s` median recovery, `2.0°` envelope).

---

## 7. Decisions & Deviations

- **`D-22` (`PROPOSED — awaiting HITL #1`):** Pre-registration of `RESEARCH_PROTOCOL_V3.md` (`DRAFT v0`), seed quarantine (`100..109`) & disjoint ranges (`90001..90008` training, `10000..49999` locked), frozen Holm families `F1 (m=5) / F2 (m=10) / F3 (m=10)` + deterministic `H4`, `delta_floor = 0.05°` practical margins, and `T_ep = 160.0 s` `v3` `FaultSpace` window rule (`120 s` retained untouched for `v2` `S0..S8` anchors).
- **Deviations:** None (`AMEND-00` cleanly initialized). Note for `core.autocrlf = true` on Windows: future Linux checkouts vs Windows CRLF working trees can differ in CRLF vs LF bytes if `.gitattributes` is unset, so the protocol SHA-256 applies identically to the exact committed/on-disk Windows byte stream checked at `P10` freeze.

---

## 8. Risks, Blockers, Open Questions

- **Active Gate:** **HITL Gate #1** — Researcher sign-off on `D-22` and [`RESEARCH_PROTOCOL_V3.md`](file:///E:/Education/Master/Final_Project/codes/v3/RESEARCH_PROTOCOL_V3.md) (`DRAFT v0`) SHA-256 is required before starting `V3-P3`.
- **Remaining Open Placeholders (strictly pre-freeze):** `P3_ORACLE_BAND`, `P4_REGION_BOUNDS`, `P6_RESIDUAL_BUDGET_AND_LYAPUNOV`, `P8_FROZEN_CANDIDATES`.
- **Compute Risk:** Current CPU training rate (`~186 steps/s` on 3 workers) implies `~63–87 h` if left unoptimized; P8 vectorization + RTX 5060 CUDA batching will benchmark throughput first and trigger HITL Gate #3 if `> ~48 compute-hours`.

---

## 9. Decision

**HOLD AT HITL GATE #1** — Awaiting researcher approval of `D-22` / [`RESEARCH_PROTOCOL_V3.md`](file:///E:/Education/Master/Final_Project/codes/v3/RESEARCH_PROTOCOL_V3.md) (`DRAFT v0`) before proceeding to **`V3-P3`**.

---

## 10. Next Phase Bounded Task & Prerequisites (`V3-P3`)

- **Task (`AGENT_MISSION.md` §9 `V3-P3`):** Build trajectory-independent physical feasibility oracle [`codes/v3/src/adcs/evaluation/feasibility.py`](file:///E:/Education/Master/Final_Project/codes/v3/AGENT_MISSION.md#L223-L231) (orbit/IGRF-based RW polytope + MTQ `perp B` analytic margin `m(f)`, momentum-impulse budget, finite-horizon optimal-control validation check, `controllable / boundary / infeasible` labelling + sensitivity table on `S0..S8`, plus runner instrumentation for `M3` latch latency and oracle trace logging) and fill `[PLACEHOLDER — P3_ORACLE_BAND]`.
- **Prerequisite:** Researcher sign-off at **HITL Gate #1** enacting **`D-22`** (`in force`).
