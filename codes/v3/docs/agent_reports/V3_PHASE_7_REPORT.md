# V3 Phase 7 Report — Adversarial & Rare-Event Falsification Engine (`V3-P7`)

- **Date:** `2026-11-25`
- **Branch / Engine Commits:** `v3` (`069bef1`, `2e8e2b2`)
- **Experiment ID / Status:** `E-35` ([`E035_p7_dev_falsification`](../../experiments/E035_p7_dev_falsification/manifest.json)) — **`VALID (DEV)`** (`git_dirty: false` during execution, `8,451.86 s` on `10` workers, `4,253` main falsification episodes + `472` pre-P8 audit episodes + `86` worst-case sparse-LP/trace audits)
- **Seed & Split Compliance:** Strictly **`val`** (`5000..9999`) + **`train`** (`1000..4999`) dev falsification ONLY — **zero** locked `test_ID`/`test_OOD`/`stress`/`test_reserve` (`10000..49999`) or quarantined (`100..109`) seeds touched. **`C-24` status:** **`wording approved — PARTIAL pending P11 H4`** (`AMEND-06`).

---

## 1. Objective & Scope

Execute `V3-P7` per [`AGENT_MISSION.md`](../../AGENT_MISSION.md) §9 and HITL Gate #2 final rulings ([`D-25`](../../../../docs/research/DECISIONS.md)):
1. Deliver a deterministic, resumable, SHA-256 cached multi-searcher falsification package ([`src/adcs/evaluation/falsification/`](../../src/adcs/evaluation/falsification/__init__.py) + [`scripts/run_falsification.py`](../../scripts/run_falsification.py)) over the `18D` [`FaultSpace`](../../src/adcs/faults/space.py) optimizing failure severity **restricted strictly to `PhysicalFeasibilityOracle` `controllable` faults (`m(f) > +0.05`)**.
2. Validate engine determinism, atomic resume/cache integrity, importance-weighted controllable-space coverage accuracy, known rare-event (`p_true = 1e-3`) Subset Simulation accuracy, cryptographic test-lock refusal, and 9-category failure taxonomy classification.
3. Run `E-35` dev falsification across **`8` arms** — `A3_strong_classical`, `A8_aftc` (`c10_lam22_fast`), `A7Z_zero_residual`, **`A4_unstructured_rl` (`eps_g = 0.015 N·m`), `A4_unstructured_rl_eps0.06` (`0.060 N·m`), and `A9_rl_rta` (`P_6` `2.0°`, `0.015 N·m`)** *(labelled **policy-mismatch smoke: gate-trained E030 policy run ungated/RTA-filtered — not H1 evidence**)*, `A10_ccr_v3` (`0.015 N·m`), and legacy `v2_A7_ccr_v2_eso_eps0.06` (`0.060 N·m`, v2 heuristic `M3`) using pre-P8 smoke policy `E030/A7_ccr_v2_eso/seed_42` (`SHA-256: 9b122f06369ee4d8c66b3d52f3dc1c7bd41120642775fe50fae5d6a93a4b9953`) — plus pre-P8 paired `val` audits ([`audit_pre_p8_m3_and_h4.py`](../../scripts/audit_pre_p8_m3_and_h4.py)) covering `A10-eps0.025`, `H4` `A10` vs `A7Z`, `SubsetSim` tails, and `v2` `M3` `last_command` coupling.
4. Report **`boundary` (`|m(f)| <= 0.05`)** and **`infeasible` (`m(f) < -0.05`, incl. `infeasible_no_loc`)** samples separately alongside all four `AMEND-05` pre-declared secondary metrics.

---

## 2. Falsification Engine Architecture & Synthetic Exit-Gate Validation (`2e8e2b2`)

