# Research Protocol V4 — Dual-Target Processor-in-the-Loop Verification (`FROZEN at v4-pil-freeze`)

**Status:** `FROZEN at v4-pil-freeze` (`2026-12-13`, sealed via [`P4_SEALED_MANIFEST.json`](P4_SEALED_MANIFEST.json) after [`E-44`](experiments/E044_peh_sil_regression/e44_summary.json), [`E-45`](experiments/E045_t1_bringup_golden/e45_summary.json), [`E-46`](experiments/E046_t2_bringup_golden/e46_summary.json), and [`E-47`](experiments/E047_timing_memory_freeze/e47_summary.json) verification under `D-37` / `D-38`).
**Supersedes / Implements:** [`D-37`](../../docs/research/DECISIONS.md) & [`D-38`](../../docs/research/DECISIONS.md), freezing [`ICD_V4.md`](docs/ICD_V4.md) and [`PIL_TOLERANCES.md`](docs/PIL_TOLERANCES.md) at `v4-pil-freeze` with zero margin relaxations.

---

## 1. Pre-Registered Hypotheses (`P-H1..P-H6`, Frozen at `v4-pil-freeze`)

Every primary hypothesis is reported **per target (`T1` NUCLEO-H563ZI, `T2-RT` Raspberry Pi 5 PREEMPT_RT kernel; `T2-stock` descriptive)**, always executing paired **`A10_ccr_v3` (`seed_90001`)** and **`A7Z_zero_residual`**. Pairing is matched by scenario seed; family-wise error across hypothesis contrasts uses Holm–Bonferroni step-down adjustment, and zero-event binomial outcomes quote one-sided 95% Clopper–Pearson upper bounds (`UB95`). **No margins may be relaxed after `v4-pil-freeze`.**

| ID | Hypothesis | Primary Metric & Frozen Pass Criterion (Locked at `v4-pil-freeze`) | Phase |
|---|---|---|---|
| **P-H1** | **Lockstep Numerical Parity vs. Host C99** (same float precision) | `100%` LoC concordance vs. host C99 (`0` flips); per-signal bounds in `PIL_TOLERANCES.md` (`max \|Δrw\| <= 1e-4 N·m`, `max \|Δmtq\| <= 2e-2 A·m²` subject to documented discontinuity rule); closed-loop `median \|ΔRMS\| <= 0.002°`, `max \|ΔRMS\| <= 0.01°`; `M3` trigger within `±1` step in `>= 99%` of runs; `0` unexplained persistent mode mismatches. | `V4-P2`, `V4-P3`, `V4-P5` |
| **P-H2** | **Target Step Execution Timing Margin (`5 Hz` = `200 ms`)** | **T1 (`250 MHz` Cortex-M33, measured `DWT->CYCCNT` cycle maxima — not formal WCET):** max measured `ccr_step()` cycles `<= 20%` of `200 ms` (`<= 40.0 ms`, `<= 10,000,000` `DWT->CYCCNT` cycles); zero IWDG expiries. **T2 (`PREEMPT_RT`, soft real-time `CLOCK_MONOTONIC` under `stress-ng` CPU/mem/net/IO load):** max wake→command-sent `<= 20%` of `200 ms` (`<= 40.0 ms`); `0` period deadline misses (`> 40 ms`) across `>= 10^6` periodic cycles (`cyclictest`); `0` thermal throttles (`vcgencmd get_throttled == 0`). Report margin factor (`200 ms / max_observed`). | `V4-P4`, `V4-P6` |
| **P-H3** | **Memory & Allocation Determinism** | **T1:** `0` heap (`malloc` absent from map), stack high-water mark via `0xA5A5A5A5` stack painting `<= 50%` of `16,384 B` static SRAM stack reservation (`<= 8,192 B`). **T2:** `mlockall(MCL_CURRENT | MCL_FUTURE)` enforced; `0` minor and `0` major page faults across entire episode post-init (`getrusage`). | `V4-P4` |
| **P-H4** | **Real-Time Mode RT Equivalence vs. Lockstep Mode L** | Paired on identical seeds (`A10` & `A7Z`): controllable LoC non-inferior (`ΔLoC <= 0`, report `UB95`); paired `GMR_reg(Mode_RT / Mode_L) <= 1.05` when measured link+compute transport latency sits within the declared `< 200 ms` `H8` envelope; episodes with PEH pacing jitter `> 5.0 ms` flagged transparently (`peh_jitter_warn_ms = 5.0`). | `V4-P6` |
| **P-H5** | **Communications & Fault Recovery Determinism** | `100%` of injected packet-loss bursts, CRC corruptions, process kill / MCU watchdog resets mid-episode, NaN/Inf sensor frames, and forced overruns transition cleanly to documented hold/safe-mode (`<= N_miss = 2` steps) and recover upon healthy resume with `0` unhandled faults or crashes. | `V4-P6` |
| **P-H6** | **Cross-Target Consistency (`T1`, `T2`, Host)** | **T1 `float32` vs. T2 `float32`:** paired trajectories satisfy `PIL_TOLERANCES.md` (`median \|ΔRMS\| <= 0.002°`, `max \|ΔRMS\| <= 0.01°`, `0` LoC flips). **T2 `float64` vs. v3 Python `float64`:** satisfies `E-43` C2 / `E-46` pure-`f64` parity anchor (`max \|ΔRMS\| <= 1.0e-09°`, open-loop `max \|Δrw\| <= 1.0e-11 N·m`; `E-46` observed `max \|Δrw\| = 6.835e-13 N·m`). | `V4-P5` |

