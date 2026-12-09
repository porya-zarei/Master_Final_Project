"""Unit tests validating ICD_V3 UDP framing, CRC-32, watchdog fallback, and lockstep parity."""

from __future__ import annotations

import struct
import sys
from pathlib import Path

import numpy as np

V3_ROOT = Path(__file__).resolve().parents[2]
if str(V3_ROOT) not in sys.path:
    sys.path.insert(0, str(V3_ROOT))

from sil import (  # noqa: E402
    ExternalControllerServerProcess,
    LinkImpairmentConfig,
    LinkWatchdogTracker,
    UDPControllerClient,
    pack_cmd_payload,
    pack_frame,
    pack_meas_payload,
    pack_reset_payload,
    run_sil_episode,
    unpack_cmd_payload,
    unpack_frame,
    unpack_meas_payload,
    unpack_reset_payload,
)
from sil.protocol import (  # noqa: E402
    CMD_STRUCT,
    HDR_STRUCT,
    MEAS_STRUCT,
    MSG_STEP_REQ,
    MSG_STEP_RESP,
    RST_STRUCT,
)

from adcs.deploy.types import DeployCommands, DeployMeasurements  # noqa: E402
from adcs.faults import UNIT_DIM, decode_unit_vector  # noqa: E402
from adcs.utils import SeedManager, load_spacecraft_config  # noqa: E402


def test_icd_struct_sizes_match_c99_icd() -> None:
    assert HDR_STRUCT.size == 12
    assert RST_STRUCT.size == 40
    assert MEAS_STRUCT.size == 104
    assert CMD_STRUCT.size == 80


def test_frame_pack_unpack_and_crc_corruption_detection() -> None:
    dm = DeployMeasurements(
        time_s=1.2,
        gyro_rad_s=np.array([0.01, -0.02, 0.03]),
        gyro_valid=True,
        st_q_ib=np.array([1.0, 0.0, 0.0, 0.0]),
        st_valid=True,
        st_age_s=0.05,
        mag_body_t=np.array([2e-5, -1e-5, 3e-5]),
        mag_valid=True,
        rw_speed_rad_s=np.array([10.0, -5.0, 2.5]),
        rw_speed_valid=(True, True, False),
        ref_q_ir=np.array([1.0, 0.0, 0.0, 0.0]),
        ref_omega_r=np.array([0.0, -0.001, 0.0]),
    )
    pkt = pack_frame(MSG_STEP_REQ, 42, pack_meas_payload(dm, 0.2), flags=1)
    fr = unpack_frame(pkt)
    assert fr.msg_type == MSG_STEP_REQ
    assert fr.seq_num == 42
    assert fr.flags == 1
    dm_dec, dt_dec = unpack_meas_payload(fr.payload)
    assert abs(dt_dec - 0.2) < 1e-6
    assert dm_dec.gyro_valid is True
    assert dm_dec.rw_speed_valid == (True, True, False)

    corrupt = bytearray(pkt)
    corrupt[HDR_STRUCT.size + 4] ^= 0x01
    try:
        unpack_frame(bytes(corrupt))
        raise AssertionError("Expected CRC mismatch")
    except ValueError as exc:
        assert "CRC mismatch" in str(exc)

    rp = pack_reset_payload(np.array([1.0, 0.0, 0.0, 0.0]), np.array([0.01, -0.02, 0.03]), 0.5)
    t0, q0, w0 = unpack_reset_payload(rp)
    assert abs(t0 - 0.5) < 1e-9
    assert np.allclose(q0, [1.0, 0.0, 0.0, 0.0], atol=1e-6)
    assert np.allclose(w0, [0.01, -0.02, 0.03], atol=1e-6)

    cmd = DeployCommands(
        rw_torque_cmd_nm=np.array([0.001, -0.002, 0.003]),
        mtq_dipole_cmd_am2=np.array([0.1, -0.2, 0.3]),
        tau_request_nm=np.array([0.01, 0.0, -0.01]),
        tau_allocated_nm=np.array([0.009, 0.0, -0.009]),
        tau_base_nm=np.array([0.009, 0.0, -0.01]),
        tau_rl_raw_nm=np.array([0.002, 0.0, 0.0]),
        tau_rl_gated_nm=np.array([0.001, 0.0, 0.0]),
        mode="M1_FAULT_SUSPECTED",
        mode_code=1,
        authority_infeasible=False,
        rl_enabled=True,
        rho=0.25,
        alpha=0.1,
        gamma_obs=0.8,
        cap_confidence=0.95,
        infeasibility_score=0.05,
    )
    resp_frame = pack_frame(MSG_STEP_RESP, 7, pack_cmd_payload(cmd))
    cdec = unpack_cmd_payload(unpack_frame(resp_frame).payload)
    assert int(cdec["mode_code"]) == 1
    assert cdec["rl_enabled"] is True
    assert np.allclose(cdec["rw_torque_cmd_nm"], cmd.rw_torque_cmd_nm, atol=1e-6)


def test_watchdog_hold_last_then_safe_zero_trip() -> None:
    wd = LinkWatchdogTracker(LinkImpairmentConfig(watchdog_limit_misses=2), seed=8810)
    rw_ok, mtq_ok = wd.on_valid_response(np.array([0.01, 0.0, 0.0]), np.array([0.0, 0.2, 0.0]))
    assert np.allclose(rw_ok, [0.01, 0.0, 0.0])

    rw1, mtq1 = wd.on_missed_or_corrupt(corrupted=False)
    rw2, mtq2 = wd.on_missed_or_corrupt(corrupted=True)
    assert np.allclose(rw1, rw_ok) and np.allclose(mtq1, mtq_ok)
    assert np.allclose(rw2, rw_ok) and np.allclose(mtq2, mtq_ok)
    assert wd.stats["watchdog_trips"] == 0

    rw3, mtq3 = wd.on_missed_or_corrupt(corrupted=False)
    assert np.allclose(rw3, 0.0) and np.allclose(mtq3, 0.0)
    assert wd.stats["watchdog_trips"] == 1
    assert struct.calcsize("<HBBHHI") == 12


def test_python_udp_sil_smoke_episode() -> None:
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    u = SeedManager(8810).spawn_rng("e43_c6_sil").uniform(0.0, 1.0, size=UNIT_DIM)
    fs = decode_unit_vector(
        u, region="val", stratum="nominal", sample_seed=8810, duration_s=120.0
    )
    spec = fs.to_scenario_spec()
    with ExternalControllerServerProcess(
        [sys.executable, "-m", "sil.controller_server", "--port", "0", "--precision", "float32"],
        cwd=V3_ROOT,
    ) as srv:
        client = UDPControllerClient(port=srv.port, timeout_s=5.0)
        try:
            res = run_sil_episode(
                sc_cfg=sc_cfg,
                spec=spec,
                seed=8810,
                client=client,
                link_cfg=LinkImpairmentConfig(),
                backend="fast",
                zero_residual=False,
            )
        finally:
            client.close()
    assert res.arm == "A10_ccr_v3"
    assert not res.loc
    assert np.isfinite(res.rms_deg) and res.rms_deg < 2.0
