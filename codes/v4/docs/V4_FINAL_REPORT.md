# CCR v4 Final Processor-in-the-Loop Verification Report (`V4_FINAL_REPORT.md`)

**Mission Scope (`D-37` / `D-38` / `D-39`):** Dual-target **Processor-in-the-Loop (`PIL`)** engineering verification of the frozen `CCR v3` fault-tolerant satellite attitude controller (`A10_ccr_v3`, `seed_90001` actor `.npz` `3f532c3d...`) paired with its shared zero-residual classical backbone (`A7Z_zero_residual`, `CARE-LQR + ESO + Kulhavý (1987) directional RLS + M3 supervisor`). All spacecraft dynamics, geomagnetic field (`IGRF-14` deg `13`), sensor suites, and actuator faults run on the Plant & Emulation Host (**PEH**) desktop driving live physical hardware targets:
- **`T1` — `NUCLEO-H563ZI` (`STM32H563ZIT6` Rev Z):** Bare-metal Arm Cortex-M33 (`250 MHz`, single-precision hardware FPU `fpv5-sp-d16`, `2 MB` Flash, `640 KB` SRAM, `TZEN = 0xC3`, `COM18 @ 921600` COBS + CRC-16/CCITT). Sealed `ccr_v4_t1.bin` (`75,632 B`, `SHA-256: 4a2c4491...`), weights `9488a112...`, `0` heap, `0` soft-double symbols.
- **`T2-RT` — `Raspberry Pi 5` (`BCM2712` Cortex-A76):** Embedded Linux (`Debian GNU/Linux 12 aarch64`, `2.40 GHz` `performance` governor, Active Cooler) running `Linux 6.12.87+rpt-rpi-v8-rt #1 SMP PREEMPT_RT` with core isolation (`isolcpus=3 nohz_full=3 rcu_nocbs=3 irqaffinity=0-2`, `SCHED_FIFO=80`, `mlockall`) over Gigabit Ethernet UDP (`<RPI_ETH_LINKLOCAL_IP>`, ports `55400` [`ccr_t2_f32` `54ff493f...`] and `55401` [`ccr_t2_f64` `754c395e...`]; bench addresses stored locally in untracked `codes/v4/.env.local`).

**Permitted Core Statement (`D-37` / `C-15` Governance):**
> *"Processor-in-the-loop verified numerical parity and measured timing margin on an STM32H563 (Cortex-M33) microcontroller and a Raspberry Pi 5 single-board computer at the 5 Hz control rate, with emulated sensors and actuators."*

Zero edits were made to frozen `codes/v1/`, `codes/v2/`, or `codes/v3/` (`git diff --stat v3 -- codes/v1 codes/v2 codes/v3` is empty), and zero `v3` `test_ID` / `test_OOD` / `stress` / `test_reserve` (`10000..49999`) or quarantined `100..109` seeds were accessed. All V4 experiments (`E-44..E-50`) executed strictly on `val` replay (`8760..8839`) and fresh disjoint seeds (`70000..75014`).

---

## 1. Pre-Registered Hypotheses Scorecard (`P-H1..P-H6`, Frozen at `v4-pil-freeze`)

