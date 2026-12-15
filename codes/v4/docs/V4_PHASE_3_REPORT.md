# V4 Phase 3 Report — Target 2 (`Raspberry Pi 5`) Dual-Kernel & Dual-Precision Bring-Up (`E-46`)

- **Phase:** `V4-P3` (Branch `v4`)
- **Experiment ID:** `E-46` (`VALID (DEV, ENGINEERING)`)
- **Target Hardware:** `Raspberry Pi 5` (`BCM2712` quad Arm Cortex-A76 @ `2.4 GHz`, `7.9 GiB` RAM, Active Cooler heatsink + PWM fan, `27 W` USB-C PD PSU)
- **Host Link:** Direct Gigabit Ethernet `eth0` (`<RPI_ETH_LINKLOCAL_IP>/16` UDP `55400` [`ccr_t2_f32`] / `55401` [`ccr_t2_f64`]); SSH provisioning via `wlan0` (`<RPI_WLAN_IP>`) / `eth0`
- **Seed Scope:** `val` golden seeds `8760..8809` (`50` `E-43` C4 cases) + fresh `V4-P3` dev seeds `70210..70219` (`20` open-loop `f32`, `10` closed-loop `f32`, `10` closed-loop `f64` UDP, `5` pure-`f64` on-target parity). Zero `test_ID`/`test_OOD`/`stress`/`test_reserve` (`10000..49999`) or quarantined `100..109` seeds were touched. Zero edits to `codes/v1/`, `codes/v2/`, or `codes/v3/`.

---

## 1. Executive Summary

`V4-P3` brought up the frozen CCR v3 controller (`seed_90001` weights) natively on `Raspberry Pi 5` in both single precision (`ccr_t2_f32`) and double precision (`ccr_t2_f64` + pure-`f64` parity harness `test_t2_f64_parity`), across both the Stock Raspberry Pi OS kernel and the official `PREEMPT_RT` kernel with core isolation (`isolcpus=3`):

- **Dual-Kernel Real-Time Determinism (`cyclictest`, `100k` × `1 ms` on CPU `3`):** Stock `6.12.75+rpt-rpi-2712` measured `Min: 1 µs, Avg: 1 µs, Max: 7 µs`; `PREEMPT_RT` `6.12.87+rpt-rpi-v8-rt` with `isolcpus=3 nohz_full=3 rcu_nocbs=3 irqaffinity=0-2` measured **`Min: 1 µs, Avg: 1 µs, Max: 6 µs`**.
- **Soft Real-Time Compute Timing & Memory (`P-H2`, `P-H3`):** Executed with `SCHED_FIFO` priority `80`, `sched_setaffinity(CPU 3)`, `mlockall(MCL_CURRENT | MCL_FUTURE)`, and `performance` governor (`2.4 GHz`):
  - **Stock (`56,000` steps):** median `9.722 µs`, p99 `11.277 µs`, max **`22.648 µs`** (`0.0113%` of `200 ms`, **`8,830.8×` margin**), **`0 / 0`** minor/major page faults post-init.
  - **`PREEMPT_RT` (`56,000` steps):** median `9.759 µs`, p99 `12.112 µs`, max **`23.037 µs`** (`0.0115%` of `200 ms`, **`8,681.7×` margin**), **`0 / 0`** minor/major page faults post-init.
  - All Linux `CLOCK_MONOTONIC` timings are classified strictly as **soft real-time measurements**, not formal hard real-time WCET bounds (`C-12`, `C-15`).
