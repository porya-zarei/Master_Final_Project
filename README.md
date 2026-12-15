# Fault-Tolerant Attitude Control of Satellites Using Reinforcement Learning (M.Sc. Thesis)

**Author:** Pouria Zarei (M.Sc. Control Engineering, University of Tehran)  
**Advisor:** Dr. Mohammad-Javad Yazdanpanah  
**Release State:** Branches `master` & `v4` (`v4-final.1`) | Confirmatory Scientific Core: `v3` (`v3-final.1`) | Legacy Archive: `v2` (`v2-final`) & `v1`

> **Scientific Verdict (`D-32`: `Branch B (with NI caveat)`):** Under explicit local assumptions (`A1–A6`), capability-gated residual Soft Actor-Critic (`CCR v3`) complies **100.00% (`6,876 / 6,876`)** with its discrete-time per-episode bounded-influence invariant (`<= 3.15%` bound consumed), preserves **`0 / 300`** controllable out-of-distribution (OOD) loss of control (`UB95 = 0.99%`) while suppressing the `4×` torque chatter and `25%–75%` adversarial replay crashes of unconstrained and CBF-filtered RL wrappers, and transfers with `100.0%` LoC concordance to **Basilisk 2.12.2** (`612` pairs). Paired causal attribution establishes that OOD survivability over adaptive sliding-mode FTC (`5/300` OOD LoC; `36.43%` CMA-ES failures) belongs to the classical **CARE-LQR + ESO + Kulhavý (1987) directional-forgetting** backbone, while residual RL yields reproducible yet sub-noise-floor (`0.012°–0.019°` < `0.0496°` three-axis star-tracker noise floor and `< 0.05°` practical margin) in-distribution refinement with a `+4.49 s` settled-recovery trade-off.
>
> **Processor-in-the-Loop Extension (`D-37`):** *"Processor-in-the-loop verified numerical parity and measured timing margin on an STM32H563 (Cortex-M33) microcontroller and a Raspberry Pi 5 single-board computer at the 5 Hz control rate, with emulated sensors and actuators."*

<p align="center">
  <img src="codes/v3/docs/paper/figures/fig01_architecture.png" alt="CCR v3 Closed-Loop Architecture" width="49%" />
  <img src="codes/v4/docs/figures/fig_v4_01_timing_breakdown.png" alt="V4 Dual-Target PIL Block Timing and Margin" width="49%" />
</p>

---

## 1. Repository Structure (`v1 → v2 → v3 → v4`)

| Path | Status | Role in Thesis & Publication |
|---|---|---|
| [`codes/v4/`](codes/v4/) | **COMPLETE (`v4-final.1`)** | Dual-target ANSI C99 **Processor-in-the-Loop (`PIL`)** verification (`E-44`–`E-50`) on bare-metal **NUCLEO-H563ZI** (ARM Cortex-M33, `250 MHz`, USB COBS/CRC-16) and **Raspberry Pi 5** (`PREEMPT_RT` Linux `6.12.87-rt`, `2.40 GHz` core 3 isolated, GbE UDP/CRC-32) with emulated plant physics & sensors ([`V4_FINAL_REPORT.md`](codes/v4/docs/V4_FINAL_REPORT.md)) |
| [`codes/v3/`](codes/v3/) | **FROZEN CORE (`v3-final.1`)** | Pre-registered **CCR v3** simulation, theory (`A1–A6`), falsification, **Basilisk 2.12.2** cross-validation, offline `reproduce_analysis.py` harness, and *Aerospace Science and Technology* LaTeX submission package (`E-30`–`E-43`) |
| [`codes/v2/`](codes/v2/) | **FROZEN (`v2-final`)** | Initial non-privileged `h_true`-isolated ADCS platform (`100 kg`, 3 orthogonal RWs + 3 MTQs, `5 Hz` / `100 Hz` RK4, IGRF-14, gravity gradient + dipole, 6-state MEKF, Basilisk `8/8` check); superseded by `v3` (`D-20`) |
| [`codes/v1/`](codes/v1/) | **ARCHIVED** | Early stiction/friction proof-of-concept (`satellite_adcs`, `E-01`–`E-24`) preserved untouched for provenance |
| [`docs/research/`](docs/research/) | **AUTHORITATIVE** | Living governance: [`CLAIMS_TABLE.md`](docs/research/CLAIMS_TABLE.md), [`DECISIONS.md`](docs/research/DECISIONS.md) (`D-01`–`D-40`), [`EXPERIMENT_REGISTRY.md`](docs/research/EXPERIMENT_REGISTRY.md) (`E-01`–`E-50`), [`THESIS_MASTER_PLAN.md`](docs/research/THESIS_MASTER_PLAN.md) |
| [`papers/`](papers/) & [`reports/`](reports/) | **REFERENCE** | Literature PDFs and historical `v1` milestone archives |

