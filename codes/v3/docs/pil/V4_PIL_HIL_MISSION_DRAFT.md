# V4 Mission Draft — Processor-in-the-Loop (`PIL`) & Hardware-in-the-Loop (`HIL`) Progression

- **Authoring Baseline:** Frozen `CCR v3` candidate `A10_ccr_v3` (`A10a_clean_obs`, `hp4_low_entropy_utd`, `eps_g = 0.015 N·m`, Kulhavý RLS) & `A7Z_zero_residual` backbone (`E-42`, `E-43`).
- **Scope & Claims Rule (`C-15`):** Hardware-in-the-loop, real-time target WCET, and flight readiness remain strictly **`FORBIDDEN`** until empirical evidence from `V4` exists. Every target processor, RTOS, or hardware number below is a **planned requirement or trade-off estimate**, never a measured claim.

---

## 1. Target Hardware Candidates & Architectural Trade-Offs

| Attribute | Option A: **STM32H743 / Cortex-M7** | Option B: **Rad-Tolerant Proxy** (`SAMV71Q21RT` / `GR712RC` / `VA41630`) | Option C: **Raspberry Pi 5 / CM5** *(Linux SBC)* |
|---|---|---|---|
| **Role in V4** | Primary bare-metal / FreeRTOS real-time ADCS target | Flight-representative radiation-tolerant avionics proxy | Rapid intermediate PIL bring-up & RT-Preempt bench step |
| **Compute Core & Clock** | ARM Cortex-M7 @ `480 MHz`, hardware `FPv5` DP+SP FPU | Dual LEON3FT @ `100 MHz` or Cortex-M7/M4F (`100–300 MHz`) | Quad Cortex-A76 @ `2.4 GHz` (SIMD NEON, Linux `PREEMPT_RT`) |
| **Determinism / Jitter** | High (cycle-accurate `DWT->CYCCNT`, deterministic SRAM) | Highest (TMR/EDAC SRAM, SpaceWire/CAN, space heritage) | Moderate (`us–ms` OS scheduler jitter; non-deterministic cache/MMU) |
| **CCR v3 Fit (`~18.7 kFLOPs`, `~28 KB`)** | Fits cleanly in DTCM/ITCM tightly coupled RAM (`0` external DRAM wait states) | Fits in internal SRAM (`SAMV71Q21RT` `384 KB` / `VA41630` `64 KB`) | Trivial compute headroom; useful for rapid UDP/serial ICD debugging |
| **Estimated Board Cost** | `~$30–$120` (Nucleo-H743ZI2 / Discovery kit) | `~$1,500–$8,500+` (eval board, long lead time / ITAR/EAR checks) | `~$80–$160` (RPi 5 / CM5 + IO board + USB-UART) |
| **Primary Trade-Off** | Lowest cost + hard real-time MCU determinism; non-rad-hard | Flight pedigree; high cost & slower debug cycle | Fastest bring-up (`C99 + UDP` runs natively), unsuitable for flight CPU claims |

**Recommended V4 Progression (Researcher Decides Final Hardware):** Start with **Option C (RPi 5)** or **Option A (STM32H743)** for `PIL-0..PIL-3` using identical `ccr_controller.c` (`C99`), then port validated binaries to **Option B** for mission-representative rad-tolerant proxy profiling.

---

## 2. Staged V4 Verification Roadmap (`PIL-0..3` & `HIL-0..2`)

