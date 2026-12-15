# V4 Phase 2 Report — Target 1 (`NUCLEO-H563ZI`) Bring-Up & Golden Replay (`E-45`)

- **Phase:** `V4-P2` (Branch `v4`)
- **Experiment ID:** `E-45` (`VALID (DEV, ENGINEERING)`)
- **Target Hardware:** `NUCLEO-H563ZI` (`STM32H563ZIT6`, Rev Z, Arm Cortex-M33 @ `250 MHz`, single-precision hardware FPU `fpv5-sp-d16`, `2 MB` Flash, `640 KB` SRAM, `TZEN = 0xC3` TrustZone disabled)
- **Host Link:** `STLINK-V3EC` Virtual COM Port (`COM18 @ 921600`, `USART3` `PD8/PD9`, COBS + CRC-16/CCITT `ICD_V4`)
- **Seed Scope:** `val` golden seeds `8760..8809` (`50` `E-43` C4 cases) + fresh `V4-P2` dev seeds `70200..70209` (`20` open-loop + `10` closed-loop `Mode L` smoke). Zero `test_ID`/`test_OOD`/`stress`/`test_reserve` (`10000..49999`) or quarantined `100..109` seeds were touched. Zero edits to `codes/v1/`, `codes/v2/`, or `codes/v3/`.

---

## 1. Executive Summary

`V4-P2` brought up the frozen CCR v3 controller (`seed_90001` weights, pure `float32`) bare-metal on `NUCLEO-H563ZI` using CMake + Ninja + `arm-none-eabi-gcc 12.3.1` against pinned `STM32CubeH5 v1.7.0`. All pre-declared **`E-45`**, **`P-H1`**, **`P-H2`**, **`P-H3`**, and ELF binary gates passed:

- **Hard ELF Gates (`elf_gates_report.json`):** `ccr_v4_t1.bin = 75,632 B == __flash_image_end__ (75,632 B)`, `0` soft-double (`__aeabi_d*`) symbols under `-Werror -Wdouble-promotion -Wfloat-conversion`, and `0` dynamic heap allocation symbols.
- **Open-Loop Golden Parity (`70` episodes, `56,000` steps vs Host `C99 f32` `ccr_v4_sil_server`):** `70/70` (`100%`) passed `PIL_TOLERANCES.md` (`max |Δrw| = 4.673e-06 N·m`, `max |Δmtq| = 3.747e-04 A·m²`, `max |Δτ_rl| = 3.312e-08 N·m`, `max |Δτ_body| = 5.749e-06 N·m`, `0` mode mismatches, `0` outlier steps).
- **Measured Target `DWT->CYCCNT` Step Timing (`56,000` steps @ `250 MHz`):** median `96,298.0` cycles (`385.192 µs`), p99 `96,678.0` cycles (`386.712 µs`), maximum `96,959` cycles (`387.836 µs` = `0.1939%` of the `200 ms` control period; **`515.68×` margin**; **`P-H2` PASS** [`<= 10,000,000` cycles / `20%`]). These values are **measured target cycle maxima** over `56,000` hardware executions, not formal static WCET bounds.
- **Static Stack High-Water Mark (`0xA5A5A5A5` watermark):** `2,840 B` peak out of `16,384 B` reserved (`17.33%`; **`P-H3` PASS** [`<= 50%`]).
- **Closed-Loop `Mode L` Smoke (`10` episodes, `70200..70204` × `{A10_ccr_v3, A7Z_zero_residual}`):** median `|ΔRMS| = 6.100e-06°`, max `1.576e-05°`, `10/10` LoC agreement (`0` flips), identical `M3` trigger step (`254` on `seed 70203` `combined`), **`P-H1` PASS** (`<= 0.002°` median, `<= 0.01°` max).

---

## 2. Toolchain, Pinned Firmware Dependencies & Clock Configuration

### 2.1 Pinned Dependencies (`PINNED_CUBEH5_MANIFEST.json`)

Fetched via [`codes/v4/targets/stm32h563/fetch_cubeh5.py`](../targets/stm32h563/fetch_cubeh5.py) from official STMicroelectronics repositories:

| Package | Tag | Exact Commit SHA-1 |
|---|---|---|
| `cmsis_core` | `v5.9.0_20250520` | `b7487de1303e2eb77c402432e368691e9dcfb5f0` |
| `cmsis-device-h5` | `v1.7.0` | `884b8dc78e41cbfca008363342b17f4a9e8641f7` |
| `stm32h5xx-hal-driver` | `v1.7.0` | `4b27033297df34437bfef6b3451d9b102d4ed9e5` |

Build toolchain: CMake + Ninja + `arm-none-eabi-gcc 12.3.1` (`-mcpu=cortex-m33 -mfpu=fpv5-sp-d16 -mfloat-abi=hard -O2 -DNDEBUG -fsingle-precision-constant -Werror -Wdouble-promotion -Wfloat-conversion`, `-Wl,--specs=nano.specs --specs=nosys.specs`). Flasher: `STM32_Programmer_CLI.exe v2.23.0`.

### 2.2 Clock Tree Verification (`UM3115` / `MB1404`)

Per STMicroelectronics User Manual **UM3115** (*STM32H5 Nucleo-144 board MB1404*, Section 6.5 — `https://www.st.com/resource/en/user_manual/um3115-stm32h5-nucleo144-board-mb1404-stmicroelectronics.pdf`), the default solder-bridge configuration (`SB49 ON`, `SB48/SB50 OFF`, `SB3/SB4 OFF`) feeds an `8 MHz` clock from `STLINK-V3EC MCO` into `PF0/PH0-OSC_IN`:

- `SystemClock_Config()` ([`Core/Src/main.c`](../targets/stm32h563/Core/Src/main.c)) selects `PWR_REGULATOR_VOLTAGE_SCALE0`, configures `HSE` in `RCC_HSE_BYPASS` mode (`8 MHz`), and drives `PLL1` (`M = 2`, `N = 125`, `P = 2` -> `8 / 2 × 125 / 2 = 250 MHz`) with `FLASH_LATENCY_5` and `ICACHE` enabled (with automatic `HSI 64 MHz` fallback if external MCO is absent).
- Live `HELLO_RSP` telemetry confirmed `clock_hz = 250,000,000`.
- Peripherals: `TIM2` (`PSC = 249` -> `1 MHz` 32-bit uptime counter + high-word rollover IRQ), `TIM6` (`PSC = 24999`, `ARR = 1999` -> `5 Hz` `200 ms` tick), `IWDG` (`LSI 32 kHz / 32`, `Reload = 1000` -> `~1.0 s` watchdog), `USART3` (`PD8/PD9 @ 921600 8N1`).

---

## 3. Pure `float32` Compliance, Build Artifacts & Hardware Bring-Up Fixes

### 3.1 Pure `float32` Controller Refactoring (`codes/v4/icd/`)

1. Eliminated all `double` fields (`time_s`, `dt_s`, `t0_s`, `st_age_s`, and `v4` helpers) in [`ccr_controller_v4.h`](../icd/ccr_controller_v4.h) and [`ccr_controller_v4.c`](../icd/ccr_controller_v4.c) (`ccr_meas_v4_t` + `ccr_v4_step`).
2. Added `CCR_V4_PROF_NOW()` 9-stage `DWT->CYCCNT` instrumentation in `ccr_v4_step` (`MEKF`, `RLS`, `LVLH_ESO`, `LQR_Latch`, `Symptoms`, `Supervisor_M3`, `Actor_Gate`, `Allocator`, `Total`).
3. Regenerated static `float` weights header [`Core/Inc/ccr_weights_f32.h`](../targets/stm32h563/Core/Inc/ccr_weights_f32.h) via [`export_weights_c_header.py`](../scripts/export_weights_c_header.py) with `SHA-256 = 9488a11252532cfa2e84c282c48512f1ccfa0a3dc60c68ee253235e69c689651`.

### 3.2 ELF Section Map & Hard Gate Results (`elf_gates_report.json` / `flash_verify_log.json`)

