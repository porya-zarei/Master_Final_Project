# V4 Phase 6 Report — Confirmatory `PIL-3` `Mode RT` (`5 Hz` Wall-Clock), Fault Injection & `H8` Delay Boundary (`E-49`)

- **Phase:** `V4-P6` (`Confirmatory PIL-3`, branch `v4`, frozen under tag `v4-pil-freeze` / [`P4_SEALED_MANIFEST.json`](../P4_SEALED_MANIFEST.json))
- **Experiment ID:** `E-49` (`VALID (CONFIRMATORY PIL-3, ENGINEERING)`)
- **Disjoint V4 Seeds (`73000..73016`):**
  - `P-H4` (`73000..73004`, `5` stratified controllable `160 s` scenarios × `2` arms × `2` modes [`L`, `RT`] × `2` targets = `40` episodes): `nominal`, `bias_stiction`, `partial_eff`, `combined`, `mismatch`.
  - `P-H5` (`73010..73013`, `73016`, `5` fault classes × `2` arms × `2` targets = `20` episodes): `drop_burst_gt_nmiss`, `crc_corrupt_burst`, `nan_inf_sensor_inject`, `mid_episode_target_reset`, and `40 s` `Mode RT` `forced_overrun_rt`.
  - `H8` Delay Sweep (`73014..73015` × `2` arms × `5` link delays `{0, 50, 100, 200, 400} ms` × `2` targets = `40` episodes).
  - **`100` total live hardware episodes** (`wall_time_s = 4053.03 s`); zero edits to `codes/v1/`, `codes/v2/`, `codes/v3/`, and `0` v3 `test_*` or `100..109` seeds touched.

---

## 1. Executive Summary (`P-H4`, `P-H5`, `H8` Scorecard — Engineering Verification, Small `n`)

> **Scope Qualification (Engineering Verification, Small `n`):** `E-49` exercises a targeted small-sample hardware matrix (`P-H4`: `n = 10` pairs/target; `P-H5`: `n = 20` deterministic fault injections total = `2` arms × `2` targets per fault class; `H8`: `n = 8` episodes/delay). All zero-event rates therefore quote exact one-sided 95% Clopper–Pearson upper bounds (`UB95`: `25.887%` for `0/10`, `17.075%` for `0/16`, `13.911%` for `0/20`, and `77.639%` per `n = 2` fault×target cell).

All `33` sealed SHA-256 digests in [`P4_SEALED_MANIFEST.json`](../P4_SEALED_MANIFEST.json) were verified intact prior to launch, and **`overall_pass = true`** in [`e49_summary.json`](../experiments/E049_pil3_mode_rt_faults/e49_summary.json):