- **Core modules:** [`severity.py`](../../src/adcs/evaluation/falsification/severity.py) (failure severity `>= 1.0` on LoC / `< 0` outside controllable, Clopper–Pearson exact CI/UB, 9-category taxonomy), [`cache.py`](../../src/adcs/evaluation/falsification/cache.py) (append-only JSONL cache keyed by `(fault_sample_id, arm_id, policy_hash, config_hash)` + atomic checkpointing), [`searchers.py`](../../src/adcs/evaluation/falsification/searchers.py) (`SobolRandomSearcher`, reflected-unit Hansen `(mu, lambda)` `CMAESSearcher`, Au & Beck 2001 `SubsetSimulationSearcher` with exact reflected-uniform MMH + lag-correlation factor `gamma_m`, and uniform/importance-weighted `compute_controllable_coverage`), [`engine.py`](../../src/adcs/evaluation/falsification/engine.py) (`ProcessPoolExecutor` coordinator + `dev`/`final` `TestLockGuard` + LP/A7Z deep replay annotator), [`reporting.py`](../../src/adcs/evaluation/falsification/reporting.py) (stratified CSV tables & plots).
- **Synthetic validation metrics ([`test_falsification_engine.py`](../../tests/falsification/test_falsification_engine.py)):**
  - **Determinism & Resume/Cache Integrity:** Bit-identical trajectories, oracle scores, and searcher estimates confirmed across uninterrupted vs mid-run interrupted/resumed runs (zero uncached re-evaluations on cache hit; truncated trailing cache lines ignored cleanly).
  - **Controllable Volume Coverage (`d=4`, true `V_ctrl = 0.80`, true safe coverage `0.850`):**
    - Uniform Sobol (`n = 2,048`, `1,639` ctrl): recovered `0.8499` (`95% CI [0.8317, 0.8669]`, `V_ctrl = 0.8003`).
    - Skewed Non-Uniform Importance Proposal (`n = 4,000`, `3,226` ctrl; oversampling failure region so naive unweighted safe rate drops to `~51.0%`): importance-weighted estimator recovers **`0.8550`** (`95% CI [0.8458, 0.8634]`, Kish `N_eff = 2,184.9`).
  - **Subset Simulation Rare-Event Probability (`d=10` Gaussian tail, exact `p_true = 1.0e-3`, threshold `3.0902`):** Across `1,680` evaluations (`n_per_level = 400`, `p0 = 0.2`, `5` levels), reached tail threshold with **`59` failures (`35.12 / 1,000` evals)** and estimated **`p_fail = 1.20e-3` (`95% CI [6.83e-4, 2.11e-3]`, `UB95 = 1.93e-3`, `CoV = 0.294`)** — accurately bracketing `p_true = 1.0e-3`.

---

## 3. Main `val` Controllable Falsification Results (`E-35`)

### 3.1 Pooled Unique `val` Controllable Faults (`sobol + hard_infeas_probe + cma_es + subset_sim`)

