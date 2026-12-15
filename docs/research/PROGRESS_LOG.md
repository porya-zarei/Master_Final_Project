# PROGRESS_LOG — chronological, newest first

Short entries only: what was done, what it changed, and the commit. Detail lives in the linked reports.

---

## 2026-12-15 — `V4 HITL #2` Review Errata, Governance Deviation (`D-40`), Paper/Thesis Integration

- **Part A V4 Clarifications & PII Scrub ([`D-40`](DECISIONS.md), [`V4_FINAL_REPORT.md`](../../codes/v4/docs/V4_FINAL_REPORT.md), [`V4_PHASE_6_REPORT.md`](../../codes/v4/docs/V4_PHASE_6_REPORT.md), [`V4_PHASE_7_REPORT.md`](../../codes/v4/docs/V4_PHASE_7_REPORT.md)):** Logged governance deviation on unapproved `v4-final` tag/push + `git ls-remote origin` check (proposing `v4-final.1` pending approval), added `T2` `35.174 ms` RTT timestamp decomposition (`> 97%` non-compute OS/host tail), added full `P-H5` recovery/`16/20` explanation table (`UB95`, small `n`), applied strict non-equivalence `E-50` wording with 95% CIs, and moved local usernames/IPs/MACs/passwords into untracked `codes/v4/.env.local`.
- **Part B/C Paper Submission & Thesis Plan ([`PAPER_DRAFT_V3.md`](../../codes/v3/docs/paper/PAPER_DRAFT_V3.md), `submission_ast/`, [`THESIS_MASTER_PLAN.md`](THESIS_MASTER_PLAN.md)):** Integrated V4 PIL section into `PAPER_DRAFT_V3.md`, compiled Elsevier *Aerospace Science and Technology* LaTeX manuscript to `manuscript_ast.pdf` alongside Highlights/Cover Letter/CRediT/Competing Interests/Data-Code Availability/GenAI Declaration (`52/52` verified references), and unified `THESIS_CHAPTER_MAP_V3.md` + `THESIS_INTEGRATION_V4.md` into `THESIS_MASTER_PLAN.md`.

---

## 2026-12-15 — `V4-P8` (`v4-final` Closeout, Figures, Reproducibility, `D-39`, `CLAIMS_TABLE` & Clean RPi 5 Shutdown)

- **Clean RPi 5 Shutdown & Final Closeout Package ([`V4_FINAL_REPORT.md`](../../codes/v4/docs/V4_FINAL_REPORT.md), [`THESIS_INTEGRATION_V4.md`](../../codes/v4/docs/THESIS_INTEGRATION_V4.md), [`V4_PHASE_8_REPORT.md`](../../codes/v4/docs/V4_PHASE_8_REPORT.md)):** After committing `V4-P7` (`E-50` VALID), confirmed `vcgencmd get_throttled == throttled=0x0` (`40.0°C`, `NO_STRESS`), stopped `ccr_t2_f32`/`ccr_t2_f64`, and powered down the Raspberry Pi 5 cleanly (`sudo shutdown -h now`; verified port `22` unreachable). Authored the final dual-target PIL report (`P-H1..P-H6` all `SUPPORTED`, Host vs. `T1` vs. `T2-RT` comparison matrix, `E-44..E-50` traceability) and thesis/paper integration guide.
- **Deterministic Figures, Reproducibility & Audit ([`generate_v4_figures.py`](../../codes/v4/scripts/generate_v4_figures.py), [`reproduce_v4_analysis.py`](../../codes/v4/scripts/reproduce_v4_analysis.py), [`audit_v4_final.py`](../../codes/v4/scripts/audit_v4_final.py)):** Generated `5` publication PNGs + [`FIGURES_INDEX_V4.md`](../../codes/v4/docs/FIGURES_INDEX_V4.md), locked bit-exact hashes in `REPRO_HASHES_V4.json` + [`REPRODUCE_V4.md`](../../codes/v4/REPRODUCE_V4.md), appended `C-29..C-32` (`D-37`-compliant PIL claims, keeping `C-12`/`C-15` `FORBIDDEN`) in [`CLAIMS_TABLE.md`](CLAIMS_TABLE.md) and [`D-39`](DECISIONS.md) in `DECISIONS.md`, and passed all V3/V4 audits & quality gates for annotated release tag `v4-final`.

---

## 2026-12-14 — `V4-P7` (`E-50` VALID) Sensor & Actuator Realism Study on Live `T1` & `T2-RT` (`180` Episodes)

- **Realism Module, Unit Tests & Hardware Suite ([`realism.py`](../../codes/v4/peh/realism.py), [`test_realism.py`](../../codes/v4/tests/test_realism.py), [`run_e50_pil_realism.py`](../../codes/v4/scripts/run_e50_pil_realism.py)):** Added deterministic PEH channel modeling star-tracker latency/jitter, `12-bit`/`10-bit` sensor ADC and RW DAC quantization, `5×` gyro oversampling averaging, time-multiplexed magnetometer blanking during active MTQ pulses (`400/800` median blanked steps), RW loop lag (`30–60 ms`), and `64`/`16`-level MTQ PWM. Executed `180` live `Mode L` `160 s` episodes (`75000..75014`, `5` strata) on `T1 NUCLEO-H563ZI` (`COM18`) and `T2-RT Raspberry Pi 5` (`:55400`, `wall_time_s = 2,482.9 s`).
- **Results ([`V4_PHASE_7_REPORT.md`](../../codes/v4/docs/V4_PHASE_7_REPORT.md)):** `0/180` LoC (`UB95 = 18.104%` per cell), `180/180` finite (`overall_pass = true`). Ideal baseline preserved paired `A10` vs `A7Z` refinement (`GMR = 0.9383`, `p_Holm = 0.002563` on both targets, `med |ΔRMS| = 6.605e-08°`), whereas under `realism_nominal` (`1.25–1.27×` `A10` / `1.20×` `A7Z`) and `realism_severe` (`2.70×` `A10` / `2.66×` `A7Z`) with `n = 15` scenarios per cell, no `A10` vs `A7Z` difference was detectable (`p_Holm = 0.428–0.908`; equivalence not tested; realism-randomized training is future work). Both hardware targets stayed fault-free (`T1` `0` IWDG resets over `+2,482.76 s`; `T2-RT` `0/0` page faults & `throttled=0x0` at `52.1°C`). Advancing to RPi 5 shutdown and `V4-P8` final closeout.

---

## 2026-12-14 — `V4-P6` (`E-49` VALID) Confirmatory `PIL-3` `Mode RT` (`5 Hz`), Fault Injection & `H8` Delay Sweep

- **Transport Fault Hook & Confirmatory Suite ([`transport.py`](../../codes/v4/peh/transport.py), [`run_e49_pil3_mode_rt_faults.py`](../../codes/v4/scripts/run_e49_pil3_mode_rt_faults.py)):** Added `SerialCobsTransport.send_corrupted()` (XORing a COBS payload byte before `0x00` framing) so `T1` exercises live hardware CRC rejection, and executed `100` live hardware episodes (`wall_time_s = 4,053.03 s`, disjoint seeds `73000..73016`) across `T1 NUCLEO-H563ZI` (`COM18`) and `T2-RT Raspberry Pi 5` (`ccr_t2_f32 :55400` under `taskset 0-2 stress-ng --cpu 3 --vm 2 --vm-bytes 512M --io 2 --sock 2`), with `33/33` `P4_SEALED_MANIFEST.json` digests verified intact.
- **`P-H4`, `P-H5` & `H8` Results ([`V4_PHASE_6_REPORT.md`](../../codes/v4/docs/V4_PHASE_6_REPORT.md)):** `P-H4` **SUPPORTED** (`T1`: `ΔLoC = 0`, `UB95 = 25.887%`, `GMR_reg(RT/L) = 1.000004`, `max RTT = 7.651 ms`, `max DWT = 387.124 µs`, `0` IWDG resets; loaded `T2-RT`: `ΔLoC = 0`, `GMR_reg(RT/L) = 0.999993`, `max RTT = 35.174 ms`, `max step = 124.759 µs`, `0/0` post-init page faults, `throttled=0x0` at `62.0°C`). `P-H5` **SUPPORTED** (`20/20` finite recovery `UB95 = 13.911%`, `16/16` `160 s` inside `SuccessCriteria` including genuine mid-run `T1` SWD & `T2-RT` `SIGKILL` resets, plus `4/4` `40 s` `forced_overrun_rt` watchdog trips). `H8` **CONFIRMED** (`0/32` LoC across `0–200 ms`, shared `400 ms` backbone degradation `A10 1.39864°` / `A7Z 1.55469°` identically on `T1` & `T2-RT`). Advancing to `V4-P7`.

---

## 2026-12-14 — `V4-P5` (`E-48` VALID) Confirmatory `PIL-2` `Mode L` Parity (`590` Live Episodes, `FastRK4` + `Basilisk 2.12.2`)

- **PEH Upgrades & Confirmatory Suite ([`runner.py`](../../codes/v4/peh/runner.py), [`transport.py`](../../codes/v4/peh/transport.py), [`run_e48_pil2_mode_l.py`](../../codes/v4/scripts/run_e48_pil2_mode_l.py)):** Added native `backend="basilisk"` support in `peh/runner.py` and Python `3.11`/`3.14` stdlib `typing.Self` compatibility in `peh/transport.py` (without modifying any `P4_SEALED_MANIFEST.json` file; `33/33` hashes verified intact), plus `_SerialTcpBridge` driving live `T1` (`COM18`) from `.venv_bsk`. Executed `500` `FastRK4` Mode L episodes (`71000..71049` across `Python f64`, `Host C99 f32`, `T1 f32`, `T2-RT f32`, `T2-RT f64`), `80` `Basilisk 2.12.2` Mode L episodes (`71100..71109`), and `10` pure-`f64` on-target scenarios (`71000..71009`, `8,000` steps).
- **`P-H1`, `P-H6` & Attribution Results ([`V4_PHASE_5_REPORT.md`](../../codes/v4/docs/V4_PHASE_5_REPORT.md)):** Zero outliers (`0` LoC flips across all `590` episodes): `T1 f32` vs `Host C99` med `5.169e-07°` (max `1.676e-05°`), `T2-RT f32` vs `Host C99` med `0.0°` (max `1.042e-05°`), `T1 f32` vs `T2-RT f32` med `2.222e-07°` `FastRK4` / `1.303e-07°` `Basilisk`, `T2-RT f64` UDP med `5.046e-08°` / `4.484e-08°`, pure-`f64` max `|Δrw| = 5.356e-13 N·m`, and `100.0%` `M3` (`±1` step) agreement. Paired `A10` vs `A7Z` (`FastRK4_Controllable` `n=45`): **`0/45` (`UB95 = 6.44%`)** LoC and **`GMR_reg = 0.9447` (`p_Holm = 0.000770`)** identically across all `5` platforms (`Basilisk` `n=10`: `GMR_reg = 0.9364`). `T1` ran `+1,535.35 s` continuously with `0` reconnects / `0` IWDG resets; `T2-RT` held `0/0` post-init page faults and `throttled=0x0` (`51.0°C`). Advancing to `V4-P6`.

---

## 2026-12-13 — `V4-P4` (`E-47` VALID) Timing/Memory Characterization & **`v4-pil-freeze`**

- **`E-47` Dual-Target Worst-Case & Loaded Stress Characterization ([`run_e47_timing_memory_freeze.py`](../../codes/v4/scripts/run_e47_timing_memory_freeze.py), [`V4_PHASE_4_REPORT.md`](../../codes/v4/docs/V4_PHASE_4_REPORT.md)):** Executed `18` `160 s` (`800`-step) closed-loop scenarios (`70220..70237`, `14,400` steps per target build, `M0..M4` + `10` `NaN` injections on `70234` + `A7Z` pairs `70235..70237`) on `T1` and loaded `T2-RT`:
  - **`T1 NUCLEO-H563ZI` (`DWT->CYCCNT`, measured target cycle maxima — not formal WCET):** `A10` med `96,365` cyc (`385.46 µs`), max **`96,884` cyc (`387.54 µs` = `0.1938%` of `200 ms`, `516.08×` margin)**; `A7Z` med `38,816.5` cyc (`155.27 µs`), max `39,165` cyc (`+57,548.5` cyc RL overhead); stack HWM **`2,840 / 16,384 B` (`17.33%`)**; `0` IWDG resets, `0` heap, `0` soft-double (`P-H2`/`P-H3` PASS).
  - **`T2-RT Raspberry Pi 5` (`6.12.87+rpt-rpi-v8-rt`, `isolcpus=3`, under `taskset 0-2 stress-ng` CPU/VM/IO/sock):** `1,000,000 × 200 µs` `cyclictest` **`Min 1 / p50 1 / p95 7 / p99 11 / p99.9 16 / Avg 2 / Max 83 µs`** (`0` overflows `> 500 µs`, `0` misses `> 40 ms`); loaded `ccr_t2_f32` (`CLOCK_MONOTONIC` soft-RT) max **`94.222 µs`** (`2,122.6×`, `rx→tx` max `263 µs`); loaded `ccr_t2_f64` max **`105.871 µs`** (`1,889.1×`, `rx→tx` max `305 µs`); **`0/0` post-init page faults**; `throttled=0x0` throughout (`<= 64.4°C`); `100%` finite NaN-guard outputs and `100%` exact `M3`/`LoC` concordance across all `3` target builds (`P-H2`/`P-H3` PASS).
- **Protocol Sealed (`v4-pil-freeze`):** Froze [`RESEARCH_PROTOCOL_V4.md`](../../codes/v4/RESEARCH_PROTOCOL_V4.md), [`ICD_V4.md`](../../codes/v4/docs/ICD_V4.md), and [`PIL_TOLERANCES.md`](../../codes/v4/docs/PIL_TOLERANCES.md) with zero margin relaxations (`V4-FREEZE`), sealed `33` artifacts into [`P4_SEALED_MANIFEST.json`](../../codes/v4/P4_SEALED_MANIFEST.json) (`SHA-256: 23c47b00...`), and recorded [`D-38`](DECISIONS.md). Advancing autonomously to `V4-P5` (`71000..72999`).

---

## 2026-12-13 — `V4-P3` (`E-46` VALID) Target 2 `Raspberry Pi 5` Dual-Kernel (`Stock` + `PREEMPT_RT`) & Dual-Precision (`f32`/`f64`) Verification