| Hypothesis / Test Suite | Target Hardware | `n` | Primary Metric & Result | Threshold / Bound | Verdict |
|---|---|---:|---|---|---|
| **`P-H4`:** `Mode RT` (`5 Hz` wall-clock) vs `Mode L` | `T1 NUCLEO-H563ZI f32` (`COM18`) | `10` pairs (`20` eps) | `ΔLoC = 0` (`0/10` RT, `UB95 = 25.887%`), **`GMR_reg(RT/L) = 1.000004`** `[0.999988, 1.000019]`, `med \|ΔRMS\| = 2.0e-06°`, `max = 9.0e-06°`, `max RTT = 7.651 ms`, `max DWT step = 387.124 µs` | `ΔLoC <= 0`, `GMR_reg <= 1.05`, `< 200 ms` lag | **SUPPORTED** *(eng. small `n`)* |
| **`P-H4`:** `Mode RT` (`5 Hz` wall-clock) vs `Mode L` (loaded `stress-ng`) | `T2-RT Raspberry Pi 5 f32` (`:55400`) | `10` pairs (`20` eps) | `ΔLoC = 0` (`0/10` RT, `UB95 = 25.887%`), **`GMR_reg(RT/L) = 0.999993`** `[0.999969, 1.000017]`, `med \|ΔRMS\| = 3.0e-06°`, `max = 7.0e-06°`, `max RTT = 35.174 ms`, `max step = 124.759 µs` (soft-RT) | `ΔLoC <= 0`, `GMR_reg <= 1.05`, `0/0` page faults, `throttled=0x0` | **SUPPORTED** *(eng. small `n`)* |
| **`P-H5`:** Deterministic fault, CRC, NaN, hardware reset & overrun injection | `T1 f32` + `T2-RT f32` | `20` eps | **`20/20` recovered finite (`UB95 = 13.911%`)**; **`16/16` full-horizon `160 s` inside `SuccessCriteria` (`UB95 = 17.075%`)**; `4/4` `40 s` `forced_overrun_rt` watchdog trip `= 1` & clean hold/resume | `100%` safe transition & clean recovery (`<= N_miss = 2`) | **SUPPORTED** *(eng. small `n`)* |
| **`H8`:** Link-delay boundary (`0..200 ms` vs `400 ms`, `A10` & `A7Z`) | `T1 f32` + `T2-RT f32` | `40` eps (`8` per delay) | **`0/32` (`0.0%`, `UB95 = 8.938%`) LoC across `0–200 ms`** on both targets & arms; **`400 ms` (`2`-step lag) shared backbone degradation identically across targets** (`A10 1.39864°`, `A7Z 1.55469°`) | Shared `< 200 ms` envelope, symmetric backbone `400 ms` limit | **CONFIRMED** *(eng. small `n`)* |

---

## 2. `P-H4`: Paired `Mode RT` (`5 Hz` Wall-Clock) vs. `Mode L` (`e49_mode_rt_vs_l.csv`) & `T2` RTT Decomposition

Every `Mode RT` run paced wall-clock ticks at `200 ms` (`5 Hz`) using the non-RT Windows PEH timer while `T1` executed on `COM18 @ 921600` (`4a2c4491...`) and `T2-RT` (`pid 3934`) ran `ccr_t2_f32` (`54ff493f...`) on isolated `CPU 3` (`SCHED_FIFO=80`, `mlockall`) under full `taskset 0-2 stress-ng --cpu 3 --vm 2 --vm-bytes 512M --io 2 --sock 2` background load:

- **`T1 NUCLEO-H563ZI` (`n = 10` pairs):**
  - `M3` monitor trigger indices matched **exact `0`-step delta** across `Mode L` and `Mode RT` (`seed 73003 combined`: `M3 = 265` on both arms and modes; `-1` elsewhere).
  - `PEH` pacing jitter flagged (`> 5.0 ms` warn threshold) `1/10` times (`5.784 ms` on `73003 combined A10`), transparently reported per `P-H4`; end-to-end RTT remained `<= 7.651 ms` (`<< 200 ms`), producing `GMR_reg(RT/L) = 1.000004` (`max |ΔRMS| = 9.248e-06°`).
  - Monotonic MCU uptime advanced continuously (`677,322,296 µs` → `2,275,773,599 µs`; `0` IWDG resets, `0` disconnects).
- **`T2-RT Raspberry Pi 5` (`n = 10` pairs, loaded `stress-ng`):**
  - `M3` trigger step matched identically (`265` on `73003`, `-1` elsewhere), `max_peh_jitter_ms = 2.548 ms` (`0` flagged), `max_rtt_ms = 35.174 ms`, `max_target_step_us = 124.759 µs` (soft-RT `CLOCK_MONOTONIC`).
  - `pid 3934 -> 3934`, **`minflt_delta = 0`, `majflt_delta = 0`**, and `vcgencmd get_throttled` stayed **`throttled=0x0` -> `throttled=0x0`** (`62.0°C` post-run).

### `T2-RT` Max RTT (`35.174 ms` vs. `T1` `7.651 ms`) Timestamp Decomposition (From Archived Logs)

