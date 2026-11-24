# V3 Phase 1 Report — RL-Contribution Diagnostic (`E-30`, Provisional Branch B)

**Phase:** `V3-P1`  
**Status:** `COMPLETE`  
**Date:** `2026-11-24`  
**Registry ID / Decision ID:** `E-30` (`DEV`) / `D-21` (`Provisional Branch B`)  
**Branch / Simulation Commit:** `v3` (`12d5ce1`, clean tree before `E030` launch)

---

## 1. Status

`COMPLETE` — Implemented config-flagged `A7Z` (zero-residual) and `A7R` (seeded bounded random-residual) arms behind backward-compatible flags, verified `ruff`, `mypy`, and full `pytest` (`61 passed, 2 skipped`) with zero `v2` regressions, deterministically reproduced all `9/9` E003 policy checkpoints (**9/9 exact 64-char SHA-256 parity**), evaluated `1,620` paired dev-anchor episodes (`8` arms × `S0..S8` × fresh dev seeds `200..209`), diagnosed why v2 multi-fault RL underperforms `A7Z_eso`, recorded **Provisional Branch B** + 3 falsifiable dev-phase upgrades (`D-21`), and registered `E-30`. Ready to proceed to **`V3-P2`** (`RESEARCH_PROTOCOL_V3.md` draft v0).

---

## 2. What Was Inspected / Implemented