| ID | Pre-Registered Hypothesis (`RESEARCH_PROTOCOL_V4.md`) | Registry Provenance | Primary Observed Outcomes (`T1` & `T2-RT`) | Verdict |
|---|---|---|---|---|
| **P-H1** | **Lockstep Numerical Parity vs. Host C99** (`100%` LoC, `med \|ΔRMS\| <= 0.002°`, `max <= 0.01°`, `M3` `±1` step `>= 99%`) | `E-44`, `E-45`, `E-46`, **`E-48`** | **T1 `f32` vs Host C99 (`100` eps):** `0/100` LoC flips (`UB95 = 2.951%`), `med = 5.169e-07°`, `max = 1.676e-05°`, `M3 = 100.0%` (`22/22`); open-loop `70/70` (`56k` steps) `0` outliers. **T2-RT `f32` vs Host C99 (`100` eps):** `0/100` flips (`UB95 = 2.951%`), `med = 0.0°`, `max = 1.042e-05°`, `M3 = 100.0%` (`22/22`). | **SUPPORTED** |
| **P-H2** | **Target Step Execution Timing Margin** (`<= 20%` of `200 ms` = `<= 40.0 ms`; `T2-RT` `0` misses `> 40 ms` across `>= 10^6` periods; `throttled=0x0`) | `E-45`, `E-46`, **`E-47`**, `E-49` | **T1 `DWT->CYCCNT` (measured maxima, not formal WCET, `14,400` steps):** `A10` med `96,365` cyc (`385.46 µs`), max **`96,884` cyc (`387.54 µs` = `0.1938%`, `516.08×` margin)**; `A7Z` max `39,165` cyc (`156.66 µs`); `0` IWDG resets. **T2-RT loaded `stress-ng` (soft-RT `CLOCK_MONOTONIC`):** `cyclictest` (`1M × 200 µs`): `p50=1`, `p99=11`, **`Max=83 µs`**, **`0` misses `> 40 ms`**, `0` overflows `> 500 µs`; `ccr_t2_f32` max **`94.222 µs`** (`0.0471%`, `2,122.6×`), `ccr_t2_f64` max **`105.871 µs`** (`0.0529%`, `1,889.1×`); `throttled=0x0`. | **SUPPORTED** |
| **P-H3** | **Memory & Allocation Determinism** (`T1` `0` heap, stack HWM `<= 50%` of `16,384 B`; `T2` `mlockall`, `0/0` post-init page faults) | `E-45`, `E-46`, **`E-47`**, `E-48..E-50` | **T1:** `0` heap (`malloc` absent), `0` `__aeabi_d*`, stack HWM **`2,840 / 16,384 B` (`17.33%`)**. **T2-RT:** `mlockall` verified (`HELLO` mask `0x7`), **`0 / 0`** minor/major page faults across every run (`E-46`, loaded `E-47`, `E-48`, loaded `E-49`, `E-50`). | **SUPPORTED** |
| **P-H4** | **`Mode RT` (`5 Hz` Wall-Clock) vs. `Mode L` Equivalence** *(engineering verification, small `n`)* | **`E-49`** | **`T1 f32` (`n = 10` pairs):** `ΔLoC = 0` (`0/10` RT, `UB95 = 25.887%`), **`GMR_reg = 1.000004`** `[0.999988, 1.000019]`, `max RTT = 7.651 ms`, `max jitter = 5.784 ms` (`1` flagged). **`T2-RT f32` (loaded `stress-ng`, `n = 10` pairs):** `ΔLoC = 0` (`UB95 = 25.887%`), **`GMR_reg = 0.999993`** `[0.999969, 1.000017]`, `max RTT = 35.174 ms` (`> 97%` non-compute OS/host tail), `0` flagged, `0/0` page faults. | **SUPPORTED** *(eng. small `n`)* |
| **P-H5** | **Communications & Fault Recovery Determinism** *(engineering verification, small `n`)* | `E-44`, **`E-49`** | **`20/20` (`100%`, `UB95 = 13.911%`) finite recovery** across `5` fault classes × `2` targets (`UB95 = 77.639%` per `n = 2` fault×target cell): `drop_burst_gt_nmiss`, `crc_corrupt_burst`, `nan_inf_sensor_inject`, `mid_episode_target_reset` (`T1` SWD / `T2-RT` `SIGKILL`), and `40 s` `forced_overrun_rt` (`watchdog_trips = 1`); **`16/16` (`UB95 = 17.075%`)** full `160 s` inside `SuccessCriteria`. | **SUPPORTED** *(eng. small `n`)* |
| **P-H6** | **Cross-Target Consistency (`T1`, `T2`, `Python f64`)** (`T1 f32` vs `T2 f32` within `PIL_TOLERANCES`; `T2 f64` vs `Py f64` `<= 1.0e-09°` / `<= 1.0e-11 N·m`) | `E-45`, `E-46`, **`E-48`** | **`T1 f32` vs `T2-RT f32`:** `0/100` `FastRK4` (`UB95 = 2.951%`, `med = 2.222e-07°`, `max = 1.699e-05°`) and `0/20` `Basilisk 2.12.2` (`UB95 = 13.911%`, `med = 1.303e-07°`, `max = 8.514e-06°`) flips; `100%` `M3`. **`T2-RT f64` vs `Python f64`:** `FastRK4` `max = 1.983e-06°`, `Basilisk` `max = 4.011e-07°` (`120/120` UDP Mode L); **`E-46` (`4k` steps) `max \|Δrw\| = 6.835e-13 N·m` & `E-48` (`8k` steps) `max \|Δrw\| = 5.356e-13 N·m`**, `0` mode mismatches. | **SUPPORTED** |