In `e49_mode_rt_vs_l.csv`, `T2-RT` `seed 73001 A7Z` recorded `rt_max_rtt_us = 35,174.1 µs` (`mean = 1,389.4 µs`, `p99 = 4,256.1 µs`) despite Pi compute (`rt_max_target_step_us`) peaking at only `84.37 µs` (`<= 124.76 µs` across all `E-49` `T2-RT` runs). Cross-referencing archived target-side timestamps from the identically `stress-ng`-loaded `E-47` dataset (`e47_t2_f32_episodes.csv`, which logged both `step_max_us` and Pi-side `rx_to_tx_max_us`) plus `E-46` idle `eth0` UDP heartbeat RTT decomposes the `35.174 ms` peak into four components:

| Component | Archived Evidence Source | Magnitude (`ms`) | Share of `35.174 ms` |
|---|---|---:|---:|
| **Pi Controller Compute** (`ccr_v4_step`) | `E-49` `rt_max_target_step_us` (`73001 A7Z`; all `E-49` `<= 0.125 ms`) | `0.084 ms` | `0.24%` |
| **Pi `recvfrom`/`sendto` + ICD Codec** (`rx_to_tx - step`) | `E-47` `e47_t2_f32_episodes.csv` (`rx_to_tx_max_us <= 0.263 ms`; `seed 70221` had `rtt_max = 34.954 ms` with `rx_to_tx_max = 0.221 ms`) | `<= 0.18 ms` | `~0.5%` |
| **Gigabit Ethernet Wire + Idle UDP Baseline** | `E-46` `PREEMPT_RT` UDP heartbeat mean RTT (`573.19 µs`; `104+80 B` wire `< 0.005 ms`) | `0.573 ms` | `~1.6%` |
| **Non-Compute OS & Host Tail Latency** *(dominant)* | Residual (`35.174 - 0.573 - 0.18 ≈ 34.4 ms`): combined **Windows non-RT PEH UDP receive/dispatch scheduling & NIC interrupt moderation** + **RPi 5 non-isolated `eth0` IRQ/softirq contention under `stress-ng` (`CPU 0–2`)** | **`~34.3–34.9 ms`** | **`> 97%`** |

*(Limitation disclosure: `E-49` archived episode summary CSVs without per-step `target_rx_us`/`target_tx_us` wire logs, so the `~34.3 ms` OS/network tail cannot be split further between Windows host scheduling and RPi 5 non-isolated IRQ/socket softirqs without re-running; both `E-47` and `E-49` independently confirm `Pi compute + socket rx→tx <= 0.263 ms`, proving the spike sits entirely outside `ccr_t2_f32`. By contrast, `T1` communicates over USB-CDC VCP without OS `stress-ng` background IRQ load, bounding `max RTT` to `7.651 ms`.)*

---

## 3. `P-H5`: Deterministic Communications, Reset, NaN & Overrun Injection (`e49_p_h5_fault_injection.csv`)

Each of the `5` deterministic fault scenarios ran paired across `A10_ccr_v3` and `A7Z_zero_residual` on both `T1` (`COM18`) and `T2-RT` (`:55400`) (`20` episodes total; `2` episodes per fault×target cell, `UB95 = 77.639%` per cell; `16/16` full `160 s` inside `SuccessCriteria`, `UB95 = 17.075%`; `20/20` finite recovery, `UB95 = 13.911%`):

