# Interface Control Document — `CCR v3` Onboard Controller (`ICD_V3`)

- **Document ID:** `CCR-ICD-V3-001` (`spacecraft_reference_001`)
- **Scope & Claims Boundary (`C-15 FORBIDDEN`):** Defines the deterministic binary and structured signal interface between the simulation plant (`FastSimulatorBackend` / `BasiliskBackend`) and an external controller process (`src/adcs/deploy/CCRController` or C99 reference `embedded/ccr_controller.c`) over UDP or pseudo-serial transport (`sil/`). Establish **SIL-verified numerical parity and PIL-ready interface framing only**; target hardware timing and flight qualification await `V4`.

---

## 1. Signal Dictionary

### 1.1 Plant → Controller (`DeployMeasurements` / `ccr_meas_t`, `5 Hz`)

| Signal Name | Unit | Frame | C99 Type | Shape | Nominal Physical Range | Rate | Budget | Validity Flag / Bit |
|---|---|---|---|---|---|---|---|---|
| `time_s` | `s` | Mission elapsed | `double` / `float` | `1` | `[0, 1e6]` | `5 Hz` | `<= 1 ms` | Always monotonic |
| `gyro_rad_s[3]` | `rad/s` | Body (`B`) | `float32[3]` | `(3,)` | `[-0.5, +0.5]` | `5 Hz` | `<= 5 ms` | `CCR_FLAG_GYRO_VALID` (`0x01`) |
| `st_q_ib[4]` | `1` *(unit quat)* | `B -> I` | `float32[4]` | `(4,)` | `[-1.0, +1.0]`, `||q||=1` | `5 Hz` | `<= 20 ms` | `CCR_FLAG_ST_VALID` (`0x02`) |
| `st_age_s` | `s` | `—` | `float32` | `1` | `[0.0, 120.0]` | `5 Hz` | `<= 20 ms` | `>= 0` finite |
| `mag_body_t[3]` | `T` | Body (`B`) | `float32[3]` | `(3,)` | `[-1e-4, +1e-4]` | `5 Hz` | `<= 5 ms` | `CCR_FLAG_MAG_VALID` (`0x04`) |
| `rw_speed_rad_s[3]` | `rad/s` | Wheel axes | `float32[3]` | `(3,)` | `[-550, +550]` | `5 Hz` | `<= 5 ms` | `CCR_FLAG_RW0..2_VALID` (`0x08..0x20`) |
| `ref_q_ir[4]` | `1` *(unit quat)* | `LVLH R -> I` | `float32[4]` | `(4,)` | `[-1.0, +1.0]`, `||q||=1` | `5 Hz` | `<= 5 ms` | `CCR_FLAG_REF_VALID` (`0x40`) |
| `ref_omega_r[3]` | `rad/s` | Reference (`R`) | `float32[3]` | `(3,)` | `[-0.01, +0.01]` | `5 Hz` | `<= 5 ms` | `CCR_FLAG_REF_VALID` (`0x40`) |

### 1.2 Controller → Plant (`DeployCommands` / `ccr_cmd_t`, `5 Hz`)

| Signal Name | Unit | Frame | C99 Type | Shape | Range | Safety Limit / Clamp |
|---|---|---|---|---|---|---|
| `rw_torque_cmd_nm[3]` | `N·m` | Wheel axes | `float32[3]` | `(3,)` | `[-0.15, +0.15]` | Box-clamped inside `cap_alloc` |
| `mtq_dipole_cmd_am2[3]` | `A·m²` | Body (`B`) | `float32[3]` | `(3,)` | `[-2.0, +2.0]` | Box-clamped per axis |
| `tau_request_nm[3]` | `N·m` | Body (`B`) | `float32[3]` | `(3,)` | `[-0.45, +0.45]` | Norm-capped to `3 * tau_lim` |
| `tau_allocated_nm[3]` | `N·m` | Body (`B`) | `float32[3]` | `(3,)` | `[-0.45, +0.45]` | Achievable torque model output |
| `tau_rl_gated_nm[3]` | `N·m` | Body (`B`) | `float32[3]` | `(3,)` | `||.||_2 <= 0.015` | Forced `0` in `M3` / invalid fallback |
| `rho`, `alpha`, `gamma_obs`, `cap_conf` | `1` | `—` | `float32` | `4 × 1` | `[0.0, 1.0]` | Diagnostic scalars |
| `mode` (`0..4`), `authority_infeasible`, `rl_enabled` | `enum` / `bool` | `—` | `uint8` | `3 × 1` | `{0..4}`, `{0,1}` | `3` = `M3_UNKNOWN_INVALID_UNSAFE` |

---

## 2. Timing Model & Compute-Latency Budget (`H8` Constraints)

Control operates on a fixed **`dt = 0.200 s` (`5.0 Hz`)** cycle over a `100 Hz` continuous/RK4 plant (`0.01 s` physics substep):

```
t_k         t_k + d_tx_in   + d_compute       + d_tx_out       t_{k+1}
 |----Sample----|----Rx----|---CCR Step---|----Tx----|---Hold / Idle---|--->
 |<------------------ total_loop_delay d_total <= 200 ms ---------------->|
```

