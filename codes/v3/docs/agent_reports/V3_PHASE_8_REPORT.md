# V3 Phase 8 Report — Training Scaling, Equal HP Parity, Multi-Seed Selection & Candidate-Freeze Proposal (`V3-P8`)

- **Status:** **`COMPLETE`**
- **Date:** `2026-11-29`
- **Branch / Engine Commits:** `v3` (`ec5f1be` `E-36` archive -> `492bf3f` pre-`E-37` contract -> `d7a1166` `E-37` archive -> `V3-P8` final commit)
- **Registered Experiments:** `E-36` ([`E036_p8_throughput_and_convergence_pilot`](../../experiments/E036_p8_throughput_and_convergence_pilot/manifest.json)), `E-37` ([`E037_p8_hp_parity_tuning`](../../experiments/E037_p8_hp_parity_tuning/manifest.json)), `E-38` ([`E038_p8_multiseed_and_selection`](../../experiments/E038_p8_multiseed_and_selection/manifest.json)) — all **`VALID (DEV)`**
- **Decision / Proposal ID:** [`D-28`](../../../../docs/research/DECISIONS.md) (`PROPOSED — awaiting HITL review before V3-P9 / V3-P10`)
- **Seed & Split Compliance:** Strictly `train` faults (`1000..4999`) and `val` evaluation panels (`5100..5599` for `E-36`/`E-37`, `n_val = 60`; `5600..6599` for `E-38`, `n_val = 120`). SAC seeds strictly disjoint: `{90101, 90102}` for `E-36`/`E-37` screening; `{90001..90008}` for `E-38` multi-seed training. **Zero** `E030` (`v2`) policy reuse; **final `200k` checkpoints ONLY**; **zero** access to locked `test_ID`/`test_OOD`/`stress`/`test_reserve` (`10000..49999`) or quarantined (`100..109`) seeds.

---

## 1. Status & Scope Summary

`V3-P8` is **COMPLETE** through `E-38` and **STOPS HERE** per [`D-27`](../../../../docs/research/DECISIONS.md) / [`AMEND-07`](../../PROTOCOL_AMENDMENTS.md) with the selected `A10` variant (`A10b_asym_critic`) and full Candidate-Freeze Proposal awaiting researcher review before `V3-P9` (Basilisk) and `V3-P10` (protocol/candidate freeze).

Pre-registered `V3-P8` protocol execution rules satisfied:
1. **Uniform residual clamp:** `eps_g = 0.015 N·m` (`V3_DEFAULT_EPS_G_NM`) across all primary learned arms (`A4`, `A6`, `A9`, `A10a`, `A10b`, `A10-lqr_backbone`, `A10-noise_trained`, and `5` deployment-only ablations) and exploratory `A10-aftc_backbone`; `0.025 N·m` for non-selectable appendix `A10-eps0.025`; `0.060 N·m` for labelled secondary `A4_unstructured_rl_eps0.06`.
2. **Equal HP parity & final checkpoint rule:** `6` pre-declared `P8_HP_CONFIGS` (`hp0_base`, `hp1_low_lr`, `hp2_ttur_critic`, `hp3_long_horizon`, `hp4_low_entropy_utd`, `hp5_const_lr_large_batch`) screened uniformly on `2` seeds × `200k` steps per primary arm (`E-37`, `60` runs); final `200k` checkpoints ONLY (no best-val-milestone cherry-picking).
3. **Exploratory `A10-aftc_backbone` classification:** `A8` backbone + full CCR gate/supervisor (`A10` selected `hp0_base`, `asymmetric`, `8 × 200k`) is labelled strictly **exploratory, outside `F1–F3`, and NOT covered by `V3-P6` LQR+ESO theory**.
4. **Supervisor (`symptoms.py`) unchanged (`D-27` Q2):** Kept [`symptoms.py`](../../src/adcs/control/supervisor/symptoms.py) untouched (preserving `E-34`/`E-35` bit-identity with zero measurable effect at `eps_g = 0.015 N·m`) and recorded `last_command.tau_request_nm` deficit coupling as a known limitation / future work for higher-authority extensions.

---

## 2. What Was Inspected & Implemented

1. **Throughput Vectorization & Asymmetric SAC Trainer (`ec5f1be`, `492bf3f`):**
   - `SubprocV3EnvPool` (`n_envs = 4`) + asymmetric privileged-critic SAC (`A10b_asym_critic`: `21D` noisy onboard actor observation, `35D` clean+truth critic observation with actor-truth zero-leakage verified).
   - Dual checkpoint export: lightweight repo-committed `policy_weights.npz` + `policy_meta.json`, compact external `policy_checkpoint.pt` stored outside git in scratch with auto-pruned replay buffers (`0` leftover `training_state.pt` files), and dual `npz_file_sha256` / `weights_sha256` / `pt_file_sha256` hashes recorded in every summary, manifest, and freeze proposal.
2. **AFTC Backbone Reuse Refactor (`492bf3f`):**
   - Extracted `compute_base_torque()` and `update_saturation_mask()` in [`aftc.py`](../../src/adcs/control/classical/aftc.py) (bit-identical `A8_aftc` behavior) and added opt-in `aftc_backbone: AFTCConfig | None = None` in [`controller.py`](../../src/adcs/control/residual_rl/controller.py), registering exploratory `A10-aftc_backbone` in [`arms.py`](../../src/adcs/control/arms.py) (`20` arms total).
3. **Locked `E-37` / `E-38` Orchestration (`492bf3f`):**
   - Implemented [`p8_protocol.py`](../../src/adcs/training/p8_protocol.py), [`run_p8_e37_hp_parity.py`](../../scripts/run_p8_e37_hp_parity.py), and [`run_p8_e38_multiseed_and_selection.py`](../../scripts/run_p8_e38_multiseed_and_selection.py) with `verify_p8_seed_disjointness()`, `E-37` HP winner rule, `§5.5` `A10a/b` selection rule, cached `val` evaluation, per-regime + tail-excess + `M3` FA + residual-activity + `AMEND-05` secondary monitoring, and machine-readable `candidate_freeze_proposal.json`.
4. **`E-37` (`60` × `200k`, `3,780` `val` eps) & `E-38` (`80` × `200k`, `15,840` `val` eps) Campaigns:**
   - Mirrored all non-`.pt` artifacts into [`E037_p8_hp_parity_tuning`](../../experiments/E037_p8_hp_parity_tuning) (`247` files, `11.75 MB`, `60` NPZ, `0` repo `.pt`, `60` external `.pt`) and [`E038_p8_multiseed_and_selection`](../../experiments/E038_p8_multiseed_and_selection) (`329` files, `29.25 MB`, `80` NPZ, `0` repo `.pt`, `80` external `.pt`).
   - Verified `git diff v2-final -- codes/v2` is empty (`codes/v1`, `codes/v2`, and `supervisor/` untouched).

---

## 3. Files Created & Changed in `V3-P8`

- **Source & Scripts (`492bf3f`):** [`aftc.py`](../../src/adcs/control/classical/aftc.py), [`controller.py`](../../src/adcs/control/residual_rl/controller.py), [`arms.py`](../../src/adcs/control/arms.py), [`asymmetric.py`](../../src/adcs/training/asymmetric.py), [`p8_protocol.py`](../../src/adcs/training/p8_protocol.py), [`__init__.py`](../../src/adcs/training/__init__.py), [`run_p8_e37_hp_parity.py`](../../scripts/run_p8_e37_hp_parity.py), [`run_p8_e38_multiseed_and_selection.py`](../../scripts/run_p8_e38_multiseed_and_selection.py).
- **Tests (`492bf3f`):** [`test_v3_arms_and_baselines.py`](../../tests/arms/test_v3_arms_and_baselines.py), [`test_v3_training_and_asymmetric.py`](../../tests/training/test_v3_training_and_asymmetric.py).
- **Experiment Archives (zero `.pt` files in repo):**
  - [`E036_p8_throughput_and_convergence_pilot/`](../../experiments/E036_p8_throughput_and_convergence_pilot/manifest.json) (`ec5f1be`, `63` repo files)
  - [`E037_p8_hp_parity_tuning/`](../../experiments/E037_p8_hp_parity_tuning/manifest.json) (`d7a1166`, `247` repo files, `11.75 MB`, `60` NPZ)
  - [`E038_p8_multiseed_and_selection/`](../../experiments/E038_p8_multiseed_and_selection/manifest.json) (`329` repo files, `29.25 MB`, `80` NPZ)
- **Research Governance & Reporting:** [`RESEARCH_PROTOCOL_V3.md`](../../RESEARCH_PROTOCOL_V3.md) (`§5.6`), [`PROTOCOL_AMENDMENTS.md`](../../PROTOCOL_AMENDMENTS.md) (`AMEND-07`), [`EXPERIMENT_REGISTRY.md`](../../../../docs/research/EXPERIMENT_REGISTRY.md) (`E-36`, `E-37`, `E-38`), [`DECISIONS.md`](../../../../docs/research/DECISIONS.md) (`D-27`, `D-28`), [`PROGRESS_LOG.md`](../../../../docs/research/PROGRESS_LOG.md), and this [`V3_PHASE_8_REPORT.md`](V3_PHASE_8_REPORT.md).

---

## 4. Exact Commands Run

```powershell
# E-37 HP Parity Screening (resumed at --workers-train 3 on commit 492bf3f)
$env:PYTHONPATH = 'E:\Education\Master\Final_Project\codes\v3\src'
python -u E:\Education\Master\Final_Project\codes\v3\scripts\run_p8_e37_hp_parity.py `
  --out-dir <scratch>\E037_p8_hp_parity_tuning `
  --pt-dir <scratch>\v3_p8_pt_checkpoints\E037 `
  --workers-train 3 --workers-eval 10 --total-steps 200000 --n-val-per-stratum 12