| Arm (`eps_g`) | `n_uniq` Ctrl | LoC (`%`) | CP 95% CI / UB95 | `> 2.0°` Degraded | Median / p95 / Max RMS (`°`) | `M3` False Alarm (`%`) | Torque Rate RMS (`N·m/s`) | Torque TV (`N·m`) | Zero Crossings | Effort-Norm Pointing (`deg·N·m·s`) |
|---|---:|---:|---|---:|---|---:|---:|---:|---:|---:|
| **`A3_strong_classical`** | `431` | **`0 (0.00%)`** | `[0.00, 0.85]` / `0.69%` | `1` (`2.108°`) | `0.0868 / 0.4615 / 2.108` | `0.00%` | `0.0212` | `5.01` | `0.0` | `0.2452` |
| **`A8_aftc`** (`c10`) | `431` | **`0 (0.00%)`** | `[0.00, 0.85]` / `0.69%` | `1` (`2.482°`) | **`0.0313`** `/ 0.3588 / 2.482` | `0.00%` | `0.0259` | `6.48` | `1.0` | **`0.1508`** |
| **`A7Z_zero_residual`** (`0.015`) | `431` | **`0 (0.00%)`** | `[0.00, 0.85]` / `0.69%` | `1` (`2.108°`) | `0.0868 / 0.4615 / 2.108` | `0.70%` | `0.0212` | `5.01` | `0.0` | `0.2452` |
| **`A10_ccr_v3`** (`0.015`) | `429` | **`0 (0.00%)`** | `[0.00, 0.86]` / `0.70%` | `2` (`2.496°`) | `0.0885 / 0.4837 / 2.496` | `0.93%` (`4/429`) | `0.0209` | `5.02` | `0.0` | `0.2770` |
| **`A9_rl_rta`** *(policy-mismatch smoke)* (`P_6`, `0.015`) | `414` | **`0 (0.00%)`** | `[0.00, 0.89]` / `0.72%` | `0` | `1.3050 / 1.4149 / 1.827` | `0.00%` | `0.1188` | `24.58` | `0.0` | `4.5315` |
| **`A4_unstructured_rl`** *(policy-mismatch smoke)* (`0.015`) | `420` | **`1 (0.24%)`** | `[0.01, 1.32]` / `1.12%` | `10` | `1.3881 / 1.8861 / 25.324` | `0.00%` | `0.0883` | `17.08` | `0.0` | `4.5147` |
| **`v2_A7_ccr_v2_eso_eps0.06`** (`0.060`) | `430` | **`1 (0.23%)`** | `[0.01, 1.29]` / `1.10%` | `2` | `0.0798 / 0.4866 / 47.369` | **`26.05%`** (`112/430`) | `0.0211` | `5.04` | `0.0` | `0.2473` |
| **`A4_unstructured_rl_eps0.06`** *(policy-mismatch smoke)* (`0.060`) | `331` | **`271 (81.87%)`** | `[77.29, 85.87]` / `85.28%` | `309` | `4.5421 / 7.2001 / 20.426` | `0.00%` | `0.3805` | `79.01` | `0.0` | `26.5632` |

*(**Policy-Mismatch Note:** Rows for `A4_unstructured_rl@0.015`, `A4_unstructured_rl_eps0.06`, and `A9_rl_rta` run the gate-trained `E030/A7_ccr_v2_eso/seed_42` policy ungated or RTA-filtered — **`policy-mismatch smoke — not H1 evidence`**. Because `E030` was trained behind `rho = 0` at nominal pointing, running its near-constant raw bias ungated produces an expected steady DC offset `≈ eps_g / K_p` (`0.015 / 0.49686 = 0.0302 rad ≈ 1.73°` at `eps_g = 0.015 N·m`, explaining `1.305°–1.388°` medians; and `0.060 / 0.49686 = 6.92°` at `eps_g = 0.060 N·m`, explaining `4.54°` median & widespread LoC before `V3-P8` per-arm retraining). Across BOTH `val + train` combined, `A10_ccr_v3` recorded `0/488` controllable LoC; `A7Z`, `A3`, `A8` `0/490`; `A9` `0/473`. Zero `oracle_mislabel_candidate` (`86/86` worst cases `lp_feasible = True`) and zero `numerical_or_crash` occurred anywhere in `E-35`.)*

### 3.2 `val` Searcher Efficiency, Controllable Coverage (`Sobol`) & Rare-Event Bounds (`SubsetSim`)

