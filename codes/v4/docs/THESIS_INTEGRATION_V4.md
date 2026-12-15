# V4 Thesis Integration & Publication Addendum Guide (`THESIS_INTEGRATION_V4.md`)

> **Consolidated Thesis Reference:** All chapters and sections (`Ch. 1–Ch. 8` + `App.`) are now unified in [`docs/research/THESIS_MASTER_PLAN.md`](../../../docs/research/THESIS_MASTER_PLAN.md). This guide retains the `V4`-specific PIL integration mapping and paper subsection notes.

**Objective:** Integrate finalized `V4` dual-target Processor-in-the-Loop (`PIL`) results (`E-44..E-50`) cleanly into the master's thesis (*"Fault-Tolerant Attitude Control of Satellites Using Reinforcement Learning"*) and the *Aerospace Science and Technology* manuscript while preserving frozen `v3` core results (`Branch B with NI caveat`) and strict `C-12`/`C-15` boundaries.

---

## 1. Thesis Integration Map (Extending [`THESIS_CHAPTER_MAP_V3.md`](../../v3/docs/thesis/THESIS_CHAPTER_MAP_V3.md) → [`THESIS_MASTER_PLAN.md`](../../../docs/research/THESIS_MASTER_PLAN.md))

| Thesis Section | Source Reports & Artifacts (`v4`) | Registry Provenance | Figures | Target Quantitative Summary |
|---|---|---|---|---|
| **Chapters 1–6** *(Untouched Scientific Core)* | `FINAL_RESEARCH_REPORT_V3.md` (`v3-final.1`) | `E-01..E-43` | `FIGURES_INDEX.md` | Preserves `E-42` `Branch B (with NI caveat)`, `H1–H8`, `6,876/6,876` `b_ep` pass, `0/300` OOD LoC, `E-41` Basilisk parity (`C-01..C-28`). |
| **§7.5.1 Dual-Target PIL Architecture (`ICD_V4` & PEH)** | `ICD_V4.md`, `SETUP_T1_STM32H563.md`, `SETUP_T2_RPI5.md`, `V4_PHASE_1_REPORT.md` | `E-44`, `E-45`, `E-46` | — | Documents `104 B` sensor / `80 B` actuator / `96 B` telemetry wire framing, COBS+CRC-16 on `COM18 @ 921600` (`T1`), UDP+CRC-32 on Gigabit `eth0` (`T2`), `HELLO` SHA-256 gate, and `0` soft-double/heap `T1` glue (`bin = 75,632 B`, `ccr_t2_f32`/`f64`). |
| **§7.5.2 Lockstep & Cross-Target Numerical Parity (`P-H1`, `P-H6`)** | `V4_PHASE_2_REPORT.md`, `V4_PHASE_3_REPORT.md`, `V4_PHASE_5_REPORT.md`, `V4_FINAL_REPORT.md` | `E-45`, `E-46`, `E-48` | `fig_v4_03_pil2_parity_attribution.png` | `70/70` (`56k`-step) open-loop golden parity; `590` `E-48` live `Mode L` episodes (`FastRK4` `n=500` + `Basilisk 2.12.2` `n=80` + `10` pure-`f64`): `0` LoC flips (`UB95 2.951%`), `T1` vs `C99` `med 5.169e-07°`, `T2` vs `C99` `med 0.0°`, `T2 f64` `max \|Δrw\| = 5.356e-13 N·m`, and identical `GMR_reg = 0.9447` (`p_Holm = 0.000770`) across all `5` platforms. |
| **§7.5.3 Bare-Metal Cycle Maxima & `PREEMPT_RT` Soft-RT Jitter (`P-H2`, `P-H3`)** | `V4_PHASE_4_REPORT.md`, `V4_FINAL_REPORT.md` | `E-46`, `E-47` | `fig_v4_01_timing_breakdown.png`, `fig_v4_02_cyclictest_jitter.png` | `T1` `DWT->CYCCNT` (`14.4k` steps): `A10` med `385.46 µs` / max `387.54 µs` (`0.1938%` of `200 ms`, `516.08×`), `A7Z` max `156.66 µs`, `+230.19 µs` RL overhead, stack HWM `2,840/16,384 B` (`17.33%`), `0` heap. Loaded `T2-RT`: `1M × 200 µs` `cyclictest` `Max 83 µs` (`0` misses `> 40 ms`), `f32`/`f64` max `94.22 / 105.87 µs` (soft-RT), `0/0` page faults, `throttled=0x0`. |
| **§7.5.4 `Mode RT` Pacing, Fault Recovery & Realism Sensitivity (`P-H4`, `P-H5`, `H8`, `V4-P7`)** | `V4_PHASE_6_REPORT.md`, `V4_PHASE_7_REPORT.md`, `V4_FINAL_REPORT.md` | `E-49`, `E-50` | `fig_v4_04_pil3_mode_rt_and_h8_delay.png`, `fig_v4_05_pil_realism_study.png` | Engineering verification, small `n`: `P-H4` `GMR(RT/L) = 1.000004` (`T1`) / `0.999993` (`T2-RT`), `0/10` RT LoC (`UB95 = 25.887%`); `P-H5` `20/20` finite (`UB95 = 13.911%`) & `16/16` full `160 s` (`UB95 = 17.075%`) recovery; `H8` `0/32` LoC `<= 200 ms`, `400 ms` backbone knee; `E-50` (`0/180` LoC): with `n = 15` scenarios per cell, no `A10` vs `A7Z` difference was detectable under emulated non-idealities (equivalence not tested); severe single-trajectory `T1` vs `T2` `max \|ΔRMS\| = 0.2442°` reflects quantizer/switching sensitivity. |
| **§8.4 Future Work (Bench HIL Transition & Realism Training)** | `V4_FINAL_REPORT.md`, `RISK_REGISTER_V4.md` | `D-37`, `D-39`, `D-40` | — | Next phase connects physical reaction-wheel torque/speed benches, optical star-tracker/gyro stimulators, realism-randomized residual training, and `Q-16` dual-rate `M3` studies without retroactive edits to `v3`/`v4` artifacts. |