# E-38 Multi-Seed Training, A10 Selection & Candidate Freeze (commit d7a1166; resumed from cache at ~88% eval after server restart)
$env:PYTHONPATH = 'E:\Education\Master\Final_Project\codes\v3\src'
python -u E:\Education\Master\Final_Project\codes\v3\scripts\run_p8_e38_multiseed_and_selection.py `
  --e37-selected-hps E:\Education\Master\Final_Project\codes\v3\experiments\E037_p8_hp_parity_tuning\e37_selected_hps.json `
  --out-dir <scratch>\E038_p8_multiseed_and_selection `
  --pt-dir <scratch>\v3_p8_pt_checkpoints\E038 `
  --workers-train 3 --workers-eval 10 --total-steps 200000 --n-val-per-stratum 24

# Full Verification Suite (run from codes/v3)
python -m ruff check --no-cache src scripts tests
python -m mypy --config-file pyproject.toml --cache-dir <scratch>\mypy_cache src
python -m pytest tests -o cache_dir=<scratch>\pytest_cache --basetemp=<scratch>\pytest_tmp
git -C E:\Education\Master\Final_Project diff v2-final -- codes/v2
```

---

## 5. Verification & Test Counts

| Check | Outcome | Details |
|---|---|---|
| `python -m ruff check --no-cache src scripts tests` | **PASS** | `All checks passed!` (`exit 0`) |
| `python -m mypy --config-file pyproject.toml src` | **PASS** | `Success: no issues found in 68 source files` (`exit 0`) |
| `python -m pytest tests` *(full suite, `105` collected)* | **PASS** | `103 passed, 2 skipped, 1 warning in 1,217.44 s (0:20:17)` (`exit 0`; `2` skipped in `tests/integration/test_phase3_basilisk.py:139,239`: Basilisk not installed in system Python, uses `.venv_bsk`) |
| `git diff v2-final -- codes/v2` & `supervisor/` diff | **PASS** | Empty diff (`codes/v1`, `codes/v2`, `symptoms.py`, `supervisor.py` untouched) |
| Repo `.pt` hygiene & external `.pt` count | **PASS** | `E037`: `0` repo `.pt`, `60` NPZ, `60` external `.pt`; `E038`: `0` repo `.pt`, `80` NPZ, `80` external `.pt` |

---

## 6. Results (`E-36`, `E-37`, `E-38` — Strictly `train`/`val` `DEV`)

### 6.1 `E-36` Throughput Profile & Convergence Pilot (`VALID (DEV)`, `ec5f1be`)
- **Throughput:** Vectorized `SubprocV3EnvPool` (`n_envs = 4`, `utd = 0.5`, `batch = 256`) improved training throughput from `57.91 steps/s` (`v2`) to `227.56 agg steps/s` (`3.93x`) in the `2k`-step micro-bench and **`454.72 agg steps/s` (`7.85x`, `114.5–118.8 steps/s` per job across 4 concurrent CPU learners)** in `200k` training (`torch 2.12.1+cpu`, `CUDA=False`), triggering **HITL Gate #3** (`compute_plan.json`: conservative single-job hours `95.61 h > 48 h`).
- **Convergence Pilot Interpretation (`D-27` note):** `E-36` learning curves for both `A10a_clean_obs` and `A10b_asym_critic` plateaued around `30k–60k` steps (`0/60` LoC across all milestones); `A10b`'s temporary `150k` dip (`GMR = 0.9763`) was single-seed noise rather than slow convergence (`200k` `GMR = 0.9230`, `A10a` `200k` `GMR = 0.9246`), so `200k` in `E-37`/`E-38` is **NOT** described as required by the pilot curves.

### 6.2 `E-37` Equal HP Parity Screening (`VALID (DEV)`, `60` runs × `200k`, `n_val = 60`, `3,780` eps)

| Arm | Selected HP (`val`, `final 200k`) | LoC (`%`) | `GMR_reg` | Median / IQM / p95 / `CVaR10` (`°`) | `RMST` (`Delta` s) | Max Ep Excess (`°`) | `M3` FA (`%`) | `rho*alpha` (`rl_act %`) | TV (`N·m`) / Rate (`N·m/s`) / ZC / Effort-Norm |
|---|---|---:|---:|---|---:|---:|---:|---|---:|
| **`A3_strong_classical`** *(base)* | `baseline` | `0.00%` | `1.0000` | `0.0467 / 0.0782 / 0.4971 / 0.6052` | `5.989 (0.000)` | `0.0000` | `0.00%` | `— (0.0%)` | `5.437 / 0.0356 / 0.267 / 0.5057` |
| **`A7Z_zero_residual`** *(base)* | `baseline` | `0.00%` | `1.0000` | `0.0467 / 0.0782 / 0.4971 / 0.6052` | `5.989 (0.000)` | `0.0000` | `1.67%` | `0.0488 (0.0%)` | `5.437 / 0.0356 / 0.267 / 0.5057` |
| **`A8_aftc`** *(base)* | `baseline` | `0.00%` | `0.6563` | `0.0311 / 0.0339 / 0.2727 / 0.3333` | `3.982 (-2.007)` | `+0.1164` | `0.00%` | `— (0.0%)` | `6.715 / 0.0376 / 0.800 / 0.3144` |
| **`A4_unstructured_rl`** | `hp1_low_lr` | `0.00%` | `1.4543` | `0.1564 / 0.1599 / 0.3876 / 0.4404` | `5.597 (-0.392)` | `+0.4115` | `0.00%` | `1.0000 (99.95%)` | `18.288 / 0.0987 / 0.483 / 0.7444` |
| **`A6_rl_oracle_gate`** *(priv.)* | `hp5_const_lr_large_batch` | `0.00%` | `0.6868` | `0.0455 / 0.0468 / 0.1701 / 0.1720` | `5.219 (-0.770)` | `+0.1738` | `0.00%` | `0.1763 (26.23%)` | `5.208 / 0.0241 / 0.317 / 0.1834` |
| **`A9_rl_rta`** | `hp1_low_lr` | `0.00%` | `1.5870` | `0.1777 / 0.1837 / 0.3912 / 0.4112` | `5.344 (-0.645)` | `+0.5270` | `0.00%` | `0.9481 (96.78%)` | `21.122 / 0.1153 / 0.450 / 0.8498` |
| **`A10a_clean_obs`** | `hp4_low_entropy_utd` | `0.00%` | `0.8919` | `0.0456 / 0.0663 / 0.4327 / 0.5263` | `5.854 (-0.135)` | `+1.4304` | `0.83%` | `0.0460 (16.31%)` | `5.358 / 0.0337 / 0.267 / 0.3724` |
| **`A10b_asym_critic`** | `hp0_base` | `0.00%` | `0.9230` | `0.0472 / 0.0687 / 0.4969 / 0.5162` | `5.909 (-0.080)` | `+0.5118` | `0.83%` | `0.0471 (15.87%)` | `5.422 / 0.0353 / 0.300 / 0.3938` |

*(Full 34-row screening table archived in [`e37_arm_hp_summary.csv`](../../experiments/E037_p8_hp_parity_tuning/analysis/e37_arm_hp_summary.csv) and [`e37_per_regime_monitoring.csv`](../../experiments/E037_p8_hp_parity_tuning/analysis/e37_per_regime_monitoring.csv). Note: across all `6` HPs, `A10b_asym_critic` had `0/720` LoC, whereas `A10a/hp1_low_lr` had `1/120` = `0.83%` LoC with `+29.803°` single-episode excess.)*

### 6.3 `E-38` `§5.5` `A10a` vs `A10b` Selection (`VALID (DEV)`, `n_val = 120`, `8` Disjoint Seeds `90001..90008`)

From [`a10_selection_decision.json`](../../experiments/E038_p8_multiseed_and_selection/a10_selection_decision.json):
- **Selected Variant (`step_2_pointing_gmr_reg`):** **`A10b_asym_critic`** (`obs_mode = asymmetric`, `hp_id = hp0_base`) -> deployed as **`A10_ccr_v3`**.
- **Safety Gate (`Step 1`):** `A10b` `p_loc = 0.1042%` (`1/960` episodes, `1/8` seeds `cluster_any_loc = 1`, seed `90007` only) vs `A10a` `p_loc = 0.2083%` (`2/960` episodes, `2/8` seeds `cluster_any_loc = 2`, seeds `90002`, `90008`); `|loc_diff| = 0.1042 pp < 0.5 pp` and `cluster_any_loc_diff = 1 < 2` (within Step 1 tie band).
- **Pointing Gate (`Step 2`):** **`A10b` `GMR_reg = 1.0311` vs `A10a` `GMR_reg = 1.0586`** (`gmr_diff = +0.0275`; note on `n_val = 120`, `A10b` beats `A10a` on `LoC`, `cluster_any_loc`, `GMR_reg`, `IQM`, `p95`, `CVaR10`, `max_excess`, and `M3 FA`, with `seed_var_ratio = 0.9554` [`0.001377` vs `0.001315`]).
- **Unselected Appendix Variant:** `A10a_clean_obs` (`clean`, `hp4_low_entropy_utd`) retained for transparency (`unselected_appendix_variant`).

### 6.4 `E-38` Validation Monitoring Summary Across All `21` Arm Groups (`n_val = 120`, `15,840` eps)

| Arm Group | Role | `n_rows` | LoC (`%`, clusters) | `GMR_reg` | Med / IQM / p95 / `CVaR10` (`°`) | `RMST` (`Delta` s) | Max Stratum / Ep Excess (`°`) | `M3` FA (`%`) | `rho*alpha` (`rl_act %`, RTA `%`) | Torque Rate (`N·m/s`) / TV (`N·m`) / ZC / Effort-Norm |
|---|---|---:|---:|---:|---|---:|---|---:|---|---|
| **`A3_strong_classical`** | Baseline | `120` | `0.00%` (`0`) | `1.0000` | `0.0490 / 0.0709 / 0.5035 / 0.5613` | `5.912 (0.000)` | `0.000 / 0.000` | `0.00%` | `0.000 (0.0%, 0.0%)` | `0.0337 / 5.377 / 0.425 / 0.4630` |
| **`A7Z_zero_residual`** | Baseline | `120` | `0.00%` (`0`) | `1.0000` | `0.0490 / 0.0709 / 0.5035 / 0.5613` | `5.912 (0.000)` | `0.000 / 0.000` | `0.00%` | `0.0465 (0.0%, 0.0%)` | `0.0337 / 5.377 / 0.425 / 0.4630` |
| **`A7R_random_residual`** | Sanity | `120` | `0.00%` (`0`) | `0.9441` | `0.0495 / 0.0674 / 0.4637 / 0.4378` | `5.913 (+0.002)` | `+0.408 / +0.408` | `0.83%` | `0.0468 (15.17%, 0.0%)` | `0.0322 / 5.591 / 0.458 / 0.3736` |
| **`A8_aftc`** | Baseline | `120` | `0.00%` (`0`) | `0.7384` | `0.0315 / 0.0343 / 0.3267 / 0.3340` | `3.660 (-2.252)` | `+0.326 / +0.326` | `0.00%` | `0.000 (0.0%, 0.0%)` | `0.0364 / 6.664 / 0.742 / 0.3479` |
| **`A10_ccr_v3` (`A10b`)** | **Selected** | `960` | `0.10%` (`1`) | **`1.0311`** | `0.0460 / 0.0656 / 0.4681 / 1.2130` | `5.857 (-0.055)` | `+7.709 / +64.904` | `0.52%` | `0.0460 (15.76%, 0.0%)` | `0.0330 / 5.351 / 0.452 / 1.1936` |
| **`A10a_clean_obs`** | Unsel. App. | `960` | `0.21%` (`2`) | `1.0586` | `0.0467 / 0.0657 / 0.4794 / 1.6385` | `5.773 (-0.139)` | `+11.636 / +93.855` | `0.83%` | `0.0457 (16.10%, 0.0%)` | `0.0328 / 5.355 / 0.466 / 1.7881` |
| **`A6_rl_oracle_gate`** | Privileged | `960` | `0.00%` (`0`) | `0.7947` | `0.0439 / 0.0496 / 0.1768 / 0.1953` | `5.229 (-0.683)` | `+0.176 / +0.310` | `0.00%` | `0.1778 (28.40%, 0.0%)` | `0.0239 / 5.187 / 0.463 / 0.2164` |
| **`A9_rl_rta`** | Comparator | `960` | `0.00%` (`0`) | `2.1507` | `0.2332 / 0.2351 / 0.4885 / 0.5305` | `5.435 (-0.476)` | `+0.473 / +1.794` | `0.00%` | `0.9481 (96.61%, 12.71%)` | `0.1141 / 20.942 / 0.732 / 1.1164` |
| **`A4_unstructured_rl`** | Comparator | `960` | `0.00%` (`0`) | `2.2014` | `0.2202 / 0.2278 / 0.6308 / 0.7127` | `5.613 (-0.299)` | `+0.645 / +1.182` | `0.00%` | `1.0000 (99.95%, 0.0%)` | `0.0994 / 18.365 / 0.698 / 1.1447` |
| **`A4_unstructured_rl_eps0.06`** | Secondary | `960` | `0.00%` (`0`) | `3.7406` | `0.4181 / 0.4356 / 1.0201 / 1.0665` | `5.137 (-0.775)` | `+0.845 / +1.546` | `0.00%` | `1.0000 (100.0%, 0.0%)` | `0.2986 / 56.041 / 0.995 / 3.1964` |
| **`A10-eps0.025`** | Appendix | `960` | `0.10%` (`1`) | `1.0360` | `0.0457 / 0.0643 / 0.4834 / 0.9032` | `5.787 (-0.125)` | `+4.288 / +31.529` | `0.63%` | `0.0459 (18.29%, 0.0%)` | `0.0331 / 5.375 / 0.447 / 0.6963` |
| **`A10-lqr_backbone`** | Train-Abl. | `960` | `0.00%` (`0`) | `1.3998` | `0.0791 / 0.0785 / 1.8160 / 1.8864` | `5.880 (-0.031)` | `+1.446 / +2.721` | `0.42%` | `0.0448 (15.47%, 0.0%)` | `0.0315 / 4.873 / 0.448 / 1.1486` |
| **`A10-noise_trained`** | Train-Abl. | `960` | `0.10%` (`1`) | `1.0605` | `0.0471 / 0.0680 / 0.4945 / 1.5765` | `5.867 (-0.045)` | `+11.917 / +91.720` | `0.42%` | `0.0465 (15.59%, 0.0%)` | `0.0332 / 5.378 / 0.449 / 1.2785` |
| **`A10-geom_G`** | Deploy-Abl | `960` | `0.00%` (`0`) | `1.0588` | `0.0484 / 0.0687 / 0.5122 / 0.6283` | `5.859 (-0.053)` | `+0.413 / +2.712` | `0.73%` | `0.0465 (15.54%, 0.0%)` | `0.0336 / 5.376 / 0.439 / 0.4868` |
| **`A10-no_G`** | Deploy-Abl | `960` | `0.10%` (`1`) | `1.0426` | `0.0489 / 0.0681 / 0.4725 / 0.8759` | `5.826 (-0.085)` | `+4.281 / +34.472` | `0.52%` | `0.0462 (19.77%, 0.0%)` | `0.0333 / 5.368 / 0.441 / 0.7272` |
| **`A10-no_alpha`** | Deploy-Abl | `960` | `0.10%` (`1`) | `1.0721` | `0.0482 / 0.0664 / 0.4929 / 0.8812` | `5.797 (-0.114)` | `+3.277 / +26.643` | `0.94%` | `0.1905 (23.21%, 0.0%)` | `0.0332 / 5.431 / 0.456 / 0.7069` |
| **`A10-no_rho`** | Deploy-Abl | `960` | `0.21%` (`2`) | `2.1280` | `0.2040 / 0.2082 / 0.5161 / 1.9295` | `5.856 (-0.055)` | `+8.780 / +70.910` | `0.63%` | `0.2268 (77.63%, 0.0%)` | `0.0334 / 5.357 / 0.506 / 1.8722` |
| **`A10-no_supervisor`** | Deploy-Abl | `960` | `0.21%` (`2`) | `1.0627` | `0.0481 / 0.0660 / 0.4772 / 1.7402` | `5.847 (-0.065)` | `+8.480 / +67.938` | `0.00%` | `0.0578 (17.00%, 0.0%)` | `0.0328 / 5.357 / 0.460 / 1.8218` |
| **`A10-aftc_backbone`** *(exploratory, non-`F1–F3`, non-P6)* | Exploratory | `960` | `0.00%` (`0`) | `0.8055` | `0.0315 / 0.0346 / 0.3642 / 0.3897` | `3.665 (-2.247)` | `+0.262 / +0.985` | `0.00%` | `0.0558 (14.85%, 0.0%)` | `0.0358 / 6.693 / 0.707 / 0.4072` |

*(Note: `recovered_pct = 100.0%` and `infeasible_no_loc_pct = 0.0%` across all rows because all `120` `val` samples are controllable; `rw_saturation_pct = 0.0%` for all arms except `A10-noise_trained` at `0.014%` [from its single `combined` LoC run]; note `A9_rl_rta` `max_rl_gated_norm_nm = 0.025981 N·m = sqrt(3)*0.015` because its CBF-QP enforces per-axis infinity-box `[-0.015, 0.015]^3` rather than `L2 <= 0.015`. Full CSV in [`e38_arm_summary.csv`](../../experiments/E038_p8_multiseed_and_selection/analysis/e38_arm_summary.csv).)*

### 6.5 `E-38` Per-Regime Validation Breakdown (`H3` Strata, Selected vs Key Comparators)

| Arm (`n = 24` unique/stratum) | Stratum | LoC (`%`) | `GMR_reg` | Med / IQM / p95 / `CVaR10` (`°`) | `RMST` (`Delta` s) | Max Excess (`°`) | `M3` FA (`%`) | `rho*alpha` / `mean ||tau_rl||` (`N·m`) |
|---|---|---:|---:|---|---:|---:|---:|---:|
| **`A7Z_zero_residual`** | `nominal` | `0.0%` | `1.0000` | `0.1123 / 0.1149 / 0.1383 / 0.1448` | `29.133 (0.000)` | `0.000` | `0.0%` | `0.0441 / 0.000000` |
| **`A10_ccr_v3` (`A10b`)** | `nominal` | `0.0%` | `0.9744` | `0.1099 / 0.1106 / 0.1426 / 0.1463` | `28.859 (-0.274)` | `+0.0000 / +0.0190` | `0.0%` | `0.0438 / 0.000574` |
| **`A10a_clean_obs`** | `nominal` | `0.0%` | `0.9283` | `0.1008 / 0.1023 / 0.1303 / 0.1337` | `28.440 (-0.694)` | `-0.0071 / +0.0082` | `0.0%` | `0.0432 / 0.000582` |
| **`A6_rl_oracle_gate`** *(priv.)* | `nominal` | `0.0%` | `0.6586` | `0.0538 / 0.0551 / 0.1011 / 0.1080` | `25.720 (-3.414)` | `-0.0267 / +0.0646` | `0.0%` | `0.1743 / 0.002471` |
| **`A8_aftc`** | `nominal` | `0.0%` | `0.4766` | `0.0286 / 0.0288 / 0.0332 / 0.0342` | `17.875 (-11.258)` | `-0.0600 / -0.0600` | `0.0%` | `0.0000 / 0.000000` |
| **`A10-aftc_backbone`** *(expl.)* | `nominal` | `0.0%` | `0.4766` | `0.0286 / 0.0288 / 0.0335 / 0.0346` | `17.899 (-11.234)` | `-0.0602 / -0.0600` | `0.0%` | `0.0546 / 0.000667` |
| **`A7Z_zero_residual`** | `bias_stiction` | `0.0%` | `1.0000` | `0.0490 / 0.0699 / 0.5756 / 0.5648` | `0.117 (0.000)` | `0.000` | `0.0%` | `0.0516 / 0.000000` |
| **`A10_ccr_v3` (`A10b`)** | `bias_stiction` | `0.0%` | `0.9596` | `0.0442 / 0.0533 / 0.5062 / 0.5097` | `0.117 (0.000)` | `+0.2208 / +0.4638` | `0.0%` | `0.0507 / 0.000628` |
| **`A10a_clean_obs`** | `bias_stiction` | `0.0%` | `1.0068` | `0.0470 / 0.0621 / 0.5138 / 0.5383` | `0.117 (0.000)` | `+0.2011 / +0.6215` | `0.0%` | `0.0502 / 0.000640` |
| **`A8_aftc`** | `bias_stiction` | `0.0%` | `0.7273` | `0.0431 / 0.0399 / 0.3050 / 0.2900` | `0.117 (0.000)` | `+0.2749 / +0.2749` | `0.0%` | `0.0000 / 0.000000` |
| **`A10-aftc_backbone`** *(expl.)* | `bias_stiction` | `0.0%` | `0.8973` | `0.0400 / 0.0471 / 0.3831 / 0.4029` | `0.117 (0.000)` | `+0.1410 / +0.4895` | `0.0%` | `0.0587 / 0.000748` |
| **`A7Z_zero_residual`** | `partial_eff` | `0.0%` | `1.0000` | `0.0349 / 0.0348 / 0.0416 / 0.0423` | `0.105 (0.000)` | `0.000` | `0.0%` | `0.0501 / 0.000000` |
| **`A10_ccr_v3` (`A10b`)** | `partial_eff` | `0.0%` | `0.9973` | `0.0348 / 0.0345 / 0.0421 / 0.0424` | `0.105 (0.000)` | `+0.0003 / +0.0023` | `0.0%` | `0.0498 / 0.000630` |
| **`A8_aftc`** | `partial_eff` | `0.0%` | `0.9926` | `0.0298 / 0.0321 / 0.0475 / 0.0492` | `0.105 (0.000)` | `+0.0223 / +0.0223` | `0.0%` | `0.0000 / 0.000000` |
| **`A7Z_zero_residual`** | `mismatch` | `0.0%` | `1.0000` | `0.0327 / 0.0330 / 0.0434 / 0.0437` | `0.109 (0.000)` | `0.000` | `0.0%` | `0.0456 / 0.000000` |
| **`A10_ccr_v3` (`A10b`)** | `mismatch` | `0.0%` | `0.9974` | `0.0323 / 0.0327 / 0.0439 / 0.0440` | `0.109 (0.000)` | `+0.0002 / +0.0014` | `0.0%` | `0.0453 / 0.000581` |
| **`A8_aftc`** | `mismatch` | `0.0%` | `0.9447` | `0.0286 / 0.0288 / 0.0330 / 0.0336` | `0.109 (0.000)` | `+0.0023 / +0.0023` | `0.0%` | `0.0000 / 0.000000` |
| **`A7Z_zero_residual`** | `combined` | `0.0%` | `1.0000` | `0.2492 / 0.2411 / 0.6888 / 0.7737` | `0.094 (0.000)` | `0.000` | `0.0%` | `0.0414 / 0.000000` |
| **`A10_ccr_v3` (`A10b`)** | `combined` | `0.52%` | `1.2533` | `0.1801 / 0.2153 / 0.6678 / 4.1594` | `0.094 (0.000)` | `+7.709 / +64.904` | `2.60%` | `0.0405 / 0.000618` |
| **`A10a_clean_obs`** | `combined` | `1.04%` | `1.4429` | `0.2087 / 0.2322 / 0.6797 / 6.1153` | `0.094 (0.000)` | `+11.636 / +93.855` | `4.17%` | `0.0417 / 0.000633` |
| **`A6_rl_oracle_gate`** *(priv.)* | `combined` | `0.0%` | `0.3911` | `0.0638 / 0.0638 / 0.1091 / 0.1108` | `0.094 (0.000)` | `-0.0037 / +0.0043` | `0.0%` | `0.1322 / 0.002429` |
| **`A8_aftc`** | `combined` | `0.0%` | `0.6753` | `0.1041 / 0.1290 / 0.4551 / 0.4880` | `0.094 (0.000)` | `+0.3257 / +0.3257` | `0.0%` | `0.0000 / 0.000000` |
| **`A10-aftc_backbone`** *(expl.)* | `combined` | `0.0%` | `0.8462` | `0.1204 / 0.1661 / 0.4581 / 0.5145` | `0.094 (0.000)` | `+0.2620 / +0.9847` | `0.0%` | `0.0511 / 0.000788` |

*(Full 100-row table in [`e38_per_regime_monitoring.csv`](../../experiments/E038_p8_multiseed_and_selection/analysis/e38_per_regime_monitoring.csv). Notice: `A10_ccr_v3` `GMR_reg <= 1.0` on `nominal`, `bias_stiction`, `partial_eff`, `mismatch`, and only degrades in `combined` due to the single `seed=90007` LoC episode `val_combined_be132966b587`, while `M3 FA` occurs exclusively in `combined` [`2.60%` for `A10b`, `0.52%` overall].)*

### 6.6 Candidate-Freeze Proposal (`80` Trained Actors + `5` Deployment-Only Ablations + `4` Baselines)

From [`candidate_freeze_proposal.json`](../../experiments/E038_p8_multiseed_and_selection/candidate_freeze_proposal.json):
- **Non-Learned Baselines (4):** `A3_strong_classical`, `A8_aftc`, `A7Z_zero_residual`, `A7R_random_residual`.
- **Deployment-Only Ablations Reusing `A10b_asym_critic` (`8` seeds each, 5 groups):** `A10-no_rho`, `A10-no_alpha`, `A10-no_G`, `A10-no_supervisor`, `A10-geom_G`.
- **Trained Candidates (`80` actors = `10` arm groups × `8` disjoint seeds `90001..90008`, `final 200k` ONLY; `.pt` stored externally in scratch `v3_p8_pt_checkpoints\E038\<arm>\seed_<seed>\policy_checkpoint.pt`):**

| Arm | Seed | HP | Obs | eps_g (N·m) | Repo NPZ Path | `npz_file_sha256` | `weights_sha256` | `pt_file_sha256` |
|---|---:|---|---|---:|---|---|---|---|
| `A10_ccr_v3` | `90001` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10b_asym_critic/seed_90001/policy_weights.npz` | `af4d108fb6ead690464570341989e04d8651e7d3c29d836eeaeec57ad2b4a245` | `5c56ee59ba030521ae5f3839f4a85f626f59c5a207729410f9f419ed7c529f74` | `11db250a1722aac862a3564612c6cb8af40ef2704bb08ee2cdaa73c3e4b9a07a` |
| `A10_ccr_v3` | `90002` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10b_asym_critic/seed_90002/policy_weights.npz` | `34fc041e6e3b2458ccdfaee330d32545c464ead40e2d43c1f9b12f013dabeda8` | `c47e6c6b8e2272aef3dac8b5a5ce9305005a38de981f1a123e0b61d84e9b884b` | `e91a63a93ae165f03a4f7faee48d5c911cb2270815ed2a418b2c0c7d70f50813` |
| `A10_ccr_v3` | `90003` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10b_asym_critic/seed_90003/policy_weights.npz` | `0337c3b2e1c3c3a855456234c18a78a38ba5e2dd9af8299322ee129517ed60cf` | `ff6d92a9c4fa2249f94f652b121942f70483d829e268818b3adfe169d6b88fc7` | `2ae1c295c4acf1bdb90a92389f79df12ba8952544a84636e348fca6d6decd73f` |
| `A10_ccr_v3` | `90004` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10b_asym_critic/seed_90004/policy_weights.npz` | `553fce6f7ed6b363136b8ce59714400274175deb0287c074afca5d8d3e80cc26` | `91a0517ead75fe5a0c417945498042d6bbc8f52e43f0352339f6b2542abe2990` | `0303295446935a992d23a8f3ddf7b0e8316686671068f9405ae8e124d85d0d03` |
| `A10_ccr_v3` | `90005` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10b_asym_critic/seed_90005/policy_weights.npz` | `238f99f85deeee2777c77bfebcc9a0a74418eb13e6a54deb79f214d66b0f4d3a` | `0891ec826877ac8a8e67656e26c633839a6d9e7cfdc2057467ce06457b6cc429` | `4f402f136b733fa882bfca857d85ff9dc3bea21afac1affc60458b34d920fde6` |
| `A10_ccr_v3` | `90006` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10b_asym_critic/seed_90006/policy_weights.npz` | `9ce839712cee51ae30e07139bfe5a45185e1a68ed08d4966e514c9ade75a04a4` | `5c838f8163b129c89ebde01f07c1af746392fc81f8333bf983f4ef82f8769328` | `93375888d8cdd976c08f20a6827ce8e4e60f7ab96272ce79ff265a3d8d53de6a` |
| `A10_ccr_v3` | `90007` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10b_asym_critic/seed_90007/policy_weights.npz` | `ff3563fc8ddc9415aae27cc787784ce3c8f4631526efd7d783f66580bd48ea32` | `1bd0252ea2200a722508376e6273a4313a0ed1312ded4d736032f1c0b83b6065` | `65b1e6b37deddda97dd14c93ef254ca8cf2ca42d16c4406d210c50e12bfe2a5d` |
| `A10_ccr_v3` | `90008` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10b_asym_critic/seed_90008/policy_weights.npz` | `eb50dc3280ea23940bc11d2d236fc0d05160add9de677b4923b8df04099736f9` | `fde77335e1cf2d854ee121a6ac36111a60c1d88d838484edd5af54880c2f890a` | `d43fc24ee92d00aebc7805d2f993f9deba6ff7679ec3dc6954530de03197f19e` |
| `A10a_clean_obs *(unselected appendix)*` | `90001` | `hp4_low_entropy_utd` | `clean` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10a_clean_obs/seed_90001/policy_weights.npz` | `b0d48c6d20d5a37a184b70c62dd4121b54fadb2f269b093343a4f89fd1448470` | `06dbd56fc29690e4b42c0f52fa5601171839e55f320b5e9a3c8ed26d010bb907` | `17587ebb4307f576512cd283fa377b3ead8b5e6d90200a207533dde052dedc3e` |
| `A10a_clean_obs *(unselected appendix)*` | `90002` | `hp4_low_entropy_utd` | `clean` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10a_clean_obs/seed_90002/policy_weights.npz` | `63f75bb197d81defff77405e9e47867d514778434cab8816863717208755db14` | `1847a1c9c50c31817437e0f3a473c3fad1dc97ad61bb72f2093b6531e9f065af` | `c9cba4a037aae975ee5dacdbe85e64ac48ef2436572da991918dad79c4063564` |
| `A10a_clean_obs *(unselected appendix)*` | `90003` | `hp4_low_entropy_utd` | `clean` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10a_clean_obs/seed_90003/policy_weights.npz` | `a630f731634a45bd95e873f3366a58f68331b358fbbf87e6b57af3044f8f6a06` | `c6b35ae2c3487a98d2b856e5765e5e2b88e313d940f27196a441a57ee9edd56a` | `53a62c3a45964eca4369ff3d415f57db4d4122118c5ddb1494bd2c6b51e5fa81` |
| `A10a_clean_obs *(unselected appendix)*` | `90004` | `hp4_low_entropy_utd` | `clean` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10a_clean_obs/seed_90004/policy_weights.npz` | `b7d3e11f35f1b0e5d0e525cc6341702254eec8bd21b01b4420c09dbef07b02fa` | `4e21e1e1d5278ab3e980916108b377a4679e3e60c5ba0313e171e8a52bf6ab45` | `7dff639b21dba8306b2f0a19cb2c6afc8de3e7f1f4311c51625266114be541ea` |
| `A10a_clean_obs *(unselected appendix)*` | `90005` | `hp4_low_entropy_utd` | `clean` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10a_clean_obs/seed_90005/policy_weights.npz` | `ccb572a3799e1f7224022777b28ec435b6d5bcf760bd7c54b711ae41e837e00b` | `7102b30c3608320ec17a5ebb711cf51374e13fb53c326264298bf1b02eee05ec` | `2a3a8f3d3ef5345e4036c82d7cf2d6b3204018c554b9170ff3774aafb3571c90` |
| `A10a_clean_obs *(unselected appendix)*` | `90006` | `hp4_low_entropy_utd` | `clean` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10a_clean_obs/seed_90006/policy_weights.npz` | `0e2b827f1f7dd5bd24585f2abc6b7f562d3328cc833df5e9226f0b342c04a0b4` | `834fbbda9785bcd7fe8ee00a150216984f0c1c1435b9f8f9d367e837f19a741a` | `c82a97de1dc3c5c0c45dced869969b46833428118f49d841ad677c3d1989de16` |
| `A10a_clean_obs *(unselected appendix)*` | `90007` | `hp4_low_entropy_utd` | `clean` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10a_clean_obs/seed_90007/policy_weights.npz` | `72a1db6e4565b9c12c58ad9e9e5856c66d4a553359b76c4e1610625c52ed228e` | `296aabdc7bcad274013c64a1db0f9b9b9a56fedb22c7700dc90ba755bf247fe5` | `82af71f3b80cc1ee3ac55ba7498b29bbffa178bb54ae45d7efea01ef77956707` |
| `A10a_clean_obs *(unselected appendix)*` | `90008` | `hp4_low_entropy_utd` | `clean` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10a_clean_obs/seed_90008/policy_weights.npz` | `cc905661bee49f3a267fb93b2b8dda3a66da261b3a60f3db4f4d6756235999c3` | `41619c31dd8b37b1019797e335dcec443efd5891f0e906f4423be35fef50fe47` | `24c22b0a086b40bdb92275618798bd5636a640cd41b28a721c42f1e6871e4920` |
| `A4_unstructured_rl` | `90001` | `hp1_low_lr` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A4_unstructured_rl/seed_90001/policy_weights.npz` | `570c60912d2a70994edf46609976399ce9930bc1ad9f38ee6fdcb88ee858cf3a` | `38382288b0609df3853801a65b535e185b16270ff8d1ef5cf2465e09327076b8` | `45676d4d89afff2369773984b857b2f96aac9f2ac29748ec1befa7d8996beee6` |
| `A4_unstructured_rl` | `90002` | `hp1_low_lr` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A4_unstructured_rl/seed_90002/policy_weights.npz` | `8030603ea19a1030d6b0da9ac485f39fae9afc52e27fbe3e5ff7067333119e4f` | `3e01e6906e34bb08526779aa3f89d4a0f86af75bc9c05d949097d64f31988c33` | `c492834198ff38727768926c65dbae7fc491c78f1381f973e84cbbf5771a97a6` |
| `A4_unstructured_rl` | `90003` | `hp1_low_lr` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A4_unstructured_rl/seed_90003/policy_weights.npz` | `4567ad8e57a9cc040be5ab44d229e8dea8041774f14cd183b214a2c26b7a2d34` | `a4ede053ecc37f543e7eddafbe500d023c1700ca339beafe0963ec0151e344fe` | `5f1e633bfd18d5b529ad826fae08ea5c3ac97efd1ce85df1a1184761f699dac5` |
| `A4_unstructured_rl` | `90004` | `hp1_low_lr` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A4_unstructured_rl/seed_90004/policy_weights.npz` | `465db28e073702d56cda0dcc47596b83a1968919c6a569bc9017a656cb27f5e2` | `723a59ad2aa2c32ca83b70a123b659e99f003ae896ec68ac75a32eef32e6ef3b` | `0d92e49cb55809532b0e456b3d849f3f79760ca3437b85a6a651fe5127487d6c` |
| `A4_unstructured_rl` | `90005` | `hp1_low_lr` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A4_unstructured_rl/seed_90005/policy_weights.npz` | `f243efea1c6428129e55cde30632f9c896fcbe91c4b0ddda39fbe645cb882b9a` | `d6b2f43e5dff051dfe41e6b347a6fb4e12dd3910cbf8bd2592b31112510f14d8` | `4c0a98ad825cfc340a3d8a5d39ecb46ccf8e00d266b7f1fb613aa2bbae500fcf` |
| `A4_unstructured_rl` | `90006` | `hp1_low_lr` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A4_unstructured_rl/seed_90006/policy_weights.npz` | `0c32a6ab57b363c08f50b4c598e40b838af02a684076c11373863215aeb0e390` | `72fdb1241f1ce786ecda106038d79f65fb77195b6ddd6e4a6f79f86efd9c2ed1` | `cb4a82b35bae9a21e942cfdf99872197b25e8bc1df3fc91dab9e519c230052ea` |
| `A4_unstructured_rl` | `90007` | `hp1_low_lr` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A4_unstructured_rl/seed_90007/policy_weights.npz` | `8d37b16c7017780ae66b050a2e39d573b6c21ac496171c10876e088fcc82057b` | `f7ae870c82f77c7690290dea602a8e005041d7f7ba317915856e6f0d9848cf6f` | `412164409680e9d461fa335476343c1a256ff429daaa9c0a701fd3507de3c1cb` |
| `A4_unstructured_rl` | `90008` | `hp1_low_lr` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A4_unstructured_rl/seed_90008/policy_weights.npz` | `32b40cfdc7638be9e6a25034adf6a7697dd6b7f1752b916b5f504545b131ecd5` | `a06931204f8c3476b591aef38f5a5e152f3257ab26f9a2676af7eae23c68a460` | `f06457a953249c045c3e4a184194b884016fed4f4047ed679aa1856b4f41f531` |
| `A4_unstructured_rl_eps0.06` | `90001` | `hp1_low_lr` | `noisy` | `0.06` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A4_unstructured_rl_eps0.06/seed_90001/policy_weights.npz` | `8d97d70f36e3b222b09e85b786a4ba40d6764489ebf3f7df5e64ad288de1278b` | `0ddae282236a0bec306537e6e3f4b9eb1fe5e4c7fa3e9cdcdbebe537bbd7ee2b` | `a2f3e986619061d7f075fa56da56165df32e40f3d27332e33bd1a77fbc854215` |
| `A4_unstructured_rl_eps0.06` | `90002` | `hp1_low_lr` | `noisy` | `0.06` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A4_unstructured_rl_eps0.06/seed_90002/policy_weights.npz` | `4b417f7448d28605d4f705059374b3a25613659a10476f9de868109f7bc7f006` | `a54d18125a35c5a881b033517fd88dbb9787b4ac80981c635cadb4f416dca20a` | `0b64e0e43f3f867764111889b8b1811eedba85817fbef05f66ac8cde920b5a6f` |
| `A4_unstructured_rl_eps0.06` | `90003` | `hp1_low_lr` | `noisy` | `0.06` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A4_unstructured_rl_eps0.06/seed_90003/policy_weights.npz` | `e38b084744d011512d2d786f3080ecd26291f977ebe7ffd484a3887cbe43c69a` | `227b5a9df3b1187a062da382d2f22bafc485c79562a52fddd37e3b17be47c4d0` | `80be81a9cfa34bec919b204783d9e84a98c3e33e00c620ae84511cdec8e35bfe` |
| `A4_unstructured_rl_eps0.06` | `90004` | `hp1_low_lr` | `noisy` | `0.06` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A4_unstructured_rl_eps0.06/seed_90004/policy_weights.npz` | `47cc8e9c6e4174d561d828b975d56fa9ae4fb1c1d5ca8302a5c73b7dab33ad8a` | `fdb334443edbe9e1c14ae8d6963a0607743e76416a79e9e972f3c95ef73fba46` | `4727b8e85003ff4b003be42fb38596edff00eabe2e0beabafde65c494ed68ebe` |
| `A4_unstructured_rl_eps0.06` | `90005` | `hp1_low_lr` | `noisy` | `0.06` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A4_unstructured_rl_eps0.06/seed_90005/policy_weights.npz` | `0798c8ee21040ffd2679ec840c35395738a7089084ee1b5eec2ed31a5bf8f5de` | `664c5e5360dec112b6da293b5802b42917acd391f188622be7503dbfc0cbd410` | `c7ae626f2df7b101cb4c73f8380bcdbc3be2ececbb110c2b12a1558c81400348` |
| `A4_unstructured_rl_eps0.06` | `90006` | `hp1_low_lr` | `noisy` | `0.06` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A4_unstructured_rl_eps0.06/seed_90006/policy_weights.npz` | `40e0bf7c7e4e2e5029e85190f5edbc03b77e66002352ef7cc471e61f711c226e` | `65ec859f9e2f8352e3bc101866a8a7ba6d62851c97d731ac3c9c8837e1a53189` | `07e56b7218ca88af122b71346dd8e7017e84f60c900c3a047028e6cddd6da974` |
| `A4_unstructured_rl_eps0.06` | `90007` | `hp1_low_lr` | `noisy` | `0.06` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A4_unstructured_rl_eps0.06/seed_90007/policy_weights.npz` | `2bfa4bad64dad1bdb55ffde46680673005a9311f6035fcfa1e8f044da9ad5883` | `d2fc078db5154d6d724d2edbd865680a35083caa4a0b88b6bf73771d0b6ae221` | `f402f8e45f82df6e12978f40b8ac82f4b05a889cc36fb49765f6f4fde98aa258` |
| `A4_unstructured_rl_eps0.06` | `90008` | `hp1_low_lr` | `noisy` | `0.06` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A4_unstructured_rl_eps0.06/seed_90008/policy_weights.npz` | `95aa1255d35c8cd48fb9fb5a9c58894778714d43a1b55aef76ed74e98c257126` | `67ad001e6d718b5b9b1c31a2bfe6ed5ae302e5be56d834edcc427845dad671e0` | `c17c3e8e9b667b18ed42bf6d2d52ed0c6fdf4c1d77682428fd86e8d0f6c31725` |
| `A6_rl_oracle_gate` | `90001` | `hp5_const_lr_large_batch` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A6_rl_oracle_gate/seed_90001/policy_weights.npz` | `1c154f5bb390200a39d4c1d599b8034b42bc7a342cd71605012fd3dd9643c927` | `b3bcd66ecd7022f9e579ac2a968b2170fbd5d0add20824b28116ba74a54e2d62` | `4421e2e16ba2966565ba1fd3aa706ed7e8f3f61d46d8f29d21cd2adf675f3800` |
| `A6_rl_oracle_gate` | `90002` | `hp5_const_lr_large_batch` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A6_rl_oracle_gate/seed_90002/policy_weights.npz` | `ee41b407039012c8b5e4840b5294e9810ed14acd45bf3723740a9589d6123a14` | `5605566b324b47b30420926f15d954fee1dff06edcb263badff9654f48115ed7` | `3b67ebdb7904ba6affdfe10a20bd40d162b3a8f85cda35f3b4c4d044cd649b25` |
| `A6_rl_oracle_gate` | `90003` | `hp5_const_lr_large_batch` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A6_rl_oracle_gate/seed_90003/policy_weights.npz` | `35d713f8b8071cd3b724796fc2f2dc0af60c6abb8c42522c183320eea0715f91` | `e49bd96b712ac39fe6c96150d88cd9c464d6b8792b432b44a3adda8d28910092` | `c6052f03807da1c61138d5b57714d0f221e1d0d67e9f5efca43e81e0ee0b43fa` |
| `A6_rl_oracle_gate` | `90004` | `hp5_const_lr_large_batch` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A6_rl_oracle_gate/seed_90004/policy_weights.npz` | `e841b08cffd1d6adf12554bb4c2bafa0615cb32febaa554da2ad84f5fa4fd6f9` | `1b842a1807ade20fdd553dbe1433192760d3d473ceb483490ac898fb2dc603e9` | `7270539be787f5be6d0972c9d51649ec6d9ea25b37e094ef77192370139685ba` |
| `A6_rl_oracle_gate` | `90005` | `hp5_const_lr_large_batch` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A6_rl_oracle_gate/seed_90005/policy_weights.npz` | `0802c4a7e1b5af44a81998fc298e5f2de1bb130cbc542a1410b1a7c18b9dc26d` | `5cc3fd4c393efa29e2a46e53dddffd7a5f3262b630b375b1bb1e41343a03b194` | `17ae75303ab66789da3111ca3ba5aee630ef566a7bf428cb513a39aab10110dc` |
| `A6_rl_oracle_gate` | `90006` | `hp5_const_lr_large_batch` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A6_rl_oracle_gate/seed_90006/policy_weights.npz` | `63a15efaf469f101c7c1aaae0114335ad54e75c781798a395854b737c1062b8a` | `ef045b26c0112377c0bd20c28b92efee403c191ae937675e3c8f0714e323bf0e` | `b6a52cef6ad5850cd23e5db0f8f5302546b3cf050e0e8417ef91f14bf54a3860` |
| `A6_rl_oracle_gate` | `90007` | `hp5_const_lr_large_batch` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A6_rl_oracle_gate/seed_90007/policy_weights.npz` | `c8a4714fcb02639df53c332bd0487e6c1e53f3770d74fd1e2745b3c4206b7f10` | `9c64d104ffc250c8188e7e9ec9aee4d467e8b3240be077b2429ecff05c35767b` | `99eaa9b98ba71b004afc89633fc678783db552c683e84eb3cd60ad8955b72297` |
| `A6_rl_oracle_gate` | `90008` | `hp5_const_lr_large_batch` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A6_rl_oracle_gate/seed_90008/policy_weights.npz` | `254f834e75309387421c50e3db723e9a8ece698019e8414062349acfd82d2bf9` | `476022be7144c8cf2a90196d225c5006cf363d8fd60fcf3ba74b8fffe5f0b0e0` | `a9ab4c64865010422fd571b5fc528547519c6b695f8f27c7d0109d1bbbad5c6a` |
| `A9_rl_rta` | `90001` | `hp1_low_lr` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A9_rl_rta/seed_90001/policy_weights.npz` | `25090bc079ba863af18e386701d0e507ac84333bd65fe3a5d71dfe153c1d28af` | `a05309fc6dfc6c183fd272ed989eecc0c78342ad615ee415e46a68b12c30de9c` | `3d304ac304375cda31716d9762681e6d954a7a1da686e7da9c816e58a94433b0` |
| `A9_rl_rta` | `90002` | `hp1_low_lr` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A9_rl_rta/seed_90002/policy_weights.npz` | `67619ea5621cdae4d79239531bab9cad915b6aba796ab58d0502c3067e060251` | `252bbc1236645b0d5d4aa10bd64d4cf167f5dbceb6cd50eda7fd6260866b7dcd` | `80bbe1e07c268c54c309a4d93424f36f6d9b642d8d63ba2825462eb38d4828ff` |
| `A9_rl_rta` | `90003` | `hp1_low_lr` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A9_rl_rta/seed_90003/policy_weights.npz` | `89de8b53ecedfb0290074865d90ac3e48e3fded21b813fbef7ccbf7e24600b3e` | `be39bded2002d8f8e987d538904fb50299f170886097eae50e05a6ebee168c93` | `da173926ec0e6a8b8da1b0f4beca6b7a977ee6e872dff9e43c24981dfd5f4b27` |
| `A9_rl_rta` | `90004` | `hp1_low_lr` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A9_rl_rta/seed_90004/policy_weights.npz` | `34770bfbb21d520b17a281b283271f567091ffd3a2fb035a75c7f080279973a5` | `9947fc267e76b8dcb6b303ad13cbd7eaa80cae65bc4c11717e73b27817cbfa9b` | `2b378637e8c2dbefa67fd45fb3a7e8a192ce066d15d5e6becddf707eb2cdc77d` |
| `A9_rl_rta` | `90005` | `hp1_low_lr` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A9_rl_rta/seed_90005/policy_weights.npz` | `86ae8b4c0c9d0a935784af7f4cd1e3a12b5df9fb2d16365560fb4eaee07cf767` | `ddb5e76b25b77ccab697ac57e0c6495957574dc94f2a8b9e9aae47dc33967fe7` | `553afbfefa6c97d833a74cdebe7b2f364007c107506aac1ad1fd302e106e6056` |
| `A9_rl_rta` | `90006` | `hp1_low_lr` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A9_rl_rta/seed_90006/policy_weights.npz` | `a805193a694c2f25e10e69740b1b396bbbc6850bf7dc1f9eb3a7be4dbab31dd1` | `1a33ba0903051f15bc77dc9c21544287ef4ba2232a12bfa70779cababea80319` | `1c903564155bbd0dd77a1d0f47df652f92f0e19fa93ebda0f87e16f5a612df09` |
| `A9_rl_rta` | `90007` | `hp1_low_lr` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A9_rl_rta/seed_90007/policy_weights.npz` | `4240d3a3b0fe5c72449439a5f11be8255b75e7eba9e0e333cb7d1bdf5f567d53` | `a55e81e45f3921ead8d9b3c8aa2407f32976aa1ed96f4e14893571d32cd73780` | `496acbcaeef3a3923654878b32288aac5ca14ffc87496a333cca072dcd2efb3b` |
| `A9_rl_rta` | `90008` | `hp1_low_lr` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A9_rl_rta/seed_90008/policy_weights.npz` | `f735d743289829ca2dc380f2af6682b5fd5053df009cafd3a4a38dda43fbc219` | `85379b622259ecc54816d6c76f652fd3c52653672dcdde7a059399dfd3b09d37` | `53b7e3636ae7a4e4023a3c3808f3d42f85c00dc5fded37e2078c0365f99abf74` |
| `A10-eps0.025` | `90001` | `hp0_base` | `asymmetric` | `0.025` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-eps0.025/seed_90001/policy_weights.npz` | `5e3514a32cdd3858665bc2cb002da7f330ee2eba4f6b92e8ebc8c02d64044620` | `aeb7342e689e3cf3450ebf0be87df0e3ad8b5f352da1b1c950b1dc41f33eb654` | `2f7f112c425bc0e494e3e0c2409d04727a11201b1145455b29351eadc36e752f` |
| `A10-eps0.025` | `90002` | `hp0_base` | `asymmetric` | `0.025` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-eps0.025/seed_90002/policy_weights.npz` | `4ecb8fc5e9d9a9861f619f160f6fb17a1561338c44620c413391fdb1dbe6ac39` | `509d83af21a4849178b8ced6729f0f26a4b697c486ba8decf21b55243ab4ef5e` | `ddf909160a4ce3fd3127ad6b30b15a7a4c7b0c1a99a7da45d73c2c704f9d78f1` |
| `A10-eps0.025` | `90003` | `hp0_base` | `asymmetric` | `0.025` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-eps0.025/seed_90003/policy_weights.npz` | `d0fe2047aee3b11f29b51d63bc466073d7be5ca269ba48b2fcfb6102bdffe333` | `aa51bc7488bc08717a50efcd4429fe66d693f8f6ca89dbdb0260a30cbc3a3f4f` | `fbd86ed6396ae2a111fb065f3c19500e0c6753af93d6b40fe1c0a73cc11539a9` |
| `A10-eps0.025` | `90004` | `hp0_base` | `asymmetric` | `0.025` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-eps0.025/seed_90004/policy_weights.npz` | `5edb7aedfa069a999041fbbe2c6a24099390252f0f5f6e60f9606309fe246936` | `411399597d04d186fed8394ea3b1373db3e14baf20454590adda50506607f757` | `63ba100f4ffdf140810024bf4aff95ec8f1000f81c8d16e9dc84cc3583b156ed` |
| `A10-eps0.025` | `90005` | `hp0_base` | `asymmetric` | `0.025` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-eps0.025/seed_90005/policy_weights.npz` | `357afaea3fd6dc898d41678647d2861a652ac395244beb6cfe5e0eeeef5fef63` | `5e42e2add71a4dbefa90934f8d163ef5323bbf57de87d63bd9979672d08178b7` | `3c12fdf16b41377ab15668de8bf8047331c662ae48dd46999b46333c9056206e` |
| `A10-eps0.025` | `90006` | `hp0_base` | `asymmetric` | `0.025` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-eps0.025/seed_90006/policy_weights.npz` | `6b8b0fde36568c11436c5d75683372167608f32b21750bce495b05b0cef573cd` | `a003ee25bb1b4a41aa0900d9674ee56dcd1d7d86d00247dd76c84caf1cd6f502` | `4f6415030af9e6f1a295a2722f62b5091643eeca867bf5d47028c00155f64407` |
| `A10-eps0.025` | `90007` | `hp0_base` | `asymmetric` | `0.025` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-eps0.025/seed_90007/policy_weights.npz` | `14de493264a7c9a163030686c3442116444b043cafc111016365e623d811d068` | `ecfc0f11f6baec1376a96d630fc74fd0e48141102f14289a652e720aa2ca5cb1` | `b988f1566f34b8d0c3ce2e8180425c298f0f6be80352588bcf05c3a9da50f2fb` |
| `A10-eps0.025` | `90008` | `hp0_base` | `asymmetric` | `0.025` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-eps0.025/seed_90008/policy_weights.npz` | `8a0055d0fb4ca023560a1ff2f8ebe8375dbc1a53dda6bcdc7e1d42adb92d53f7` | `d6e54dc817622540f1590fae41224078f325ad0e40da23db0d943e99bc2a59a4` | `59b96512200de891c9a537e63a2fb4f0056099c5c125e6cd43da9f4bd731021b` |
| `A10-lqr_backbone` | `90001` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-lqr_backbone/seed_90001/policy_weights.npz` | `60dd7638e27ade15c4961ce35f6edd853a338cbad43d4026abd1de58e0ff09ab` | `c0ec487238f68869715a3b0369f95dd9cca0c3533dd96f0100b0a29b5aa0a33f` | `a823dd962bbb24c0fd39c2d4fc34e22a65c03d303c6a5288ae119fcb21f32c7d` |
| `A10-lqr_backbone` | `90002` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-lqr_backbone/seed_90002/policy_weights.npz` | `93bfca08f0dc6f63e4ccedcceea279cb837cd80c3b0eb1e0182700f2c361890d` | `32874a5600034ccd8c2f4f92b8ad3c950a0aad841403070790e459d6fcf679ab` | `ea94169a663c0325c4ca3e58fc2efe9db30fa2c3488e1d3f16f06309d4ce96e0` |
| `A10-lqr_backbone` | `90003` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-lqr_backbone/seed_90003/policy_weights.npz` | `84c2f3e43d7413bb972bf02f904c16ed44d0ac6cff39703a73ec6bc00d99a8d7` | `ac03a7451461b569705c20beb3527e5cf4f532cf08a865ea50262ea5feca6196` | `02a2ca9d3be8439437aeb346cf065a99d5f3745ef5f7c35649b83e88614540ae` |
| `A10-lqr_backbone` | `90004` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-lqr_backbone/seed_90004/policy_weights.npz` | `990300a6da39a5e1ed633bd0156a6b77300b31a25102a836a9f463692ad4f8e8` | `abe9c98df07c5cc6b6b45fd8174d5880ec2190121dc76d304030fa597ac73d79` | `d7d2acdaa781149207164a3640a34201988ab9b6153c2df6c519363e09b7256b` |
| `A10-lqr_backbone` | `90005` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-lqr_backbone/seed_90005/policy_weights.npz` | `94a33d496872c7859dfe96f5295ca60b62205d81ca75b01d3abe1c5120900379` | `bba17f45bb704c2dc1edb01739e29ac2e782468ab45f0fa82175d91a4c9ab47e` | `b02d85dd65e1de85d55a01b3679213858b3f9b4dce17c1a1a050e43efd4f36fc` |
| `A10-lqr_backbone` | `90006` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-lqr_backbone/seed_90006/policy_weights.npz` | `30900edfa53a66c92404c45f7f5e4fc09c97854cc2eefc348f5f7aa67b052656` | `fc09e88e1ce322f7977cbb24e195d25d4e0d6abd74458b5c734ac67c86c9aa92` | `94813e52b6b87df5a12d013c8f419954f3ca06b879d76b302ad39b57ce053ff4` |
| `A10-lqr_backbone` | `90007` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-lqr_backbone/seed_90007/policy_weights.npz` | `efeab6a26d77bfc980c154f85486e75541d268d39eed2885e1058eb688769f28` | `2d9bf6a794773f8c72ba6b92c6a60364248fc4b530502611a20ae5da54708f6a` | `d145d598bb7672223df0c430b515d1254ac6e6853bd65c0f63fc95f7c7c75aba` |
| `A10-lqr_backbone` | `90008` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-lqr_backbone/seed_90008/policy_weights.npz` | `b3723a9e6910905b1a043796ba6af434245446e7c8408b881bcc1b30a19a5898` | `5deb9ce8be39a22d046ac7126522a15fb36e02df2789e22aa783a96a06dd1ff2` | `3db3783df8e4272390abfcba3e5833c09225964dd315c994d682b4a0416504c8` |
| `A10-noise_trained` | `90001` | `hp0_base` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-noise_trained/seed_90001/policy_weights.npz` | `cfc8fb779058b3f49f0ce0a3db32cab51151dae5dbc5b43ae01f9f6d4e105b93` | `e20669644edf13dbeae52f5be45daa28c1752a978de3e9a8f5474e7eea4b7b8d` | `a696d62cda1dc6050260f72aa9acd0474c0b4ad5c263cd13fe78bae09f2f4729` |
| `A10-noise_trained` | `90002` | `hp0_base` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-noise_trained/seed_90002/policy_weights.npz` | `8ad4d970958f2f6996132bad628a5a508cdfb950873735e1aed44a95acbfe56f` | `4d19d800e42fdd1716fcf80e70ff994adb0333bc2fb7164db8ae836cbdbbaf7e` | `e0c0054421452b6a121f2d119a64535984583110dda76b4f828c619b3730f756` |
| `A10-noise_trained` | `90003` | `hp0_base` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-noise_trained/seed_90003/policy_weights.npz` | `4b7a1fbc1340b979a86147213fab60ff55d9efedacd761c9bcf20c36e6742dc2` | `d0ebd7d87e112c4faaef99867ed0e147243df85e1694b5dc792a90b8b961b54b` | `55b6093fcd55d15be3203271840dcfe6c602307e7447610793c18db24f0e6267` |
| `A10-noise_trained` | `90004` | `hp0_base` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-noise_trained/seed_90004/policy_weights.npz` | `d1e6d26777ffd78562de880a3be3930feae5ba5bb80e28a87e4cfcad6cac2bfc` | `7f425d84655c892fdb6ef6229d3dc848918ca444d92689ed3e2342c8add11c83` | `f967d236db984bd7e7c916be76e134531c98351429f9c3eb0a64ddd0e6b1a862` |
| `A10-noise_trained` | `90005` | `hp0_base` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-noise_trained/seed_90005/policy_weights.npz` | `07bf3900d307c94852e58865dffe0e03ad65947c616400ed0f226e99a88d76fd` | `2e0123550b1e141325aa9761bf922d902e8b892feef75d914410a077370923b0` | `ed4d686e548552a77475f5a9e48cb388d9e11d7ad6cc4b8d496212f2ac9ac631` |
| `A10-noise_trained` | `90006` | `hp0_base` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-noise_trained/seed_90006/policy_weights.npz` | `2bf0801ec0f9de4ef9f3b9ca064c2f5e6af2022441f35136817a34cc70c4c15b` | `000ee445e90dff3ea0bc677eb44dbe104af9edd9e64a4f66846953f1939ff867` | `554a5d8f78fafca3e9355ba68b3d28530be1288ab5349d869e8bf0bdd9cc095c` |
| `A10-noise_trained` | `90007` | `hp0_base` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-noise_trained/seed_90007/policy_weights.npz` | `7320ed541947b356233eea987769c891d291083fded1b52b9366b8ec64cd2816` | `a8165dc154d4d1c68754878f8137c63ce186e073e97b7f1c117e2fda8fb1117a` | `df558b0c63956be35b62b935be55f19965ea83f7f66f25ed6a7cab333f88a5ef` |
| `A10-noise_trained` | `90008` | `hp0_base` | `noisy` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-noise_trained/seed_90008/policy_weights.npz` | `82fdbc0410798820d5b93bab1b6e4953d697fff0b4b9f78adbc1f6a2fb2fa9c0` | `ba663446cfc9182dc768b2b811f3c32edfb7f0ab2a15fb15b751f347fd15fce3` | `a3e9faf233f2b9da82360de8f9da620fa84114facaeef8d7c5c05a318f01ae74` |
| `A10-aftc_backbone *(exploratory, non-F1–F3, non-P6)*` | `90001` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-aftc_backbone/seed_90001/policy_weights.npz` | `2c6e2f3c7a809cde5fdbbcfd49f06d6bd9a77aad598594643fd653332a90e380` | `9c7f63c6254771bfa1d682cbdbe0aa29b1c930ce22f524850710846ca4847b85` | `ebb5154b2f772a7cd402a0e759dea69e9ce525bb0838bb27f658841bc0dac174` |
| `A10-aftc_backbone *(exploratory, non-F1–F3, non-P6)*` | `90002` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-aftc_backbone/seed_90002/policy_weights.npz` | `f00d57e2d9f2ab95031650be79126b68160419da8f535ca2b930979d0d1d36d9` | `d9ea7c86e4866f835be8361448608152ac355fc01ca81ef21175fcd7bc0a5168` | `1e058b32983f8d2b505f8498891518e06a95fe384ca181d6952a9b262c449302` |
| `A10-aftc_backbone *(exploratory, non-F1–F3, non-P6)*` | `90003` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-aftc_backbone/seed_90003/policy_weights.npz` | `969094409066fac575035138bfcc2d584a5b4830ccad559c848d3a4614719ca9` | `e68340484f859ff20d8c3366a58bad31feb786efbea1180a39c071ef352e3989` | `bece7849e2387859b54de8df0580ede081b5f0d45b9c84200a5a6b35c20b72bd` |
| `A10-aftc_backbone *(exploratory, non-F1–F3, non-P6)*` | `90004` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-aftc_backbone/seed_90004/policy_weights.npz` | `9f08c58a3a0100c6a50c1654c28601645ff35671eaeff5904834406d28f7151b` | `3ad843943f96b51f7cb37956f8e2eb8014f370958db51eebe2e2a1579773e235` | `963675773f3c5ed29501bcd48cb38e1b412969d535d0c3127637bc0eaaafad24` |
| `A10-aftc_backbone *(exploratory, non-F1–F3, non-P6)*` | `90005` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-aftc_backbone/seed_90005/policy_weights.npz` | `3e8f8bd4726c3961fb15f174a943141bf9fa2903a64125f4ed46d378db92933b` | `296167152a9a2c9299495b5cd0cdd0093701034edd2793b6e1ce8f0284e9061d` | `81d7985f00c40692c67c40163c0fbb121470daeb1b9810d67cab724437a60b29` |
| `A10-aftc_backbone *(exploratory, non-F1–F3, non-P6)*` | `90006` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-aftc_backbone/seed_90006/policy_weights.npz` | `b6db9ec42e9ca8b1c100b9517f16180fe1aac4f4a9792a7d68f6ce93bfcb8fd1` | `ef96fee4f5da17a98faaa15e348d1b05006d00bf582dbc2117e61ba1398cb519` | `277bc481df3b2939078eb311ae9deb89da0b3e714a1a54cb57a409df28ecffaf` |
| `A10-aftc_backbone *(exploratory, non-F1–F3, non-P6)*` | `90007` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-aftc_backbone/seed_90007/policy_weights.npz` | `53c7b11cf9320e3f449807e737812b59d4e64c14c0b2e8eb6724ade6b0bfe9ac` | `34c89252f6fa0a04c09cb9fd86cb60e8a89a2bb03cccdc70c5952521f20528b7` | `a6d1441b6261ee44e17fb24eacfb68404dcf40b5ca8f044dc8a05b85d777ddeb` |
| `A10-aftc_backbone *(exploratory, non-F1–F3, non-P6)*` | `90008` | `hp0_base` | `asymmetric` | `0.015` | `codes/v3/experiments/E038_p8_multiseed_and_selection/checkpoints/A10-aftc_backbone/seed_90008/policy_weights.npz` | `21764be1195c984edb1131e1d312475ae84271bff28632dbbdbf4a35ad92db7b` | `1d97a90474abc0aa0c4c6e08376f7c28faa6e44b56cf6cce1be25d705c23c82b` | `8b5013b85f3132ce2ffd7770f098ead24889995aa288f17f0e3f58228ab0d290` |