---

## 2. Cross-Target Architecture & Quantitative Comparison Matrix

| Metric / Property | Host Python `f64` (`v3` Ref) | Host C99 `f32` (`E-44`/`E-48`) | `T1 NUCLEO-H563ZI` (`f32`) | `T2-RT Raspberry Pi 5` (`f32`) | `T2-RT Raspberry Pi 5` (`f64`) |
|---|---|---|---|---|---|
| **Architecture & Clock** | Desktop CPU (`64-bit`) | WSL2 x86_64 (`gcc 13.3.0`) | Cortex-M33 (`250 MHz`) | Cortex-A76 (`2.40 GHz`, CPU 3) | Cortex-A76 (`2.40 GHz`, CPU 3) |
| **OS / Execution Model** | Windows CPython | Linux user-space | Bare-metal main loop + `TIM6` | `6.12.87-rt` `SCHED_FIFO=80` | `6.12.87-rt` `SCHED_FIFO=80` |
| **Link & Framing (`ICD_V4`)** | In-process | Loopback UDP / TCP-COBS | USB VCP `921600` COBS+CRC16 | Direct `eth0` UDP+CRC32 (`:55400`) | Direct `eth0` UDP+CRC32 (`:55401`) |
| **Flash / Code Footprint** | — | Host binary | `.text 48,092 B` / `.rodata 26,828 B` (`bin 75,632 B`) | ELF static links (`v4` `O2`) | ELF static links (`v4` `O2`) |
| **RAM / Stack / Heap** | Dynamic | Dynamic | `.data 104 B`, `.bss 5,752 B`, **`2,840 B` stack HWM**, **`0` heap** | `mlockall`, **`0 / 0` page faults** | `mlockall`, **`0 / 0` page faults** |
| **Loaded Step Time `A10` (`p50 / max`)** | `~1,816 µs` (`E-42`) | `16.69 / 236.40 µs` (`E-44` idle) | **`385.46 / 387.54 µs`** (`DWT`) | **`25.91 / 94.22 µs`** (soft-RT) | **`29.13 / 105.87 µs`** (soft-RT) |
| **RL Residual Step Overhead** | — | `+5.35 µs` | **`+57,548.5` cyc (`+230.19 µs`)** | `+6.64 µs` (med) | `+8.68 µs` (med) |
| **`200 ms` Step Margin Factor** | `> 60×` | `> 840×` | **`516.08×`** (`0.1938%`) | **`2,122.6×`** (`0.0471%`) | **`1,889.1×`** (`0.0529%`) |
| **OS Wakeup `cyclictest` (`1M × 200 µs`)** | — | — | Deterministic IRQ (`0` misses) | `p50 1 / p99 11 / Max 83 µs` | (shared kernel CPU 3) |
| **`E-48` Ctrl `A10` vs `A7Z` (`n=45`) `GMR_reg`** | **`0.9447`** (`p=0.00077`) | **`0.9447`** (`p=0.00077`) | **`0.9447`** (`p=0.00077`) | **`0.9447`** (`p=0.00077`) | **`0.9447`** (`p=0.00077`) |
| **`E-48` `A10` / `A7Z` Controllable LoC (`n=45`)** | `0/45` / `0/45` | `0/45` / `0/45` | `0/45` / `0/45` | `0/45` / `0/45` | `0/45` / `0/45` |

---

## 3. Experiment Traceability (`E-44..E-50`) & Key Scientific Findings

