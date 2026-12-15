# CCR v4 Final Processor-in-the-Loop Verification Report (`V4_FINAL_REPORT.md`)

**Mission Scope (`D-37` / `D-38` / `D-39`):** Dual-target **Processor-in-the-Loop (`PIL`)** engineering verification of the frozen `CCR v3` fault-tolerant satellite attitude controller (`A10_ccr_v3`, `seed_90001` actor `.npz` `3f532c3d...`) paired with its shared zero-residual classical backbone (`A7Z_zero_residual`, `CARE-LQR + ESO + Kulhavý (1987) directional RLS + M3 supervisor`). All spacecraft dynamics, geomagnetic field (`IGRF-14` deg `13`), sensor suites, and actuator faults run on the Plant & Emulation Host (**PEH**) desktop driving live physical hardware targets:
- **`T1` — `NUCLEO-H563ZI` (`STM32H563ZIT6` Rev Z):** Bare-metal Arm Cortex-M33 (`250 MHz`, single-precision hardware FPU `fpv5-sp-d16`, `2 MB` Flash, `640 KB` SRAM, `TZEN = 0xC3`, `COM18 @ 921600` COBS + CRC-16/CCITT). Sealed `ccr_v4_t1.bin` (`75,632 B`, `SHA-256: 4a2c4491...`), weights `9488a112...`, `0` heap, `0` soft-double symbols.
- **`T2-RT` — `Raspberry Pi 5` (`BCM2712` Cortex-A76):** Embedded Linux (`Debian GNU/Linux 12 aarch64`, `2.40 GHz` `performance` governor, Active Cooler) running `Linux 6.12.87+rpt-rpi-v8-rt #1 SMP PREEMPT_RT` with core isolation (`isolcpus=3 nohz_full=3 rcu_nocbs=3 irqaffinity=0-2`, `SCHED_FIFO=80`, `mlockall`) over Gigabit Ethernet UDP (`169.254.63.100`, ports `55400` [`ccr_t2_f32` `54ff493f...`] and `55401` [`ccr_t2_f64` `754c395e...`]).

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
| **P-H4** | **`Mode RT` (`5 Hz` Wall-Clock) vs. `Mode L` Equivalence** (`ΔLoC <= 0`, paired `GMR_reg(RT/L) <= 1.05`, jitter `> 5 ms` flagged) | **`E-49`** | **`T1 f32` (`10` pairs):** `ΔLoC = 0` (`0/10` RT, `UB95 = 25.887%`), **`GMR_reg = 1.000004`** `[0.999988, 1.000019]`, `max RTT = 7.651 ms`, `max jitter = 5.784 ms` (`1` flagged). **`T2-RT f32` (loaded `stress-ng`, `10` pairs):** `ΔLoC = 0` (`UB95 = 25.887%`), **`GMR_reg = 0.999993`** `[0.999969, 1.000017]`, `max RTT = 35.174 ms`, `0` flagged, `0/0` page faults. | **SUPPORTED** |
| **P-H5** | **Communications & Fault Recovery Determinism** (`100%` safe fallback/recovery `<= N_miss = 2` on drops, CRC errors, resets, NaNs, overruns) | `E-44`, **`E-49`** | **`20/20` (`100%`, `UB95 = 13.911%`) finite recovery** across `drop_burst_gt_nmiss`, `crc_corrupt_burst`, `nan_inf_sensor_inject`, genuine mid-run hardware resets (`T1` SWD `626.5→1.81 s`; `T2-RT` `SIGKILL` `59,545→7.23 s`), and `forced_overrun_rt` (`watchdog_trips=1`); `16/16` (`UB95 = 17.075%`) full `160 s` inside `SuccessCriteria`. | **SUPPORTED** |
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
| **[`E-50`](../experiments/E050_pil_realism/e50_summary.json)** | `V4-P7` | `180` live eps (`75000..75014`): `ideal`, `nominal` (`12b`, MTQ-blank, `30ms`), `severe` (`10b`, `60ms`) | **`0/180` LoC**; quantization & latency lift RMS (`1.20–2.70×`), moving `A10` vs `A7Z` below noise floor (`p_Holm = 0.43–0.91`). |

### Core Takeaways Supporting Thesis & Paper Contributions
1. **Cross-Platform Attribution Invariance (`E-48`):** Both the `0/45` (`UB95 = 6.44%`) controllable fault-survivability of the shared `CARE-LQR + ESO + Kulhavý` backbone and the sub-margin pointing gain of the bounded CCR residual (`GMR_reg = 0.9447`, `p_Holm = 0.000770` on `FastRK4`, `0.9364` on `Basilisk 2.12.2`) transfer without numerical erosion from desktop `Python float64` onto both a bare-metal `float32` Cortex-M33 MCU and an embedded `PREEMPT_RT` SBC.
2. **Real-Time Pacing, Recovery & Delay Margin (`E-49`):** Under `5 Hz` synchronous wall-clock pacing and active multi-core memory/IO stress, closed-loop trajectories remain indistinguishable from virtual lockstep (`GMR_reg(RT/L) = 1.000004` on `T1`, `0.999993` on `T2-RT`). Both targets execute deterministic watchdog holds and recover cleanly from burst packet loss, corrupted CRC frames, `NaN` sensor frames, and genuine mid-run resets (`T1` SWD hardware reset; `T2-RT` `SIGKILL` relaunch), while confirming on real hardware the `<= 200 ms` `H8` tolerance (`0/32` LoC) vs. `400 ms` shared-backbone phase-margin erosion.
3. **Quantization, Blanked Magnetometer & Actuator-Lag Realism (`E-50`):** Introducing realistic `10–12 bit` ADC/DAC quantization, `1`-step ST latency + jitter, `400/800` MTQ-active magnetometer blanking steps, `30–60 ms` RW lag, and coarse MTQ PWM produces `0/180` LoC across both targets while erasing `A10` vs `A7Z` significance (`p_Holm = 0.428–0.908`), independently confirming `v3`'s `Branch B` conclusion inside an embedded sensor/actuator envelope.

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
4. **Coarse Quantizer / Switching Sensitivity (`E-50`):** Under `realism_severe` (`10-bit` + `16`-level MTQ PWM + `||m|| > 0.05` blanking), tiny `float32` FMA rounding deltas (`~1e-7`) between Cortex-M33 and Cortex-A76 flip discrete switching boundaries on single trajectories (`max |ΔRMS| = 0.2442°`) without causing any LoC flips or changing ensemble behavior.
5. **Single Controller Specimen:** Only frozen `CCR v3` `seed_90001` paired with `A7Z_zero_residual` was compiled to flash/ELF per `v3-final.1` and `D-37`; dual-rate supervisor redesign (`Q-16`) remains out of scope.
6. **Zero Formal Guarantees (`C-12`):** `C-12` remains permanently `FORBIDDEN`; unconditional stability, formal proof, or flight readiness cannot be claimed from finite PIL testing.
