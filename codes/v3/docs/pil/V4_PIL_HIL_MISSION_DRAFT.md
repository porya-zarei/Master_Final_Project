# V4 Mission Plan — Processor-in-the-Loop (`PIL`) & Hardware-in-the-Loop (`HIL`) Progression

- **Governance Authority (`D-36`):** V4 `PIL-0 → PIL-3` is approved in principle targeting **`STM32H743` (`Nucleo-H743ZI2`)** on the **FROZEN `CCR v3` controller artifact**.
- **Frozen Controller Artifact (`seed_90001`, Immutable Across `PIL-0..PIL-3`):**
  - `codes/v3/src/adcs/deploy/artifacts/a10_seed90001_actor.npz` (`SHA-256: 3f532c3db50615cb321c66cf0f763801fe300bf9ee5285f68835479d9a8f0aa3`; tensor digest `06dbd56fc29690e4b42c0f52fa5601171839e55f320b5e9a3c8ed26d010bb907`)
  - `codes/v3/src/adcs/deploy/artifacts/a10_seed90001_actor.onnx` (`SHA-256: 0f54c62cae4ac7991cb341c9b861d75dbec7746c6032ef6f6e2c574cd13d2cac`)
  - `codes/v3/src/adcs/deploy/artifacts/manifest.json` (`SHA-256: 1d90fe1ab3c28b6196d73f863181885d12e2ed979d8e40a16f2e1b2a62e51072`)
  - Portable C99 reference loop: `codes/v3/embedded/ccr_controller.c`, `ccr_math.c`, `ccr_icd.h` (`A7Z_zero_residual` shares the exact C99 binary with `zero_residual = 1`).
- **Scope & Claims Rule (`C-15`):** Hardware-in-the-loop, target WCET, and flight readiness remain strictly **`FORBIDDEN`** until empirical V4 target/bench evidence exists. Every target timing figure below is a pre-registered requirement/gate, never a measured claim.

---

## 1. Approved Target Hardware Decision (`D-36`) & Scope Boundaries

| Attribute | **Primary Target (Approved `D-36`): `STM32H743` (`Nucleo-H743ZI2`)** | **Optional / Skip: Raspberry Pi 5 / CM5** *(Linux SBC)* | **Out of Scope (`D-36`): Rad-Tolerant Proxy** (`SAMV71Q21RT` / `GR712RC` / `VA41630`) |
|---|---|---|---|
| **V4 Status** | **APPROVED PRIMARY (`PIL-0 → PIL-3`)** | **Optional / Skip** (only if ad-hoc bench bring-up utility is needed) | **Out of scope** for V4 |
| **Compute Core & Toolchain** | ARM Cortex-M7 @ `480 MHz`, hardware `FPv5` FPU; **`arm-none-eabi-gcc` + CMSIS** | Quad Cortex-A76 Linux SBC | Dual LEON3FT / rad-tolerant Cortex-M7/M4F |
| **Determinism / Timing Hook** | Cycle-accurate hardware **`DWT->CYCCNT`** counter, deterministic DTCM/ITCM SRAM | Non-RT OS scheduler jitter | TMR/EDAC SRAM |
| **CCR v3 Fit (`~18.7 kFLOPs`, `~28–55 KB`)** | Fits cleanly in internal ITCM/DTCM (`0` external wait states, `0` heap) | Trivial compute headroom | Out of scope (budget/lead-time) |

---

## 2. Staged V4 Verification Roadmap (`PIL-0..3`, Separate `Q-16` Track & `HIL-0..2`)