| Registry ID | Phase | Scope (`Disjoint Seeds / Steps`) | Key Outcome |
|---|---|---|---|
| **[`E-44`](../experiments/E044_peh_sil_regression/e44_summary.json)** | `V4-P1` | `198` SIL eps (`8810..8839` + `70000..70059`), host C99 normal + ASan/UBSan + `600` fuzz tests | `C6` reproduced (`med 8.443e-06°`, `0` LoC flips), Mode RT jitter baseline & fault hooks verified. |
| **[`E-45`](../experiments/E045_t1_bringup_golden/e45_summary.json)** | `V4-P2` | `80` `T1` eps (`8760..8809` + `70200..70209`, `56k` open-loop + `10` closed-loop) | `0` soft-doubles, `0` heap, `70/70` golden parity (`max \|Δrw\| 4.673e-06 N·m`), `DWT max 387.84 µs`. |
| **[`E-46`](../experiments/E046_t2_bringup_golden/e46_summary.json)** | `V4-P3` | Dual-kernel (`Stock` + `PREEMPT_RT`) `T2` bring-up (`70+10+10+5` eps per kernel) | `cyclictest` idle max `7/6 µs`, `0/0` page faults, pure-`f64` `max \|Δrw\| = 6.835e-13 N·m`. |
| **[`E-47`](../experiments/E047_timing_memory_freeze/e47_summary.json)** | `V4-P4` | `54` eps (`14.4k` steps/build, `70220..70237`) + `1M` loaded `cyclictest` under `stress-ng` | Locked `v4-pil-freeze` (`33/33` manifest hashes); `T1` stack `2,840 B`, `T2-RT` max `83 µs`, `10/10` NaN finite. |
| **[`E-48`](../experiments/E048_pil2_mode_l/e48_summary.json)** | `V4-P5` | `590` live `Mode L` eps (`500` `FastRK4` `71000..71049` + `80` `Basilisk 2.12.2` `71100..71109` + `10` pure-`f64`) | **`P-H1` & `P-H6` SUPPORTED**, `0` outliers, identical `GMR_reg = 0.9447` across all `5` platforms. |
| **[`E-49`](../experiments/E049_pil3_mode_rt_faults/e49_summary.json)** | `V4-P6` | `100` live eps (`73000..73016`): `P-H4` `Mode RT` (`40`), `P-H5` faults (`20`), `H8` delay sweep (`40`) | **`P-H4`, `P-H5`, `H8` SUPPORTED**: `GMR(RT/L) ~ 1.000`, `20/20` fault/SWD/`SIGKILL` recovery, `<=200 ms` `0/32` LoC. |
| **[`E-50`](../experiments/E050_pil_realism/e50_summary.json)** | `V4-P7` | `180` live eps (`75000..75014`): `ideal`, `nominal` (`12b`, MTQ-blank, `30ms`), `severe` (`10b`, `60ms`) | **`0/180` LoC** (`UB95 = 18.104%`/cell); with `n = 15`/cell, no `A10` vs `A7Z` difference detectable under realism (equivalence not tested). |

### Core Takeaways & Clarification Sections
1. **Cross-Platform Attribution Invariance (`E-48`):** Both the `0/45` (`UB95 = 6.44%`) controllable fault-survivability of the shared `CARE-LQR + ESO + Kulhavý` backbone and the sub-margin pointing gain of the bounded CCR residual (`GMR_reg = 0.9447`, `p_Holm = 0.000770` on `FastRK4`, `0.9364` on `Basilisk 2.12.2`) transfer without numerical erosion from desktop `Python float64` onto both a bare-metal `float32` Cortex-M33 MCU and an embedded `PREEMPT_RT` SBC.
2. **Real-Time Pacing & `T2-RT` RTT Timestamp Decomposition (`E-49` `P-H4`, Engineering Verification, Small `n`):** Under `5 Hz` synchronous wall-clock pacing (`n = 10` pairs/target, `0/10` RT LoC, `UB95 = 25.887%`), closed-loop trajectories match virtual lockstep (`GMR_reg(RT/L) = 1.000004` on `T1`, `0.999993` on `T2-RT`). Decomposing the `T2-RT` peak RTT (`35.174 ms` on `73001 A7Z` vs. `T1` `7.651 ms`) from archived `E-49`, loaded `E-47` (`e47_t2_f32_episodes.csv`), and idle `E-46` timestamps shows: Pi controller compute = **`0.084 ms`** (`0.24%`, `<= 0.125 ms` across `E-49`), Pi `recvfrom`/`sendto` + framing (`rx_to_tx - step`) = **`<= 0.18 ms`** (`~0.5%`, anchored at `<= 0.263 ms` total on `E-47` even during `34.954 ms` RTT), idle Ethernet UDP wire + stack = **`0.573 ms`** (`~1.6%`), and the remaining **`~34.3–34.9 ms` (`> 97%`)** is **non-compute OS/host tail latency** across Windows PEH non-RT UDP scheduling and RPi 5 non-isolated `eth0` IRQ/softirq load under `stress-ng` (not separable further without per-step wire timestamps).
3. **`P-H5` Deterministic Fault Recovery Table (`E-49`, Engineering Verification, Small `n = 20`, `UB95 = 13.911%` Finite / `17.075%` Full `160 s`):**