| Fault Class (`Seed`, `Horizon`) | Fault Injection Schedule & Recovery Mechanism | Target(s) | Recovery Latency vs. `N_miss = 2` | Estimator & Supervisor State After Recovery (`MEKF / RLS / M3`) | Episode Outcome (`A10` / `A7Z` RMS, `m3_step`) |
|---|---|---|---|---|---|
| **`drop_burst_gt_nmiss`** (`73010`, `160 s`, `combined`) | Steps `{200..203}` (`4` dropped RX packets) | `T1` & `T2-RT` | **`watchdog_trips = 2`** (safe zero torque after `consec_misses > 2` at steps `202–203`); **recovers `1` step** after burst clears (`step 204`) | **Persisted** on target (steps missed treated as `hold`/`zero`; resumes tracking identically) | **`0/4` LoC** (`0.05303° / 0.06544°`; `m3_step = 281`, `recovered_finite = True`) |
| **`crc_corrupt_burst`** (`73011`, `160 s`, `partial_eff`) | Steps `{150..152, 300..301}` (`SerialCobsTransport.send_corrupted` XOR / UDP corrupt) | `T1` & `T2-RT` | **`watchdog_trips = 1`** at step `152` (`3 > N_miss = 2`), hold-last-cmd at `{300, 301}` (`<= N_miss = 2`); **recovers `1` step** after each burst (`steps 153, 302`) | **Persisted** on target (corrupted packets dropped at CRC-16/32 gate before touching state) | **`0/4` LoC** (`0.03423° / 0.03515°`; `m3_step = -1`, `recovered_finite = True`) |
| **`nan_inf_sensor_inject`** (`73012`, `160 s`, `bias_stiction`) | Steps `{120..122, 350..351}` (`q_st[0]=NaN`, `gyro[0]=NaN` payload) | `T1` & `T2-RT` | **`0`-step onboard detection** (`watchdog_trips = 0`, all links live); **recovers `1` step** after valid frames return (`steps 123, 352`) | **Persisted without NaN contamination** (`ccr_v4_step` sets `blackout=1`, skips EKF/RLS updates while invalid, commands safe fallback, engages `M3` at step `120`) | **`0/4` LoC** (`0.05398° / 0.05654°`; `m3_step = 120`, `recovered_finite = True`) |
| **`mid_episode_target_reset`** (`73013`, `160 s`, `combined`) | Step `200` (`t = 40.0 s`): **`T1` SWD hardware reset** (`STM32_Programmer_CLI -rst`) / **`T2-RT` `SIGKILL` + relaunch** | `T1` & `T2-RT` | **`0` simulated steps missed** in `Mode L` (virtual sim paused during `~0.7–1.8 s` reboot); immediate reconnect handshake + warm-start reset before step `200` | **Re-initialized & warm-started** (`HELLO` + `MSG_CFG_RESET` seeds `MEKF`/`q_est, omega_est`, resets `RLS` & `M3` to current plant truth at `t = 40.0 s`). Verified via target uptime before reset → uptime after reboot/relaunch: `T1` `626.53 s → 1.809 s` (`A10`), `13.95 s → 1.809 s` (`A7Z`); `T2-RT` `59,545.4 s → 7.234 s` (`A10`), `96.11 s → 0.704 s` (`A7Z`) | **`0/4` LoC** (`0.08266° / 0.08892°`; `m3_step = 249`, `recovered_finite = True`) |
| **`forced_overrun_rt`** (`73016`, `40 s` `Mode RT`, `mismatch`) | `15 ms` injected link lag + dropped steps `{80..82}` under `5 Hz` wall-clock pacing | `T1` & `T2-RT` | **`watchdog_trips = 1`** at step `82` (`3 > N_miss = 2`); synchronous `5 Hz` pacing **recovers `1` step** after burst (`step 83`, `max jitter 0.047–0.201 ms`) | **Persisted** on target (hold `<= 2` then zero safe torque on step `82`, normal control at step `83`) | **`4/4` finite watchdog recoveries** (`m3_step = 85`, `RMS ~14.97° / 15.03°` — see `40 s` note below) |

> **Why `16/20` (Not `20/20`) Were Full `160 s` Success-Criteria Runs:** Only the `4` `forced_overrun_rt` episodes (`seed 73016` × `2` arms × `2` targets) were intentionally configured in `run_e49_pil3_mode_rt_faults.py` with `duration_s = 40.0` (`200` real-time steps) strictly to exercise `Mode RT` watchdog tripping (`dropped=3`, `watchdog_trips=1`), safe-state output finiteness (`recovered_finite = True`), and synchronous clock resume. Because `SuccessCriteria` evaluates pointing across `[eval_window_start_s = 40.0 s, duration_s]`, truncating an episode at `40.0 s` leaves only the un-settled `~33°` initial slew (`loc = True` by construction at `t = 40 s`, `0` runtime failures). Every full `160 s` scenario (`16/16`, `UB95 = 17.075%`) settled cleanly with `loc = False` (`0.034–0.089°`).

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