| Phase | Gate Objective | Setup & Interface | Pass / Exit Criteria |
|---|---|---|---|
| **`PIL-0`** | **`STM32H743` (`Nucleo-H743ZI2`) bring-up & UART golden replay** | Build frozen C99 core with **`arm-none-eabi-gcc` + CMSIS**; initialize **`DWT->CYCCNT`** cycle counter; stream `50` binary golden episodes (`40,000` steps, `E-43` `val` seeds `8760..8809`) over **UART** using [`ICD_V3.md`](ICD_V3.md) framing (`104 B` uplink + `80 B` downlink + CRC-32). | `100%` UART CRC-32 pass; pre-registered parity vs. host `float32`: `max \|Δrw_cmd\| <= 1e-4 N·m`, `max \|Δmtq_cmd\| <= 2e-2 A·m²`, `max \|Δrho\| <= 5e-3`, `0` supervisor `mode_code` mismatches. |
| **`PIL-1`** | **Target `WCET` & SRAM stack verification on frozen v3 artifact** | Measure cycle-accurate per-step `ccr_step()` execution via **`DWT->CYCCNT`** across worst-case branch paths (rank-2 SVD + 30-iter PGS + ST dropout) and inspect `-fstack-usage` + stack-painting watermark on `STM32H743`. | **Pre-registered timing margin:** `WCET <= 40 ms` (**`<= 20%`** of `200 ms` `5 Hz` control step, `5×` safety margin); peak stack `< 50%` DTCM allocation; `0` heap (`malloc`). |
| *(Separate Track After `PIL-1`)* **`V4-Q16`** | **Dual-rate `M3` supervisor (`Q-16`) science track** | **Strictly segregated after `PIL-1`:** pre-register fresh hypotheses and fresh dev/val/test seeds; **MUST NOT modify the frozen `seed_90001` v3 controller artifact** used for `PIL-0..PIL-3` parity. | Reduce `H5b` p95 infeasible detection latency (`66.78 s` -> `<= 20.0 s`) while preserving `H5a` false-alarm rate `<= 2.0%`. |
| **`PIL-2`** | **Closed-loop lockstep PIL over UART on `STM32H743`** | Connect `FastSimulatorBackend` & **Basilisk `2.12.2`** (`sil/runner.py`) to `Nucleo-H743ZI2` over UART across fresh dev/val episodes (`ID-like` + `OOD-like` + infeasible). | Zero LoC flips vs. host `float32`; `median \|ΔRMS\| <= 0.002°`; `M3` trigger timing difference `<= 1` step in `>= 99%` of episodes; `0` non-PD covariance steps. |
| **`PIL-3`** | **UART timing, frame-drop & brownout fault injection** | Inject UART frame drops (`1%–5%`), deliberate jitter (`<= 25 ms`), corrupted CRCs, and MCU watchdog resets. | Hold-last-command + safe-mode fallback engages cleanly (`tau_rl = 0`); bounded recovery within `H8` `200 ms` envelope (`0` NaNs). |
| **`HIL-0..2`** | **Physical bench / RW emulator / sensor stimulation** | COTS brushless RW bench ID (`HIL-0`), optical/IMU sensor stimulator (`HIL-1`), optional 1-axis air-bearing rig (`HIL-2`). | Bench `tau_c` / stiction ID (`HIL-0`), closed-loop MEKF jitter audit (`HIL-1`); **only completed `HIL` unlocks `C-15` reconsideration**. |

---

## 3. Pre-Registered V4 Hypotheses & Numerical Margins

- **`V4-H1` (Target `STM32H743` Numerical Parity — `PIL-0 / PIL-2`):** On frozen `seed_90001` artifacts (`NPZ/ONNX/C99`), `PIL-0` UART golden replay achieves `max |Δrw| <= 1e-4 N·m`, `max |Δmtq| <= 2e-2 A·m²`, and `0` mode mismatches; `PIL-2` closed-loop episodes achieve `0` LoC flips vs. host `float32`, `median |ΔRMS| <= 0.002°`, and `M3` step agreement within `1` step on `>= 99%` of runs.
- **`V4-H2` (Deterministic Target `WCET <= 20%` Margin — `PIL-1`):** `DWT->CYCCNT`-measured `STM32H743` execution satisfies **`WCET <= 40 ms` (`<= 20%` of the `200 ms` control step)** and `WCET + d_uart_rx + d_uart_tx <= 45 ms`, maintaining `> 155 ms` margin inside the `200 ms` `H8` stability envelope (`400 ms` 2-step delay boundary).
- **`V4-H3` (Conditioning Remediation Contingency):** Only if target single-precision testing reveals non-PD covariance events, investigate UD/Joseph square-root RLS factorization in a separate follow-on track without altering `v3` parity (`E-43` measured `0` non-PD steps).
- **`V4-H4` (Dual-Rate `M3` Latency Science Track — Separate Post-`PIL-1`, `Q-16`):** Pre-registered strictly after `PIL-1` using fresh seeds (leaving the frozen v3 PIL artifact untouched): decoupling fast residual fault detection from slow Kulhavý RLS parameter decay lowers infeasible `H5b` p95 latency from `66.78 s` (`E-42`) to `<= 20.0 s` while holding `H5a` false alarms `<= 2.0%`.
- **`V4-H5` (Graceful Link Fault Resilience — `PIL-3`):** Under `1%` UART packet loss and `<= 25 ms` jitter, watchdog hold-last-command limits pointing `GMR_reg <= 1.15×` with `0` controllable LoC.