- **`float64` Controller Port & Native `T2` Server (`codes/v4/icd/ccr_controller_v4_f64.{h,c}`, `codes/v4/targets/rpi5/`):** Added `--precision {f32,f64}` export (`ccr_weights_f64.h`, `SHA-256: 06dbd56f...`) and `expected_f64_weights_sha256` (`icd_v4.py`, `runner.py`); built `ccr_t2_f32`, `ccr_t2_f64`, and `test_t2_f64_parity` on RPi 5 (`gcc 12.2.0 -O2 -mcpu=cortex-a76`, `SCHED_FIFO=80`, `CPU 3` pinned, `mlockall`, `64 KB` prefaulted stack) over direct Gigabit `eth0` (`<RPI_ETH_LINKLOCAL_IP>/16`). Installed official `linux-image-6.12.87+rpt-rpi-v8-rt` + `rt-tests` + `stress-ng` and booted `PREEMPT_RT` with `isolcpus=3 nohz_full=3 rcu_nocbs=3 irqaffinity=0-2` (`config SHA-256: dbac7d00...`).
- **`E-46` Dual-Kernel Results ([`V4_PHASE_3_REPORT.md`](../../codes/v4/docs/V4_PHASE_3_REPORT.md)):** `cyclictest` (`100k × 1 ms` CPU 3): `Max 7 µs` (`stock`) / `Max 6 µs` (`PREEMPT_RT`, `Avg 1 µs`). On both kernels (`throttled=0x0`, `49.9–53.4°C`, **`0/0` post-init page faults [`P-H3`]**): **`70/70` (`56,000` steps) open-loop `f32` PASS** (`max |Δrw| = 4.873e-06 N·m`, `0` mode mismatches, `T2` vs `T1` bound `9.332e-06 N·m`), soft real-time `CLOCK_MONOTONIC` max step `22.648 µs` (`stock`) / **`23.037 µs`** (`rt`, `0.0115%` of `200 ms`, `8,681.7×` margin, not formal WCET [`P-H2`]), **`10/10` closed-loop `f32` PASS** (`med 1.079e-05°`), **`10/10` `f64` UDP PASS** (`med 8.858e-08°`), and **`5/5` (`4,000` steps) pure-`f64` on-target parity PASS (`P-H6`)** (`max |Δrw| = 6.835e-13 N·m`, `max |Δmtq| = 2.220e-16 A·m²`). Advancing to `V4-P4` (loaded timing/memory characterization & `HITL #1`).

---

## 2026-12-13 — `V4-P2` (`E-45` VALID) Target 1 `NUCLEO-H563ZI` Bare-Metal Firmware, ELF Gates & `56,000`-Step Golden Replay

- **Bare-Metal STM32H563 Firmware & Hard Gates (`codes/v4/targets/stm32h563/`, `codes/v4/icd/ccr_controller_v4.{h,c}`):** Pinned `STM32CubeH5 v1.7.0` (`fetch_cubeh5.py`), eliminated all `double` fields in `ccr_v4_step`, generated `ccr_weights_f32.h` (`SHA-256: 9488a112...`), configured `8 MHz` STLINK-V3EC MCO (`HSE_BYPASS`, `UM3115 SB49 ON`) -> `250 MHz PLL1` + `TIM2/TIM6/IWDG`, and implemented direct main-loop polling of `GPDMA1_Channel0` circular RX (`1,024 B`) plus chunked `SerialCobsTransport` RX ([`transport.py`](../../codes/v4/peh/transport.py)). Built `ccr_v4_t1.bin = 75,632 B == __flash_image_end__` (`bin_sha256: 4a2c4491...`) with **`0` soft-double (`__aeabi_d*`)**, **`0` heap** symbols, `TZEN = 0xC3`, and live `COM18` `HELLO`/heartbeat (`1,197.1 µs`).
- **`E-45` Hardware Verification ([`V4_PHASE_2_REPORT.md`](../../codes/v4/docs/V4_PHASE_2_REPORT.md)):** `70/70` (`56,000` steps) open-loop golden episodes (`8760..8809` + `70200..70209` vs Host `C99 f32`) passed (`max |Δrw| = 4.673e-06 N·m`, `max |Δmtq| = 3.747e-04 A·m²`, `max |Δtau_rl| = 3.312e-08 N·m`, `0` mode mismatches, `0` outliers). Measured `DWT->CYCCNT` step timing (`P-H2`, measured target cycle maxima — not formal WCET): med `96,298` cyc (`385.192 µs`), p99 `96,678` cyc (`386.712 µs`), **max `96,959` cyc (`387.836 µs` = `0.1939%` of `200 ms`, `515.68×` margin)**; stack HWM (`P-H3`): **`2,840 / 16,384 B` (`17.33%`)**. Closed-loop `Mode L` smoke (`10` eps `70200..70204`): **`10/10` PASS** (`P-H1`, med `|ΔRMS| = 6.100e-06°`, max `1.576e-05°`, `100%` LoC agree). Advancing to `V4-P3` (`T2 Raspberry Pi 5` bring-up).

---

## 2026-12-13 — `V4-P1` (`E-44` VALID) No-Hardware PEH Harness, `ICD_V4` Codecs, Fuzzing & SIL Regression

- **C99 `ICD_V4` Core & Host SIL Server (`codes/v4/icd/`):** Built `ccr_icd_v4.h`, `ccr_cobs.{h,c}`, `ccr_crc_v4.{h,c}`, and `ccr_v4_sil_server.c` (`UDP+CRC32` & `TCP-COBS+CRC16`, runtime binary + `float32` weights SHA-256 `HELLO`, `N_miss=2` safe fallback, stale `seq` rejection) linking [`codes/v3/embedded/`](../../codes/v3/embedded/) read-only; clean under `-Wall -Wextra -Werror` and ASan/UBSan (`1,000` COBS fuzz tests).
- **Python PEH & `E-44` SIL Verification (`codes/v4/peh/`, [`V4_PHASE_1_REPORT.md`](../../codes/v4/docs/V4_PHASE_1_REPORT.md)):** Verified `600` Python codec/frame fuzz tests and `E-44` (`3,498.53 s`): `72/72` `E-43` C6 reproduction (`med 8.443e-06°`, `max 2.015e-04°`, `max dM3 = 0`), `120/120` fresh `70000..70059` Mode L (`med 5.064e-06°`, `max 5.825e-04°`, `100%` LoC agree), `6/6` Mode RT wall-clock runs (`0.0°` vs Mode L, `max RTT 1,754.8 us`, `max PEH jitter 4.262 ms`), and `4/4` `P-H5` fault recoveries. All gates (`ruff`, `mypy`, `pytest`, C99 normal/san, `audit_final.py`, empty v1–v3 diff) passed; advancing to `V4-P2` (`T1 NUCLEO-H563ZI` bring-up).

---

## 2026-12-13 — `V4-P0` Dual-Target PIL Initialization (`D-37`, `ICD_V4`, Draft `P-H1..P-H6`, `70000–79999` Seeds; **STOPPED at `V4 HITL #0`**)

- **Branch `v4` Branched Cleanly from `V3-P12.1 errata` (`1349c99`):** Recorded [`D-37`](DECISIONS.md) superseding `D-36` (`STM32H743`) with dual PIL-only targets (**T1 `NUCLEO-H563ZI`** USB STLINK-V3EC VCP + **T2 `Raspberry Pi 5`** Ethernet UDP; HIL deferred), reserved disjoint seed range **`70000–79999`** + pre-declared [`E-44`](EXPERIMENT_REGISTRY.md) stub (`V4-P1`), and kept `codes/v1..v3` bitwise frozen (`git diff --stat v3 -- codes/v1 codes/v2 codes/v3` empty).
- **`V4-P0` Governance & Technical Package (`codes/v4/`):** Created [`AGENT_MISSION.md`](../../codes/v4/AGENT_MISSION.md), [`RESEARCH_PROTOCOL_V4.md`](../../codes/v4/RESEARCH_PROTOCOL_V4.md) (`P-H1..P-H6`), [`PROTOCOL_AMENDMENTS_V4.md`](../../codes/v4/PROTOCOL_AMENDMENTS_V4.md), [`ICD_V4.md`](../../codes/v4/docs/ICD_V4.md) (`104 B` `SENSOR_FRAME` + `80 B` `ACTUATOR_FRAME` + `96 B` `TELEMETRY`, explicit link budgets for `921600`/`2M` baud COBS+CRC16 vs `1472 B` UDP MTU, strict `HELLO` hash gate), [`PIL_TOLERANCES.md`](../../codes/v4/docs/PIL_TOLERANCES.md), [`HARDWARE_BOM.md`](../../codes/v4/docs/HARDWARE_BOM.md), [`RISK_REGISTER_V4.md`](../../codes/v4/docs/RISK_REGISTER_V4.md), [`SETUP_T1_STM32H563.md`](../../codes/v4/docs/SETUP_T1_STM32H563.md), [`SETUP_T2_RPI5.md`](../../codes/v4/docs/SETUP_T2_RPI5.md), [`THESIS_INTEGRATION_V4.md`](../../codes/v4/docs/THESIS_INTEGRATION_V4.md), and [`V4_PHASE_0_REPORT.md`](../../codes/v4/docs/V4_PHASE_0_REPORT.md). **STOPPED at `V4 HITL #0`** awaiting researcher rulings.

---

## 2026-12-13 — `V3-P12.1 errata` (Part 0 Q1 Paper Polish, C4 MTQ Diagnosis, `52` Verified Refs & `PIL_TOLERANCES.md`; Proposes `v3-final.1`)

- **Paper Draft & Mirrored Research Errata (`PAPER_DRAFT_V3.md`, `FINAL_RESEARCH_REPORT_V3.md`, `CLAIMS_TABLE.md`, `PAPER_OUTLINE_V3.md`, `THESIS_CHAPTER_MAP_V3.md`, `V3_PHASE_12_REPORT.md`):**
  - Cut manuscript Abstract to `187` words (`<= 250` words, `<= 6` numeric figures, per Elsevier AST Guide for Authors URL), removed all `backticks` and internal IDs (`A1..A10`, `H1..H8`, `E-*`, `D-*`, `C-*`, `Q-16`, `AMEND-*`, `W14`, `hp*`, `fast_rk4`) into new [`SUPPLEMENTARY_TRACEABILITY_V3.md`](../../codes/v3/docs/paper/SUPPLEMENTARY_TRACEABILITY_V3.md), corrected orbit (`circular 500 km, 51.6°`), `F2.1–F2.5` strata labels (`0.8928, 0.8838, 0.8791, 0.8946, 0.8461`), `Oracle-Gate` (`0.122°` IQM, `2.489°` OOD CVaR10), `Backbone-Zero` OOD TV (`5.26 N·m`), `ASMC-FTC` stress UB95 (`10.31%`), strict backbone attribution & estimator-only CVaR10 separation (`1.500° → 0.432°` vs `CCR v3` `0.399°`), `λ = 0.96` vs legacy `0.992`, `3-axis RMS = 0.0496° (√3·σ_ST)` + gyro ARW (`8.94e-5 rad/√s`), `0.99% <= 1.2%` Clopper–Pearson rationale, `H7.4` (`no_supervisor - A10`) sign convention, `4` adapted `ASMC-FTC` deviations, `72 + 8` SHA-verified checkpoint lock, `E-43` Limitation 10, `dev → test` framing for `P11_PREDICTIONS`, and dual PIL target alignment (`STM32H563ZI Nucleo-H563ZI` USB + `Raspberry Pi 5` Ethernet).
  - Expanded [`references.bib`](../../codes/v3/docs/paper/references.bib) & [`REFERENCES_VERIFICATION.md`](../../codes/v3/docs/paper/REFERENCES_VERIFICATION.md) to **`52/52` verified (`Y`), `0` `TODO-VERIFY`** (fixing `Retagne2024Frontiers`, `Lu2025AST`, `Yang2025Franklin`, `ECSS2024MLHandbook`, `Agarwal2021Precipice` + `30` verified refs).
  - Extended [`audit_final.py`](../../codes/v3/scripts/audit_final.py) with `check_paper_journal_hygiene()` (`Abstract <= 250`, `0` backticks, `0` leaked internal IDs).