Visual summary: [`e38_val_comparison.png`](../../experiments/E038_p8_multiseed_and_selection/e38_val_comparison.png).

---

## 7. Decisions & Deviations (`IDs`)

- **[`D-27`](../../../../docs/research/DECISIONS.md) & [`AMEND-07`](../../PROTOCOL_AMENDMENTS.md) (in force):** Pre-`E-37`/`E-38` execution contract approved at HITL Gate #3.
- **[`D-28`](../../../../docs/research/DECISIONS.md) (`PROPOSED`):** Selects `A10b_asym_critic` (`hp0_base`, `asymmetric`, `eps_g = 0.015 N·m`, final `200k` checkpoint) as `A10_ccr_v3` and proposes freezing the `80`-actor `E-38` candidate manifest.
- **Execution Deviations (Operational Only, Zero Scientific Drift):**
  - `E-37` initial 4-worker run (`task-2390`) hit Windows IPC `WinError 1450` at `23/60` jobs; resumed at `--workers-train 3` (`task-2419`) cleanly (`0` corrupt `.pt.tmp`). Same `--workers-train 3` used for `E-38`.
  - Server restart at `2026-11-29 15:40` stopped `E-38` at `80/80` trained actors and `12,936` cached `val` episodes (`0` bad JSON lines); resumed cleanly from cache (`task-2568`) in `1,858.7 s`.