---

## 2. Q1 Journal Paper PIL Addendum (*Aerospace Science and Technology*)

Integrated directly into [`PAPER_DRAFT_V3.md`](../../v3/docs/paper/PAPER_DRAFT_V3.md) Section VII (*Embedded Implementability (Processor-in-the-Loop)*) and the Elsevier LaTeX submission package (`codes/v3/docs/paper/submission_ast/`):
- **Core Realism Conclusion (`A.2` Wording):** *"With n = 15 scenarios per cell, no baseline-vs-residual difference was detectable under emulated sensor/actuator non-idealities (equivalence not tested). The residual was trained on idealized sensor models; realism-randomized training is future work."* (Exact `GMR_reg` with 95% CIs: `ideal` `0.9383` [`0.8899, 0.9795`] `T1` / `[0.8919, 0.9782]` `T2-RT`; `nominal` `0.9827` [`0.9446, 1.0211`] `T1` / `0.9940` [`0.9568, 1.0286`] `T2-RT`; `severe` `0.9510` [`0.8805, 1.0132`] `T1` / `0.9499` [`0.8612, 1.0449`] `T2-RT`; severe-profile single-trajectory `T1` vs `T2` `max |ΔRMS| = 0.2442°` arises from quantizer/switching sensitivity.)

---

## 3. Allowed Claims Governance (`D-37`, `C-12`, `C-15`)

- **Unchanged Forbidden Boundaries:** Zero claims of `guarantee`, `certified`, `proven`, `provably safe` (`C-12`), and zero claims of `flight-ready`, `space-qualified`, `HIL-validated`, or `hard real-time` (`C-15`).
- **Permitted `V4` Conclusion Statement (`D-37`):**
  > *"Processor-in-the-loop verified numerical parity and measured timing margin on an STM32H563 (Cortex-M33) microcontroller and a Raspberry Pi 5 single-board computer at the 5 Hz control rate, with emulated sensors and actuators."*
