# Target 2 (`T2`) Hardware & OS Setup — `Raspberry Pi 5` (`BCM2712` Linux)

## 1. Official Raspberry Pi Documentation (Verified)

- **SoC & Board (`BCM2712`):** Quad-core 64-bit Arm Cortex-A76 at `2.4 GHz`, `512 KB` L2 per core, `2 MB` shared L3, Gigabit Ethernet, PCIe 2.0 ([Raspberry Pi 5 Product Brief / Docs](https://www.raspberrypi.com/documentation/computers/raspberry-pi-5.html)).
- **Power Supply (`27 W` USB-C PD):** Official `5.1 V / 5 A` (`27 W`) USB-C PD supply ensures full current margin without under-voltage throttling ([Raspberry Pi Power Supply Docs](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#power-supply)).
- **Cooling (`Active Cooler`):** Anodized aluminum heatsink with PWM blower on the dedicated 4-pin fan header ([Raspberry Pi Cooling Docs](https://www.raspberrypi.com/documentation/computers/raspberry-pi-5.html)).
- **Real-Time Kernel (`PREEMPT_RT`):** Supported directly in upstream mainline Linux `6.12+` (`bcm2712_rt_defconfig` / Raspberry Pi OS RT kernel builds).

---

## 2. Verified Network Topology & Windows Host Setup

- **Current Verified Network Paths (`2026-12-13` Session, Confirmed at `HITL #0`; real values stored in untracked `codes/v4/.env.local`):**
  - SSH provisioning link: **`ssh <T2_USER>@<RPI_WLAN_IP>`** (`wlan0`, laptop Wi-Fi `<HOST_WLAN_IP>`).
  - Direct Ethernet link: **`<RPI_ETH_DHCP_IP>/24`** (`eth0` link-local `<RPI_ETH_LINKLOCAL_IP>/16`, MAC `<RPI_ETH_MAC>`, MTU `1500`; Windows PEH Ethernet subnet `<HOST_ETH_SUBNET>` / direct Cat6 link).
  - **Hardware Thermal & Power Confirmation (`HITL #0`):** Researcher confirmed heatsink + PWM fan cooler and sufficient USB-C PSU installed; runtime `vcgencmd get_throttled == 0` guard still enforces validity on every `PREEMPT_RT` test run.
- **Confirmatory Run Policy:**
  - All `V4-P3..P7` confirmatory UDP runs use the **direct Ethernet link (`eth0`, Wi-Fi/BT disabled via `rfkill` / `dtoverlay=disable-wifi,disable-bt`)** with **native Windows Python UDP** on the PEH laptop (`C:\Python314\python.exe`), eliminating WSL2 virtual switch routing variance.
  - Disable NIC Energy-Efficient Ethernet (`EEE`) / power-saving on the Windows Ethernet adapter and add explicit inbound/outbound Windows Firewall rule for Python UDP port `55400`.

---

## 3. Dual Kernel Plan (`Stock` vs. `PREEMPT_RT`) & Dual Numeric Builds

1. **Pinned OS Image:** Record exact Raspberry Pi OS 64-bit Lite image release date, kernel uname (`uname -a`), and image SHA-256 at `V4-P3`.
2. **Two Kernel Configurations:**
   - **(a) Stock (`PREEMPT` / `bcm2712` default):** Baseline desktop/server Linux scheduler reference (descriptive only for `P-H2`).
   - **(b) `PREEMPT_RT` (`Linux 6.12+`):** Official `linux-image-rpi-v8-rt` package if available in apt, or documented reproducible `bcm2712_rt_defconfig` build archived with exact `.config` hash.
3. **Compiler Builds (`gcc -O2 -mcpu=cortex-a76`, same frozen C99 core):**
   - **`ccr_t2_f32`:** `float32` build (direct cross-target parity comparison with `T1 STM32H563`).
   - **`ccr_t2_f64`:** `float64` reference build (direct parity check against `v3` Python `float64` via `P-H6`).
   - *(Optional / Exploratory):* Pure-NumPy + ONNX Runtime (`a10_seed90001_actor.onnx`) timing reference on Cortex-A76.

---

## 4. Real-Time Linux Tuning, Telemetry & Validity Gate

- **Scheduling & Memory Lock:**
  - Dedicated isolated core via kernel cmdline: `isolcpus=3 nohz_full=3 rcu_nocbs=3 irqaffinity=0-2`
  - CPU frequency governor fixed: `cpufreq-set -g performance` (no idle frequency scaling)
  - Thread execution: **`SCHED_FIFO` priority `80`**, **`mlockall(MCL_CURRENT | MCL_FUTURE)`**, periodic loop driven by **`clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, ...)`**.
- **Instrumentation & Validity Rules:**
  - **`CLOCK_MONOTONIC`** measures per-block (`9` stages) and wake-to-command-sent nanoseconds (explicitly classified as **soft real-time measurements**, NOT hard real-time WCET per `C-15`).
  - `getrusage(RUSAGE_SELF)` logs minor & major page faults (must be **`0` / `0`** post-init per `P-H3`).
  - Pre-confirmatory `cyclictest` latency benchmarks (`10^6` periods idle and under `stress-ng` CPU/VM/network load) on both Stock and `PREEMPT_RT` kernels.
  - **`vcgencmd get_throttled` + SoC temperature** logged every run: **any non-zero throttle flag automatically invalidates the run.**
  - Hardware watchdog (`/dev/watchdog`) + mid-episode `SIGKILL`/restart recovery tests (`P-H5`).