---

## 2. Confirmatory Simulation & Cross-Validation (`CCR v3`: `E-42`, `E-41`)

Across **99,206 locked simulation episodes** (`88,006` Part A confirmatory + `11,200` Part B Sobol/CMA-ES/replay adversarial falsification; `test_reserve` untouched behind `TestLockGuard`) and **7,344 Basilisk/perturbation episodes** (`E-41`), pre-registered hypothesis families `F1–F3` establish:

| Regime | Arm | Episodes | Ctrl LoC | LoC UB95 (%) | $\mathrm{GMR}_{\mathrm{reg}}$ | IQM (°) | p95 (°) | $\mathrm{CVaR}_{10}$ (°) | RMST (s) | Torque TV (N·m) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Nominal-Test** | `A10_ccr_v3` | 2,400 | **0/300** | 0.99 | **0.8791** | 0.0462 | 0.1051 | 0.1113 | 6.813 | **4.889** |
| **Nominal-Test** | `A3 / A7Z` (Backbone) | 300 | **0/300** | 0.99 | 1.0000 | 0.0613 | 0.1294 | 0.1399 | 7.794 | 4.891 |
| **Nominal-Test** | `A8_aftc` (ASMC-FTC) | 300 | **0/300** | 0.99 | 0.7279 | 0.0296 | 0.0558 | 0.0618 | **2.324** | 6.110 |
| **Nominal-Test** | `A6_rl_oracle_gate` (priv.) | 2,400 | **0/300** | 0.99 | 0.8217 | 0.0387 | 0.0804 | 0.0937 | 5.619 | 4.700 |
| **Nominal-Test** | `A9_rl_rta` (CBF-RTA) | 2,400 | **0/300** | 0.99 | 1.5867 | 0.1219 | 0.2469 | 0.2577 | 6.316 | 23.523 |
| **Nominal-Test** | `A4_unstructured_rl` | 2,400 | **0/300** | 0.99 | 1.6538 | 0.1279 | 0.2769 | 0.2894 | 6.437 | 18.926 |
| **OOD-Test** | `A10_ccr_v3` | 2,400 | **0/300** | 0.99 | **0.9535** | 0.0566 | 0.2728 | **0.3987** | 6.857 | **5.275** |
| **OOD-Test** | `A3 / A7Z` (Backbone) | 300 | **0/300** | 0.99 | 1.0000 | 0.0624 | 0.2775 | 0.4322 | 7.142 | 5.259 |
| **OOD-Test** | `A8_aftc` (ASMC-FTC) | 300 | 5/300 | 3.47 | 1.0309 | 0.0463 | 1.7508 | 3.3628 | 8.369 | 6.799 |
| **OOD-Test** | `A6_rl_oracle_gate` (priv.) | 2,400 | **0/300** | 0.99 | 1.8317 | 0.1217 | 2.4285 | 2.4890 | 6.546 | 6.085 |
| **OOD-Test** | `A9_rl_rta` / `A4_unstruct.` | 2,400 | **0/300** | 0.99 | 2.709 / 3.149 | 0.285 / 0.330 | 0.619 / 0.914 | 0.704 / 0.989 | 6.98 / 7.20 | 23.04 / 19.61 |
| **Stress-Test** | `A10_ccr_v3` / `A3/A7Z` | 2,400 / 300 | 10/300 / 9/300 | 5.59 / 5.18 | 0.966 / 1.000 | 0.108 / 0.119 | 4.682 / 4.559 | 8.137 / 7.928 | 12.54 / 12.84 | 5.673 / 5.666 |
| **Stress-Test** | `A8_aftc` (ASMC-FTC) | 300 | 22/300 | 10.31 | 1.3772 | 0.1379 | 16.0320 | 33.6271 | 17.261 | 7.093 |