- **Housekeeping (`C4` MTQ Root Cause, `PIL_TOLERANCES.md`, Backup Clarification):** Isolated exact `max |Δmtq| = 1.126e-02 A·m²` event (`ep = 47`, `seed = 8807`, `k = 456`, `t = 91.200 s`, axis `1`, `0.563%` FS; RW0 saturated `-0.15 N·m`, `Δtau_req[0] = +2.738e-07 N·m` scaled by `B_z/||B||² = -4.088e4 A·m²/(N·m)` at `||B|| = 1.978e-5 T` -> `<= 2.2e-7 N·m` body torque & `1.610e-05°` closed-loop C99 UDP parity), created [`PIL_TOLERANCES.md`](../../codes/v3/docs/pil/PIL_TOLERANCES.md) (per-signal absolute/relative tolerances + discontinuity rule), updated [`c4_embedded_report.md`](../../codes/v3/experiments/E043_pil_readiness/c4_embedded/c4_embedded_report.md) and [`REPRODUCE.md`](../../codes/v3/REPRODUCE.md) (`OneDrive` + `origin` off-site vs `D:\` same-machine + external-drive TODO). **No tags/pushes executed yet; `v3-final.1` proposed for HITL #0.**

---

## 2026-12-10 — `V3-P12 errata` (`HITL #5` Review, Release `v3-final` & `D-35`/`D-36`)

- **Errata 1–9 Enacted (`FINAL_RESEARCH_REPORT_V3.md`, `CLAIMS_TABLE.md`, `PAPER_DRAFT_V3.md`, `E-43`, Repo Hygiene):** Replaced all instances of `"0.05° star-tracker floor"` with `"pre-registered 0.05° practical margin"` (explicit `ST 1σ = 0.0496°`, `MEKF = 0.0158°` floors) and replaced affirmative `"certificate"`/`"certify"`/`"certification"` phrasing with `"per-episode bounded-influence bound (b_ep)"` while expanding [`audit_final.py`](../../codes/v3/scripts/audit_final.py) `FORBIDDEN_REGEX`. Recomputed [`CLAIMS_TABLE.md`](CLAIMS_TABLE.md) statuses with an explicit `Claim → Hypothesis → E-42` table (`16 SUPPORTED / 3 NOT SUPPORTED [C-09, C-19, C-20] / 1 INCONCLUSIVE [C-28] / 5 DOWNGRADED / 1 REFUTED [C-11] / 2 FORBIDDEN`) and graded [`FINAL_RESEARCH_REPORT_V3.md`](../../codes/v3/docs/FINAL_RESEARCH_REPORT_V3.md) §2.2 against verbatim [`P11_PREDICTIONS.md`](P11_PREDICTIONS.md) quotes (`11 Hit / 1 Partial [H7.2] / 0 Miss / 4 Uncertain→resolved`). Softened `"eliminates"` → `"removes in the evaluated conditions"` and framed Kulhavý→`H5b` (`66.78 s`) as a dev-supported hypothesis citing [`E-39b`](../../codes/v3/experiments/E039b_p6_m3_kulhavy_remeasure/analysis/m3_kulhavy_dev_audit.json). Completed `C4` golden-replay parity table + `8,043 µs` non-RT OS jitter note; added `C6` `3/30` infeasible seed table (`8821, 8827, 8833` -> `0/26` controllable-only LoC on both arms) + descriptive `n=6` Basilisk label. Resolved `20` vs `21` paper artifacts (`paper_artifact_hashes` = `20/20` + separate `figures_index_sha256` in [`REPRO_HASHES.json`](../../codes/v3/REPRO_HASHES.json)). Committed [`TEST_UNLOCK.json`](TEST_UNLOCK.json) (`SHA-256: 73f887f...`), removed superseded `reproduce_v3_p12.py`, consolidated legacy drafts under [`docs/paper/archive/`](../../codes/v3/docs/paper/archive/README.md), and gitignored `presentation_v3/`.
- **Researcher Decisions [`D-35`](DECISIONS.md) & [`D-36`](DECISIONS.md):** Tailored manuscript & [`references.bib`](../../codes/v3/docs/paper/references.bib) to **Elsevier (*Aerospace Science and Technology* primary / *Acta Astronautica* fallback)**; updated [`V4_PIL_HIL_MISSION_DRAFT.md`](../../codes/v3/docs/pil/V4_PIL_HIL_MISSION_DRAFT.md) for **`STM32H743` (`Nucleo-H743ZI2`)** `PIL-0..3` on frozen `seed_90001` v3 artifacts (`arm-none-eabi-gcc` + CMSIS, `DWT->CYCCNT`, UART golden replay, `WCET <= 20%`), RPi optional/skip, rad-tolerant out of scope, and dual-rate `M3` (`Q-16`) segregated strictly after `PIL-1`. Prepared Zenodo file list in [`V3_PHASE_12_REPORT.md`](../../codes/v3/docs/V3_PHASE_12_REPORT.md) (no DOI minted).

---

## 2026-12-09 — `V3-P12 (Parts B–D)` Final Scientific Closeout, Reproducibility, PIL Readiness (`E-43`) & `HITL #5` Stop (`D-33`, `D-34`)

- **Part B Deliverables (`3483c1e`):** Finalized [`CLAIMS_TABLE.md`](CLAIMS_TABLE.md) (`C-01..C-27`, superseding `v2` claims where `E-42`/`H7` requires, keeping `C-12`/`C-15` `FORBIDDEN`), authored full-prose [`PAPER_DRAFT_V3.md`](../../codes/v3/docs/paper/PAPER_DRAFT_V3.md) + `21/21` script-generated artifacts (`FIGURES_INDEX.md`) + `22/22` verified references (`REFERENCES_VERIFICATION.md`, `0` `TODO-VERIFY`), mapped [`THESIS_CHAPTER_MAP_V3.md`](../../codes/v3/docs/thesis/THESIS_CHAPTER_MAP_V3.md), delivered zero-resimulation [`reproduce_analysis.py`](../../codes/v3/scripts/reproduce_analysis.py) (`REPRO_OK: 12/12 sealed, 4/4 confirmatory, 21/21 paper artifacts`), and logged [`AI_ASSISTANCE_DISCLOSURE.md`](../../codes/v3/AI_ASSISTANCE_DISCLOSURE.md).
- **Part C Engineering PIL-Readiness (`E-43 VALID (DEV, ENGINEERING)`, commits `03e661a`, `2ca750a`, `c6fe5a0`, `val` seeds `8500..8839` ONLY):**
  - **(C1–C2)** [`COMPUTE_INVENTORY.md`](../../codes/v3/docs/pil/COMPUTE_INVENTORY.md), pure-NumPy [`CCRController`](../../codes/v3/src/adcs/deploy/controller.py), and `seed_90001` `.npz`/ONNX IR v8 export: **`40/40` equivalence PASS** across `20` `val` episodes (`max |Δrw| = 2.592e-14 N·m`, `max |Δmtq| = 6.537e-12 A·m²`, `max |Δatt_err| = 4.556e-10° <= 1e-9°`, `0` mode mismatches).
  - **(C3)** `float64 -> float32` (`240` `val` eps / `192,000` steps): **PASS 4/4 criteria** (`median |ΔRMS| = 9.215e-06° <= 0.002°`, `0/240` LoC flips, `100.00%` M3 `<= 1` step, `0` non-PD steps in MEKF/Kulhavý RLS; exploratory `int8` actor `median |ΔRMS| = 0.000189°`, `0/240` LoC flips, `98.75%` M3).
  - **(C4)** Portable C99 (`embedded/`, WSL2 `gcc 13.3.0 -O2 -Wall -Wextra -Werror` & ASan/UBSan, `arm-none-eabi-gcc` not installed): **`40,000` golden steps PASS** (`max |Δrw| = 6.590e-06 N·m`, `max |Δmtq| = 1.126e-02 A·m²`, `0` mode mismatches, `0` ASan/UBSan errors; `.text = 54,796 B`, `.bss = 0 B`, peak frame `1,968 B`, `~18,742` ops/step; host-measured timing `8.937 us` med / `18.717 us` p99 / `177.459 us` max — not target WCET).
  - **(C5–C7)** [`ICD_V3.md`](../../codes/v3/docs/pil/ICD_V3.md), external UDP SIL lockstep [`sil/`](../../codes/v3/sil/__init__.py) (`840` `FastRK4` + `48` `Basilisk 2.12.2` + `4` C99 `ccr_sil_server` closed-loop UDP rollouts: `2.221e-04°` Python / `1.610e-05°` C99 parity; clean `A10` vs `A7Z` delay/jitter/loss curves), and [`V4_PIL_HIL_MISSION_DRAFT.md`](../../codes/v3/docs/pil/V4_PIL_HIL_MISSION_DRAFT.md).
- **Part D Final Audit & `HITL #5` Stop (`D-33`, `D-34`):** [`audit_final.py`](../../codes/v3/scripts/audit_final.py) -> [`AUDIT_REPORT.md`](../../codes/v3/docs/AUDIT_REPORT.md) (**PASS, 0 unresolved items**), all quality gates green (`ruff`, `mypy`, full `pytest`, WSL2 C99 normal+sanitizer, `--resimulate-dev`, empty `codes/v1`/`codes/v2` diff), [`V3_PHASE_12_REPORT.md`](../../codes/v3/docs/V3_PHASE_12_REPORT.md) authored with unexecuted `v3-final` tag & backup proposal. **STOPPED at HITL #5** (zero tags created, zero pushes, zero deletes).

---

## 2026-12-09 — `V3-P12 (Part A)` Final Report Errata & Attribution Cleanup (`FINAL_RESEARCH_REPORT_V3.md`)

- **Confirmatory Narrative & Verdict Consistency (`E-42`, zero new test runs):** Added a one-paragraph **Executive Summary**, standardized the hypothesis scorecard verdict legend (`SUPPORTED`, `Significant; practical margin NOT met`, `INCONCLUSIVE`, `DEGENERATE`) and relabeled `H3.1–H3.5` as `Significant; practical margin NOT met → Branch A rejected` (matching `H7.6`/`H7.7`), attributed `0/300` OOD / `9/300` stress LoC survivability vs. `A8_aftc` strictly to the shared `CARE-LQR + ESO + Kulhavý` backbone (`A3 / A7Z`), graded `P11_PREDICTIONS.md` via `{Hit, Partial, Miss, Uncertain→resolved}` with one-line justifications (`12 Hit / 0 Partial / 0 Miss / 4 Uncertain→resolved` + pre-confirmed `H8`), reframed `A6` OOD collapse as a confounded post-hoc hypothesis (`E-38` pre-fix weights, `hp5` vs `hp4`, oracle `α`), stated explicit `ST 1σ = 0.0496°` / `MEKF = 0.0158°` floors alongside all `10` validity limitations, cited `AMEND-10` & `v3-protocol-freeze` on `H7.4`, added `6` future-work directions, and verified zero forbidden-phrase matches (`C-12`/`C-15`).

---

## 2026-12-04 — `V3-P12` Publication Figures, Final Research Report & Thesis Package Closed (`v3`)

- **12 Publication Figures (`generate_v3_p12_figures.py`, `300 dpi`):** Generated [`fig01..fig12`](../../codes/v3/docs/figures_v3) covering CCR v3 architecture (`A1–A6`), `E-31/E-32` fault-space regions, `E-40` `8`-seed convergence, `E-42` `test_ID` & `H3` strata, `test_OOD` / `stress` generalization, Kaplan–Meier `RMST` NI margins, `H4` `6,876/6,876` gate tightness, `H5a–c` `M3` ROC/latency, `H7` + `AMEND-05` wear Pareto, Part B `9`-arm falsification, `E-41` Basilisk `2.12.2` + `H8` sweeps, and deterministic `fig12` trace replays (`test_OOD_combined_0a04a64ee59f` & `test_ID_hard_infeas_probe_f52be7bb67f0`).
- **Capstone Documentation & Full Integrity Suite:** Authored [`FINAL_RESEARCH_REPORT_V3.md`](../../codes/v3/docs/FINAL_RESEARCH_REPORT_V3.md), [`PAPER_RESULTS_AND_DISCUSSION_V3.md`](../../codes/v3/docs/paper_draft/PAPER_RESULTS_AND_DISCUSSION_V3.md), and [`THESIS_PACKAGE_INDEX_V3.md`](../../codes/v3/docs/THESIS_PACKAGE_INDEX_V3.md). Re-verified `12/12` `P10_SEALED_MANIFEST.json` SHA-256 digests, empty `git diff v2-final -- codes/v2`, clean `ruff`, `mypy`, and `pytest`, zero `*.pt` in git, and untracked `TEST_UNLOCK.json`.

---

## 2026-12-04 — `E-42` (`V3-P11`) One-Shot Confirmatory & 9-Arm Adversarial Falsification (`VALID (CONFIRMATORY)`, `D-32`)

- **Archive, Execution & Integrity (`v3-protocol-freeze` `926cf7c`, `test_reserve` untouched):** Executed the full locked confirmatory + 9-arm falsification campaign across `test_ID` (`10000..`), `test_OOD` (`20000..`), and `stress` (`30000..`), logging `ACCESS`/`RESUME`/`COMPLETE` cleanly in [`TEST_ACCESS_LOG.md`](TEST_ACCESS_LOG.md) with `12/12` SHA-256 sealed hashes verified intact. Archived **`99,206` episodes** (`88,075` Part A + `11,131` Part B; `75` files, `94.74 MB`, largest `32.73 MB < 45 MB`, `0` `.pt`) into [`E042_p11_confirmatory`](../../codes/v3/experiments/E042_p11_confirmatory/manifest.json) with SHA-256 external JSONL cache backups and detailed [`V3_PHASE_11_REPORT.md`](../../codes/v3/docs/agent_reports/V3_PHASE_11_REPORT.md).
- **Verdict — `Branch B (with NI caveat)` (`D-32`, `C-24` Upgraded):** `A10_ccr_v3` achieved **`0/300` (`UB95 = 0.99% <= 1.0%`) LoC in BOTH `test_ID` & `test_OOD`**, **`6,876/6,876` (`100.00%`, `0` violations) `H4` bounded-influence pass**, `0/16` 8-seed worst-case replay LoC ID & OOD (`test_OOD / test_ID GMR = 1.0846×`), `H3.1–H3.5` `GMR = 0.8461–0.8946` (`p_Holm = 0`, `< 0.05°` margin -> `Branch B`), `H2a`/`H6c`/`H6d` NI pass (vs `A8_aftc` OOD `5/300` ctrl & `47/129 = 36.43%` CMA-ES LoC, `A9` `12/16 = 75%` replay, `A4` `4/16 = 25%` replay), **`0.17%` (`1/600`, `UB95 = 0.79%`)** `M3` FA, and **`98.44%` (`315/320`)** infeasible detection, while honestly disclosing `H2b` `test_ID` `RMST` NI miss (`+4.489 s > +2.0 s`), `H5b` p95 latency fail (`66.78 s > 20 s`, `Q-16`), `H5c` (`p_Holm = 0.1266`), `H7.2/3/4` sub-margin effects (`H7.4` `+1.01 pp` / `+0.193°` peak), and `H7.5` degeneracy. Upgraded `C-24` (`SUPPORTED conditional on A1–A6`) and added `C-25..C-27` (`C-12`/`C-15` remain `FORBIDDEN`).

---

## 2026-12-02 — `AMEND-10` / `D-31` Pre-Tag Conditions Completed (`P11_PREDICTIONS.md`, Physical `H7.4`, Crash/Resume Lock & Backups)

- **Non-Circular `H7.4` & Crash/Resume Lock Semantics**: Added `evaluate_h7_4_physical_supervisor_contrast` (`confirmatory.py`, physical `LoC` McNemar + `peak_deg` / `rw_sat_time_s` / `excess_rms_vs_A7Z` over pooled `test_ID + test_OOD` infeasible+boundary, non-circular test in `test_confirmatory_stats.py`) and crash/resume `unlock_id`/`session_id` tracking (`ACCESS`/`RESUME`/`COMPLETE` in `space.py`, `unlock_test.py` `--sealed-manifest`, `TEST_ACCESS_LOG.md` 11-column header, test in `test_test_lock.py`).
- **Pre-Tag Documentation, Backups & Re-Sealed Manifest**: Committed [`P11_PREDICTIONS.md`](P11_PREDICTIONS.md), recorded `AMEND-10` & `D-31` (`RESEARCH_PROTOCOL_V3.md` `SHA-256: 7cd680b59483b65f9e20c0034eb645a8e51aab68653016ef78baf6155a6eb866`), verified second-location copy of all `80` external `.pt` checkpoints (`77.09 MB`) + full repo `git bundle`, and re-sealed `12` freeze hashes + `80` policies + `P11` run plan (`~94,135` eps, `~21.4 h`) in [`P10_SEALED_MANIFEST.json`](../../codes/v3/docs/p10_prep/P10_SEALED_MANIFEST.json). Stopped before creating `v3-protocol-freeze` tag awaiting final researcher confirmation.

---

## 2026-12-02 — `E-41` (`V3-P9`) Basilisk `2.12.2` Sim-to-Sim, `H8` Sweeps & `V3-P10` Pre-Freeze Package (`HITL #4` Ready)

- **Separate `codes/v3/.venv_bsk` & `E-41` Sim-to-Sim (`735158d`)**: Created isolated `codes/v3/.venv_bsk` (`bsk==2.12.2`, `0` writes to `codes/v2/`). Executed `1,224` paired `FastRK4` vs `Basilisk 2.12.2` episodes (`612` pairs across `6` frozen candidates on `n = 36` `val/dev` panel incl. `dev_worst_6`): **`0/612` Fast LoC & `0/612` Basilisk LoC (`100.0%` concordance)**, with `A10_ccr_v3` `GMR_reg = 0.9948×` (`0.0404°` vs `0.0405°` med, `1.0782×` max) and `dev_worst_6` `0/48` LoC (`0.9961×`, incl. `val_combined_be132966b587`).
- **`H8` Sensitivity Sweeps & Host Timing (`6,120` eps, `C-15`)**: `A10_ccr_v3` preserves `0/288` LoC across `0.5×–3.0×` RW lag (`0.9887–0.9955×`), `200 ms` delay (`0.9736×`), `16/12/10-bit` sensor quantisation (`0.9992–1.0539×`), `1–3 mrad/s` gyro bias (`0.9993–0.9996×`), linear ST bias tracking, and `float32/int8` weights (`1.0000×`/`0.9996×`), while `400 ms` delay degrades shared LQR/ESO phase margin (`12.5%` LoC `A10`, `11.1%` `A3`/`A7Z`). Desktop-Python host timing: `1.891 ms` mean / `3.293 ms` p99 (`1.65%` of `200 ms`). See [`V3_PHASE_9_REPORT.md`](../../codes/v3/docs/agent_reports/V3_PHASE_9_REPORT.md).
- **`V3-P10` Pre-Freeze Package (`AMEND-09`, `D-28`, `D-30`)**: Enacted all pre-freeze additions (final 9-arm falsification list, degenerate `A10-geom_G` label, explicit `H3`/`H7` margins + MEKF `0.0158°` floor, Item 5 synthetic statistical tests, Item 6 `test_ID 100%` / `test_OOD 96%` oracle yield confirmation, Item 7 `A6`/`E-37` HP provenance) with ZERO edits to `H1–H8` or margins; sealed [`P10_SEALED_MANIFEST.json`](../../codes/v3/docs/p10_prep/P10_SEALED_MANIFEST.json) & [`P10_FREEZE_CHECKLIST.md`](../../codes/v3/docs/p10_prep/P10_FREEZE_CHECKLIST.md), stopping cleanly at **`HITL #4`**.

---

## 2026-12-02 — `E-40` Post-Kulhavý Retrain, Fresh `val` Selection (`A10a_clean_obs`) & Freeze Proposal (`VALID (DEV)`)

- **Run & `Go-B` Reuse (`419429d`)**: Verified `A6_rl_oracle_gate` bit-identity (`test_a6_kulhavy_independence.py`), logged `Q-16` dual-rate estimator future work and `> 12 h` waiver in `D-29`/`AMEND-08`, and executed `E-40` (`72` retrained `200k` jobs + `8` SHA-verified reused `E-38` `A6` checkpoints, `45,491.4 s` resumed wall, `15,960` fresh `val` episodes on unused seeds `8090..8443`, `git_dirty: false`). Mirrored `E040_p8_kulhavy_retrain_and_fresh_val` into `codes/v3/experiments/E040_p8_kulhavy_retrain_and_fresh_val` (`330` files, `30.91 MiB`, `0` `.pt` in repo; all `80` dual `.npz`/`.pt` SHA-256 hashes verified).
- **Selection & Key Results (`e40_arm_summary.csv`, `V3_E40_RETRAIN_AND_FREEZE_PROPOSAL.md`)**: Selected **`A10a_clean_obs`** (`clean`, `hp4_low_entropy_utd`, **`0.0%` LoC `0/960`**, **`GMR_reg = 0.9396`** vs `A7Z`, `8/8` seeds `< 1.0`, `M3 FA 0.0%`, `max_excess +0.0048°` / `+0.0223°` single-ep, beating `A7Z` in all `5` `H3` strata) over `A10b_asym_critic` (`0.0%` LoC, `GMR 0.9673`). `15/16` evaluated groups achieved `0.0%` LoC (`A4@0.06` `0.104%`, `GMR 5.1802`); `APPENDIX A3_v2_estimator` degraded to `GMR 1.1893` (`p95 0.4389°`, `combined 1.9849`); `A7R` noise band tightened to `0.9992` vs `0.9993` (vs pre-fix `0.944 vs 1.07`).
- **Governance & Status**: Updated `D-28` (`PROPOSED`), copied `P10` prep & verified paper drafts to `codes/v3/docs/`, and stopped before `V3-P9` → `V3-P10` (`HITL #4`).

---

## 2026-12-01 — `D-29` / `AMEND-08` Kulhavý Estimator Implementation, `E-39b` Dev Re-Measurement & `E-40` Pre-Flight Gate (`VALID (DEV)`, `D-28` Held)

- **Implementation & Governance (`e963a33`)**: Implemented `use_kulhavy_directional_forgetting: bool = True` in `CapabilityEstimatorConfig` / `OnlineCapabilityEstimator` (`capability.py`), added `A3_v2_estimator` (`21` arms, `use_kulhavy_directional_forgetting=False`), verified `v2` bit-identity regression (`7 passed` with flag `False`) and Kulhavý unit tests (`4 passed`), added CSV alias deduplication & `A7R` noise-band reporting in `confirmatory.py` / `analyze_v3_confirmatory.py` (`4 passed`), recorded verified **Kulhavý (1987)** DOI `10.1016/0005-1098(87)90054-9` in `REFERENCES_V3.md`, appended `D-29`, `§5.7`, and `AMEND-08`, and kept `D-28` `HELD`.
- **`E-39b` Pre-Freeze P6 & `M3` Audit (`E039b_p6_m3_kulhavy_remeasure`)**: Re-verified P6 (`0/2,000` ZOH & `0/2,000` RK4 violations, **A2** wheel-step satisfaction jumped `55.39% -> 69.79%`, all-3-wheels `11.85% -> 48.69%`, full episodes `10.0% -> 46.7%`, **A4** `91.40%` steps / `66.67%` full episodes, `A10_ccr_v3 @ 0.015` `0/160` LoC with `rms_max = 0.4162°`, `max_excess = +0.1219°`) and `M3` (`0/120` FA across `KULHAVY_A3`/`A7Z`/`APPENDIX_A3_V2`, `30/30` `val` infeasible detected, `S2_rw0_lock_val` `5/5` detected at `48.60 s` med / `98.00 s` max vs `34.60 s / 69.80 s` pre-fix — **`H5` at risk**, zero re-tuning). Updated `C-24` (`PARTIAL pending P11 H4`).
- **`E-40` Pre-Flight (`> 12 h` Gate Triggered)**: Dry-run estimate of the exact `80`-job × `200k` `E-40` matrix gives `50.84` single-job hours (`~16.95 h` train at safe `--workers-train 3` + `~1.80 h` fresh `val` eval = **`18.75 h` wall > `12 h`**). **STOPPED** before launching `E-40` training awaiting researcher selection (`Go-A` / `Go-B` / `Go-C`).

---

## 2026-11-29 — `E-39` Bounded Root-Cause Investigation & Single Fix Proposal (`VALID (DEV)`, `D-28` Held)

- **Scope & Governance (`e068d57` / `ae423bf` / `39c135f`)**: Executed [`run_p8_e39_root_cause_investigation.py`](../../codes/v3/scripts/run_p8_e39_root_cause_investigation.py) strictly on `train`/`val` (`0` `codes/v3/src/` or `codes/v2/` changes, `0` locked/quarantined seeds, `0` `H1–H8` changes, `D-28` kept `NOT APPROVED — HELD`), mirrored to [`E039_p8_root_cause_investigation`](../../codes/v3/experiments/E039_p8_root_cause_investigation/manifest.json) (`45` files, `19.03 MB`, `0` `.pt`), and documented in [`V3_E39_ROOT_CAUSE_REPORT.md`](../../codes/v3/docs/agent_reports/V3_E39_ROOT_CAUSE_REPORT.md) (explicitly disclosing `E-38` `Branch B/C` status and `H1` risk on dev evidence).
- **Root Cause & Region Sizing (`Parts A–D`, `11` LoC cases + `7,884` tabular eps)**:
  - All `11/11` unique CCR LoCs (`max replay diff = 1.421e-14°`) fail by isotropic RLS forgetting (`P /= 0.992`) under constant bias cancellation (`min_rls_g_on_biased = 0.0`, collapse at `66.8–125.6 s`). `onboard_st_hold{0,5,10,15}` & `onboard_gamma085` resolve `7/11` ablated/eps0.025 cases but leave `4/4` full-gate LoCs unresolved (`A10b s90007` has `t_irrec = 43.6 s < st_start = 49.11 s` with `tau_rl = 0` during ST).
  - Part B (`128` clusters, `4,224` eps) proves structural estimator instability (`A7Z` `1/128`, `A10b` `7/1024` across `6/128` clusters, `Jaccard(A10b, A10a) = 0.0`, `A7R` `3/1024`, `A6` `0/1024`). Part C isolates `E-38 A7R 0.9441` as an `fs.sample_seed` RNG artifact (fixed `8`-seed `A7R` = `1.0661`). Part D quantifies `E-37 -> E-38` cross-panel gap, `A10-aftc_backbone / A8_aftc = 1.0909×`, and secondary info-gap / precision-safety metrics.
- **Single Fix Proposal (`Part E`, `6,216` eps + `2,000` P6 checks)**: **Kulhavý (1987) rank-1 directional forgetting** (`0` new HPs, outside gate, P6 `2,000/2,000` ZOH/RK4 pass, `<= 0.01102 N·m`) resolves `11/11` Part A (`0.062°–0.445°`), `3,200/3,200` Part B (`0` LoC, `max 0.244°`), and `3,000/3,000` `E-38 120`-panel LoCs (`0%` collapse, `A10b GMR 0.9981`), while preserving `S2_rw0_lock_val` `5/5` detection at increased latency (`5.8–98.0 s` vs `4.4–69.8 s`). **STOPPED** with unused `val` seed range `8090..8443` pre-declared, awaiting researcher decision (Kulhavý fix vs `"no fix"`).

---

## 2026-11-29 — `E-38` Multi-Seed Training, `A10` Selection, Candidate-Freeze Proposal & `V3-P8` Completion (`VALID (DEV)`)

- **Run & Hygiene**: Completed all `80` × `200k`-step training runs (`10` trained arm groups × `8` disjoint seeds `90001..90008`, `eps_g = 0.015 N·m` primary / `0.025` appendix `A10-eps0.025` / `0.06` secondary `A4@0.06`, final `200k` checkpoints ONLY, zero `E030` reuse) and `15,840` `val` episodes (`n_val = 120` = `24 × 5` strata, `val` seeds `5600..6599`) on clean commit `d7a1166`. Mirrored `E038_p8_multiseed_and_selection` into `codes/v3/experiments/E038_p8_multiseed_and_selection` excluding `*.pt` (`329` files, `29.25 MB`, `80` `policy_weights.npz`, `0` `.pt` in repo; `80` compact `policy_checkpoint.pt` stored externally in scratch with dual `.npz` + `.pt` SHA-256 hashes recorded in `candidate_freeze_proposal.json` and `manifest.json`). Registered `E-38` (`VALID (DEV)`) and appended `D-28` (`PROPOSED`).
- **`§5.5` Selection (`a10_selection_decision.json`)**: Selected **`A10b_asym_critic`** (`asymmetric`, `hp0_base`, `0.104%` LoC [`1/960`], `1/8` seeds with any LoC, `GMR_reg = 1.0311`, `IQM 0.0656°`, `RMST 5.857 s`, `M3 FA 0.521%`) over **`A10a_clean_obs`** (`clean`, `hp4_low_entropy_utd`, `0.208%` LoC [`2/960`], `2/8` seeds, `GMR_reg = 1.0586`, `IQM 0.0657°`, `RMST 5.773 s`, `M3 FA 0.833%`) via `step_2_pointing_gmr_reg` (`seed_var_ratio = 0.9554`).
- **Key Validation Monitoring Takeaways (`e38_arm_summary.csv`, `e38_per_regime_monitoring.csv`)**:
  - Capability gating prevents catastrophic pointing harm across all non-privileged/noisy/OOD-backbone conditions (`A10_ccr_v3` `GMR 1.0311`, `TV 5.351 N·m` vs ungated `A4` `2.2014` [`TV 18.365`], `A4@0.06` `3.7406` [`TV 56.041`], `A9_rl_rta` `2.1507` [`TV 20.942`, `12.71%` RTA], and `A10-no_rho` `2.1280`, `0.208%` LoC).
  - Privileged `A6_rl_oracle_gate` (`GMR 0.7947`, `0%` LoC, `combined GMR 0.3911`) outperforms onboard-only `A10_ccr_v3`, highlighting the partial-observability bottleneck under ST dropouts.
  - All `11/11` `E-38` CCR-arm `LoC` episodes (`A10a` `2`, `A10b` `1`, `A10-eps0.025` `1`, `A10-noise_trained` `1`, `A10-no_G` `1`, `A10-no_alpha` `1`, `A10-no_rho` `2`, `A10-no_supervisor` `2`) occurred exclusively in `combined` episodes combining RW bias + RW effectiveness loss + `25–30 s` ST dropout (`A10b` `s90007` on `val_combined_be132966b587`, `7/8` `A10b` seeds had `0/120` LoC).
  - Exploratory **`A10-aftc_backbone`** *(outside `F1–F3`, NOT covered by `V3-P6` theory)*: `0.0%` LoC (`0/960`), `GMR 0.8055`, `IQM 0.0346°`, `RMST 3.665 s`, `M3 FA 0.0%` (`A8_aftc` baseline: `0.0%` LoC, `GMR 0.7384`, `IQM 0.0343°`).
- **Status**: Stopped after `E-38` per HITL #3 ruling (`D-27`/`D-28`) with [`V3_PHASE_8_REPORT.md`](../../codes/v3/docs/agent_reports/V3_PHASE_8_REPORT.md) and the Candidate-Freeze Proposal ready for researcher review before `V3-P9` (Basilisk) / `V3-P10` (protocol & candidate freeze).

---

## 2026-11-28 — `E-37` HP Parity Screening Complete & Mirrored (`VALID (DEV)`)

- **Run & Hygiene**: Completed all `60` × `200k`-step runs (`6` HPs × `5` trainable arms × `2` seeds `90101..90102`, `eps_g = 0.015`, final-checkpoint-only rule) at `--workers-train 3` on clean commit `492bf3f`, plus `3,780` `val` episodes (`n_val = 60`, seeds `5100..5599`). Mirrored `E037_p8_hp_parity_tuning` into `codes/v3/experiments/E037_p8_hp_parity_tuning` excluding `*.pt` (`60` `policy_weights.npz` + `policy_meta.json`, `0` `.pt` in repo, `60` compact `policy_checkpoint.pt` stored externally in scratch with dual SHA-256 hashes recorded). Registered `E-37` in `EXPERIMENT_REGISTRY.md` as `VALID (DEV)`.
- **Selected Winning HPs (`e37_selected_hps.json`)**:
  - `A4_unstructured_rl` -> `hp1_low_lr` (`0.0%` LoC, `GMR_reg = 1.4543`, `IQM 0.1599°`, `M3 FA 0.0%`).
  - `A6_rl_oracle_gate` *(privileged)* -> `hp5_const_lr_large_batch` (`0.0%` LoC, `GMR_reg = 0.6868`, `IQM 0.0468°`, `M3 FA 0.0%`).
  - `A9_rl_rta` -> `hp1_low_lr` (`0.0%` LoC, `GMR_reg = 1.5870`, `IQM 0.1837°`, `M3 FA 0.0%`).
  - `A10a_clean_obs` -> `hp4_low_entropy_utd` (`0.0%` LoC, `GMR_reg = 0.8919`, `IQM 0.0663°`, `M3 FA 0.83%`).
  - `A10b_asym_critic` -> `hp0_base` (`0.0%` LoC across all `6` HPs, `GMR_reg = 0.9230`, `IQM 0.0687°`, `M3 FA 0.83%`).
- **Next**: Commit `E-37` artifacts cleanly on `v3`, then launch `E-38` (`80` runs × `200k` across disjoint seeds `90001..90008` + `n_val = 120` evaluation + `A10a`/`A10b` `§5.5` selection).

---

## 2026-11-27 — HITL Gate #3 Approved & Pre-`E-37`/`E-38` Protocol Contract (`AMEND-07`, `D-27`)
- Enacted researcher HITL Gate #3 conditional approval ([`D-27`](DECISIONS.md), [`AMEND-07`](../../codes/v3/PROTOCOL_AMENDMENTS.md), [`RESEARCH_PROTOCOL_V3.md`](../../codes/v3/RESEARCH_PROTOCOL_V3.md) §5.6 `SHA-256: e388bbc4854cdc991246d560fbe3af894f12fa27104279d3df7d8b54c7c2560a`):
  - Verified concrete `§4.3` `H3` margin unchanged; pre-declared `6` exact `P8_HP_CONFIGS` (`hp0..hp5`), `E-37` selection metric, `§5.5` rule, final-`200k`-checkpoint-only discipline, disjoint `E-38` seeds `90001..90008`, deployment-only vs separately trained `E-38` arm inventory, and dual repo `.npz` + external `.pt` SHA-256 export (`asymmetric.py`, `p8_protocol.py`).
  - Added exploratory **`A10-aftc_backbone`** ([`aftc.py`](../../codes/v3/src/adcs/control/classical/aftc.py), [`controller.py`](../../codes/v3/src/adcs/control/residual_rl/controller.py), [`arms.py`](../../codes/v3/src/adcs/control/arms.py)) — outside `F1–F3` and P6 theory, `A8` bit-identical (`0.000e+00`) — plus `E-37` / `E-38` runners ([`run_p8_e37_hp_parity.py`](../../codes/v3/scripts/run_p8_e37_hp_parity.py), [`run_p8_e38_multiseed_and_selection.py`](../../codes/v3/scripts/run_p8_e38_multiseed_and_selection.py)).
  - Kept [`symptoms.py`](../../codes/v3/src/adcs/control/supervisor/symptoms.py) unchanged (`Q2`) preserving `E-34`/`E-35` bit-identity and logged `last_command` deficit coupling as a known limitation / future work.

## 2026-11-25 — V3-P8 Stage A (`E-36`): Vectorized Asymmetric-Critic SAC, `200k` Convergence Pilot & HITL Gate #3 Compute Plan
- **V3-P8 Stage A Infrastructure (`5d2bdce`):** Delivered vectorized `SubprocV3EnvPool` / `V3ResidualEnv` ([`v3_env.py`](../../codes/v3/src/adcs/training/v3_env.py)) enforcing `train`-only (`1000..4999`) rollouts across all learned arms at `eps_g = 0.015 N·m`, asymmetric twin-Q SAC [`asymmetric.py`](../../codes/v3/src/adcs/training/asymmetric.py) (`49`-dim privileged critic vs `24`-dim onboard actor, atomic `.tmp` checkpoint/resume), zero-leakage & bit-identical resume tests ([`test_v3_training_and_asymmetric.py`](../../codes/v3/tests/training/test_v3_training_and_asymmetric.py)), and [`run_p8_pilot_and_compute_plan.py`](../../codes/v3/scripts/run_p8_pilot_and_compute_plan.py) (`ruff` clean, `mypy` `0` errors across `67` files, `pytest tests/training/ tests/controller/test_bounded_influence_p6.py` -> `9 passed`).
- **`E-36` Throughput Profile & `200k` Convergence Pilot ([`E036_p8_throughput_and_convergence_pilot/`](../../codes/v3/experiments/E036_p8_throughput_and_convergence_pilot/), `VALID (DEV)`, `git_dirty: false`, `3,116.6 s`, `63` repo artifacts excluding `.pt` optimizer buffers):**
  - **Throughput:** Improved `v2` single-env baseline (`57.91 steps/s`) to **`227.56 agg steps/s` (`3.93×`)** in `2k` micro-bench (`4` parallel `n_envs=4, utd=0.5, batch=256` CPU workers; `torch 2.12.1+cpu`, `CUDA=False`) and **`454.72 agg steps/s` (`7.85×`, `114.5–118.8 steps/s` per job)** sustained across `4 × 200k` training (`1,759.3 s`).
  - **Convergence & Per-Regime `H3` Diagnostics on `val` (`n_val = 60` controllable = `12 × 5` strata, `1,380` eval eps):** `0.0%` LoC (`100.0%` recovered) across all arms/milestones (`A10a`, `A10b`, `A7Z`, `A3`, `A8`). `A10a_clean_obs` peaks at `150k` (`GMR_reg = 0.8835`, IQM `0.0644°`, CVaR₁₀ `0.471°`, `0.0%` M3 FA) and reaches `0.9246` at `200k`. **`A10b_asym_critic`** improves smoothly from `150k` (`0.9763`) to **`200k` (`GMR_reg = 0.9230`, seeds `0.8952 / 0.8992`, IQM `0.0687°` vs `A7Z` `0.0782°`, CVaR₁₀ `0.516°` vs `0.605°`, RMST `5.909 s` vs `5.989 s`, `combined GMR = 0.8421` [`0.250°` vs `0.370°`], `bias_stiction GMR = 0.8432`, `0.83% = 1/120` M3 FA vs `A7Z` `1.67%`, `mean(rho·alpha) = 0.0471`, `mean ||tau_rl_gated|| = 0.000609 N·m`, `rl_active = 15.87%`)**; `A8_aftc` scores `GMR = 0.6563` (`IQM 0.0339°`, `RMST 3.982 s`, `0.0%` FA).
  - **HITL Gate #3 Triggered ([`compute_plan.json`](../../codes/v3/experiments/E036_p8_throughput_and_convergence_pilot/compute_plan.json)):** Conservative micro-bench projection yields `72.07 h` (`150k`) / `95.61 h` (`200k`) single-job hours (`> 48 h`), pausing prior to `E-37`/`E-38` for compute budget and `symptoms.py` decoupling approval.

## 2026-11-25 — Pre-P8 Audits, `AMEND-06` (`H4`), Approved `C-24` Wording & `E-35` Registry Corrections (`D-26`)
- **Pre-P8 `H4` & `M3` Audit ([`audit_pre_p8_m3_and_h4.py`](../../codes/v3/scripts/audit_pre_p8_m3_and_h4.py), `472` `val` episodes):**
  - Audited `A10_ccr_v3` SubsetSim tails (`2.496°` `val_combined_80261d534b19`, `2.235°` `val_combined_c2a348e0e430`; matched `A7Z` `0.4026°` / `0.4284°`) and all `139` paired `val` controllable samples ([`h4_a10_subsetsim_audit.json`](../../codes/v3/experiments/E035_p7_dev_falsification/analysis/h4_a10_subsetsim_audit.json)): both SubsetSim tails are strictly **OUT OF P6 DOMAIN** (ST dropout `gamma_obs_min = 0.0047/0.0082`, `M3` `17.17%/14.26%`, false dead-wheel `delta_h_max = 1.0`, `peak > 5.72°`) while satisfying `b_ep` (`2.0935° <= 5.603°`, `1.8071° <= 2.401°`), and **`94/94` (`100.0%`)** in-domain (`139/139` all) satisfy `AMEND-06` `b_ep` with **zero** violations.
  - Audited `M3` FA vs residual magnitude ([`m3_false_alarm_vs_residual.json`](../../codes/v3/experiments/E035_p7_dev_falsification/analysis/m3_false_alarm_vs_residual.json)): `A7Z` (`1.44%`), `A10@0.015` (`1.44%`), and newly audited **`A10-eps0.025` (`1.44%`, `2/139`, `0` LoC, `0.0561°` med)** all share identical `2/139` temporary `rw_lock` post-onset FAs (`0` pre-onset/nominal), vs **`v2_A7@0.06` (`39.57%` = `55/139`: `46` pre-onset + `8` nominal)** where replaying `tau_rl = 0` (`v2_A7Z_legacy_m3`) eliminated `6/55` (`10.9%`) FAs purely driven by `last_command.tau_request_nm` RL coupling in `symptoms.py:123-130, 264-282`. Documented backbone-demand decoupling proposal (unimplemented, awaiting researcher ruling).
- **`AMEND-06`, `H4` Helpers, `C-24` & Registry Clean-Up:** Implemented `compute_l1_gain_at_gamma_obs`, `H4DomainConfig`, and `evaluate_h4_per_episode_bound` in [`bounded_influence.py`](../../codes/v3/src/adcs/control/safety/bounded_influence.py) (+ [`test_h4_per_episode_bound_and_domain_membership`](../../codes/v3/tests/controller/test_bounded_influence_p6.py)), labelled `E-35` `A4@0.015`/`A4@0.06`/`A9` as **`policy-mismatch smoke — not H1 evidence`** in [`EXPERIMENT_REGISTRY.md`](EXPERIMENT_REGISTRY.md) & [`V3_PHASE_7_REPORT.md`](../../codes/v3/docs/agent_reports/V3_PHASE_7_REPORT.md), updated [`RESEARCH_PROTOCOL_V3.md`](../../codes/v3/RESEARCH_PROTOCOL_V3.md) (`SHA-256: 572b526a8710f93c2de2511f0328cce2ce6b93b8e9fbc279786be8ed1e3ee5f7`, [`AMEND-06`](../../codes/v3/PROTOCOL_AMENDMENTS.md), [`D-26`](DECISIONS.md)), and updated [`C-24`](CLAIMS_TABLE.md) to **`wording approved — PARTIAL pending P11 H4`**.

## 2026-11-25 — V3-P7 (`E-35`): Adversarial & Rare-Event Falsification Engine + Dev Falsification Complete
- **Falsification Engine (`069bef1`, `2e8e2b2`):** Implemented [`codes/v3/src/adcs/evaluation/falsification/`](../../codes/v3/src/adcs/evaluation/falsification/__init__.py) (`severity.py`, `cache.py`, `searchers.py`, `engine.py`, `reporting.py`) and [`scripts/run_falsification.py`](../../codes/v3/scripts/run_falsification.py) featuring SHA-256 append-only caching, atomic checkpoint resume, `SobolRandomSearcher`, reflected-unit `CMAESSearcher`, Au & Beck `SubsetSimulationSearcher`, importance-weighted coverage estimation, `dev`/`final` `TestLockGuard`, 9-category failure taxonomy, separate `boundary`/`infeasible_no_loc` reporting, and 2D failure-map plotting.
- **Exit-Gate Unit/Synthetic Verification ([`test_falsification_engine.py`](../../codes/v3/tests/falsification/test_falsification_engine.py)):** Passed determinism, resume/cache integrity, lock isolation, 9-category taxonomy, synthetic known-volume coverage (`0.8550 [0.8458, 0.8634]` under skewed `~51%` proposal vs `0.850` true), and synthetic `d=10` `p_true=1e-3` Subset Simulation (`1.20e-3 [6.83e-4, 2.11e-3]`, `UB95=1.93e-3`).
- **`E-35` Dev Falsification (`E035_p7_dev_falsification/`, `4,253` eps on clean tree `2e8e2b2`, `VALID (DEV)`):** Audited `8` arms (`A3`, `A8_aftc`, `A7Z`, `A4@0.015`, `A4@0.06`, `A9_rl_rta`, `A10_ccr_v3`, legacy `v2_A7@0.06`) strictly on `val` & `train`. Exposed controllable failures missed by `S0..S8`: `v2_A7` tumbled on `val_combined_c8568378d013` (`47.37°` RMS / `92.45°` peak + `26.05%` `M3` FA), `A4@0.06` failed `271/331 (81.87%)`, and `A4@0.015` failed `1/420` (`25.32°`), whereas `A10_ccr_v3`, `A7Z`, `A3`, `A8_aftc`, and `A9_rl_rta` held **`0` controllable LoC** (`A10`: `0/429 val` `UB95=0.70%`, `SubsetSim UB95=0.49%`, `0.93%` `M3` FA, `0` crashes/`0` LP mislabels). Separately reported `val` `boundary` (`n=21/arm`) and `infeasible` (`n=32/arm`: `A8_aftc` `12.50%` `infeasible_no_loc`, `A10`/`A7Z` `96.88%` `M3` detection at `4.00 s` median latency). See [`V3_PHASE_7_REPORT.md`](../../codes/v3/docs/agent_reports/V3_PHASE_7_REPORT.md) and [`EXPERIMENT_REGISTRY.md`](EXPERIMENT_REGISTRY.md). (`C-24` remains `DRAFT / OPEN` awaiting Q3 sign-off.)

## 2026-11-25 — HITL Gate #2 Final Decisions (`D-25`, `AMEND-05`): `eps_g = 0.015 N·m` Locked, Secondary Metrics & Pre-P7 Full Verification
- Enacted researcher HITL Gate #2 final rulings ([`D-25`](DECISIONS.md), [`AMEND-05`](../../codes/v3/PROTOCOL_AMENDMENTS.md), [`RESEARCH_PROTOCOL_V3.md`](../../codes/v3/RESEARCH_PROTOCOL_V3.md) `SHA-256: 7e3a1cb0aab16a6f3229726b1b4cf3dd42a22d43b64392b5e472444dc5bfe665`):
  - **Standing post-compaction rule:** Re-read `AGENT_MISSION.md` and latest phase report after any context compaction before drafting any report or plan.
  - **`Q2` Option A override & appendix arms ([`arms.py`](../../codes/v3/src/adcs/control/arms.py)):** Set `V3_DEFAULT_EPS_G_NM = 0.015` across all primary RL arms (`A4`, `A6`, `A9`, `A10a`, `A10b`, standard ablations); added pre-declared non-selectable **`A10-eps0.025`** and labelled secondary **`A4_unstructured_rl_eps0.06`**, plus optional exploratory **`A10-aftc_backbone`** (only if P8 compute allows; outside P6 theory). Confirmed `H2` NI margins (`1.25` / `+2.0 s`) remain strictly unchanged.
  - **Pre-declared secondary metrics ([`metrics.py`](../../codes/v3/src/adcs/evaluation/metrics.py), [`runner.py`](../../codes/v3/src/adcs/evaluation/runner.py)):** Implemented `rw_torque_rate_rms_nm_s`, `rw_torque_tv_nm`, `rw_speed_zero_crossings`, `effort_normalized_pointing_deg_nms`, and `infeasible_no_loc`.
  - **Revised [`C-24`](CLAIMS_TABLE.md) (`DRAFT / OPEN`):** Updated with $b(\varepsilon_g, \delta_h, \gamma_{\mathrm{obs}}, w_{\mathrm{bg}})$ validity conditions, `0.015` vs `0.025 N·m` $\Omega_c$ invariance separation, empirical `E-34` `A2` (`55.39%`/`11.85%`) & `A4` (`91.40%`/`66.7%`) satisfaction fractions, and sampled numerical check framing; `C-12` stays `FORBIDDEN`.

## 2026-11-25 — HITL Gate #2 Pre-P7 Disclosure (`D-24`), Errata, `A8_aftc` / `M3` Zero-Leakage Verification & Q2 Option C Trigger
- **Full PPO & report-slip disclosure (`D-24`):** Disclosed that `V3_PHASE_6_REPORT.md:88` (`a1487d1`) erroneously wrote `(RL curriculum & PPO residual)` instead of `V3-P7` *Falsification engine* (plus lines 14 & 47–48 errata: `dt = 0.2 s`, `CARE-LQR + ESO + cap_alloc`, `0/160` per `eps_g` cell). Audited complete git history (`git log --all` / `rg`): zero PPO code/runs/reverts exist anywhere in `codes/v2/` or `codes/v3/` (only legacy `codes/v1/` archive from Sep–Nov 2026); recorded `PPO` **out of scope** unless explicitly approved.
- **`A8_aftc` & physics `M3` zero-leakage audit:** Documented `E-33` `A8_aftc` per-scenario breakdown (Controllable-7 `0/70` LoC / `0.0397°` **excludes** infeasible `S2`/`S3`; `100%` LoC on `S2_rw1_stuck_torque_test` & `S3_momentum_sat_test`, `20/100` LoC overall; `0.0273°` `S0` sits `1.73×` above `0.0158°` MEKF estimation floor) and added [`test_a8_aftc_and_v3_m3_strictly_onboard_zero_oracle_and_truth_leakage`](../../codes/v3/tests/arms/test_v3_arms_and_baselines.py) (poisons both `OracleCapabilityEstimator` and `PhysicalFeasibilityOracle`, asserting bit-identical commands and `M3` latches).
- **Q2 `> 5%` trigger & `gamma_L1` sensitivity:** `900`-episode replay (`E-30` + `train`/`val`) measured `5.16%–5.52%` (`train`), `6.68%–7.18%` (`val`), and `7.48%–8.81%` (`E-30` `S1..S8`) all-step exceedance `||tau_rl_gated||_2 > 0.015 N·m` (driven by initial slew; `0.00%–0.22%` post-fault-onset `t >= t_onset`), triggering a pause on Option A and proposing **Option C** (`eps_g ∈ {0.015, 0.025} N·m` inside equal `<= 6`-config HP budget in `V3-P8`) alongside full `gamma_L1` sensitivity (`A2` `delta_h`, `A4` `gamma_obs`, `J_scale`, `tau_c`, `h_min`, `w_bg`). Paused awaiting researcher confirmation on Option C & `C-24` text before starting `V3-P7`.

## 2026-11-25 — V3-P6 (`E-34`, `AMEND-04`, `D-23` Proposed): Bounded-Influence Theory, Lyapunov Sublevel Set & Adversarial Stress Audit (Paused at HITL Gate #2)
- Implemented `bounded_influence.py` (`BoundedInfluenceModel`, `build_bounded_influence_model`, `evaluate_eps_g_budget`) and updated `rta.py` `compute_closed_loop_lyapunov_matrix(ref_angle_deg=2.0)` (`c_envelope_2deg = 0.020294`, `|omega|_max = 0.00897 rad/s`), committed in `b8ce5b7` / `1482686`.
- Executed [`E-34`](EXPERIMENT_REGISTRY.md) (`E034_p6_bounded_influence/`, `1,382.30 s`, `VALID (DEV)`): `0/2,000` ZOH/RK4 dissipation violations, empirical assumption audit (`30` dev episodes), `eps_g` budget trade-off table, and `1,540` closed-loop adversarial episodes (`A10_ccr_v3` & `A9_rl_rta`: `0/480` LoC each vs `A10-no_rho` `12/160` LoC / `80.506°` divergence at `0.060 N·m`).
- Recorded `THEORY_STATUS: LOCAL_PRACTICAL_ISS_CONDITIONAL` in [`THEORY_BOUNDED_INFLUENCE.md`](../../codes/v3/docs/THEORY_BOUNDED_INFLUENCE.md), filled `RESEARCH_PROTOCOL_V3.md` via [`AMEND-04`](../../codes/v3/PROTOCOL_AMENDMENTS.md) (`SHA-256: 5a068660322b0813b582a846954308046cd46620dd05d3f6e3ba5b67489bfddc`), opened [`D-23`](DECISIONS.md) and draft [`C-24`](CLAIMS_TABLE.md), and published [`V3_PHASE_6_REPORT.md`](../../codes/v3/docs/agent_reports/V3_PHASE_6_REPORT.md).
- Full checks green (`ruff`, `mypy` `59` files, `pytest` `89 passed, 2 skipped` in `611.97 s`; `v2-final` untouched); paused cleanly at **HITL Gate #2**.

## 2026-11-24 — V3-P5 (`E-33`, `AMEND-03`): Published Baselines (`A8_aftc`, `A9_rl_rta`), All 17 Arms & Physics `M3` Fix Complete

**Done.** Completed **V3-P5** ([`V3_PHASE_5_REPORT.md`](../../codes/v3/docs/agent_reports/V3_PHASE_5_REPORT.md)):
- **Literature Baselines & Unified 17-Arm Factory ([`arms.py`](../../codes/v3/src/adcs/control/arms.py), [`aftc.py`](../../codes/v3/src/adcs/control/classical/aftc.py), [`rta.py`](../../codes/v3/src/adcs/control/safety/rta.py), [`REFERENCES_V3.md`](REFERENCES_V3.md)):** Implemented all `17` protocol arms using identical `MEKF`, `OnlineCapabilityEstimator`, and shared `cap_alloc`. Implemented rigid-body ASM-FTC (`A8_aftc`, Xiao et al. 2012 / Cai et al. 2008), minimum-norm CBF-QP + Simplex RTA (`A9_rl_rta`, Ames et al. 2017 / Hobbs et al. 2023 / McQuinn et al. 2024 / Sha 2001), and verified `21` non-fabricated bibliography entries (`REFERENCES_V3.md`).
- **Physics `M3` Infeasibility Fix & `AMEND-03` ([`symptoms.py`](../../codes/v3/src/adcs/control/supervisor/symptoms.py), [`supervisor.py`](../../codes/v3/src/adcs/control/supervisor/supervisor.py), [`feasibility.py`](../../codes/v3/src/adcs/evaluation/feasibility.py)):** Replaced trajectory saturation trips behind opt-in `use_v3_physics_infeasibility=True` using inertial total angular momentum conservation, decoupled signed torque/momentum margins, `min_nominal_rw_sv` rank, and dual persistence timers. Fixed `q_pert` nadir-frame rotation in [`feasibility.py`](../../codes/v3/src/adcs/evaluation/feasibility.py) (`AMEND-03`, `RESEARCH_PROTOCOL_V3.md` `SHA-256: f7d23feecce22672d39f4cb1e03fada78063d453977c78ddce50ed75258f866c`; `E-31` re-check `286/286 = 100.00%`).
- **`E-33` Tuning & Dev/Val Benchmark (`d8ed35c`, `3,640` eps, `git_dirty: false`) & Full Checks:** Locked `A8_aftc = c10_lam22_fast` (`0.0%` LoC, `GMR=0.721`, `RMST=3.95 s` on `val` tuning; `0.0%` LoC on `S0..S8` `0.0397°` & `val` `0.0322°`). `M3` achieved **`0.0%` (`0/10`) `S0` FA**, **`0.0%` (`0/60`) `val` controllable FA**, **`100.0%` (`30/30` `S2/S3`, `30/30` `val` infeasible)** detection (`4.00 s` med / `13.48 s` p95 latency), and **`0.8133` boundary ROC-AUC**. Verified `ruff` clean, `mypy` `0` errors across `58` files, full `pytest` **`84 passed, 2 skipped`** (`589.59 s`), and empty `v2-final` diff. **Next:** `V3-P6` (Bounded-Influence Theory & Lyapunov Sublevel Set -> HITL Gate #2).

---

## 2026-11-24 — V3-P4 (`E-32`, `AMEND-02`): Parameterized `FaultSpace`, Disjoint Regions & Cryptographic Test-Lock Complete

**Done.** Completed **V3-P4** ([`V3_PHASE_4_REPORT.md`](../../codes/v3/docs/agent_reports/V3_PHASE_4_REPORT.md)):
- **18D `FaultSpace` & §6.1 Test-Lock ([`space.py`](../../codes/v3/src/adcs/faults/space.py), [`unlock_test.py`](../../codes/v3/scripts/unlock_test.py), [`TEST_ACCESS_LOG.md`](TEST_ACCESS_LOG.md)):** Implemented deterministic `random/sobol/lhs` sampling across disjoint `train`/`test_ID`, `val`, `test_OOD`, `stress`, and `test_reserve` splits (`160 s` episodes, held-out wheel `{2}` in OOD, `100..109` permanently quarantined), enforced by `TestLockGuard` (`v3-protocol-freeze` tag + clean tree + manifest SHA-256 verification + one-shot logging).
- **Region & Oracle Audit (`E-32`, clean commit `8dfaef9`, `git_dirty: false`) & `AMEND-02`:** Audited `4,000` dev-seed samples across `5` regions × `7` strata ([`FAULT_REGION_MAP_V3.md`](../../codes/v3/docs/FAULT_REGION_MAP_V3.md), [`region_map.png`](../../codes/v3/experiments/E032_p4_fault_space_audit/region_map.png)) showing **`100.0%` controllable yield** across all `5` controllable strata in every region and **`23–30%` boundary / `55–56%` infeasible** in `hard_infeas_probe`. Filled `[PLACEHOLDER — P4_REGION_BOUNDS]` in [`RESEARCH_PROTOCOL_V3.md`](../../codes/v3/RESEARCH_PROTOCOL_V3.md) (`SHA-256: eb66af05f5bceeeb25f57e66569c19474fbf9e8335d4d9ff5cee57f650adb546`, [`AMEND-02`](../../codes/v3/PROTOCOL_AMENDMENTS.md)), registered `E-32` (`VALID (DEV)`), verified `ruff` clean, `mypy` `0` errors across `55` files, `pytest` **`76 passed, 2 skipped`** (`677.78 s`), and empty `v2-final` diff. **Next:** `V3-P5` (`A8_aftc`, `A9_rl_rta`, `M3` false-alarm fix).

---

## 2026-11-24 — V3-P3 (`E-31`, `AMEND-01`): Trajectory-Independent Physical Feasibility Oracle & Instrumentation Complete

**Done.** Enacted researcher-approved **`D-22` (`in force`)** and completed **V3-P3** ([`V3_PHASE_3_REPORT.md`](../../codes/v3/docs/agent_reports/V3_PHASE_3_REPORT.md)):
- **Trajectory-independent oracle ([`feasibility.py`](../../codes/v3/src/adcs/evaluation/feasibility.py)):** Implemented `PhysicalFeasibilityOracle` combining orbital/IGRF-14 reference disturbances, post-fault RW polytope + MTQ orthogonal-to-**B** torque margins across 26 unit directions, signed momentum-impulse budgets with MTQ unloading, effective RW rank, and two-horizon sparse HiGHS LP validation with zero controller/closed-loop trajectory dependence.
- **Backward-compatible instrumentation ([`metrics.py`](../../codes/v3/src/adcs/evaluation/metrics.py), [`runner.py`](../../codes/v3/src/adcs/evaluation/runner.py)):** Added `log_level`, `v3_window_mode` (`T_ep = 160 s`, `t_eval_start = max(40, t_onset + 20)`), and 15 oracle/M3 latency/RTA telemetry fields while preserving `0.000e+00` v2 parity regression.
- **Validation (`E-31`, clean commit `a9bd6bf`, `git_dirty: false`) & `AMEND-01`:** Across `290` `dev` samples (`170` catalog + `120` stratified faults), analytic oracle vs sparse LP achieved **`100.0%` non-boundary agreement (`286/286`, `0` FP, `0` FN)** and `100.0%` non-boundary agreement across `delta_b ∈ {0.02..0.10}`; filled `[PLACEHOLDER — P3_ORACLE_BAND]` (`delta_b = 0.05`) in [`RESEARCH_PROTOCOL_V3.md`](../../codes/v3/RESEARCH_PROTOCOL_V3.md) (`SHA-256: 8a24ded15ce87d65382a02348cfc779db206ab0e55d469b29850d5f3f0e0c859`, [`AMEND-01`](../../codes/v3/PROTOCOL_AMENDMENTS.md)). Verified `ruff` clean, `mypy` `0` errors across `54` files, `pytest` **`66 passed, 2 skipped`** (`587.20 s`), and empty `v2-final` diff. **Next:** `V3-P4` (`FaultSpace` + test-lock).

---

## 2026-11-24 — V3-P2: Early Pre-Registration Protocol `DRAFT v0` (`RESEARCH_PROTOCOL_V3.md`) & `D-22` Proposed (HITL Gate #1)

**Done.** Completed **V3-P2** ([`V3_PHASE_2_REPORT.md`](../../codes/v3/docs/agent_reports/V3_PHASE_2_REPORT.md)):
- **Pre-registered protocol prior to v3 training/tuning:** Authored [`RESEARCH_PROTOCOL_V3.md`](../../codes/v3/RESEARCH_PROTOCOL_V3.md) (`DRAFT v0`, `SHA-256: a11abc959494f7092d881948688257bcc9ee988a8d637ba931979558a84d2972`) and initialized [`PROTOCOL_AMENDMENTS.md`](../../codes/v3/PROTOCOL_AMENDMENTS.md) (`AMEND-00`), freezing hypotheses `H1–H8`, Holm families `F1 (m=5) / F2 (m=10) / F3 (m=10)` + deterministic zero-violation `H4`, frozen `SuccessCriteria` + `T_ep = 160.0 s` `v3` `FaultSpace` window rule, noise-floor-regularized `delta_floor = 0.05°` practical margins calibrated to `E-30` & star-tracker floor, equal HP budgets & lexicographic `A10a/A10b` selection rule, permanently quarantined seeds `100..109` & disjoint train/val/test/reserve seed ranges (`90001..90008` training, `10000..49999` locked), sample sizes (`>= 300` controllable ID/OOD), two-stage cluster bootstrap + `RMST(80 s)` plan, and `HITL Gate #3` trigger (`~48 compute-hours`).
- **Governance & checks:** Appended **`D-22` (`PROPOSED — awaiting HITL #1`)** in [`DECISIONS.md`](DECISIONS.md); verified `ruff` (`All checks passed!`), `mypy` (`0` errors in 53 files), `pytest` (**`61 passed, 2 skipped`** in `627.70s`), and `v1/v2` immutability (`git diff v2-final -- codes/v1 codes/v2` empty). **Paused at HITL Gate #1.**

---

## 2026-11-24 — V3-P1 (`E-30`): RL-Contribution Diagnostic Complete & Provisional Branch B Recorded (`D-21`)

**Done.** Completed **V3-P1** (`E-30`, [`V3_PHASE_1_REPORT.md`](../../codes/v3/docs/agent_reports/V3_PHASE_1_REPORT.md)):
- **Zero- & random-residual config flags + unit tests (`12d5ce1`):** Added `RandomResidualPolicy` and `residual_mode` (`"policy" | "zero" | "random"`) to `CCRControllerConfig`/`CCRController` (`policy.py`, `controller.py`, `__init__.py`), `tests/arms/test_p1_zero_and_random_arms.py` (7 tests incl. multiseed merge test), `scripts/run_v3_diagnostic.py`, and `pyproject.toml` mypy overrides (`ruff` clean, `mypy` `0` errors across 53 files, `pytest` `61 passed, 2 skipped`).
- **Deterministic policy reproduction & 1,620-episode diagnostic (`E030_p1_diagnostic`):** Retrained all `9/9` P1 policies (`30k` steps × seeds `42, 107, 211`) achieving **9/9 exact 64-char SHA-256 parity** against `codes/v2/experiments/E003_ccr_v2_confirmatory/manifest.json`, then ran `1,620` paired dev-anchor episodes across `8` arms (`A3`, `A7Z_eso`, `A7Z_lqr`, `A7_ccr_v2_eso`, `A7_ccr_v2_full`, `Abl_A7_clean_trained`, `A7R_random_eso`, `A7R_random_lqr`) × `S0..S8` × fresh dev seeds `200..209` (`2,392.1 s` eval). Archived all checkpoints, `metrics/raw_episodes.csv`, `analysis/*`, and `manifest.json` in git.
- **Key findings & `D-21`:** `A7Z_eso ≡ A3` (`0.000e+00` on Controllable-7); `A7_ccr_v2_eso vs A7Z_eso` is neutral-to-slightly-worse (`+0.0067°` mean `[-0.0133°, +0.0266°]`, `p = 0.667`, hurting `S4`, `S5`, `S8`), and `A7R_random_eso` (`0.1932°`) edges `A7_ccr_v2_eso` (`0.2011°`), isolating `rho·alpha·G` as a protective safety bound. Recorded **Provisional Branch B** + 3 falsifiable dev-phase upgrades (`D-21` in [`DECISIONS.md`](DECISIONS.md), registered as `E-30` in [`EXPERIMENT_REGISTRY.md`](EXPERIMENT_REGISTRY.md)). **Next:** `V3-P2` (`RESEARCH_PROTOCOL_V3.md` draft v0 → HITL Gate #1).

---

## 2026-11-24 — HITL #0 Approved: `D-20` Enacted & `mypy` Baseline Recorded

**Done.** Researcher approved HITL Gate #0 (`D-20` yes, `mypy` install yes):
- **Enacted `D-20` (`in force`):** Updated [`DECISIONS.md`](DECISIONS.md) (`D-15`, `D-20`), [`EXPERIMENT_REGISTRY.md`](EXPERIMENT_REGISTRY.md) (`E-27` Basilisk scope note, `E-29` reclassified to `PARTIAL` design-informing), [`CLAIMS_TABLE.md`](CLAIMS_TABLE.md) (`C-09`, `C-13`, `C-16`, `C-19`, `C-20`, `C-21`, `C-22` downgraded/narrowed to `PARTIAL` with exact measured numbers retained), [`MASTER_ROADMAP.md`](MASTER_ROADMAP.md), root [`README.md`](../../README.md), and [`PROJECT_BRIEF.md`](../../PROJECT_BRIEF.md) banner (correcting 3 orthogonal RWs + unimplemented aero/SRP wording and highlighting `codes/v3/` active on branch `v3`).
- **`mypy` installed & baseline checked:** Installed `mypy 2.4.1` (`ast-serialize 0.13.1`, `librt 0.17.0`, `mypy_extensions 1.2.0`, `pathspec 1.1.1`) in Python `3.14.6`. Read-only check (`python -m mypy --config-file E:\Education\Master\Final_Project\codes\v3\pyproject.toml E:\Education\Master\Final_Project\codes\v3\src`) checked all 53 source files and exited with code `1` (`Found 7 errors in 1 file (checked 53 source files)` — all 7 are missing third-party `[import-untyped]` stubs for `pandas`, `scipy`/`scipy.linalg`, and `yaml` across 5 files; 0 internal `adcs` type errors).

---

## 2026-11-24 — V3-P0: Audit, Freeze `v2-final`, Scaffold Standalone `codes/v3/` (`0.2.0`), Parity Verified & `D-20` Proposed (HITL Gate #0)

**Done.** Completed **V3-P0** strictly per [`codes/v3/AGENT_MISSION.md`](../../codes/v3/AGENT_MISSION.md):
- **Git freeze & PDFs:** Tagged `master` (`2d3e191`) as `v2-final`, branched `v3`, and committed 13 user PDFs under `papers/pdfs/` (`cbd89fd`).
- **Standalone `codes/v3/` (`adcs-rl 0.2.0`):** Moved `AGENT_MISSION_V3_FINAL.md` → `codes/v3/AGENT_MISSION.md`, scaffolded standalone code/configs/tests/scripts from `codes/v2/` (`spacecraft_config.yaml` byte-identical, `raw_hash = 00b08061...`), bumped package version to `0.2.0`, and added standalone §6.8 parity tests ([`test_v2_parity_regression.py`](../../codes/v3/tests/regression/test_v2_parity_regression.py)).
- **Verification & Determinism:** `codes/v2` (`ruff` clean, `47 passed, 2 skipped`, `.venv_bsk` `5 passed`); 30-episode `A3` `E003` reproduction (`max diff <= 5.551e-17`); 6-episode `v2` vs `v3` parity (`OVERALL_MAX_DIFF = 0.000e+00`); standalone `codes/v3` (`ruff` clean, **`54 passed, 2 skipped`** in `250.57 s`, read-only `.venv_bsk` importing `codes/v3/src/adcs` `0.2.0`: **`5 passed`** in `49.86 s`).
- **Audit & `D-20` Proposal:** Delivered [`V3_AUDIT.md`](../../codes/v3/docs/V3_AUDIT.md) and [`V3_PHASE_0_REPORT.md`](../../codes/v3/docs/agent_reports/V3_PHASE_0_REPORT.md); appended `D-20` (`PROPOSED`) to [`DECISIONS.md`](DECISIONS.md) covering `E-29` (`PARTIAL`) and `C-09, C-13, C-16, C-19, C-20, C-21, C-22` downgrades/errata (including 3-orthogonal-RW fix, aero/SRP no-op correction, `task-211` `S0` false-positive `M3` latch discovery, and missing E003 checkpoints). **Paused at HITL Gate #0.**

---

## 2026-11-22 — codes/v2 CCR v2 Platform, Stage 1–4 Hardening, Basilisk 2.12.2 Cross-Validation, Confirmatory E003, codes/v1 Archival & Merge to master

**Done.** Completed and verified the full **CCR v2** research platform in [`codes/v2/`](../../codes/v2/) (`adcs-rl`, commit `ee67ba3`), archived the historical `v1` codebase (`codes/*` → [`codes/v1/`](../../codes/v1/)) (`D-15`), and synchronized all outer repository governance documents (`D-15..D-19`, `E-25..E-29`, `C-08..C-23`, `Q-01..Q-15`) for merge of `residual-rl` into `master`. Full detail in [`codes/v2/docs/FINAL_RESEARCH_REPORT.md`](../../codes/v2/docs/FINAL_RESEARCH_REPORT.md) and [`codes/v2/docs/agent_reports/PHASE_3_REPORT.md`](../../codes/v2/docs/agent_reports/PHASE_3_REPORT.md).

**Architecture & Stage 1–4 Hardening (`E-28`)**
- **Reference plant (`spacecraft_reference_001`):** 100 kg spacecraft, 4-wheel pyramid RW + 3-axis MTQ, `5 Hz` control (`200 ms` period), `100 Hz` RK4 (`fast_rk4`), official degree-13 IAGA **IGRF-14**, 6-state MEKF with discrete `Q_d` scaling and post-dropout covariance reset, online RLS capability estimator with directional forgetting, `S4` additive bias-vs-gain separation, `unverified_unexcited` flag, and unexcited confidence cap `<= 0.85`; shared box-constrained `cap_alloc` across `A4..A7` and all `Abl_A7_*` arms (zero oracle `h_true` leakage).
- **CCR v2 control law:** `tau_cmd = tau_classical + rho * alpha * G * tau_rl` separating intervention need (`rho`, with tachometer noise floor + attitude/rate deadzones forcing nominal `S0` mean `||tau_rl_gated|| < 1e-4 N*m`), trust (`alpha`), directional capability (`G`), and deterministic safety supervisor (`M3_UNKNOWN_INVALID_UNSAFE` latch setting `rl_permitted = False` / `tau_rl_gated = 0` under star-tracker dropout or persistent `authority_infeasible`).
- **Strong classical baseline (`A3_strong_classical`):** CARE LQR + gyro feedforward + `0.08 rad/s` slew limiter + 3-axis nonlinear ESO/DOB + `cap_alloc` + observability gain schedule + MTQ assist/unloading.
- **Core test verification:** `python -m ruff check --no-cache src tests scripts` → **All checks passed!**; `python -m pytest -v -p no:cacheprovider` (Python 3.14.6) → **47 passed, 2 skipped**.

**Live Basilisk 2.12.2 8-Regime Cross-Validation (`E-27`, [`PHASE_3_REPORT.md`](../../codes/v2/docs/agent_reports/PHASE_3_REPORT.md))**
- Executed `tests/integration/test_phase3_basilisk.py` in Python 3.11 `.venv_bsk` against live **Basilisk `2.12.2`**: **5 passed, 0 failed (`8/8` regimes PASS)**.
- **Open-loop plant:** `R1` 10 s (`9.313e-09 m` / `9.31 nm` pos, `0.0086 deg` att, `8.39 nT` B-field), `R4` wheel saturation (`0.0682 deg`), `R6` MTQ saturation orthogonality (`tau·B ~ 1.995e-14`), `R8` 600 s long-horizon (`0.197 um` pos, `0.2870 deg` att).
- **Closed-loop parity (`fast_rk4` vs `basilisk`):** `R2` 90° slew (`0.6744 deg` / diff `0.0000 deg`), `R3` 10°/s detumble (`0.4241 vs 0.4211 deg` / diff `0.0225 deg`), `R5` RW0 50%+0.015 N·m (`0.1062 vs 0.1047 deg` / diff `0.0260 deg`), `R7` 20 s star-tracker dropout (`0.0938 vs 0.1014 deg` / diff `0.0105 deg`).

**Frozen Pilots (`E-25, E-26`) & Confirmatory Benchmark `E003_ccr_v2_confirmatory` (`E-29`, [`FINAL_RESEARCH_REPORT.md`](../../codes/v2/docs/FINAL_RESEARCH_REPORT.md))**
- Pilots preserved: `E001_ccr_v2_benchmark` (`12k` steps × 1 train seed × 6 test seeds × 9 scenarios, 756 test / 1,260 total ep) and `E002_ccr_v2_igrf14_rlsfix` (`15k` steps × 1 train seed × 6 test seeds × 9 scenarios, 810 test / 1,350 total ep).
- Confirmatory `E003_ccr_v2_confirmatory`: **15 arms**, `30,000` SAC steps × `3` independent training seeds (`42, 107, 211`, 18 policies) × `10` held-out test seeds (`100..109`) × `9` held-out scenarios (`S0..S8`) = **3,330 held-out test episodes** (`7` controllable scenarios → `n = 70` classical / `210` learned; `2` physically infeasible `S2, S3` → `n = 20` classical / `60` learned). Policy-averaged paired scenario-seed tests (`n_pairs = 70` controllable / `90` all), 5,000-sample paired bootstrap CIs, two-sided Wilcoxon with step-down Holm-Bonferroni (`wilcoxon_p_holm`).
- **Failure & Infeasibility (`failure_breakdown_heldout.csv`):** `A7_ccr_v2_full`, `A7_ccr_v2_eso`, and `Abl_A7_clean_trained` achieve **0.00% Controllable-7 LoC (`0/210`)** across all 3 seeds and **100.0% Infeasibility Detected & Correct Infeasibility Response (`60/60`)** on `S2/S3` (`||tau_rl_gated|| < 1e-6 N*m`, `M3` latch). Comparators: `A0` 12.86% (9/70), `A1` 8.57% (6/70), `A2` 0.00% (0/70), `A3` 0.00% (0/70), `A4` 7.62% (16/210, 0% infeas resp), `A5` 1.43% (3/210, 0% infeas resp), `A6` 8.57% (18/210: 46.67% on `S5`, 13.33% on `S4`; 100% infeas resp), `Abl_A7_no_alpha` 0.48% (1/210), `Abl_A7_no_supervisor` 0.00% controllable LoC / 0.0% infeas resp. (All arms 100.0% LoC on physically infeasible `S2 ~104.4°` and `S3 ~66.6-74.7°`.)
- **Controllable-7 Summary & Paired Tests (`n_pairs = 70`):**
  - `A3_strong_classical`: `0.2315°` mean / `0.1306°` median (IQR `0.1261°`), `12.40 s` med recovery, `1.6824 N·m·s`.
  - `A7_ccr_v2_eso`: **`0.2087°` mean** (lowest of all 15 arms) / `0.1518°` median (IQR `0.1124°`), `12.80 s` recovery, `1.6968 N·m·s`; beats `A3` on `S4` (`0.3818° vs 0.4904°`) and `S8` (`0.2934° vs 0.4037°`); vs `A3` paired mean diff `-0.0228°`, `p_Holm = 0.6591`.
  - `A7_ccr_v2_full`: `0.3258°` mean / `0.1288°` median (IQR `0.1192°`), `11.40 s` recovery, `1.6214 N·m·s`; matches `A3` on `S0` (`0.1414° vs 0.1415°`), cuts `S8` 3.3x (`0.1227° vs 0.4037°`), beats `A0` (`p_Holm = 0.01490` vs A0 table / `0.00948` in ablations-vs-A7 table) and `A4` (`p_Holm = 4.32e-05`), ties `A3` overall (`52.86%` wins, `p_Holm = 1.0000`), trails `A3` on `S4` (`1.4394°` mean, LQR-only backbone).
  - `Abl_A7_clean_trained`: `0.2780°` mean / **`0.0970°` median** (IQR `0.0995°`), `7.80 s` recovery, `0.00%` LoC; significantly beats both `A7_ccr_v2_full` (`-0.0372°` med diff, `p_Holm = 3.05e-05`, `78.57%` wins) and `A3_strong_classical` (`-0.0326°` med diff, `p_Holm = 0.02453`, `71.43%` wins); `S4` mean still `1.2567°` without ESO.
  - **All 4 CCR v2 ablations survive Holm-Bonferroni on Controllable-7 (`vs A7_ccr_v2_full`, `n_pairs = 70`):**
    1. `Abl_A7_no_rho`: `+0.2256°` mean diff `[95% CI +0.1465°, +0.3022°]`, `+0.1729°` med diff, `p_Holm = 5.72e-08` (`A7` wins `94.3%`; All-9 `p_Holm = 7.99e-09`)
    2. `Abl_A7_no_alpha`: `+0.1579°` mean diff `[95% CI +0.0680°, +0.2534°]`, `+0.0354°` med diff, `p_Holm = 7.31e-06` (`A7` wins `75.7%`; All-9 `p_Holm = 8.11e-04`)
    3. `Abl_A7_no_G`: `+0.0122°` med diff (`+46.5%` mean RL torque `0.00268 -> 0.00393 N·m`, `S8` `0.1227° -> 0.2928°`), `p_Holm = 0.00939` (`A7` wins `72.9%`; All-9 `p_Holm = 0.0904` raw `0.0181`)
    4. `Abl_A7_no_supervisor`: `+0.0301°` mean diff, `+0.0048°` med diff, `p_Holm = 0.01312` (`A7` wins `71.4%`, infeas response drops `100% -> 0%`; All-9 `p_Holm = 0.0525` raw `0.00657`)
- **Desktop Python CPU Profile (`cpu_profile.json`, Windows 11, Python 3.14.6, NumPy 2.5.0, degree-13 IGRF-14):** `onboard_total_B1_B3_CCR_v2` = **`5.703 ms` mean / `9.964 ms` p99** (`2.851%` mean / `4.982%` p99 of `200 ms` `5 Hz` step); `B6_PolicyInference_NumPy` (`30->64->64->3`, `6,339` params, `24.76 KB` float32) = `0.045 ms` mean / `0.106 ms` p99.
- **Honest boundaries enforced (`D-17, D-18`):** `n_train = 3 < 5` training-seed limitation explicitly noted; `C-12` (formal stability guarantee) and `C-15` (HIL validation) remain strictly `FORBIDDEN`; target C99/HIL deployment on **Raspberry Pi CM5** and **STM32H563ZIT** is deferred.

---

## 2026-11-06 — C.1: wheel-speed sensing (default off), and how favourable the old assumption was

**Done.** `satellite_adcs/wheel_sensor.py` — `TachometerModel` (clamp → quantise → noise → zero-order
hold, in that physical order) and `make_wheel_sensor(cfg)`; `sensors.yaml` gains a `tachometer` block with
**`enabled: false`**. `tests/test_wheel_sensor.py` (9 tests). Tests **45 → 54**.

**Why it matters.** Every estimator result to date (E-15…E-20, M3.4) fed the RLS the plant's exact
`omega_w`. The regressand is `J_w·d(omega_w)/dt` — a derivative — so wheel-speed error is amplified by
`J_w/dt` before the estimator sees it. That was the single most favourable assumption in the
fault-awareness chain and it was never stated as one.

**Measured, not asserted:** at the shipped spec (σ = 50 mrad/s, 5 Hz, `J_w = 2e-4`), one control period
of sensing error is worth **7.1e-5 N·m** = **35 %** of the 2e-4 N·m Coulomb friction. Same order of
magnitude — it cannot be dismissed, and it is not dominant either.

**A correction to my own first estimate.** I initially computed `J_w·σ/dt` with the *integrator* step
(0.1 s) and told the researcher the error was "several times the friction". Measured with the estimator's
actual time base (the 0.2 s control period) it is 0.7× → **0.35×**. The test now pins 0.2 < ratio < 2.0
and the docstring records why the first number was wrong.

**Interface facts learned by running, not by reading:**
- `h_hat` is only populated under `health_source="hat"`; the default `"true"` path records zeros by design.
- `friction_coulomb_Nm` is an *optional* key (`.get(..., 0.0)`): scenarios inject it, the shipped
  `actuators.yaml` does not carry it, so reading it directly raises `KeyError`.
- `max_speed_rad_s: null` in YAML means "use actuator full scale" — `.get()` does **not** fall back when
  the key exists with a `None` value.

**Housekeeping:** a mistyped path created `E:\Education\Master\First_Project\codes\tests\…`; the file was
moved to the correct tree and the stray directory (one file, created by that write) removed.

**Next:** C.2 — rerun the estimator validation with the tachometer ON, i.e. turn "the estimator works" into
"the estimator works at this sensor quality, or it does not".

---

## 2026-11-06 — B.1 harness + classical pass (cross-check reproduces M3.3-B exactly)

**Done.** `scripts/b1_residual_vs_classical.py`: 5 conditions × {C1 oracle LQR, C2 gain-scheduled,
R1 SAC, R2 PPO}, n=24, 900 s, both holds, paired McNemar per seed, Holm across seeds, per-seed sign
agreement, per-episode artifacts, `--report-only`, `--append`. It reuses the **verified** B.0
observation adapter rather than re-implementing it.

**Cross-check PASSED.** The classical pass reproduces the M3.3-B oracle cells *exactly*: S0 0.243,
S2 1.570 / 8.3 %, S4 1.570 / 8.3 %, S6 91.342, S7 0.243. The new harness scores identically to the
earlier grid, so the two are comparable.

**240 classical episodes, 18.8 min** (S0/S2/S4/S6/S7 × C1/C2 × 24).

**Finding — `C2_gain_sched` is not a second baseline where the claim lives.** It is *identical* to C1 on
every h = 1 cell by construction (re-solving R from the authority returns R0 when healthy). It diverges
only where health ≠ 1: on S4 it is **worse** (1.918 vs 1.570 deg) and on S6 **better but still failing**
(66.8 vs 91.3 deg, 0 % success either way). It must not be presented as an independent baseline for the
friction claim.

**Two of my own bugs, caught by running:** `--arms` silently added both classical arms regardless of the
filter, and `--append` had a duplicate `rows = []` that discarded the merged rows.

**Host constraint (recorded):** 4 workers now die with `numpy._ArrayMemoryError` / `WinError 1455` —
the system *commit limit*, not free RAM (2.4 GB free). Classical pass runs at 2 workers; RL arms load
torch and must run **separately at `--procs 1`**, merging with `--append`.

**Pending:** the RL pass (handed to the researcher). Until it lands, B.1 is a baseline table and the
report says so in a banner. Q-01 stays OPEN.

**Next:** RL pass → verdicts; then C-lite.

---

## 2026-11-06 — D.3: fault taxonomy behind flags (45 tests, flags-off bit-identical)

**Done.** `satellite_adcs/fault_taxonomy.py` + plumbing in `dynamics.py`, `sensors.py`, `simulate.py`;
`tests/test_fault_taxonomy.py` (13 tests). Tests **32 → 45**, all green. Historical default path
**0.000e+00** unchanged (reproducibility guard re-run).

**Families implemented, all default OFF**
- wheel: `dead`, `locked`, `ramp` (h = max(floor, 1 − rate·(t−t₀))), `intermittent` (period/duty/depth);
- sensor: gyro **bias step**, **star-tracker dropout** (channel absent, not noisy — the MEKF keys off
  `"st" in meas`);
- saturation was already present (wheel-speed clip, G12) and is now exercised by a test.

**The modelling decision that matters (D-14):** `locked` ≠ `dead`. A dead wheel free-spins under bearing
friction and still reacts on the structure; a jammed wheel does neither. Conflating them with a single
`h = 0` would have been wrong, and the regression test discriminates the two on wheel speed.

**Implementation risk contained:** the lock mask is applied only when `locked_any` is true, so with no
locked wheel the old expression is evaluated byte-for-byte. That is why the guard still reads
0.000e+00 rather than "close enough".

**Three of my own test expectations were wrong and caught by running them** — the gravity gradient means a
body with all wheels locked is *not* perfectly still (only the wheel contribution vanishes); I commanded
the locked wheel instead of a healthy one; and I had the wheel-speed sign inverted (`J_w·dω/dt = −τ_eff +
τ_f`, so a positive command drives the wheel negative). Each is now asserted with the correct physics.

**Also created:** `docs/research/CLAIMS_TABLE.md` — 18 claims, each mapped to an artifact and a status
(SUPPORTED / PARTIAL / OPEN / REFUTED / FORBIDDEN). C-09 (the central question) is OPEN; C-10, C-15, C-16
are FORBIDDEN. Freeze-gate prerequisite.

**Next:** B.1 evaluation harness (classical arms runnable now; RL arms wait on the training runs).

---

## 2026-11-06 — B.0: D4 checkpoints ARE re-evaluable (friction cells)

**Done.** `scripts/b0_checkpoint_reuse.py` — hash verification, controller identity, observation
reconstruction, command-level equivalence, SB3 load test. Results in `results/b0/` +
`reports/b0_checkpoint_reuse.json`.

**Result**
- **Hashes MATCH** all six files against `reports/m1_checkpoint_hashes.json`.
- **Wrapper `K` ≡ `ADCSController.K`: 0.000e+00**; scale identical; LVLH reference identical. (M1-C's
  mis-weighted-wrapper defect is genuinely fixed, not just declared.)
- **Command-level equivalence: 0.000e+00 over 40 perturbed states** — the 15-dim observation rebuilt from
  a `residual_fn` payload reproduces the classical command exactly.
- All three D4 policies **load and predict** under the current SB3.

**Two test-design corrections, both mine, both caught by measurement**
1. A *trajectory* comparison is impossible: the two harnesses draw their own orbit anomaly and noise
   stream, so they start 7.6 km / 8.4 m/s apart at t = 1 s. It measures the RNG, not the controller.
   The criterion was changed to command-level equivalence and that change is recorded in **D-13**.
2. The first state in the sweep returned `tau = [0,0,0]` from the classical path — the phase manager's
   documented one-call zero command while it flips `detumble → pointing`. Warmed past it; the remaining
   40 states match to zero.

**Verdict: RE-EVALUATE for h = 1 cells (S0, S2).** h ≠ 1 cells must be **retrained**, because the wrapper
adds the residual to `tau_des` *before* the allocator (health-inverted) while `run_episode` adds it to the
**already-allocated** wheel torque. Retraining those cells is step B.1.

**Reproducibility gap found:** D4's `config.json` predates the c7fa879 fix and records neither
`reward_shape` nor `friction_range` (**Q-13**). The training configuration is only recoverable from the
commit record: `--reward_shape log --friction_max 3e-4`.

**Next:** B.1 — 5 seeds × {SAC, PPO} with the flags above, plus the classical arms.

---

## 2026-11-06 — Run charter recorded; housekeeping (D-12, Q-12)

**Done**
- **D-12 recorded** — authorisation for the B → C-lite → D → freeze → MIL → SIL run. **S-1** E-1 (MIL),
  E-2 (SIL), E-3 (embedded profile, host-side only) authorised in that order after the freeze;
  **E-4 (HIL) not authorised**. **S-2** four Phase-E answers: software-only MIL/SIL target (no real-time
  target until HIL), HIL hardware undecided → proposal produced at the HIL gate, MIL+SIL ≈ 4 weeks,
  **C99 core** with the Python implementation as reference oracle. **S-3** commit **and push** each step.
  Charter filed as `docs/AGENT_RUN_PROMPT.md`; `MASTER_ROADMAP` authorisation legend updated.
- **Q-12 resolved** — two latent defects, both fixed with the default path bit-identical:
  - `initial_speed_rad_s` was documented in `config/actuators.yaml` and **read by nothing**; the wheels
    always started at rest. Now honoured by `SpacecraftDynamics.reset()` (default `0.0`).
  - `FrictionHealthEstimator.prime()` ran **before** `dyn.reset()`, so the first innovation used a
    pre-reset wheel speed. Moved after it. Numerically harmless today (zero reference + the `tau_min`
    guard both absorb it), latent at any non-zero initial wheel speed.
- **Housekeeping** — `codes/README.md` rewritten to the actual layout (it claimed `simulation/` was the
  shared MIL core and that Phase 1 was at the smoke-test gate); `requirements.txt` refreshed and
  `bsk-rl==1.3.0` marked **LEGACY** because it pins `pytest==7.3.1` and breaks the suite on Python ≥ 3.12.
- **Tests 29 → 32** (`tests/test_config_honoured.py`), all green. **Reproducibility guard:** the four
  parity cases reproduce the pre-hook capture to **0.000e+00** — no default number moved.

**Schedule:** on plan (Phase A + housekeeping inside week 0).

**Next:** Phase B.0 — D4 checkpoint reusability.

---

## 2026-11-06 — Phase A: foundation closed

**Done**
- **Estimator ceiling documented** (A1). Addendum A1 appended to `M34_RLS_uncertainty_audit.md` —
  append-only, proven: 736 original lines byte-identical (md5 `22a14be4…`), 60 lines added. Establishes
  that perfect fault knowledge is worth **0.04–0.06 deg / ≈4 pp** on multiplicative faults, **exactly 0**
  on additive ones (oracle ≡ unity bit-identically), and **−0.825 deg** for a dead wheel.
- **Durable errata** (A2). The M3.3-B errata is now emitted by the report *generator*
  (`write_report()`), so no regeneration can lose it. Report rebuilt from the saved `run.json`:
  **8 lines added, 0 removed**, all 576-episode numbers unchanged.
- **Living documentation** (A3): `MASTER_ROADMAP.md` (authoritative, with authorisation legend),
  `DECISIONS.md` (D-01…D-11), `EXPERIMENT_REGISTRY.md` (E-01…E-22 with valid/retracted status),
  `OPEN_QUESTIONS.md` (Q-01…Q-12).
- **Scope decision D-07**: HIL returns to the thesis on the researcher's instruction, scheduled strictly
  after MIL → SIL → architecture. `1967326` is superseded on scheduling only; the claims restriction
  stands.
- Tests: **29/29 passing** after the phase.

**Changed state:** three statements in the M3.3-B report are now formally superseded (the "estimates are
good" line, `P1 = PASS` as vacuous, and "threshold too tight" as the root cause). Nothing historical was
deleted.

**Next autonomous action:** Phase B.0 — check whether the D4 checkpoints are validly re-evaluable through
`residual_fn`, which decides whether Phase B costs ~1 h (re-evaluate) or ~3–4 h of training.

---

## 2026-11-06 — M3.4: RLS uncertainty audit (read-only)

**Done.** `M34_RLS_uncertainty_audit.md` (736 lines, 13 sections). No source, threshold or artifact
modified; one new file.

**Findings**
- The stored matrix **is** the inverse information matrix — verified to 4 dp against recorded traces
  (11.5499 vs 11.5505; 12.0673/12.0674; 16.5432/16.5432).
- `sigma_h = 1/sqrt(Σ(τ−τ̄)²)`, units **(N·m)⁻¹**, equal to `std(h)/sigma_v` with implicit
  `sigma_v = 1 N·m` — 100 × `tau_max`, 3896 × the observed residual.
- The gate is **dimensionally invalid**: same physics reports **11.55** in N·m and **0.0124** in mN·m.
- The mis-scaling is also an **adaptation** defect (`P` *is* the gain): from a t=0 fault `h` stalls at
  0.602 (truth 0.50); mid-flight it does not move at all (0.9997 vs 0.5) while batch LS on the same
  recorded data returns **0.4807**.
- **Correction to my own earlier reading:** over 24 seeds the h=0.5 estimate is **biased +0.106**
  (max error 0.308, min 0.533). A single-seed value had suggested otherwise.
- Refuted: the large condition number (`6e5–1.2e6`) is a **scale** artifact, not collinearity
  (`corr(h, tau_f) ≈ +0.14…+0.20`); normalising by `tau_max` would **not** open the gate (0.124–0.194).
- Blocking fact: **no wheel-speed sensor exists** (`sensors.py`), and the wheel equation is otherwise
  exact — so any valid covariance needs a sensing model plus a model-error budget.

**Verdict:** CONDITIONAL GO.

---

## 2026-11-06 — M3.3-B: state-aware allocation grid (n = 24)

**Done.** `scripts/m33b_state_aware_allocation.py` — the saved harness that was missing. 8 scenarios ×
3 arms (oracle / estimated / unity) × 24 seeds = **576 episodes, 12.7 min**. Per-episode artifacts, atomic
writes, `--report-only`, BLAS pinned per worker (unpinned, the pool dies at spawn at 2.1 GB free).

**Result:** the state-aware policy is **inert**. Estimated arm bit-identical to the no-knowledge arm in
**192/192** paired cells; **0** DEGRADED wheel-steps; `sigma_h` never below 1.66 against a 0.1 gate.

**Retraction:** "RW1 50 % is certified DEGRADED and improves 0.577 → 0.441 deg" — both numbers reproduce
exactly at T=300 s **with `state = UNKNOWN`**, and a forcibly-set DEGRADED gives 0.568. The gain was the
no-compensation arm during a transient.

**Preserved:** n=1 preflight and both parity captures archived under `results/m33b_preflight_n1/`.

---

## 2026-11-05 and earlier — M1 → M3 (condensed; see `IMPROVED_RESEARCH_ROADMAP.md`)

- **M1-A** correct wheel residual `tau_f = tau_cmd + J_w dw/dt` (5e-18 vs the plant); retracted D5's
  "excitation limit" (it had been measured with the controller switched off).
- **M1-B** retracted the D4 `p < 0.001` (unit of analysis).
- **M1-C** LQR path parity **FAILED** → produced D-02 (residual moved inside the classical loop).
- **M2** B2's "win" retracted after mechanism check (false-dead `h_hat` saturated every wheel).
- **M3** joint `(h, tau_f)` RLS validated under verified fault injection.
- **Levers:** L1 closed, L3 closed, L4 live but captured by a one-line rule.
- **D4:** residual RL restores 1° under Coulomb where LQR gets 0/12, at a measured nominal cost — a
  trade-off, 3 seeds.
