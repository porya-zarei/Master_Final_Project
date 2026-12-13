# Target 1 (`T1`) Hardware & Build Setup — `NUCLEO-H563ZI` (`STM32H563ZIT6`)

## 1. Official STMicroelectronics Documentation (Verified)

- **Datasheet (`DS14258`):** *STM32H562xx and STM32H563xx Datasheet* — Arm Cortex-M33 up to `250 MHz`, single-precision FPU (`fpv5-sp-d16`), `2 MB` dual-bank ECC Flash, `640 KB` SRAM, LQFP144 ([ST STM32H563 Documentation Portal](https://www.st.com/en/microcontrollers-microprocessors/stm32h563-573.html)).
- **Reference Manual (`RM0481`):** *STM32H563/H573 and STM32H562 Reference Manual* — RCC clock tree (`250 MHz` `SYSCLK`), `ICACHE`, `TZEN` option bytes, `USART3` DMA, `TIM`, `IWDG` ([ST STM32H563 Portal](https://www.st.com/en/microcontrollers-microprocessors/stm32h563-573.html)).
- **Board Manual (`UM3115`):** *STM32H5 Nucleo-144 Board (MB1404) User Manual* — onboard `STLINK-V3EC` Virtual COM Port routed to **`USART3` (`PD8` TX / `PD9` RX)** over USB-C ([ST NUCLEO-H563ZI Product Page](https://www.st.com/en/evaluation-tools/nucleo-h563zi.html)).

---

## 2. Verified Host Hardware & Local Toolchains (`2026-12-13` Recon)

- **Connected Hardware:** `NUCLEO-H563ZI` detected on USB (`USB\VID_0483&PID_374E`, Windows VCP **`COM18`**).
- **Verified Local Tools (already installed on host):**
  - `STM32_Programmer_CLI.exe` **`v2.23.0`** at `D:\Apps\STMicroelectronics\STM32Cube\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe`
  - **xPack GNU Arm Embedded Toolchain `arm-none-eabi-gcc.exe` `12.3.1` (`20230626`)** at `C:\Users\ASUS\.platformio\packages\toolchain-gccarmnoneeabi\bin\`
  - **PlatformIO Core `6.2.0`** at `C:\Users\ASUS\.platformio\penv\Scripts\pio.exe` (`framework-cmsis` installed)
  - Build & Python tools: `cmake`, `ninja`, `pyocd`, `pyserial` (`v4` PEH uses native Windows Python + `pyserial` directly over `COM18`, avoiding `usbipd-win` USB passthrough jitter).

---

## 3. Recommended Build Architecture: Headless CMake + Pinned STM32CubeH5 vs. PlatformIO

| Criterion | **Headless CMake + Pinned STM32CubeH5 *(Recommended)*** | **PlatformIO CLI (`pio`)** |
|---|---|---|
| **Compiler Reuse** | Uses exact installed `xPack arm-none-eabi-gcc 12.3.1` directly via toolchain file | Same `xPack` compiler wrapped by Python SCons scripts |
| **Option Bytes / `TZEN=0` / CubeMX `.ioc`** | Native `.ioc` archive + first-class ST startup/linker scripts matching `RM0481`/`UM3115` `250 MHz` + `ICACHE` + `TZEN=0` | `ststm32` PlatformIO often lags recent STM32H5 series HAL updates and overrides custom linker/startup scripts |
| **Hard Compiler Flags & `.map` Audit** | Exact flag control + zero-effort custom `add_custom_command` failing build if `arm-none-eabi-nm` sees any `__aeabi_d*` soft-double helper | Requires `extra_scripts.py` hooks to strip defaults and inject post-link symbol gates |
| **Thesis Reproducibility** | Explicit SHA-256 pinned toolchain, CubeH5 tag, `.ioc`, `.map`, and `flash_and_verify.py` calling `STM32_Programmer_CLI v2.23.0` | Couples build to PlatformIO package manager state |

**Approved at `V4 HITL #0` (`2026-12-13`):** Researcher approved **headless CMake + Ninja + pinned `STM32CubeH5`**, invoking the **already-installed `xPack arm-none-eabi-gcc 12.3.1`** (`C:\Users\ASUS\.platformio\packages\toolchain-gccarmnoneeabi\bin`) and **`STM32_Programmer_CLI v2.23.0`** — giving deterministic CubeMX `.ioc`/HAL provenance without redundant compiler downloads.

---

## 4. Mandatory Build, Configuration & Instrumentation Contract

1. **Compiler Flags (Hard Gate):**
   `-mcpu=cortex-m33 -mthumb -mfpu=fpv5-sp-d16 -mfloat-abi=hard -O2 -ffunction-sections -fdata-sections -Wall -Wextra -Werror -Wdouble-promotion -Wfloat-conversion -fsingle-precision-constant`
2. **Hard Zero-Soft-Double Gate:** Post-link script scans `arm-none-eabi-nm` and `objdump` on the linked `.elf` and **fails the build** if any `__aeabi_d*`, `__adddf3`, `__subdf3`, `__muldf3`, `__divdf3`, or `float64` library symbol appears. All transcendentals strictly use `sqrtf`, `expf`, `tanhf`, `sinf`, `cosf`, `atan2f`, `acosf`.
3. **MCU Configuration:**
   - `TZEN = 0` (verified read-only via `STM32_Programmer_CLI -ob displ`; TrustZone disabled).
   - `SYSCLK = 250 MHz` (`PLL1` from HSE/HSI, documented in CubeMX `.ioc` and `HELLO` `clock_hz`).
   - `ICACHE` enabled; `malloc` / heap disabled cleanly (link fails if `_sbrk` / `malloc` referenced); no `printf` inside `5 Hz` loop.
   - Hardware `TIM` interrupt at `5 Hz` sets deterministic step flag; `ccr_step()` executes in main context; `IWDG` independent watchdog resets wedged states.
   - `USART3` (`PD8/PD9`) DMA RX with hardware **IDLE-line detection** + COBS + CRC-16/CCITT at `921600` (baseline) / optional `2M` baud.
4. **Flash & Telemetry Instrumentation:**
   - Python export script converts `a10_seed90001_actor.npz` directly to C `const float` flash arrays (`ccr_weights_f32.h`) with embedded SHA-256 reported in `HELLO_RSP`.
   - `flash_and_verify.py` wraps `STM32_Programmer_CLI.exe`, logging programmer version, ELF SHA-256, and read-back verify pass/fail.
   - **`DWT->CYCCNT`** captures cycle-exact block execution counts across `9` stages (`MEKF`, `RLS`, `LVLH+ESO`, `LQR`, `Symptoms`, `Supervisor M3`, `Actor+Gate`, `Allocator`, `Total`) — **note:** DWT maxima are reported strictly as *measured target cycle maxima*, not formal WCET (`C-15`).
   - Startup `0xA5A5A5A5` stack painting measures high-water mark against `.map` `.text`/`.data`/`.bss` reservations (`<= 50%` stack margin per `P-H3`).
