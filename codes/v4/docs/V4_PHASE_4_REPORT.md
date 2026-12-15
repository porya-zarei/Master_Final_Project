# V4 Phase 4 Report — Dual-Target Timing, Memory & Loaded Worst-Case Characterization + `v4-pil-freeze` (`E-47`)

- **Phase:** `V4-P4` (`v4-pil-freeze` milestone, branch `v4`)
- **Experiment ID:** `E-47` (`VALID (DEV, ENGINEERING)`)
- **Targets Under Test:**
  - **`T1` (`NUCLEO-H563ZI`):** `STM32H563ZIT6` Rev Z (`250 MHz` PLL1 from `8 MHz` STLINK-V3EC MCO, `fpv5-sp-d16`, `TZEN=0xC3`, `COM18 @ 921600`, `ccr_v4_t1.bin = 75,632 B`, `bin_sha256: 4a2c4491...`)
  - **`T2-RT` (`Raspberry Pi 5`):** `BCM2712` Cortex-A76 (`2.40 GHz`), `Linux 6.12.87+rpt-rpi-v8-rt #1 SMP PREEMPT_RT` with `isolcpus=3 nohz_full=3 rcu_nocbs=3 irqaffinity=0-2`, `SCHED_FIFO=80`, `mlockall`, direct `eth0` UDP (`<RPI_ETH_LINKLOCAL_IP>:55400` [`ccr_t2_f32`] & `:55401` [`ccr_t2_f64`])
- **Disjoint V4 Seeds:** `70220..70237` (`18` `160 s` / `800`-step closed-loop episodes = `14,400` hardware control steps per target build: `15` `A10_ccr_v3` worst-case probes across `nominal`, `bias_stiction`, `partial_eff`, `combined`, `hard_infeas_probe`, and `combined` w/ `10` `NaN`-injected sensor frames on `seed=70234`; plus `3` paired `A7Z_zero_residual` baselines on `70235..70237`). Zero `test_ID`/`test_OOD`/`stress`/`test_reserve` (`10000..49999`) or quarantined `100..109` seeds were touched; zero edits to `codes/v1/`, `codes/v2/`, or `codes/v3/`.

---

## 1. Executive Summary & `P-H2` / `P-H3` Verification

All pre-declared `V4-P4` pass gates passed across both targets (`overall_pass = true`), establishing the quantitative timing and memory evidence needed to lock `v4-pil-freeze`:

