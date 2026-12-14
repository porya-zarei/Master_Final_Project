# V4 Phase 5 Report — Confirmatory `PIL-2` `Mode L` Closed-Loop Parity & Cross-Target Consistency (`E-48`)

- **Phase:** `V4-P5` (`Confirmatory PIL-2`, branch `v4`, frozen under tag `v4-pil-freeze` / [`P4_SEALED_MANIFEST.json`](../P4_SEALED_MANIFEST.json))
- **Experiment ID:** `E-48` (`VALID (CONFIRMATORY PIL-2, ENGINEERING)`)
- **Disjoint V4 Seeds:** `71000..71049` (`50` primary `FastRK4` scenarios: `25` ID-like, `20` V4 OOD-like, `5` `hard_infeas_probe`) and `71100..71109` (`10` secondary `Basilisk 2.12.2` controllable scenarios); **`590` total live episodes** (`500` `FastRK4` Mode L + `80` `Basilisk 2.12.2` Mode L + `10` pure-`float64` on-target parity scenarios). Zero v3 `test_ID`/`test_OOD`/`stress`/`test_reserve` (`10000..49999`) or quarantined `100..109` seeds touched; zero edits to `codes/v1/`, `codes/v2/`, or `codes/v3/`.

---

## 1. Executive Summary (`P-H1` & `P-H6` Confirmatory Scorecard)

All `33` sealed SHA-256 digests in [`P4_SEALED_MANIFEST.json`](../P4_SEALED_MANIFEST.json) verified intact prior to launch, and **`overall_pass = true`** with **`0` threshold outliers** across all `590` episodes:

| Hypothesis / Contrast | Backend (`Pairs`) | LoC Flips (`UB95`) | `med \|ΔRMS\|` (Bound `<= 0.002°`) | `p95 \|ΔRMS\|` | `max \|ΔRMS\|` (Bound `<= 0.01°`) | `M3` Within `±1` Step (`>= 99%`) | Verdict |
|---|---|---|---|---|---|---|---|
| **`P-H1`:** `T1 f32` vs `Host C99 f32` | `FastRK4` (`100`) | `0 / 100` (`UB95 = 2.951%`) | `5.169e-07°` | `6.290e-06°` | `1.676e-05°` | `100.0%` (`22/22`) | **SUPPORTED** |
| **`P-H1`:** `T2-RT f32` vs `Host C99 f32` | `FastRK4` (`100`) | `0 / 100` (`UB95 = 2.951%`) | `0.000e+00°` | `4.865e-06°` | `1.042e-05°` | `100.0%` (`22/22`) | **SUPPORTED** |
| **`P-H6`:** `T1 f32` vs `T2-RT f32` | `FastRK4` (`100`) | `0 / 100` (`UB95 = 2.951%`) | `2.222e-07°` | `4.687e-06°` | `1.699e-05°` | `100.0%` (`22/22`) | **SUPPORTED** |
| **`P-H6`:** `T1 f32` vs `T2-RT f32` | `Basilisk 2.12.2` (`20`) | `0 / 20` (`UB95 = 13.911%`) | `1.303e-07°` | `5.548e-06°` | `8.514e-06°` | `100.0%` (`4/4`) | **SUPPORTED** |
| **`P-H6`:** `T2-RT f64` UDP vs `Python f64` | `FastRK4` (`100`) | `0 / 100` (`UB95 = 2.951%`) | `5.046e-08°` | `6.606e-07°` | `1.983e-06°` | `100.0%` (`22/22`) | **SUPPORTED** |
| **`P-H6`:** `T2-RT f64` UDP vs `Python f64` | `Basilisk 2.12.2` (`20`) | `0 / 20` (`UB95 = 13.911%`) | `4.484e-08°` | `2.480e-07°` | `4.011e-07°` | `100.0%` (`4/4`) | **SUPPORTED** |
| **`P-H6`:** `T2-RT f64` Pure-`f64` vs `Python f64` | `8,000` steps (`10`) | `0` mode mismatches (`UB95 = 25.887%`) | `max \|Δrw\| = 5.356e-13 N·m` | `max \|Δmtq\| = 6.703e-13` | `max \|Δτ_rl\| = 5.959e-15 N·m` | Exact `0` mismatch | **SUPPORTED** |