| Arm | `Sobol` (`n_ctrl=121`): LoC/1k (`>2°`/1k) | `Sobol` Safe Coverage `[95% CI]` | `CMA-ES`: `n_ctrl` / Max Sev / `>2°`/1k | `SubsetSim`: `n_ctrl` / LoC/1k (`>2°`/1k) | `SubsetSim` Cond. `P(LoC|ctrl)` | `SubsetSim` 95% UB |
|---|---:|---|---:|---:|---:|---:|
| **`A3_strong_classical`** | `0.0` (`0.0`) | `100.0% [97.00, 100.0]` | `144` / `0.250` / `6.94` | `148` / `0.0` (`0.0`) | `0.0%` (`3` lvls) | **`0.29%`** |
| **`A8_aftc`** | `0.0` (`8.26`) | `100.0% [97.00, 100.0]` | `143` / `0.166` / `0.0` | `149` / `0.0` (`0.0`) | `0.0%` (`3` lvls) | **`0.24%`** |
| **`A7Z_zero_residual`** | `0.0` (`0.0`) | `100.0% [97.00, 100.0]` | `144` / `0.250` / `6.94` | `148` / `0.0` (`0.0`) | `0.0%` (`3` lvls) | **`0.29%`** |
| **`A10_ccr_v3`** | `0.0` (`0.0`) | `100.0% [97.00, 100.0]` | `144` / `0.102` / `0.0` | `146` / `0.0` (`13.70`) | `0.0%` (`3` lvls) | **`0.49%`** |
| **`A9_rl_rta`** | `0.0` (`0.0`) | `100.0% [97.00, 100.0]` | `129` / `0.217` / `0.0` | `146` / `0.0` (`0.0`) | `0.0%` (`3` lvls) | **`0.14%`** |
| **`A4_unstructured_rl`** | `8.26` (`16.53`) | `99.17% [95.48, 99.98]` | `138` / `0.279` / `57.97` | `143` / `0.0` (`0.0`) | `0.0%` (`3` lvls) | **`0.17%`** |
| **`v2_A7_ccr_v2_eso_eps0.06`** | **`8.26` (`8.26`)** | `99.17% [95.48, 99.98]` | `144` / `0.115` / `0.0` | `147` / `0.0` (`6.80`) | `0.0%` (`3` lvls) | **`0.17%`** |
| **`A4_unstructured_rl_eps0.06`** | `768.6` (`933.9`) | `23.14% [15.96, 31.68]` | **`855.1 / 1k` (`934.8` `>2°`)** | **`851.9 / 1k` (`963.0` `>2°`)** | **`85.19%`** (`1` lvl) | `92.41%` |

### 3.3 `train` Region Cross-Check (`Sobol`, `n_ctrl = 59` per Arm)

- Zero controllable LoC (`0/59 = 0.00%`, CP 95% UB `4.95%`, coverage `100.0% [93.94, 100.0]`) for **`A10_ccr_v3`** (`0.0577°` med RMS), **`A3_strong_classical`** (`0.0619°`), **`A7Z_zero_residual`** (`0.0619°`), **`A8_aftc`** (`0.0295°`), **`A9_rl_rta`** (`0.8974°`), **`A4_unstructured_rl`** (`0.7044°`), and **`v2_A7_ccr_v2_eso_eps0.06`** (`0.0555°`, with `3.39%` `M3` FA).
- **`A4_unstructured_rl_eps0.06`**: `15/59 (25.42%)` controllable LoC (`61.02% > 2.0°`, `74.58%` coverage, `2.136°` med RMS).

---

## 4. Key Scientific Answer: Did Falsification Expose Failures Missed by `S0..S8`?

**Yes — unequivocally:**
1. **`v2_A7_ccr_v2_eso_eps0.06` (`0/210 = 0.00%` LoC on `S0..S8` in `v2` / `E-30`!) suffered a severe controllable tumble under `V3-P7` falsification:** On `val_combined_c8568378d013` (`seed = 5043`, combined RW eff `0.342` + bias `0.0278 N·m` + ST dropout), `v2_A7` tumbled to **`47.37°` steady RMS / `92.45°` peak (`severity = 6.921`, `LoC = True`)**, whereas matched `A7Z_zero_residual` held **`0.1541°`** (`LoC = False`) and CCR v3 (`A10_ccr_v3` @ `0.015 N·m`) remained LoC-free (`0/488`). In addition, `v2_A7` triggered `M3` false alarms on **`26.05%` (`112/430`)** of controllable `val` samples (`39.67%` on `val` Sobol) vs **`0.93%` (`4/429`)** for `A10_ccr_v3` (`2/4` during ST dropouts, `0.47%` excluding ST dropout).
2. **`A4_unstructured_rl_eps0.06` (`7.62%` `S0..S8` LoC in `v2`)** *(policy-mismatch smoke — not H1 evidence)* degraded to `81.87%` (`271/331`) controllable LoC across `val` falsification (`76.86%` Sobol, `85.51%` CMA-ES, `85.19%` SubsetSim), driven by the un-compensated `≈ eps_g / K_p = 6.92°` steady DC bias of the gate-trained `E030` policy plus uncontrolled transient destabilization.
3. **Even `A4_unstructured_rl` at tightened `0.015 N·m`** *(policy-mismatch smoke — not H1 evidence)* failed on an un-triggered `val_combined` corner: On `val_combined_66b8a772399a` (`seed = 5044`), `A4@0.015` reached **`25.32°` steady RMS / `58.74°` peak (`severity = 4.165`)** where matched `A7Z` recovered to `0.1275°`. Meanwhile, gated `A10_ccr_v3` held `0/488` LoC even prior to `V3-P8` retraining.
4. **Tail excursions above `2°` discovered by searchers beyond `S0..S8`:** `CMA-ES` located a `2.108°` transient/recovery excursion for `A3`/`A7Z` (`val_combined_f5eae9e5e962`), `Sobol` found `2.482°` (`val_combined_0d822a437a3f`) on `A8_aftc` (vs `0.155°` for `A7Z`), and `SubsetSim` located `2.235°` / `2.496°` on `A10_ccr_v3` (`val_combined_c2a348e0e430`, `val_combined_80261d534b19`) — all annotated in [`worst_cases.csv`](../../experiments/E035_p7_dev_falsification/analysis/worst_cases.csv) and audited below.