| Fault Class (`Seed`, `Horizon`) | Target(s) | Recovery Latency vs. `N_miss = 2` | Post-Recovery `MEKF / RLS / M3` State | Episode Outcome |
|---|---|---|---|---|
| `drop_burst_gt_nmiss` (`73010`, `160 s`, steps `{200..203}`) | `T1`, `T2-RT` | `watchdog_trips = 2` zero torque after `consec_misses > 2`; resumes `1` step after burst (`step 204`) | **Persisted** (no reset) | `0/4` LoC (`0.053° / 0.065°`, `m3 = 281`) |
| `crc_corrupt_burst` (`73011`, `160 s`, `{150..152, 300..301}`) | `T1`, `T2-RT` | `watchdog_trips = 1` at `152` (`3 > 2`), hold at `{300, 301}`; resumes `1` step after burst (`153, 302`) | **Persisted** (bad CRC frames rejected before state update) | `0/4` LoC (`0.034° / 0.035°`, `m3 = -1`) |
| `nan_inf_sensor_inject` (`73012`, `160 s`, `{120..122, 350..351}`) | `T1`, `T2-RT` | `0`-step detection (`watchdog_trips = 0`); resumes `1` step after valid frames (`123, 352`) | **Persisted without NaN contamination** (`M3` latch at `120`, finite safe output) | `0/4` LoC (`0.054° / 0.057°`, `m3 = 120`) |
| `mid_episode_target_reset` (`73013`, `160 s`, step `200` `T1` SWD / `T2` `SIGKILL`) | `T1`, `T2-RT` | `0` simulated steps missed in `Mode L` (`~0.7–1.8 s` reboot while sim paused) | **Re-initialized & warm-started** via `HELLO` + `MSG_CFG_RESET` at `t = 40 s`. Monotonic uptime before reset → uptime after reboot/relaunch: `T1` `626.53 s → 1.809 s` (`A10`), `13.95 s → 1.809 s` (`A7Z`); `T2-RT` `59,545.4 s → 7.234 s` (`A10`), `96.11 s → 0.704 s` (`A7Z`) | `0/4` LoC (`0.083° / 0.089°`, `m3 = 249`) |
| `forced_overrun_rt` (`73016`, `40 s` `Mode RT`, `15 ms` lag + `{80..82}` drops) | `T1`, `T2-RT` | `watchdog_trips = 1` at `82`; synchronous `5 Hz` pacing resumes `1` step after burst (`step 83`) | **Persisted** (`hold`/`zero` safe state, `max jitter 0.047–0.201 ms`) | `4/4` finite watchdog recoveries; **why `16/20` not `20/20` full `160 s`:** scoped to `40 s` (`200` steps), ending at `eval_window_start_s = 40.0 s` before the initial `~33°` slew settles (`RMS ~15°`, `loc = True` by construction) |

4. **`E-50` Sensor & Actuator Realism Study (`180` Episodes, `0/180` LoC, `UB95 = 18.104%` per `n = 15` Cell):**
   - **Realism Attribution (`A10_ccr_v3 / A7Z_zero_residual`):** With `n = 15` scenarios per cell, no `A10` vs `A7Z` difference was detectable under emulated sensor/actuator non-idealities (equivalence not tested). The residual was trained on idealized sensor models; realism-randomized training is future work.

| Target | Profile | `n_pairs` | `A10 / A7Z` Med RMS (°) | `GMR_reg(A10 / A7Z)` | `95% Boot CI` | `p_Holm` | `T1` vs `T2` `med / max \|ΔRMS\|` (°) |
|---|---|---:|---:|---:|---|---:|---:|
| `T1 f32` | `ideal_baseline` | `15` | `0.0340 / 0.0354` | **`0.9383`** | `[0.8899, 0.9795]` | `0.002563` | `6.6e-08 / 7.2e-06` |
| `T2-RT f32` | `ideal_baseline` | `15` | `0.0340 / 0.0354` | **`0.9383`** | `[0.8919, 0.9782]` | `0.002563` | *(same pairs)* |
| `T1 f32` | `realism_nominal` (`12b`, MTQ-blank `400`, `30 ms`) | `15` | `0.0486 / 0.0532` | `0.9827` | `[0.9446, 1.0211]` | `0.908386` | `1.1e-05 / 0.0109` |
| `T2-RT f32` | `realism_nominal` | `15` | `0.0561 / 0.0532` | `0.9940` | `[0.9568, 1.0286]` | `0.908386` | *(same pairs)* |
| `T1 f32` | `realism_severe` (`10b`, `16`-lvl MTQ, `60 ms`) | `15` | `0.1873 / 0.1988` | `0.9510` | `[0.8805, 1.0132]` | `0.908386` | `0.0207 / 0.2442` *(quantizer/switching sensitivity)* |
| `T2-RT f32` | `realism_severe` | `15` | `0.1967 / 0.1789` | `0.9499` | `[0.8612, 1.0449]` | `0.427979` | *(0 LoC flips)* |