*Descriptive `f32` vs `Python f64` comparison (`E-43 C3` precision delta on `FastRK4` `100` pairs / `Basilisk` `20` pairs):* `T1 f32` (`med 4.266e-06°`, `max 4.792e-05°` `FastRK4` | `med 2.095e-06°`, `max 3.910e-05°` `Basilisk`) and `T2-RT f32` (`med 3.969e-06°`, `max 4.794e-05°` `FastRK4` | `med 3.106e-06°`, `max 3.371e-05°` `Basilisk`) both stay **`> 200×`** below the `0.01°` closed-loop bound with `0` LoC flips and `100.0%` `M3` concordance.

---

## 2. Sub-Region Parity Breakdown (`FastRK4`, `e48_parity_table.csv`)

| Contrast | Subset (`Pairs`) | LoC Flips (`UB95`) | `med \|ΔRMS\|` (°) | `max \|ΔRMS\|` (°) | `M3` (`±1` step) |
|---|---|---:|---:|---:|---:|
| `t1_f32` vs `host_c99_f32` | `ID_like` (`50`) | `0` (`5.816%`) | `4.024e-07` | `7.588e-06` | `100.0%` (`10/10`) |
| `t1_f32` vs `host_c99_f32` | `OOD_like` (`40`) | `0` (`7.216%`) | `8.538e-07` | `1.436e-05` | `100.0%` (`8/8`) |
| `t1_f32` vs `host_c99_f32` | `hard_infeas` (`10`) | `0` (`25.887%`) | `2.243e-07` | `1.676e-05` | `100.0%` (`4/4`) |
| `t2_rt_f32` vs `host_c99_f32` | `ID_like` (`50`) | `0` (`5.816%`) | `0.000e+00` | `7.588e-06` | `100.0%` (`10/10`) |
| `t2_rt_f32` vs `host_c99_f32` | `OOD_like` (`40`) | `0` (`7.216%`) | `8.248e-09` | `1.042e-05` | `100.0%` (`8/8`) |
| `t2_rt_f32` vs `host_c99_f32` | `hard_infeas` (`10`) | `0` (`25.887%`) | `0.000e+00` | `4.447e-07` | `100.0%` (`4/4`) |
| `t1_f32` vs `t2_rt_f32` | `ID_like` (`50`) | `0` (`5.816%`) | `1.809e-07` | `5.113e-06` | `100.0%` (`10/10`) |
| `t1_f32` vs `t2_rt_f32` | `OOD_like` (`40`) | `0` (`7.216%`) | `3.775e-07` | `1.480e-05` | `100.0%` (`8/8`) |
| `t1_f32` vs `t2_rt_f32` | `hard_infeas` (`10`) | `0` (`25.887%`) | `2.243e-07` | `1.699e-05` | `100.0%` (`4/4`) |

---

## 3. Paired `A10_ccr_v3` vs `A7Z_zero_residual` Attribution Across All `5` Platforms

The `v3` `Branch B` scientific finding (backbone secures `0` controllable LoC while the bounded CCR residual adds a small, effort-safe pointing improvement) transfers **invariantly across every software and embedded hardware execution target** (`e48_a10_vs_a7z_attribution.csv`):

