# V4 Phase 6 Report — Confirmatory `PIL-3` `Mode RT` (`5 Hz` Wall-Clock), Fault Injection & `H8` Delay Boundary (`E-49`)

- **Phase:** `V4-P6` (`Confirmatory PIL-3`, branch `v4`, frozen under tag `v4-pil-freeze` / [`P4_SEALED_MANIFEST.json`](../P4_SEALED_MANIFEST.json))
- **Experiment ID:** `E-49` (`VALID (CONFIRMATORY PIL-3, ENGINEERING)`)
- **Disjoint V4 Seeds (`73000..73016`):**
  - `P-H4` (`73000..73004`, `5` stratified controllable `160 s` scenarios × `2` arms × `2` modes [`L`, `RT`] × `2` targets = `40` episodes): `nominal`, `bias_stiction`, `partial_eff`, `combined`, `mismatch`.
  - `P-H5` (`73010..73013`, `73016`, `5` fault classes × `2` arms × `2` targets = `20` episodes): `drop_burst_gt_nmiss`, `crc_corrupt_burst`, `nan_inf_sensor_inject`, `mid_episode_target_reset`, and `40 s` `Mode RT` `forced_overrun_rt`.
  - `H8` Delay Sweep (`73014..73015` × `2` arms × `5` link delays `{0, 50, 100, 200, 400} ms` × `2` targets = `40` episodes).
  - **`100` total live hardware episodes** (`wall_time_s = 4053.03 s`); zero edits to `codes/v1/`, `codes/v2/`, `codes/v3/`, and `0` v3 `test_*` or `100..109` seeds touched.

---

## 1. Executive Summary (`P-H4`, `P-H5`, `H8` Scorecard)

All `33` sealed SHA-256 digests in [`P4_SEALED_MANIFEST.json`](../P4_SEALED_MANIFEST.json) were verified intact prior to launch, and **`overall_pass = true`** in [`e49_summary.json`](../experiments/E049_pil3_mode_rt_faults/e49_summary.json):

| Hypothesis / Test Suite | Target Hardware | `n` | Primary Metric & Result | Threshold / Bound | Verdict |
|---|---|---:|---|---|---|
| **`P-H4`:** `Mode RT` (`5 Hz` wall-clock) vs `Mode L` | `T1 NUCLEO-H563ZI f32` (`COM18`) | `10` pairs (`20` eps) | `ΔLoC = 0` (`0/10` RT, `UB95 = 25.887%`), **`GMR_reg(RT/L) = 1.000004`** `[0.999988, 1.000019]`, `med \|ΔRMS\| = 2.0e-06°`, `max = 9.0e-06°`, `max RTT = 7.651 ms`, `max DWT step = 387.124 µs` | `ΔLoC <= 0`, `GMR_reg <= 1.05`, `< 200 ms` lag | **SUPPORTED** |
| **`P-H4`:** `Mode RT` (`5 Hz` wall-clock) vs `Mode L` (loaded `stress-ng`) | `T2-RT Raspberry Pi 5 f32` (`:55400`) | `10` pairs (`20` eps) | `ΔLoC = 0` (`0/10` RT, `UB95 = 25.887%`), **`GMR_reg(RT/L) = 0.999993`** `[0.999969, 1.000017]`, `med \|ΔRMS\| = 3.0e-06°`, `max = 7.0e-06°`, `max RTT = 35.174 ms`, `max step = 124.759 µs` (soft-RT) | `ΔLoC <= 0`, `GMR_reg <= 1.05`, `0/0` page faults, `throttled=0x0` | **SUPPORTED** |
| **`P-H5`:** Deterministic fault, CRC, NaN, hardware reset & overrun injection | `T1 f32` + `T2-RT f32` | `20` eps | **`20/20` recovered finite (`UB95 = 13.911%`)**; **`16/16` full-horizon `160 s` inside `SuccessCriteria` (`UB95 = 17.075%`)**; `4/4` `40 s` `forced_overrun_rt` watchdog trip `= 1` & clean hold/resume | `100%` safe transition & clean recovery (`<= N_miss = 2`) | **SUPPORTED** |
| **`H8`:** Link-delay boundary (`0..200 ms` vs `400 ms`, `A10` & `A7Z`) | `T1 f32` + `T2-RT f32` | `40` eps (`8` per delay) | **`0/32` (`0.0%`) LoC across `0–200 ms`** on both targets & arms; **`400 ms` (`2`-step lag) shared backbone degradation identically across targets** (`A10 1.39864°`, `A7Z 1.55469°`) | Shared `< 200 ms` envelope, symmetric backbone `400 ms` limit | **CONFIRMED** |

---

## 2. `P-H4`: Paired `Mode RT` (`5 Hz` Wall-Clock) vs. `Mode L` (`e49_mode_rt_vs_l.csv`)

Every `Mode RT` run paced wall-clock ticks at `200 ms` (`5 Hz`) using the non-RT Windows PEH timer while `T1` executed on `COM18 @ 921600` (`4a2c4491...`) and `T2-RT` (`pid 3934`) ran `ccr_t2_f32` (`54ff493f...`) on isolated `CPU 3` (`SCHED_FIFO=80`, `mlockall`) under full `taskset 0-2 stress-ng --cpu 3 --vm 2 --vm-bytes 512M --io 2 --sock 2` background load:

- **`T1 NUCLEO-H563ZI` (`n = 10` pairs):**
  - `M3` monitor trigger indices matched **exact `0`-step delta** across `Mode L` and `Mode RT` (`seed 73003 combined`: `M3 = 265` on both arms and modes; `-1` elsewhere).
  - `PEH` pacing jitter flagged (`> 5.0 ms` warn threshold) `1/10` times (`5.784 ms` on `73003 combined A10`), transparently reported per `P-H4`; end-to-end RTT remained `<= 7.651 ms` (`<< 200 ms`), producing `GMR_reg(RT/L) = 1.000004` (`max |ΔRMS| = 9.248e-06°`).
  - `uptime_us` advanced monotonically from `677,322,296 µs` to `2,275,773,599 µs` (`0` IWDG resets, `0` disconnects).
- **`T2-RT Raspberry Pi 5` (`n = 10` pairs, loaded `stress-ng`):**
  - `M3` trigger step matched identically (`265` on `73003`, `-1` elsewhere), `max_peh_jitter_ms = 2.548 ms` (`0` flagged), `max_rtt_ms = 35.174 ms`, `max_target_step_us = 124.759 µs` (soft-RT `CLOCK_MONOTONIC`).
  - `pid 3934 -> 3934`, **`minflt_delta = 0`, `majflt_delta = 0`**, and `vcgencmd get_throttled` stayed **`throttled=0x0` -> `throttled=0x0`** (`62.0°C` post-run).

---

## 3. `P-H5`: Deterministic Communications, Reset, NaN & Overrun Injection (`e49_p_h5_fault_injection.csv`)

Each of the `5` deterministic fault scenarios ran paired across `A10_ccr_v3` and `A7Z_zero_residual` on both `T1` (`COM18`) and `T2-RT` (`:55400`):

| Fault Class | Seed | Mode (`Horizon`) | `T1` Result (`A10 / A7Z`) | `T2-RT` Result (`A10 / A7Z`) |
|---|---:|---|---|---|
| `drop_burst_gt_nmiss` | `73010` | `L` (`160 s`) | `dropped=4`, `watchdog_trips=2`, `loc=False/False`, `rms=0.05303° / 0.06544°` | `dropped=4`, `watchdog_trips=2`, `loc=False/False`, `rms=0.05303° / 0.06544°` |
| `crc_corrupt_burst` (`SerialCobsTransport.send_corrupted` on `T1`; UDP corrupt on `T2`) | `73011` | `L` (`160 s`) | `corrupted=5`, `watchdog_trips=1`, `loc=False/False`, `rms=0.03423° / 0.03515°` | `corrupted=5`, `watchdog_trips=1`, `loc=False/False`, `rms=0.03423° / 0.03515°` |
| `nan_inf_sensor_inject` | `73012` | `L` (`160 s`) | `0` timeouts, finite safe fallback, `loc=False/False`, `rms=0.05398° / 0.05654°` | `0` timeouts, finite safe fallback, `loc=False/False`, `rms=0.05398° / 0.05654°` |
| `mid_episode_target_reset` (`T1` SWD hardware reset via `STM32_Programmer_CLI`; `T2` `SIGKILL` + relaunch) | `73013` | `L` (`160 s`) | `uptime`: `626.53 s → 1.809 s` (`A10`), `13.95 s → 1.809 s` (`A7Z`); `loc=False/False`, `rms=0.08266° / 0.08892°` | `uptime`: `59545.4 s → 7.234 s` (`A10`), `96.11 s → 0.704 s` (`A7Z`); `loc=False/False`, `rms=0.08266° / 0.08892°` |
| `forced_overrun_rt` | `73016` | `RT` (`40 s`) | `dropped=3`, `watchdog_trips=1`, `recovered_finite=True/True`, `max_jitter=0.047 / 0.159 ms` | `dropped=3`, `watchdog_trips=1`, `recovered_finite=True/True`, `max_jitter=0.201 / 0.106 ms` |

*(Note on `seed 73016` `forced_overrun_rt`: `loc=True` in the raw CSV reflects that the intentional `40 s` overrun test terminates before `SuccessCriteria.eval_window_start_s = 40.0 s` completes settling; every packet/hold/resume transition recovered finite with `watchdog_trips=1` and resumed synchronous pacing.)*

---

## 4. `H8`: Link-Delay Boundary Verification (`e49_h8_delay_sweep.csv`)

Across seeds `73014..73015` (`partial_eff` and `bias_stiction`), every target and arm reproduced identical closed-loop delay behavior:

| Link Delay (`ms`) | `A10` Med RMS (`°`) — `T1` / `T2-RT` | `A7Z` Med RMS (`°`) — `T1` / `T2-RT` | `LoC` (`n = 8` eps / delay) |
|---:|---:|---:|---:|
| `0` | `0.06276` / `0.06276` | `0.06723` / `0.06723` | `0 / 8` (`0.0%`) |
| `50` | `0.06234` / `0.06234` | `0.06702` / `0.06702` | `0 / 8` (`0.0%`) |
| `100` | `0.06177` / `0.06177` | `0.06649` / `0.06649` | `0 / 8` (`0.0%`) |
| `200` | `0.05994` / `0.05994` | `0.06484` / `0.06484` | `0 / 8` (`0.0%`) |
| **`400` (`2`-step lag)** | **`1.39864`** / **`1.39864`** | **`1.55469`** / **`1.55469`** | `0 / 8` (shared backbone degradation) |

*Scope Reminder (`C-12`, `C-15`):* All `E-49` results document PIL verification on `T1 NUCLEO-H563ZI` (`DWT->CYCCNT`, not formal WCET) and soft real-time `T2-RT Raspberry Pi 5` with emulated sensors and actuators; zero `flight-ready`, `space-qualified`, `HIL-validated`, or `guaranteed/certified` claims are made.
