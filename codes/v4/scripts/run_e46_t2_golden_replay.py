"""Execute E-46 (V4-P3): T2 Raspberry Pi 5 Dual-Kernel & Dual-Precision Golden Replay."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import struct
import sys
import tempfile
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal

import numpy as np
import paramiko

V4_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = V4_ROOT.parents[1]
V3_ROOT = V4_ROOT.parent / "v3"
V3_SRC = V3_ROOT / "src"
for p in (str(REPO_ROOT), str(V3_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from adcs.control.reference import NadirReferenceGenerator
from adcs.deploy import CCRController
from adcs.deploy.types import DeployMeasurements
from adcs.faults import FaultInjector, decode_unit_vector
from adcs.faults.space import UNIT_DIM, ScenarioSpec
from adcs.sensors import SensorSuite
from adcs.simulation.fast import FastSimulatorBackend
from adcs.utils import SeedManager, SpacecraftConfig, load_spacecraft_config
from adcs.utils.quaternion import quat_from_axis_angle, quat_multiply
from adcs.utils.seeding import EpisodeSeedBundle

from codes.v4.peh import (
    ExternalSilServer,
    UdpTransport,
    expected_f32_weights_sha256,
    expected_f64_weights_sha256,
    get_wsl_host_ip,
    run_inproc_float32_baseline,
    run_pil_episode,
    verify_hello,
)
from codes.v4.peh.icd_v4 import (
    FLAG_STEP_RESP_PAIR,
    FLAG_ZERO_RES,
    MSG_CFG_RESET,
    MSG_SENSOR,
    PREC_FLOAT32,
    PREC_FLOAT64,
    RUN_MODE_L,
    TGT_T2_RPI5,
    VALID_GYRO,
    VALID_MAG,
    VALID_REF,
    VALID_RW0,
    VALID_RW1,
    VALID_RW2,
    VALID_ST,
    pack_config_reset,
    pack_sensor_frame,
    parse_actuator_and_telemetry,
)

NPZ_PATH = V3_SRC / "adcs" / "deploy" / "artifacts" / "a10_seed90001_actor.npz"
E45_GOLDEN_CSV = V4_ROOT / "experiments" / "E045_t1_bringup_golden" / "e45_openloop_golden.csv"
OUT_DIR = V4_ROOT / "experiments" / "E046_t2_bringup_golden"
WSL_BIN = "/mnt/e/Education/Master/Final_Project/codes/v4/icd/ccr_v4_sil_server"

STRATA_6 = ("nominal", "bias_stiction", "partial_eff", "combined", "mismatch", "hard_infeas_probe")
STRATA_5 = ("nominal", "bias_stiction", "partial_eff", "combined", "mismatch")
BLOCK_NAMES = (
    "MEKF",
    "RLS",
    "LVLH_ESO",
    "LQR_Latch",
    "Symptoms",
    "Supervisor_M3",
    "Actor_Gate",
    "Allocator",
    "Total",
)
MODE_CODE_MAP = {
    "M0_NOMINAL": 0,
    "M1_SUSPECTED_DEGRADATION": 1,
    "M2_CONFIRMED_DEGRADATION": 2,
    "M3_UNKNOWN_INVALID_UNSAFE": 3,
    "M4_RECOVERY": 4,
}


def _make_e43_golden_spec(idx: int) -> tuple[int, str, bool, ScenarioSpec]:
    seed = 8760 + idx
    strat = STRATA_6[idx % len(STRATA_6)]
    zero_res = idx >= 45
    u = SeedManager(seed).spawn_rng("e43_c4_golden").uniform(0.0, 1.0, size=UNIT_DIM)
    fs = decode_unit_vector(u, region="val", stratum=strat, sample_seed=seed, duration_s=160.0)
    return seed, strat, zero_res, fs.to_scenario_spec()


def _make_v4_p3_spec(seed: int) -> tuple[str, ScenarioSpec]:
    strat = STRATA_5[(seed - 70210) % len(STRATA_5)]
    u = SeedManager(seed).spawn_rng("v4_p3_dev").uniform(0.0, 1.0, size=UNIT_DIM)
    fs = decode_unit_vector(u, region="val", stratum=strat, sample_seed=seed, duration_s=160.0)
    return strat, fs.to_scenario_spec()


def _init_episode_state(
    sc_cfg: SpacecraftConfig, spec: ScenarioSpec, seed: int
) -> tuple[
    FastSimulatorBackend,
    NadirReferenceGenerator,
    SensorSuite,
    FaultInjector,
    Any,
    np.ndarray,
    np.ndarray,
]:
    sim = FastSimulatorBackend(sc_cfg)
    refgen = NadirReferenceGenerator()
    sen = SensorSuite(None, n_rw=sc_cfg.reaction_wheels.count)
    inj = FaultInjector(sc_cfg, spec.events)

    sb = EpisodeSeedBundle.from_episode_seed(seed)
    init_rng = SeedManager(sb.initial_state_seed).spawn_rng("init")
    nu0 = float(init_rng.uniform(0.0, 360.0))
    st0 = FastSimulatorBackend(sc_cfg).reset(true_anomaly_deg_init=nu0)
    ref0 = refgen.compute(st0.time_s, st0.position_eci_m, st0.velocity_eci_m_s)
    axis = init_rng.normal(size=3)
    axis = axis / max(float(np.linalg.norm(axis)), 1e-9)
    q_init = quat_multiply(
        ref0.q_ir, quat_from_axis_angle(axis, np.deg2rad(spec.initial_attitude_err_deg))
    )
    w_dir = init_rng.normal(size=3)
    w_dir = w_dir / max(float(np.linalg.norm(w_dir)), 1e-9)
    w_init = ref0.omega_ref_inertial_in_ref_rad_s + w_dir * spec.initial_rate_err_rad_s

    tr_state = sim.reset(
        q_ib_init=q_init,
        omega_body_init=w_init,
        wheel_momentum_init=np.asarray(spec.initial_wheel_momentum_nms, dtype=np.float64),
        true_anomaly_deg_init=nu0,
    )
    refgen.reset()
    sen.reset(seed=sb.sensor_noise_seed, q_ib_init=q_init)
    return sim, refgen, sen, inj, tr_state, q_init, w_init


def _valid_flags(meas: Any) -> int:
    vf = VALID_REF
    if meas.gyro_valid:
        vf |= VALID_GYRO
    if meas.star_tracker_valid:
        vf |= VALID_ST
    if meas.mag_valid:
        vf |= VALID_MAG
    if bool(meas.rw_speed_valid[0]):
        vf |= VALID_RW0
    if bool(meas.rw_speed_valid[1]):
        vf |= VALID_RW1
    if bool(meas.rw_speed_valid[2]):
        vf |= VALID_RW2
    return vf


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as fp:
        w = csv.DictWriter(fp, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def _ssh_status(host: str, user: str, pw: str) -> tuple[str, str, str]:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(host, username=user, password=pw, timeout=10)
    try:
        _, out, _ = c.exec_command(
            "echo THROTTLED=$(vcgencmd get_throttled); "
            "echo TEMP=$(vcgencmd measure_temp); "
            "echo UNAME=$(uname -r)"
        )
        txt = out.read().decode("utf-8", errors="replace")
        th, tp, un = "unknown", "unknown", "unknown"
        for line in txt.splitlines():
            if line.startswith("THROTTLED="):
                th = line.split("=", 1)[1].strip()
            elif line.startswith("TEMP="):
                tp = line.split("=", 1)[1].strip()
            elif line.startswith("UNAME="):
                un = line.split("=", 1)[1].strip()
        return th, tp, un
    finally:
        c.close()


def _replay_one_openloop_t2(
    *,
    t2_tr: UdpTransport,
    host_tr: UdpTransport,
    sc_cfg: SpacecraftConfig,
    spec: ScenarioSpec,
    seed: int,
    stratum: str,
    zero_residual: bool,
    group_label: str,
    seq_start: int,
    outlier_log: list[dict[str, Any]],
) -> tuple[dict[str, Any], np.ndarray, int]:
    sim, refgen, sen, inj, tr_state, q_init, w_init = _init_episode_state(sc_cfg, spec, seed)
    dt = float(sc_cfg.simulation.control_period_s)
    dt_us = round(dt * 1e6)
    n_steps = round(spec.duration_s / dt)

    cfg_pl = pack_config_reset(
        seed,
        zero_residual=zero_residual,
        run_mode=RUN_MODE_L,
        step_dt_us=dt_us,
        t0_us=0,
        q_init=q_init,
        omega_init=w_init,
    )
    seq = seq_start
    cfg_flags = FLAG_ZERO_RES if zero_residual else 0
    host_tr.exchange(MSG_CFG_RESET, seq=seq, payload=cfg_pl, flags=cfg_flags)
    t2_tr.exchange(MSG_CFG_RESET, seq=seq, payload=cfg_pl, flags=cfg_flags)
    seq += 1

    base_flags = cfg_flags | FLAG_STEP_RESP_PAIR
    max_drw = max_dmtq = max_drl = max_dtau_body = 0.0
    max_drho = max_dalpha = max_dgamma = 0.0
    mode_mismatch_steps = max_consec_mode_mismatch = cur_consec_mismatch = 0
    max_minflt = max_majflt = 0
    max_temp_c = -100.0
    rtts_us: list[float] = []
    ns_mat = np.zeros((n_steps, 9), dtype=np.uint32)

    for k in range(n_steps):
        t_k = float(tr_state.time_s)
        af, sf = inj.evaluate(t_k)
        sim.set_fault_state(af)
        meas = sen.measure(tr_state, dt_s=dt, faults=sf)
        rf = refgen.compute(t_k, tr_state.position_eci_m, tr_state.velocity_eci_m_s)

        pl = pack_sensor_frame(
            host_tx_us=0,
            sim_time_us=round(t_k * 1e6),
            dt_us=dt_us,
            st_age_ms=round(meas.star_tracker_age_s * 1e3),
            valid_flags=_valid_flags(meas),
            q_st_meas=meas.star_tracker_q_ib,
            omega_gyro_meas=meas.gyro_rad_s,
            mag_body_meas=meas.mag_body_t,
            rw_speed_meas=meas.rw_speed_rad_s,
            q_ref=rf.q_ir,
            omega_ref=rf.omega_ref_inertial_in_ref_rad_s,
        )
        fr_h, _ = host_tr.exchange(MSG_SENSOR, seq=seq, payload=pl, flags=base_flags)
        fr, rtt_us = t2_tr.exchange(MSG_SENSOR, seq=seq, payload=pl, flags=base_flags)
        seq += 1
        rtts_us.append(rtt_us)

        ref_act, ref_tel = parse_actuator_and_telemetry(fr_h.payload)
        act, tel = parse_actuator_and_telemetry(fr.payload)
        assert ref_tel is not None and tel is not None
        ns_mat[k, :] = np.asarray(tel.block_time, dtype=np.uint32)
        minflt = (tel.stack_hwm_bytes >> 16) & 0xFFFF
        majflt = tel.stack_hwm_bytes & 0xFFFF
        max_minflt = max(max_minflt, minflt)
        max_majflt = max(max_majflt, majflt)
        max_temp_c = max(max_temp_c, float(tel.temp_deci_c) * 0.1)

        drw = float(np.max(np.abs(np.asarray(act.rw_torque_cmd) - np.asarray(ref_act.rw_torque_cmd))))
        dmtq = float(np.max(np.abs(np.asarray(act.mtq_dipole_cmd) - np.asarray(ref_act.mtq_dipole_cmd))))
        drl = float(np.max(np.abs(np.asarray(act.tau_rl_gated) - np.asarray(ref_act.tau_rl_gated))))

        b_vec = np.asarray(meas.mag_body_t, dtype=np.float64)
        tau_rw_d = np.asarray(act.rw_torque_cmd, dtype=np.float64) - np.asarray(
            ref_act.rw_torque_cmd, dtype=np.float64
        )
        mtq_d = np.asarray(act.mtq_dipole_cmd, dtype=np.float64) - np.asarray(
            ref_act.mtq_dipole_cmd, dtype=np.float64
        )
        dtau_mtq = np.cross(mtq_d, b_vec) if bool(meas.mag_valid) else np.zeros(3)
        dtau_body = float(np.linalg.norm(tau_rw_d) + np.linalg.norm(dtau_mtq))

        drho = abs(float(tel.rho) - float(ref_tel.rho))
        dalpha = abs(float(tel.alpha) - float(ref_tel.alpha))
        dgamma = abs(float(tel.gamma_obs) - float(ref_tel.gamma_obs))

        max_drw = max(max_drw, drw)
        max_dmtq = max(max_dmtq, dmtq)
        max_drl = max(max_drl, drl)
        max_dtau_body = max(max_dtau_body, dtau_body)
        max_drho = max(max_drho, drho)
        max_dalpha = max(max_dalpha, dalpha)
        max_dgamma = max(max_dgamma, dgamma)

        if act.sup_mode != ref_act.sup_mode:
            mode_mismatch_steps += 1
            cur_consec_mismatch += 1
            max_consec_mode_mismatch = max(max_consec_mode_mismatch, cur_consec_mismatch)
        else:
            cur_consec_mismatch = 0

        if drw > 1e-4 or dmtq > 2e-2 or drl > 1e-4:
            outlier_log.append(
                {
                    "group": group_label,
                    "seed": seed,
                    "step": k,
                    "drw": drw,
                    "dmtq": dmtq,
                    "dtau_body": dtau_body,
                }
            )

        tr_state = sim.step(
            np.asarray(ref_act.rw_torque_cmd, dtype=np.float64),
            np.asarray(ref_act.mtq_dipole_cmd, dtype=np.float64),
            dt,
        ).truth

    tot_us = ns_mat[:, 8].astype(np.float64) * 1e-3
    row = {
        "group": group_label,
        "seed": seed,
        "stratum": stratum,
        "arm": "A7Z_zero_residual" if zero_residual else "A10_ccr_v3",
        "steps": n_steps,
        "max_drw_nm": max_drw,
        "max_dmtq_am2": max_dmtq,
        "max_drl_nm": max_drl,
        "max_dtau_body_nm": max_dtau_body,
        "max_drho": max_drho,
        "max_dalpha": max_dalpha,
        "max_dgamma": max_dgamma,
        "mode_mismatch_steps": mode_mismatch_steps,
        "max_consec_mode_mismatch": max_consec_mode_mismatch,
        "max_minflt": max_minflt,
        "max_majflt": max_majflt,
        "max_soc_temp_c": round(max_temp_c, 1),
        "mean_rtt_us": float(np.mean(rtts_us)),
        "p99_rtt_us": float(np.percentile(rtts_us, 99)),
        "med_step_us": float(np.median(tot_us)),
        "p99_step_us": float(np.percentile(tot_us, 99)),
        "max_step_us": float(np.max(tot_us)),
        "pass_pil_tol": bool(
            max_drw <= 1e-4
            and max_drl <= 1e-4
            and (max_dmtq <= 2e-2 or max_dtau_body <= 1e-5)
            and max_consec_mode_mismatch <= 1
        ),
    }
    return row, ns_mat, seq


def _run_closedloop_suite(
    *,
    sc_cfg: SpacecraftConfig,
    t2_ip: str,
    port: int,
    prec_flag: int,
    expected_bin_sha: str,
) -> list[dict[str, Any]]:
    py_prec: Literal["float32", "float64"] = "float64" if prec_flag == PREC_FLOAT64 else "float32"
    rows: list[dict[str, Any]] = []
    utr = UdpTransport(t2_ip, port, timeout_s=2.0)
    utr.connect()
    try:
        for seed in range(70210, 70215):
            strat, spec = _make_v4_p3_spec(seed)
            for zero_res in (False, True):
                py_rms, py_pk, py_loc = run_inproc_float32_baseline(
                    sc_cfg=sc_cfg,
                    spec=spec,
                    seed=seed,
                    npz_path=NPZ_PATH,
                    zero_residual=zero_res,
                    precision=py_prec,
                )
                res = run_pil_episode(
                    sc_cfg=sc_cfg,
                    spec=spec,
                    seed=seed,
                    transport=utr,
                    npz_path=NPZ_PATH,
                    zero_residual=zero_res,
                    run_mode="L",
                    expected_target_id=TGT_T2_RPI5,
                    expected_precision=prec_flag,
                    expected_binary_sha=expected_bin_sha,
                )
                d = asdict(res)
                d["stratum"] = strat
                d["py_prec"] = py_prec
                d["py_rms_deg"] = py_rms
                d["py_peak_deg"] = py_pk
                d["py_loc"] = py_loc
                d["delta_rms_deg"] = abs(res.rms_deg - py_rms)
                d["loc_agree"] = bool(res.loc == py_loc)
                rows.append(d)
    finally:
        utr.close()
    return rows


def _run_pure_f64_on_target(
    *,
    sc_cfg: SpacecraftConfig,
    ssh_host: str,
    ssh_user: str,
    ssh_pass: str,
) -> list[dict[str, Any]]:
    rst_struct = struct.Struct("<cB7sd4d3d")
    sin_struct = struct.Struct("<c2d2I3d4dd3d3d4d3d")
    sout_struct = struct.Struct("<12dB7s")

    buf = bytearray()
    py_outputs: list[tuple[int, str, int, list[tuple[np.ndarray, np.ndarray, np.ndarray, int]]]] = []
    ctrl = CCRController(NPZ_PATH, precision="float64", zero_residual=False)

    for seed in range(70210, 70215):
        strat, spec = _make_v4_p3_spec(seed)
        sim, refgen, sen, inj, tr_state, q_init, w_init = _init_episode_state(sc_cfg, spec, seed)
        ctrl.reset(q_ib_init=q_init, omega_init=w_init, time_s=0.0)
        dt = float(sc_cfg.simulation.control_period_s)
        n_steps = round(spec.duration_s / dt)

        buf.extend(rst_struct.pack(b"R", 0, b"\x00" * 7, 0.0, *q_init.tolist(), *w_init.tolist()))
        ep_ref: list[tuple[np.ndarray, np.ndarray, np.ndarray, int]] = []
        for _ in range(n_steps):
            t_k = float(tr_state.time_s)
            af, sf = inj.evaluate(t_k)
            sim.set_fault_state(af)
            meas = sen.measure(tr_state, dt_s=dt, faults=sf)
            rf = refgen.compute(t_k, tr_state.position_eci_m, tr_state.velocity_eci_m_s)
            buf.extend(
                sin_struct.pack(
                    b"S",
                    t_k,
                    dt,
                    _valid_flags(meas),
                    0,
                    *meas.gyro_rad_s.tolist(),
                    *meas.star_tracker_q_ib.tolist(),
                    float(meas.star_tracker_age_s),
                    *meas.mag_body_t.tolist(),
                    *meas.rw_speed_rad_s.tolist(),
                    *rf.q_ir.tolist(),
                    *rf.omega_ref_inertial_in_ref_rad_s.tolist(),
                )
            )
            dm = DeployMeasurements(
                time_s=meas.time_s,
                gyro_rad_s=meas.gyro_rad_s,
                gyro_valid=meas.gyro_valid,
                st_q_ib=meas.star_tracker_q_ib,
                st_valid=meas.star_tracker_valid,
                st_age_s=meas.star_tracker_age_s,
                mag_body_t=meas.mag_body_t,
                mag_valid=meas.mag_valid,
                rw_speed_rad_s=meas.rw_speed_rad_s,
                rw_speed_valid=meas.rw_speed_valid,
                ref_q_ir=rf.q_ir,
                ref_omega_r=rf.omega_ref_inertial_in_ref_rad_s,
            )
            cmd = ctrl.step(dm, dt)
            ep_ref.append(
                (
                    cmd.rw_torque_cmd_nm.copy(),
                    cmd.mtq_dipole_cmd_am2.copy(),
                    cmd.tau_rl_gated_nm.copy(),
                    MODE_CODE_MAP[cmd.mode],
                )
            )
            tr_state = sim.step(cmd.rw_torque_cmd_nm, cmd.mtq_dipole_cmd_am2, dt).truth
        py_outputs.append((seed, strat, n_steps, ep_ref))

    with tempfile.TemporaryDirectory() as td:
        in_p = Path(td) / "f64_in.bin"
        out_p = Path(td) / "f64_out.bin"
        in_p.write_bytes(bytes(buf))
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(ssh_host, username=ssh_user, password=ssh_pass, timeout=10)
        try:
            sftp = client.open_sftp()
            try:
                sftp.put(str(in_p), "/tmp/e46_f64_in.bin")
            finally:
                sftp.close()
            _, stdout, stderr = client.exec_command(
                "$HOME/ccr_v4_t2/codes/v4/targets/rpi5/test_t2_f64_parity "
                "< /tmp/e46_f64_in.bin > /tmp/e46_f64_out.bin",
                timeout=60,
            )
            rc = stdout.channel.recv_exit_status()
            if rc != 0:
                raise RuntimeError(f"test_t2_f64_parity rc={rc}: {stderr.read().decode()}")
            sftp = client.open_sftp()
            try:
                sftp.get("/tmp/e46_f64_out.bin", str(out_p))
            finally:
                sftp.close()
        finally:
            client.close()
        raw_out = out_p.read_bytes()

    rows: list[dict[str, Any]] = []
    offset = 0
    for seed, strat, n_steps, ep_ref in py_outputs:
        max_rw = max_mtq = max_rl = 0.0
        mode_mis = 0
        for rw_py, mtq_py, rl_py, m_py in ep_ref:
            vals = sout_struct.unpack_from(raw_out, offset)
            offset += sout_struct.size
            max_rw = max(max_rw, float(np.max(np.abs(np.asarray(vals[0:3]) - rw_py))))
            max_mtq = max(max_mtq, float(np.max(np.abs(np.asarray(vals[3:6]) - mtq_py))))
            max_rl = max(max_rl, float(np.max(np.abs(np.asarray(vals[6:9]) - rl_py))))
            if int(vals[12]) != m_py:
                mode_mis += 1
        rows.append(
            {
                "seed": seed,
                "stratum": strat,
                "arm": "A10_ccr_v3",
                "steps": n_steps,
                "max_drw_nm": max_rw,
                "max_dmtq_am2": max_mtq,
                "max_drl_nm": max_rl,
                "mode_mismatch_steps": mode_mis,
                "pass_ph6_f64": bool(
                    max_rw <= 1e-11 and max_mtq <= 1e-9 and max_rl <= 1e-11 and mode_mis == 0
                ),
            }
        )
    if offset != len(raw_out):
        raise RuntimeError(f"Trailing bytes in f64_out.bin: {len(raw_out) - offset}")
    return rows


def _parse_cyclictest(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    txt = path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"Min:\s*(\d+)\s+Act:\s*(\d+)\s+Avg:\s*(\d+)\s+Max:\s*(\d+)", txt)
    if not m:
        return {"raw": txt.strip()}
    return {
        "min_us": int(m.group(1)),
        "act_us": int(m.group(2)),
        "avg_us": int(m.group(3)),
        "max_us": int(m.group(4)),
    }


def _write_combined_outputs() -> None:
    stock_p = OUT_DIR / "e46_stock_summary.json"
    rt_p = OUT_DIR / "e46_rt_summary.json"
    if not (stock_p.exists() and rt_p.exists()):
        return
    stock = json.loads(stock_p.read_text(encoding="utf-8"))
    rt = json.loads(rt_p.read_text(encoding="utf-8"))
    cyc_stock = _parse_cyclictest(OUT_DIR / "cyclictest_stock.txt")
    cyc_rt = _parse_cyclictest(OUT_DIR / "cyclictest_rt.txt")
    combined = {
        "experiment_id": "E-46",
        "phase": "V4-P3",
        "target": "T2_RASPBERRY_PI_5",
        "cyclictest_stock": cyc_stock,
        "cyclictest_rt": cyc_rt,
        "stock": stock,
        "rt": rt,
        "overall_pass": bool(
            stock["overall_pass"]
            and rt["overall_pass"]
            and stock["throttled_pre"] == "throttled=0x0"
            and stock["throttled_post"] == "throttled=0x0"
            and rt["throttled_pre"] == "throttled=0x0"
            and rt["throttled_post"] == "throttled=0x0"
        ),
    }
    (OUT_DIR / "e46_summary.json").write_text(
        json.dumps(combined, indent=2) + "\n", encoding="utf-8"
    )
    rt_tot = rt["timing_and_page_faults"]
    st_tot = stock["timing_and_page_faults"]
    md = [
        "# E-46 Combined Report — `V4-P3` T2 `Raspberry Pi 5` Dual-Kernel & Dual-Precision Bring-Up",
        "",
        (
            f"- **Stock Kernel (`{stock['kernel_uname']}`):** open-loop PASS=`{stock['openloop_f32']['pass_all_episodes']}`, "
            f"soft-RT max step=`{st_tot['total_max_us']} us`, page faults=`{st_tot['max_minflt']}/{st_tot['max_majflt']}`, "
            f"throttled=`{stock['throttled_post']}`"
        ),
        (
            f"- **PREEMPT_RT Kernel (`{rt['kernel_uname']}`):** open-loop PASS=`{rt['openloop_f32']['pass_all_episodes']}`, "
            f"soft-RT max step=`{rt_tot['total_max_us']} us` (`{rt_tot['pct_of_200ms_step']}%` of `200 ms`), "
            f"page faults=`{rt_tot['max_minflt']}/{rt_tot['max_majflt']}`, throttled=`{rt['throttled_post']}`"
        ),
        f"- **`cyclictest` (`100k` × `1 ms`):** Stock=`{cyc_stock}`, PREEMPT_RT=`{cyc_rt}`",
        (
            f"- **Pure `float64` `P-H6` On-Target Parity (RT):** max `|dRW|={rt['pure_f64_parity']['max_drw_nm']:.3e} N*m`, "
            f"PASS=`{rt['pure_f64_parity']['pass_p_h6_f64']}`"
        ),
        f"- **Overall `E-46` PASS:** `{combined['overall_pass']}`",
    ]
    (OUT_DIR / "e46_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Execute E-46 T2 Raspberry Pi 5 golden replay.")
    ap.add_argument("--kernel-tag", choices=("stock", "rt"), default="stock")
    ap.add_argument("--t2-ip", default=os.environ.get("CCR_T2_ETH_LINKLOCAL_IP", "<RPI_ETH_LINKLOCAL_IP>"))
    ap.add_argument("--ssh-host", default=os.environ.get("CCR_T2_WLAN_IP", "<RPI_WLAN_IP>"))
    ap.add_argument("--ssh-user", default=os.environ.get("CCR_T2_USER", "<T2_USER>"))
    ap.add_argument("--ssh-pass", default=os.environ.get("CCR_T2_PASS", ""))
    ap.add_argument("--port-f32", type=int, default=55400)
    ap.add_argument("--port-f64", type=int, default=55401)
    args = ap.parse_args(argv)

    t0_wall = time.perf_counter()
    tag = args.kernel_tag
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    env_path = OUT_DIR / f"t2_env_{tag}.json"
    env_doc = json.loads(env_path.read_text(encoding="utf-8"))
    exp_f32_bin = str(env_doc["binary_sha256"]["ccr_t2_f32"])
    exp_f64_bin = str(env_doc["binary_sha256"]["ccr_t2_f64"])
    exp_f32_wgt = expected_f32_weights_sha256(NPZ_PATH)
    expected_f64_weights_sha256(NPZ_PATH)

    th_pre, temp_pre, uname_r = _ssh_status(args.ssh_host, args.ssh_user, args.ssh_pass)
    if th_pre != "throttled=0x0":
        raise RuntimeError(f"T2 throttled before {tag} run: {th_pre}")

    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")

    # Load E-45 T1 summary bounds for P-H6 cross-target check on 8760..8809
    e45_t1_rw_max = 0.0
    if E45_GOLDEN_CSV.exists():
        with E45_GOLDEN_CSV.open("r", encoding="utf-8") as fp:
            for r in csv.DictReader(fp):
                if r["group"] == "e43_c4_golden":
                    e45_t1_rw_max = max(e45_t1_rw_max, float(r["max_drw_nm"]))

    # Build task list (50 E-43 C4 + 20 V4-P3 dev)
    ol_tasks: list[tuple[int, str, bool, ScenarioSpec, str]] = []
    for idx in range(50):
        seed, strat, zero_res, spec = _make_e43_golden_spec(idx)
        ol_tasks.append((seed, strat, zero_res, spec, "e43_c4_golden"))
    for seed in range(70210, 70220):
        strat, spec = _make_v4_p3_spec(seed)
        for zero_res in (False, True):
            ol_tasks.append((seed, strat, zero_res, spec, "v4_p3_dev"))

    wsl_ip = get_wsl_host_ip("Ubuntu")
    cmd_udp = ["wsl", "-d", "Ubuntu", "bash", "-lc", f"{WSL_BIN} --udp 19136 --any"]

    openloop_rows: list[dict[str, Any]] = []
    outlier_log: list[dict[str, Any]] = []
    all_ns: list[np.ndarray] = []

    t2_tr = UdpTransport(args.t2_ip, args.port_f32, timeout_s=2.0)
    t2_tr.connect()
    try:
        hello = t2_tr.send_hello(seq=1)
        verify_hello(
            hello,
            expected_weights_sha=exp_f32_wgt,
            expected_target_id=TGT_T2_RPI5,
            expected_precision=PREC_FLOAT32,
            expected_binary_sha=exp_f32_bin,
        )
        seq = 100
        with ExternalSilServer(cmd_udp) as srv_host:
            host_tr = UdpTransport(wsl_ip, srv_host.port, timeout_s=2.0)
            host_tr.connect()
            try:
                for seed, strat, zero_res, spec, grp_lbl in ol_tasks:
                    row, ns_mat, seq = _replay_one_openloop_t2(
                        t2_tr=t2_tr,
                        host_tr=host_tr,
                        sc_cfg=sc_cfg,
                        spec=spec,
                        seed=seed,
                        stratum=strat,
                        zero_residual=zero_res,
                        group_label=grp_lbl,
                        seq_start=seq,
                        outlier_log=outlier_log,
                    )
                    openloop_rows.append(row)
                    all_ns.append(ns_mat)
            finally:
                host_tr.close()
    finally:
        t2_tr.close()

    _write_csv(OUT_DIR / f"e46_{tag}_openloop_f32.csv", openloop_rows)

    stacked = np.vstack(all_ns)
    block_rows: list[dict[str, Any]] = []
    for b_idx, b_name in enumerate(BLOCK_NAMES):
        col = stacked[:, b_idx].astype(np.float64)
        med_ns = float(np.median(col))
        p95_ns = float(np.percentile(col, 95))
        p99_ns = float(np.percentile(col, 99))
        max_ns = float(np.max(col))
        block_rows.append(
            {
                "block": b_name,
                "samples": int(col.size),
                "median_ns": round(med_ns, 1),
                "p95_ns": round(p95_ns, 1),
                "p99_ns": round(p99_ns, 1),
                "max_ns": int(max_ns),
                "median_us": round(med_ns * 1e-3, 3),
                "p95_us": round(p95_ns * 1e-3, 3),
                "p99_us": round(p99_ns * 1e-3, 3),
                "max_us": round(max_ns * 1e-3, 3),
                "pct_of_200ms_step": round((max_ns * 1e-3) / 200_000.0 * 100.0, 4),
            }
        )
    _write_csv(OUT_DIR / f"e46_{tag}_block_timing_f32.csv", block_rows)

    closed_f32 = _run_closedloop_suite(
        sc_cfg=sc_cfg,
        t2_ip=args.t2_ip,
        port=args.port_f32,
        prec_flag=PREC_FLOAT32,
        expected_bin_sha=exp_f32_bin,
    )
    _write_csv(OUT_DIR / f"e46_{tag}_closedloop_f32.csv", closed_f32)

    closed_f64_udp = _run_closedloop_suite(
        sc_cfg=sc_cfg,
        t2_ip=args.t2_ip,
        port=args.port_f64,
        prec_flag=PREC_FLOAT64,
        expected_bin_sha=exp_f64_bin,
    )
    _write_csv(OUT_DIR / f"e46_{tag}_closedloop_f64_udp.csv", closed_f64_udp)

    pure_f64 = _run_pure_f64_on_target(
        sc_cfg=sc_cfg, ssh_host=args.ssh_host, ssh_user=args.ssh_user, ssh_pass=args.ssh_pass
    )
    _write_csv(OUT_DIR / f"e46_{tag}_pure_f64_parity.csv", pure_f64)

    th_post, temp_post, _ = _ssh_status(args.ssh_host, args.ssh_user, args.ssh_pass)

    tot_blk = block_rows[-1]
    t2_e43_rw_max = max(
        float(r["max_drw_nm"]) for r in openloop_rows if r["group"] == "e43_c4_golden"
    )
    max_minflt = max(int(r["max_minflt"]) for r in openloop_rows)
    max_majflt = max(int(r["max_majflt"]) for r in openloop_rows)
    ol_pass = all(bool(r["pass_pil_tol"]) for r in openloop_rows)
    cl32_dr = [float(r["delta_rms_deg"]) for r in closed_f32]
    cl64_dr = [float(r["delta_rms_deg"]) for r in closed_f64_udp]
    p32_pass = bool(
        np.median(cl32_dr) <= 0.002
        and np.max(cl32_dr) <= 0.01
        and all(bool(r["loc_agree"]) for r in closed_f32)
    )
    p64_udp_pass = bool(
        np.median(cl64_dr) <= 0.002
        and np.max(cl64_dr) <= 0.01
        and all(bool(r["loc_agree"]) for r in closed_f64_udp)
    )
    p64_pure_pass = all(bool(r["pass_ph6_f64"]) for r in pure_f64)

    summary = {
        "experiment_id": "E-46",
        "kernel_tag": tag,
        "kernel_uname": uname_r,
        "wall_time_s": round(time.perf_counter() - t0_wall, 2),
        "throttled_pre": th_pre,
        "throttled_post": th_post,
        "temp_pre": temp_pre,
        "temp_post": temp_post,
        "max_soc_temp_during_run_c": max(float(r["max_soc_temp_c"]) for r in openloop_rows),
        "openloop_f32": {
            "episodes": len(openloop_rows),
            "total_steps": int(stacked.shape[0]),
            "max_drw_nm": max(float(r["max_drw_nm"]) for r in openloop_rows),
            "max_dmtq_am2": max(float(r["max_dmtq_am2"]) for r in openloop_rows),
            "max_drl_nm": max(float(r["max_drl_nm"]) for r in openloop_rows),
            "max_dtau_body_nm": max(float(r["max_dtau_body_nm"]) for r in openloop_rows),
            "total_mode_mismatch_steps": sum(int(r["mode_mismatch_steps"]) for r in openloop_rows),
            "outlier_steps_count": len(outlier_log),
            "cross_target_t2_vs_t1_rw_upper_bound_nm": t2_e43_rw_max + e45_t1_rw_max,
            "pass_all_episodes": ol_pass,
        },
        "timing_and_page_faults": {
            "timing_class": "soft_real_time_clock_monotonic",
            "total_median_us": tot_blk["median_us"],
            "total_p99_us": tot_blk["p99_us"],
            "total_max_us": tot_blk["max_us"],
            "pct_of_200ms_step": tot_blk["pct_of_200ms_step"],
            "margin_factor_vs_200ms": round(200_000.0 / float(tot_blk["max_us"]), 1),
            "pass_p_h2_20pct": bool(float(tot_blk["max_us"]) <= 40_000.0),
            "max_minflt": max_minflt,
            "max_majflt": max_majflt,
            "pass_p_h3_page_faults": bool(max_minflt == 0 and max_majflt == 0),
        },
        "closedloop_f32": {
            "episodes": len(closed_f32),
            "median_delta_rms_deg": float(np.median(cl32_dr)),
            "max_delta_rms_deg": float(np.max(cl32_dr)),
            "all_loc_agree": all(bool(r["loc_agree"]) for r in closed_f32),
            "pass_p_h1": p32_pass,
        },
        "closedloop_f64_udp": {
            "episodes": len(closed_f64_udp),
            "median_delta_rms_deg": float(np.median(cl64_dr)),
            "max_delta_rms_deg": float(np.max(cl64_dr)),
            "all_loc_agree": all(bool(r["loc_agree"]) for r in closed_f64_udp),
            "pass_p_h1": p64_udp_pass,
        },
        "pure_f64_parity": {
            "episodes": len(pure_f64),
            "total_steps": sum(int(r["steps"]) for r in pure_f64),
            "max_drw_nm": max(float(r["max_drw_nm"]) for r in pure_f64),
            "max_dmtq_am2": max(float(r["max_dmtq_am2"]) for r in pure_f64),
            "max_drl_nm": max(float(r["max_drl_nm"]) for r in pure_f64),
            "mode_mismatch_steps": sum(int(r["mode_mismatch_steps"]) for r in pure_f64),
            "pass_p_h6_f64": p64_pure_pass,
        },
        "overall_pass": bool(
            th_post == "throttled=0x0"
            and ol_pass
            and float(tot_blk["max_us"]) <= 40_000.0
            and max_minflt == 0
            and max_majflt == 0
            and p32_pass
            and p64_udp_pass
            and p64_pure_pass
        ),
    }
    (OUT_DIR / f"e46_{tag}_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    _write_combined_outputs()
    print(json.dumps(summary, indent=2))
    return 0 if summary["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
