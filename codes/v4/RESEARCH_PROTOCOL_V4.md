# Research Protocol V4 — Dual-Target Processor-in-the-Loop Verification (`DRAFT at V4-P0`)

**Status:** `DRAFT` (`V4-P0`, awaiting `V4 HITL #0` and `V4-P4` timing characterization before freezing at `v4-pil-freeze`).
**Supersedes / Implements:** [`D-37`](../../docs/research/DECISIONS.md), freezing [`ICD_V4.md`](docs/ICD_V4.md) and [`PIL_TOLERANCES.md`](docs/PIL_TOLERANCES.md) at `v4-pil-freeze`.

---

## 1. Pre-Registered Hypotheses (`P-H1..P-H6`, Draft Margins)

Every primary hypothesis is reported **per target (`T1` NUCLEO-H563ZI, `T2-RT` Raspberry Pi 5 PREEMPT_RT kernel; `T2-stock` descriptive)**, always executing paired **`A10_ccr_v3` (`seed_90001`)** and **`A7Z_zero_residual`**. Pairing is matched by scenario seed; family-wise error across hypothesis contrasts uses Holm–Bonferroni step-down adjustment, and zero-event binomial outcomes quote one-sided 95% Clopper–Pearson upper bounds (`UB95`). **No margins may be relaxed after `v4-pil-freeze`.**

| ID | Hypothesis | Primary Metric & Draft Pass Criterion (Finalized at `v4-pil-freeze`) | Phase |
|---|---|---|---|
| **P-H1** | **Lockstep Numerical Parity vs. Host C99** (same float precision) | `100%` LoC concordance vs. host C99 (`0` flips); per-signal bounds in `PIL_TOLERANCES.md` (`max \|Δrw\| <= 1e-4 N·m`, `max \|Δmtq\| <= 2e-2 A·m²` subject to documented discontinuity rule); closed-loop `median \|ΔRMS\| <= 0.002°`, `max \|ΔRMS\| <= 0.01°`; `M3` trigger within `±1` step in `>= 99%` of runs; `0` unexplained persistent mode mismatches. | `V4-P2`, `V4-P3`, `V4-P5` |
| **P-H2** | **Target Step Execution Timing Margin (`5 Hz` = `200 ms`)** | **T1 (`250 MHz` Cortex-M33):** max measured `ccr_step()` cycles `<= 20%` of `200 ms` (`<= 40.0 ms`, `<= 10,000,000` `DWT->CYCCNT` cycles); zero IWDG expiries. **T2 (`PREEMPT_RT`, under `stress-ng` CPU/mem/net load):** max wake→command-sent `<= 20%` of `200 ms` (`<= 40.0 ms`); `0` period deadline misses across `>= 10^6` periodic cycles (`cyclictest`-style instrumentation); `0` thermal throttles (`vcgencmd get_throttled == 0`). Report margin factor (`200 ms / max_observed`). | `V4-P4`, `V4-P6` |
| **P-H3** | **Memory & Allocation Determinism** | **T1:** `0` heap (`malloc` absent from map), stack high-water mark via `0xA5A5A5A5` stack painting `<= 50%` of static SRAM stack reservation. **T2:** `mlockall(MCL_CURRENT | MCL_FUTURE)` enforced; `0` minor and `0` major page faults across entire episode post-init (`getrusage`). | `V4-P4` |
| **P-H4** | **Real-Time Mode RT Equivalence vs. Lockstep Mode L** | Paired on identical seeds (`A10` & `A7Z`): controllable LoC non-inferior (`ΔLoC <= 0`, report `UB95`); paired `GMR_reg(Mode_RT / Mode_L) <= 1.05` when measured link+compute transport latency sits within the declared `< 200 ms` `H8` envelope; episodes with PEH pacing jitter above declared threshold flagged transparently. | `V4-P6` |
| **P-H5** | **Communications & Fault Recovery Determinism** | `100%` of injected packet-loss bursts, CRC corruptions, process kill / MCU watchdog resets mid-episode, NaN/Inf sensor frames, and forced overruns transition cleanly to documented hold/safe-mode (`<= N_miss = 2` steps) and recover upon healthy resume with `0` unhandled faults or crashes. | `V4-P6` |
| **P-H6** | **Cross-Target Consistency (`T1`, `T2`, Host)** | **T1 `float32` vs. T2 `float32`:** paired trajectories satisfy `PIL_TOLERANCES.md` (`median \|ΔRMS\| <= 0.002°`, `0` LoC flips). **T2 `float64` vs. v3 Python `float64`:** satisfies `E-43` C2 equivalence (`max \|ΔRMS\| <= 1e-9°` or exact IEEE-754 parity bound recorded at `V4-P3`). | `V4-P5` |

---

## 2. Disjoint Seed Allocation Plan (`70000–79999`)

- `70000–70199` (`200` seeds): `V4-P1` host SIL regression & Mode L/RT loopback verification (`E-44`).
- `70200–70999` (`800` seeds): `V4-P2` (`T1`) / `V4-P3` (`T2`) / `V4-P4` bring-up, open-loop golden replay, & worst-case timing path probes (plus `E-43` read-only `8760..8809` golden replay equivalence check).
- `71000–72999` (`2,000` seeds): `V4-P5` confirmatory Mode L closed-loop (`ID-like` + `OOD-like` + labelled infeasible probes across `FastRK4` primary & `Basilisk` subset).
- `73000–74999` (`2,000` seeds): `V4-P6` confirmatory Mode RT closed-loop + link/reset/NaN/`stress-ng` injection (+ exploratory T1 SEU bit-flip tests).
- `75000–76999` (`2,000` seeds): `V4-P7` sensor/actuator realism module study (`A10` vs `A7Z`).
- `77000–79999` (`3,000` seeds): held-out V4 protocol reserve.