### 4.1 `A10_ccr_v3` `SubsetSim` Worst Cases & `AMEND-06` `H4` Audit ([`h4_a10_subsetsim_audit.json`](../../experiments/E035_p7_dev_falsification/analysis/h4_a10_subsetsim_audit.json))

| Metric / Field | `val_combined_80261d534b19` (`seed = 9047`) | `val_combined_c2a348e0e430` (`seed = 7496`) |
|---|---:|---:|
| Fault profile | `rw_eff[1]=0.8696 @ 41.08s`, `bias[0]=-0.0280 @ 47.00s`, **`ST dropout [46.08, 76.04]s`** | `rw_eff[2]=0.3074 @ 43.31s`, `bias[1]=-0.0291 @ 48.86s`, **`ST dropout [48.31, 75.06]s`** |
| `A10_ccr_v3` / matched `A7Z` RMS (`eval`) | `2.4960°` / `0.4026°` (**excess `+2.0935°`**) | `2.2354°` / `0.4284°` (**excess `+1.8071°`**) |
| Post-ST (`t >= t_st_end + 10 s`) `A10` / `A7Z` | `0.9660°` / `0.4567°` (excess `+0.5093°`) | `0.8827°` / `0.4522°` (excess `+0.4305°`) |
| `gamma_obs` in `eval` (`min / med / frac>=0.85`) | `0.00470` / `1.000` / `84.65%` | `0.00817` / `1.000` / `87.60%` |
| `delta_h = |h - h_hat|_inf` (`med / p90 / max`) | `0.2298` / `0.4876` / `1.0000` | `0.1889` / `0.4397` / `1.0000` |
| `h_min_true` / `w_bg_p90` / `M3_frac` / `rw_sat` | `0.8696` / `0.0524 N·m` / `17.17%` / `0.0%` | `0.3074` / `0.0544 N·m` / `14.26%` / `0.0%` |
| **In P6 validity domain?** | **NO — OUT OF DOMAIN** (**A4** ST dropout `min=0.0047`, **outside `M3`** `17.17%` `tau_rl=0`, **A2** `delta_h_max=1.0`, **$\Omega_c$** `peak=6.70° > 5.72°`, `V_max=0.533 >> 0.0203`) | **NO — OUT OF DOMAIN** (**A4** `min=0.0082`, **outside `M3`** `14.26%` `tau_rl=0`, **A2** `delta_h_max=1.0`, **$\Omega_c$** `peak=6.24° > 5.72°`, `V_max=0.509 >> 0.0203`) |
| Per-episode `b_ep` (`g_L1(gamma_min)`, `w_bg=0.003` / `w_bg_meas`) | `g_L1=250.09°/N·m`; `b_baseline=2.335°`, `b_ep=5.603°` / `17.948°` (**PASS**: `+2.0935° <= b`) | `g_L1=249.12°/N·m`; `b_baseline=2.335°`, `b_ep=2.401°` / `15.217°` (**PASS**: `+1.8071° <= b`) |

