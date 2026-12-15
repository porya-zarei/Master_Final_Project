"""Execute E-49 (V4-P6): Confirmatory PIL-3 Mode RT 5 Hz Equivalence, P-H5 Faults & H8 Delay Boundary."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
import time
from collections import deque
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal

import numpy as np
import paramiko
from scipy.stats import beta as beta_dist

V4_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = V4_ROOT.parents[1]
V3_ROOT = V4_ROOT.parent / "v3"
V3_SRC = V3_ROOT / "src"
for p in (str(REPO_ROOT), str(V3_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from adcs.control.reference import NadirReferenceGenerator, compute_attitude_error
from adcs.faults import FaultInjector, ScenarioSpec, decode_unit_vector
from adcs.faults.space import UNIT_DIM
from adcs.sensors import SensorSuite
from adcs.simulation.fast import FastSimulatorBackend
from adcs.utils import SeedManager, SpacecraftConfig, load_spacecraft_config
from adcs.utils.quaternion import quat_from_axis_angle, quat_multiply
from adcs.utils.seeding import EpisodeSeedBundle

from codes.v4.peh import (
    ImpairedTransport,
    PILTransport,
    SerialCobsTransport,
    UdpTransport,
    evaluate_sil_trajectory,
    expected_f32_weights_sha256,
    run_pil_episode,
    verify_hello,
)
from codes.v4.peh.icd_v4 import (
    FLAG_STEP_RESP_PAIR,
    FLAG_ZERO_RES,
    MSG_CFG_RESET,
    MSG_SENSOR,
    PREC_FLOAT32,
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
SEALED_MANIFEST_PATH = V4_ROOT / "P4_SEALED_MANIFEST.json"
OUT_DIR = V4_ROOT / "experiments" / "E049_pil3_mode_rt_faults"
STM32_CLI = r"D:\Apps\STMicroelectronics\STM32Cube\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe"

Stratum5 = Literal["nominal", "bias_stiction", "partial_eff", "combined", "mismatch"]
STRATA_5: tuple[Stratum5, ...] = (
    "nominal",
    "bias_stiction",
    "partial_eff",
    "combined",
    "mismatch",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify_sealed_manifest() -> dict[str, Any]:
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


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as fp:
        w = csv.DictWriter(fp, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def _clopper_pearson_ub95(k: int, n: int) -> float:
    if n <= 0 or k >= n:
        return 1.0
    if k == 0:
        return float(1.0 - (0.05 ** (1.0 / float(n))))
    return float(beta_dist.ppf(0.95, float(k + 1), float(n - k)))


def _make_p6_spec(seed: int, stratum: Stratum5, *, duration_s: float = 160.0) -> ScenarioSpec:
    u = SeedManager(seed).spawn_rng("v4_p6_spec").uniform(0.0, 1.0, size=UNIT_DIM)
    return decode_unit_vector(
        u, region="val", stratum=stratum, sample_seed=seed, duration_s=duration_s
    ).to_scenario_spec()


class _SshSession:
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
        self, cmd: str, *, sudo_pw: str | None = None, timeout: float = 45.0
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
                return (
                    rc,
                    stdout.read().decode("utf-8", errors="replace"),
                    stderr.read().decode("utf-8", errors="replace"),
                )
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


def _query_t2_status(ssh: _SshSession) -> dict[str, Any]:
    _, out, _ = ssh.exec_cmd(
        "echo THROTTLED=$(vcgencmd get_throttled); "
        "echo TEMP=$(vcgencmd measure_temp); "
        "echo UNAME=$(uname -r); "
        "ps -eo pid,comm,min_flt,maj_flt | grep ccr_t2_ || true"
    )
    res: dict[str, Any] = {"procs": {}, "raw": out.strip()}
    for line in out.splitlines():
        if line.startswith("THROTTLED="):
            res["throttled"] = line.split("=", 1)[1].strip()
        elif line.startswith("TEMP="):
            res["temp"] = line.split("=", 1)[1].strip()
        elif line.startswith("UNAME="):
            res["uname"] = line.split("=", 1)[1].strip()
        elif "ccr_t2_" in line:
            parts = line.split()
            if len(parts) >= 4:
                res["procs"][parts[1]] = {
                    "pid": int(parts[0]),
                    "min_flt": int(parts[2]),
                    "maj_flt": int(parts[3]),
                }
    return res


def _swd_reset_t1() -> None:
    """Trigger physical hardware reset on NUCLEO-H563ZI via STLINK-V3EC SWD."""
    for mode in ("HOTPLUG", "UR"):
        proc = subprocess.run(
            [STM32_CLI, "-c", "port=SWD", f"mode={mode}", "-rst"],
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )
        if proc.returncode == 0:
            time.sleep(1.8)
            return
    raise RuntimeError(f"STM32 SWD reset failed: {proc.stdout}\n{proc.stderr}")


def _restart_t2_f32(ssh: _SshSession, *, ssh_pass: str, port_f32: int) -> None:
    """Kill ccr_t2_f32 mid-episode with SIGKILL and immediately relaunch pinned on CPU 3."""
    t2_dir = os.environ.get("CCR_T2_HOME", "$HOME/ccr_v4_t2") + "/codes/v4/targets/rpi5"
    ssh.exec_cmd("pkill -9 -x ccr_t2_f32 || true", sudo_pw=ssh_pass)
    ssh.exec_cmd(
        f"nohup {t2_dir}/ccr_t2_f32 --port {port_f32} --cpu 3 --prio 80 "
        "> /tmp/ccr_t2_f32.log 2>&1 < /dev/null &",
        sudo_pw=ssh_pass,
    )
    time.sleep(0.7)


def _open_target(
    target: str,
    *,
    com_port: str,
    baud: int,
    t2_ip: str,
    port_f32: int,
    timeout_s: float = 2.0,
) -> PILTransport:
    if target == "t1_f32":
        return SerialCobsTransport(com_port, baudrate=baud, timeout_s=timeout_s)
    return UdpTransport(t2_ip, port_f32, timeout_s=timeout_s)


def _target_expected(target: str, manifest: dict[str, Any]) -> tuple[int, int, str]:
    if target == "t1_f32":
        return TGT_T1_STM32H5, PREC_FLOAT32, str(manifest["target_binaries"]["T1_ccr_v4_t1_bin"])
    return TGT_T2_RPI5, PREC_FLOAT32, str(manifest["target_binaries"]["T2_ccr_t2_f32"])


def _run_delay_episode(
    *,
    sc_cfg: SpacecraftConfig,
    spec: ScenarioSpec,
    seed: int,
    stratum: str,
    target: str,
    tr: PILTransport,
    zero_residual: bool,
    delay_ms: float,
    exp_tgt_id: int,
    exp_bin_sha: str,
    exp_wgt_sha: str,
) -> dict[str, Any]:
    """Run one 800-step closed-loop episode with configurable plant-side transport delay (ms)."""
    hello = tr.send_hello(seq=1)
    verify_hello(
        hello,
        expected_weights_sha=exp_wgt_sha,
        expected_target_id=exp_tgt_id,
        expected_precision=PREC_FLOAT32,
        expected_binary_sha=exp_bin_sha,
    )

    sim = FastSimulatorBackend(sc_cfg)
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
    tr_state = sim.reset(
        q_ib_init=q_init,
        omega_body_init=w_init,
        wheel_momentum_init=np.asarray(spec.initial_wheel_momentum_nms, dtype=np.float64),
        true_anomaly_deg_init=nu0,
    )
    refgen.reset()
    sen.reset(seed=seeds.sensor_noise_seed, q_ib_init=q_init)

    dt = float(sc_cfg.simulation.control_period_s)
    sub = float(sc_cfg.simulation.integration_step_s)
    dt_us = round(dt * 1e6)
    cfg_pl = pack_config_reset(
        seed,
        zero_residual=zero_residual,
        run_mode=RUN_MODE_L,
        step_dt_us=dt_us,
        t0_us=0,
        q_init=q_init,
        omega_init=w_init,
    )
    tr.exchange(
        MSG_CFG_RESET,
        seq=20,
        payload=cfg_pl,
        flags=(FLAG_ZERO_RES if zero_residual else 0),
    )

    n_steps = round(spec.duration_s / dt)
    att = np.zeros(n_steps, dtype=np.float64)
    rate = np.zeros(n_steps, dtype=np.float64)
    times = np.zeros(n_steps, dtype=np.float64)
    m3_step = -1
    held_rw = np.zeros(3, dtype=np.float64)
    held_mtq = np.zeros(3, dtype=np.float64)
    arrival_q: deque[tuple[float, np.ndarray, np.ndarray]] = deque()
    d_s = float(delay_ms) * 1e-3
    base_flags = (FLAG_ZERO_RES if zero_residual else 0) | FLAG_STEP_RESP_PAIR

    for k in range(n_steps):
        t_k = float(tr_state.time_s)
        af, sf = inj.evaluate(t_k)
        sim.set_fault_state(af)
        meas = sen.measure(tr_state, dt_s=dt, faults=sf)
        rf = refgen.compute(t_k, tr_state.position_eci_m, tr_state.velocity_eci_m_s)
        a_err = compute_attitude_error(tr_state.q_ib, tr_state.omega_body_rad_s, rf)
        times[k] = t_k
        att[k] = float(np.rad2deg(a_err.geodesic_angle_rad))
        rate[k] = float(np.linalg.norm(a_err.omega_err_body_rad_s))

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

        pl = pack_sensor_frame(
            host_tx_us=0,
            sim_time_us=round(t_k * 1e6),
            dt_us=dt_us,
            st_age_ms=round(meas.star_tracker_age_s * 1e3),
            valid_flags=vf,
            q_st_meas=meas.star_tracker_q_ib,
            omega_gyro_meas=meas.gyro_rad_s,
            mag_body_meas=meas.mag_body_t,
            rw_speed_meas=meas.rw_speed_rad_s,
            q_ref=rf.q_ir,
            omega_ref=rf.omega_ref_inertial_in_ref_rad_s,
        )
        fr, _ = tr.exchange(MSG_SENSOR, seq=100 + k, payload=pl, flags=base_flags)
        act, _tel = parse_actuator_and_telemetry(fr.payload)
        if m3_step < 0 and act.sup_mode == 3:
            m3_step = k
        arrival_q.append(
            (
                t_k + d_s,
                np.asarray(act.rw_torque_cmd, dtype=np.float64),
                np.asarray(act.mtq_dipole_cmd, dtype=np.float64),
            )
        )

        t_end = t_k + dt
        t_cur = t_k
        while arrival_q and arrival_q[0][0] <= t_k + 1e-9:
            _, held_rw, held_mtq = arrival_q.popleft()
        while arrival_q and arrival_q[0][0] < t_end - 1e-9:
            t_arr, new_rw, new_mtq = arrival_q.popleft()
            dt1 = round((t_arr - t_cur) / sub) * sub
            if dt1 >= 1e-6:
                tr_state = sim.step(held_rw, held_mtq, dt1).truth
                t_cur += dt1
            held_rw, held_mtq = new_rw, new_mtq
        rem_dt = t_end - t_cur
        if rem_dt > 1e-6:
            tr_state = sim.step(held_rw, held_mtq, rem_dt).truth

    fault_onset = float(min((ev.start_s for ev in spec.events), default=0.0))
    rms_deg, peak_deg, loc = evaluate_sil_trajectory(times, att, rate, dt=dt, fault_onset=fault_onset)
    return {
        "target": target,
        "seed": seed,
        "stratum": stratum,
        "arm": "A7Z_zero_residual" if zero_residual else "A10_ccr_v3",
        "delay_ms": round(delay_ms, 1),
        "rms_deg": round(rms_deg, 6),
        "peak_deg": round(peak_deg, 6),
        "loc": loc,
        "m3_step": m3_step,
    }


def _run_part1(
    *,
    sc_cfg: SpacecraftConfig,
    manifest: dict[str, Any],
    ssh: _SshSession,
    args: argparse.Namespace,
) -> None:
    ckpt_dir = OUT_DIR / "_ckpt"
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    exp_wgt_sha = expected_f32_weights_sha256(NPZ_PATH)

    # 1. Mode L baselines (73000..73004 x A10/A7Z) on T1 and T2-RT
    mode_l_rows: list[dict[str, Any]] = []
    for target in ("t2_rt_f32", "t1_f32"):
        tgt_id, prec, exp_bin = _target_expected(target, manifest)
        for i, seed in enumerate(range(73000, 73005)):
            strat = STRATA_5[i]
            spec = _make_p6_spec(seed, strat, duration_s=160.0)
            for zr in (False, True):
                arm = "A7Z_zero_residual" if zr else "A10_ccr_v3"
                cp = ckpt_dir / f"mode_l_{target}_{seed}_{arm}.json"
                if cp.exists():
                    mode_l_rows.append(json.loads(cp.read_text(encoding="utf-8")))
                    continue
                print(f"[E-49 Mode L {target}] seed={seed} ({strat}) {arm}...", flush=True)
                tr = _open_target(
                    target,
                    com_port=args.com,
                    baud=args.baud,
                    t2_ip=args.t2_ip,
                    port_f32=args.port_f32,
                    timeout_s=2.0,
                )
                tr.connect()
                try:
                    res = run_pil_episode(
                        sc_cfg=sc_cfg,
                        spec=spec,
                        seed=seed,
                        transport=tr,
                        npz_path=NPZ_PATH,
                        zero_residual=zr,
                        run_mode="L",
                        expected_target_id=tgt_id,
                        expected_precision=prec,
                        expected_binary_sha=exp_bin,
                    )
                    row = {**asdict(res), "target": target, "stratum": strat}
                    cp.write_text(json.dumps(row), encoding="utf-8")
                    mode_l_rows.append(row)
                finally:
                    tr.close()
    _write_csv(ckpt_dir / "mode_l_baselines.csv", mode_l_rows)

    # 2. P-H5 Fault Injection Suite (5 fault classes x A10/A7Z x T1 & T2-RT = 20 runs)
    fault_scenarios: tuple[tuple[str, int, Stratum5, float, dict[str, Any]], ...] = (
        ("drop_burst_gt_nmiss", 73010, "combined", 160.0, {"drop": {200, 201, 202, 203}}),
        ("crc_corrupt_burst", 73011, "partial_eff", 160.0, {"corrupt": {150, 151, 152, 300, 301}}),
        ("nan_inf_sensor_inject", 73012, "bias_stiction", 160.0, {"nan": {120, 121, 122, 350, 351}}),
        ("mid_episode_target_reset", 73013, "combined", 160.0, {"restart_step": 200}),
        (
            "forced_overrun_rt",
            73016,
            "mismatch",
            40.0,
            {"drop": {80, 81, 82}, "delay_ms": 15.0, "run_mode": "RT"},
        ),
    )
    ph5_rows: list[dict[str, Any]] = []
    for target in ("t2_rt_f32", "t1_f32"):
        tgt_id, prec, exp_bin = _target_expected(target, manifest)
        for fname, seed, strat, dur_s, cfg in fault_scenarios:
            spec = _make_p6_spec(seed, strat, duration_s=dur_s)
            for zr in (False, True):
                arm = "A7Z_zero_residual" if zr else "A10_ccr_v3"
                cp = ckpt_dir / f"ph5_{target}_{fname}_{arm}.json"
                if cp.exists():
                    ph5_rows.append(json.loads(cp.read_text(encoding="utf-8")))
                    continue
                print(f"[E-49 P-H5 {target}] {fname} seed={seed} {arm}...", flush=True)
                raw_t = _open_target(
                    target,
                    com_port=args.com,
                    baud=args.baud,
                    t2_ip=args.t2_ip,
                    port_f32=args.port_f32,
                    timeout_s=0.15 if ("drop" in cfg or "corrupt" in cfg) else 2.0,
                )
                imp = ImpairedTransport(
                    raw_t,
                    seed=seed,
                    delay_ms=float(cfg.get("delay_ms", 0.0)),
                    force_drop_steps=cfg.get("drop"),
                    force_corrupt_steps=cfg.get("corrupt"),
                )
                imp.connect()
                try:
                    pre_up = imp.send_hello(seq=1).uptime_us
                    post_up_holder = [pre_up]

                    def _do_reset(
                        tgt: str = target,
                        tr_ref: ImpairedTransport = imp,
                        holder: list[int] = post_up_holder,
                    ) -> None:
                        tr_ref.close()
                        if tgt == "t1_f32":
                            _swd_reset_t1()
                        else:
                            _restart_t2_f32(ssh, ssh_pass=args.ssh_pass, port_f32=args.port_f32)
                        tr_ref.connect()
                        holder[0] = tr_ref.send_hello(seq=199).uptime_us
                        if holder[0] >= 5_000_000:
                            raise RuntimeError(
                                f"{tgt} mid_episode_target_reset uptime after reset too large: "
                                f"{holder[0]} us"
                            )

                    res = run_pil_episode(
                        sc_cfg=sc_cfg,
                        spec=spec,
                        seed=seed,
                        transport=imp,
                        npz_path=NPZ_PATH,
                        zero_residual=zr,
                        run_mode=cfg.get("run_mode", "L"),
                        expected_target_id=tgt_id,
                        expected_precision=prec,
                        expected_binary_sha=exp_bin,
                        nan_inject_steps=cfg.get("nan"),
                        mid_episode_restart_step=cfg.get("restart_step"),
                        restart_callback=_do_reset if "restart_step" in cfg else None,
                    )
                    row = {
                        **asdict(res),
                        "target": target,
                        "stratum": strat,
                        "fault_scenario": fname,
                        "uptime_pre_us": pre_up,
                        "uptime_post_after_reset_us": post_up_holder[0],
                        "recovered_finite": bool(np.isfinite(res.rms_deg) and np.isfinite(res.peak_deg)),
                    }
                    cp.write_text(json.dumps(row), encoding="utf-8")
                    ph5_rows.append(row)
                finally:
                    imp.close()
    _write_csv(OUT_DIR / "e49_p_h5_fault_injection.csv", ph5_rows)

    # 3. H8 Delay Boundary Sweep (73014..73015 x A10/A7Z x {0, 50, 100, 200, 400} ms)
    h8_rows: list[dict[str, Any]] = []
    delays = (0.0, 50.0, 100.0, 200.0, 400.0)
    for target in ("t2_rt_f32", "t1_f32"):
        tgt_id, _, exp_bin = _target_expected(target, manifest)
        for seed, strat in ((73014, "bias_stiction"), (73015, "combined")):
            spec = _make_p6_spec(seed, strat, duration_s=160.0)
            for zr in (False, True):
                arm = "A7Z_zero_residual" if zr else "A10_ccr_v3"
                for dms in delays:
                    cp = ckpt_dir / f"h8_{target}_{seed}_{arm}_{int(dms)}.json"
                    if cp.exists():
                        h8_rows.append(json.loads(cp.read_text(encoding="utf-8")))
                        continue
                    print(
                        f"[E-49 H8 {target}] seed={seed} ({strat}) {arm} delay={int(dms)}ms...",
                        flush=True,
                    )
                    tr = _open_target(
                        target,
                        com_port=args.com,
                        baud=args.baud,
                        t2_ip=args.t2_ip,
                        port_f32=args.port_f32,
                        timeout_s=2.0,
                    )
                    tr.connect()
                    try:
                        row = _run_delay_episode(
                            sc_cfg=sc_cfg,
                            spec=spec,
                            seed=seed,
                            stratum=strat,
                            target=target,
                            tr=tr,
                            zero_residual=zr,
                            delay_ms=dms,
                            exp_tgt_id=tgt_id,
                            exp_bin_sha=exp_bin,
                            exp_wgt_sha=exp_wgt_sha,
                        )
                        cp.write_text(json.dumps(row), encoding="utf-8")
                        h8_rows.append(row)
                    finally:
                        tr.close()
    _write_csv(OUT_DIR / "e49_h8_delay_sweep.csv", h8_rows)


def _run_mode_rt_target(
    *,
    target: str,
    sc_cfg: SpacecraftConfig,
    manifest: dict[str, Any],
    ssh: _SshSession,
    args: argparse.Namespace,
) -> list[dict[str, Any]]:
    ckpt_dir = OUT_DIR / "_ckpt"
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    tgt_id, prec, exp_bin = _target_expected(target, manifest)
    meta_p = ckpt_dir / f"rt_meta_{target}.json"
    rows: list[dict[str, Any]] = []

    need_run = any(
        not (ckpt_dir / f"mode_rt_{target}_{s}_{'A7Z_zero_residual' if zr else 'A10_ccr_v3'}.json").exists()
        for s in range(73000, 73005)
        for zr in (False, True)
    )
    meta: dict[str, Any] = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
    if not need_run:
        for i, seed in enumerate(range(73000, 73005)):
            for zr in (False, True):
                arm = "A7Z_zero_residual" if zr else "A10_ccr_v3"
                rows.append(
                    json.loads(
                        (ckpt_dir / f"mode_rt_{target}_{seed}_{arm}.json").read_text(encoding="utf-8")
                    )
                )
        return rows

    stress_started = False
    if target == "t2_rt_f32":
        t2_pre = _query_t2_status(ssh)
        if t2_pre.get("throttled") != "throttled=0x0":
            raise RuntimeError(f"T2 throttled before Mode RT: {t2_pre}")
        meta["t2_pre"] = t2_pre
        ssh.exec_cmd("pkill -9 -f stress-ng || true", sudo_pw=args.ssh_pass)
        ssh.exec_cmd(
            "nohup taskset -c 0-2 stress-ng --cpu 3 --vm 2 --vm-bytes 512M "
            "--io 2 --sock 2 --timeout 2200s > /tmp/e49_stress.log 2>&1 < /dev/null &",
            sudo_pw=args.ssh_pass,
        )
        stress_started = True
        time.sleep(2.0)

    tr = _open_target(
        target,
        com_port=args.com,
        baud=args.baud,
        t2_ip=args.t2_ip,
        port_f32=args.port_f32,
        timeout_s=2.0,
    )
    tr.connect()
    try:
        hello_pre = tr.send_hello(seq=1)
        meta["uptime_pre_us"] = hello_pre.uptime_us
        for i, seed in enumerate(range(73000, 73005)):
            strat = STRATA_5[i]
            spec = _make_p6_spec(seed, strat, duration_s=160.0)
            for zr in (False, True):
                arm = "A7Z_zero_residual" if zr else "A10_ccr_v3"
                cp = ckpt_dir / f"mode_rt_{target}_{seed}_{arm}.json"
                if cp.exists():
                    rows.append(json.loads(cp.read_text(encoding="utf-8")))
                    continue
                print(f"[E-49 Mode RT {target}] seed={seed} ({strat}) {arm} (160s)...", flush=True)
                res = run_pil_episode(
                    sc_cfg=sc_cfg,
                    spec=spec,
                    seed=seed,
                    transport=tr,
                    npz_path=NPZ_PATH,
                    zero_residual=zr,
                    run_mode="RT",
                    expected_target_id=tgt_id,
                    expected_precision=prec,
                    expected_binary_sha=exp_bin,
                    peh_jitter_warn_ms=5.0,
                )
                row = {**asdict(res), "target": target, "stratum": strat}
                cp.write_text(json.dumps(row), encoding="utf-8")
                rows.append(row)
        hello_post = tr.send_hello(seq=2)
        meta["uptime_post_us"] = hello_post.uptime_us
    finally:
        tr.close()
        if stress_started:
            ssh.exec_cmd("pkill -9 -f stress-ng || true", sudo_pw=args.ssh_pass)
            time.sleep(1.0)
            meta["t2_post"] = _query_t2_status(ssh)
            _, pgrep_s, _ = ssh.exec_cmd("pgrep -af stress-ng || true")
            meta["residual_stress_ng"] = pgrep_s.strip()

    meta_p.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return rows


def _run_analysis(wall_time_s: float) -> dict[str, Any]:
    ckpt_dir = OUT_DIR / "_ckpt"
    rng = np.random.default_rng(20261214)

    rt_vs_l_rows: list[dict[str, Any]] = []
    ph4_by_target: dict[str, Any] = {}
    for target in ("t1_f32", "t2_rt_f32"):
        pairs_rt: list[dict[str, Any]] = []
        pairs_l: list[dict[str, Any]] = []
        for i, seed in enumerate(range(73000, 73005)):
            strat = STRATA_5[i]
            for zr in (False, True):
                arm = "A7Z_zero_residual" if zr else "A10_ccr_v3"
                rl = json.loads((ckpt_dir / f"mode_l_{target}_{seed}_{arm}.json").read_text(encoding="utf-8"))
                rr = json.loads((ckpt_dir / f"mode_rt_{target}_{seed}_{arm}.json").read_text(encoding="utf-8"))
                pairs_l.append(rl)
                pairs_rt.append(rr)
                rt_vs_l_rows.append(
                    {
                        "target": target,
                        "seed": seed,
                        "stratum": strat,
                        "arm": arm,
                        "mode_l_rms_deg": rl["rms_deg"],
                        "mode_rt_rms_deg": rr["rms_deg"],
                        "delta_rms_deg": abs(float(rr["rms_deg"]) - float(rl["rms_deg"])),
                        "mode_l_loc": rl["loc"],
                        "mode_rt_loc": rr["loc"],
                        "mode_l_m3": rl["m3_step"],
                        "mode_rt_m3": rr["m3_step"],
                        "rt_mean_rtt_us": rr["mean_rtt_us"],
                        "rt_p99_rtt_us": rr["p99_rtt_us"],
                        "rt_max_rtt_us": rr["max_rtt_us"],
                        "rt_max_target_step_us": rr["max_target_step_us"],
                        "rt_max_peh_jitter_ms": rr["max_peh_jitter_ms"],
                        "rt_peh_jitter_flagged": rr["peh_jitter_flagged"],
                        "rt_clock_offset_us": rr["clock_offset_us"],
                    }
                )
        rms_l = np.array([float(r["rms_deg"]) for r in pairs_l], dtype=np.float64)
        rms_rt = np.array([float(r["rms_deg"]) for r in pairs_rt], dtype=np.float64)
        loc_l = sum(1 for r in pairs_l if bool(r["loc"]))
        loc_rt = sum(1 for r in pairs_rt if bool(r["loc"]))
        dloc = loc_rt - loc_l
        log_r = np.log((rms_rt + 0.05) / (rms_l + 0.05))
        gmr = float(np.exp(np.mean(log_r)))
        bidx = rng.integers(0, len(log_r), size=(5000, len(log_r)))
        ci_lo, ci_hi = np.percentile(np.exp(np.mean(log_r[bidx], axis=1)), [2.5, 97.5])
        max_rtt_ms = max(float(r["max_rtt_us"]) for r in pairs_rt) * 1e-3
        max_step_us = max(float(r["max_target_step_us"]) for r in pairs_rt)
        flagged = sum(1 for r in pairs_rt if bool(r["peh_jitter_flagged"]))
        max_jit = max(float(r["max_peh_jitter_ms"]) for r in pairs_rt)
        meta = json.loads((ckpt_dir / f"rt_meta_{target}.json").read_text(encoding="utf-8"))

        extra_hw: dict[str, Any] = {}
        if target == "t1_f32":
            up_pre = int(meta["uptime_pre_us"])
            up_post = int(meta["uptime_post_us"])
            extra_hw = {
                "uptime_pre_us": up_pre,
                "uptime_post_us": up_post,
                "zero_iwdg_resets": bool(up_post > up_pre),
            }
            hw_ok = bool(up_post > up_pre and max_step_us <= 40_000.0)
        else:
            pre_p = meta["t2_pre"]["procs"].get("ccr_t2_f32", {})
            post_p = meta["t2_post"]["procs"].get("ccr_t2_f32", {})
            min_d = int(post_p.get("min_flt", -1)) - int(pre_p.get("min_flt", 0))
            maj_d = int(post_p.get("maj_flt", -1)) - int(pre_p.get("maj_flt", 0))
            th_ok = (
                meta["t2_pre"].get("throttled") == "throttled=0x0"
                and meta["t2_post"].get("throttled") == "throttled=0x0"
            )
            extra_hw = {
                "pid_pre": pre_p.get("pid"),
                "pid_post": post_p.get("pid"),
                "minflt_delta": min_d,
                "majflt_delta": maj_d,
                "throttled_pre": meta["t2_pre"].get("throttled"),
                "throttled_post": meta["t2_post"].get("throttled"),
                "temp_post": meta["t2_post"].get("temp"),
                "zero_page_faults": bool(min_d == 0 and maj_d == 0),
            }
            hw_ok = bool(th_ok and min_d == 0 and maj_d == 0 and max_step_us <= 40_000.0)

        ph4_by_target[target] = {
            "n_pairs": len(pairs_rt),
            "loc_l": loc_l,
            "loc_rt": loc_rt,
            "delta_loc": dloc,
            "loc_rt_ub95_pct": round(_clopper_pearson_ub95(loc_rt, len(pairs_rt)) * 100.0, 3),
            "gmr_rt_over_l": round(gmr, 6),
            "gmr_ci95_lo": round(float(ci_lo), 6),
            "gmr_ci95_hi": round(float(ci_hi), 6),
            "median_abs_drms_deg": round(float(np.median(np.abs(rms_rt - rms_l))), 6),
            "max_abs_drms_deg": round(float(np.max(np.abs(rms_rt - rms_l))), 6),
            "max_rtt_ms": round(max_rtt_ms, 3),
            "max_target_step_us": round(max_step_us, 3),
            "max_peh_jitter_ms": round(max_jit, 3),
            "peh_jitter_flagged_count": flagged,
            **extra_hw,
            "pass_ph4": bool(dloc <= 0 and gmr <= 1.05 and max_rtt_ms < 200.0 and hw_ok),
        }

    _write_csv(OUT_DIR / "e49_mode_rt_vs_l.csv", rt_vs_l_rows)

    with (OUT_DIR / "e49_p_h5_fault_injection.csv").open("r", encoding="utf-8") as fp:
        ph5_rows = list(csv.DictReader(fp))
    ph5_finite_count = sum(1 for r in ph5_rows if r["recovered_finite"] == "True")
    ph5_full_horizon = [r for r in ph5_rows if r["fault_scenario"] != "forced_overrun_rt"]
    ph5_env_count = sum(
        1 for r in ph5_full_horizon if r["recovered_finite"] == "True" and r["loc"] == "False"
    )
    ph5_wd_ok = all(
        int(r["watchdog_trips"]) >= 1
        for r in ph5_rows
        if r["fault_scenario"] in ("drop_burst_gt_nmiss", "crc_corrupt_burst", "forced_overrun_rt")
    )
    ph5_total = len(ph5_rows)
    ph5_pass_count = ph5_finite_count if (ph5_wd_ok and ph5_env_count == len(ph5_full_horizon)) else 0

    with (OUT_DIR / "e49_h8_delay_sweep.csv").open("r", encoding="utf-8") as fp:
        h8_rows = list(csv.DictReader(fp))
    h8_agg: list[dict[str, Any]] = []
    for target in ("t1_f32", "t2_rt_f32"):
        for arm in ("A10_ccr_v3", "A7Z_zero_residual"):
            for dms in (0.0, 50.0, 100.0, 200.0, 400.0):
                sub = [
                    r
                    for r in h8_rows
                    if r["target"] == target
                    and r["arm"] == arm
                    and abs(float(r["delay_ms"]) - dms) < 0.5
                ]
                loc_cnt = sum(1 for r in sub if r["loc"] == "True")
                med_rms = float(np.median([float(r["rms_deg"]) for r in sub]))
                h8_agg.append(
                    {
                        "target": target,
                        "arm": arm,
                        "delay_ms": int(dms),
                        "n": len(sub),
                        "loc_count": loc_cnt,
                        "median_rms_deg": round(med_rms, 5),
                    }
                )

    h8_0_200_ok = all(r["loc_count"] == 0 for r in h8_agg if r["delay_ms"] <= 200)
    overall_pass = bool(
        ph4_by_target["t1_f32"]["pass_ph4"]
        and ph4_by_target["t2_rt_f32"]["pass_ph4"]
        and ph5_finite_count == ph5_total
        and ph5_pass_count == ph5_total
        and h8_0_200_ok
    )

    ph5_rep: dict[str, Any] = {
        "total": ph5_total,
        "recovered_finite": ph5_finite_count,
        "full_horizon_160s_total": len(ph5_full_horizon),
        "full_horizon_160s_envelope_ok": ph5_env_count,
        "full_horizon_failure_ub95_pct": round(
            _clopper_pearson_ub95(len(ph5_full_horizon) - ph5_env_count, len(ph5_full_horizon)) * 100.0,
            3,
        ),
        "watchdog_triggers_verified": ph5_wd_ok,
        "failure_ub95_pct": round(
            _clopper_pearson_ub95(ph5_total - ph5_pass_count, ph5_total) * 100.0, 3
        ),
        "pass_ph5": bool(
            ph5_finite_count == ph5_total and ph5_env_count == len(ph5_full_horizon) and ph5_wd_ok
        ),
    }
    summary: dict[str, Any] = {
        "experiment_id": "E-49",
        "phase": "V4-P6",
        "seal_tag": "v4-pil-freeze",
        "wall_time_s": round(wall_time_s, 2),
        "p_h4_mode_rt_vs_l": ph4_by_target,
        "p_h5_fault_recovery": ph5_rep,
        "h8_delay_summary": h8_agg,
        "h8_0_to_200ms_zero_loc": h8_0_200_ok,
        "overall_pass": overall_pass,
    }
    (OUT_DIR / "e49_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    md = [
        "# E-49 Summary — `V4-P6` `PIL-3` `Mode RT` `5 Hz` + `P-H5` Fault Injection + `H8` Delay Sweep",
        "",
        f"- **Overall PASS:** `{overall_pass}` (`wall_time_s = {summary['wall_time_s']} s`)",
        (
            f"- **`P-H4` `T1 NUCLEO-H563ZI`:** `ΔLoC={ph4_by_target['t1_f32']['delta_loc']}`, "
            f"`GMR_reg(RT/L)={ph4_by_target['t1_f32']['gmr_rt_over_l']}`, max RTT=`{ph4_by_target['t1_f32']['max_rtt_ms']} ms`, "
            f"max jitter=`{ph4_by_target['t1_f32']['max_peh_jitter_ms']} ms` (flags=`{ph4_by_target['t1_f32']['peh_jitter_flagged_count']}`)"
        ),
        (
            f"- **`P-H4` `T2-RT Raspberry Pi 5` (loaded `stress-ng`):** `ΔLoC={ph4_by_target['t2_rt_f32']['delta_loc']}`, "
            f"`GMR_reg(RT/L)={ph4_by_target['t2_rt_f32']['gmr_rt_over_l']}`, max RTT=`{ph4_by_target['t2_rt_f32']['max_rtt_ms']} ms`, "
            f"page faults=`{ph4_by_target['t2_rt_f32']['minflt_delta']}/{ph4_by_target['t2_rt_f32']['majflt_delta']}`, "
            f"`throttled={ph4_by_target['t2_rt_f32']['throttled_post']}`"
        ),
        (
            f"- **`P-H5` Deterministic Faults (`T1` & `T2-RT`):** `{ph5_pass_count}/{ph5_total}` recovered cleanly "
            f"(`UB95={ph5_rep['failure_ub95_pct']}%`), PASS=`{ph5_rep['pass_ph5']}`"
        ),
        f"- **`H8` Delay Boundary (`0..200 ms` 0 LoC):** `{h8_0_200_ok}`",
    ]
    (OUT_DIR / "e49_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Execute E-49 V4-P6 Mode RT & Fault Injection.")
    ap.add_argument("--mode", choices=("part1", "rt_t1", "rt_t2", "analyze", "all"), default="all")
    ap.add_argument("--com", default="COM18")
    ap.add_argument("--baud", type=int, default=921600)
    ap.add_argument("--t2-ip", default=os.environ.get("CCR_T2_ETH_LINKLOCAL_IP", "<RPI_ETH_LINKLOCAL_IP>"))
    ap.add_argument("--ssh-host", default=os.environ.get("CCR_T2_ETH_LINKLOCAL_IP", "<RPI_ETH_LINKLOCAL_IP>"))
    ap.add_argument("--ssh-user", default=os.environ.get("CCR_T2_USER", "<T2_USER>"))
    ap.add_argument("--ssh-pass", default=os.environ.get("CCR_T2_PASS", ""))
    ap.add_argument("--port-f32", type=int, default=55400)
    args = ap.parse_args(argv)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = _verify_sealed_manifest()
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    ssh = _SshSession(args.ssh_host, args.ssh_user, args.ssh_pass)
    ssh.connect()
    wall_p = OUT_DIR / "_ckpt" / "wall_time.json"
    wall_prev = float(json.loads(wall_p.read_text())["wall_s"]) if wall_p.exists() else 0.0
    t0 = time.perf_counter()

    try:
        if args.mode in ("part1", "all"):
            _run_part1(sc_cfg=sc_cfg, manifest=manifest, ssh=ssh, args=args)
        if args.mode in ("rt_t1", "all"):
            _run_mode_rt_target(target="t1_f32", sc_cfg=sc_cfg, manifest=manifest, ssh=ssh, args=args)
        if args.mode in ("rt_t2", "all"):
            _run_mode_rt_target(target="t2_rt_f32", sc_cfg=sc_cfg, manifest=manifest, ssh=ssh, args=args)
    finally:
        ssh.close()

    total_wall = wall_prev + (time.perf_counter() - t0)
    wall_p.parent.mkdir(parents=True, exist_ok=True)
    wall_p.write_text(json.dumps({"wall_s": total_wall}), encoding="utf-8")

    if args.mode in ("rt_t2", "analyze", "all") or (
        (OUT_DIR / "_ckpt" / "rt_meta_t1_f32.json").exists()
        and (OUT_DIR / "_ckpt" / "rt_meta_t2_rt_f32.json").exists()
    ):
        summary = _run_analysis(total_wall)
        print(json.dumps(summary, indent=2))
        return 0 if summary["overall_pass"] else 1
    print(f"Completed E-49 mode={args.mode} (cumulative wall={total_wall:.1f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
