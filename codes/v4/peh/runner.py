"""Mode L (lockstep) & Mode RT (wall-clock real-time) closed-loop PEH runner."""

from __future__ import annotations

import statistics
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np

V4_ROOT = Path(__file__).resolve().parents[1]
V3_SRC = V4_ROOT.parent / "v3" / "src"
if str(V3_SRC) not in sys.path:
    sys.path.insert(0, str(V3_SRC))

from adcs.control.reference import (
    NadirReferenceGenerator,
    compute_attitude_error,
)
from adcs.deploy import CCRController
from adcs.deploy.types import DeployMeasurements
from adcs.evaluation.metrics import SuccessCriteria
from adcs.faults import FaultInjector
from adcs.faults.space import ScenarioSpec
from adcs.sensors import SensorSuite
from adcs.simulation.fast import FastSimulatorBackend
from adcs.utils import SeedManager, SpacecraftConfig
from adcs.utils.quaternion import quat_from_axis_angle, quat_multiply
from adcs.utils.seeding import EpisodeSeedBundle

from .icd_v4 import (
    FLAG_STEP_RESP_PAIR,
    FLAG_ZERO_RES,
    MSG_CFG_RESET,
    MSG_SENSOR,
    PREC_FLOAT64,
    RUN_MODE_L,
    RUN_MODE_RT,
    TGT_T1_STM32H5,
    VALID_GYRO,
    VALID_MAG,
    VALID_REF,
    VALID_RW0,
    VALID_RW1,
    VALID_RW2,
    VALID_ST,
    expected_f32_weights_sha256,
    expected_f64_weights_sha256,
    pack_config_reset,
    pack_sensor_frame,
    parse_actuator_and_telemetry,
    verify_hello,
)
from .transport import (
    ImpairedTransport,
    PILTransport,
    TransportTimeoutError,
)


@dataclass
class PILEpisodeResult:
    arm: str
    seed: int
    run_mode: str
    backend: str
    rms_deg: float
    peak_deg: float
    loc: bool
    m3_step: int
    mean_rtt_us: float
    p99_rtt_us: float
    max_rtt_us: float
    mean_target_step_us: float
    max_target_step_us: float
    max_peh_jitter_ms: float
    peh_jitter_flagged: bool
    dropped_packets: int
    corrupted_packets: int
    watchdog_trips: int
    clock_offset_us: float
    hello_weights_sha256: str
    hello_binary_sha256: str


def evaluate_sil_trajectory(
    times: np.ndarray,
    att_err_deg: np.ndarray,
    rate_err_rad_s: np.ndarray,
    *,
    dt: float,
    fault_onset: float,
) -> tuple[float, float, bool]:
    """Compute steady-state RMS, peak error, and binary LoC matching v3 sil/runner.py."""
    crit = SuccessCriteria()
    n_steps = len(times)
    eval_start = max(crit.eval_window_start_s, fault_onset + 20.0)
    mask = times >= eval_start
    if not np.any(mask):
        mask = np.ones(n_steps, dtype=bool)
    rms_deg = float(np.sqrt(np.mean(att_err_deg[mask] ** 2)))
    peak_deg = float(np.max(att_err_deg))

    sustain_steps = max(1, round(crit.sustained_duration_s / dt))
    in_env = (att_err_deg <= crit.theta_success_deg) & (
        rate_err_rad_s <= crit.omega_success_rad_s
    )
    start_idx = int(np.searchsorted(times, fault_onset))
    recovered = False
    rec_time = float("nan")
    for idx in range(start_idx, max(start_idx, n_steps - sustain_steps + 1)):
        if bool(np.all(in_env[idx : idx + sustain_steps])):
            rec_time = float(times[idx] - fault_onset)
            recovered = True
            break
    loc = bool(
        not recovered or rec_time > crit.recovery_deadline_s or rms_deg > crit.loc_steady_rms_deg
    )
    if not loc:
        t_rec_end = fault_onset + rec_time + crit.sustained_duration_s
        pm = times >= t_rec_end
        if np.any(pm) and float(np.max(att_err_deg[pm])) > crit.loc_peak_post_recovery_deg:
            loc = True
    return rms_deg, peak_deg, loc