- **Thermal & Power Integrity:** `vcgencmd get_throttled == throttled=0x0` before and after every run; SoC temperatures stayed within `49.9–53.4°C`.
- **Golden Parity & Cross-Target / Pure-`f64` Verification (`P-H1`, `P-H6`):**
  - `70/70` (`56,000` steps) open-loop `f32` golden replay vs Host `C99 f32` passed (`max |Δrw| = 4.873e-06 N·m`, `max |Δmtq| = 3.549e-04 A·m²`, `max |Δτ_rl| = 2.305e-08 N·m`, `0` mode mismatches, `0` outliers). Cross-target `T2 f32` vs `T1 f32` (`E-45` on `8760..8809`) triangle-inequality upper bound on `|Δrw|`: **`9.332e-06 N·m`**.
  - `10/10` closed-loop `f32` `Mode L` smoke (`70210..70214`): median `|ΔRMS| = 1.079e-05°`, max `1.818e-05°`, `10/10` LoC agree.
  - `10/10` closed-loop `f64` UDP `Mode L` smoke (`70210..70214`): median `|ΔRMS| = 8.858e-08°`, max `4.338e-07°`, `10/10` LoC agree.
  - `5/5` (`4,000` steps, `70210..70214` × `A10`) pure-`float64` on-target parity vs Python `CCRController("float64")`: **`max |Δrw| = 6.835e-13 N·m`**, `max |Δmtq| = 2.220e-16 A·m²`, `max |Δτ_rl| = 5.585e-15 N·m`, `0` mode mismatches (**`P-H6` PASS**).

---

## 2. Environment Provenance, Kernel Configurations & Build Digests

### 2.1 Dual Kernel & System Configuration (`t2_env_stock.json`, `t2_env_rt.json`)

| Item | Stock Baseline (`V4-P3` Part 1) | `PREEMPT_RT` Configuration (`V4-P3` Part 2) |
|---|---|---|
| OS Release | Debian GNU/Linux `12` (`bookworm`, `aarch64`) | Debian GNU/Linux `12` (`bookworm`, `aarch64`) |
| `uname -a` | `6.12.75+rpt-rpi-2712 #1 SMP PREEMPT` (`2026-03-11`) | `6.12.87+rpt-rpi-v8-rt #1 SMP PREEMPT_RT` (`2026-05-12`) |
| Boot Kernel Image | `kernel_2712.img` (default) | `/boot/firmware/kernel=kernel8_rt.img` + `initramfs8_rt` |
| Kernel Config SHA-256 | `2620d37298006bbba534e68dff54e47bb3ff705fd756ca3d08ea53137a7633ba` | `dbac7d0089985c0bca36ab183135d7a188a186dd9ba96242472bcb8e4e9f7488` |
| CPU Isolation (`cmdline.txt`) | None | `isolcpus=3 nohz_full=3 rcu_nocbs=3 irqaffinity=0-2` (`isolated=3`) |
| Governor / Arm Clock | `performance` / `2.400 GHz` (`arm_boost=1`) | `performance` / `2.400 GHz` (`arm_boost=1`) |
| Compiler (`aarch64`) | `gcc (Debian 12.2.0-14+deb12u1) 12.2.0` (`-O2 -mcpu=cortex-a76`) | Same |
| `cyclictest` (`100k × 1 ms`, CPU 3) | `Min: 1 µs, Avg: 1 µs, Max: 7 µs` | `Min: 1 µs, Avg: 1 µs, Max: 6 µs` |
| `vcgencmd get_throttled` | `throttled=0x0` (pre & post) | `throttled=0x0` (pre & post) |
| Thermal Range (SoC) | `49.9–52.9°C` | `51.0–53.4°C` |

### 2.2 Binary & Weight Manifest Digests

| Artifact | Binary / Header SHA-256 | Weights Manifest SHA-256 | `HELLO` RT Mask | UDP Heartbeat Mean RTT (`eth0`) |
|---|---|---|---|---|
| `ccr_t2_f32` (`port 55400`) | `54ff493f12fbd692be067d2cff38aa10d58539df7996b275f409ed185b0558e4` | `9488a11252532cfa2e84c282c48512f1ccfa0a3dc60c68ee253235e69c689651` | `0x7` (`aff+fifo80+mlock`) | `730.0 µs` (`stock`) / `573.19 µs` (`rt`) |
| `ccr_t2_f64` (`port 55401`) | `754c395e5b4e1c4109f372f45ee80f81a3e79fedfb548e8180ced33ea96b4812` | `06dbd56fc29690e4b42c0f52fa5601171839e55f320b5e9a3c8ed26d010bb907` | `0x7` (`aff+fifo80+mlock`) | `780.17 µs` (`stock`) / `525.21 µs` (`rt`) |
| `test_t2_f64_parity` | `9727bc8300a470204ccb3cc879bb9932b9e32c43a78e978148f9fba4c14a8c4c` | `06dbd56fc29690e4b42c0f52fa5601171839e55f320b5e9a3c8ed26d010bb907` | N/A (local binary) | N/A |

