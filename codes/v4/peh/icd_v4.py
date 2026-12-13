"""Binary ICD_V4 packed codecs, COBS framing, CRC-16/32, and HELLO manifest gate."""

from __future__ import annotations

import hashlib
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np

CCR_V4_MAGIC: Final[int] = 0x56C4
CCR_V4_VERSION: Final[int] = 4

MSG_HELLO_REQ: Final[int] = 0x01
MSG_HELLO_RSP: Final[int] = 0x81
MSG_CFG_RESET: Final[int] = 0x02
MSG_CFG_ACK: Final[int] = 0x82
MSG_SENSOR: Final[int] = 0x03
MSG_ACTUATOR: Final[int] = 0x04
MSG_TELEMETRY: Final[int] = 0x05
MSG_HEARTBEAT: Final[int] = 0x06

FLAG_ZERO_RES: Final[int] = 1 << 0
FLAG_INT8_ACT: Final[int] = 1 << 1
FLAG_STEP_RESP_PAIR: Final[int] = 1 << 2

TGT_SIL_HOST: Final[int] = 0
TGT_T1_STM32H5: Final[int] = 1
TGT_T2_RPI5: Final[int] = 2

PREC_FLOAT32: Final[int] = 0
PREC_FLOAT64: Final[int] = 1

RUN_MODE_L: Final[int] = 0
RUN_MODE_RT: Final[int] = 1

VALID_GYRO: Final[int] = 1 << 0
VALID_ST: Final[int] = 1 << 1
VALID_MAG: Final[int] = 1 << 2
VALID_RW0: Final[int] = 1 << 3
VALID_RW1: Final[int] = 1 << 4
VALID_RW2: Final[int] = 1 << 5
VALID_REF: Final[int] = 1 << 6

HDR_STRUCT: Final[struct.Struct] = struct.Struct("<HBBHIH")
HELLO_REQ_STRUCT: Final[struct.Struct] = struct.Struct("<IQBBH")
HELLO_RSP_STRUCT: Final[struct.Struct] = struct.Struct("<HBBB3s32s32s8s24sIIQQ")
CFG_RESET_STRUCT: Final[struct.Struct] = struct.Struct("<iBB2sIQ4f3f")
CFG_ACK_STRUCT: Final[struct.Struct] = struct.Struct("<iBBBBQ")
SENSOR_STRUCT: Final[struct.Struct] = struct.Struct("<QQIHH4f3f3f3f4f3f")
ACTUATOR_STRUCT: Final[struct.Struct] = struct.Struct("<IQQI3f3f3f3fBBBBHH")
TELEMETRY_STRUCT: Final[struct.Struct] = struct.Struct("<3f4f3f3f9IIHh")
HEARTBEAT_STRUCT: Final[struct.Struct] = struct.Struct("<QQQ")

assert HDR_STRUCT.size == 12
assert HELLO_REQ_STRUCT.size == 16
assert HELLO_RSP_STRUCT.size == 128
assert CFG_RESET_STRUCT.size == 48
assert CFG_ACK_STRUCT.size == 16
assert SENSOR_STRUCT.size == 104
assert ACTUATOR_STRUCT.size == 80
assert TELEMETRY_STRUCT.size == 96
assert HEARTBEAT_STRUCT.size == 24


class FrameDecodeError(ValueError):
    """Raised when a received ICD_V4 frame fails framing, length, or CRC checks."""


class HelloMismatchError(RuntimeError):
    """Raised when target HELLO_RSP digests or version do not match the frozen manifest."""


@dataclass(frozen=True)
class DecodedFrame:
    msg_type: int
    seq: int
    flags: int
    payload: bytes


@dataclass(frozen=True)
class HelloResponse:
    protocol_version: int
    target_id: int
    precision: int
    arm_mode: int
    binary_sha256: str
    weights_sha256: str
    git_commit: str
    compiler_id: str
    build_flags_crc32: int
    clock_hz: int
    uptime_us: int