- **Kulhavý (1987) Directional Forgetting (`D-29`, `E-39`):** Eliminated constant-bias covariance collapse (`A3_v2_estimator` OOD `CVaR10` `1.5000° → 0.4322°` for `A3/A7Z`, `0.3987°` for `A10_ccr_v3`) under evaluated conditions.
- **Adversarial Tail & Ablations:** `A8_aftc` suffers `47/129 (36.43%)` CMA-ES OOD LoC failures vs. `0/144` (`A3/A7Z`) and `0/136` (`A10_ccr_v3`); `A9_rl_rta` and `A4_unstructured_rl` fail `12/16 (75%)` and `4/16 (25%)` adversarial replays vs. `0/16` (`A10`). Single-factor ablations prove the need deadzone `rho` is essential (`2.6636×` RMS loss when removed), while trust scaling `alpha` and directional projection `G` do not improve average steady RMS (`H7.2/3`, refuting `v2` `C-11`).
- **Basilisk `2.12.2` & Delay Boundary (`E-41`):** `612` paired trajectories yield `0/612` vs. `0/612` LoC (`GMR_reg = 0.9948×`); stability holds through `200 ms` delay (`0/288` LoC across sweeps), with symmetric backbone instability at `400 ms` (`12.5%` `A10` / `11.1%` `A3/A7Z` LoC).

---

## 3. Dual-Target Processor-in-the-Loop Verification (`CCR v4`: `E-44`–`E-50`)

Frozen `A10_ccr_v3` (`seed_90001`) and `A7Z_zero_residual` (`CARE-LQR + ESO + Kulhavý RLS + M3`) were exported verbatim to static-memory ANSI C99 (`0` dynamic allocation, `0` recursion) and exercised against desktop PEH orbital dynamics (`disjoint seeds 70000..75014`):

| Metric / Execution Target | Host C99 (`f32`) | `T1` `STM32H563ZI` (`f32`) | `T2-RT` `Raspberry Pi 5` (`f32`) | `T2-RT` `Raspberry Pi 5` (`f64`) |
|---|---|---|---|---|
| **Processor & OS Model** | WSL2 x86-64 Linux | Bare-metal Cortex-M33 (`250 MHz`) | `6.12.87-rt` `SCHED_FIFO=80` (CPU 3) | `6.12.87-rt` `SCHED_FIFO=80` (CPU 3) |
| **Memory / Stack Footprint** | Host binary | `75,632 B` Flash; `2,840 B` stack (`17.33%`); `0` heap; `0` soft-double | `mlockall`; `0/0` post-init page faults | `mlockall`; `0/0` post-init page faults |
| **Loaded Step Compute (`p50 / max`)** | `16.69 / 236.40 µs` (idle) | **`385.46 / 387.54 µs`** *(DWT cycle maxima, not formal WCET)* | **`25.91 / 94.22 µs`** *(soft-RT `CLOCK_MONOTONIC`)* | **`29.13 / 105.87 µs`** *(soft-RT `CLOCK_MONOTONIC`)* |
| **Margin vs. `200 ms` (`5 Hz`) Step** | `> 840×` | **`516.08×`** (`0.1938%`) | **`2,122.6×`** (`0.0471%`) | **`1,889.1×`** (`0.0529%`) |
| **`E-48` Mode L Parity (`590` eps)** | Reference | `0/100` LoC flips (`med 5.17e-7° / max 1.68e-5°`) | `0/100` LoC flips (`med 0.0° / max 1.04e-5°`) | `1.98e-6°`; `8k`-step `max \|\Delta\tau\| = 5.36e-13 N·m` |
| **Controllable `GMR_reg` (`n=45`)** | `0.9447` (`p=0.00077`) | `0.9447` (`p=0.00077`, `Bsk 0.9364`) | `0.9447` (`p=0.00077`, `Bsk 0.9364`) | `0.9447` (`p=0.00077`, `Bsk 0.9364`) |

- **OS Latency (`E-47`):** Under `stress-ng` background CPU/VM/IO/socket contention on cores 0–2, `1,000,000`-period `cyclictest` on isolated core 3 measured `p50 = 1 µs`, `p99 = 11 µs`, **`Max = 83 µs`** (`0` misses `> 40 ms`, `throttled=0x0`).
- **Mode RT & Fault Recovery (`E-49`, engineering verification, small `n`):** `P-H4` `Mode RT = Mode L` (`0/10` RT LoC, `UB95 = 25.89%`; `T2-RT` `35.174 ms` RTT peak decomposes into `0.084 ms` Pi compute, `<= 0.18 ms` framing, `0.573 ms` idle wire, and `> 97%` non-compute Windows/Linux IRQ tail). `P-H5` achieved `20/20` finite (`UB95 = 13.91%`; `16/16` full `160 s`, `UB95 = 17.08%`) recovery across drops, CRC corruption, `0`-step NaN latches, mid-episode `T1` SWD / `T2` `SIGKILL` resets, and `40 s` forced overruns.
- **Emulated Sensor/Actuator Realism (`E-50`, `180` eps, `0/180` LoC, `UB95 = 18.10%`/cell):** With `n = 15` scenarios per cell, no `A10` vs `A7Z` difference was detectable under emulated sensor/actuator non-idealities (`nominal` `0.9827`/`0.9940`, `severe` `0.9510`/`0.9499`; equivalence not tested). The residual was trained on idealized sensor models; realism-randomized training is future work.

