"""Binary ICD_V3 framing, CRC-32 validation, and packet encode/decode for UDP/serial SIL."""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from typing import Any

import numpy as np

from adcs.deploy.controller import MODE_NAMES
from adcs.deploy.types import DeployCommands, DeployMeasurements

FRAME_MAGIC = 0xAA55
FRAME_VERSION = 1

MSG_RESET_REQ = 1
MSG_STEP_REQ = 2
MSG_STEP_RESP = 3
MSG_PING = 4

WIRE_FLAG_ZERO_RESIDUAL = 1 << 0
WIRE_FLAG_INT8_ACTOR = 1 << 1

HDR_STRUCT = struct.Struct("<HBBHHI")  # 12 bytes
RST_STRUCT = struct.Struct("<d4f3fI")  # 40 bytes
MEAS_STRUCT = struct.Struct("<dfII3f4ff3f3f4f3f")  # 104 bytes
CMD_STRUCT = struct.Struct("<19f4B")  # 80 bytes
CRC_STRUCT = struct.Struct("<I")  # 4 bytes


def compute_crc32(data: bytes) -> int:
    """IEEE 802.3 CRC-32 matching embedded C99 `ccr_crc32`."""
    return int(zlib.crc32(data) & 0xFFFFFFFF)


def pack_frame(msg_type: int, seq_num: int, payload: bytes, *, flags: int = 0) -> bytes:
    """Wrap binary payload in ICD_V3 header and trailing CRC-32."""
    hdr = HDR_STRUCT.pack(
        FRAME_MAGIC, FRAME_VERSION, int(msg_type), int(flags), len(payload), int(seq_num)
    )
    body = hdr + payload
    crc = compute_crc32(body)
    return body + CRC_STRUCT.pack(crc)


@dataclass(frozen=True)
class UnpackedFrame:
    msg_type: int
    flags: int
    seq_num: int
    payload: bytes


def unpack_frame(raw: bytes) -> UnpackedFrame:
    """Validate magic, version, length, and CRC-32; return decoded frame."""
    if len(raw) < HDR_STRUCT.size + CRC_STRUCT.size:
        raise ValueError(f"Frame too short: {len(raw)} bytes")
    magic, version, msg_type, flags, payload_len, seq_num = HDR_STRUCT.unpack_from(raw, 0)
    if magic != FRAME_MAGIC or version != FRAME_VERSION:
        raise ValueError(f"Bad header magic/version: 0x{magic:04x} v{version}")
    expected_len = HDR_STRUCT.size + payload_len + CRC_STRUCT.size
    if len(raw) != expected_len:
        raise ValueError(f"Length mismatch: got {len(raw)}, expected {expected_len}")
    (rx_crc,) = CRC_STRUCT.unpack_from(raw, HDR_STRUCT.size + payload_len)
    calc_crc = compute_crc32(raw[: HDR_STRUCT.size + payload_len])
    if rx_crc != calc_crc:
        raise ValueError(f"CRC mismatch: rx=0x{rx_crc:08x}, calc=0x{calc_crc:08x}")
    return UnpackedFrame(
        msg_type=int(msg_type),
        flags=int(flags),
        seq_num=int(seq_num),
        payload=raw[HDR_STRUCT.size : HDR_STRUCT.size + payload_len],
    )


def pack_reset_payload(q_init: np.ndarray, omega_init: np.ndarray, time_s: float = 0.0) -> bytes:
    return RST_STRUCT.pack(
        float(time_s),
        *(float(x) for x in q_init),
        *(float(x) for x in omega_init),
        0,
    )


def unpack_reset_payload(payload: bytes) -> tuple[float, np.ndarray, np.ndarray]:
    vals = RST_STRUCT.unpack(payload)
    return (
        float(vals[0]),
        np.array(vals[1:5], dtype=np.float64),
        np.array(vals[5:8], dtype=np.float64),
    )


