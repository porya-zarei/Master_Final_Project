# V4 Thesis Integration & Publication Addendum Guide (`THESIS_INTEGRATION_V4.md`)

**Objective:** Integrate `V4` dual-target Processor-in-the-Loop (`PIL`) results cleanly into the master's thesis (*"Fault-Tolerant Attitude Control of Satellites Using Reinforcement Learning"*) and an *Aerospace Science and Technology* follow-on technical note / journal addendum without violating `C-12` or `C-15`.

---

## 1. Thesis Mapping (Extending `codes/v3/docs/thesis/THESIS_CHAPTER_MAP_V3.md`)

- **Thesis Chapters 1–6 (Untouched Scientific Core):** Preserve `CCR v3` `E-42` confirmatory verdicts (`Branch B with NI caveat`), hypothesis tables (`H1–H8`), bounded-influence theory (`b_ep`), and `E-41` Basilisk cross-validation identically from `v3-final.1`.
- **Thesis Chapter 7 Expansion — §7.5 Embedded Implementation & Dual-Target Processor-in-the-Loop Verification (`V4`):**
  - **§7.5.1 Dual-Target PIL Architecture (`ICD_V4` & `PEH`):** Contrast bare-metal **Cortex-M33 (`STM32H563ZI`, single-precision FPU, COBS USB VCP)** against embedded Linux **Cortex-A76 (`Raspberry Pi 5`, Stock vs. `PREEMPT_RT`, Ethernet UDP)** using identical frozen `v3-final` actor matrices (`seed_90001`).
  - **§7.5.2 Numerical Parity Across Precision & Hardware (`P-H1`, `P-H6`):** Report open-loop golden replay and Mode L closed-loop trajectory fidelity across `T1 f32`, `T2 f32`, `T2 f64`, Host C99, and `v3` Python `float64` (`PIL_TOLERANCES.md` + `1/||B||²` MTQ boundary rule).
  - **§7.5.3 Bare-Metal Cycle Timing vs. `PREEMPT_RT` Soft Real-Time Jitter (`P-H2`, `P-H3`):** Present `DWT->CYCCNT` 9-block MCU timing & stack watermarks alongside `CLOCK_MONOTONIC` + `cyclictest` + `stress-ng` distributions (`<= 20%` of `200 ms`), explicitly distinguishing measured target cycle maxima from formal static WCET and soft RT scheduling (`C-15`).
  - **§7.5.4 Mode RT Closed-Loop Resilience, Fault Injection & Realism Study (`P-H4`, `P-H5`, `V4-P7`):** Analyze real-time link latency vs. the `H8` `200 ms / 400 ms` delay boundary, mid-episode watchdog/process-kill recovery, and MTQ magnetometer-blanking / quantization sensitivity (`A10_ccr_v3` vs. `A7Z_zero_residual`).
- **Thesis Chapter 8 Update (§8.4 Outlook):** Update hardware next steps from bare-metal `PIL` to physical bench **HIL** (emulated/COTS reaction wheel + sensor stimulators), noting `C-15` flight/HIL readiness remains explicitly deferred until physical actuator/sensor loop tests.

---

## 2. Allowed Claims Governance Upon `V4` Pass

- **Unchanged Forbidden Boundaries:** Zero claims of `guarantee`, `certified`, `proven`, `provably safe` (`C-12`), and zero claims of `flight-ready`, `space-qualified`, `HIL-validated`, or `hard real-time` (`C-15`).
- **Permitted Post-`V4` Conclusion Wording (`D-37`):**
  > *"Processor-in-the-loop verified numerical parity and measured timing margin on an STM32H563 (Cortex-M33) microcontroller and a Raspberry Pi 5 single-board computer at the 5 Hz control rate, with emulated sensors and actuators."*