def run_inproc_float32_baseline(
    *,
    sc_cfg: SpacecraftConfig,
    spec: ScenarioSpec,
    seed: int,
    npz_path: Path,
    zero_residual: bool,
    precision: Literal["float32", "float64"] = "float32",
    backend: Literal["fast", "basilisk"] = "fast",
) -> tuple[float, float, bool]:
    """Run identical scenario locally via pure-NumPy CCRController(float32 or float64)."""
    if backend == "fast":
        sim: Any = FastSimulatorBackend(sc_cfg)
    elif backend == "basilisk":
        from adcs.simulation.basilisk import BasiliskBackend

        sim = BasiliskBackend(sc_cfg)
    else:
        raise ValueError(f"Unsupported backend {backend!r}")
    refgen = NadirReferenceGenerator()
    sen = SensorSuite(None, n_rw=sc_cfg.reaction_wheels.count)
    inj = FaultInjector(sc_cfg, spec.events)
    ctrl = CCRController(npz_path, precision=precision, zero_residual=zero_residual)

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
        tr = sim.step(cmd.rw_torque_cmd_nm, cmd.mtq_dipole_cmd_am2, dt).truth
    fault_onset = float(min((ev.start_s for ev in spec.events), default=0.0))
    return evaluate_sil_trajectory(times, att, rate, dt=dt, fault_onset=fault_onset)


def estimate_clock_offset(transport: PILTransport, seq_start: int = 10, n_pings: int = 5) -> float:
    """NTP-style 4-timestamp ping-pong offset estimate (target_us - host_us)."""
    offsets: list[float] = []
    for i in range(n_pings):
        t1, t2, t3, t4, _ = transport.ping_heartbeat(seq_start + i)
        offset = 0.5 * ((t2 - t1) + (t3 - t4))
        offsets.append(offset)
    return float(statistics.median(offsets))


def _sleep_until_perf(target_perf: float) -> None:
    """Hybrid sleep + busy-wait tail for sub-millisecond Windows 5 Hz pacing."""
    rem = target_perf - time.perf_counter()
    if rem > 0.0025:
        time.sleep(rem - 0.002)
    while time.perf_counter() < target_perf:
        pass