| Metric | Value | Gate / Budget | Result |
|---|---:|---|---:|
| `.isr_vector` | `588 B` | Static vector table | OK |
| `.text` | `48,092 B` | `2,097,152 B` Flash | OK |
| `.rodata` | `26,828 B` | `2,097,152 B` Flash | OK |
| `.data` | `104 B` | `655,360 B` SRAM | OK |
| `.bss` | `5,752 B` | `655,360 B` SRAM | OK |
| `._user_heap_stack` (`0` heap) | `16,384 B` | `_Min_Heap_Size = 0x0`, `_Min_Stack_Size = 0x4000` | OK |
| Total `.bin` (`__flash_image_end__`) | `75,632 B` (`3.61%` of `2 MB` Flash) | Exact span match (`true`) | PASS |
| Soft-double (`__aeabi_d*`) symbols | `0` | Must be `0` | PASS |
| Dynamic heap (`malloc`/`free`/`calloc`/`realloc`) | `0` | Must be `0` | PASS |
| `TZEN` option byte (`STM32_Programmer_CLI`) | `0xC3` (TrustZone disabled) | Verified prior to write | PASS |
| Flashed Binary SHA-256 (`-w ... -v -rst`) | `4a2c44919e1ce0928507ed4e399a742d20159a722a6365b387cac599516981bc` | Verified via `HELLO` | PASS |
| Weights SHA-256 (`HELLO`) | `9488a11252532cfa2e84c282c48512f1ccfa0a3dc60c68ee253235e69c689651` | Verified vs `.npz` | PASS |
| Stack HWM (`0xA5A5A5A5` probe, `P-H3`) | `2,840 / 16,384 B` (`17.33%`) | `<= 8,192 B` (`50%`) | **PASS** |
| Initial `HELLO` + Heartbeat RTT (`COM18`) | `1,197.1 µs` | Live link check | PASS |

### 3.3 Bring-Up Engineering Fixes

1. **Circular `GPDMA1` Main-Loop Polling RX (`main.c`):** During idle-gap testing, `HAL_UARTEx_ReceiveToIdle_DMA` stalled after boot/idle periods despite DMA writing bytes cleanly into `s_dma_rx_buf` (confirmed via SWD hotplug SRAM/register inspection). Replacing `HAL_UARTEx_ReceiveToIdle_DMA` and the ISR ring buffer with direct main-loop polling of `GPDMA1_Channel0` (`1,024 B` circular linked-list buffer via `__HAL_DMA_GET_COUNTER`) and non-blocking UART error flag clearing resolved the stall completely.
2. **Chunked Serial RX Buffer (`codes/v4/peh/transport.py`):** Replaced per-byte `ser.read_until(b"\x00")` syscalls in `SerialCobsTransport` with `self._rx_buf` fed by `ser.read(max(1, int(ser.in_waiting)))`, keeping per-step RTT at `~4.44 ms` (`A10`) / `~4.21 ms` (`A7Z`) and completing the full `E-45` run with `serial_reconnects = 0`.
3. **Golden Reference Alignment (`run_e45_t1_golden_replay.py`):** Open-loop golden replay (`70` episodes, `56,000` steps) compares `T1 f32` commands and estimator state against **`Host C99 f32` (`ccr_v4_sil_server`)** per [`PIL_TOLERANCES.md`](PIL_TOLERANCES.md), eliminating open-loop RLS torque-residual divergence from ~`1e-7` Python/NumPy float32 ordering differences. Added per-episode `_ckpt` resume (cleaned upon completion) and single-retry reconnect handling.

---

## 4. `E-45` Experimental Results

### 4.1 Open-Loop Golden Parity (`70` Episodes, `56,000` Steps vs Host `C99 f32`)

- **Coverage:** `50` `E-43` C4 `val` seeds `8760..8809` (`45` `A10_ccr_v3`, `5` `A7Z_zero_residual`) + `20` fresh `V4-P2` dev episodes (`70200..70209` × `{A10_ccr_v3, A7Z_zero_residual}`) across `6` fault strata (`nominal`, `bias_stiction`, `partial_eff`, `combined`, `mismatch`, `hard_infeas_probe`), `800` steps each (`160 s` @ `5 Hz`).