---

## 2. Disjoint Seed Allocation Plan (`70000–79999`) & Sealed Freeze Anchors (`v4-pil-freeze`)

- `70000–70199` (`200` seeds): `V4-P1` host SIL regression & Mode L/RT loopback verification (`E-44`).
- `70200–70999` (`800` seeds): `V4-P2` (`T1`) / `V4-P3` (`T2`) / `V4-P4` bring-up, open-loop golden replay, & worst-case timing/memory/NaN path probes (`E-45`, `E-46`, `E-47`; plus read-only `E-43` `8760..8809` golden replay check).
- `71000–72999` (`2,000` seeds): `V4-P5` confirmatory Mode L closed-loop (`ID-like` + `OOD-like` + labelled infeasible probes across `FastRK4` primary & `Basilisk` subset).
- `73000–74999` (`2,000` seeds): `V4-P6` confirmatory Mode RT closed-loop + link/reset/NaN/`stress-ng` injection (+ exploratory T1 fault-recovery timing checks).
- `75000–76999` (`2,000` seeds): `V4-P7` sensor/actuator realism module study (`A10` vs `A7Z`).
- `77000–79999` (`3,000` seeds): held-out V4 protocol reserve.

### Frozen Target Binary & Weight Digests (`P4_SEALED_MANIFEST.json`)
- **Weights `f32` (`ccr_weights_f32.h`):** `9488a11252532cfa2e84c282c48512f1ccfa0a3dc60c68ee253235e69c689651`
- **Weights `f64` (`ccr_weights_f64.h`):** `06dbd56fc29690e4b42c0f52fa5601171839e55f320b5e9a3c8ed26d010bb907`
- **`T1` `ccr_v4_t1.bin` (`75,632 B`):** `4a2c44919e1ce0928507ed4e399a742d20159a722a6365b387cac599516981bc`
- **`T2-RT` `ccr_t2_f32`:** `54ff493f12fbd692be067d2cff38aa10d58539df7996b275f409ed185b0558e4`
- **`T2-RT` `ccr_t2_f64`:** `754c395e5b4e1c4109f372f45ee80f81a3e79fedfb548e8180ced33ea96b4812`
- **`T2-RT` Kernel Config (`6.12.87+rpt-rpi-v8-rt`):** `dbac7d0089985c0bca36ab183135d7a188a186dd9ba96242472bcb8e4e9f7488` (`isolcpus=3`)
