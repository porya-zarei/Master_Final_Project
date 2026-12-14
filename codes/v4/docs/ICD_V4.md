# Interface Control Document — `ICD_V4` (Dual-Target PIL Transport & Framing, `FROZEN at v4-pil-freeze`)

**Status:** `FROZEN at v4-pil-freeze` (`2026-12-13`). Extends `codes/v3/docs/pil/ICD_V3.md` for V4 processor-in-the-loop verification across **T1 (`NUCLEO-H563ZI` over ST-LINK USB VCP)** and **T2 (`Raspberry Pi 5` over Ethernet UDP)**.

---

## 1. Design Rules & Hash-Gate Handshake

- **Endianness & Packing:** Strictly fixed-width **little-endian (`<`)** packed binary structures (`#pragma pack(push, 1)` / Python `struct.pack`).
- **T1 Single-Precision Glue Rule (`D-37`):** Because `STM32H563ZIT6` has single-precision hardware FPU (`fpv5-sp-d16`) only, wire structs replace the 5 `double` host timestamp fields (`time_s`) with **`uint64_t time_us`** (microseconds since episode epoch `t0` / monotonic target clock), keeping all physical signal payloads identically `float32` (`IEEE-754 binary32`) across wire & C core. `T2` builds use the exact same wire format (converting `time_us * 1e-6` internally only if running the `float64` reference build).
- **Mandatory `HELLO` Verification Gate:** Before dispatching `CONFIG/RESET` or running any control loop, the Plant & Emulation Host (**PEH**) sends a `HELLO_REQ` and validates the target `HELLO_RSP`. **The PEH MUST abort cleanly if ANY of the following fail:**
  1. `protocol_version == 0x0004`
  2. `weights_sha256` equals frozen `a10_seed90001_actor` digest (`06dbd56fc296...` array / `3f532c3d...` NPZ manifest)
  3. `binary_sha256` matches the sealed target ELF/binary SHA-256 recorded at `v4-pil-freeze` (for confirmatory runs; logged and recorded dynamically during bring-up `V4-P2/P3`)
  4. `git_commit` (`8` bytes ASCII), `compiler_version`, and `build_flags_hash` match the manifest.

---

## 2. Message Types (`msg_type`) & Exact Wire Sizes

All frames share a **`12`-byte transport-agnostic inner header (`ccr_v4_hdr_t`)**:
`magic (2B: 0xC4, 0x56)` | `version (1B: 4)` | `msg_type (1B)` | `payload_len (2B)` | `seq (4B uint32)` | `flags (2B)`.

| `msg_type` | Frame Name | Direction | Inner Payload Size | Contents & Units |
|---:|---|---|---:|---|
| `0x01` | **`HELLO_REQ` / `HELLO_RSP`** | Host ↔ Target | `16 B` req / **`128 B`** rsp | Protocol v4, target ID (`1=T1`, `2=T2`, `0=SIL`), precision (`0=f32`, `1=f64`), `arm_mode` (`A10`/`A7Z`), **`binary_sha256[32]`**, **`weights_sha256[32]`**, `git_commit[8]`, `compiler_id[24]`, `build_flags_crc32`, `clock_hz`. |
| `0x02` | **`CONFIG / RESET`** | Host → Target | **`48 B`** | `seed (i32)`, `zero_residual (u8)`, `run_mode (u8: 0=L, 1=RT)`, `step_dt_us (u32: 200000)`, `t0_us (u64)`, `q_init[4] (f32)`, `omega_init[3] (f32)`, `ping_pong_offset_us (i64)`. Applied atomically; replies `ACK` (`16 B`). |
| `0x03` | **`SENSOR_FRAME`** | Host → Target | **`104 B`** | `host_tx_us (u64)`, `sim_time_us (u64)`, `dt_us (u32)`, `st_age_ms (u16)`, `valid_flags (u16: ST/Gyro/Mag/RW0..2/Healthy)`, `q_st_meas[4] (f32, unit, scalar-first)`, `omega_gyro_meas[3] (f32, rad/s)`, `mag_body_meas[3] (f32, T)`, `rw_speed_meas[3] (f32, rad/s)`, `q_ref[4] (f32)`, `omega_ref[3] (f32, rad/s)`, `pad_reserved[2] (f32)`. |
| `0x04` | **`ACTUATOR_FRAME`** | Target → Host | **`80 B`** | `seq_ack (u32)`, `target_rx_us (u64)`, `target_tx_us (u64)`, `step_cycles_or_ns (u32)`, `rw_torque_cmd[3] (f32, N·m, ±0.15)`, `mtq_dipole_cmd[3] (f32, A·m², ±2.0)`, `tau_request[3] (f32, N·m)`, `tau_allocated[3] (f32, N·m)`, `tau_rl_gated[3] (f32, N·m)`, `sup_mode (u8: 0..4)`, `infeasible_latch (u8)`, `rl_enabled (u8)`, `status_flags (u8)`. |
| `0x05` | **`TELEMETRY`** | Target → Host | **`96 B`** | Per-step scalar internals (`rho`, `alpha`, `gamma_obs`, `cap_conf`, `g_hat[3]`, `b_hat[3]`, `att_err_rad`, `rate_err_norm`, `b_ep_ratio`) + **9 per-block timing counters** (`u32` DWT cycles on T1 / `ns` on T2 for MEKF, RLS, LVLH, ESO, LQR, Symptoms, Supervisor, Actor+Gate, Allocator) + total step time + stack HWM / page fault delta + T2 temp/throttle status. |
| `0x06` | **`HEARTBEAT` / `TIMESYNC`** | Bidirectional | **`24 B`** | Used in Mode RT start & idle monitoring: NTP-style 4-timestamp ping-pong (`t1_host_tx, t2_tgt_rx, t3_tgt_tx, t4_host_rx` in `u64` µs) estimating clock offset & linear drift, plus IWDG/`/dev/watchdog` alive flag. |