| Quantity | Max Observed Across `56,000` Steps | `PIL_TOLERANCES.md` Threshold | Status |
|---|---:|---:|---:|
| `|Δτ_rw|` | `4.6728e-06 N·m` | `<= 1.0e-4 N·m` | PASS (`70/70`) |
| `|Δm_mtq|` | `3.7468e-04 A·m²` | `<= 2.0e-2 A·m²` | PASS (`70/70`) |
| `|Δτ_rl_gated|` | `3.3117e-08 N·m` | `<= 1.0e-4 N·m` | PASS (`70/70`) |
| `|Δτ_body|` | `5.7489e-06 N·m` | `<= 1.0e-5 N·m` (if RW discontinuity) | PASS (`70/70`) |
| `|Δρ|` | `7.8976e-07` | Diagnostic | PASS |
| `|Δα|` | `6.2883e-06` | Diagnostic | PASS |
| `|Δγ_obs|` | `2.9802e-07` | Diagnostic | PASS |
| Mode mismatches / Outlier steps | `0` / `0` | `<= 1` consecutive step | PASS (`0`) |
| Mean RTT (`COM18 @ 921600`) | `~4,440 µs` (`A10`), `~4,215 µs` (`A7Z`) | — | Nominal |

### 4.2 Per-Block Target `DWT->CYCCNT` Profile (`56,000` Samples @ `250 MHz`)

*Note: All cycle and microsecond entries below are hardware-measured `DWT->CYCCNT` distributions across `56,000` steps (`4.0 ns/cycle`), reported strictly as **measured target cycle maxima**, not formal static WCET.*

| Controller Block | Samples | Median Cycles | p95 Cycles | p99 Cycles | Max Cycles | Median (µs) | p99 (µs) | Max (µs) | % of `200 ms` Step |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `MEKF` | `56,000` | `19,405.0` | `19,477.0` | `19,512.0` | `19,703` | `77.620` | `78.048` | `78.812` | `0.0394%` |
| `RLS` | `56,000` | `3,917.0` | `4,023.0` | `4,047.0` | `4,224` | `15.668` | `16.188` | `16.896` | `0.0084%` |
| `LVLH_ESO` | `56,000` | `1,999.0` | `2,052.0` | `2,127.0` | `2,247` | `7.996` | `8.508` | `8.988` | `0.0045%` |
| `LQR_Latch` | `56,000` | `2,936.0` | `2,965.0` | `3,365.0` | `3,457` | `11.744` | `13.460` | `13.828` | `0.0069%` |
| `Symptoms` | `56,000` | `5,114.0` | `5,133.0` | `5,194.0` | `5,410` | `20.456` | `20.776` | `21.640` | `0.0108%` |
| `Supervisor_M3` | `56,000` | `416.0` | `449.0` | `449.0` | `517` | `1.664` | `1.796` | `2.068` | `0.0010%` |
| `Actor_Gate` | `56,000` | `59,365.0` | `59,464.0` | `59,489.0` | `59,698` | `237.460` | `237.956` | `238.792` | `0.1194%` |
| `Allocator` | `56,000` | `3,257.0` | `3,378.0` | `3,401.0` | `3,537` | `13.028` | `13.604` | `14.148` | `0.0071%` |
| **`Total` (`P-H2`)** | **`56,000`** | **`96,298.0`** | **`96,598.0`** | **`96,678.0`** | **`96,959`** | **`385.192`** | **`386.712`** | **`387.836`** | **`0.1939%`** |

- **`P-H2` Margin:** Measured maximum `96,959` cycles (`387.836 µs`) vs `P-H2` threshold `10,000,000` cycles (`40 ms` = `20%` of `200 ms`) -> **`515.68×` margin** under the `200 ms` period; **`P-H2` PASS**. `Actor_Gate` accounts for `61.6%` (`59,698 / 96,959`) of peak step compute.

### 4.3 Closed-Loop `Mode L` Smoke (`10` Episodes vs Python `float32`, `70200..70204`)

