# V4 Agent Mission & Standing Governance (`codes/v4/`)

**Mission:** Execute dual-target **Processor-in-the-Loop (PIL)** verification of the frozen `CCR v3` fault-tolerant satellite attitude controller (`A10_ccr_v3` `seed_90001`) alongside its paired classical zero-residual backbone (`A7Z_zero_residual`) under simulated orbital dynamics, sensor suites, and actuator faults emulated on the Plant & Emulation Host (**PEH** laptop).

---

## 1. Scope & Target Definitions (`D-37`)

- **PIL-Only Scope:** Zero physical reaction wheels, magnetorquers, star trackers, air-bearings, or hardware-in-the-loop (HIL) rigs are used in V4. Every spacecraft dynamic, geomagnetic, sensor, actuator, and fault model executes on the laptop **PEH**.
- **Target 1 (`T1` — Bare-Metal MCU):** **`NUCLEO-H563ZI`** (`STM32H563ZIT6`, Arm Cortex-M33 up to `250 MHz`, **single-precision FPU `fpv5-sp-d16` only**, `2 MB` flash, `640 KB` SRAM, onboard `STLINK-V3EC`). Programming, SWD debug, and telemetry/control framing run over a single USB cable via ST-LINK Virtual COM Port (`USART3` `PD8/PD9` per ST `UM3115`, `COM18`).
- **Target 2 (`T2` — Embedded Linux SBC):** **`Raspberry Pi 5`** (`BCM2712`, quad Arm Cortex-A76, Linux stock kernel + mainline `6.12+ PREEMPT_RT` kernel). Data framing uses UDP over Ethernet; provisioning uses SSH (`<RPI_WLAN_IP>` / direct Ethernet static link, real local values kept in untracked `codes/v4/.env.local`).

---

## 2. Immutable Standing Rules & Frozen Artifacts

1. **Legacy Tree Isolation:** `codes/v1/`, `codes/v2/`, and `codes/v3/` are **strictly frozen**. `git diff --stat v3 -- codes/v1 codes/v2 codes/v3` must stay empty on branch `v4`. (Any `v3` correction requires explicit researcher approval as an errata commit on `v3`.)
2. **Frozen Controller Under Test (`seed_90001`):**
   - `a10_seed90001_actor.npz` (`SHA-256: 3f532c3db50615cb321c66cf0f763801fe300bf9ee5285f68835479d9a8f0aa3`)
   - `a10_seed90001_actor.onnx` (`SHA-256: 0f54c62cae4ac7991cb341c9b861d75dbec7746c6032ef6f6e2c574cd13d2cac`)
   - `manifest.json` (`SHA-256: 1d90fe1ab3c28b6196d73f863181885d12e2ed979d8e40a16f2e1b2a62e51072`)
   - Core algorithm sources in `codes/v3/embedded/`.
3. **Target Platform Glue Constraint (`T1`/`T2`):** Modifications in `codes/v4/targets/` are restricted strictly to HAL, transport framing, timers (`DWT->CYCCNT` / `CLOCK_MONOTONIC`), flash weight serialization, and build flags. **Zero algorithm logic or hyperparameter edits are permitted.** On `T1`, wire/wrapper timestamp fields (`5` `double` lines at the `ccr_icd.h`/`ccr_controller.c` boundary) are adapted in T1 glue to `uint64_t time_us` / `float` relative time so the linked T1 ELF contains zero soft-float double symbols (`__aeabi_d*`, `__adddf3`).
4. **Always Paired Attribution (`A10` + `A7Z`):** Every confirmatory PIL run pairs `A10_ccr_v3` with `A7Z_zero_residual` (`zero_residual = 1`) so hardware/timing vs. backbone vs. residual attribution remains unambiguous.
5. **Disjoint Seed Block (`70000–79999`):** Zero reuse of v3 `train/val`, `100–109` quarantined, `8500–8839` `E-43`, `10000–49999` `test_ID/OOD/stress/reserve`, or `90001–90008`/`90101–90102` seeds.
6. **Claims Discipline (`C-12` & `C-15`):**
   - `C-12` stays permanently `FORBIDDEN` (`guarantee*`, `certif*`, `proven`, `provably`).
   - `C-15` stays `FORBIDDEN` for `flight-ready`, `space-qualified`, `HIL-validated`, and `hard real-time` wording. Upon passing `V4-P8`, only: *"processor-in-the-loop verified numerical parity and measured timing margin on an STM32H563 (Cortex-M33) microcontroller and a Raspberry Pi 5 single-board computer at the 5 Hz control rate, with emulated sensors and actuators"* is permitted. ARM maxima are not formal WCET; Linux measurements are soft real-time.
7. **Post-Compaction Rule & Append-Only Provenance:** Re-read this mission and [`RESEARCH_PROTOCOL_V4.md`](RESEARCH_PROTOCOL_V4.md) after any context compaction. `DECISIONS.md`, `EXPERIMENT_REGISTRY.md`, and `PROGRESS_LOG.md` are append-only. No push, tag, delete, or hardware purchase claim without researcher confirmation.
8. **Phase Sequence (`V4-P0..P8`):** `V4-P0` (`HITL #0`) → `V4-P1` (PEH & SIL regression, no hardware) → `V4-P2` (`T1` bring-up) → `V4-P3` (`T2` bring-up) → `V4-P4` (timing/memory characterization → **`HITL #1`** + `v4-pil-freeze`) → `V4-P5` (confirmatory PIL-2 Mode L) → `V4-P6` (confirmatory PIL-3 Mode RT + fault injection) → `V4-P7` (sensor/actuator realism study) → `V4-P8` (closeout → **`HITL #2`**).