---

## 4. Risk Register & Mitigation Plan

| ID | Risk | Severity / Likelihood | Mitigation Strategy |
|---|---|---|---|
| **`R-01`** | `float32` RLS/MEKF covariance loss of positive definiteness under long constant-bias runs | Low / Low | Already passed `240`-episode `E-43 C3` (`0` non-PD steps); if seen on target MCU, isolate in separate post-`PIL-1` track (`V4-H3`). |
| **`R-02`** | `3×3` SVD / Jacobi rank check non-convergence on Cortex-M7 FPU | Low / Low | Deterministic 15-sweep Jacobi on `B^T B` (`ccr_math.c`) already verified across `40,000` golden C99 steps. |
| **`R-03`** | UART baud bottleneck exceeding `15 ms` transport budget | Low / Medium | Frame payload is strictly `104 B` uplink + `80 B` downlink (`+ headers/CRC = 216 B/step`, `< 2.5 ms` @ `921.6 kbps` UART). |
| **`R-04`** | `arm-none-eabi-gcc -mcpu=cortex-m7 -mfpu=fpv5-d16 -mfloat-abi=hard` FPU rounding differences vs. x86_64 GCC | Low / Low | `PIL-0` checks UART golden replay on all `40,000` steps against tolerances in §2 before advancing to `PIL-1/2`. |
| **`R-05`** | Conflating `Q-16` algorithm changes with `PIL` hardware verification | Medium / Low | Enforced separation (`D-36`): `PIL-0..3` runs frozen `v3` artifact ONLY; `Q-16` executes solely as an isolated post-`PIL-1` science track with fresh seeds. |

---

## 5. V4 Equipment Scope (`STM32H743` Primary; `RPi` Optional/Skip; Rad-Tolerant Out of Scope)

| Item | Specification | Est. Cost (USD) | Phase Needed |
|---|---|---|---|
| **Approved Primary MCU Dev Kit** | **`STM32H743` (`Nucleo-H743ZI2` + onboard `ST-LINK V3`)** | `$35 – $65` | `PIL-0..3` |
| Logic Analyzer / Scope | 8-ch USB logic analyzer (`>= 24 MHz`) for UART / GPIO WCET trace check | `$150 – $400` | `PIL-1, PIL-3` |
| Optional Bench Debug SBC *(Skip if unneeded)* | Raspberry Pi 5 + FTDI USB-UART adapter | `$110 – $160` | Optional only |
| RW Bench / Sensor Rig | COTS BLDC wheel + ESC/FOC + encoder (`HIL-0`); optical/IMU rig (`HIL-1..2`) | `$250 – $5,000` | `HIL-0..2` |

---

## 6. Claim Upgrade Mapping (`v3 → V4`)

| Claim ID | Current `v3` Status | Required `V4` Evidence to Upgrade | Hard Guardrail |
|---|---|---|---|
| **`C-14`** | `DOWNGRADED` (Basilisk parity verified; C99 SIL in `E-43`) | Passing `PIL-0 + PIL-2` lockstep on `STM32H743` (`Nucleo-H743ZI2`) with frozen `seed_90001` artifact | Must pass both `FastRK4` and `Basilisk` `PIL-2` |
| **`C-23`** | `SUPPORTED` *(desktop Python only)* | Passing `PIL-1` hardware `DWT->CYCCNT` `WCET <= 40 ms` (`<= 20%`) + SRAM stack watermark | Target MCU only (`arm-none-eabi-gcc` + CMSIS) |
| **`C-20`** | `NOT SUPPORTED` (`H5a` `0.17%` passes; `H5b` `66.78 s` p95 & `H5c` `p_Holm=0.1266` fail) | Separate post-`PIL-1` `Q-16` (`V4-H4`) track lowering p95 latency `<= 20.0 s` without raising FA | Pre-registered on fresh seeds; never modifies PIL artifact |
| **`C-15`** | **`FORBIDDEN`** | Completed physical hardware bench **`HIL-0 + HIL-1`** (+ `HIL-2` if turntable executed) | **Remains strictly `FORBIDDEN` throughout all `PIL-0..3` work!** |
