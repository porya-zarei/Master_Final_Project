# Hardware Bill of Materials (`HARDWARE_BOM.md` — Estimates Only)

**Note:** Estimates only; the researcher verifies hardware status and purchases any missing accessories. *Do NOT claim any item as purchased/present unless confirmed by the researcher.*

## 1. Confirmed Connected on Bench (`2026-12-13` Session)

| Item | Specification & Role | Host Connection Verified |
|---|---|---|
| **T1: STMicroelectronics `NUCLEO-H563ZI`** | `STM32H563ZIT6` (Arm Cortex-M33 up to `250 MHz`, single-precision FPU `fpv5-sp-d16`, `2 MB` flash, `640 KB` SRAM, onboard `STLINK-V3EC` VCP) | Connected via USB (`COM18`, `USB\VID_0483&PID_374E`, detected by `STM32_Programmer_CLI v2.23.0`). |
| **T2: Raspberry Pi 5** | `BCM2712` (Quad Arm Cortex-A76, Linux SBC) | Reachable on `<WLAN_IF>` (`<RPI_WLAN_IP>`) & direct `<ETH_IF>` (`<RPI_ETH_SUBNET>`); heatsink + fan cooler & PSU **confirmed (`HITL #0`)**. |

---

## 2. Accessories Status (`HITL #0` Confirmed vs. Optional)

| Category | Item | Estimated Cost (USD) | Needed By | Status |
|---|---|---:|---|---|
| **T2 Power & Thermal** | **PSU + Heatsink-with-Fan Cooler** | `$0` *(on hand)* | `V4-P3` / `P4` | **Confirmed present (`HITL #0`);** runtime `vcgencmd get_throttled == 0` still logged on every run. |
| **T2 Storage** | **microSD Card (`>= 32 GB`)** *(+ optional 2nd card to swap stock vs `PREEMPT_RT` cleanly)* | `$0 – $15` | `V4-P3` | Booted Linux OS already running on RPi 5; verify A2 capacity or keep separate backup image before `PREEMPT_RT` flash. |
| **T2 Wired Link** | **Cat6 Ethernet Patch Cable** (`1–2 m`) *(+ USB-Ethernet adapter if laptop RJ45 absent; researcher laptop already shows direct Ethernet link)* | `$5 – $10` | `V4-P3` | Low-jitter direct laptop↔RPi 5 UDP link (`Wi-Fi` disabled on RPi during runs). *Verified active!* |
| **T1 USB Link** | **USB-C Data Cable** (full data lines, non-charging-only) | `$5 – $10` | `V4-P2` | Currently connected and enumerating `COM18` (`ST-LINK VCP`). *Verified!* |
| **Optional Lab Gear** | **USB-C Inline Power Meter** *(e.g., FNB58 / UM25C)* or **Logic Analyzer** *(e.g., Saleae / DSLogic)* | `$20 – $60` | `V4-P4` / `P8` | Optional only: independent GPIO pulse timing verification & V4-P8 power comparison table (`not required` for pass/fail). |