- **Config-flagged diagnostic arms (`codes/v3/src/adcs/control/residual_rl/`):**
  - Added `RandomResidualPolicy(seed, bound)` in [`policy.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/residual_rl/policy.py) generating deterministic uniform residuals in `[-bound, bound]^3`, and exported it in [`__init__.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/residual_rl/__init__.py).
  - Extended `CCRControllerConfig` and `CCRController` in [`controller.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/residual_rl/controller.py) with `residual_mode: Literal["policy", "zero", "random"] = "policy"`, `random_residual_seed: int = 0`, `random_residual_scale: float = 1.0`, and automatic policy `reset()` chaining on controller reset. Default `"policy"` path remains bit-identical to `v2`.
- **`mypy` stub overrides ([`pyproject.toml`](file:///E:/Education/Master/Final_Project/codes/v3/pyproject.toml)):** Configured `[[tool.mypy.overrides]]` ignoring missing third-party stub imports for `pandas`, `scipy`, and `yaml`, yielding `0` type errors across all `53` source files.
- **Arm unit & invariant tests ([`test_p1_zero_and_random_arms.py`](file:///E:/Education/Master/Final_Project/codes/v3/tests/arms/test_p1_zero_and_random_arms.py)):** 7 tests covering `A7Z_eso ≡ A3_strong_classical` (`atol=1e-15`), `A7Z_lqr ≡ ZeroResidualPolicy`, `A7R` reset determinism and `<= 0.06 N·m` / `M3` / `rho==0` / `alpha==0` gate bounds, invalid config rejection, zero oracle `h_true` leakage, and multi-seed merge verification.
- **Diagnostic runner & post-processing ([`run_v3_diagnostic.py`](file:///E:/Education/Master/Final_Project/codes/v3/scripts/run_v3_diagnostic.py)):**
  - Reproduces the 3 P1 policy families (`A7_ccr_v2_full`, `A7_ccr_v2_eso`, `A7_clean_trained`) × 3 seeds (`42, 107, 211`) using the exact E003 `sac_seed` offsets (`+3000`, `+4000`, `+5000`), enforces dev seed isolation (rejects `100..109`), pins single-thread BLAS/OMP (`=1`), caps workers (`3` train / `4` eval), extracts step-level residual/cosine/gate/supervisor diagnostics, and supports `--analyze-only` regeneration from saved `raw_episodes.csv`.

---

## 3. Files Created / Changed

- **Code & Config (`Stage A`, `12d5ce1`):**
  - [`codes/v3/pyproject.toml`](file:///E:/Education/Master/Final_Project/codes/v3/pyproject.toml)
  - [`codes/v3/src/adcs/control/residual_rl/policy.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/residual_rl/policy.py)
  - [`codes/v3/src/adcs/control/residual_rl/__init__.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/residual_rl/__init__.py)
  - [`codes/v3/src/adcs/control/residual_rl/controller.py`](file:///E:/Education/Master/Final_Project/codes/v3/src/adcs/control/residual_rl/controller.py)
- **Tests & Scripts (`Stage A` + `Stage B` `--analyze-only` & merge fix):**
  - [`codes/v3/tests/arms/test_p1_zero_and_random_arms.py`](file:///E:/Education/Master/Final_Project/codes/v3/tests/arms/test_p1_zero_and_random_arms.py)
  - [`codes/v3/scripts/run_v3_diagnostic.py`](file:///E:/Education/Master/Final_Project/codes/v3/scripts/run_v3_diagnostic.py)
- **Archived Experiment Data & Analysis (`E-30`, committed in git):**
  - [`codes/v3/experiments/E030_p1_diagnostic/manifest.json`](file:///E:/Education/Master/Final_Project/codes/v3/experiments/E030_p1_diagnostic/manifest.json)
  - [`codes/v3/experiments/E030_p1_diagnostic/checkpoints/`](file:///E:/Education/Master/Final_Project/codes/v3/experiments/E030_p1_diagnostic/checkpoints/) (`9` policies × `{policy_weights.npz, policy_meta.json, training_curve.jsonl, train_summary.json}`)
  - [`codes/v3/experiments/E030_p1_diagnostic/metrics/raw_episodes.csv`](file:///E:/Education/Master/Final_Project/codes/v3/experiments/E030_p1_diagnostic/metrics/raw_episodes.csv) (`1,620` rows, `66` cols, SHA-256 `e898643b00389ae9bfa94c5f0234b81887bc3fe7b4bef8bde5f0c35d6884b5f6`)
  - [`codes/v3/experiments/E030_p1_diagnostic/analysis/`](file:///E:/Education/Master/Final_Project/codes/v3/experiments/E030_p1_diagnostic/analysis/): `summary_overall_controllable7.csv`, `summary_by_category.csv`, `summary_by_train_seed.csv`, `paired_diagnostic_vs_zero.csv`, `a7z_eso_vs_a3_equivalence.json`, `m3_false_alarm_audit.csv`, `residual_and_gate_diagnostics.csv`
- **Governance & Report:**
  - [`codes/v3/docs/agent_reports/V3_PHASE_1_REPORT.md`](file:///E:/Education/Master/Final_Project/codes/v3/docs/agent_reports/V3_PHASE_1_REPORT.md)
  - [`docs/research/EXPERIMENT_REGISTRY.md`](file:///E:/Education/Master/Final_Project/docs/research/EXPERIMENT_REGISTRY.md) (`E-30`)
  - [`docs/research/DECISIONS.md`](file:///E:/Education/Master/Final_Project/docs/research/DECISIONS.md) (`D-21`)
  - [`docs/research/PROGRESS_LOG.md`](file:///E:/Education/Master/Final_Project/docs/research/PROGRESS_LOG.md)

---

## 4. Exact Commands Run

1. **Simulation campaign on clean commit `12d5ce1` (`task-440`):**
   ```powershell
   $env:PYTHONPATH = 'E:\Education\Master\Final_Project\codes\v3\src'
   python E:\Education\Master\Final_Project\codes\v3\scripts\run_v3_diagnostic.py --out-dir E:\Education\Master\Final_Project\codes\v3\experiments\E030_p1_diagnostic --train-steps 30000 --train-seeds 42,107,211 --dev-seed-start 200 --n-dev-seeds 10 --train-workers 3 --eval-workers 4 --resume
   ```
2. **Post-processing bugfix regeneration (`--analyze-only` preserving exact `12d5ce1` `raw_episodes.csv`):**
   ```powershell
   $env:PYTHONPATH = 'E:\Education\Master\Final_Project\codes\v3\src'
   python E:\Education\Master\Final_Project\codes\v3\scripts\run_v3_diagnostic.py --out-dir E:\Education\Master\Final_Project\codes\v3\experiments\E030_p1_diagnostic --train-steps 30000 --train-seeds 42,107,211 --dev-seed-start 200 --n-dev-seeds 10 --analyze-only --allow-dirty --recorded-eval-wall-s 2392.1 --source-sim-commit 12d5ce1
   ```
3. **Final static, type, test, and immutability verification:**
   ```powershell
   python -m ruff check --no-cache E:\Education\Master\Final_Project\codes\v3\src E:\Education\Master\Final_Project\codes\v3\tests E:\Education\Master\Final_Project\codes\v3\scripts
   python -m mypy --config-file E:\Education\Master\Final_Project\codes\v3\pyproject.toml E:\Education\Master\Final_Project\codes\v3\src
   python -m pytest -v -p no:cacheprovider -c E:\Education\Master\Final_Project\codes\v3\pyproject.toml E:\Education\Master\Final_Project\codes\v3\tests
   git -C E:\Education\Master\Final_Project diff v2-final -- codes/v1 codes/v2
   ```

---

## 5. Tests & Exact Pass/Fail Counts

- `ruff check --no-cache`: **`All checks passed!`** (`0` errors across `src`, `tests`, `scripts`).
- `mypy`: **`Success: no issues found in 53 source files`** (exit code `0`).
- `pytest -v -p no:cacheprovider`: **`61 passed, 2 skipped`** (all `7/7` tests in `test_p1_zero_and_random_arms.py` and all `7/7` golden regression tests in `test_v2_parity_regression.py` passed; the `2` skipped tests are the live Basilisk runtime tests skipped in main Python `3.14.6` without Basilisk installed).
- `git diff v2-final -- codes/v1 codes/v2`: **empty** (`codes/v1/` and `codes/v2/` untouched).

---

## 6. Results (`E-30` / `E030_p1_diagnostic`, `DEV` on Fresh Seeds `200..209`)

### 6.1 E003 Deterministic Policy Reproduction (`9/9` Bit-Exact Match)

| Policy | Seed | Wall Time (s) | Reproduced SHA-256 Prefix | Match vs `E003/manifest.json` |
|---|---:|---:|---|---|
| `A7_ccr_v2_full` | 42 / 107 / 211 | 475.7 / 490.8 / 471.8 | `6889af1f` / `3e3b22c1` / `e1728a05` | **3/3 exact (64 chars)** |
| `A7_ccr_v2_eso` | 42 / 107 / 211 | 488.1 / 485.4 / 479.1 | `9b122f06` / `2c04ff95` / `73c758a9` | **3/3 exact (64 chars)** |
| `A7_clean_trained` | 42 / 107 / 211 | 467.3 / 480.5 / 473.6 | `fe11519f` / `7a75540a` / `f7656b5a` | **3/3 exact (64 chars)** |

*Evaluation wall time:* `2,392.1 s` (`~39.9 min`) on `4` workers (`1,620` episodes).

### 6.2 `A7Z_eso` vs `A3_strong_classical` Equivalence (`90` paired episodes)

- **Controllable-7 (`n=70`):** **`0.000e+00`** max abs diff across RMS attitude error, peak attitude error, recovery time, RW effort, and MTQ effort.
- **All 9 scenarios (`n=90`, incl. `S2/S3` chaotic tumble):** RMS `1.218e-07°`, peak `4.107e-09°`, recovery `0.000e+00 s`, RW effort `2.215e-06 N·m·s`, MTQ effort `1.364e-12 A·m²·s`. Thus gate/supervisor telemetry monitoring alone introduces zero trajectory drift when `tau_rl = 0`.

### 6.3 Controllable-7 Summary & Paired Comparisons vs Zero-Residual (`n_pairs = 70`)

| Arm | `n_ep` | RMS Mean (°) | RMS Med (IQR) (°) | Med Rec (s) | RW Effort (N·m·s) | LoC (%) | Mean Gated RL (N·m) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `A3_strong_classical` | 70 | `0.1945` | `0.1276 (0.1023)` | `11.30` | `1.5392` | `0.0%` | `0.0000` |
| `A7Z_eso` | 70 | `0.1945` | `0.1276 (0.1023)` | `11.30` | `1.5392` | `0.0%` | `0.0000` |
| `A7R_random_eso` | 210 | **`0.1932`** | `0.1288 (0.1027)` | `11.40` | `1.6007` | `0.0%` | `0.0032` |
| `A7_ccr_v2_eso` | 210 | `0.2011` | `0.1277 (0.1232)` | `10.60` | `1.5933` | `0.0%` | `0.0025` |
| `Abl_A7_clean_trained` | 210 | `0.2705` | **`0.0976 (0.1014)`** | **`7.40`** | `1.5342` | `0.0%` | `0.0028` |
| `A7_ccr_v2_full` | 210 | `0.3096` | `0.1310 (0.0899)` | `11.00` | `1.4895` | `0.0%` | `0.0026` |
| `A7R_random_lqr` | 210 | `0.3293` | `0.1216 (0.1078)` | `11.00` | `1.5169` | `0.0%` | `0.0032` |
| `A7Z_lqr` | 70 | `0.3317` | `0.1244 (0.1211)` | `10.90` | `1.4548` | `0.0%` | `0.0000` |

**Paired RMS Differences (`arm - reference`, policy-averaged `n_pairs = 70`):**

| Comparison | Mean Diff (°) [95% CI] | Med Diff (°) | Win (%) | Wilcoxon `p` | Per-Seed Mean Diffs (`42 / 107 / 211`) |
|---|---|---:|---:|---:|---|
| `A7_ccr_v2_eso - A7Z_eso` | **`+0.0067`** `[-0.0133, +0.0266]` | `-0.0013` | `50.0%` | `0.667` | `-0.0007 / +0.0061 / +0.0146` |
| `A7R_random_eso - A7Z_eso` | **`-0.0012`** `[-0.0228, +0.0201]` | `+0.0015` | `41.4%` | `0.069` | `+0.0005 / +0.0075 / -0.0118` |
| `A7_ccr_v2_full - A7Z_lqr` | `-0.0221` `[-0.0891, +0.0405]` | `+0.0001` | `50.0%` | `0.495` | `-0.0483 / -0.0085 / -0.0094` |
| `Abl_A7_clean_trained - A7Z_lqr` | **`-0.0612`** `[-0.1065, -0.0171]` | **`-0.0355`** | **`85.7%`** | **`4.77e-09`** | `-0.0321 / -0.0705 / -0.0811` |
| `A7R_random_lqr - A7Z_lqr` | `-0.0024` `[-0.0550, +0.0482]` | `-0.0028` | `74.3%` | `7.74e-04` | `+0.0347 / +0.0101 / -0.0520` |
| `A7Z_lqr - A3_strong_classical` | `+0.1372` `[+0.0344, +0.2604]` | `+0.0027` | `41.4%` | `0.942` | — |

### 6.4 Per-Category Breakdown (`A7_ccr_v2_eso - A7Z_eso` & `Abl_A7_clean_trained - A7Z_lqr`)

- **`A7_ccr_v2_eso` vs `A7Z_eso` (`n=10` pairs/cat):** Small sub-`0.025°` improvements on `S0` (`-0.0108°`, `p=0.037`), `S1` (`-0.0092°`, `p=0.027`), `S6` (`-0.0210°`, `p=0.064`), `S7` (`-0.0074°`, `p=0.131`), offset by **degradation** on **`S4`** (`+0.0329°`, med `+0.0907°`, `30%` wins), **`S5`** (`+0.0339°`, `p=0.027`, only `10%` wins), and **`S8`** (`+0.0282°`, p95 `+0.0484°`, `40%` wins). Across seeds, seed `211` harms `S4` (`+0.0759°`) and `S8` (`+0.0651°`).
- **`Abl_A7_clean_trained` vs `A7Z_lqr` (`n=10` pairs/cat):** Beats `A7Z_lqr` on `S0` (`-0.0339°`, `100%`), `S1` (`-0.0286°`, `100%`), `S4` (`-0.2624°`, `90%` — still `1.2120°` vs ESO's `0.4067°`!), `S6` (`-0.0608°`, `100%`), `S7` (`-0.0244°`, `90%`), `S8` (`-0.0339°`, `100%`); hurts `S5` (`+0.0154°`). Cuts Controllable-7 median recovery time by **`-2.67 s`** (`7.40 s` vs `10.90 s` `A7Z_lqr` and `11.30 s` `A7Z_eso`).

### 6.5 Residual Activity, Alignment & `M3` False-Alarm Audit

- **Residual magnitude & duty cycle (Controllable-7):** For `A7_ccr_v2_eso`, mean `||tau_rl_raw|| = 0.0399 N·m`, mean `||tau_rl_gated|| = 0.0025 N·m`, **`steady_mean` (`t >= 40 s`) `= 0.0001 N·m`** (`0.0000 N·m` on `S0, S1, S5, S6, S7`; `0.0001 N·m` on `S8`; `0.0003 N·m` on `S4`). `rho > 0.05` holds on `30.0%` of steps, `rho·alpha > 0.05` on `25.3%`, and `||tau_rl_gated|| > 1e-3 N·m` on `23.4%` (`A7_ccr_v2_full` `23.7%`, `Abl_A7_clean_trained` `23.2%`).
- **Direction cosine (`cos(tau_rl, tau_base)`):** Gated active residuals oppose `tau_base` (`cos < 0`) on **`70.7%`** of active steps for `A7_ccr_v2_eso` (`mean cos = -0.2717`), `70.1%` for `A7_ccr_v2_full` (`-0.2541`), and `70.4%` for `Abl_A7_clean_trained` (`-0.3144`, up to `84.1%` on `S0` where it damps slew overshoot and cuts recovery time, vs `50.3%` / `cos = -0.0016` for `A7R_random_eso`).
- **`M3` false-alarm audit (`m3_false_alarm_audit.csv`):**
  - On **healthy `S0` (`physically_infeasible = 0%`)**, **`20.0%` (`A7Z_eso`), `30.0%` (`A7Z_lqr`), `33.3%` (`A7_ccr_v2_eso`, `A7_ccr_v2_full`), and `36.7%` (`Abl_A7_clean_trained`)** of episodes enter `M3` with `infeasibility_detected = True` due to transient 35° initial slew saturation tripping `supervisor.py:142`!
  - On **controllable `S4`**, `30–60%` of episodes enter `M3` briefly (~3–4% of steps) during initial saturation, though clearing before affecting `physically_infeasible`. On **`S2` and `S3`**, all gated arms detect `100.0%` infeasibility.

---

## 7. Decisions & Deviations

- **Decision `D-21` (in force):** Adopted **Provisional Branch B** (`AGENT_MISSION.md` §1.3) and declared 3 falsifiable dev-phase engineering upgrades to test prior to `V3-P10` freeze (see §8).
- **Deviation (bugfix + `--analyze-only` provenance):** During the first execution of `run_v3_diagnostic.py` on clean commit `12d5ce1`, all `9/9` policy trainings and all `1,620` evaluation episodes finished and wrote `metrics/raw_episodes.csv` cleanly, before hitting a 1-line `KeyError: 'rms_attitude_err_deg'` in `_compute_paired_diagnostic_table` (`pd.merge` missing `suffixes=("_a", "_r")`). Fixed the merge bug, added a unit test (`test_paired_diagnostic_table_handles_multiseed_merge`), and added `--analyze-only` to regenerate all analysis CSVs and `manifest.json` from the exact `12d5ce1` `raw_episodes.csv` (SHA-256 `e898643b...`) without wasting 64 minutes recomputing identical simulations. Also note `sac.py` calls `capture_run_metadata` after `checkpoint_dir.mkdir`, so checkpoint `policy_meta.json` recorded `git_dirty: true` solely from the newly created `E030_p1_diagnostic/` directory even though tracked repo state at launch was verified clean (`git status --short` empty on `12d5ce1`).

---

## 8. Diagnosis, Hypotheses & Falsifiable Dev-Phase Design Changes

**Why `A7_ccr_v2_eso` adds zero net value over `A7Z_eso`:**
1. **`rho` silences RL where ESO still leaves error (`S4` steady state):** Under `S4` bias/stiction inside ~0.4–1.0°, `rho` drops below deadband (`steady_mean_tau_rl_gated = 0.0003 N·m`), starving RL of any authority during the one regime where persistent nonlinear friction matters.
2. **Low `30k` step budget + high-variance noisy multi-fault critic:** `75` episodes (`30k` steps) across 6 randomized regimes leaves SAC under-trained and seed-sensitive (`A7_ccr_v2_eso` seed diff spans `-0.0007°` to `+0.0146°`), whereas clean-state training (`Abl_A7_clean_trained`) avoids critic variance during early slew recovery (`-2.67 s` med recovery, `-0.0355°` med RMS vs `A7Z_lqr`) yet violates actor observation deployability (`W14`).
3. **Conservative `M3` false-alarm latch:** `supervisor.py:142` triggers `authority_infeasible` on transient 35° slew requests vs 0.15 N·m RW box even on nominal `S0` (`20–36.7%` false alarms) and controllable `S4` (`30–60%`), needlessly blocking RL (`frac_reject_m3`) when the spacecraft simply has a large initial attitude error.

**Falsifiable Dev-Phase Engineering Upgrades (to test on `train/val` in `P3..P8`, never post-freeze):**
1. **`P8` Asymmetric Actor-Critic (`A10b_asym_critic`) + `>= 150k` training steps on ESO backbone:** Expect `>= 50%` lower across-seed RMS variance than 30k-step `A7_ccr_v2_eso`, `<= 0.00°` degradation vs `A7Z_eso` on `S4/S5/S8`, and faster recovery (`~1–3 s` gain) with strictly onboard actor inputs.
2. **`P3/P5` Supervisor `M3` false-alarm fix (behind v3 config flag):** Distinguish genuine physical torque/momentum infeasibility from normal large-angle slewing (e.g., checking command saturation vs disturbance/effectiveness-induced deficit or momentum wall proximity). Expect `S0` false-alarm `infeasibility_detected` `20–36.7% -> 0%` and `S4` `M3` entry `30–60% -> < 5%`, while preserving `100%` detection on `S2/S3`.
3. **`P6/P8` Theory-informed residual budget `eps_g` + shared reward/`rho` calibration (applied uniformly across learned arms):** Test whether calibrating `rho` deadzones / recovery-weighted reward on `val` improves `S4`/`S8` without violating `S0` non-degradation (`<= 0.01°` vs `A7Z_eso`). Promote narrative from Branch B to Branch A **only** if `val` confirms `>= 1` regime beating `A7Z_eso` beyond practical margin across seeds.

---

## 9. Decision

**PROCEED to `V3-P2`** (`RESEARCH_PROTOCOL_V3.md` draft v0, pre-registration hash & HITL Gate #1). Zero blockers remain.

---

## 10. Next Phase Bounded Task & Prerequisites (`V3-P2`)

- **Task (`AGENT_MISSION.md` §9 V3-P2):** Draft [`codes/v3/RESEARCH_PROTOCOL_V3.md`](file:///E:/Education/Master/Final_Project/codes/v3/AGENT_MISSION.md#L217-L221) covering:
  - Formal hypotheses `H1..H8` (§7), endpoints, practical-significance margins justified relative to the 2.0° envelope & sensor noise floor (`H2` non-inferiority & `H3` minimum meaningful gain),
  - Pre-declared Holm families `F1`, `F2`, `F3` (§10), two-stage cluster bootstrap & survival recovery rules,
  - Disjoint `train` / `val` / `test_ID` / `test_OOD` / `stress` / `test_reserve` region rules and disjoint seed ranges (never `100..109`),
  - Sample sizes (`>= 300` controllable samples per region ID/OOD per rule of three; `n_train >= 5`, target `8`),
  - Fairness & `A10a` vs `A10b` selection rules (§8), equal HP tuning budgets, amendment policy, and laptop unattended overnight compute budget.
- **Prerequisite:** Clean commit of `V3-P1` (`E-30`, `D-21`, checkpoints, and analysis) on branch `v3`. **Stops at HITL Gate #1** for researcher sign-off on protocol draft hash.