def pack_meas_payload(m: DeployMeasurements, dt_s: float) -> bytes:
    mask = 0
    if m.gyro_valid:
        mask |= 1 << 0
    if m.st_valid:
        mask |= 1 << 1
    if m.mag_valid:
        mask |= 1 << 2
    for i, ok in enumerate(m.rw_speed_valid):
        if ok:
            mask |= 1 << (3 + i)
    q_ir = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float64) if m.ref_q_ir is None else m.ref_q_ir
    w_r = np.zeros(3, dtype=np.float64) if m.ref_omega_r is None else m.ref_omega_r
    if m.ref_q_ir is not None and m.ref_omega_r is not None:
        mask |= 1 << 6
    return MEAS_STRUCT.pack(
        float(m.time_s),
        float(dt_s),
        mask,
        0,
        *(float(x) for x in m.gyro_rad_s),
        *(float(x) for x in m.st_q_ib),
        float(m.st_age_s),
        *(float(x) for x in m.mag_body_t),
        *(float(x) for x in m.rw_speed_rad_s),
        *(float(x) for x in q_ir),
        *(float(x) for x in w_r),
    )


def unpack_meas_payload(payload: bytes) -> tuple[DeployMeasurements, float]:
    v = MEAS_STRUCT.unpack(payload)
    t_s, dt_s, mask, _ = float(v[0]), float(v[1]), int(v[2]), int(v[3])
    dm = DeployMeasurements(
        time_s=t_s,
        gyro_rad_s=np.array(v[4:7], dtype=np.float64),
        gyro_valid=bool(mask & (1 << 0)),
        st_q_ib=np.array(v[7:11], dtype=np.float64),
        st_valid=bool(mask & (1 << 1)),
        st_age_s=float(v[11]),
        mag_body_t=np.array(v[12:15], dtype=np.float64),
        mag_valid=bool(mask & (1 << 2)),
        rw_speed_rad_s=np.array(v[15:18], dtype=np.float64),
        rw_speed_valid=(bool(mask & (1 << 3)), bool(mask & (1 << 4)), bool(mask & (1 << 5))),
        ref_q_ir=np.array(v[18:22], dtype=np.float64) if (mask & (1 << 6)) else None,
        ref_omega_r=np.array(v[22:25], dtype=np.float64) if (mask & (1 << 6)) else None,
    )
    return dm, dt_s


def pack_cmd_payload(cmd: DeployCommands) -> bytes:
    flags = (1 << 1) if cmd.mode_code == 3 else 0
    return CMD_STRUCT.pack(
        *(float(x) for x in cmd.rw_torque_cmd_nm),
        *(float(x) for x in cmd.mtq_dipole_cmd_am2),
        *(float(x) for x in cmd.tau_request_nm),
        *(float(x) for x in cmd.tau_allocated_nm),
        *(float(x) for x in cmd.tau_rl_gated_nm),
        float(cmd.rho),
        float(cmd.alpha),
        float(cmd.gamma_obs),
        float(cmd.cap_confidence),
        int(cmd.mode_code),
        1 if cmd.authority_infeasible else 0,
        1 if cmd.rl_enabled else 0,
        flags,
    )


def unpack_cmd_payload(payload: bytes) -> dict[str, Any]:
    v = CMD_STRUCT.unpack(payload)
    mode_code = int(v[19])
    mode_str = (
        MODE_NAMES[mode_code]
        if 0 <= mode_code < len(MODE_NAMES)
        else "M3_UNKNOWN_INVALID_UNSAFE"
    )
    return {
        "rw_torque_cmd_nm": np.array(v[0:3], dtype=np.float64),
        "mtq_dipole_cmd_am2": np.array(v[3:6], dtype=np.float64),
        "tau_request_nm": np.array(v[6:9], dtype=np.float64),
        "tau_allocated_nm": np.array(v[9:12], dtype=np.float64),
        "tau_rl_gated_nm": np.array(v[12:15], dtype=np.float64),
        "rho": float(v[15]),
        "alpha": float(v[16]),
        "gamma_obs": float(v[17]),
        "cap_confidence": float(v[18]),
        "mode_code": mode_code,
        "mode": mode_str,
        "authority_infeasible": bool(v[20]),
        "rl_enabled": bool(v[21]),
        "status_flags": int(v[22]),
    }