| Phase | Gate Objective | Setup & Interface | Pass / Exit Criteria |
|---|---|---|---|
| **`PIL-0`** | Board bring-up & golden vector replay | Flash `ccr_controller.c` on target MCU/SBC; stream `50` binary golden episodes (`40,000` steps, `E-43` seeds `8760..8809`) over UART/UDP (`ICD_V3.md`). | `100%` packet CRC pass; `max |Δrw_cmd| <= 1e-4 N·m`, `max |Δmtq| <= 2e-3 A·m²`, `M3` mode concordance `>= 99.9%`. |
| **`PIL-1`** | Target WCET & static stack verification | Instrument `ccr_step()` with hardware cycle counter (`DWT->CYCCNT` on Cortex-M7) across worst-case branch paths (rank-2 SVD + 30-iter PGS + ST dropout); stack painting watermark. | Target `WCET <= 40 ms` (**`<= 20%`** of `200 ms` `5 Hz` step, **`5×`** timing safety factor); peak stack `< 50%` SRAM allocation (`0` heap/malloc). |
| **`PIL-2`** | Closed-loop lockstep PIL on dev/val fault panel | Connect `FastSimulatorBackend` & **Basilisk 2.12.2** (`sil/runner.py`) to physical target board via serial/UDP ICD across `>= 120` fresh `val` controllable + `30` infeasible episodes. | Zero LoC flips vs. host `float32`; `median |ΔRMS| <= 0.002°`; `0` non-PD covariance events (`UD/Joseph` remediation if `float32` requires). |
| **`PIL-3`** | Timing, packet-drop & brownout fault injection | Inject UART frame drops (`1%–5%`), deliberate compute overruns (`50–250 ms`), corrupted CRCs, and watchdog resets. | Hold-last-command + safe-mode fallback activates cleanly (`tau_rl = 0`); bounded recovery without NaN propagation (`C-26` `200 ms` limit respected). |
| **`HIL-0`** | Reaction-wheel emulator / COTS wheel bench ID | Close inner wheel current/speed loop against 1-axis COTS brushless RW (or hardware torque transducer / dSPACE / Speedgoat target). | Identified bench `tau_c`, Coulomb/stiction band, and tachometer quantization fed back into `spacecraft_config.yaml`. |
| **`HIL-1`** | Sensor stimulation (ST / Gyro / Mag) | Optical star-tracker frame injector (or synthetic quaternion DMA streamer) + 3-axis MEMS/FOG IMU rate stimulation. | Closed-loop MEKF innovation gate & `Q_d` reset verified against real sensor timing jitter & dropout edges. |
| **`HIL-2`** | *(Optional)* 1-axis air-bearing / turntable test | Physical rotational dynamics on single-axis air-bearing table with mounted COTS RW + onboard MCU. | Empirically demonstrates physical friction/bias rejection & safe residual withdrawal on real hardware (**only `HIL-2` unlocks `C-15` reconsideration**). |

---

## 3. Pre-Registered V4 Hypotheses & Numerical Margins

- **`V4-H1` (Target Numerical Parity):** On `>= 120` `PIL-2` dev/val closed-loop episodes across `ID-like` and `OOD-like` strata, physical target `CCRController` achieves `0` LoC flips vs. host reference, `median |ΔRMS| <= 0.002°`, and `M3` trigger timing difference `<= 1` step (`<= 0.2 s`) in `>= 99%` of episodes.
- **`V4-H2` (Deterministic Target Timing Margin):** Measured hardware `WCET` satisfies `WCET + d_tx_in + d_tx_out <= 40 ms` (`<= 20%` of the `200 ms` `5 Hz` control step), preserving at least `160 ms` margin below the known `200 ms` `H8` knee (`400 ms` failure boundary).
- **`V4-H3` (Precision & Estimator Conditioning Remediation):** If `E-43` `float32` testing reveals any covariance non-PD excursion or conditioning drift, replacing explicit `P - P phi phi^T P` / Joseph `float32` updates with UD-factorized / square-root RLS (`Bierman/Thornton`) in V4 achieves `0` non-PD steps (`cond <= 1e4`) without altering controller semantics.
- **`V4-H4` (Dual-Rate `M3` Latency Target, `Q-16`):** Decoupling fast sliding-window residual fault detection from slow Kulhavý RLS covariance updates reduces `H5b` infeasible p95 latency from `66.78 s` (`E-42`) to `<= 20.0 s` while keeping `H5a` false alarms `<= 2.0%`.
- **`V4-H5` (Graceful Degradation Under Link Faults):** Under `1%` stochastic packet loss and `<= 25 ms` jitter (`PIL-3`), hold-last-command + watchdog limits `GMR_reg` degradation `<= 1.15×` and incurs `0` excess LoC over nominal link.