@dataclass(frozen=True)
class ActuatorFrame:
    seq_ack: int
    target_rx_us: int
    target_tx_us: int
    step_cycles_or_ns: int
    rw_torque_cmd: tuple[float, float, float]
    mtq_dipole_cmd: tuple[float, float, float]
    tau_rl_gated: tuple[float, float, float]
    tau_allocated: tuple[float, float, float]
    sup_mode: int
    infeasible_latch: int
    rl_enabled: int
    status_flags: int
    crc_err_count: int
    missed_steps: int


@dataclass(frozen=True)
class TelemetryFrame:
    tau_request: tuple[float, float, float]
    rho: float
    alpha: float
    gamma_obs: float
    cap_conf: float
    g_hat: tuple[float, float, float]
    b_hat: tuple[float, float, float]
    block_time: tuple[int, ...]
    stack_hwm_bytes: int
    fault_or_throttle_flags: int
    temp_deci_c: int


def crc16_ccitt(data: bytes) -> int:
    """Compute CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF)."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def crc32_ieee(data: bytes) -> int:
    """Compute IEEE 802.3 CRC-32."""
    return zlib.crc32(data) & 0xFFFFFFFF


def cobs_encode(data: bytes) -> bytes:
    """Consistent Overhead Byte Stuffing without trailing 0x00 delimiter."""
    if not data:
        raise ValueError("Cannot COBS-encode empty buffer")
    out = bytearray([0])
    code_idx = 0
    code = 1
    for b in data:
        if b == 0:
            out[code_idx] = code
            code = 1
            code_idx = len(out)
            out.append(0)
        else:
            out.append(b)
            code += 1
            if code == 0xFF:
                out[code_idx] = code
                code = 1
                code_idx = len(out)
                out.append(0)
    out[code_idx] = code
    return bytes(out)


def cobs_decode(encoded: bytes) -> bytes:
    """Decode a COBS packet (without delimiter); raises FrameDecodeError if invalid."""
    if not encoded:
        raise FrameDecodeError("Empty COBS buffer")
    out = bytearray()
    idx = 0
    n = len(encoded)
    while idx < n:
        code = encoded[idx]
        if code == 0 or idx + code > n:
            raise FrameDecodeError("Malformed COBS block length")
        idx += 1
        for _ in range(1, code):
            b = encoded[idx]
            if b == 0:
                raise FrameDecodeError("Unexpected zero byte inside COBS payload")
            out.append(b)
            idx += 1
        if code < 0xFF and idx < n:
            out.append(0)
    return bytes(out)


def pack_raw_body(msg_type: int, seq: int, payload: bytes, flags: int = 0) -> bytes:
    hdr = HDR_STRUCT.pack(CCR_V4_MAGIC, CCR_V4_VERSION, msg_type, len(payload), seq, flags)
    return hdr + payload


def pack_udp_frame(msg_type: int, seq: int, payload: bytes, flags: int = 0) -> bytes:
    body = pack_raw_body(msg_type, seq, payload, flags)
    return body + struct.pack("<I", crc32_ieee(body))


def unpack_udp_frame(raw: bytes) -> DecodedFrame:
    if len(raw) < HDR_STRUCT.size + 4:
        raise FrameDecodeError(f"UDP frame too short ({len(raw)} B)")
    body = raw[:-4]
    (rx_crc,) = struct.unpack("<I", raw[-4:])
    if rx_crc != crc32_ieee(body):
        raise FrameDecodeError("UDP CRC-32 mismatch")
    return _unpack_body(body)


def pack_cobs_frame(msg_type: int, seq: int, payload: bytes, flags: int = 0) -> bytes:
    body = pack_raw_body(msg_type, seq, payload, flags)
    framed = body + struct.pack("<H", crc16_ccitt(body))
    return cobs_encode(framed) + b"\x00"


def unpack_cobs_frame(framed_with_delim: bytes) -> DecodedFrame:
    raw_enc = framed_with_delim[:-1] if framed_with_delim.endswith(b"\x00") else framed_with_delim
    decoded = cobs_decode(raw_enc)
    if len(decoded) < HDR_STRUCT.size + 2:
        raise FrameDecodeError(f"COBS decoded frame too short ({len(decoded)} B)")
    body = decoded[:-2]
    (rx_crc,) = struct.unpack("<H", decoded[-2:])
    if rx_crc != crc16_ccitt(body):
        raise FrameDecodeError("COBS CRC-16 mismatch")
    return _unpack_body(body)


def _unpack_body(body: bytes) -> DecodedFrame:
    magic, version, msg_type, payload_len, seq, flags = HDR_STRUCT.unpack_from(body, 0)
    if magic != CCR_V4_MAGIC or version != CCR_V4_VERSION:
        raise FrameDecodeError(f"Bad ICD header magic=0x{magic:04X} version={version}")
    if len(body) != HDR_STRUCT.size + payload_len:
        raise FrameDecodeError("ICD payload_len mismatch")
    return DecodedFrame(
        msg_type=msg_type, seq=seq, flags=flags, payload=body[HDR_STRUCT.size :]
    )


def expected_f32_weights_sha256(npz_path: Path) -> str:
    """Hash float32 actor tensors in C flash layout order (w1, b1, w2, b2, w_mean, b_mean)."""
    with np.load(npz_path, allow_pickle=False) as d:
        h = hashlib.sha256()
        for key in ("w1", "b1", "w2", "b2", "w_mean", "b_mean"):
            arr = np.ascontiguousarray(d[key], dtype="<f4")
            h.update(arr.tobytes())
    return h.hexdigest()


def expected_f64_weights_sha256(npz_path: Path) -> str:
    """Hash float64 actor tensors in C layout order (w1, b1, w2, b2, w_mean, b_mean)."""
    with np.load(npz_path, allow_pickle=False) as d:
        h = hashlib.sha256()
        for key in ("w1", "b1", "w2", "b2", "w_mean", "b_mean"):
            arr = np.ascontiguousarray(d[key], dtype="<f8")
            h.update(arr.tobytes())
    return h.hexdigest()


def parse_hello_rsp(payload: bytes) -> HelloResponse:
    if len(payload) != HELLO_RSP_STRUCT.size:
        raise FrameDecodeError(f"Bad HELLO_RSP size {len(payload)}")
    (
        proto_v,
        tgt_id,
        prec,
        arm_mode,
        _res0,
        bin_sha,
        wgt_sha,
        git_raw,
        comp_raw,
        flags_crc,
        clock_hz,
        uptime_us,
        _res1,
    ) = HELLO_RSP_STRUCT.unpack(payload)
    return HelloResponse(
        protocol_version=proto_v,
        target_id=tgt_id,
        precision=prec,
        arm_mode=arm_mode,
        binary_sha256=bin_sha.hex(),
        weights_sha256=wgt_sha.hex(),
        git_commit=git_raw.rstrip(b"\x00").decode("ascii", errors="replace"),
        compiler_id=comp_raw.rstrip(b"\x00").decode("ascii", errors="replace"),
        build_flags_crc32=flags_crc,
        clock_hz=clock_hz,
        uptime_us=uptime_us,
    )


def verify_hello(
    rsp: HelloResponse,
    *,
    expected_weights_sha: str,
    expected_target_id: int | None = None,
    expected_precision: int | None = None,
    expected_binary_sha: str | None = None,
) -> None:
    if rsp.protocol_version != CCR_V4_VERSION:
        raise HelloMismatchError(f"Protocol version {rsp.protocol_version} != {CCR_V4_VERSION}")
    if rsp.weights_sha256.lower() != expected_weights_sha.lower():
        raise HelloMismatchError(
            f"Weights SHA mismatch: target={rsp.weights_sha256} expected={expected_weights_sha}"
        )
    if expected_target_id is not None and rsp.target_id != expected_target_id:
        raise HelloMismatchError(f"Target ID {rsp.target_id} != {expected_target_id}")
    if expected_precision is not None and rsp.precision != expected_precision:
        raise HelloMismatchError(f"Precision {rsp.precision} != {expected_precision}")
    if expected_binary_sha is not None and rsp.binary_sha256.lower() != expected_binary_sha.lower():
        raise HelloMismatchError(
            f"Binary SHA mismatch: target={rsp.binary_sha256} expected={expected_binary_sha}"
        )


def pack_config_reset(
    seed: int,
    *,
    zero_residual: bool,
    run_mode: int,
    step_dt_us: int,
    t0_us: int,
    q_init: np.ndarray,
    omega_init: np.ndarray,
) -> bytes:
    q4 = np.asarray(q_init, dtype=np.float32).reshape(4)
    w3 = np.asarray(omega_init, dtype=np.float32).reshape(3)
    return CFG_RESET_STRUCT.pack(
        int(seed),
        1 if zero_residual else 0,
        int(run_mode),
        b"\x00\x00",
        int(step_dt_us),
        int(t0_us),
        float(q4[0]),
        float(q4[1]),
        float(q4[2]),
        float(q4[3]),
        float(w3[0]),
        float(w3[1]),
        float(w3[2]),
    )


def pack_sensor_frame(
    *,
    host_tx_us: int,
    sim_time_us: int,
    dt_us: int,
    st_age_ms: int,
    valid_flags: int,
    q_st_meas: np.ndarray,
    omega_gyro_meas: np.ndarray,
    mag_body_meas: np.ndarray,
    rw_speed_meas: np.ndarray,
    q_ref: np.ndarray,
    omega_ref: np.ndarray,
) -> bytes:
    qst = np.asarray(q_st_meas, dtype=np.float32).reshape(4)
    wg = np.asarray(omega_gyro_meas, dtype=np.float32).reshape(3)
    mag = np.asarray(mag_body_meas, dtype=np.float32).reshape(3)
    rws = np.asarray(rw_speed_meas, dtype=np.float32).reshape(3)
    qr = np.asarray(q_ref, dtype=np.float32).reshape(4)
    wr = np.asarray(omega_ref, dtype=np.float32).reshape(3)
    return SENSOR_STRUCT.pack(
        int(host_tx_us),
        int(sim_time_us),
        int(dt_us),
        int(st_age_ms),
        int(valid_flags),
        *(float(x) for x in qst),
        *(float(x) for x in wg),
        *(float(x) for x in mag),
        *(float(x) for x in rws),
        *(float(x) for x in qr),
        *(float(x) for x in wr),
    )


def parse_actuator_and_telemetry(payload: bytes) -> tuple[ActuatorFrame, TelemetryFrame | None]:
    if len(payload) not in (ACTUATOR_STRUCT.size, ACTUATOR_STRUCT.size + TELEMETRY_STRUCT.size):
        raise FrameDecodeError(f"Unexpected actuator response length {len(payload)}")
    vals = ACTUATOR_STRUCT.unpack_from(payload, 0)
    act = ActuatorFrame(
        seq_ack=int(vals[0]),
        target_rx_us=int(vals[1]),
        target_tx_us=int(vals[2]),
        step_cycles_or_ns=int(vals[3]),
        rw_torque_cmd=(float(vals[4]), float(vals[5]), float(vals[6])),
        mtq_dipole_cmd=(float(vals[7]), float(vals[8]), float(vals[9])),
        tau_rl_gated=(float(vals[10]), float(vals[11]), float(vals[12])),
        tau_allocated=(float(vals[13]), float(vals[14]), float(vals[15])),
        sup_mode=int(vals[16]),
        infeasible_latch=int(vals[17]),
        rl_enabled=int(vals[18]),
        status_flags=int(vals[19]),
        crc_err_count=int(vals[20]),
        missed_steps=int(vals[21]),
    )
    tel: TelemetryFrame | None = None
    if len(payload) == ACTUATOR_STRUCT.size + TELEMETRY_STRUCT.size:
        tv = TELEMETRY_STRUCT.unpack_from(payload, ACTUATOR_STRUCT.size)
        tel = TelemetryFrame(
            tau_request=(float(tv[0]), float(tv[1]), float(tv[2])),
            rho=float(tv[3]),
            alpha=float(tv[4]),
            gamma_obs=float(tv[5]),
            cap_conf=float(tv[6]),
            g_hat=(float(tv[7]), float(tv[8]), float(tv[9])),
            b_hat=(float(tv[10]), float(tv[11]), float(tv[12])),
            block_time=tuple(int(x) for x in tv[13:22]),
            stack_hwm_bytes=int(tv[22]),
            fault_or_throttle_flags=int(tv[23]),
            temp_deci_c=int(tv[24]),
        )
    return act, tel
