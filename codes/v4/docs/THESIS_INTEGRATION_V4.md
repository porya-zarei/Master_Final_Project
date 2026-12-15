# V4 Thesis Integration & Publication Addendum Guide (`THESIS_INTEGRATION_V4.md`)

**Objective:** Integrate finalized `V4` dual-target Processor-in-the-Loop (`PIL`) results (`E-44..E-50`, tag `v4-final`) cleanly into the master's thesis (*"Fault-Tolerant Attitude Control of Satellites Using Reinforcement Learning"*) and the *Aerospace Science and Technology* manuscript/addendum while preserving frozen `v3` core results (`Branch B with NI caveat`) and strict `C-12`/`C-15` boundaries.

---

## 1. Thesis Integration Map (Extending `codes/v3/docs/thesis/THESIS_CHAPTER_MAP_V3.md`)

| Thesis Section | Source Reports & Artifacts (`v4`) | Registry Provenance | Figures | Target Quantitative Summary |
|---|---|---|---|---|
| **Chapters 1–6** *(Untouched Scientific Core)* | `FINAL_RESEARCH_REPORT_V3.md` (`v3-final.1`) | `E-01..E-43` | `FIGURES_INDEX.md` | Preserves `E-42` `Branch B (with NI caveat)`, `H1–H8`, `6,876/6,876` `b_ep` pass, `0/300` OOD LoC, `E-41` Basilisk parity (`C-01..C-28`). |
| **§7.5.1 Dual-Target PIL Architecture (`ICD_V4` & PEH)** | `ICD_V4.md`, `SETUP_T1_STM32H563.md`, `SETUP_T2_RPI5.md`, `V4_PHASE_1_REPORT.md` | `E-44`, `E-45`, `E-46` | — | Documents `104 B` sensor / `80 B` actuator / `96 B` telemetry wire framing, COBS+CRC-16 on `COM18 @ 921600` (`T1`), UDP+CRC-32 on Gigabit `eth0` (`T2`), `HELLO` SHA-256 gate, and `0` soft-double/heap `T1` glue (`bin = 75,632 B`, `ccr_t2_f32`/`f64`). |
| **§7.5.2 Lockstep & Cross-Target Numerical Parity (`P-H1`, `P-H6`)** | `V4_PHASE_2_REPORT.md`, `V4_PHASE_3_REPORT.md`, `V4_PHASE_5_REPORT.md`, `V4_FINAL_REPORT.md` | `E-45`, `E-46`, `E-48` | `fig_v4_03_pil2_parity_attribution.png` | `70/70` (`56k`-step) open-loop golden parity; `590` `E-48` live `Mode L` episodes (`FastRK4` `n=500` + `Basilisk 2.12.2` `n=80` + `10` pure-`f64`): `0` LoC flips (`UB95 2.951%`), `T1` vs `C99` `med 5.169e-07°`, `T2` vs `C99` `med 0.0°`, `T2 f64` `max \|Δrw\| = 5.356e-13 N·m`, and identical `GMR_reg = 0.9447` (`p_Holm = 0.000770`) across all `5` platforms. |
| **§7.5.3 Bare-Metal Cycle Maxima & `PREEMPT_RT` Soft-RT Jitter (`P-H2`, `P-H3`)** | `V4_PHASE_4_REPORT.md`, `V4_FINAL_REPORT.md` | `E-46`, `E-47` | `fig_v4_01_timing_breakdown.png`, `fig_v4_02_cyclictest_jitter.png` | `T1` `DWT->CYCCNT` (`14.4k` steps): `A10` med `385.46 µs` / max `387.54 µs` (`0.1938%` of `200 ms`, `516.08×`), `A7Z` max `156.66 µs`, `+230.19 µs` RL overhead, stack HWM `2,840/16,384 B` (`17.33%`), `0` heap. Loaded `T2-RT`: `1M × 200 µs` `cyclictest` `Max 83 µs` (`0` misses `> 40 ms`), `f32`/`f64` max `94.22 / 105.87 µs` (soft-RT), `0/0` page faults, `throttled=0x0`. |
| **§7.5.4 `Mode RT` Pacing, Fault Recovery & Realism Sensitivity (`P-H4`, `P-H5`, `H8`, `V4-P7`)** | `V4_PHASE_6_REPORT.md`, `V4_PHASE_7_REPORT.md`, `V4_FINAL_REPORT.md` | `E-49`, `E-50` | `fig_v4_04_pil3_mode_rt_and_h8_delay.png`, `fig_v4_05_pil_realism_study.png` | `P-H4`: `GMR(RT/L) = 1.000004` (`T1`) / `0.999993` (`T2-RT`), `0` RT LoC; `P-H5`: `20/20` (`UB95 13.911%`) recovery incl. CRC, NaN, `T1` SWD reset & `T2` `SIGKILL`; `H8`: `0/32` LoC `<= 200 ms`, `400 ms` backbone knee; `E-50` realism: `0/180` LoC across `12b/10b` ADC/DAC, `400/800` MTQ-blanking steps, and `30–60 ms` RW lag. |
| **§8.4 Future Work (Bench HIL Transition)** | `V4_FINAL_REPORT.md`, `RISK_REGISTER_V4.md` | `D-37`, `D-39` | — | Next phase connects physical reaction-wheel torque/speed benches, optical star-tracker/gyro stimulators, and `Q-16` dual-rate `M3` studies without retroactive edits to `v3`/`v4` artifacts. |