| Seed | Stratum | Arm | `T1` RMS (deg) | `Py f32` RMS (deg) | `|ΔRMS|` (deg) | `LoC` (`T1/Py`) | `M3` Step | Mean Target Step (µs) |
|---:|---|---|---:|---:|---:|---|---:|---:|
| `70200` | `nominal` | `A10_ccr_v3` | `0.076613` | `0.076615` | `2.826e-06` | `False/False` | `-1` | `385.26` |
| `70200` | `nominal` | `A7Z_zero_residual` | `0.102107` | `0.102113` | `5.563e-06` | `False/False` | `-1` | `155.21` |
| `70201` | `bias_stiction` | `A10_ccr_v3` | `0.036113` | `0.036106` | `6.257e-06` | `False/False` | `-1` | `385.66` |
| `70201` | `bias_stiction` | `A7Z_zero_residual` | `0.038695` | `0.038696` | `1.571e-06` | `False/False` | `-1` | `155.36` |
| `70202` | `partial_eff` | `A10_ccr_v3` | `0.035693` | `0.035684` | `8.618e-06` | `False/False` | `-1` | `385.42` |
| `70202` | `partial_eff` | `A7Z_zero_residual` | `0.036539` | `0.036529` | `9.911e-06` | `False/False` | `-1` | `155.08` |
| `70203` | `combined` | `A10_ccr_v3` | `0.084447` | `0.084462` | `1.518e-05` | `False/False` | `254` | `378.53` |
| `70203` | `combined` | `A7Z_zero_residual` | `0.087539` | `0.087524` | `1.576e-05` | `False/False` | `254` | `147.93` |
| `70204` | `mismatch` | `A10_ccr_v3` | `0.032511` | `0.032505` | `5.882e-06` | `False/False` | `-1` | `385.33` |
| `70204` | `mismatch` | `A7Z_zero_residual` | `0.032368` | `0.032362` | `5.944e-06` | `False/False` | `-1` | `155.01` |

- **Aggregate (`P-H1`):** median `|ΔRMS| = 6.100e-06°` (`<= 0.002°`), max `|ΔRMS| = 1.576e-05°` (`<= 0.01°`), `10/10` (`100%`) LoC agreement, **`0` dropped/corrupted packets**, **`0` watchdog trips**, **`P-H1` PASS**.

---

## 5. Artifacts Produced

- Firmware & Build: [`codes/v4/targets/stm32h563/`](../targets/stm32h563/) (`CMakeLists.txt`, `cmake/arm-none-eabi-gcc.cmake`, `STM32H563ZITX_FLASH.ld`, `NUCLEO_H563ZI_CCR_V4.ioc`, `fetch_cubeh5.py`, `flash_and_verify.py`, `scripts/check_elf_gates.py`, `Core/Inc/{main.h,stm32h5xx_hal_conf.h,ccr_weights_f32.h}`, `Core/Src/{startup_stm32h563xx_v4.s,stm32h5xx_it.c,main.c}`)
- Pure-`f32` Controller & Transport: [`codes/v4/icd/ccr_controller_v4.{h,c}`](../icd/ccr_controller_v4.h), [`codes/v4/peh/transport.py`](../peh/transport.py), [`codes/v4/peh/runner.py`](../peh/runner.py), [`codes/v4/scripts/export_weights_c_header.py`](../scripts/export_weights_c_header.py), [`codes/v4/scripts/run_e45_t1_golden_replay.py`](../scripts/run_e45_t1_golden_replay.py)
- Experiment Evidence (`codes/v4/experiments/E045_t1_bringup_golden/`): `e45_summary.json`, `e45_report.md`, `e45_openloop_golden.csv`, `e45_block_timing_dwt.csv`, `e45_closedloop_smoke.csv`, `flash_verify_log.json`

## 6. Next Phase

Advance to **`V4-P3`** (`T2 Raspberry Pi 5` bring-up over `eth0` `<RPI_ETH_DHCP_IP>`, kernel/governor/thermal inspection, `float32` + `float64` server builds, and `E-46` dev golden replay).