| Subset (`n_pairs`) | Platform | `A10` LoC (`UB95`) | `A7Z` LoC (`UB95`) | `A10` / `A7Z` Med RMS (°) | `GMR_reg` `[95% Boot CI]` | `p_raw` | `p_Holm` |
|---|---|---:|---:|---:|---|---:|---:|
| **`FastRK4_Controllable` (`45`)** | `python_f64` | `0` (`6.44%`) | `0` (`6.44%`) | `0.04294 / 0.04415` | **`0.9447` `[0.9162, 0.9712]`** | `3.21e-05` | **`0.000770`** |
| **`FastRK4_Controllable` (`45`)** | `host_c99_f32` | `0` (`6.44%`) | `0` (`6.44%`) | `0.04293 / 0.04415` | **`0.9447` `[0.9149, 0.9714]`** | `3.40e-05` | **`0.000770`** |
| **`FastRK4_Controllable` (`45`)** | **`T1 NUCLEO-H563ZI f32`** | **`0` (`6.44%`)** | **`0` (`6.44%`)** | `0.04293 / 0.04415` | **`0.9447` `[0.9149, 0.9714]`** | `3.40e-05` | **`0.000770`** |
| **`FastRK4_Controllable` (`45`)** | **`T2-RT RPi 5 f32`** | **`0` (`6.44%`)** | **`0` (`6.44%`)** | `0.04293 / 0.04415` | **`0.9447` `[0.9148, 0.9715]`** | `3.40e-05` | **`0.000770`** |
| **`FastRK4_Controllable` (`45`)** | **`T2-RT RPi 5 f64`** | **`0` (`6.44%`)** | **`0` (`6.44%`)** | `0.04294 / 0.04415` | **`0.9447` `[0.9147, 0.9718]`** | `3.21e-05` | **`0.000770`** |
| `FastRK4_ID_like` (`25`) | All `5` platforms | `0` (`11.29%`) | `0` (`11.29%`) | `0.03435 / 0.03672` | `0.9521` `[0.9181, 0.9818]` | `1.03e-03` | `0.0195` |
| `FastRK4_OOD_like` (`20`) | `t1_f32` / `t2_rt_f32` / `t2_rt_f64` | `0` (`13.91%`) | `0` (`13.91%`) | `0.05335 / 0.05224` | `0.9356` `[0.8822, 0.9822]` | `0.0107–0.0121` | `0.1069` |
| `FastRK4_hard_infeas` (`5`) | All `5` platforms | `2` (`81.07%`) | `2` (`81.07%`) | `0.07143 / 0.07013` | `1.0006` `[0.9888, 1.0113]` | `0.3125` | `1.0000` |
| **`Basilisk_Controllable` (`10`)** | `python_f64`, `T1`, `T2-f32`, `T2-f64` | `0` (`25.89%`) | `0` (`25.89%`) | `0.03388 / 0.03648` | **`0.9364` `[0.8801, 0.9825]`** | `0.00391` | `0.0547` |

*(Note on `FastRK4_OOD_like`: while median `A10` vs `A7Z` sits within `~0.0011°`, paired median `ΔRMS` across the 20 OOD-like scenarios is `-0.001015°` and `GMR_reg = 0.9356`, matching the regularized tail advantage identically on `T1` and `T2-RT`.)*

---

## 4. Target Hardware Health Throughout `E-48` (`6,248.12 s` Cumulative)

- **`T1` (`NUCLEO-H563ZI` `COM18 @ 921600`, `4a2c4491...`):** `0` serial reconnects across the entire `100`-episode (`80,000`-step) `FastRK4` sweep (`uptime_us`: `2,404,279,226 → 3,939,629,350 µs` = `+1,535.35 s` continuous MCU operation with `0` IWDG resets), followed cleanly by `20` `Basilisk 2.12.2` episodes (`16,000` additional hardware steps) via loopback TCP-COBS bridge.
- **`T2-RT` (`Raspberry Pi 5`, `6.12.87+rpt-rpi-v8-rt`):** `vcgencmd get_throttled == throttled=0x0` before and after (`51.0°C`), and **`0` minor / `0` major page faults (`minflt_delta = 0`, `majflt_delta = 0`)** on both `ccr_t2_f32` and `ccr_t2_f64` across all `240` (`192,000`-step) UDP closed-loop episodes.
- *Scope Reminder (`C-12`, `C-15`):* All `E-48` Mode L results measure closed-loop processor-in-the-loop numerical parity and soft-RT / `DWT->CYCCNT` health with emulated sensors and actuators; zero flight-readiness, HIL, or formal WCET claims are made.