---

## 4. Key Deliverables & Governance Links

- **Journal Manuscript Package (*Aerospace Science and Technology*, `elsarticle-num`):**
  - Full markdown draft & outline: [`PAPER_DRAFT_V3.md`](codes/v3/docs/paper/PAPER_DRAFT_V3.md) | [`PAPER_OUTLINE_V3.md`](codes/v3/docs/paper/PAPER_OUTLINE_V3.md)
  - Submission directory (`23` flat files, `52/52` verified DOIs/URLs): [`submission_ast/`](codes/v3/docs/paper/submission_ast/) | Compiled `29`-page PDF: [`manuscript_ast.pdf`](codes/v3/docs/paper/submission_ast/manuscript_ast.pdf) | [`HIGHLIGHTS.md`](codes/v3/docs/paper/submission_ast/HIGHLIGHTS.md)
- **Technical Reports & Thesis Plan:**
  - [`FINAL_RESEARCH_REPORT_V3.md`](codes/v3/docs/FINAL_RESEARCH_REPORT_V3.md) | [`V4_FINAL_REPORT.md`](codes/v4/docs/V4_FINAL_REPORT.md) | [`THESIS_MASTER_PLAN.md`](docs/research/THESIS_MASTER_PLAN.md)
- **Governance & Provenance:**
  - [`CLAIMS_TABLE.md`](docs/research/CLAIMS_TABLE.md) | [`DECISIONS.md`](docs/research/DECISIONS.md) | [`EXPERIMENT_REGISTRY.md`](docs/research/EXPERIMENT_REGISTRY.md) | [`AI_ASSISTANCE_DISCLOSURE.md`](codes/v3/AI_ASSISTANCE_DISCLOSURE.md)

---

## 5. Offline Reproducibility & Verification Commands

Regenerate all confirmatory tables/figures from archived datasets with **zero re-simulation and zero connected hardware** (run from repo root `E:\Education\Master\Final_Project`):

```powershell
# 1. CCR v3 deterministic reproduction + provenance & hygiene audit
python codes/v3/scripts/reproduce_analysis.py
python codes/v3/scripts/audit_final.py

# 2. CCR v4 PIL deterministic figure reproduction + quality checks
python codes/v4/scripts/reproduce_v4_analysis.py
python -m ruff check codes/v4 --exclude codes/v4/targets/stm32h563/third_party
python -m mypy --config-file codes/v3/pyproject.toml --explicit-package-bases --follow-imports=silent --ignore-missing-imports codes/v4/peh codes/v4/scripts codes/v4/tests
python -m pytest codes/v4/tests -q

# 3. Embedded C99 ICD_V4 host normal & ASan/UBSan test suites (WSL2)
wsl -e bash -lc "cd /mnt/e/Education/Master/Final_Project/codes/v4/icd && make clean all test test_san"
```

---

## 6. Explicit Boundaries (`C-12`, `C-15`, `D-20`)

1. **No Unconditional Assertions:** Pointing-excess compliance (`6,876/6,876`) is strictly conditioned on discrete-time assumptions `A1–A6` within the closed-form per-episode envelope `b_ep` rather than an unconditional safety assertion.
2. **PIL Emulation Boundary:** `T1` and `T2-RT` benchmarks establish numerical parity and measured step timing margins (`<= 387.54 µs` DWT maxima on MCU; `<= 105.87 µs` soft-RT on SBC) against desktop-emulated orbital dynamics, sensors, and actuators (`D-37`); physical bench HIL (reaction-wheel dynamometers, optical stimulators, air-bearing tables), formal static WCET proofs, realism-randomized RL training, dual-rate `M3` (`Q-16`), and skewed 4-wheel pyramids remain future work.
3. **Historical `v2` Reclassification:** Early `v2` `E003` (`E-29`) remains archived on `v2-final` as **Design-Informing (`PARTIAL`, `D-20`)** and was superseded by `v3`/`v4`.
