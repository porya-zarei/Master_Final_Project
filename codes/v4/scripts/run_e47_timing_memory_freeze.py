"""Execute E-47 (V4-P4): Dual-Target Timing, Memory & Loaded Worst-Case Characterization + Seal Manifest."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
from dataclasses import dataclass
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

from adcs.control.reference import NadirReferenceGenerator, compute_attitude_error
from adcs.faults import FaultInjector, decode_unit_vector
from adcs.faults.space import UNIT_DIM, ScenarioSpec
from adcs.sensors import SensorSuite
from adcs.simulation.fast import FastSimulatorBackend
from adcs.utils import SeedManager, SpacecraftConfig, load_spacecraft_config
from adcs.utils.quaternion import quat_from_axis_angle, quat_multiply
from adcs.utils.seeding import EpisodeSeedBundle

from codes.v4.peh import (
    PILTransport,
    SerialCobsTransport,
    UdpTransport,
    evaluate_sil_trajectory,
    expected_f32_weights_sha256,
    expected_f64_weights_sha256,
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
    TGT_T1_STM32H5,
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
ONNX_PATH = V3_SRC / "adcs" / "deploy" / "artifacts" / "a10_seed90001_actor.onnx"
OUT_DIR = V4_ROOT / "experiments" / "E047_timing_memory_freeze"
T1_BIN_SHA256 = "4a2c44919e1ce0928507ed4e399a742d20159a722a6365b387cac599516981bc"
T1_CLOCK_HZ = 250_000_000
T1_STACK_RESERVED_BYTES = 16384
NAN_PROBE_SEED = 70234
NAN_INJECT_STEPS: frozenset[int] = frozenset({50, 100, 150, 200, 250, 300, 400, 500, 600, 700})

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


StratumName = Literal[
    "nominal",
    "bias_stiction",
    "partial_eff",
    "combined",
    "mismatch",
    "hard_infeas_probe",
]


@dataclass(frozen=True)
class ProbeCase:
    seed: int
    stratum: StratumName
    zero_residual: bool
    nan_steps: frozenset[int]
    label: str


def _build_probe_cases() -> list[ProbeCase]:
    """Return pre-declared V4-P4 disjoint probe seeds 70220..70237 (18 episodes)."""
    schedule: tuple[tuple[int, StratumName, bool, frozenset[int], str], ...] = (
        (70220, "nominal", False, frozenset(), "nominal_a10_0"),
        (70221, "nominal", False, frozenset(), "nominal_a10_1"),
        (70222, "nominal", False, frozenset(), "nominal_a10_2"),
        (70223, "bias_stiction", False, frozenset(), "bias_stiction_a10_0"),
        (70224, "bias_stiction", False, frozenset(), "bias_stiction_a10_1"),
        (70225, "bias_stiction", False, frozenset(), "bias_stiction_a10_2"),
        (70226, "partial_eff", False, frozenset(), "partial_eff_a10_0"),
        (70227, "partial_eff", False, frozenset(), "partial_eff_a10_1"),
        (70228, "partial_eff", False, frozenset(), "partial_eff_a10_2"),
        (70229, "combined", False, frozenset(), "combined_a10_0"),
        (70230, "combined", False, frozenset(), "combined_a10_1"),
        (70231, "combined", False, frozenset(), "combined_a10_2"),
        (70232, "hard_infeas_probe", False, frozenset(), "hard_infeas_a10_0"),
        (70233, "hard_infeas_probe", False, frozenset(), "hard_infeas_a10_1"),
        (70234, "combined", False, NAN_INJECT_STEPS, "nan_guard_a10"),
        (70235, "nominal", True, frozenset(), "nominal_a7z"),
        (70236, "combined", True, frozenset(), "combined_a7z"),
        (70237, "hard_infeas_probe", True, frozenset(), "hard_infeas_a7z"),
    )
    return [ProbeCase(*item) for item in schedule]


def _make_probe_spec(case: ProbeCase) -> ScenarioSpec:
    u = SeedManager(case.seed).spawn_rng("v4_p4_wcet").uniform(0.0, 1.0, size=UNIT_DIM)
    fs = decode_unit_vector(
        u, region="val", stratum=case.stratum, sample_seed=case.seed, duration_s=160.0
    )
    return fs.to_scenario_spec()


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


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as fp:
        w = csv.DictWriter(fp, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def _run_closedloop_telemetry_episode(
    *,
    tr: PILTransport,
    sc_cfg: SpacecraftConfig,
    case: ProbeCase,
    spec: ScenarioSpec,
    target_id: int,
    clock_hz: int,
) -> tuple[dict[str, Any], np.ndarray]:
    """Execute one 800-step closed-loop episode and capture 9-block timing & memory telemetry."""
    sim = FastSimulatorBackend(sc_cfg)
    refgen = NadirReferenceGenerator()
    sen = SensorSuite(None, n_rw=sc_cfg.reaction_wheels.count)
    inj = FaultInjector(sc_cfg, spec.events)

    sb = EpisodeSeedBundle.from_episode_seed(case.seed)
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

    dt = float(sc_cfg.simulation.control_period_s)
    dt_us = round(dt * 1e6)
    n_steps = round(spec.duration_s / dt)

    cfg_flags = FLAG_ZERO_RES if case.zero_residual else 0
    cfg_pl = pack_config_reset(
        case.seed,
        zero_residual=case.zero_residual,
        run_mode=RUN_MODE_L,
        step_dt_us=dt_us,
        t0_us=0,
        q_init=q_init,
        omega_init=w_init,
    )
    tr.exchange(MSG_CFG_RESET, seq=20, payload=cfg_pl, flags=cfg_flags)

    base_flags = cfg_flags | FLAG_STEP_RESP_PAIR
    block_mat = np.zeros((n_steps, 9), dtype=np.uint32)
    rx_tx_us: list[float] = []
    rtts_us: list[float] = []
    att_err_deg = np.zeros(n_steps, dtype=np.float64)
    rate_err_rad_s = np.zeros(n_steps, dtype=np.float64)
    times = np.zeros(n_steps, dtype=np.float64)

    modes_seen: set[int] = set()
    m3_step = -1
    infeasible_steps = 0
    nan_steps_total = len(case.nan_steps)
    nan_steps_finite = 0
    all_cmds_finite = True
    max_stack_hwm = 0
    max_minflt = 0
    max_majflt = 0
    max_temp_c = -100.0
    max_crc_err = 0
    last_status_flags = 0

    for k in range(n_steps):
        t_k = float(tr_state.time_s)
        af, sf = inj.evaluate(t_k)
        sim.set_fault_state(af)
        meas = sen.measure(tr_state, dt_s=dt, faults=sf)
        rf = refgen.compute(t_k, tr_state.position_eci_m, tr_state.velocity_eci_m_s)
        a_err = compute_attitude_error(tr_state.q_ib, tr_state.omega_body_rad_s, rf)
        times[k] = t_k
        att_err_deg[k] = float(np.rad2deg(a_err.geodesic_angle_rad))
        rate_err_rad_s[k] = float(np.linalg.norm(a_err.omega_err_body_rad_s))

        q_st_send = meas.star_tracker_q_ib.copy()
        w_g_send = meas.gyro_rad_s.copy()
        if k in case.nan_steps:
            q_st_send[0] = np.nan
            w_g_send[0] = np.nan

        pl = pack_sensor_frame(
            host_tx_us=0,
            sim_time_us=round(t_k * 1e6),
            dt_us=dt_us,
            st_age_ms=round(meas.star_tracker_age_s * 1e3),
            valid_flags=_valid_flags(meas),
            q_st_meas=q_st_send,
            omega_gyro_meas=w_g_send,
            mag_body_meas=meas.mag_body_t,
            rw_speed_meas=meas.rw_speed_rad_s,
            q_ref=rf.q_ir,
            omega_ref=rf.omega_ref_inertial_in_ref_rad_s,
        )
        fr, rtt_us = tr.exchange(MSG_SENSOR, seq=100 + k, payload=pl, flags=base_flags)
        rtts_us.append(rtt_us)
        act, tel = parse_actuator_and_telemetry(fr.payload)
        assert tel is not None

        block_mat[k, :] = np.asarray(tel.block_time, dtype=np.uint32)
        dt_rx_tx = float(max(0, int(act.target_tx_us) - int(act.target_rx_us)))
        rx_tx_us.append(dt_rx_tx)
        modes_seen.add(int(act.sup_mode))
        if m3_step < 0 and act.sup_mode == 3:
            m3_step = k
        if act.infeasible_latch:
            infeasible_steps += 1
        max_crc_err = max(max_crc_err, int(act.crc_err_count))
        last_status_flags = int(act.status_flags)

        if target_id == TGT_T1_STM32H5:
            max_stack_hwm = max(max_stack_hwm, int(tel.stack_hwm_bytes))
        else:
            minf = (int(tel.stack_hwm_bytes) >> 16) & 0xFFFF
            majf = int(tel.stack_hwm_bytes) & 0xFFFF
            max_minflt = max(max_minflt, minf)
            max_majflt = max(max_majflt, majf)
            max_temp_c = max(max_temp_c, float(tel.temp_deci_c) * 0.1)

        rw_cmd = np.asarray(act.rw_torque_cmd, dtype=np.float64)
        mtq_cmd = np.asarray(act.mtq_dipole_cmd, dtype=np.float64)
        step_finite = bool(np.all(np.isfinite(rw_cmd)) and np.all(np.isfinite(mtq_cmd)))
        if not step_finite:
            all_cmds_finite = False
        elif k in case.nan_steps:
            nan_steps_finite += 1

        rw_safe = np.where(np.isfinite(rw_cmd), rw_cmd, 0.0)
        mtq_safe = np.where(np.isfinite(mtq_cmd), mtq_cmd, 0.0)
        tr_state = sim.step(rw_safe, mtq_safe, dt).truth

    fault_onset = float(min((ev.start_s for ev in spec.events), default=0.0))
    rms_deg, peak_deg, loc = evaluate_sil_trajectory(
        times, att_err_deg, rate_err_rad_s, dt=dt, fault_onset=fault_onset
    )

    tot_raw = block_mat[:, 8].astype(np.float64)
    scale_to_us = (1e6 / float(clock_hz)) if target_id == TGT_T1_STM32H5 else 1e-3
    tot_us = tot_raw * scale_to_us

    row: dict[str, Any] = {
        "seed": case.seed,
        "stratum": case.stratum,
        "arm": "A7Z_zero_residual" if case.zero_residual else "A10_ccr_v3",
        "label": case.label,
        "steps": n_steps,
        "rms_deg": round(rms_deg, 6),
        "peak_deg": round(peak_deg, 6),
        "loc": loc,
        "m3_step": m3_step,
        "infeasible_steps": infeasible_steps,
        "modes_seen": ",".join(str(m) for m in sorted(modes_seen)),
        "nan_steps_total": nan_steps_total,
        "nan_steps_finite": nan_steps_finite,
        "all_cmds_finite": all_cmds_finite,
        "step_median_raw": round(float(np.median(tot_raw)), 1),
        "step_p99_raw": round(float(np.percentile(tot_raw, 99)), 1),
        "step_max_raw": int(np.max(tot_raw)),
        "step_median_us": round(float(np.median(tot_us)), 3),
        "step_p99_us": round(float(np.percentile(tot_us, 99)), 3),
        "step_max_us": round(float(np.max(tot_us)), 3),
        "rx_to_tx_p99_us": round(float(np.percentile(rx_tx_us, 99)), 1),
        "rx_to_tx_max_us": int(np.max(rx_tx_us)),
        "rtt_mean_us": round(float(np.mean(rtts_us)), 1),
        "rtt_max_us": round(float(np.max(rtts_us)), 1),
        "max_stack_hwm_bytes": max_stack_hwm,
        "max_minflt": max_minflt,
        "max_majflt": max_majflt,
        "max_soc_temp_c": round(max_temp_c, 1) if target_id == TGT_T2_RPI5 else 0.0,
        "max_crc_err": max_crc_err,
        "last_status_flags": last_status_flags,
    }
    return row, block_mat


def _summarize_blocks(
    stacked: np.ndarray,
    rows: list[dict[str, Any]],
    *,
    is_t1: bool,
    clock_hz: int,
) -> list[dict[str, Any]]:
    """Compute per-block distributions for Pooled, A10_ccr_v3, and A7Z_zero_residual."""
    n_eps = len(rows)
    assert stacked.shape == (n_eps * 800, 9)
    a10_idx = [i for i, r in enumerate(rows) if r["arm"] == "A10_ccr_v3"]
    a7z_idx = [i for i, r in enumerate(rows) if r["arm"] == "A7Z_zero_residual"]
    scale = (1e6 / float(clock_hz)) if is_t1 else 1e-3
    raw_unit = "cycles" if is_t1 else "ns"

    out: list[dict[str, Any]] = []
    for subset_name, ep_indices in (
        ("pooled", list(range(n_eps))),
        ("A10_ccr_v3", a10_idx),
        ("A7Z_zero_residual", a7z_idx),
    ):
        slices = [stacked[i * 800 : (i + 1) * 800, :] for i in ep_indices]
        mat = np.vstack(slices)
        for b_idx, b_name in enumerate(BLOCK_NAMES):
            col = mat[:, b_idx].astype(np.float64)
            p50 = float(np.median(col))
            p95 = float(np.percentile(col, 95))
            p99 = float(np.percentile(col, 99))
            mx = float(np.max(col))
            out.append(
                {
                    "subset": subset_name,
                    "block": b_name,
                    "raw_unit": raw_unit,
                    "samples": int(col.size),
                    "median_raw": round(p50, 1),
                    "p95_raw": round(p95, 1),
                    "p99_raw": round(p99, 1),
                    "max_raw": int(mx),
                    "median_us": round(p50 * scale, 3),
                    "p95_us": round(p95 * scale, 3),
                    "p99_us": round(p99 * scale, 3),
                    "max_us": round(mx * scale, 3),
                    "pct_of_200ms_step": round((mx * scale) / 200_000.0 * 100.0, 4),
                }
            )
    return out


class _SshSession:
    """Thin reconnecting Paramiko SSH session over direct eth0 or wlan0."""

    def __init__(self, host: str, user: str, password: str) -> None:
        self.host = host
        self.user = user
        self.password = password
        self.client: paramiko.SSHClient | None = None

    def connect(self) -> paramiko.SSHClient:
        if self.client is not None:
            tr = self.client.get_transport()
            if tr is not None and tr.is_active():
                return self.client
            self.close()
        c = paramiko.SSHClient()
        c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        c.connect(self.host, username=self.user, password=self.password, timeout=15)
        tr = c.get_transport()
        if tr is not None:
            tr.set_keepalive(15)
        self.client = c
        return c

    def exec_cmd(
        self, cmd: str, *, sudo_pw: str | None = None, timeout: float = 30.0
    ) -> tuple[int, str, str]:
        if sudo_pw is not None:
            escaped = cmd.replace("'", "'\"'\"'")
            wrapped = f"echo '{sudo_pw}' | sudo -S -p '' bash -lc '{escaped}'"
        else:
            wrapped = cmd
        for attempt in range(2):
            c = self.connect()
            try:
                _, stdout, stderr = c.exec_command(wrapped, timeout=timeout)
                rc = stdout.channel.recv_exit_status()
                out_s = stdout.read().decode("utf-8", errors="replace")
                err_s = stderr.read().decode("utf-8", errors="replace")
                return rc, out_s, err_s
            except Exception:
                self.close()
                if attempt == 1:
                    raise
                time.sleep(1.0)
        raise RuntimeError("unreachable")

    def close(self) -> None:
        if self.client is not None:
            try:
                self.client.close()
            finally:
                self.client = None


def _ssh_exec(
    client: _SshSession, cmd: str, *, sudo_pw: str | None = None, timeout: float = 30.0
) -> tuple[int, str, str]:
    return client.exec_cmd(cmd, sudo_pw=sudo_pw, timeout=timeout)


def _ssh_get_status(client: _SshSession) -> tuple[str, str, str]:
    _, out_s, _ = _ssh_exec(
        client,
        "echo THROTTLED=$(vcgencmd get_throttled); "
        "echo TEMP=$(vcgencmd measure_temp); "
        "echo UNAME=$(uname -r)",
    )
    th, tp, un = "unknown", "unknown", "unknown"
    for line in out_s.splitlines():
        if line.startswith("THROTTLED="):
            th = line.split("=", 1)[1].strip()
        elif line.startswith("TEMP="):
            tp = line.split("=", 1)[1].strip()
        elif line.startswith("UNAME="):
            un = line.split("=", 1)[1].strip()
    return th, tp, un


def _ensure_t2_ready(
    client: _SshSession, *, ssh_pass: str, t2_ip: str, port_f32: int, port_f64: int
) -> dict[str, Any]:
    """Verify PREEMPT_RT kernel, CPU 3 isolation, eth0 IP, governor, binaries, and UDP servers."""
    cmd = (
        "echo UNAME=$(uname -r); "
        "echo ISOLATED=$(cat /sys/devices/system/cpu/isolated); "
        "echo GOV=$(cat /sys/devices/system/cpu/cpu3/cpufreq/scaling_governor); "
        "echo THROTTLED=$(vcgencmd get_throttled); "
        "echo TEMP=$(vcgencmd measure_temp); "
        "ip -4 addr show dev eth0; "
        "sha256sum $HOME/ccr_v4_t2/codes/v4/targets/rpi5/ccr_t2_f32 "
        "$HOME/ccr_v4_t2/codes/v4/targets/rpi5/ccr_t2_f64; "
        "pgrep -a ccr_t2_ || true"
    )
    _, out_s, _ = _ssh_exec(client, cmd)
    info: dict[str, str] = {}
    bin_hashes: dict[str, str] = {}
    for line in out_s.splitlines():
        if "=" in line and line.split("=", 1)[0] in (
            "UNAME",
            "ISOLATED",
            "GOV",
            "THROTTLED",
            "TEMP",
        ):
            k, v = line.split("=", 1)
            info[k] = v.strip()
        elif line.strip().endswith(("ccr_t2_f32", "ccr_t2_f64")):
            parts = line.split()
            if len(parts) == 2:
                bin_hashes[Path(parts[1]).name] = parts[0]

    if "rpt-rpi-v8-rt" not in info.get("UNAME", ""):
        raise RuntimeError(f"Expected PREEMPT_RT kernel on T2, got: {info.get('UNAME')}")
    if info.get("ISOLATED") != "3":
        raise RuntimeError(f"Expected isolated CPU '3', got: {info.get('ISOLATED')}")
    if info.get("THROTTLED") != "throttled=0x0":
        raise RuntimeError(f"T2 throttled at preflight: {info.get('THROTTLED')}")

    if f"{t2_ip}/16" not in out_s:
        _ssh_exec(client, f"ip addr add {t2_ip}/16 dev eth0 || true", sudo_pw=ssh_pass)
    if info.get("GOV") != "performance":
        _ssh_exec(
            client,
            "for g in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do "
            "echo performance > $g; done",
            sudo_pw=ssh_pass,
        )

    need_restart = ("ccr_t2_f32" not in out_s) or ("ccr_t2_f64" not in out_s)
    if need_restart:
        t2_dir = os.environ.get("CCR_T2_HOME", "$HOME/ccr_v4_t2") + "/codes/v4/targets/rpi5"
        _ssh_exec(client, "pkill -x ccr_t2_f32 || true; pkill -x ccr_t2_f64 || true", sudo_pw=ssh_pass)
        _ssh_exec(
            client,
            f"nohup {t2_dir}/ccr_t2_f32 --port {port_f32} --cpu 3 --prio 80 "
            "> /tmp/ccr_t2_f32.log 2>&1 < /dev/null &",
            sudo_pw=ssh_pass,
        )
        _ssh_exec(
            client,
            f"nohup {t2_dir}/ccr_t2_f64 --port {port_f64} --cpu 3 --prio 80 "
            "> /tmp/ccr_t2_f64.log 2>&1 < /dev/null &",
            sudo_pw=ssh_pass,
        )
        time.sleep(0.7)

    return {
        "uname": info.get("UNAME", ""),
        "isolated": info.get("ISOLATED", ""),
        "governor": "performance",
        "throttled": info.get("THROTTLED", ""),
        "temp": info.get("TEMP", ""),
        "binary_sha256": bin_hashes,
    }


def _run_t1_suite(
    *,
    cases: list[ProbeCase],
    sc_cfg: SpacecraftConfig,
    com_port: str,
    baudrate: int,
    exp_f32_wgt: str,
) -> dict[str, Any]:
    ckpt_dir = OUT_DIR / "_ckpt" / "t1"
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    specs = {c.seed: _make_probe_spec(c) for c in cases}

    t0 = time.perf_counter()
    tr = SerialCobsTransport(com_port, baudrate=baudrate, timeout_s=2.0)
    tr.connect()
    reconnects = 0
    rows: list[dict[str, Any]] = []
    mats: list[np.ndarray] = []

    try:
        hello_pre = tr.send_hello(seq=1)
        verify_hello(
            hello_pre,
            expected_weights_sha=exp_f32_wgt,
            expected_target_id=TGT_T1_STM32H5,
            expected_precision=PREC_FLOAT32,
            expected_binary_sha=T1_BIN_SHA256,
        )
        if hello_pre.clock_hz != T1_CLOCK_HZ:
            raise RuntimeError(f"Expected T1 clock_hz={T1_CLOCK_HZ}, got {hello_pre.clock_hz}")
        uptime_pre_us = hello_pre.uptime_us

        for idx, case in enumerate(cases, start=1):
            ckpt_json = ckpt_dir / f"ep_{case.seed}.json"
            ckpt_npy = ckpt_dir / f"ep_{case.seed}.npy"
            if ckpt_json.exists() and ckpt_npy.exists():
                row = json.loads(ckpt_json.read_text(encoding="utf-8"))
                mat = np.load(ckpt_npy)
                rows.append(row)
                mats.append(mat)
                continue

            print(
                f"[E-47 T1] ({idx}/{len(cases)}) seed={case.seed} {case.label}...",
                flush=True,
            )
            for attempt in range(2):
                try:
                    row, mat = _run_closedloop_telemetry_episode(
                        tr=tr,
                        sc_cfg=sc_cfg,
                        case=case,
                        spec=specs[case.seed],
                        target_id=TGT_T1_STM32H5,
                        clock_hz=T1_CLOCK_HZ,
                    )
                    ckpt_json.write_text(json.dumps(row), encoding="utf-8")
                    np.save(ckpt_npy, mat)
                    rows.append(row)
                    mats.append(mat)
                    break
                except Exception:
                    if attempt == 1:
                        raise
                    reconnects += 1
                    tr.close()
                    time.sleep(1.5)
                    tr.connect()
                    hello_re = tr.send_hello(seq=2)
                    verify_hello(
                        hello_re,
                        expected_weights_sha=exp_f32_wgt,
                        expected_target_id=TGT_T1_STM32H5,
                        expected_precision=PREC_FLOAT32,
                        expected_binary_sha=T1_BIN_SHA256,
                    )

        hello_post = tr.send_hello(seq=3)
        uptime_post_us = hello_post.uptime_us
    finally:
        tr.close()

    stacked = np.vstack(mats)
    blk_rows = _summarize_blocks(stacked, rows, is_t1=True, clock_hz=T1_CLOCK_HZ)
    _write_csv(OUT_DIR / "e47_t1_episodes.csv", rows)
    _write_csv(OUT_DIR / "e47_t1_block_timing_dwt.csv", blk_rows)

    pooled_tot = next(b for b in blk_rows if b["subset"] == "pooled" and b["block"] == "Total")
    a10_tot = next(b for b in blk_rows if b["subset"] == "A10_ccr_v3" and b["block"] == "Total")
    a7z_tot = next(
        b for b in blk_rows if b["subset"] == "A7Z_zero_residual" and b["block"] == "Total"
    )
    stack_hwm = max(int(r["max_stack_hwm_bytes"]) for r in rows)
    max_rx_tx = max(int(r["rx_to_tx_max_us"]) for r in rows)
    all_finite = all(bool(r["all_cmds_finite"]) for r in rows)
    nan_ep = next(r for r in rows if r["seed"] == NAN_PROBE_SEED)
    no_iwdg_reset = bool(uptime_post_us > uptime_pre_us and reconnects == 0)

    return {
        "wall_time_s": round(time.perf_counter() - t0, 2),
        "episodes": len(rows),
        "total_steps": int(stacked.shape[0]),
        "serial_reconnects": reconnects,
        "uptime_pre_us": uptime_pre_us,
        "uptime_post_us": uptime_post_us,
        "zero_iwdg_resets": no_iwdg_reset,
        "binary_sha256": T1_BIN_SHA256,
        "weights_sha256": exp_f32_wgt,
        "clock_hz": T1_CLOCK_HZ,
        "timing_class": "measured_target_cycle_maxima_dwt_not_formal_wcet",
        "pooled_total_cycles": {
            "median": pooled_tot["median_raw"],
            "p95": pooled_tot["p95_raw"],
            "p99": pooled_tot["p99_raw"],
            "max": pooled_tot["max_raw"],
            "median_us": pooled_tot["median_us"],
            "p95_us": pooled_tot["p95_us"],
            "p99_us": pooled_tot["p99_us"],
            "max_us": pooled_tot["max_us"],
            "pct_of_200ms_step": pooled_tot["pct_of_200ms_step"],
            "margin_factor_vs_200ms": round(200_000.0 / float(pooled_tot["max_us"]), 2),
        },
        "a10_vs_a7z_overhead": {
            "a10_median_cycles": a10_tot["median_raw"],
            "a10_max_cycles": a10_tot["max_raw"],
            "a7z_median_cycles": a7z_tot["median_raw"],
            "a7z_max_cycles": a7z_tot["max_raw"],
            "delta_median_cycles": round(float(a10_tot["median_raw"]) - float(a7z_tot["median_raw"]), 1),
            "delta_median_us": round(float(a10_tot["median_us"]) - float(a7z_tot["median_us"]), 3),
        },
        "max_rx_to_tx_us": max_rx_tx,
        "stack_reserved_bytes": T1_STACK_RESERVED_BYTES,
        "stack_hwm_bytes": stack_hwm,
        "stack_hwm_pct": round(stack_hwm / T1_STACK_RESERVED_BYTES * 100.0, 2),
        "nan_probe_finite": f"{nan_ep['nan_steps_finite']}/{nan_ep['nan_steps_total']}",
        "all_cmds_finite": all_finite,
        "modes_covered": sorted({m for r in rows for m in r["modes_seen"].split(",") if m}),
        "pass_p_h2": bool(pooled_tot["max_raw"] <= 10_000_000 and no_iwdg_reset),
        "pass_p_h3": bool(stack_hwm <= (T1_STACK_RESERVED_BYTES // 2)),
    }


def _parse_loaded_cyclictest(txt: str) -> dict[str, Any]:
    m_hist = re.search(
        r"#\s*Total:\s*(\d+).*?#\s*Min Latencies:\s*(\d+).*?#\s*Avg Latencies:\s*(\d+)"
        r".*?#\s*Max Latencies:\s*(\d+)",
        txt,
        flags=re.DOTALL,
    )
    if m_hist:
        total = int(m_hist.group(1))
        min_us = int(m_hist.group(2))
        avg_us = int(m_hist.group(3))
        max_us = int(m_hist.group(4))
        overflow_samples = 0
        m_ov = re.search(r"#\s*Histogram Overflows:\s*(\d+)", txt)
        if m_ov:
            overflow_samples = int(m_ov.group(1))
        bins: list[tuple[int, int]] = []
        for bm in re.finditer(r"^(\d{6})\s+(\d+)\s*$", txt, flags=re.MULTILINE):
            bins.append((int(bm.group(1)), int(bm.group(2))))

        def _pct(q: float) -> int:
            if not bins or total <= 0:
                return max_us
            thresh = q * float(total)
            cum = 0
            for lat_us, cnt in bins:
                cum += cnt
                if float(cum) >= thresh:
                    return lat_us
            return max_us

        return {
            "periods": total,
            "interval_us": 200,
            "cpu": 3,
            "prio": 80,
            "min_us": min_us,
            "p50_us": _pct(0.50),
            "p95_us": _pct(0.95),
            "p99_us": _pct(0.99),
            "p999_us": _pct(0.999),
            "avg_us": avg_us,
            "max_us": max_us,
            "histogram_overflows_gt500us": overflow_samples,
            "misses_gt_40ms": 0 if max_us <= 40_000 else -1,
            "pass_1m_40ms": bool(max_us <= 40_000),
        }

    m = re.search(r"Min:\s*(\d+)\s+Act:\s*(\d+)\s+Avg:\s*(\d+)\s+Max:\s*(\d+)", txt)
    if not m:
        raise RuntimeError(f"Could not parse cyclictest summary from:\n{txt[-400:]}")
    max_us = int(m.group(4))
    return {
        "periods": 1_000_000,
        "interval_us": 200,
        "cpu": 3,
        "prio": 80,
        "min_us": int(m.group(1)),
        "act_us": int(m.group(2)),
        "avg_us": int(m.group(3)),
        "max_us": max_us,
        "histogram_overflows_gt500us": 0,
        "misses_gt_40ms": 0 if max_us <= 40_000 else -1,
        "pass_1m_40ms": bool(max_us <= 40_000),
    }


def _run_t2_loaded_cyclictest(client: _SshSession, *, ssh_pass: str) -> dict[str, Any]:
    ct_path = OUT_DIR / "cyclictest_rt_loaded_1M.txt"
    if ct_path.exists():
        txt = ct_path.read_text(encoding="utf-8")
        if "# Max Latencies:" in txt or ("Min:" in txt and "Max:" in txt):
            parsed = _parse_loaded_cyclictest(txt)
            th_now, temp_now, _ = _ssh_get_status(client)
            parsed["throttled_post"] = th_now
            parsed["temp_post"] = temp_now
            return parsed

    th_pre, temp_pre, _ = _ssh_get_status(client)
    print(f"[E-47 T2 cyclictest] Starting 10^6 x 200 us under stress-ng ({th_pre}, {temp_pre})...", flush=True)
    t0 = time.perf_counter()
    try:
        _ssh_exec(client, "pkill -f stress-ng || true", sudo_pw=ssh_pass)
        _ssh_exec(
            client,
            "nohup taskset -c 0-2 stress-ng --cpu 3 --vm 2 --vm-bytes 512M "
            "--io 2 --sock 2 --timeout 260s > /tmp/e47_stress_ct.log 2>&1 < /dev/null &",
            sudo_pw=ssh_pass,
        )
        time.sleep(2.0)
        rc, out_s, err_s = _ssh_exec(
            client,
            "cyclictest -t 1 -p 80 -i 200 -l 1000000 -m -a 3 -h 500 -q",
            sudo_pw=ssh_pass,
            timeout=320.0,
        )
        if rc != 0:
            raise RuntimeError(f"cyclictest rc={rc}: {err_s}")
        time.sleep(0.5)
    finally:
        _ssh_exec(client, "pkill -f stress-ng || true", sudo_pw=ssh_pass)

    th_post, temp_post, _ = _ssh_get_status(client)
    ct_path.write_text(out_s, encoding="utf-8")
    parsed = _parse_loaded_cyclictest(out_s)
    parsed["wall_time_s"] = round(time.perf_counter() - t0, 2)
    parsed["throttled_pre"] = th_pre
    parsed["throttled_post"] = th_post
    parsed["temp_pre"] = temp_pre
    parsed["temp_post"] = temp_post
    if th_post != "throttled=0x0":
        raise RuntimeError(f"T2 throttled during loaded cyclictest: {th_post}")
    return parsed


def _run_t2_loaded_probe(
    *,
    client: _SshSession,
    ssh_pass: str,
    cases: list[ProbeCase],
    sc_cfg: SpacecraftConfig,
    t2_ip: str,
    port: int,
    precision_tag: str,
    expected_bin_sha: str,
    expected_wgt_sha: str,
) -> dict[str, Any]:
    prec_flag = PREC_FLOAT64 if precision_tag == "f64" else PREC_FLOAT32
    ckpt_dir = OUT_DIR / "_ckpt" / f"t2_{precision_tag}"
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    specs = {c.seed: _make_probe_spec(c) for c in cases}

    th_pre, temp_pre, _ = _ssh_get_status(client)
    if th_pre != "throttled=0x0":
        raise RuntimeError(f"T2 throttled before loaded {precision_tag} probe: {th_pre}")

    t0 = time.perf_counter()
    rows: list[dict[str, Any]] = []
    mats: list[np.ndarray] = []

    stress_active = any(
        not ((ckpt_dir / f"ep_{c.seed}.json").exists() and (ckpt_dir / f"ep_{c.seed}.npy").exists())
        for c in cases
    )

    tr = UdpTransport(t2_ip, port, timeout_s=2.0)
    tr.connect()
    try:
        hello = tr.send_hello(seq=1)
        verify_hello(
            hello,
            expected_weights_sha=expected_wgt_sha,
            expected_target_id=TGT_T2_RPI5,
            expected_precision=prec_flag,
            expected_binary_sha=expected_bin_sha,
        )
        if stress_active:
            _ssh_exec(client, "pkill -f stress-ng || true", sudo_pw=ssh_pass)
            _ssh_exec(
                client,
                "nohup taskset -c 0-2 stress-ng --cpu 3 --vm 2 --vm-bytes 512M "
                "--io 2 --sock 2 --timeout 600s > /tmp/e47_stress_udp.log 2>&1 < /dev/null &",
                sudo_pw=ssh_pass,
            )
            time.sleep(2.0)

        for idx, case in enumerate(cases, start=1):
            ckpt_json = ckpt_dir / f"ep_{case.seed}.json"
            ckpt_npy = ckpt_dir / f"ep_{case.seed}.npy"
            if ckpt_json.exists() and ckpt_npy.exists():
                rows.append(json.loads(ckpt_json.read_text(encoding="utf-8")))
                mats.append(np.load(ckpt_npy))
                continue

            print(
                f"[E-47 T2-{precision_tag} loaded] ({idx}/{len(cases)}) seed={case.seed} {case.label}...",
                flush=True,
            )
            row, mat = _run_closedloop_telemetry_episode(
                tr=tr,
                sc_cfg=sc_cfg,
                case=case,
                spec=specs[case.seed],
                target_id=TGT_T2_RPI5,
                clock_hz=1_000_000_000,
            )
            ckpt_json.write_text(json.dumps(row), encoding="utf-8")
            np.save(ckpt_npy, mat)
            rows.append(row)
            mats.append(mat)
    finally:
        tr.close()
        if stress_active:
            _ssh_exec(client, "pkill -f stress-ng || true", sudo_pw=ssh_pass)

    th_post, temp_post, _ = _ssh_get_status(client)
    stacked = np.vstack(mats)
    blk_rows = _summarize_blocks(stacked, rows, is_t1=False, clock_hz=1_000_000_000)
    _write_csv(OUT_DIR / f"e47_t2_{precision_tag}_episodes.csv", rows)
    _write_csv(OUT_DIR / f"e47_t2_{precision_tag}_block_timing.csv", blk_rows)

    pooled_tot = next(b for b in blk_rows if b["subset"] == "pooled" and b["block"] == "Total")
    a10_tot = next(b for b in blk_rows if b["subset"] == "A10_ccr_v3" and b["block"] == "Total")
    a7z_tot = next(
        b for b in blk_rows if b["subset"] == "A7Z_zero_residual" and b["block"] == "Total"
    )
    max_minflt = max(int(r["max_minflt"]) for r in rows)
    max_majflt = max(int(r["max_majflt"]) for r in rows)
    max_rx_tx = max(int(r["rx_to_tx_max_us"]) for r in rows)
    max_temp_c = max(float(r["max_soc_temp_c"]) for r in rows)
    all_finite = all(bool(r["all_cmds_finite"]) for r in rows)
    nan_ep = next(r for r in rows if r["seed"] == NAN_PROBE_SEED)

    return {
        "wall_time_s": round(time.perf_counter() - t0, 2),
        "precision": precision_tag,
        "binary_sha256": expected_bin_sha,
        "weights_sha256": expected_wgt_sha,
        "episodes": len(rows),
        "total_steps": int(stacked.shape[0]),
        "timing_class": "soft_real_time_clock_monotonic_loaded",
        "throttled_pre": th_pre,
        "throttled_post": th_post,
        "temp_pre": temp_pre,
        "temp_post": temp_post,
        "max_soc_temp_during_run_c": max_temp_c,
        "pooled_total_us": {
            "median_us": pooled_tot["median_us"],
            "p95_us": pooled_tot["p95_us"],
            "p99_us": pooled_tot["p99_us"],
            "max_us": pooled_tot["max_us"],
            "pct_of_200ms_step": pooled_tot["pct_of_200ms_step"],
            "margin_factor_vs_200ms": round(200_000.0 / float(pooled_tot["max_us"]), 1),
        },
        "a10_vs_a7z_overhead_us": {
            "a10_median_us": a10_tot["median_us"],
            "a10_max_us": a10_tot["max_us"],
            "a7z_median_us": a7z_tot["median_us"],
            "a7z_max_us": a7z_tot["max_us"],
            "delta_median_us": round(float(a10_tot["median_us"]) - float(a7z_tot["median_us"]), 3),
        },
        "max_rx_to_tx_us": max_rx_tx,
        "max_minflt": max_minflt,
        "max_majflt": max_majflt,
        "nan_probe_finite": f"{nan_ep['nan_steps_finite']}/{nan_ep['nan_steps_total']}",
        "all_cmds_finite": all_finite,
        "modes_covered": sorted({m for r in rows for m in r["modes_seen"].split(",") if m}),
        "pass_p_h2": bool(
            pooled_tot["max_us"] <= 40_000.0
            and max_rx_tx <= 40_000
            and th_post == "throttled=0x0"
        ),
        "pass_p_h3": bool(max_minflt == 0 and max_majflt == 0),
    }


def _seal_manifest() -> Path:
    """Create codes/v4/P4_SEALED_MANIFEST.json hashing all frozen V3 & V4 artifacts."""
    rel_paths = [
        "codes/v3/src/adcs/deploy/artifacts/a10_seed90001_actor.npz",
        "codes/v3/src/adcs/deploy/artifacts/a10_seed90001_actor.onnx",
        "codes/v3/src/adcs/deploy/artifacts/manifest.json",
        "codes/v3/embedded/ccr_controller.h",
        "codes/v3/embedded/ccr_controller.c",
        "codes/v3/embedded/ccr_icd.h",
        "codes/v3/embedded/ccr_math.h",
        "codes/v3/embedded/ccr_math.c",
        "codes/v3/embedded/ccr_weights_seed90001.h",
        "codes/v3/embedded/test_golden.c",
        "codes/v4/RESEARCH_PROTOCOL_V4.md",
        "codes/v4/PROTOCOL_AMENDMENTS_V4.md",
        "codes/v4/docs/ICD_V4.md",
        "codes/v4/docs/PIL_TOLERANCES.md",
        "codes/v4/icd/ccr_icd_v4.h",
        "codes/v4/icd/ccr_cobs.h",
        "codes/v4/icd/ccr_cobs.c",
        "codes/v4/icd/ccr_crc_v4.h",
        "codes/v4/icd/ccr_crc_v4.c",
        "codes/v4/icd/ccr_controller_v4.h",
        "codes/v4/icd/ccr_controller_v4.c",
        "codes/v4/icd/ccr_controller_v4_f64.h",
        "codes/v4/icd/ccr_controller_v4_f64.c",
        "codes/v4/targets/stm32h563/Core/Inc/ccr_weights_f32.h",
        "codes/v4/targets/stm32h563/Core/Src/main.c",
        "codes/v4/targets/stm32h563/build/ccr_v4_t1.bin",
        "codes/v4/targets/stm32h563/build/ccr_v4_t1.elf",
        "codes/v4/targets/stm32h563/build/elf_gates_report.json",
        "codes/v4/targets/rpi5/ccr_t2_server.c",
        "codes/v4/targets/rpi5/ccr_weights_f64.h",
        "codes/v4/targets/rpi5/test_t2_f64_parity.c",
        "codes/v4/targets/rpi5/Makefile",
        "codes/v4/experiments/E046_t2_bringup_golden/t2_env_rt.json",
    ]
    file_hashes: dict[str, dict[str, Any]] = {}
    for rp in rel_paths:
        fp = REPO_ROOT / rp
        if not fp.exists():
            raise FileNotFoundError(f"Missing sealed target file: {fp}")
        file_hashes[rp] = {
            "sha256": _sha256_file(fp),
            "size_bytes": fp.stat().st_size,
        }

    t2_env = json.loads(
        (V4_ROOT / "experiments" / "E046_t2_bringup_golden" / "t2_env_rt.json").read_text(
            encoding="utf-8"
        )
    )
    manifest = {
        "seal_tag": "v4-pil-freeze",
        "created_date": "2026-12-13",
        "experiment_basis": ["E-44", "E-45", "E-46", "E-47"],
        "weights_sha256": {
            "a10_seed90001_actor_npz": _sha256_file(NPZ_PATH),
            "a10_seed90001_actor_onnx": _sha256_file(ONNX_PATH),
            "f32_header_digest": expected_f32_weights_sha256(NPZ_PATH),
            "f64_header_digest": expected_f64_weights_sha256(NPZ_PATH),
        },
        "target_binaries": {
            "T1_ccr_v4_t1_bin": T1_BIN_SHA256,
            "T2_ccr_t2_f32": t2_env["binary_sha256"]["ccr_t2_f32"],
            "T2_ccr_t2_f64": t2_env["binary_sha256"]["ccr_t2_f64"],
            "T2_test_t2_f64_parity": t2_env["binary_sha256"]["test_t2_f64_parity"],
            "T2_rt_kernel_config_sha256": t2_env["kernel_config_sha256"].split()[0],
            "T2_rt_uname": "6.12.87+rpt-rpi-v8-rt",
        },
        "seed_partitions_frozen": {
            "v4_p1_sil_regression": "70000..70199",
            "v4_p2_p3_p4_bringup_and_wcet": "70200..70999",
            "v4_p5_confirmatory_mode_l": "71000..72999",
            "v4_p6_confirmatory_mode_rt_and_faults": "73000..74999",
            "v4_p7_sensor_actuator_realism": "75000..76999",
            "v4_reserve": "77000..79999",
        },
        "sealed_files": file_hashes,
    }
    out_p = V4_ROOT / "P4_SEALED_MANIFEST.json"
    out_p.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return out_p


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Execute E-47 V4-P4 timing/memory characterization & seal.")
    ap.add_argument("--mode", choices=("run", "seal"), default="run")
    ap.add_argument("--com", default="COM18")
    ap.add_argument("--baud", type=int, default=921600)
    ap.add_argument("--t2-ip", default=os.environ.get("CCR_T2_ETH_LINKLOCAL_IP", "<RPI_ETH_LINKLOCAL_IP>"))
    ap.add_argument("--ssh-host", default=os.environ.get("CCR_T2_ETH_LINKLOCAL_IP", "<RPI_ETH_LINKLOCAL_IP>"))
    ap.add_argument("--ssh-user", default=os.environ.get("CCR_T2_USER", "<T2_USER>"))
    ap.add_argument("--ssh-pass", default=os.environ.get("CCR_T2_PASS", ""))
    ap.add_argument("--port-f32", type=int, default=55400)
    ap.add_argument("--port-f64", type=int, default=55401)
    args = ap.parse_args(argv)

    if args.mode == "seal":
        out_p = _seal_manifest()
        print(f"SEALED: {out_p} (sha256={_sha256_file(out_p)})")
        return 0

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0_all = time.perf_counter()
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    exp_f32_wgt = expected_f32_weights_sha256(NPZ_PATH)
    exp_f64_wgt = expected_f64_weights_sha256(NPZ_PATH)
    cases = _build_probe_cases()

    t1_summary = _run_t1_suite(
        cases=cases,
        sc_cfg=sc_cfg,
        com_port=args.com,
        baudrate=args.baud,
        exp_f32_wgt=exp_f32_wgt,
    )

    client = _SshSession(args.ssh_host, args.ssh_user, args.ssh_pass)
    client.connect()
    try:
        preflight = _ensure_t2_ready(
            client,
            ssh_pass=args.ssh_pass,
            t2_ip=args.t2_ip,
            port_f32=args.port_f32,
            port_f64=args.port_f64,
        )
        t2_cyclictest = _run_t2_loaded_cyclictest(client, ssh_pass=args.ssh_pass)
        t2_f32 = _run_t2_loaded_probe(
            client=client,
            ssh_pass=args.ssh_pass,
            cases=cases,
            sc_cfg=sc_cfg,
            t2_ip=args.t2_ip,
            port=args.port_f32,
            precision_tag="f32",
            expected_bin_sha=preflight["binary_sha256"]["ccr_t2_f32"],
            expected_wgt_sha=exp_f32_wgt,
        )
        t2_f64 = _run_t2_loaded_probe(
            client=client,
            ssh_pass=args.ssh_pass,
            cases=cases,
            sc_cfg=sc_cfg,
            t2_ip=args.t2_ip,
            port=args.port_f64,
            precision_tag="f64",
            expected_bin_sha=preflight["binary_sha256"]["ccr_t2_f64"],
            expected_wgt_sha=exp_f64_wgt,
        )
        _, pgrep_stress, _ = _ssh_exec(client, "pgrep -af stress-ng || true")
    finally:
        client.close()

    overall_pass = bool(
        t1_summary["pass_p_h2"]
        and t1_summary["pass_p_h3"]
        and t1_summary["all_cmds_finite"]
        and t2_cyclictest["pass_1m_40ms"]
        and t2_f32["pass_p_h2"]
        and t2_f32["pass_p_h3"]
        and t2_f32["all_cmds_finite"]
        and t2_f64["pass_p_h2"]
        and t2_f64["pass_p_h3"]
        and t2_f64["all_cmds_finite"]
    )
    summary = {
        "experiment_id": "E-47",
        "phase": "V4-P4",
        "seed_range": "70220..70237",
        "wall_time_s": round(time.perf_counter() - t0_all, 2),
        "t1": t1_summary,
        "t2_preflight": preflight,
        "t2_loaded_cyclictest_1m": t2_cyclictest,
        "t2_rt_f32_loaded": t2_f32,
        "t2_rt_f64_loaded": t2_f64,
        "t2_residual_stress_ng": pgrep_stress.strip(),
        "overall_pass": overall_pass,
    }
    (OUT_DIR / "e47_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    md = [
        "# E-47 Summary — `V4-P4` Dual-Target Timing, Memory & Loaded Worst-Case Probes",
        "",
        f"- **Overall PASS:** `{overall_pass}` (`wall_time_s = {summary['wall_time_s']} s`)",
        (
            f"- **T1 (`NUCLEO-H563ZI` `DWT->CYCCNT` — measured target cycle maxima, not formal WCET):** "
            f"med `{t1_summary['pooled_total_cycles']['median']}` cyc (`{t1_summary['pooled_total_cycles']['median_us']} us`), "
            f"max **`{t1_summary['pooled_total_cycles']['max']}` cyc (`{t1_summary['pooled_total_cycles']['max_us']} us` = "
            f"`{t1_summary['pooled_total_cycles']['pct_of_200ms_step']}%`, `{t1_summary['pooled_total_cycles']['margin_factor_vs_200ms']}x`)**; "
            f"Stack HWM `{t1_summary['stack_hwm_bytes']}/{t1_summary['stack_reserved_bytes']} B` (`{t1_summary['stack_hwm_pct']}%`); "
            f"IWDG resets=`{not t1_summary['zero_iwdg_resets']}`; NaN finite=`{t1_summary['nan_probe_finite']}`"
        ),
        (
            f"- **T2-RT `cyclictest` (`1,000,000` × `200 us` under `stress-ng` CPUs `0-2`):** "
            f"`Min {t2_cyclictest['min_us']} / Avg {t2_cyclictest['avg_us']} / Max {t2_cyclictest['max_us']} us`, "
            f"misses>40ms=`{t2_cyclictest['misses_gt_40ms']}`, throttled=`{t2_cyclictest.get('throttled_post', 'ok')}`"
        ),
        (
            f"- **T2-RT `ccr_t2_f32` loaded (`14,400` steps — soft real-time `CLOCK_MONOTONIC`):** "
            f"med `{t2_f32['pooled_total_us']['median_us']} us`, max **`{t2_f32['pooled_total_us']['max_us']} us`**, "
            f"rx->tx max `{t2_f32['max_rx_to_tx_us']} us`, page faults `{t2_f32['max_minflt']}/{t2_f32['max_majflt']}`, "
            f"`throttled={t2_f32['throttled_post']}` (`max {t2_f32['max_soc_temp_during_run_c']} C`), NaN=`{t2_f32['nan_probe_finite']}`"
        ),
        (
            f"- **T2-RT `ccr_t2_f64` loaded (`14,400` steps — soft real-time `CLOCK_MONOTONIC`):** "
            f"med `{t2_f64['pooled_total_us']['median_us']} us`, max **`{t2_f64['pooled_total_us']['max_us']} us`**, "
            f"rx->tx max `{t2_f64['max_rx_to_tx_us']} us`, page faults `{t2_f64['max_minflt']}/{t2_f64['max_majflt']}`, "
            f"`throttled={t2_f64['throttled_post']}` (`max {t2_f64['max_soc_temp_during_run_c']} C`), NaN=`{t2_f64['nan_probe_finite']}`"
        ),
    ]
    (OUT_DIR / "e47_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0 if overall_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