| Criterion | Target / Scope | Pre-Declared Threshold (`RESEARCH_PROTOCOL_V4.md`) | `E-47` Observed Outcome | Status |
|---|---|---|---|---|
| **T1 Step Execution Margin (`P-H2`)** | `T1` (`14,400` steps, `DWT->CYCCNT` — measured target cycle maxima, not formal WCET) | `<= 20%` of `200 ms` (`<= 40.0 ms` / `<= 10,000,000` cyc), `0` IWDG resets | Pooled med **`96,322` cyc (`385.29 µs`)**, max **`96,884` cyc (`387.54 µs` = `0.1938%`, `516.08×` margin)**; `0` IWDG resets (`uptime_us` continuous) | **PASS** |
| **T1 Static Memory (`P-H3`)** | `T1` (`ccr_v4_t1.elf` + `0xA5A5A5A5` stack painting) | `0` heap (`malloc` absent), `0` `__aeabi_d*`, stack HWM `<= 50%` of `16,384 B` (`<= 8,192 B`) | `0` heap, `0` soft-double, stack HWM **`2,840 / 16,384 B` (`17.33%`)**; flash `75,632 B`, SRAM `.data+.bss+stack = 22,240 B` | **PASS** |
| **T2-RT Loaded OS Latency (`P-H2`)** | `T2-RT` CPU 3 (`cyclictest`, `1,000,000 × 200 µs` under `stress-ng` CPUs `0-2`) | `0` period deadline misses `> 40,000 µs` across `>= 10^6` periods; `throttled=0x0` | **`p50 = 1 µs`, `p95 = 7 µs`, `p99 = 11 µs`, `p99.9 = 16 µs`, `Avg = 2 µs`, `Max = 83 µs`**, **`0` overflows `> 500 µs`**, **`0` misses `> 40 ms`**, `throttled=0x0` (`49.9°C`) | **PASS** |
| **T2-RT Loaded Controller (`P-H2`)** | `T2-RT` `ccr_t2_f32` & `ccr_t2_f64` (`14,400` steps each under `stress-ng`, soft-RT `CLOCK_MONOTONIC`) | `max_step_us <= 40,000 µs` & `max_rx_to_tx_us <= 40,000 µs`; `throttled=0x0` | `f32`: step max **`94.222 µs`** (`0.0471%`, `2,122.6×`), `rx→tx` max `263 µs`; `f64`: step max **`105.871 µs`** (`0.0529%`, `1,889.1×`), `rx→tx` max `305 µs`; `throttled=0x0` (`<= 64.4°C`) | **PASS** |
| **T2-RT Memory Lock (`P-H3`)** | `T2-RT` (`mlockall(MCL_CURRENT \| MCL_FUTURE)` + `getrusage`) | `0` minor and `0` major page faults post-init across all episodes | **`0 / 0`** minor/major page faults across all `36` loaded episodes (`f32` & `f64`) | **PASS** |
| **NaN/Inf Guard & Mode Coverage** | `T1`, `T2-RT f32`, `T2-RT f64` (`seed=70234` `10` NaN steps + `70220..70237`) | `100%` finite actuator outputs & full `M0..M4` transition coverage | **`10/10`** NaN steps finite (`100%` finite across all `43,200` steps); all `5` modes `{"0","1","2","3","4"}` exercised identically | **PASS** |

*Claims Notice (`C-12`, `C-15`):* `T1` `DWT->CYCCNT` values are **measured target cycle maxima** across exercised worst-case paths (not a static abstract-interpretation formal WCET proof). `T2` Linux `CLOCK_MONOTONIC` timings are **soft real-time measurements**. Initial `T1` hardware capture (`18` episodes) completed in `~257 s` (`0` reconnects); initial `T2-RT f32` capture completed in `~171 s` (followed by SSH session recovery fix over `eth0`); `T2-RT f64` capture completed in `171.97 s`; `10^6`-cycle loaded `cyclictest` completed in `207 s` (`~3m27s`).

---

## 2. Target 1 (`NUCLEO-H563ZI`, `250 MHz`) Cycle Profile & Memory

### 2.1 `DWT->CYCCNT` 9-Block Breakdown (`14,400` Steps, `A10` vs `A7Z`)

| Control Block | `A10_ccr_v3` p50 (cyc / µs) | `A10_ccr_v3` p99 (cyc / µs) | `A10_ccr_v3` Max (cyc / µs) | `A7Z_zero_residual` p50 (cyc / µs) | `A7Z_zero_residual` Max (cyc / µs) |
|---|---:|---:|---:|---:|---:|
| **`MEKF`** | `19,405.0 / 77.620` | `19,512.0 / 78.048` | `19,703 / 78.812` | `19,355.0 / 77.420` | `19,446 / 77.784` |
| **`RLS`** | `3,942.0 / 15.768` | `4,047.0 / 16.188` | `4,147 / 16.588` | `3,950.0 / 15.800` | `4,103 / 16.412` |
| **`LVLH_ESO`** | `1,999.0 / 7.996` | `2,102.0 / 8.408` | `2,179 / 8.716` | `1,999.0 / 7.996` | `2,101 / 8.404` |
| **`LQR_Latch`** | `2,936.0 / 11.744` | `3,065.0 / 12.260` | `3,365 / 13.460` | `2,936.0 / 11.744` | `3,137 / 12.548` |
| **`Symptoms`** | `5,114.0 / 20.456` | `5,190.0 / 20.760` | `5,363 / 21.452` | `5,121.0 / 20.484` | `5,336 / 21.344` |
| **`Supervisor_M3`** | `416.0 / 1.664` | `449.0 / 1.796` | `514 / 2.056` | `374.0 / 1.496` | `441 / 1.764` |
| **`Actor_Gate`** | `59,377.0 / 237.508` | `59,490.0 / 237.960` | `59,687 / 238.748` | `1,971.0 / 7.884` | `2,064 / 8.256` |
| **`Allocator`** | `3,258.0 / 13.032` | `3,402.0 / 13.608` | `3,467 / 13.868` | `3,170.0 / 12.680` | `3,343 / 13.372` |
| **`Total ccr_v4_step()`** | **`96,365.0 / 385.460`** | **`96,708.0 / 386.832`** | **`96,884 / 387.536`** | **`38,816.5 / 155.266`** | **`39,165 / 156.660`** |