*Network provisioning note:* RPi 5 `eth0` has direct Gigabit carrier (`1000 Mbps`, `<RPI_ETH_LINKLOCAL_IP>/16` + `<RPI_ETH_DHCP_IP>/24`); during provisioning on Bookworm, the stale static `default via <HOST_ETH_GW> dev eth0 metric 100` black-holed `wlan0` internet HTTP traffic until deleted, and `.deb` packages for `linux-image-6.12.87+rpt-rpi-v8-rt`, `rt-tests`, and `stress-ng` were fetched with verified MD5 digests (`16` packages, `114.31 MB`) and installed via `apt-get install --no-download`.

---

## 3. `E-46` Experimental Results

### 3.1 Open-Loop `f32` Golden Parity (`70` Episodes, `56,000` Steps vs Host `C99 f32`)

Both Stock and `PREEMPT_RT` kernels produced bit-identical control outputs against Host `C99 f32` (`ccr_v4_sil_server`):

| Quantity | Observed Max (`stock` & `rt`) | Threshold (`PIL_TOLERANCES.md`) | Status |
|---|---:|---:|---|
| `|Δτ_rw|` | `4.8727e-06 N·m` | `<= 1.0e-4 N·m` | **PASS (`70/70`)** |
| `|Δm_mtq|` | `3.5489e-04 A·m²` | `<= 2.0e-2 A·m²` | **PASS (`70/70`)** |
| `|Δτ_rl_gated|` | `2.3050e-08 N·m` | `<= 1.0e-4 N·m` | **PASS (`70/70`)** |
| `|Δτ_body|` | `5.5094e-06 N·m` | `<= 1.0e-5 N·m` | **PASS (`70/70`)** |
| `T2 f32` vs `T1 f32` (`8760..8809`) RW bound (`P-H6`) | `9.3323e-06 N·m` | `<= 1.0e-4 N·m` | **PASS** |
| Mode mismatches / Outlier steps | `0` / `0` | `<= 1` consec step | **PASS (`0`)** |
| Post-init page faults (`minflt` / `majflt`, `P-H3`) | `0` / `0` | `0` / `0` | **PASS** |

### 3.2 Soft Real-Time Per-Block Timing Breakdown (`ccr_t2_f32`, `CLOCK_MONOTONIC`, `56,000` Samples)

*Classification: All entries below are Linux `CLOCK_MONOTONIC` soft real-time execution times on `BCM2712` Cortex-A76 (`2.4 GHz`, `SCHED_FIFO=80`, `mlockall`), NOT formal WCET.*

| Block | Stock Med (µs) | Stock p99 (µs) | Stock Max (µs) | `PREEMPT_RT` Med (µs) | `PREEMPT_RT` p99 (µs) | `PREEMPT_RT` Max (µs) | RT `%` of `200 ms` |
|---|---:|---:|---:|---:|---:|---:|---:|
| `MEKF` | `1.926` | `2.371` | `9.204` | `1.982` | `2.629` | `8.592` | `0.0043%` |
| `RLS` | `0.371` | `0.556` | `4.703` | `0.352` | `0.630` | `4.982` | `0.0025%` |
| `LVLH_ESO` | `0.241` | `0.352` | `5.167` | `0.241` | `0.444` | `2.870` | `0.0014%` |
| `LQR_Latch` | `0.351` | `0.463` | `4.593` | `0.351` | `0.574` | `3.741` | `0.0019%` |
| `Symptoms` | `0.574` | `0.907` | `6.074` | `0.556` | `0.944` | `3.352` | `0.0017%` |
| `Supervisor_M3` | `0.074` | `0.148` | `0.833` | `0.056` | `0.167` | `2.519` | `0.0013%` |
| `Actor_Gate` | `5.833` | `6.055` | `13.056` | `5.852` | `6.443` | `10.667` | `0.0053%` |
| `Allocator` | `0.333` | `0.500` | `5.334` | `0.351` | `0.629` | `4.723` | `0.0024%` |
| **`Total` (`P-H2`)** | **`9.722`** | **`11.277`** | **`22.648`** | **`9.759`** | **`12.112`** | **`23.037`** | **`0.0115%`** |