def run_pil_episode(
    *,
    sc_cfg: SpacecraftConfig,
    spec: ScenarioSpec,
    seed: int,
    transport: PILTransport,
    npz_path: Path,
    zero_residual: bool = False,
    run_mode: Literal["L", "RT"] = "L",
    backend: Literal["fast", "basilisk"] = "fast",
    expected_target_id: int | None = None,
    expected_precision: int | None = None,
    expected_binary_sha: str | None = None,
    nan_inject_steps: set[int] | None = None,
    mid_episode_restart_step: int | None = None,
    restart_callback: Callable[[], None] | None = None,
    peh_jitter_warn_ms: float = 5.0,
) -> PILEpisodeResult:
    """Execute one closed-loop PIL/SIL episode over ICD_V4 in Mode L or Mode RT."""
    exp_wgt_sha = (
        expected_f64_weights_sha256(npz_path)
        if expected_precision == PREC_FLOAT64
        else expected_f32_weights_sha256(npz_path)
    )
    hello = transport.send_hello(seq=1)
    verify_hello(
        hello,
        expected_weights_sha=exp_wgt_sha,
        expected_target_id=expected_target_id,
        expected_precision=expected_precision,
        expected_binary_sha=expected_binary_sha,
    )

    clock_offset_us = estimate_clock_offset(transport, seq_start=10, n_pings=5)

    if backend == "fast":
        sim: Any = FastSimulatorBackend(sc_cfg)
    elif backend == "basilisk":
        from adcs.simulation.basilisk import BasiliskBackend

        sim = BasiliskBackend(sc_cfg)
    else:
        raise ValueError(f"Unsupported backend {backend!r}")
    refgen = NadirReferenceGenerator()
    sen = SensorSuite(None, n_rw=sc_cfg.reaction_wheels.count)
    inj = FaultInjector(sc_cfg, spec.events)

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
    h_init = np.asarray(spec.initial_wheel_momentum_nms, dtype=np.float64)

    tr = sim.reset(
        q_ib_init=q_init,
        omega_body_init=w_init,
        wheel_momentum_init=h_init,
        true_anomaly_deg_init=nu0,
    )
    refgen.reset()
    sen.reset(seed=seeds.sensor_noise_seed, q_ib_init=q_init)

    dt = float(sc_cfg.simulation.control_period_s)
    sub = float(sc_cfg.simulation.integration_step_s)
    dt_us = round(dt * 1e6)
    mode_code = RUN_MODE_RT if run_mode == "RT" else RUN_MODE_L
    cfg_pl = pack_config_reset(
        seed,
        zero_residual=zero_residual,
        run_mode=mode_code,
        step_dt_us=dt_us,
        t0_us=0,
        q_init=q_init,
        omega_init=w_init,
    )
    transport.exchange(
        MSG_CFG_RESET,
        seq=20,
        payload=cfg_pl,
        flags=(FLAG_ZERO_RES if zero_residual else 0),
    )

    n_steps = round(spec.duration_s / dt)
    att_err_deg = np.zeros(n_steps, dtype=np.float64)
    rate_err_rad_s = np.zeros(n_steps, dtype=np.float64)
    times = np.zeros(n_steps, dtype=np.float64)

    rtts_us: list[float] = []
    target_step_us: list[float] = []
    jitter_ms_list: list[float] = []
    m3_step = -1
    watchdog_trips = 0
    consec_misses = 0
    held_rw = np.zeros(3, dtype=np.float64)
    held_mtq = np.zeros(3, dtype=np.float64)

    base_flags = (FLAG_ZERO_RES if zero_residual else 0) | FLAG_STEP_RESP_PAIR
    seq_base = 100
    t_rt_origin = time.perf_counter()

    for k in range(n_steps):
        if mid_episode_restart_step is not None and k == mid_episode_restart_step:
            if restart_callback is not None:
                restart_callback()
            transport.close()
            transport.connect()
            hello_re = transport.send_hello(seq=seq_base + k - 2)
            verify_hello(
                hello_re,
                expected_weights_sha=exp_wgt_sha,
                expected_target_id=expected_target_id,
                expected_precision=expected_precision,
                expected_binary_sha=expected_binary_sha,
            )
            transport.exchange(
                MSG_CFG_RESET,
                seq=seq_base + k - 1,
                payload=pack_config_reset(
                    seed,
                    zero_residual=zero_residual,
                    run_mode=mode_code,
                    step_dt_us=dt_us,
                    t0_us=round(tr.time_s * 1e6),
                    q_init=tr.q_ib,
                    omega_init=tr.omega_body_rad_s,
                ),
                flags=(FLAG_ZERO_RES if zero_residual else 0),
            )

        if run_mode == "RT":
            scheduled_perf = t_rt_origin + k * dt
            _sleep_until_perf(scheduled_perf)
            jitter_ms_list.append(abs(time.perf_counter() - scheduled_perf) * 1e3)

        t_k = float(tr.time_s)
        af, sf = inj.evaluate(t_k)
        sim.set_fault_state(af)
        meas = sen.measure(tr, dt_s=dt, faults=sf)
        rf = refgen.compute(t_k, tr.position_eci_m, tr.velocity_eci_m_s)
        a_err = compute_attitude_error(tr.q_ib, tr.omega_body_rad_s, rf)
        times[k] = t_k
        att_err_deg[k] = float(np.rad2deg(a_err.geodesic_angle_rad))
        rate_err_rad_s[k] = float(np.linalg.norm(a_err.omega_err_body_rad_s))

        valid_flags = VALID_REF
        if meas.gyro_valid:
            valid_flags |= VALID_GYRO
        if meas.star_tracker_valid:
            valid_flags |= VALID_ST
        if meas.mag_valid:
            valid_flags |= VALID_MAG
        if bool(meas.rw_speed_valid[0]):
            valid_flags |= VALID_RW0
        if bool(meas.rw_speed_valid[1]):
            valid_flags |= VALID_RW1
        if bool(meas.rw_speed_valid[2]):
            valid_flags |= VALID_RW2

        q_st_send = meas.star_tracker_q_ib.copy()
        w_g_send = meas.gyro_rad_s.copy()
        if nan_inject_steps and k in nan_inject_steps:
            q_st_send[0] = np.nan
            w_g_send[0] = np.nan

        pl = pack_sensor_frame(
            host_tx_us=int(time.perf_counter() * 1e6),
            sim_time_us=round(t_k * 1e6),
            dt_us=dt_us,
            st_age_ms=round(meas.star_tracker_age_s * 1e3),
            valid_flags=valid_flags,
            q_st_meas=q_st_send,
            omega_gyro_meas=w_g_send,
            mag_body_meas=meas.mag_body_t,
            rw_speed_meas=meas.rw_speed_rad_s,
            q_ref=rf.q_ir,
            omega_ref=rf.omega_ref_inertial_in_ref_rad_s,
        )

        new_rw = held_rw
        new_mtq = held_mtq
        d_s = 0.0
        try:
            fr, rtt_us = transport.exchange(MSG_SENSOR, seq=seq_base + k, payload=pl, flags=base_flags)
            rtts_us.append(rtt_us)
            act, _tel = parse_actuator_and_telemetry(fr.payload)
            if hello.target_id == TGT_T1_STM32H5 and hello.clock_hz > 0:
                target_step_us.append(float(act.step_cycles_or_ns) * (1e6 / float(hello.clock_hz)))
            else:
                target_step_us.append(float(act.step_cycles_or_ns) * 1e-3)
            if m3_step < 0 and act.sup_mode == 3:
                m3_step = k
            new_rw = np.asarray(act.rw_torque_cmd, dtype=np.float64)
            new_mtq = np.asarray(act.mtq_dipole_cmd, dtype=np.float64)
            consec_misses = 0
            if run_mode == "RT":
                d_s = min(dt, max(0.0, rtt_us * 1e-6))
        except TransportTimeoutError:
            consec_misses += 1
            if consec_misses > 2:
                watchdog_trips += 1
                new_rw = np.zeros(3, dtype=np.float64)
                new_mtq = np.zeros(3, dtype=np.float64)
            held_rw, held_mtq = new_rw, new_mtq

        if d_s > 1e-6:
            dt1 = min(dt, round(d_s / sub) * sub)
            if dt1 >= 1e-6:
                tr = sim.step(held_rw, held_mtq, dt1).truth
            rem_dt = dt - dt1
            if rem_dt >= 1e-6:
                tr = sim.step(new_rw, new_mtq, rem_dt).truth
            held_rw, held_mtq = new_rw, new_mtq
        else:
            held_rw, held_mtq = new_rw, new_mtq
            tr = sim.step(held_rw, held_mtq, dt).truth

    fault_onset = float(min((ev.start_s for ev in spec.events), default=0.0))
    rms_deg, peak_deg, loc = evaluate_sil_trajectory(
        times, att_err_deg, rate_err_rad_s, dt=dt, fault_onset=fault_onset
    )
    rtts_arr = np.asarray(rtts_us, dtype=np.float64) if rtts_us else np.zeros(1)
    tstep_arr = np.asarray(target_step_us, dtype=np.float64) if target_step_us else np.zeros(1)
    max_j = max(jitter_ms_list) if jitter_ms_list else 0.0

    dropped = transport.dropped_count if isinstance(transport, ImpairedTransport) else 0
    corrupted = transport.corrupted_count if isinstance(transport, ImpairedTransport) else 0

    return PILEpisodeResult(
        arm="A7Z_zero_residual" if zero_residual else "A10_ccr_v3",
        seed=seed,
        run_mode=run_mode,
        backend=backend,
        rms_deg=rms_deg,
        peak_deg=peak_deg,
        loc=loc,
        m3_step=m3_step,
        mean_rtt_us=float(np.mean(rtts_arr)),
        p99_rtt_us=float(np.percentile(rtts_arr, 99)),
        max_rtt_us=float(np.max(rtts_arr)),
        mean_target_step_us=float(np.mean(tstep_arr)),
        max_target_step_us=float(np.max(tstep_arr)),
        max_peh_jitter_ms=max_j,
        peh_jitter_flagged=bool(max_j > peh_jitter_warn_ms),
        dropped_packets=dropped,
        corrupted_packets=corrupted,
        watchdog_trips=watchdog_trips,
        clock_offset_us=clock_offset_us,
        hello_weights_sha256=hello.weights_sha256,
        hello_binary_sha256=hello.binary_sha256,
    )