- **`H8` Delay Boundary (`E-41`):** Closed-loop `E-41` sweeps establish `0/288` LoC across `0` and `1`-step (`200 ms`) loop delay, whereas `2`-step (`400 ms`) delay erodes the shared `CARE-LQR+ESO` phase margin (`12.5%` LoC `A10_ccr_v3`, `11.1%` `A3/A7Z`).
- **Allocation of Total Delay Budget:**
  - Sensor acquisition + uplink framing (`d_tx_in`): `<= 15 ms`
  - Onboard controller step execution (`d_compute`): **`<= 40 ms` (`<= 20%` of `200 ms` cycle margin)**
  - Downlink telemetry + actuator apply (`d_tx_out`): `<= 15 ms`
  - **Total nominal sample-to-actuate latency:** `<= 70 ms` (`130 ms` safety margin strictly below the `200 ms` `1`-step ceiling and `330 ms` below the `400 ms` failure boundary).

---

## 3. Fault Flags, `M3` Latch Semantics, Watchdog & NaN Handling

1. **NaN / Inf Input Sanitization:** Before running MEKF or RLS updates, any non-finite scalar inside a sensor channel clears that channel's validity flag; if quaternion norm `< 1e-6`, `st_valid` is cleared. If core state outputs (`q_est`, `omega_est`, `tau_base`) ever become non-finite, the controller outputs zero residual (`tau_rl_gated = 0`), sets `mode = M3`, and commands safe zero or clamped attitude-hold output without NaN propagation.
2. **`M3` Physical Infeasibility Latch:** `M3_UNKNOWN_INVALID_UNSAFE` triggers immediately upon hard-unsafe conditions (`!estimator_valid`, `gamma_obs < 0.25`, `data_age > 15 s`, `effective_rank == 0`, `!policy_valid`) or persistently after `15` fast steps (`sv < 0.08` or torque margin `< -0.005`), `25` momentum-margin steps (`< -0.01`), or `130` wall-deficit steps (`> 0.08`), forcing `tau_rl_gated ≡ 0` (`rl_enabled = 0`) cleanly back to the `CARE-LQR + ESO + cap_alloc` backbone (`zero_residual` safe fallback).
3. **Transport Watchdog & Packet Loss Policy (`SIL/PIL` Link):**
   - Each control cycle expects a valid response matching sequence number `seq_num` within `rx_timeout_ms`.
   - On `1` missed/corrupt packet (CRC-32 mismatch or timeout): plant holds the **last valid actuator command** (`hold-last-command`) for up to **`N_miss = 2` cycles (`400 ms`)**.
   - On `> N_miss` consecutive lost packets: plant watchdog transitions to safe-mode fallback (backbone-only / zeroed torque limit depending on local mode) and latches a link-fault flag.

---

## 4. Binary Wire Framing (UDP / Serial Link)

All packets use **little-endian (`<`) IEEE-754 float32 and unsigned integer** layout with packed `ccr_frame_header_t` and trailing standard **IEEE 802.3 CRC-32** (`poly 0xEDB88320`, computed over header + payload bytes):

```c
typedef struct {
    uint16_t magic;       /* 0xAA55 */
    uint8_t  version;     /* 1 */
    uint8_t  msg_type;    /* 1=RESET_REQ, 2=STEP_REQ, 3=STEP_RESP, 4=PING */
    uint16_t flags;       /* bit0: zero_residual (A7Z mode), bit1: int8_actor */
    uint16_t payload_len; /* bytes excluding header & trailing crc32 */
    uint32_t seq_num;     /* monotonic sequence counter */
} ccr_frame_header_t;     /* 12 bytes */
```

- **Packet Frame Layout:** `[ Header (12 B) | Payload (N B) | CRC-32 (4 B, uint32) ]`
- **`STEP_REQ` Payload (`ccr_meas_t`, `104 B`):** `time_s (double 8 B) + dt_s (float 4 B) + valid_mask (uint32 4 B) + reserved (uint32 4 B) + gyro[3] (12 B) + st_q_ib[4] (16 B) + st_age_s (4 B) + mag_body_t[3] (12 B) + rw_speed_rad_s[3] (12 B) + ref_q_ir[4] (16 B) + ref_omega_r[3] (12 B)`.
- **`STEP_RESP` Payload (`ccr_cmd_t`, `80 B`):** `rw_torque_cmd_nm[3] (12 B) + mtq_dipole_cmd_am2[3] (12 B) + tau_request_nm[3] (12 B) + tau_allocated_nm[3] (12 B) + tau_rl_gated_nm[3] (12 B) + rho (4 B) + alpha (4 B) + gamma_obs (4 B) + cap_conf (4 B) + mode (uint8) + authority_infeasible (uint8) + rl_enabled (uint8) + status_flags (uint8)`.
- **`RESET_REQ` Payload (`ccr_reset_t`, `40 B`):** `time_s (double 8 B) + q_init[4] (16 B) + omega_init[3] (12 B) + reserved (uint32 4 B)`.

Exact C99 structure byte offsets and Python `struct` format strings are cross-checked by automated unit tests (`tests/deploy/test_sil_harness.py`).
