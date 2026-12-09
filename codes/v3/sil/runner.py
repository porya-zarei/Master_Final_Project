"""Closed-loop UDP SIL lockstep runner supporting FastSimulatorBackend and BasiliskBackend."""

from __future__ import annotations

import os
import socket
import subprocess
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np

from adcs.control.reference import NadirReferenceGenerator, compute_attitude_error
from adcs.deploy.types import DeployMeasurements
from adcs.evaluation.metrics import SuccessCriteria
from adcs.faults import FaultInjector
from adcs.faults.space import ScenarioSpec
from adcs.sensors import SensorSuite
from adcs.simulation.basilisk import BasiliskBackend
from adcs.simulation.fast import FastSimulatorBackend
from adcs.utils import SeedManager, SpacecraftConfig
from adcs.utils.quaternion import quat_from_axis_angle, quat_multiply
from adcs.utils.seeding import EpisodeSeedBundle
from sil.link_impairments import LinkImpairmentConfig, LinkWatchdogTracker
from sil.protocol import (
    MSG_RESET_REQ,
    MSG_STEP_REQ,
    MSG_STEP_RESP,
    WIRE_FLAG_INT8_ACTOR,
    WIRE_FLAG_ZERO_RESIDUAL,
    pack_frame,
    pack_meas_payload,
    pack_reset_payload,
    unpack_cmd_payload,
    unpack_frame,
)


@dataclass
class SILEpisodeResult:
    arm: str
    backend: str
    seed: int
    rms_deg: float
    peak_deg: float
    loc: bool
    m3_step: int
    mean_rtt_us: float
    p99_rtt_us: float
    dropped_packets: int
    corrupted_packets: int
    watchdog_trips: int


class UDPControllerClient:
    """Synchronous UDP lockstep client talking ICD_V3 framing to external controller."""

    def __init__(
        self, host: str = "127.0.0.1", port: int = 19001, *, timeout_s: float = 2.0
    ) -> None:
        self.addr = (host, int(port))
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.settimeout(timeout_s)
        self._seq = 1

    def close(self) -> None:
        self.sock.close()

    def _rpc(self, msg_type: int, payload: bytes, flags: int) -> tuple[bytes, float]:
        seq = self._seq
        self._seq += 1
        pkt = pack_frame(msg_type, seq, payload, flags=flags)
        t0 = time.perf_counter()
        self.sock.sendto(pkt, self.addr)
        while True:
            rx, _ = self.sock.recvfrom(4096)
            fr = unpack_frame(rx)
            if fr.seq_num == seq:
                dt_us = (time.perf_counter() - t0) * 1e6
                return fr.payload, dt_us

    def reset_remote(
        self,
        q_init: np.ndarray,
        omega_init: np.ndarray,
        time_s: float,
        *,
        zero_residual: bool,
        int8_actor: bool = False,
    ) -> None:
        flags = (WIRE_FLAG_ZERO_RESIDUAL if zero_residual else 0) | (
            WIRE_FLAG_INT8_ACTOR if int8_actor else 0
        )
        pl = pack_reset_payload(q_init, omega_init, time_s=time_s)
        rx_pl, _ = self._rpc(MSG_RESET_REQ, pl, flags)
        del rx_pl

    def step_remote(
        self,
        meas: DeployMeasurements,
        dt_s: float,
        *,
        zero_residual: bool,
        int8_actor: bool = False,
    ) -> tuple[dict[str, Any], float]:
        flags = (WIRE_FLAG_ZERO_RESIDUAL if zero_residual else 0) | (
            WIRE_FLAG_INT8_ACTOR if int8_actor else 0
        )
        pl = pack_meas_payload(meas, dt_s)
        seq = self._seq
        self._seq += 1
        pkt = pack_frame(MSG_STEP_REQ, seq, pl, flags=flags)
        t0 = time.perf_counter()
        self.sock.sendto(pkt, self.addr)
        while True:
            rx, _ = self.sock.recvfrom(4096)
            fr = unpack_frame(rx)
            if fr.seq_num == seq and fr.msg_type == MSG_STEP_RESP:
                dt_us = (time.perf_counter() - t0) * 1e6
                return unpack_cmd_payload(fr.payload), dt_us


