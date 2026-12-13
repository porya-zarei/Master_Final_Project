# V4 Phase 0 Report (`V4_PHASE_0_REPORT.md`) — Dual-Target PIL Initialization & `V4-P1` Plan

**Date:** `2026-12-13` | **Branch:** `v4` (branched cleanly from `v3` `V3-P12.1 errata` commit `1349c99`) | **Gate:** **`STOPPED at V4 HITL #0`**

---

## 1. Completed `V4-P0` Governance & Documentation Package

1. **Part 0 `v3` Errata (`1349c99`, branch `v3`):**
   - Applied all 15 Part 0.1 journal polish & factual errata items (`PAPER_DRAFT_V3.md` Abstract cut to `187` words / `<= 6` numbers, `0` backticks, `0` internal IDs, exact `52/52` web-verified references in `references.bib` + `REFERENCES_VERIFICATION.md`, new `SUPPLEMENTARY_TRACEABILITY_V3.md`, mirrored fixes across `FINAL_RESEARCH_REPORT_V3.md`, `CLAIMS_TABLE.md`, `PAPER_OUTLINE_V3.md`, `THESIS_CHAPTER_MAP_V3.md`, `V3_PHASE_12_REPORT.md`, plus extended `audit_final.py`).
   - Completed all Part 0.2 housekeeping: diagnosed exact `C4` MTQ peak delta (`ep = 47`, `seed = 8807`, `k = 456`, `axis = 1`: `1.126e-02 A·m²` from RW0 saturation `-0.15 N·m` + `float32` `Δtau_req[0] = 2.738e-07 N·m` scaled by `B_z / ||B||² = -4.088e4 A·m²/(N·m)` -> `<= 2.2e-7 N·m` physical torque & `1.610e-05°` closed-loop UDP parity), created `PIL_TOLERANCES.md`, added `dev -> test` framing on `P11_PREDICTIONS`, and clarified off-site vs. same-machine backups.
   - All `v3` quality gates passed green (`REPRO_OK: sealed=12/12 | confirmatory=4/4 | paper_artifacts=20/20`, `audit_final.py PASS (0 unresolved)`, `ruff` clean, `mypy` `0` issues / `73` files, `pytest 133 passed / 2 skipped`, `v1/v2` diff empty). Proposed tag `v3-final.1` (not created or pushed).
2. **`D-37` & `codes/v4/` Protocol Suite (`v4` branch):**
   - Appended [`D-37`](../../../docs/research/DECISIONS.md) (`NUCLEO-H563ZI` USB + `Raspberry Pi 5` Ethernet, PIL-only, HIL deferred).
   - Reserved disjoint `70000–79999` seed block + pre-declared [`E-44`](../../../docs/research/EXPERIMENT_REGISTRY.md) stub (`V4-P1`).
   - Created `AGENT_MISSION.md`, `RESEARCH_PROTOCOL_V4.md` (draft `P-H1..P-H6`), `PROTOCOL_AMENDMENTS_V4.md`, `ICD_V4.md`, `PIL_TOLERANCES.md`, `HARDWARE_BOM.md`, `RISK_REGISTER_V4.md`, `SETUP_T1_STM32H563.md`, `SETUP_T2_RPI5.md`, and `THESIS_INTEGRATION_V4.md`.

---

## 2. Proposed `V4-P1` Plan (Zero Hardware Needed — Execute Next Upon `HITL #0` Approval)

**Goal:** Build and verify the host **Plant & Emulation Host (`PEH`)** framework (`codes/v4/peh/`), **`ICD_V4`** binary/COBS/CRC-16 + UDP/CRC-32 codecs, **Mode L & Mode RT** execution engines, parser fuzzing, and reproduce `E-43` C6 SIL results cleanly before connecting physical targets.

1. **`codes/v4/icd/` & Protocol Codec + Fuzz Tests:**
   - Implement exact C99 (`ccr_icd_v4.h`, `ccr_cobs.c`, `ccr_crc.c`) and Python (`codes/v4/peh/icd_v4.py`) packed little-endian codecs (`HELLO_REQ/RSP`, `CONFIG/RESET`, `SENSOR_FRAME`, `ACTUATOR_FRAME`, `TELEMETRY`, `HEARTBEAT`), strictly adhering to `uint64_t time_us` wire framing with zero algorithm changes to `codes/v3/`.
   - Unit + fuzz test suite (`tests/test_icd_v4_fuzz.py`): random byte truncation, bit-flip CRC corruption, malformed COBS `0x00` framing, duplicate/out-of-order `seq`, NaN/Inf payload injection, and mandatory `HELLO` hash-mismatch abort verification.
2. **Transport Abstraction & Target Sim-Adapters (`codes/v4/peh/transport.py`):**
   - `UdpTransport` (for T2 & host C99 loopback), `SerialCobsTransport` (`pyserial` over Windows `COM` port for T1 & loopback virtual serial / pipe), plus a host `ccr_v4_sil_server` binary compiled cleanly with `gcc -std=c99 -O2 -Wall -Wextra -Werror` and `-fsanitize=address,undefined` wrapping the frozen `codes/v3/embedded/` controller core via `ICD_V4`.
3. **Mode L & Mode RT Pacing + Windows Host Jitter Baseline (`codes/v4/peh/runner.py`):**
   - Mode L virtual lockstep advancing `100 Hz FastRK4` (`v3` read-only plant import) cleanly on every `ACTUATOR_FRAME`.
   - Mode RT real-time wall-clock pacer (`SetWaitableTimerEx` / `time.perf_counter()` hybrid) with NTP-style ping-pong clock-offset estimation and explicit Windows PEH pacing jitter logger (`<= 2 ms` warn threshold / auto-flagging).
4. **Pre-Declared `E-44` SIL Regression Verification (`V4-P1` Exit Gate):**
   - Re-run `E-43` C6 `val` seeds `8810..8839` (`FastRK4`, `A10` + `A7Z`) over `ICD_V4` loopback UDP and virtual serial/COBS against host C99 (`P-H1` parity check `max |ΔRMS| <= 0.002°`, `0` LoC flips).
   - Run fresh `V4` smoke seeds `70000..70059` in both Mode L and Mode RT on host loopback (`60` eps × `2` arms) to validate `TELEMETRY` block timing counters, `HEARTBEAT` clock-drift logging, and automated watchdog/NaN/loss recovery tests (`P-H5` harness check).
   - Verify `ruff`, `mypy`, `pytest` (`v3` + `v4`), host C99 normal + ASan/UBSan builds, and `git diff --stat v3 -- codes/v1 codes/v2 codes/v3` empty.