### 3.3 Closed-Loop `Mode L` Smoke (`f32` & `f64` UDP) & Pure-`f64` On-Target Parity (`70210..70214`)

- **Closed-Loop `ccr_t2_f32` vs Python `float32` (`10` eps, `stock` & `rt`):** median `|ΔRMS| = 1.0791e-05°`, max `1.8183e-05°`, `10/10` LoC agree (`M3 = 267` exact on `seed 70213`), `0` dropped/corrupted packets (`P-H1` PASS).
- **Closed-Loop `ccr_t2_f64` vs Python `float64` over `ICD_V4` UDP (`10` eps, `stock` & `rt`):** median `|ΔRMS| = 8.8581e-08°`, max `4.3377e-07°`, `10/10` LoC agree (`M3 = 267` exact on `seed 70213`), `0` dropped/corrupted packets (`P-H1` PASS; tiny sub-`5e-7°` delta comes solely from `float32` wire serialization in `ICD_V4`).
- **Pure-`float64` On-Target `test_t2_f64_parity` vs Python `CCRController("float64")` (`5` eps, `4,000` steps on RPi 5):**

| Seed | Stratum | `max |Δτ_rw|` (N·m) | `max |Δm_mtq|` (A·m²) | `max |Δτ_rl|` (N·m) | Mode Mismatch Steps | `P-H6` Pass |
|---:|---|---:|---:|---:|---:|---|
| `70210` | `nominal` | `1.641e-13` | `2.220e-16` | `3.473e-15` | `0` | **PASS** |
| `70211` | `bias_stiction` | `6.835e-13` | `0.000e+00` | `5.585e-15` | `0` | **PASS** |
| `70212` | `partial_eff` | `3.623e-13` | `0.000e+00` | `3.989e-15` | `0` | **PASS** |
| `70213` | `combined` | `3.490e-13` | `0.000e+00` | `4.801e-15` | `0` | **PASS** |
| `70214` | `mismatch` | `2.443e-13` | `2.220e-16` | `4.074e-15` | `0` | **PASS** |

---

## 4. Artifacts Produced & Next Phase

- `float64` Controller & Weights Export: [`codes/v4/icd/ccr_controller_v4_f64.{h,c}`](../icd/ccr_controller_v4_f64.h), [`codes/v4/scripts/export_weights_c_header.py`](../scripts/export_weights_c_header.py), [`codes/v4/targets/rpi5/ccr_weights_f64.h`](../targets/rpi5/ccr_weights_f64.h), [`codes/v4/peh/icd_v4.py`](../peh/icd_v4.py) (`expected_f64_weights_sha256`), [`codes/v4/peh/runner.py`](../peh/runner.py)
- Target 2 Implementation & Deployment: [`codes/v4/targets/rpi5/`](../targets/rpi5/) (`ccr_t2_server.c`, `test_t2_f64_parity.c`, `Makefile`, `deploy_and_setup_t2.py`)
- Runner & Evidence: [`codes/v4/scripts/run_e46_t2_golden_replay.py`](../scripts/run_e46_t2_golden_replay.py), [`codes/v4/experiments/E046_t2_bringup_golden/`](../experiments/E046_t2_bringup_golden/) (`e46_summary.json`, `e46_report.md`, `t2_env_{stock,rt}.json`, `cyclictest_{stock,rt}.txt`, `e46_{stock,rt}_*`)

**Next Phase (`V4-P4`):** Execute loaded timing/memory characterization (`T1` worst-case `M1..M4`/allocation paths + `T2` `PREEMPT_RT` under `stress-ng` CPU/VM/network load) and issue **`HITL Gate #1`** -> `v4-pil-freeze` before confirmatory `Mode L` (`V4-P5`) and `Mode RT` (`V4-P6`).
