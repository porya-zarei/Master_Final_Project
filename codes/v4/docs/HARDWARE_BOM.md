# Hardware Bill of Materials (`HARDWARE_BOM.md` — Estimates Only)

**Note:** Estimates only; the researcher verifies hardware status and purchases any missing accessories. *Do NOT claim any item as purchased/present unless confirmed by the researcher.*

## 1. Confirmed Connected on Bench (`2026-12-13` Session)

| Item | Specification & Role | Host Connection Verified |
|---|---|---|
| **T1: STMicroelectronics `NUCLEO-H563ZI`** | `STM32H563ZIT6` (Arm Cortex-M33 up to `250 MHz`, single-precision FPU `fpv5-sp-d16`, `2 MB` flash, `640 KB` SRAM, onboard `STLINK-V3EC` VCP) | Connected via USB (`COM18`, `USB\VID_0483&PID_374E`, detected by `STM32_Programmer_CLI v2.23.0`). |
| **T2: Raspberry Pi 5** | `BCM2712` (Quad Arm Cortex-A76, Linux SBC) | Reachable on network (`ssh spaceomid@192.168.9.208`); direct Ethernet interface configured on laptop (`192.168.100.1`). |

---

## 2. Required & Recommended Accessories (Awaiting Researcher Confirmation)

| Category | Item | Estimated Cost (USD) | Needed By | Status / Researcher Check Required |
|---|---|---:|---|---|
| **T2 Power *(Critical)*** | **Official Raspberry Pi 27 W USB-C PD PSU** (`5.1 V / 5 A`) | `$12 – $15` | `V4-P3` | Prevent under-voltage flags (`vcgencmd get_throttled`) during `PREEMPT_RT` + `stress-ng` runs. *Confirm present?* |
| **T2 Thermal *(Required by Protocol)*** | **Official Raspberry Pi 5 Active Cooler** (anodized heatsink + 4-pin PWM fan) | `$5 – $8` | `V4-P3` / `P4` | Any thermal throttle invalidates `P-H2` timing runs. *Confirm installed?* |
| **T2 Storage** | **microSD Card (A2-rated, `>= 32 GB`)** (or `2` cards to swap stock vs `PREEMPT_RT` clean images) | `$8 – $15` | `V4-P3` | Dedicated pinned 64-bit RPi OS image (keeps test environment clean & reproducible). *Confirm capacity/rating?* |
| **T2 Wired Link** | **Cat6 Ethernet Patch Cable** (`1–2 m`) *(+ USB-Ethernet adapter if laptop RJ45 absent; researcher laptop already shows direct Ethernet link)* | `$5 – $10` | `V4-P3` | Low-jitter direct laptop↔RPi 5 UDP link (`Wi-Fi` disabled on RPi during runs). *Verified active!* |
| **T1 USB Link** | **USB-C Data Cable** (full data lines, non-charging-only) | `$5 – $10` | `V4-P2` | Currently connected and enumerating `COM18` (`ST-LINK VCP`). *Verified!* |
| **Optional Lab Gear** | **USB-C Inline Power Meter** *(e.g., FNB58 / UM25C)* or **Logic Analyzer** *(e.g., Saleae / DSLogic)* | `$20 – $60` | `V4-P4` / `P8` | Optional only: independent GPIO pulse timing verification & V4-P8 power comparison table (`not required` for pass/fail). |