---

## 2. Q1 Journal Paper PIL Addendum (*Aerospace Science and Technology* Note / Section)

Can be inserted verbatim as a concise *"Embedded Processor-in-the-Loop Realization & Timing Audit"* subsection:
- **Key Summary Prose:** *"To assess onboard deployability without altering the frozen controller weights or feedback law, the trained residual policy and shared CARE-LQR/ESO/Kulhavý estimator stack were exported to static-memory ANSI C99 and verified in closed-loop processor-in-the-loop (PIL) execution on both a bare-metal ARM Cortex-M33 microcontroller (STM32H563ZI, 250 MHz, single-precision hardware FPU, 75.6 KB flash image, 2,840 B peak stack, zero dynamic heap) and an isolated-core PREEMPT_RT Linux ARM Cortex-A76 board (Raspberry Pi 5, 2.4 GHz, mlockall, zero post-init page faults). Across 590 lockstep and Basilisk 2.12.2 co-simulated episodes and 100 5 Hz wall-clock episodes including injected CRC faults, NaN sensor frames, mid-episode processor resets, and multi-core background contention, both hardware targets reproduced desktop float64 trajectories within `<= 1.70e-05` deg RMS delta and zero loss-of-control flips, preserving identical A10-vs-A7Z pointing attribution (`GMR_reg = 0.9447`, `p_Holm = 0.000770`). Target step computation peaked at `387.54 us` (`0.194%` of the `200 ms` period) on the microcontroller (DWT cycle maximum, distinct from formal static WCET) and `94.22 us` in soft real-time float32 on Linux (`1M`-cycle loaded cyclictest max `83 us`), while simulated 10-bit/12-bit quantization, reaction-wheel lag, and active-magnetorquer magnetometer blanking elevated pointing noise symmetrically above the residual refinement floor without inducing loss of control across 180 hardware episodes."*

---

## 3. Allowed Claims Governance (`D-37`, `C-12`, `C-15`)

- **Unchanged Forbidden Boundaries:** Zero claims of `guarantee`, `certified`, `proven`, `provably safe` (`C-12`), and zero claims of `flight-ready`, `space-qualified`, `HIL-validated`, or `hard real-time` (`C-15`).
- **Permitted `V4` Conclusion Statement (`D-37`):**
  > *"Processor-in-the-loop verified numerical parity and measured timing margin on an STM32H563 (Cortex-M33) microcontroller and a Raspberry Pi 5 single-board computer at the 5 Hz control rate, with emulated sensors and actuators."*
