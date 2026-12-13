"""Unit and fuzz tests for ICD_V4 codecs, COBS framing, CRCs, and HELLO hash gate."""

from __future__ import annotations

import random
import struct
from pathlib import Path

import numpy as np
import pytest

from codes.v4.peh.icd_v4 import (
    ACTUATOR_STRUCT,
    CFG_ACK_STRUCT,
    CFG_RESET_STRUCT,
    HDR_STRUCT,
    HEARTBEAT_STRUCT,
    HELLO_REQ_STRUCT,
    HELLO_RSP_STRUCT,
    MSG_CFG_RESET,
    MSG_SENSOR,
    SENSOR_STRUCT,
    TELEMETRY_STRUCT,
    FrameDecodeError,
    HelloMismatchError,
    HelloResponse,
    cobs_decode,
    cobs_encode,
    crc16_ccitt,
    crc32_ieee,
    expected_f32_weights_sha256,
    pack_cobs_frame,
    pack_sensor_frame,
    pack_udp_frame,
    parse_actuator_and_telemetry,
    unpack_cobs_frame,
    unpack_udp_frame,
    verify_hello,
)

V4_ROOT = Path(__file__).resolve().parents[1]
NPZ_PATH = V4_ROOT.parent / "v3" / "src" / "adcs" / "deploy" / "artifacts" / "a10_seed90001_actor.npz"


def test_icd_v4_struct_sizes() -> None:
    assert HDR_STRUCT.size == 12
    assert HELLO_REQ_STRUCT.size == 16
    assert HELLO_RSP_STRUCT.size == 128
    assert CFG_RESET_STRUCT.size == 48
    assert CFG_ACK_STRUCT.size == 16
    assert SENSOR_STRUCT.size == 104
    assert ACTUATOR_STRUCT.size == 80
    assert TELEMETRY_STRUCT.size == 96
    assert HEARTBEAT_STRUCT.size == 24


def test_standard_crc_vectors() -> None:
    assert crc16_ccitt(b"123456789") == 0x29B1
    assert crc32_ieee(b"123456789") == 0xCBF43926


def test_cobs_and_frame_fuzz_600_cases() -> None:
    rng = random.Random(70001)
    sample_pl = pack_sensor_frame(
        host_tx_us=123456,
        sim_time_us=200000,
        dt_us=200000,
        st_age_ms=10,
        valid_flags=0x7F,
        q_st_meas=np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32),
        omega_gyro_meas=np.zeros(3, dtype=np.float32),
        mag_body_meas=np.array([2e-5, -1e-5, 3e-5], dtype=np.float32),
        rw_speed_meas=np.zeros(3, dtype=np.float32),
        q_ref=np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32),
        omega_ref=np.zeros(3, dtype=np.float32),
    )
    assert len(sample_pl) == 104

    udp_ok = pack_udp_frame(MSG_SENSOR, seq=7, payload=sample_pl, flags=4)
    dec_u = unpack_udp_frame(udp_ok)
    assert dec_u.seq == 7 and dec_u.payload == sample_pl

    cobs_ok = pack_cobs_frame(MSG_SENSOR, seq=7, payload=sample_pl, flags=4)
    assert b"\x00" not in cobs_ok[:-1]
    assert cobs_ok.endswith(b"\x00")
    dec_c = unpack_cobs_frame(cobs_ok)
    assert dec_c.seq == 7 and dec_c.payload == sample_pl

    # 600 fuzz cases: truncation, bit flips, wrong payload lengths, bad COBS zeros
    for idx in range(600):
        mode = idx % 5
        if mode == 0:
            # Random garbage UDP bytes -> must raise FrameDecodeError cleanly
            raw = bytes(rng.getrandbits(8) for _ in range(rng.randint(0, 64)))
            with pytest.raises(FrameDecodeError):
                unpack_udp_frame(raw)
        elif mode == 1:
            # Single-bit flip in valid UDP packet -> CRC-32 failure
            corrupted = bytearray(udp_ok)
            pos = rng.randrange(len(corrupted))
            corrupted[pos] ^= 1 << rng.randrange(8)
            with pytest.raises(FrameDecodeError):
                unpack_udp_frame(bytes(corrupted))
        elif mode == 2:
            # Truncated UDP / COBS frame
            cut = rng.randint(0, len(udp_ok) - 1)
            with pytest.raises(FrameDecodeError):
                unpack_udp_frame(udp_ok[:cut])
            cut_c = rng.randint(0, len(cobs_ok) - 2)
            with pytest.raises(FrameDecodeError):
                unpack_cobs_frame(cobs_ok[:cut_c] + b"\x00")
        elif mode == 3:
            # Single-byte flip in valid COBS packet -> COBS or CRC-16 failure
            corrupted = bytearray(cobs_ok[:-1])
            pos = rng.randrange(len(corrupted))
            corrupted[pos] ^= rng.randint(1, 255)
            with pytest.raises(FrameDecodeError):
                unpack_cobs_frame(bytes(corrupted) + b"\x00")
        else:
            # COBS encode/decode round-trip with arbitrary zeros
            buf = bytes(0 if rng.random() < 0.25 else rng.randint(1, 255) for _ in range(rng.randint(1, 260)))
            enc = cobs_encode(buf)
            assert b"\x00" not in enc
            assert cobs_decode(enc) == buf

    # Wrong actuator payload length
    with pytest.raises(FrameDecodeError):
        parse_actuator_and_telemetry(b"\x00" * 17)

    # Header length spoofing
    bad_hdr = struct.pack("<HBBHIH", 0x56C4, 4, MSG_CFG_RESET, 999, 1, 0) + b"\x00" * 8
    bad_pkt = bad_hdr + struct.pack("<I", crc32_ieee(bad_hdr))
    with pytest.raises(FrameDecodeError):
        unpack_udp_frame(bad_pkt)


def test_verify_hello_rejects_mismatches() -> None:
    wgt_sha = expected_f32_weights_sha256(NPZ_PATH)
    good = HelloResponse(
        protocol_version=4,
        target_id=0,
        precision=0,
        arm_mode=0,
        binary_sha256="aa" * 32,
        weights_sha256=wgt_sha,
        git_commit="1349c99",
        compiler_id="gcc-c99",
        build_flags_crc32=0x12345678,
        clock_hz=0,
        uptime_us=100,
    )
    verify_hello(good, expected_weights_sha=wgt_sha, expected_target_id=0, expected_precision=0)

    with pytest.raises(HelloMismatchError):
        verify_hello(good, expected_weights_sha="00" * 32)
    with pytest.raises(HelloMismatchError):
        verify_hello(good, expected_weights_sha=wgt_sha, expected_target_id=1)
    with pytest.raises(HelloMismatchError):
        verify_hello(good, expected_weights_sha=wgt_sha, expected_binary_sha="ff" * 32)