class ExternalControllerServerProcess:
    """Context manager launching an external UDP controller process (C99 or Python deploy)."""

    def __init__(
        self, cmd: list[str], *, cwd: Path | None = None, startup_timeout_s: float = 8.0
    ) -> None:
        self.cmd = cmd
        self.cwd = cwd
        self.startup_timeout_s = startup_timeout_s
        self.proc: subprocess.Popen[str] | None = None
        self.port: int = 0

    def __enter__(self) -> ExternalControllerServerProcess:
        env = os.environ.copy()
        env.setdefault("OPENBLAS_NUM_THREADS", "1")
        env.setdefault("OMP_NUM_THREADS", "1")
        env.setdefault("MKL_NUM_THREADS", "1")
        self.proc = subprocess.Popen(
            self.cmd,
            cwd=str(self.cwd) if self.cwd else None,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        assert self.proc.stdout is not None
        t_dead = time.monotonic() + self.startup_timeout_s
        while time.monotonic() < t_dead:
            line = self.proc.stdout.readline()
            if not line:
                if self.proc.poll() is not None:
                    err = self.proc.stderr.read() if self.proc.stderr else ""
                    raise RuntimeError(f"SIL server exited early ({self.proc.returncode}): {err}")
                continue
            if "port=" in line:
                self.port = int(line.strip().split("port=")[-1])
                return self
        raise TimeoutError(f"Timed out waiting for SIL server banner: {self.cmd}")

    def __exit__(self, *args: object) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def run_sil_episode(
    *,
    sc_cfg: SpacecraftConfig,
    spec: ScenarioSpec,
    seed: int,
    client: UDPControllerClient,
    link_cfg: LinkImpairmentConfig,
    backend: Literal["fast", "basilisk"] = "fast",
    zero_residual: bool = False,
) -> SILEpisodeResult:
    """Execute one closed-loop episode over UDP with configurable link impairments."""
    if backend == "fast":
        sim: Any = FastSimulatorBackend(sc_cfg)
    elif backend == "basilisk":
        sim = BasiliskBackend(sc_cfg)
    else:
        raise ValueError(f"Unsupported backend {backend!r}")

    refgen = NadirReferenceGenerator()
    sen = SensorSuite(None, n_rw=sc_cfg.reaction_wheels.count)
    inj = FaultInjector(sc_cfg, spec.events)
    watchdog = LinkWatchdogTracker(link_cfg, seed=seed * 101 + 7)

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
    client.reset_remote(q_init, w_init, 0.0, zero_residual=zero_residual)
    watchdog.reset()

    dt = sc_cfg.simulation.control_period_s
    sub = link_cfg.substep_s
    n_steps = int(round(spec.duration_s / dt))
    times = np.zeros(n_steps, dtype=np.float64)
    att_err_deg = np.zeros(n_steps, dtype=np.float64)
    rate_err_rad_s = np.zeros(n_steps, dtype=np.float64)
    rtts_us: list[float] = []
    m3_step = -1

    held_rw = np.zeros(3, dtype=np.float64)
    held_mtq = np.zeros(3, dtype=np.float64)
    arrival_q: deque[tuple[float, np.ndarray, np.ndarray]] = deque()
    fault_onset = float(min((ev.start_s for ev in spec.events), default=0.0))

    for k in range(n_steps):
        t_k = tr.time_s
        af, sf = inj.evaluate(t_k)
        sim.set_fault_state(af)
        meas = sen.measure(tr, dt_s=dt, faults=sf)
        rf = refgen.compute(t_k, tr.position_eci_m, tr.velocity_eci_m_s)
        a_err = compute_attitude_error(tr.q_ib, tr.omega_body_rad_s, rf)
        times[k] = t_k
        att_err_deg[k] = float(np.rad2deg(a_err.geodesic_angle_rad))
        rate_err_rad_s[k] = float(np.linalg.norm(a_err.omega_err_body_rad_s))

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
        cmd_dict, rtt_us = client.step_remote(dm, dt, zero_residual=zero_residual)
        rtts_us.append(rtt_us)
        if m3_step < 0 and int(cmd_dict["mode_code"]) == 3:
            m3_step = k

        dropped = watchdog.should_drop()
        corrupted = (not dropped) and watchdog.should_corrupt()
        if dropped or corrupted:
            fb_rw, fb_mtq = watchdog.on_missed_or_corrupt(corrupted=corrupted)
            arrival_q.append((t_k + 1e-6, fb_rw, fb_mtq))
        else:
            ok_rw, ok_mtq = watchdog.on_valid_response(
                cmd_dict["rw_torque_cmd_nm"], cmd_dict["mtq_dipole_cmd_am2"]
            )
            d_s = watchdog.sample_delay_s()
            arrival_q.append((t_k + d_s, ok_rw, ok_mtq))

        # Advance plant over [t_k, t_k + dt] honoring sub-stepped command arrival times
        t_end = t_k + dt
        t_cur = t_k
        while arrival_q and arrival_q[0][0] <= t_k + 1e-9:
            _, held_rw, held_mtq = arrival_q.popleft()

        while arrival_q and arrival_q[0][0] < t_end - 1e-9:
            t_arr, new_rw, new_mtq = arrival_q.popleft()
            dt1 = round((t_arr - t_cur) / sub) * sub
            if dt1 >= 1e-6:
                tr = sim.step(held_rw, held_mtq, dt1).truth
                t_cur += dt1
            held_rw, held_mtq = new_rw, new_mtq

        rem_dt = t_end - t_cur
        if rem_dt > 1e-6:
            tr = sim.step(held_rw, held_mtq, rem_dt).truth

    crit = SuccessCriteria()
    eval_start = max(crit.eval_window_start_s, fault_onset + 20.0)
    mask = times >= eval_start
    if not np.any(mask):
        mask = np.ones(n_steps, dtype=bool)
    rms_deg = float(np.sqrt(np.mean(att_err_deg[mask] ** 2)))
    peak_deg = float(np.max(att_err_deg))

    sustain_steps = max(1, int(round(crit.sustained_duration_s / dt)))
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

    st = watchdog.stats
    return SILEpisodeResult(
        arm="A7Z_zero_residual" if zero_residual else "A10_ccr_v3",
        backend=backend,
        seed=seed,
        rms_deg=rms_deg,
        peak_deg=peak_deg,
        loc=loc,
        m3_step=m3_step,
        mean_rtt_us=float(np.mean(rtts_us)),
        p99_rtt_us=float(np.percentile(rtts_us, 99)),
        dropped_packets=st["total_dropped"],
        corrupted_packets=st["total_corrupted"],
        watchdog_trips=st["watchdog_trips"],
    )