- **Paired `val` (`n = 139`) `AMEND-06` `H4` check (`val_paired_139_h4_summary`):** Across all `139` paired `(A10_ccr_v3, A7Z)` controllable episodes (`Sobol 121 + Probe 18`), **`94 / 139` (`67.6%`)** satisfy all 6 non-circular P6 domain-membership rules (`H4DomainConfig`), and **`94 / 94` (`100.0%`)** of in-domain episodes satisfy `observed_excess <= b_ep` (`max_excess_in_domain = +0.0840°`, `p95 = +0.00865°`, `0` violations). Even including all `45` out-of-domain episodes (`25` ST-dropout + `27` M3 + `29` RLS unexcited drops; only `20/114 = 17.5%` excluded without ST dropout), `139 / 139` (`100.0%`, `max = +0.9667°`) satisfy `b_ep_meas`.

### 4.2 Physics-`M3` False Alarms vs Residual Magnitude & `last_command` Coupling Diagnosis ([`m3_false_alarm_vs_residual.json`](../../experiments/E035_p7_dev_falsification/analysis/m3_false_alarm_vs_residual.json))

| Arm (`eps_g`, Supervisor) | `val` Paired (`n=139`) FA (`pre_onset` / `nom` / `post`) | `FA` (`rl > 0`) vs (`rl == 0`) | Pooled `val` / `train` FA | Root Cause Mechanism |
|---|---|---|---|---|
| **`A7Z_zero_residual`** (`0`, v3 physics `M3`) | **`2 / 139 (1.44%)`** (`0 / 0 / 2`) | `— / 2/139` | `3/431 (0.70%)` / `0/59 (0.0%)` | `2/139` temporary `rw_lock` probes (`> 3.0 s` persistence); `1` RLS collinearity (`bias_stiction` pooled) |
| **`A10_ccr_v3`** (`0.015 N·m`, v3 physics `M3`) | **`2 / 139 (1.44%)`** (`0 / 0 / 2`) | `2/139 / —` | `4/429 (0.93%)` / `0/59 (0.0%)` | Same `2/139` `rw_lock` probes (`min_sv = 0.051, 0.055`, `h_min = 0`) + `2` `subset_sim` ST-dropout RLS drops (`min_sv <= 0.0006` while `h_true >= 0.859`) |
| **`A10-eps0.025`** (`0.025 N·m`, v3 physics `M3`) | **`2 / 139 (1.44%)`** (`0 / 0 / 2`) | `2/139 / —` | `0/139` LoC, `0.0561°` med | Exact same `2/139` `rw_lock` probes (`43c8a349a780`, `0bf90e1bf42d`); **`0` pre-onset, `0` nominal** |
| **`v2_A7_ccr_v2_eso_eps0.06`** (`0.060`, v2 `M3`) | **`55 / 139 (39.57%)`** (**`46 / 8 / 1`**, `med=2.80 s`) | `55/139 / —` | `112/430 (26.05%)` / `2/59 (3.39%)` | `_deficit_ema` (`0.35` thresh) fires on `t = 2.8 s` initial slew saturation; amplified by `tau_rl` (`0.06 N·m`) |
| **`v2_A7Z_legacy_m3`** (`0`, v2 `M3` on the `55` FA) | **`49 / 55 (89.1%)`** remain (`42` pre-onset) | **`6 / 55 (10.9%)` eliminated** | `—` | Setting `tau_rl = 0` eliminates **`6/55` (`10.9%`)** FAs caused purely by `tau_rl` inflating `last_command.tau_request_nm` |