*(Note: Total Target→Host response combines `ACTUATOR_FRAME` + `TELEMETRY` either as concatenated frames or single `176 B` combined payload to minimize USB/UDP turnaround overhead.)*

---

## 3. Transport Bindings & Exact Link Budget (`5 Hz` = `200 ms` Control Period)

### T1 Binding: `NUCLEO-H563ZI` USB ST-LINK VCP (`USART3 PD8 TX / PD9 RX`, `COM18`)
- **Framing:** COBS byte stuffing (`<= 1 B` overhead per `254 B`, plus `0x00` delimiter) + trailing **CRC-16/CCITT-FALSE (`2 B`, poly `0x1021`)** around `ccr_v4_hdr_t + payload`. Zero binary framing ambiguity; DMA RX with hardware IDLE-line interrupt re-synchronizes cleanly on burst gaps.
- **Exact Bytes per 5 Hz Step (`200 ms` cycle):**
  - **Host → T1 (`SENSOR_FRAME`):** `12 B (hdr) + 104 B (payload) + 2 B (CRC16) + 2 B (COBS worst + 0x00)` = **`120 B` wire**.
  - **T1 → Host (`ACTUATOR_FRAME + TELEMETRY`, sent separately or pipelined):**
    - `ACTUATOR_FRAME`: `12 + 80 + 2 + 2 = 96 B` wire
    - `TELEMETRY`: `12 + 96 + 2 + 2 = 112 B` wire
    - **Combined Downlink:** `208 B` wire (or `192 B` if coalesced into one `176 B` combined packet).
  - **Total Serial Traffic per Step:** **`328 B / step`** (`1,640 B/s` average at `5 Hz`, **`~13.1 kbps`** raw throughput).
- **Recommended Baud Rate & Serialization Latency (`8N1` = `10` bits/byte):**
  - Recommended baseline: **`921600 baud`** (`10.85 µs / byte`, supported by STLINK-V3EC VCP over USB HS/FS per ST `UM3115` and `STM32H563` `USART3`; optional sweep to `2,000,000 baud` after `V4-P2` check).
  - Serialization time at **`921600 baud`**:
    - `SENSOR_FRAME` (`120 B`): **`1.30 ms`**
    - `ACTUATOR_FRAME` (`96 B`): **`1.04 ms`** *(critical closed-loop control path)*
    - `TELEMETRY` (`112 B`, transmitted *after* actuator frame): `1.22 ms`
    - **Total Wire Serialization (`328 B`):** **`3.56 ms`** (`1.78%` of the `200 ms` step), and **critical-path command loop serialization (`216 B`) = `2.34 ms`** (`1.17%` of `200 ms`).

### T2 Binding: `Raspberry Pi 5` Ethernet UDP
- **Framing:** Raw binary `ccr_v4_hdr_t + payload + CRC-32 (4 B, IEEE 802.3)` inside a single UDP datagram (direct Cat6 patch or gigabit switch; power-saving disabled on NIC).
- **Exact Bytes per 5 Hz Step (`200 ms` cycle):**
  - **Host → T2 (`SENSOR_FRAME`):** `12 + 104 + 4 = 120 B` UDP payload (`7.8%` of `1,472 B` standard Ethernet IPv4/UDP MTU — **zero IP fragmentation**).
  - **T2 → Host (`ACTUATOR_FRAME` + `TELEMETRY`):** `96 B` + `112 B` = **`208 B`** (`<= 14.1%` of `1,472 B` MTU).
  - **Wire Serialization Latency (`1000BASE-T` GbE):** `< 5 µs` total wire serialization; software socket RTT measured `~100–400 µs` on direct Ethernet.

---

## 4. Safe-Mode, Sequence, NaN & Watchdog Semantics (Aligned with `ICD_V3`)

1. **CRC Failure / Truncated Frame:** Discard frame silently, increment `crc_err_count`, do NOT overwrite last valid sensor/command buffers; follow missed-frame counter below.
2. **Packet Loss / Stale Frame (`N_miss = 2`):** Target holds previous valid safe-clipped wheel/MTQ command (or decays to classical zero-residual backbone if actuator timeout exceeds `1` cycle) for at most `N_miss = 2` missed steps (`400 ms` `H8` limit). Beyond `2` consecutive missed steps, target forces zero RL contribution (`alpha = 0`, `M3` safe state) and outputs safe damped wheel braking until valid `seq` resumes (`HEARTBEAT` alive).
3. **NaN / Inf Sensor Guard:** Non-finite inputs or invalid `st_ok / gyro_ok / rw_ok` bitmasks trigger MEKF/RLS validity gating cleanly; non-finite actor outputs hard-latch `alpha = 0` and fall back unconditionally to finite bounded `CARE-LQR` commands (`ccr_controller.c` `#1, #7`).
4. **Sequence Jumps / Replay Protection:** Strictly monotonic `seq`; duplicate or stale out-of-order `seq <= last_seq` is logged and dropped without re-stepping MEKF/RLS state twice inside one `200 ms` tick.