- **Known Limitations:**
  - `symptoms.py` `last_command.tau_request_nm` coupling into `_deficit_ema` / `_wall_deficit_ema` remains intentionally unchanged per `D-27` Q2 (no measurable effect at `eps_g = 0.015 N·m`; preserves `E-34`/`E-35` bit-identity; tracked as future work for higher-authority extensions).
  - `A9_rl_rta` CBF-QP clamps per-axis `[-0.015, 0.015]^3`, allowing Euclidean norm `sqrt(3)*0.015 = 0.02598 N·m`.

---

## 8. Risks, Blockers & Open Questions

1. **ST-Dropout `combined` Tail (`1/960` `LoC` on `A10b_asym_critic`, `s90007`):**
   - `100%` (`11/11`) of all `E-38` CCR-arm `LoC` rows (`A10a`: `2/960`, `A10b`: `1/960`, `A10-eps0.025`: `1/960`, `A10-noise_trained`: `1/960`, `A10-no_G`: `1/960`, `A10-no_alpha`: `1/960`, `A10-no_rho`: `2/960`, `A10-no_supervisor`: `2/960`) occurred exclusively in `combined` episodes combining RW effectiveness loss (`0.285–0.910`), RW torque bias (`0.025–0.030 N·m`), **and a `25–30 s` star-tracker dropout** (`~41–79 s`; e.g., `A10b` `s90007` on `val_combined_be132966b587`, `margin = 0.312`, `rms = 65.55°` vs matched `A7Z` `0.643°`, where `M3` triggered *after* / late in the excursion). `7/8` `A10b` seeds held `0/120` LoC.
   - By contrast, privileged `A6_rl_oracle_gate` achieved `0/960` LoC and `combined GMR = 0.3911` (`GMR = 0.7947` overall), confirming that the remaining tail risk comes from partial observability (`gamma_obs` / `alpha` / `M3` lag) during long ST dropouts rather than the training HP or clamp alone.