- **RL Residual Compute Overhead on Cortex-M33 (`250 MHz`):** Enabling the `24 → 64 → 64 → 3` actor MLP + gate (`A10` minus `A7Z` median total) adds **`57,548.5` cycles (`230.194 µs`)** per step, keeping total `ccr_v4_step()` execution at `0.1938%` of the `200 ms` `5 Hz` period (**`516.08×`** cycle-to-period margin).
- **Handler Turnaround & Static Footprint:** End-to-end `T1` frame handler latency (`rx_to_tx_max_us`) peaked at `534 µs` (`0.534 ms`); MCU uptime stayed continuous (`540,823,700 → 540,829,281 µs` on continuity verification; `0` IWDG resets, `0` serial reconnects, `0` CRC errors). Static footprint from `elf_gates_report.json`: `.text = 48,092 B`, `.rodata = 26,828 B`, `.data = 104 B`, `.bss = 5,752 B`, `._user_heap_stack = 16,384 B`, observed stack HWM **`2,840 B` (`17.33%`)**.

---

## 3. Target 2 (`Raspberry Pi 5` `PREEMPT_RT`) Loaded Latency & Soft Real-Time Profile

### 3.1 `1,000,000`-Period Loaded `cyclictest` (`cyclictest_rt_loaded_1M.txt`)

Executed pinned to isolated CPU `3` (`SCHED_FIFO` prio `80`, `200 µs` period, `mlockall`, `2.40 GHz` `performance` governor) under concurrent `taskset -c 0-2 stress-ng --cpu 3 --vm 2 --vm-bytes 512M --io 2 --sock 2`:

- **`E-46` Idle `PREEMPT_RT` Reference (`100k × 1 ms`):** `Min 1 µs`, `Avg 1 µs`, `Max 6 µs`
- **`E-47` Loaded `PREEMPT_RT` (`1,000,000 × 200 µs`):** **`Min 1 µs` | `p50 1 µs` (`62.41%` @ `1 µs`) | `p95 7 µs` | `p99 11 µs` | `p99.9 16 µs` | `Avg 2 µs` | `Max 83 µs`** | Overflows `> 500 µs`: **`0`** | Misses `> 40 ms`: **`0`** | `vcgencmd get_throttled = throttled=0x0` (`49.9–51.6°C`).

### 3.2 Loaded `ccr_t2_f32` vs. `ccr_t2_f64` Block Timing (`14,400` Steps Each Under `stress-ng`)