---

## 4. Visual Artifacts (`codes/v4/docs/figures/`)

All five figures in [`FIGURES_INDEX_V4.md`](FIGURES_INDEX_V4.md) regenerate bit-identically via `python codes/v4/scripts/reproduce_v4_analysis.py` from archived CSVs/JSONs without hardware:
- `fig_v4_01_timing_breakdown.png` (`E-47` 9-block MCU `DWT->CYCCNT` & `T1`/`T2-RT` `40 ms` margins)
- `fig_v4_02_cyclictest_jitter.png` (`E-46`/`E-47` `1M`-period loaded `PREEMPT_RT` latency histogram & tail)
- `fig_v4_03_pil2_parity_attribution.png` (`E-48` `Mode L` `|ΔRMS|` tolerances & 5-platform `GMR_reg` forest plot)
- `fig_v4_04_pil3_mode_rt_and_h8_delay.png` (`E-49` `Mode RT` vs `Mode L` parity & `H8` `0..400 ms` delay knee)
- `fig_v4_05_pil_realism_study.png` (`E-50` `ideal`/`nominal`/`severe` realism degradation & attribution curves)

---

## 5. Limitations & Governance Boundaries (`C-12`, `C-15`)

1. **PIL Simulation Boundary (`C-15`):** All dynamics, geomagnetic vectors, reaction wheels, magnetorquers, star trackers, and faults were emulated on the desktop PEH rather than physical torque-bench actuators or optical stimulators; physical hardware-in-the-loop (HIL), air-bearing testing, and radiation/vacuum qualification remain future work outside `V4`.
2. **Timing Terminology (`C-15`):** `T1` `DWT->CYCCNT` timings (`<= 387.54 µs`) are measured target cycle maxima over exercised PIL episodes and are not formal static abstract-interpretation WCET bounds; `T2-RT` Linux `CLOCK_MONOTONIC` timings (`<= 105.87 µs`) are soft real-time measurements.
3. **PEH Host Pacing Jitter:** Because the plant loop executed on non-RT Windows, `1/10` `Mode RT` episodes on `T1` flagged the pre-registered `5.0 ms` PEH host jitter warning (`5.784 ms`), while total link RTT stayed `<= 7.651 ms` (`<< 200 ms`).
4. **Coarse Quantizer & Switching Sensitivity (`E-50`):** Under `realism_severe` (`10-bit` + `16`-level MTQ PWM + `||m|| > 0.05` blanking), tiny `float32` FMA rounding deltas (`~1e-7`) between Cortex-M33 and Cortex-A76 flip discrete quantizer/switching boundaries on single trajectories (`max |ΔRMS| = 0.2442°`) without causing any LoC flips or altering ensemble `A10/A7Z` ratios (`0.9510` vs `0.9499`).
5. **Single Controller Specimen & Realism Training Scope:** Only frozen `CCR v3` `seed_90001` (trained on idealized sensor models) paired with `A7Z_zero_residual` was compiled to flash/ELF per `v3-final.1` and `D-37`; realism-randomized training and dual-rate supervisor redesign (`Q-16`) remain future work.
6. **Zero Formal Guarantees (`C-12`) & Sealed Provenance:** `C-12` remains permanently `FORBIDDEN`. Sealed environment snapshots (`codes/v4/experiments/E046_t2_bringup_golden/t2_env_rt.json` in `P4_SEALED_MANIFEST.json`, and `docs/research/TEST_UNLOCK.json`) are retained immutable per manifest integrity; bench credentials/IPs/paths are stored only in untracked `codes/v4/.env.local`.