2. **Branch Narrative Alignment (`D-21`):**
   - On `val`, **`A10_ccr_v3` (`GMR = 1.0311`, `TV = 5.351 N·m`)** prevents the severe steady-state pointing degradation seen without capability gating (`A4` `GMR = 2.2014`, `A4@0.06` `3.7406`, `A9` `2.1507`, `A10-no_rho` `2.1280`), while improving modestly over `A7Z` in `nominal` (`0.9744`), `bias_stiction` (`0.9596`), `partial_eff` (`0.9973`), and `mismatch` (`0.9974`) — **consistent with Branch B (`D-21`)** rather than beating `A7Z` across regimes beyond the `H3` `0.85` practical margin.
   - Exploratory `A10-aftc_backbone` (`0.0%` LoC, `GMR = 0.8055`, `M3 FA = 0.0%`) performs comparably to `A8_aftc` (`GMR = 0.7384`) on controllable `val` cases without beating `A8`.

---

## 9. Decision

**`STOP`** after `E-38` per HITL Gate #3 contract (`D-27` / `D-28`) and await researcher review of:
1. `A10b_asym_critic` selection (`a10_selection_decision.json`).
2. `E-37`/`E-38` monitoring summaries (incl. `s90007` `val_combined_be132966b587` tail risk and Branch B validation evidence).
3. `D-28` (`PROPOSED`) & Candidate-Freeze Proposal (`candidate_freeze_proposal.json`, `80` trained actors + dual SHA-256 hashes).

---

## 10. Next Phase's Bounded Task & Prerequisites

- **Next Phase:** **`V3-P9` (Basilisk Physics Cross-Check)** followed by **`V3-P10` (Confirmatory Protocol & Candidate Freeze -> `HITL Gate #4`)**.
- **Prerequisites before `V3-P9` / `V3-P10`:**
  1. Researcher sign-off on `D-28` (`A10b_asym_critic` selection and Candidate-Freeze Proposal) and confirmation of whether `V3-P9` runs against the current frozen candidates as planned.
  2. Locked confirmatory regions (`test_ID`, `test_OOD`, `stress`, `test_reserve`) stay strictly sealed until **HITL Gate #4** (`TEST_UNLOCK.json`).