---

## 4. Risk Register & Mitigation Plan

| ID | Risk | Severity / Likelihood | Mitigation Strategy |
|---|---|---|---|
| **`R-01`** | `float32` RLS/MEKF covariance loss of positive definiteness under long constant-bias runs | Medium / Medium | Already monitored in `E-43 C3`; implement UD / Cholesky square-root covariance update in `V4` if `non_pd > 0` or `cond > 1e5`. |
| **`R-02`** | `3×3` SVD / Jacobi rank check stall or non-convergence on MCU FPU | Low / Low | Replaced general LAPACK SVD with bounded 15-sweep symmetric `3×3` Jacobi on `B^T B` (`ccr_math.c`, deterministic loop bound). |
| **`R-03`** | Serial/UART baud bottleneck exceeding `15 ms` transport budget | Low / Medium | Packet size is strictly **`104 B` uplink + `80 B` downlink** (`+ 16 B` header/CRC = `216 B` total/step `< 2.5 ms` @ `921.6 kbps` UART!). |
| **`R-04`** | Linux SBC scheduling tail exceeding `200 ms` control period | Medium / Medium | Restrict non-deterministic Linux (`RPi 5`) strictly to early `PIL-0/2` connectivity; execute final `PIL-1/3` WCET on bare-metal Cortex-M7 / RTOS. |
| **`R-05`** | Bench COTS reaction wheel exhibits higher stiction / tach deadband than `spacecraft_reference_001` | High / Medium | Measure true friction/deadband in `HIL-0` before re-calibrating `rho_resid_noise_floor` on dev splits only. |

---

## 5. Indicative V4 Equipment & Bench Budget (Researcher Approval Required)

| Item | Specification / Example | Est. Cost (USD) | Phase Needed |
|---|---|---|---|
| Primary MCU Dev Kit | STM32H743 Nucleo / Discovery + ST-LINK V3 | `$45 – $120` | `PIL-0..3` |
| Intermediate SBC | Raspberry Pi 5 (8 GB) + regulated PSU + FTDI USB-UART | `$110 – $160` | `PIL-0..2` |
| Logic Analyzer / Scope | 8-ch USB logic analyzer (`>= 24 MHz`) for GPIO toggle WCET timing verification | `$150 – $400` | `PIL-1, PIL-3` |
| RW Emulator / Bench Motor | 1× BLDC brushless gimbal/wheel + ESC/FOC driver + encoder | `$250 – $800` | `HIL-0, HIL-2` |
| Inertial / Air-Bearing Rig | *(Optional)* 1-axis optical rotary air bearing + IMU eval board | `$1,500 – $5,000` | `HIL-1..2` |

---

## 6. Claim Upgrade Mapping (`v3 → V4`)

| Claim ID | Current `v3` Status | Required `V4` Evidence to Upgrade | Hard Guardrail |
|---|---|---|---|
| **`C-14`** | `DOWNGRADED` (Basilisk parity verified; C99 SIL in `E-43`) | Passing `PIL-0 + PIL-2` target binary lockstep (`STM32H7` / rad-tolerant proxy) | Must pass both `FastRK4` and `Basilisk` `PIL-2` |
| **`C-23`** | `SUPPORTED` *(desktop Python only)* | Passing `PIL-1` hardware `DWT->CYCCNT` WCET (`<= 40 ms`) + SRAM stack audit | Clearly separate RPi SBC vs bare-metal MCU |
| **`C-20`** | `DOWNGRADED` (`H5a` ok; `H5b` `66.78 s` `Q-16`) | Dual-rate `M3` (`V4-H4`) reducing p95 latency `<= 20.0 s` without raising FA | Pre-registered on fresh dev/test splits |
| **`C-15`** | **`FORBIDDEN`** | Completed physical hardware bench **`HIL-0 + HIL-1`** (+ `HIL-2` if turntable executed) | **Remains strictly `FORBIDDEN` throughout all `PIL-0..3` work!** |