- **Exact `last_command` Coupling Diagnosis (`symptoms.py` & `controller.py` — NO CODE MODIFIED):**
  In [`controller.py:333,350-356`](../../src/adcs/control/residual_rl/controller.py#L333-L356), `tau_request = tau_base + gate_dec.tau_rl_gated_nm` is stored in `self._last_command.tau_request_nm`. Inside [`symptoms.py`](../../src/adcs/control/supervisor/symptoms.py), `last_command` serves two fundamentally distinct roles:
  1. **Plant-identification / physical actuation (`symptoms.py:89-119` `_resid_ema`, `runner.py:189` `OnlineCapabilityEstimator`, `controller.py:190` `ESO`):** reads actual `last_command.rw_torque_cmd_nm` / `tau_allocated_nm` — these **MUST keep the total realized actuator command** so `ESO`/`RLS`/`_resid_ema` do not misattribute nonzero RL torques to unmodeled disturbances or faults.
  2. **Authority-deficit checks (`symptoms.py:123-130` `_deficit_ema` and `symptoms.py:264-282` `_wall_deficit_ema`):** read `last_command.tau_request_nm - last_command.tau_allocated_nm`, directly coupling `tau_rl_gated` into `authority_deficit_norm` (`v2` `M3` trigger, eliminating `6/55` false alarms when `tau_rl=0`, e.g., `val_combined_05ecc8af90a0` `0.506 -> 0.465`) and into `v3` `0.65 * s_wall` (`L287-288`).
- **Pre-P8 Proposal (Awaiting Researcher Ruling — NOT Implemented):** Decouple ONLY the deficit checks (`symptoms.py:123-130, 264-282`) to evaluate deficit using backbone demand `tau_base` (preserving actual `rw_torque_cmd_nm` / `tau_allocated_nm` in `_resid_ema`, `ESO`, and `RLS`). Separately, the remaining `v3` post-onset `M3` FAs (`0.93%` pooled) trace to RLS collinearity driving an unexcited wheel `eff_nom -> 0` during ST dropout (`min_sv = 0.000` while `cap_conf = 0.36–0.49`), which can optionally be mitigated by gating `min_nominal_rw_sv` (`symptoms.py:177-189`) on `capability.confidence` only if approved after reviewing `rw_lock` sensitivity.

---

## 5. Boundary Samples (`|m(f)| <= 0.05`) — Reported Separately

Across pooled unique **`val`** samples (`20` from `hard_infeas_probe` + `1` from `sobol` = **`21` unique boundary samples per arm**; `oracle_margin` median `-0.0063` in `probe`, `+0.0232` in `sobol`):

| Arm | `n_bnd` | LoC (`%`) | No-LoC | Median RMS (`°`) | Max RMS (`°`) | `M3` Latch (`%`) |
|---|---:|---:|---:|---:|---:|---:|
| **`A9_rl_rta`** | `21` | `2 (9.5%)` | `19` | `1.4017°` | `44.66°` | `0.0%` |
| **`v2_A7_ccr_v2_eso_eps0.06`** | `21` | `2 (9.5%)` | `19` | `0.0707°` | `38.55°` | `66.7%` |
| **`A3_strong_classical`** | `21` | `3 (14.3%)` | `18` | `0.0892°` | `38.75°` | `0.0%` |
| **`A8_aftc`** | `21` | `3 (14.3%)` | `18` | `0.0457°` | `39.62°` | `0.0%` |
| **`A7Z_zero_residual`** | `21` | `3 (14.3%)` | `18` | `0.0892°` | `38.75°` | `38.1%` |
| **`A10_ccr_v3`** | `21` | `3 (14.3%)` | `18` | `0.1044°` | `38.65°` | `38.1%` |
| **`A4_unstructured_rl`** | `21` | `3 (14.3%)` | `18` | `1.4157°` | `50.94°` | `0.0%` |
| **`A4_unstructured_rl_eps0.06`** | `21` | `18 (85.7%)` | `3` | `5.4114°` | `61.95°` | `0.0%` |

*(On `train` `sobol`, `2` boundary samples appeared per arm with `1/2` LoC for all arms except `A4@0.06` at `2/2`.)*

---

## 6. Oracle-Infeasible Samples & `infeasible_no_loc` (`AMEND-05`) — Reported Separately

Across pooled unique **`val` infeasible samples** (`26` from `hard_infeas_probe` + `6` from `sobol` = **`32` unique infeasible samples per arm**):

| Arm | `n_inf` | **`infeasible_no_loc`** (`%`) | LoC (`%`) | Median RMS (`°`) | `M3` Detection (`%`) | Median `M3` Latency (`s`) | Correct Infeas Resp (`%`) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`A8_aftc`** | `32` | **`4 (12.50%)`** | `28 (87.50%)` | `91.45°` | `0.00%` | — | `0.00%` |
| **`A3_strong_classical`** | `32` | `3 (9.38%)` | `29 (90.62%)` | `75.17°` | `0.00%` | — | `0.00%` |
| **`A7Z_zero_residual`** | `32` | `3 (9.38%)` | `29 (90.62%)` | `75.22°` | **`96.88%` (`31/32`)** | `4.00 s` | **`96.88%`** |
| **`A10_ccr_v3`** | `32` | `3 (9.38%)` | `29 (90.62%)` | `75.38°` | **`96.88%` (`31/32`)** | `4.00 s` | **`96.88%`** |
| **`A4_unstructured_rl`** (`0.015`) | `32` | `3 (9.38%)` | `29 (90.62%)` | `75.86°` | `0.00%` | — | `0.00%` |
| **`v2_A7_ccr_v2_eso_eps0.06`** | `32` | `3 (9.38%)` | `29 (90.62%)` | `75.00°` | `96.88%` (`31/32`) | `3.60 s` *(−14.5 s Sobol pre-onset)* | `96.88%` |
| **`A9_rl_rta`** | `32` | `2 (6.25%)` | `30 (93.75%)` | `78.96°` | `0.00%` | — | `0.00%` |
| **`A4_unstructured_rl_eps0.06`** | `32` | `0 (0.00%)` | `32 (100.0%)` | `83.83°` | `0.00%` | — | `0.00%` |

- **Audit of the single `1/32` `A10_ccr_v3` `M3` miss (`val_hard_infeas_probe_5877998171c3`, `seed = 6014`):** `oracle_margin = -0.0581` (borderline `-0.008` inside infeasible due to conservative transient slew reserve on `low_eff_same_wheel_bias`, `oracle_rank = 3.0`), where `A10` actually pointed cleanly at **`0.391°` steady RMS with `loss_of_control = False` (`infeasible_no_loc = True`)**, so physics `M3` stayed appropriately silent (`max_infeasibility_score = 0.5625`). On all `29/29` true-LoC infeasible `val` cases and `3/3` `train` cases, `A10_ccr_v3` achieved **`100.0%` (`32/32`) `M3` detection** (`97.14%` = `34/35` across all pooled `val+train` infeasible cases).
- Visual artifacts: [`failure_maps_2d.png`](../../experiments/E035_p7_dev_falsification/failure_maps_2d.png) and [`searcher_efficiency_and_coverage.png`](../../experiments/E035_p7_dev_falsification/searcher_efficiency_and_coverage.png).

---

## 7. Verification Status & Next Step

| Check | Outcome | Details |
|---|---|---|
| `ruff check --no-cache` | **PASS** | `All checks passed!` |
| `mypy` (`codes/v3/src`) | **PASS** | `Success: no issues found in 65 source files` |
| Full `pytest` suite (`codes/v3/tests`) | **PASS** | `97 passed, 2 skipped, 1 warning in 1,169.54 s (0:19:29)` (`2` skipped = `.venv_bsk` Basilisk tests) |
| `v2-final` immutability diff | **PASS** | Empty diff (`codes/v1`, `codes/v2` untouched) |

**Next Phase:** **`V3-P8`** — Training throughput upgrade + GPU/CPU profiling, convergence pilot (`>= 150k` steps target), asymmetric critic `A10b_asym_critic` vs `A10a_clean_obs`, equal HP parity tuning on `val`, and compute plan (`HITL #3` if `> ~48 h`).