| Target Build (Soft-RT `CLOCK_MONOTONIC`) | Subset | `Total` p50 (µs) | `Total` p95 (µs) | `Total` p99 (µs) | `Total` Max (µs) | `%` of `200 ms` (`Margin`) | Max `rx→tx` (µs) | Page Faults | Max Temp / Throttle |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| **`ccr_t2_f32` (`:55400`)** | Pooled (`14,400`) | `24.982` | `50.833` | `61.889` | **`94.222`** | `0.0471%` (`2,122.6×`) | `263` | `0 / 0` | `64.4°C` / `0x0` |
| **`ccr_t2_f32` (`:55400`)** | `A10_ccr_v3` | `25.907` | `52.296` | `62.964` | `94.222` | `0.0471%` | — | `0 / 0` | `64.4°C` / `0x0` |
| **`ccr_t2_f32` (`:55400`)** | `A7Z_zero_residual` | `19.268` | `36.395` | `42.207` | `62.204` | `0.0311%` | — | `0 / 0` | `64.4°C` / `0x0` |
| **`ccr_t2_f64` (`:55401`)** | Pooled (`14,400`) | `27.630` | `61.095` | `77.926` | **`105.871`** | `0.0529%` (`1,889.1×`) | `305` | `0 / 0` | `62.8°C` / `0x0` |
| **`ccr_t2_f64` (`:55401`)** | `A10_ccr_v3` | `29.130` | `63.001` | `78.946` | `105.871` | `0.0529%` | — | `0 / 0` | `62.8°C` / `0x0` |
| **`ccr_t2_f64` (`:55401`)** | `A7Z_zero_residual` | `20.454` | `40.964` | `47.372` | `64.778` | `0.0324%` | — | `0 / 0` | `62.8°C` / `0x0` |

- **RL Residual Compute Overhead on Cortex-A76 (`2.40 GHz`, loaded):** `+6.639 µs` (`f32`) and `+8.676 µs` (`f64`) at median. Under `stress-ng` memory/bus contention across cores `0-2`, L3/DRAM contention shifts `ccr_t2_f32` `A10` median/max from `9.759 / 23.037 µs` (`E-46` idle) to `25.907 / 94.222 µs` (`E-47` loaded) — still `> 2,100×` faster than the `200 ms` `5 Hz` control period with **`0 / 0`** minor/major page faults.

---

## 4. Behavioral, `NaN`-Guard & Cross-Target Trajectory Concordance (`70220..70237`)

Across all `18` closed-loop scenarios on all three target configurations (`T1 f32`, `T2-RT f32`, `T2-RT f64`):
- **Supervisor Mode Coverage & `M3` Exactness:** All `5` discrete supervisor states (`M0..M4`) triggered on worst-case `combined` and `hard_infeas_probe` seeds; first `M3` trigger step (`m3_step`) matched **100% identically (`ΔM3 = 0` steps)** across `T1 f32`, `T2-RT f32`, and `T2-RT f64` (`70229: 263`, `70230: 256`, `70231: 262`, `70232: 477`, `70234: 50`, `70236: 245`).
- **`LoC` Concordance:** **`18 / 18` (`100%`)** exact agreement across all three targets (`hard_infeas_a10_0` `seed=70232` w/ `234` infeasible steps triggered `LoC = True` at `28.727°` on all three; all other `17/18` scenarios recovered cleanly with `0.023°–0.154°` RMS).
- **`NaN` Sensor Injection (`seed=70234`, `10` steps):** All `10/10` injected `NaN` star-tracker + gyro frames triggered immediate `M3` fallback (`m3_step=50`), returned **`100%` finite (`NaN`-free)** wheel/MTQ outputs on all three target builds, and recovered smoothly (`0.1542°` RMS).

---

## 5. `v4-pil-freeze` Sealed Manifest (`P4_SEALED_MANIFEST.json`)

[`P4_SEALED_MANIFEST.json`](../P4_SEALED_MANIFEST.json) (`SHA-256: 23c47b0093a2e9b4f1b84c8fd1ac00395a26c3519445ec38444c11d2036e83f0`) freezes `33` source/binary/protocol files (plus runtime RPi 5 binary hashes and kernel config `dbac7d00...`) with **zero changes to `P-H1..P-H6` margins**. Pre-registered confirmatory execution can now proceed autonomously across **`V4-P5` (`71000..72999`)**, **`V4-P6` (`73000..74999`)**, **`V4-P7` (`75000..76999`)**, and **`V4-P8`** (`D-38`).
