"""Execute E-48 (V4-P5): Confirmatory PIL-2 Mode L Closed-Loop Parity & Cross-Target Consistency."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal

import numpy as np
from scipy.stats import beta as beta_dist
from scipy.stats import wilcoxon

V4_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = V4_ROOT.parents[1]
V3_ROOT = V4_ROOT.parent / "v3"
V3_SRC = V3_ROOT / "src"
for p in (str(REPO_ROOT), str(V3_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from adcs.control.reference import NadirReferenceGenerator, compute_attitude_error
from adcs.deploy import CCRController
from adcs.deploy.types import DeployMeasurements
from adcs.faults import FaultEvent, FaultInjector, ScenarioSpec, decode_unit_vector
from adcs.faults.space import UNIT_DIM
from adcs.sensors import SensorSuite
from adcs.simulation.fast import FastSimulatorBackend
from adcs.utils import SeedManager, SpacecraftConfig, load_spacecraft_config
from adcs.utils.quaternion import quat_from_axis_angle, quat_multiply
from adcs.utils.seeding import EpisodeSeedBundle

from codes.v4.peh import (
    ExternalSilServer,
    SerialCobsTransport,
    TcpCobsTransport,
    UdpTransport,
    evaluate_sil_trajectory,
    get_wsl_host_ip,
    run_pil_episode,
)
from codes.v4.peh.icd_v4 import (
    PREC_FLOAT32,
    PREC_FLOAT64,
    TGT_T1_STM32H5,
    TGT_T2_RPI5,
    VALID_GYRO,
    VALID_MAG,
    VALID_REF,
    VALID_RW0,
    VALID_RW1,
    VALID_RW2,
    VALID_ST,
)

NPZ_PATH = V3_SRC / "adcs" / "deploy" / "artifacts" / "a10_seed90001_actor.npz"
SEALED_MANIFEST_PATH = V4_ROOT / "P4_SEALED_MANIFEST.json"
OUT_DIR = V4_ROOT / "experiments" / "E048_pil2_mode_l"
WSL_BIN = "/mnt/e/Education/Master/Final_Project/codes/v4/icd/ccr_v4_sil_server"

Stratum5 = Literal["nominal", "bias_stiction", "partial_eff", "combined", "mismatch"]
STRATA_5: tuple[Stratum5, ...] = (
    "nominal",
    "bias_stiction",
    "partial_eff",
    "combined",
    "mismatch",
)
MODE_CODE_MAP = {
    "M0_NOMINAL": 0,
    "M1_SUSPECTED_DEGRADATION": 1,
    "M2_CONFIRMED_DEGRADATION": 2,
    "M3_UNKNOWN_INVALID_UNSAFE": 3,
    "M4_RECOVERY": 4,
}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify_sealed_manifest() -> dict[str, Any]:
    """Verify all 33 sealed hashes in P4_SEALED_MANIFEST.json before confirmatory runs."""
    manifest: dict[str, Any] = json.loads(SEALED_MANIFEST_PATH.read_text(encoding="utf-8"))
    for rel, meta in manifest["sealed_files"].items():
        fp = REPO_ROOT / rel
        if not fp.exists():
            raise FileNotFoundError(f"Missing sealed file: {fp}")
        got = _sha256_file(fp)
        exp = str(meta["sha256"])
        if got != exp:
            raise RuntimeError(f"Sealed manifest mismatch for {rel}: got={got} exp={exp}")
    return manifest


def _lerp(lo: float, hi: float, u: float) -> float:
    return float(lo + np.clip(u, 0.0, 1.0) * (hi - lo))


def _build_v4_ood_like_spec(seed: int, stratum: Stratum5) -> ScenarioSpec:
    """Build fresh V4 OOD-like ScenarioSpec on disjoint seeds without calling locked FaultSpace."""
    u = SeedManager(seed).spawn_rng("v4_p5_ood_like").uniform(0.0, 1.0, size=UNIT_DIM)
    init_att = _lerp(36.0, 48.0, float(u[1]))
    init_rate = _lerp(0.022, 0.026, float(u[2]))
    h_mag = _lerp(3.6, 4.4, float(u[3]))
    h_arr = [
        h_mag * _lerp(0.2, 0.85, float(u[4])) * (1.0 if u[4] >= 0.5 else -1.0),
        h_mag * _lerp(0.2, 0.85, float(u[5])) * (1.0 if u[5] >= 0.5 else -1.0),
        h_mag * (1.0 if u[6] >= 0.5 else -1.0),
    ]
    init_h = (float(h_arr[0]), float(h_arr[1]), float(h_arr[2]))
    onset_s = _lerp(45.0, 55.0, float(u[7]))
    ramp_s = 0.0 if u[8] < 0.5 else _lerp(22.0, 27.0, (float(u[8]) - 0.5) * 2.0)

    events: list[FaultEvent] = []
    inertia_scale = (1.0, 1.0, 1.0)
    residual_dipole = (0.0, 0.0, 0.0)
    rw_lag_scale = 1.0

    if stratum == "bias_stiction":
        bias_val = _lerp(0.030, 0.036, float(u[11])) * (1.0 if u[12] >= 0.5 else -1.0)
        coul = _lerp(0.015, 0.018, float(u[13]))
        events.append(
            FaultEvent(
                "rw_torque_bias", start_s=onset_s, ramp_s=ramp_s, target_index=2, severity=bias_val
            )
        )
        events.append(
            FaultEvent(
                "rw_friction",
                start_s=onset_s,
                ramp_s=ramp_s,
                target_index=2,
                severity=coul,
                extra={"stiction": 0.4 * coul, "viscous": min(8.0e-5, 3.0e-3 * coul)},
            )
        )
    elif stratum == "partial_eff":
        eff = _lerp(0.18, 0.25, float(u[11]))
        events.append(
            FaultEvent(
                "rw_effectiveness_loss",
                start_s=onset_s,
                ramp_s=ramp_s,
                target_index=2,
                severity=eff,
            )
        )
    elif stratum == "mismatch":
        dev = _lerp(0.20, 0.26, float(u[11]))
        inertia_scale = (
            1.0 + dev * (1.0 if u[12] >= 0.5 else -1.0),
            1.0 + dev * (1.0 if u[13] >= 0.5 else -1.0),
            1.0 - dev * (1.0 if u[14] >= 0.5 else -1.0),
        )
        residual_dipole = (
            _lerp(-0.10, 0.10, float(u[15])),
            _lerp(-0.10, 0.10, float(u[16])),
            _lerp(-0.08, 0.08, float(u[17])),
        )
        rw_lag_scale = _lerp(1.75, 2.15, float(u[12]))
        mtq_eff = _lerp(0.25, 0.40, float(u[13]))
        events.append(
            FaultEvent(
                "mtq_effectiveness_loss",
                start_s=onset_s,
                ramp_s=ramp_s,
                target_index=2,
                severity=mtq_eff,
            )
        )
    elif stratum == "combined":
        eff = _lerp(0.18, 0.25, float(u[11]))
        bias_val = _lerp(0.030, 0.036, float(u[12])) * (1.0 if u[13] >= 0.5 else -1.0)
        coul = _lerp(0.015, 0.018, float(u[16]))
        t_second = min(60.0, onset_s + _lerp(5.0, 15.0, float(u[14])))
        st_start = min(58.0, onset_s + 5.0)
        st_dur = _lerp(32.0, 42.0, float(u[15]))
        events.extend(
            [
                FaultEvent(
                    "rw_effectiveness_loss",
                    start_s=onset_s,
                    ramp_s=ramp_s,
                    target_index=2,
                    severity=eff,
                ),
                FaultEvent(
                    "rw_torque_bias",
                    start_s=t_second,
                    ramp_s=ramp_s,
                    target_index=0,
                    severity=bias_val,
                ),
                FaultEvent(
                    "star_tracker_dropout",
                    start_s=st_start,
                    end_s=min(115.0, st_start + st_dur),
                    severity=1.0,
                ),
                FaultEvent(
                    "rw_friction",
                    start_s=onset_s,
                    ramp_s=ramp_s,
                    target_index=1,
                    severity=coul,
                    extra={"stiction": 0.4 * coul, "viscous": min(8.0e-5, 3.0e-3 * coul)},
                ),
            ]
        )
        dev = 0.5 * _lerp(0.20, 0.26, float(u[17]))
        inertia_scale = (1.0 + dev, 1.0 - dev, 1.0 + 0.5 * dev)
        rw_lag_scale = _lerp(1.75, 2.15, float(u[17]))

    return ScenarioSpec(
        scenario_id=f"v4_ood_like_{stratum}_{seed}",
        category=stratum,
        split="val",
        description="V4 OOD-like PIL-2 Mode L scenario",
        duration_s=160.0,
        initial_attitude_err_deg=init_att,
        initial_rate_err_rad_s=init_rate,
        initial_wheel_momentum_nms=init_h,
        inertia_scale_xyz=inertia_scale,
        residual_dipole_am2=residual_dipole,
        rw_time_constant_scale=rw_lag_scale,
        events=tuple(events),
    )


def _build_e48_fastrk4_scenarios() -> list[tuple[int, str, str, ScenarioSpec]]:
    """50 disjoint scenarios (71000..71049): 25 ID-like + 20 OOD-like + 5 hard_infeas_probe."""
    out: list[tuple[int, str, str, ScenarioSpec]] = []
    for i, seed in enumerate(range(71000, 71025)):
        strat = STRATA_5[i % 5]
        u = SeedManager(seed).spawn_rng("v4_p5_id").uniform(0.0, 1.0, size=UNIT_DIM)
        spec = decode_unit_vector(
            u, region="val", stratum=strat, sample_seed=seed, duration_s=160.0
        ).to_scenario_spec()
        out.append((seed, "ID_like", strat, spec))
    for i, seed in enumerate(range(71025, 71045)):
        strat = STRATA_5[i % 5]
        out.append((seed, "OOD_like", strat, _build_v4_ood_like_spec(seed, strat)))
    for seed in range(71045, 71050):
        u = SeedManager(seed).spawn_rng("v4_p5_infeas").uniform(0.0, 1.0, size=UNIT_DIM)
        spec = decode_unit_vector(
            u, region="val", stratum="hard_infeas_probe", sample_seed=seed, duration_s=160.0
        ).to_scenario_spec()
        out.append((seed, "hard_infeas", "hard_infeas_probe", spec))
    return out


def _build_e48_basilisk_scenarios() -> list[tuple[int, str, str, ScenarioSpec]]:
    """10 disjoint controllable scenarios (71100..71109): 2 each across 5 strata."""
    out: list[tuple[int, str, str, ScenarioSpec]] = []
    for i, seed in enumerate(range(71100, 71110)):
        strat = STRATA_5[i % 5]
        u = SeedManager(seed).spawn_rng("v4_p5_bsk").uniform(0.0, 1.0, size=UNIT_DIM)
        spec = decode_unit_vector(
            u, region="val", stratum=strat, sample_seed=seed, duration_s=160.0
        ).to_scenario_spec()
        out.append((seed, "Basilisk_val", strat, spec))
    return out


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as fp:
        w = csv.DictWriter(fp, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def _run_python_f64_episode(
    *,
    sc_cfg: SpacecraftConfig,
    spec: ScenarioSpec,
    seed: int,
    zero_residual: bool,
    backend: Literal["fast", "basilisk"] = "fast",
) -> dict[str, Any]:
    if backend == "fast":
        sim: Any = FastSimulatorBackend(sc_cfg)
    else:
        from adcs.simulation.basilisk import BasiliskBackend

        sim = BasiliskBackend(sc_cfg)

    refgen = NadirReferenceGenerator()
    sen = SensorSuite(None, n_rw=sc_cfg.reaction_wheels.count)
    inj = FaultInjector(sc_cfg, spec.events)
    ctrl = CCRController(NPZ_PATH, precision="float64", zero_residual=zero_residual)

    seeds = EpisodeSeedBundle.from_episode_seed(seed)
    init_rng = SeedManager(seeds.initial_state_seed).spawn_rng("init")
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
    tr = sim.reset(
        q_ib_init=q_init,
        omega_body_init=w_init,
        wheel_momentum_init=np.asarray(spec.initial_wheel_momentum_nms, dtype=np.float64),
        true_anomaly_deg_init=nu0,
    )
    refgen.reset()
    sen.reset(seed=seeds.sensor_noise_seed, q_ib_init=q_init)
    ctrl.reset(q_ib_init=q_init, omega_init=w_init, time_s=0.0)

    dt = float(sc_cfg.simulation.control_period_s)
    n_steps = round(spec.duration_s / dt)
    att = np.zeros(n_steps, dtype=np.float64)
    rate = np.zeros(n_steps, dtype=np.float64)
    times = np.zeros(n_steps, dtype=np.float64)
    m3_step = -1

    for k in range(n_steps):
        t_k = tr.time_s
        af, sf = inj.evaluate(t_k)
        sim.set_fault_state(af)
        meas = sen.measure(tr, dt_s=dt, faults=sf)
        rf = refgen.compute(t_k, tr.position_eci_m, tr.velocity_eci_m_s)
        a_err = compute_attitude_error(tr.q_ib, tr.omega_body_rad_s, rf)
        times[k] = t_k
        att[k] = float(np.rad2deg(a_err.geodesic_angle_rad))
        rate[k] = float(np.linalg.norm(a_err.omega_err_body_rad_s))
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
        if m3_step < 0 and cmd.mode == "M3_UNKNOWN_INVALID_UNSAFE":
            m3_step = k
        tr = sim.step(cmd.rw_torque_cmd_nm, cmd.mtq_dipole_cmd_am2, dt).truth

    fault_onset = float(min((ev.start_s for ev in spec.events), default=0.0))
    rms_deg, peak_deg, loc = evaluate_sil_trajectory(times, att, rate, dt=dt, fault_onset=fault_onset)
    return {
        "arm": "A7Z_zero_residual" if zero_residual else "A10_ccr_v3",
        "seed": seed,
        "run_mode": "L",
        "backend": backend,
        "rms_deg": rms_deg,
        "peak_deg": peak_deg,
        "loc": loc,
        "m3_step": m3_step,
        "mean_rtt_us": 0.0,
        "p99_rtt_us": 0.0,
        "max_rtt_us": 0.0,
        "mean_target_step_us": 0.0,
        "max_target_step_us": 0.0,
        "max_peh_jitter_ms": 0.0,
        "peh_jitter_flagged": False,
        "dropped_packets": 0,
        "corrupted_packets": 0,
        "watchdog_trips": 0,
        "clock_offset_us": 0.0,
        "hello_weights_sha256": "",
        "hello_binary_sha256": "",
    }


def _ssh_exec(host: str, user: str, pw: str, cmd: str, timeout: float = 60.0) -> tuple[int, str, str]:
    import paramiko

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(host, username=user, password=pw, timeout=15)
    try:
        _, o, e = c.exec_command(cmd, timeout=timeout)
        rc = o.channel.recv_exit_status()
        return rc, o.read().decode("utf-8", errors="replace"), e.read().decode("utf-8", errors="replace")
    finally:
        c.close()


def _query_t2_telemetry(host: str, user: str, pw: str) -> dict[str, Any]:
    cmd = (
        "echo THROTTLED=$(vcgencmd get_throttled); "
        "echo TEMP=$(vcgencmd measure_temp); "
        "echo UNAME=$(uname -r); "
        "ps -eo comm,min_flt,maj_flt | grep ccr_t2_ || true"
    )
    _, out, _ = _ssh_exec(host, user, pw, cmd)
    res: dict[str, Any] = {"raw": out.strip(), "procs": {}}
    for line in out.splitlines():
        if line.startswith("THROTTLED="):
            res["throttled"] = line.split("=", 1)[1].strip()
        elif line.startswith("TEMP="):
            res["temp"] = line.split("=", 1)[1].strip()
        elif line.startswith("UNAME="):
            res["uname"] = line.split("=", 1)[1].strip()
        elif line.strip().startswith("ccr_t2_"):
            parts = line.split()
            if len(parts) >= 3:
                res["procs"][parts[0]] = {"min_flt": int(parts[1]), "maj_flt": int(parts[2])}
    return res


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


def _run_pure_f64_on_target(
    *,
    sc_cfg: SpacecraftConfig,
    scenarios: list[tuple[int, str, str, ScenarioSpec]],
    ssh_host: str,
    ssh_user: str,
    ssh_pass: str,
) -> list[dict[str, Any]]:
    """Run 10 pure-float64 on-target scenarios (71000..71009 x A10) via test_t2_f64_parity."""
    import paramiko

    rst_struct = struct.Struct("<cB7sd4d3d")
    sin_struct = struct.Struct("<c2d2I3d4dd3d3d4d3d")
    sout_struct = struct.Struct("<12dB7s")

    subset = scenarios[:10]
    buf = bytearray()
    py_outputs: list[tuple[int, str, int, list[tuple[np.ndarray, np.ndarray, np.ndarray, int]]]] = []

    for seed, _, strat, spec in subset:
        sim = FastSimulatorBackend(sc_cfg)
        refgen = NadirReferenceGenerator()
        sen = SensorSuite(None, n_rw=sc_cfg.reaction_wheels.count)
        inj = FaultInjector(sc_cfg, spec.events)
        ctrl = CCRController(NPZ_PATH, precision="float64", zero_residual=False)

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
        ctrl.reset(q_ib_init=q_init, omega_init=w_init, time_s=0.0)

        dt = float(sc_cfg.simulation.control_period_s)
        n_steps = round(spec.duration_s / dt)
        buf.extend(rst_struct.pack(b"R", 0, b"\x00" * 7, 0.0, *q_init.tolist(), *w_init.tolist()))
        ep_ref: list[tuple[np.ndarray, np.ndarray, np.ndarray, int]] = []
        for _k in range(n_steps):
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
        c = paramiko.SSHClient()
        c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        c.connect(ssh_host, username=ssh_user, password=ssh_pass, timeout=15)
        try:
            sftp = c.open_sftp()
            try:
                sftp.put(str(in_p), "/tmp/e48_f64_in.bin")
            finally:
                sftp.close()
            _, stdout, stderr = c.exec_command(
                "$HOME/ccr_v4_t2/codes/v4/targets/rpi5/test_t2_f64_parity "
                "< /tmp/e48_f64_in.bin > /tmp/e48_f64_out.bin",
                timeout=90,
            )
            rc = stdout.channel.recv_exit_status()
            if rc != 0:
                raise RuntimeError(f"test_t2_f64_parity rc={rc}: {stderr.read().decode()}")
            sftp = c.open_sftp()
            try:
                sftp.get("/tmp/e48_f64_out.bin", str(out_p))
            finally:
                sftp.close()
        finally:
            c.close()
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
        raise RuntimeError(f"Trailing bytes in e48_f64_out.bin: {len(raw_out) - offset}")
    return rows


class _SerialTcpBridge:
    """Loopback TCP-COBS <-> COM18 bridge so .venv_bsk can drive live T1 without pyserial."""

    def __init__(self, com_port: str, baudrate: int) -> None:
        self.com_port = com_port
        self.baudrate = baudrate
        self._stop = threading.Event()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(4)
        self._sock.settimeout(0.25)
        self.port = int(self._sock.getsockname()[1])
        self._ser: Any | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        import serial

        self._ser = serial.Serial(
            port=self.com_port, baudrate=self.baudrate, timeout=2.0, write_timeout=2.0
        )
        self._ser.reset_input_buffer()
        self._ser.reset_output_buffer()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        assert self._ser is not None
        ser = self._ser
        rx_ser = bytearray()
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            conn.settimeout(0.5)
            rx_tcp = bytearray()
            try:
                while not self._stop.is_set():
                    try:
                        chunk = conn.recv(2048)
                    except TimeoutError:
                        continue
                    if not chunk:
                        break
                    rx_tcp.extend(chunk)
                    while (z_idx := rx_tcp.find(b"\x00")) >= 0:
                        pkt = bytes(rx_tcp[: z_idx + 1])
                        del rx_tcp[: z_idx + 1]
                        ser.write(pkt)
                        while True:
                            r_idx = rx_ser.find(b"\x00")
                            if r_idx >= 0:
                                rsp = bytes(rx_ser[: r_idx + 1])
                                del rx_ser[: r_idx + 1]
                                conn.sendall(rsp)
                                break
                            waiting = int(ser.in_waiting)
                            s_chunk = ser.read(max(1, waiting))
                            if not s_chunk:
                                raise TimeoutError("Serial read timeout in TCP bridge")
                            rx_ser.extend(s_chunk)
            finally:
                conn.close()

    def stop(self) -> None:
        self._stop.set()
        try:
            self._sock.close()
        finally:
            if self._thread is not None:
                self._thread.join(timeout=2.0)
            if self._ser is not None:
                self._ser.close()
                self._ser = None


def _run_platform_fast(
    *,
    platform: str,
    scenarios: list[tuple[int, str, str, ScenarioSpec]],
    sc_cfg: SpacecraftConfig,
    manifest: dict[str, Any],
    com_port: str,
    baudrate: int,
    t2_ip: str,
    port_f32: int,
    port_f64: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    ckpt_dir = OUT_DIR / "_ckpt" / f"fast_{platform}"
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    tasks: list[tuple[int, str, str, ScenarioSpec, bool]] = []
    for seed, reg, strat, spec in scenarios:
        for zr in (False, True):
            tasks.append((seed, reg, strat, spec, zr))

    meta: dict[str, Any] = {"reconnects": 0}
    if platform == "python_f64":
        for idx, (seed, reg, strat, spec, zr) in enumerate(tasks, start=1):
            arm = "A7Z_zero_residual" if zr else "A10_ccr_v3"
            cp = ckpt_dir / f"ep_{seed}_{arm}.json"
            if cp.exists():
                rows.append(json.loads(cp.read_text(encoding="utf-8")))
                continue
            print(f"[E-48 FastRK4 {platform}] ({idx}/{len(tasks)}) seed={seed} {arm}...", flush=True)
            res = _run_python_f64_episode(
                sc_cfg=sc_cfg, spec=spec, seed=seed, zero_residual=zr, backend="fast"
            )
            res["platform"] = platform
            res["region"] = reg
            res["stratum"] = strat
            cp.write_text(json.dumps(res), encoding="utf-8")
            rows.append(res)
        return rows, meta

    if platform == "host_c99_f32":
        wsl_ip = get_wsl_host_ip("Ubuntu")
        cmd = ["wsl", "-d", "Ubuntu", "bash", "-lc", f"{WSL_BIN} --udp 19148 --any"]
        with ExternalSilServer(cmd) as srv:
            tr = UdpTransport(wsl_ip, srv.port, timeout_s=2.0)
            tr.connect()
            try:
                for idx, (seed, reg, strat, spec, zr) in enumerate(tasks, start=1):
                    arm = "A7Z_zero_residual" if zr else "A10_ccr_v3"
                    cp = ckpt_dir / f"ep_{seed}_{arm}.json"
                    if cp.exists():
                        rows.append(json.loads(cp.read_text(encoding="utf-8")))
                        continue
                    print(
                        f"[E-48 FastRK4 {platform}] ({idx}/{len(tasks)}) seed={seed} {arm}...",
                        flush=True,
                    )
                    res_obj = run_pil_episode(
                        sc_cfg=sc_cfg,
                        spec=spec,
                        seed=seed,
                        transport=tr,
                        npz_path=NPZ_PATH,
                        zero_residual=zr,
                        run_mode="L",
                        backend="fast",
                    )
                    row = asdict(res_obj)
                    row["platform"] = platform
                    row["region"] = reg
                    row["stratum"] = strat
                    cp.write_text(json.dumps(row), encoding="utf-8")
                    rows.append(row)
            finally:
                tr.close()
        return rows, meta

    if platform == "t1_f32":
        exp_bin = str(manifest["target_binaries"]["T1_ccr_v4_t1_bin"])
        tr_t1 = SerialCobsTransport(com_port, baudrate=baudrate, timeout_s=2.0)
        tr_t1.connect()
        try:
            hello_pre = tr_t1.send_hello(seq=1)
            meta["uptime_pre_us"] = hello_pre.uptime_us
            for idx, (seed, reg, strat, spec, zr) in enumerate(tasks, start=1):
                arm = "A7Z_zero_residual" if zr else "A10_ccr_v3"
                cp = ckpt_dir / f"ep_{seed}_{arm}.json"
                if cp.exists():
                    rows.append(json.loads(cp.read_text(encoding="utf-8")))
                    continue
                print(
                    f"[E-48 FastRK4 {platform}] ({idx}/{len(tasks)}) seed={seed} {arm}...",
                    flush=True,
                )
                for attempt in range(2):
                    try:
                        res_obj = run_pil_episode(
                            sc_cfg=sc_cfg,
                            spec=spec,
                            seed=seed,
                            transport=tr_t1,
                            npz_path=NPZ_PATH,
                            zero_residual=zr,
                            run_mode="L",
                            backend="fast",
                            expected_target_id=TGT_T1_STM32H5,
                            expected_precision=PREC_FLOAT32,
                            expected_binary_sha=exp_bin,
                        )
                        row = asdict(res_obj)
                        row["platform"] = platform
                        row["region"] = reg
                        row["stratum"] = strat
                        cp.write_text(json.dumps(row), encoding="utf-8")
                        rows.append(row)
                        break
                    except Exception:
                        if attempt == 1:
                            raise
                        meta["reconnects"] += 1
                        tr_t1.close()
                        time.sleep(1.5)
                        tr_t1.connect()
            hello_post = tr_t1.send_hello(seq=2)
            meta["uptime_post_us"] = hello_post.uptime_us
        finally:
            tr_t1.close()
        return rows, meta

    port = port_f32 if platform == "t2_rt_f32" else port_f64
    prec = PREC_FLOAT32 if platform == "t2_rt_f32" else PREC_FLOAT64
    bin_key = "T2_ccr_t2_f32" if platform == "t2_rt_f32" else "T2_ccr_t2_f64"
    exp_bin = str(manifest["target_binaries"][bin_key])
    tr_u = UdpTransport(t2_ip, port, timeout_s=2.0)
    tr_u.connect()
    try:
        for idx, (seed, reg, strat, spec, zr) in enumerate(tasks, start=1):
            arm = "A7Z_zero_residual" if zr else "A10_ccr_v3"
            cp = ckpt_dir / f"ep_{seed}_{arm}.json"
            if cp.exists():
                rows.append(json.loads(cp.read_text(encoding="utf-8")))
                continue
            print(f"[E-48 FastRK4 {platform}] ({idx}/{len(tasks)}) seed={seed} {arm}...", flush=True)
            res_obj = run_pil_episode(
                sc_cfg=sc_cfg,
                spec=spec,
                seed=seed,
                transport=tr_u,
                npz_path=NPZ_PATH,
                zero_residual=zr,
                run_mode="L",
                backend="fast",
                expected_target_id=TGT_T2_RPI5,
                expected_precision=prec,
                expected_binary_sha=exp_bin,
            )
            row = asdict(res_obj)
            row["platform"] = platform
            row["region"] = reg
            row["stratum"] = strat
            cp.write_text(json.dumps(row), encoding="utf-8")
            rows.append(row)
    finally:
        tr_u.close()
    return rows, meta


def _run_basilisk_worker(*, t1_tcp_port: int, t2_ip: str, port_f32: int, port_f64: int) -> int:
    """Executed inside codes/v3/.venv_bsk to run 80 Basilisk 2.12.2 episodes."""
    manifest = _verify_sealed_manifest()
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    scenarios = _build_e48_basilisk_scenarios()
    all_rows: list[dict[str, Any]] = []

    for platform in ("python_f64", "t1_f32", "t2_rt_f32", "t2_rt_f64"):
        ckpt_dir = OUT_DIR / "_ckpt" / f"bsk_{platform}"
        ckpt_dir.mkdir(parents=True, exist_ok=True)
        tasks = [(seed, reg, strat, spec, zr) for seed, reg, strat, spec in scenarios for zr in (False, True)]

        if platform == "python_f64":
            for idx, (seed, reg, strat, spec, zr) in enumerate(tasks, start=1):
                arm = "A7Z_zero_residual" if zr else "A10_ccr_v3"
                cp = ckpt_dir / f"ep_{seed}_{arm}.json"
                if cp.exists():
                    all_rows.append(json.loads(cp.read_text(encoding="utf-8")))
                    continue
                print(f"[E-48 Basilisk {platform}] ({idx}/{len(tasks)}) seed={seed} {arm}...", flush=True)
                row = _run_python_f64_episode(
                    sc_cfg=sc_cfg, spec=spec, seed=seed, zero_residual=zr, backend="basilisk"
                )
                row["platform"] = platform
                row["region"] = reg
                row["stratum"] = strat
                cp.write_text(json.dumps(row), encoding="utf-8")
                all_rows.append(row)
            continue

        if platform == "t1_f32":
            tr: TcpCobsTransport | UdpTransport = TcpCobsTransport(
                "127.0.0.1", t1_tcp_port, timeout_s=3.0
            )
            tgt_id = TGT_T1_STM32H5
            prec = PREC_FLOAT32
            exp_bin = str(manifest["target_binaries"]["T1_ccr_v4_t1_bin"])
        elif platform == "t2_rt_f32":
            tr = UdpTransport(t2_ip, port_f32, timeout_s=2.0)
            tgt_id = TGT_T2_RPI5
            prec = PREC_FLOAT32
            exp_bin = str(manifest["target_binaries"]["T2_ccr_t2_f32"])
        else:
            tr = UdpTransport(t2_ip, port_f64, timeout_s=2.0)
            tgt_id = TGT_T2_RPI5
            prec = PREC_FLOAT64
            exp_bin = str(manifest["target_binaries"]["T2_ccr_t2_f64"])

        tr.connect()
        try:
            for idx, (seed, reg, strat, spec, zr) in enumerate(tasks, start=1):
                arm = "A7Z_zero_residual" if zr else "A10_ccr_v3"
                cp = ckpt_dir / f"ep_{seed}_{arm}.json"
                if cp.exists():
                    all_rows.append(json.loads(cp.read_text(encoding="utf-8")))
                    continue
                print(
                    f"[E-48 Basilisk {platform}] ({idx}/{len(tasks)}) seed={seed} {arm}...",
                    flush=True,
                )
                res_obj = run_pil_episode(
                    sc_cfg=sc_cfg,
                    spec=spec,
                    seed=seed,
                    transport=tr,
                    npz_path=NPZ_PATH,
                    zero_residual=zr,
                    run_mode="L",
                    backend="basilisk",
                    expected_target_id=tgt_id,
                    expected_precision=prec,
                    expected_binary_sha=exp_bin,
                )
                row = asdict(res_obj)
                row["platform"] = platform
                row["region"] = reg
                row["stratum"] = strat
                cp.write_text(json.dumps(row), encoding="utf-8")
                all_rows.append(row)
        finally:
            tr.close()

    _write_csv(OUT_DIR / "e48_basilisk_episodes.csv", all_rows)
    return 0


def _clopper_pearson_ub95(k: int, n: int) -> float:
    if n <= 0:
        return 1.0
    if k >= n:
        return 1.0
    if k == 0:
        return float(1.0 - (0.05 ** (1.0 / float(n))))
    return float(beta_dist.ppf(0.95, float(k + 1), float(n - k)))


def _holm_bonferroni(p_vals: list[float]) -> list[float]:
    m = len(p_vals)
    order = sorted(range(m), key=lambda i: p_vals[i])
    adj = [0.0] * m
    running_max = 0.0
    for rank, orig_idx in enumerate(order):
        val = min(1.0, p_vals[orig_idx] * float(m - rank))
        running_max = max(running_max, val)
        adj[orig_idx] = running_max
    return adj


def _pair_contrast(
    rows: list[dict[str, Any]],
    *,
    plat_a: str,
    plat_b: str,
    subset_name: str,
    filter_fn: Any,
    backend_label: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    idx_a = {(int(r["seed"]), str(r["arm"])): r for r in rows if r["platform"] == plat_a and filter_fn(r)}
    idx_b = {(int(r["seed"]), str(r["arm"])): r for r in rows if r["platform"] == plat_b and filter_fn(r)}
    keys = sorted(set(idx_a) & set(idx_b))
    assert keys, f"No overlapping keys for {plat_a} vs {plat_b} ({subset_name})"

    d_rms: list[float] = []
    loc_flips = 0
    m3_pairs = 0
    m3_within_1 = 0
    outliers: list[dict[str, Any]] = []
    for k in keys:
        ra, rb = idx_a[k], idx_b[k]
        dr = abs(float(ra["rms_deg"]) - float(rb["rms_deg"]))
        d_rms.append(dr)
        if bool(ra["loc"]) != bool(rb["loc"]):
            loc_flips += 1
        ma, mb = int(ra["m3_step"]), int(rb["m3_step"])
        if ma >= 0 or mb >= 0:
            m3_pairs += 1
            if ma >= 0 and mb >= 0 and abs(ma - mb) <= 1:
                m3_within_1 += 1
        if dr > 0.01 or bool(ra["loc"]) != bool(rb["loc"]):
            outliers.append(
                {
                    "backend": backend_label,
                    "contrast": f"{plat_a}_vs_{plat_b}",
                    "subset": subset_name,
                    "seed": k[0],
                    "arm": k[1],
                    "rms_a": ra["rms_deg"],
                    "rms_b": rb["rms_deg"],
                    "delta_rms_deg": dr,
                    "loc_a": ra["loc"],
                    "loc_b": rb["loc"],
                    "m3_a": ma,
                    "m3_b": mb,
                }
            )

    n = len(keys)
    med_dr = float(np.median(d_rms))
    p95_dr = float(np.percentile(d_rms, 95))
    max_dr = float(np.max(d_rms))
    m3_pct = (100.0 * float(m3_within_1) / float(m3_pairs)) if m3_pairs > 0 else 100.0
    row = {
        "backend": backend_label,
        "contrast": f"{plat_a}_vs_{plat_b}",
        "subset": subset_name,
        "n_pairs": n,
        "loc_flips": loc_flips,
        "loc_flip_ub95_pct": round(_clopper_pearson_ub95(loc_flips, n) * 100.0, 3),
        "median_abs_drms_deg": med_dr,
        "p95_abs_drms_deg": p95_dr,
        "max_abs_drms_deg": max_dr,
        "m3_active_pairs": m3_pairs,
        "m3_within_1_step_pct": round(m3_pct, 2),
        "pass_strict_tol": bool(
            loc_flips == 0 and med_dr <= 0.002 and max_dr <= 0.01 and m3_pct >= 99.0
        ),
    }
    return row, outliers


def _compute_attribution_table(
    fast_rows: list[dict[str, Any]], bsk_rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    rng = np.random.default_rng(20261214)
    out: list[dict[str, Any]] = []
    subsets: tuple[tuple[str, list[dict[str, Any]], Any], ...] = (
        ("FastRK4_ID_like", fast_rows, lambda r: r["region"] == "ID_like"),
        ("FastRK4_OOD_like", fast_rows, lambda r: r["region"] == "OOD_like"),
        (
            "FastRK4_Controllable",
            fast_rows,
            lambda r: r["region"] in ("ID_like", "OOD_like"),
        ),
        ("FastRK4_hard_infeas", fast_rows, lambda r: r["region"] == "hard_infeas"),
        ("Basilisk_Controllable", bsk_rows, lambda r: True),
    )
    platforms = ("python_f64", "host_c99_f32", "t1_f32", "t2_rt_f32", "t2_rt_f64")
    for sub_name, src_rows, fn in subsets:
        for plat in platforms:
            if src_rows is bsk_rows and plat == "host_c99_f32":
                continue
            a10_map = {
                int(r["seed"]): r
                for r in src_rows
                if r["platform"] == plat and r["arm"] == "A10_ccr_v3" and fn(r)
            }
            a7z_map = {
                int(r["seed"]): r
                for r in src_rows
                if r["platform"] == plat and r["arm"] == "A7Z_zero_residual" and fn(r)
            }
            seeds = sorted(set(a10_map) & set(a7z_map))
            n = len(seeds)
            r10 = np.array([float(a10_map[s]["rms_deg"]) for s in seeds], dtype=np.float64)
            r7z = np.array([float(a7z_map[s]["rms_deg"]) for s in seeds], dtype=np.float64)
            loc10 = sum(1 for s in seeds if bool(a10_map[s]["loc"]))
            loc7z = sum(1 for s in seeds if bool(a7z_map[s]["loc"]))
            log_ratio = np.log((r10 + 0.05) / (r7z + 0.05))
            gmr = float(np.exp(np.mean(log_ratio)))
            boot_idx = rng.integers(0, n, size=(5000, n))
            boot_gmr = np.exp(np.mean(log_ratio[boot_idx], axis=1))
            ci_lo, ci_hi = np.percentile(boot_gmr, [2.5, 97.5])
            diffs = r10 - r7z
            if np.all(np.abs(diffs) < 1e-15):
                p_raw = 1.0
            else:
                p_raw = float(wilcoxon(diffs, zero_method="wilcox", alternative="two-sided").pvalue)
            out.append(
                {
                    "subset": sub_name,
                    "platform": plat,
                    "n_pairs": n,
                    "a10_loc_count": loc10,
                    "a10_loc_ub95_pct": round(_clopper_pearson_ub95(loc10, n) * 100.0, 3),
                    "a7z_loc_count": loc7z,
                    "a7z_loc_ub95_pct": round(_clopper_pearson_ub95(loc7z, n) * 100.0, 3),
                    "a10_median_rms_deg": round(float(np.median(r10)), 5),
                    "a7z_median_rms_deg": round(float(np.median(r7z)), 5),
                    "median_delta_rms_deg": round(float(np.median(diffs)), 6),
                    "gmr_reg": round(gmr, 4),
                    "gmr_ci95_lo": round(float(ci_lo), 4),
                    "gmr_ci95_hi": round(float(ci_hi), 4),
                    "p_raw": p_raw,
                }
            )
    adj = _holm_bonferroni([float(r["p_raw"]) for r in out])
    for r, ph in zip(out, adj, strict=True):
        r["p_holm"] = ph
    return out


def _run_analysis(
    *,
    t1_meta: dict[str, Any],
    t2_pre: dict[str, Any],
    t2_post: dict[str, Any],
    wall_time_s: float,
) -> dict[str, Any]:
    with (OUT_DIR / "e48_fastrk4_episodes.csv").open("r", encoding="utf-8") as fp:
        fast_rows: list[dict[str, Any]] = []
        for r in csv.DictReader(fp):
            fast_rows.append(
                {
                    **r,
                    "seed": int(r["seed"]),
                    "rms_deg": float(r["rms_deg"]),
                    "peak_deg": float(r["peak_deg"]),
                    "loc": r["loc"] == "True",
                    "m3_step": int(r["m3_step"]),
                    "max_target_step_us": float(r["max_target_step_us"]),
                }
            )
    with (OUT_DIR / "e48_basilisk_episodes.csv").open("r", encoding="utf-8") as fp:
        bsk_rows: list[dict[str, Any]] = []
        for r in csv.DictReader(fp):
            bsk_rows.append(
                {
                    **r,
                    "seed": int(r["seed"]),
                    "rms_deg": float(r["rms_deg"]),
                    "peak_deg": float(r["peak_deg"]),
                    "loc": r["loc"] == "True",
                    "m3_step": int(r["m3_step"]),
                    "max_target_step_us": float(r["max_target_step_us"]),
                }
            )
    with (OUT_DIR / "e48_pure_f64_parity.csv").open("r", encoding="utf-8") as fp:
        pure_f64_rows = list(csv.DictReader(fp))

    parity_rows: list[dict[str, Any]] = []
    outliers: list[dict[str, Any]] = []
    contrasts = (
        ("t1_f32", "host_c99_f32"),
        ("t2_rt_f32", "host_c99_f32"),
        ("t1_f32", "t2_rt_f32"),
        ("t2_rt_f64", "python_f64"),
        ("t1_f32", "python_f64"),
        ("t2_rt_f32", "python_f64"),
    )
    fast_subsets: tuple[tuple[str, Any], ...] = (
        ("All_50x2", lambda _r: True),
        ("Controllable_45x2", lambda r: r["region"] in ("ID_like", "OOD_like")),
        ("ID_like_25x2", lambda r: r["region"] == "ID_like"),
        ("OOD_like_20x2", lambda r: r["region"] == "OOD_like"),
        ("hard_infeas_5x2", lambda r: r["region"] == "hard_infeas"),
    )
    for pa, pb in contrasts:
        for sname, sfn in fast_subsets:
            row, outs = _pair_contrast(
                fast_rows,
                plat_a=pa,
                plat_b=pb,
                subset_name=sname,
                filter_fn=sfn,
                backend_label="FastRK4",
            )
            parity_rows.append(row)
            outliers.extend(outs)

    for pa, pb in (
        ("t1_f32", "python_f64"),
        ("t2_rt_f32", "python_f64"),
        ("t1_f32", "t2_rt_f32"),
        ("t2_rt_f64", "python_f64"),
    ):
        row, outs = _pair_contrast(
            bsk_rows,
            plat_a=pa,
            plat_b=pb,
            subset_name="Basilisk_10x2",
            filter_fn=lambda _r: True,
            backend_label="Basilisk_2.12.2",
        )
        parity_rows.append(row)
        outliers.extend(outs)

    _write_csv(OUT_DIR / "e48_parity_table.csv", parity_rows)
    if outliers:
        _write_csv(OUT_DIR / "e48_parity_outliers.csv", outliers)

    attr_rows = _compute_attribution_table(fast_rows, bsk_rows)
    _write_csv(OUT_DIR / "e48_a10_vs_a7z_attribution.csv", attr_rows)

    def _find_par(backend: str, contrast: str, subset: str) -> dict[str, Any]:
        return next(
            r
            for r in parity_rows
            if r["backend"] == backend and r["contrast"] == contrast and r["subset"] == subset
        )

    p_t1_host = _find_par("FastRK4", "t1_f32_vs_host_c99_f32", "All_50x2")
    p_t2_host = _find_par("FastRK4", "t2_rt_f32_vs_host_c99_f32", "All_50x2")
    p_t1_t2_fast = _find_par("FastRK4", "t1_f32_vs_t2_rt_f32", "All_50x2")
    p_t1_t2_bsk = _find_par("Basilisk_2.12.2", "t1_f32_vs_t2_rt_f32", "Basilisk_10x2")
    p_f64_fast = _find_par("FastRK4", "t2_rt_f64_vs_python_f64", "All_50x2")
    p_f64_bsk = _find_par("Basilisk_2.12.2", "t2_rt_f64_vs_python_f64", "Basilisk_10x2")
    pure_pass = all(r["pass_ph6_f64"] == "True" for r in pure_f64_rows)

    minflt_delta = {
        p: int(t2_post["procs"].get(p, {}).get("min_flt", -1))
        - int(t2_pre["procs"].get(p, {}).get("min_flt", 0))
        for p in ("ccr_t2_f32", "ccr_t2_f64")
    }
    majflt_delta = {
        p: int(t2_post["procs"].get(p, {}).get("maj_flt", -1))
        - int(t2_pre["procs"].get(p, {}).get("maj_flt", 0))
        for p in ("ccr_t2_f32", "ccr_t2_f64")
    }
    t2_pf_ok = all(v == 0 for v in minflt_delta.values()) and all(v == 0 for v in majflt_delta.values())
    t2_th_ok = t2_pre.get("throttled") == "throttled=0x0" and t2_post.get("throttled") == "throttled=0x0"
    t1_iwdg_ok = (
        int(t1_meta.get("uptime_post_us", 0)) >= int(t1_meta.get("uptime_pre_us", 0))
        and int(t1_meta.get("reconnects", 0)) == 0
    )

    overall_pass = bool(
        p_t1_host["pass_strict_tol"]
        and p_t2_host["pass_strict_tol"]
        and p_t1_t2_fast["pass_strict_tol"]
        and p_t1_t2_bsk["pass_strict_tol"]
        and p_f64_fast["pass_strict_tol"]
        and p_f64_bsk["pass_strict_tol"]
        and pure_pass
        and t2_pf_ok
        and t2_th_ok
    )

    summary = {
        "experiment_id": "E-48",
        "phase": "V4-P5",
        "seal_tag": "v4-pil-freeze",
        "wall_time_s": round(wall_time_s, 2),
        "fastrk4_episodes": len(fast_rows),
        "basilisk_episodes": len(bsk_rows),
        "pure_f64_episodes": len(pure_f64_rows),
        "p_h1_t1_vs_host_c99": p_t1_host,
        "p_h1_t2_vs_host_c99": p_t2_host,
        "p_h6_t1_vs_t2_fast": p_t1_t2_fast,
        "p_h6_t1_vs_t2_basilisk": p_t1_t2_bsk,
        "p_h6_t2_f64_udp_fast": p_f64_fast,
        "p_h6_t2_f64_udp_basilisk": p_f64_bsk,
        "p_h6_pure_f64_max_drw_nm": max(float(r["max_drw_nm"]) for r in pure_f64_rows),
        "p_h6_pure_f64_pass": pure_pass,
        "t1_hw_health": {**t1_meta, "zero_iwdg_resets": t1_iwdg_ok},
        "t2_hw_health": {
            "uname": t2_post.get("uname", ""),
            "throttled_pre": t2_pre.get("throttled", ""),
            "throttled_post": t2_post.get("throttled", ""),
            "temp_pre": t2_pre.get("temp", ""),
            "temp_post": t2_post.get("temp", ""),
            "minflt_delta": minflt_delta,
            "majflt_delta": majflt_delta,
            "zero_page_faults": t2_pf_ok,
        },
        "attribution_summary": attr_rows,
        "outliers_count": len(outliers),
        "overall_pass": overall_pass,
    }
    (OUT_DIR / "e48_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    md = [
        "# E-48 Summary — `V4-P5` Confirmatory `PIL-2` `Mode L` Verification",
        "",
        f"- **Overall PASS:** `{overall_pass}` (`wall_time_s = {summary['wall_time_s']} s`)",
        f"- **`P-H1` (`T1 f32` vs `Host C99 f32`, `100` eps):** flips=`{p_t1_host['loc_flips']}` (`UB95={p_t1_host['loc_flip_ub95_pct']}%`), med `|dRMS|={p_t1_host['median_abs_drms_deg']:.3e}°`, max `={p_t1_host['max_abs_drms_deg']:.3e}°`, M3=`{p_t1_host['m3_within_1_step_pct']}%`",
        f"- **`P-H1` (`T2-RT f32` vs `Host C99 f32`, `100` eps):** flips=`{p_t2_host['loc_flips']}` (`UB95={p_t2_host['loc_flip_ub95_pct']}%`), med `|dRMS|={p_t2_host['median_abs_drms_deg']:.3e}°`, max `={p_t2_host['max_abs_drms_deg']:.3e}°`, M3=`{p_t2_host['m3_within_1_step_pct']}%`",
        f"- **`P-H6` (`T1 f32` vs `T2-RT f32` FastRK4 / Basilisk):** Fast med `|dRMS|={p_t1_t2_fast['median_abs_drms_deg']:.3e}°` max `={p_t1_t2_fast['max_abs_drms_deg']:.3e}°`; BSK med `={p_t1_t2_bsk['median_abs_drms_deg']:.3e}°` max `={p_t1_t2_bsk['max_abs_drms_deg']:.3e}°`",
        f"- **`P-H6` (`T2-RT f64` Pure-`f64` `8k` steps):** `max |dRW|={summary['p_h6_pure_f64_max_drw_nm']:.3e} N*m`, PASS=`{pure_pass}`",
        f"- **T2 Health:** throttled=`{t2_pre.get('throttled')} -> {t2_post.get('throttled')}`, minflt_delta=`{minflt_delta}`, majflt_delta=`{majflt_delta}`",
    ]
    (OUT_DIR / "e48_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Execute E-48 V4-P5 PIL-2 Mode L suite.")
    ap.add_argument(
        "--mode",
        choices=("all", "fastrk4", "basilisk", "basilisk-worker", "analyze"),
        default="all",
    )
    ap.add_argument("--com", default="COM18")
    ap.add_argument("--baud", type=int, default=921600)
    ap.add_argument("--t2-ip", default=os.environ.get("CCR_T2_ETH_LINKLOCAL_IP", "<RPI_ETH_LINKLOCAL_IP>"))
    ap.add_argument("--ssh-host", default=os.environ.get("CCR_T2_ETH_LINKLOCAL_IP", "<RPI_ETH_LINKLOCAL_IP>"))
    ap.add_argument("--ssh-user", default=os.environ.get("CCR_T2_USER", "<T2_USER>"))
    ap.add_argument("--ssh-pass", default=os.environ.get("CCR_T2_PASS", ""))
    ap.add_argument("--port-f32", type=int, default=55400)
    ap.add_argument("--port-f64", type=int, default=55401)
    ap.add_argument("--t1-tcp-port", type=int, default=19418)
    args = ap.parse_args(argv)

    if args.mode == "basilisk-worker":
        return _run_basilisk_worker(
            t1_tcp_port=args.t1_tcp_port,
            t2_ip=args.t2_ip,
            port_f32=args.port_f32,
            port_f64=args.port_f64,
        )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = _verify_sealed_manifest()
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    scenarios_fast = _build_e48_fastrk4_scenarios()
    t0 = time.perf_counter()

    meta_p = OUT_DIR / "_ckpt" / "hw_meta.json"
    meta_p.parent.mkdir(parents=True, exist_ok=True)
    hw_meta: dict[str, Any] = (
        json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
    )

    if "t2_pre" not in hw_meta:
        hw_meta["t2_pre"] = _query_t2_telemetry(args.ssh_host, args.ssh_user, args.ssh_pass)
        meta_p.write_text(json.dumps(hw_meta, indent=2), encoding="utf-8")

    if args.mode in ("all", "fastrk4"):
        all_fast_rows: list[dict[str, Any]] = []
        for plat in ("python_f64", "host_c99_f32", "t2_rt_f32", "t2_rt_f64", "t1_f32"):
            prows, pmeta = _run_platform_fast(
                platform=plat,
                scenarios=scenarios_fast,
                sc_cfg=sc_cfg,
                manifest=manifest,
                com_port=args.com,
                baudrate=args.baud,
                t2_ip=args.t2_ip,
                port_f32=args.port_f32,
                port_f64=args.port_f64,
            )
            all_fast_rows.extend(prows)
            if plat == "t1_f32" and "t1_meta" not in hw_meta:
                hw_meta["t1_meta"] = pmeta
                meta_p.write_text(json.dumps(hw_meta, indent=2), encoding="utf-8")
        _write_csv(OUT_DIR / "e48_fastrk4_episodes.csv", all_fast_rows)

        pure_ckpt = OUT_DIR / "_ckpt" / "pure_f64.json"
        if pure_ckpt.exists():
            pure_rows = json.loads(pure_ckpt.read_text(encoding="utf-8"))
        else:
            pure_rows = _run_pure_f64_on_target(
                sc_cfg=sc_cfg,
                scenarios=scenarios_fast,
                ssh_host=args.ssh_host,
                ssh_user=args.ssh_user,
                ssh_pass=args.ssh_pass,
            )
            pure_ckpt.write_text(json.dumps(pure_rows, indent=2), encoding="utf-8")
        _write_csv(OUT_DIR / "e48_pure_f64_parity.csv", pure_rows)

    if args.mode in ("all", "basilisk"):
        bsk_py = str(V3_ROOT / ".venv_bsk" / "Scripts" / "python.exe")
        bridge = _SerialTcpBridge(args.com, args.baud)
        bridge.start()
        try:
            cmd = [
                bsk_py,
                "-u",
                str(Path(__file__).resolve()),
                "--mode",
                "basilisk-worker",
                "--t1-tcp-port",
                str(bridge.port),
                "--t2-ip",
                args.t2_ip,
                "--port-f32",
                str(args.port_f32),
                "--port-f64",
                str(args.port_f64),
            ]
            subprocess.run(cmd, check=True)
        finally:
            bridge.stop()

    hw_meta["t2_post"] = _query_t2_telemetry(args.ssh_host, args.ssh_user, args.ssh_pass)
    hw_meta["prev_wall_s"] = float(hw_meta.get("prev_wall_s", 0.0)) + (time.perf_counter() - t0)
    meta_p.write_text(json.dumps(hw_meta, indent=2), encoding="utf-8")

    if args.mode in ("all", "analyze") or (OUT_DIR / "e48_basilisk_episodes.csv").exists():
        summary = _run_analysis(
            t1_meta=hw_meta.get("t1_meta", {}),
            t2_pre=hw_meta["t2_pre"],
            t2_post=hw_meta["t2_post"],
            wall_time_s=float(hw_meta["prev_wall_s"]),
        )
        print(
            json.dumps({k: v for k, v in summary.items() if k != "attribution_summary"}, indent=2)
        )
        return 0 if summary["overall_pass"] else 1
    print(f"Completed mode={args.mode} in {hw_meta['prev_wall_s']:.2f} s.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
