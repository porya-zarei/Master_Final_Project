"""Host SIL regression tests for PEH harness + ICD_V4 C99 server (Mode L, Mode RT, P-H5)."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

V4_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = V4_ROOT.parents[1]
V3_ROOT = V4_ROOT.parent / "v3"
V3_SRC = V3_ROOT / "src"
for p in (str(REPO_ROOT), str(V3_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from adcs.faults import decode_unit_vector
from adcs.faults.space import UNIT_DIM
from adcs.utils import SeedManager, load_spacecraft_config

from codes.v4.peh import (
    ExternalSilServer,
    HelloMismatchError,
    ImpairedTransport,
    TcpCobsTransport,
    UdpTransport,
    expected_f32_weights_sha256,
    get_wsl_host_ip,
    run_inproc_float32_baseline,
    run_pil_episode,
    verify_hello,
)

NPZ_PATH = V3_SRC / "adcs" / "deploy" / "artifacts" / "a10_seed90001_actor.npz"
WSL_BIN = "/mnt/e/Education/Master/Final_Project/codes/v4/icd/ccr_v4_sil_server"


def _has_wsl_sil() -> bool:
    return shutil.which("wsl") is not None and (V4_ROOT / "icd" / "ccr_v4_sil_server").exists()


def _make_spec(seed: int, *, duration_s: float = 160.0):
    strata = ("nominal", "bias_stiction", "partial_eff", "combined", "mismatch")
    strat = strata[seed % len(strata)]
    u = SeedManager(seed).spawn_rng("v4_p1_test").uniform(0.0, 1.0, size=UNIT_DIM)
    return decode_unit_vector(
        u, region="val", stratum=strat, sample_seed=seed, duration_s=duration_s
    ).to_scenario_spec()


@pytest.mark.skipif(not _has_wsl_sil(), reason="WSL2 ccr_v4_sil_server binary not present")
def test_live_hello_gate_and_mode_l_udp_cobs_parity() -> None:
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    wsl_ip = get_wsl_host_ip()
    spec = _make_spec(70000, duration_s=160.0)
    ref_rms, _ref_pk, ref_loc = run_inproc_float32_baseline(
        sc_cfg=sc_cfg, spec=spec, seed=70000, npz_path=NPZ_PATH, zero_residual=False
    )

    # UDP Mode L parity + live HELLO gate check
    cmd_udp = ["wsl", "-d", "Ubuntu", "bash", "-lc", f"{WSL_BIN} --udp 19111 --any"]
    with ExternalSilServer(cmd_udp) as srv:
        tr = UdpTransport(wsl_ip, srv.port, timeout_s=2.0)
        tr.connect()
        try:
            rsp = tr.send_hello()
            assert rsp.weights_sha256 == expected_f32_weights_sha256(NPZ_PATH)
            with pytest.raises(HelloMismatchError):
                verify_hello(rsp, expected_weights_sha="00" * 32)
            res = run_pil_episode(
                sc_cfg=sc_cfg, spec=spec, seed=70000, transport=tr, npz_path=NPZ_PATH,
                zero_residual=False, run_mode="L", expected_target_id=0, expected_precision=0,
            )
            assert res.loc == ref_loc
            assert abs(res.rms_deg - ref_rms) <= 0.002
        finally:
            tr.close()

    # TCP-COBS Mode L parity
    cmd_cobs = ["wsl", "-d", "Ubuntu", "bash", "-lc", f"{WSL_BIN} --tcp-cobs 19112 --any"]
    with ExternalSilServer(cmd_cobs) as srv:
        tr_c = TcpCobsTransport(wsl_ip, srv.port, timeout_s=2.0)
        tr_c.connect()
        try:
            res_c = run_pil_episode(
                sc_cfg=sc_cfg, spec=spec, seed=70000, transport=tr_c, npz_path=NPZ_PATH,
                zero_residual=False, run_mode="L", expected_target_id=0, expected_precision=0,
            )
            assert res_c.loc == ref_loc
            assert abs(res_c.rms_deg - ref_rms) <= 0.002
        finally:
            tr_c.close()


@pytest.mark.skipif(not _has_wsl_sil(), reason="WSL2 ccr_v4_sil_server binary not present")
def test_mode_rt_and_fault_injection_recovery() -> None:
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    wsl_ip = get_wsl_host_ip()
    spec = _make_spec(70001, duration_s=10.0)

    cmd = ["wsl", "-d", "Ubuntu", "bash", "-lc", f"{WSL_BIN} --udp 19113 --any"]
    with ExternalSilServer(cmd) as srv:
        raw_tr = UdpTransport(wsl_ip, srv.port, timeout_s=0.15)
        imp_tr = ImpairedTransport(
            raw_tr,
            seed=70001,
            force_drop_steps={5, 6, 7},
            force_corrupt_steps={15, 16},
        )
        imp_tr.connect()
        try:
            res = run_pil_episode(
                sc_cfg=sc_cfg,
                spec=spec,
                seed=70001,
                transport=imp_tr,
                npz_path=NPZ_PATH,
                zero_residual=False,
                run_mode="RT",
                nan_inject_steps={22, 23},
                mid_episode_restart_step=30,
                restart_callback=lambda: srv.kill_and_restart("Ubuntu"),
                peh_jitter_warn_ms=20.0,
            )
            assert res.dropped_packets == 3
            assert res.corrupted_packets == 2
            assert res.watchdog_trips >= 1
            assert np.isfinite(res.rms_deg)
            assert res.max_target_step_us < 40000.0
        finally:
            imp_tr.close()
