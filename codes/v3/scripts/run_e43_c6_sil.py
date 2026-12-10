"""Execute E-43 Part C6: UDP SIL lockstep sweeps (FastSimulatorBackend + Basilisk + C99 parity).

Uses ONLY fresh `val` seeds `8810..8839` (`FastSimulatorBackend` all 30 seeds across 6 strata;
`BasiliskBackend` seeds `8810..8815` across 6 strata via `.venv_bsk` subprocess).
Zero-delay parity, delay x jitter sweep ({0,50,100,200} ms x {0,10,25} ms), and 1% packet loss
with hold-last-command + watchdog (`watchdog_limit_misses=2`) are reported separately for
`A10_ccr_v3` and `A7Z_zero_residual` for clean backbone attribution.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import numpy as np  # noqa: E402

SCRIPT_DIR = Path(__file__).resolve().parent
V3_ROOT = SCRIPT_DIR.parent
SRC_ROOT = V3_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))
if str(V3_ROOT) not in sys.path:
    sys.path.insert(0, str(V3_ROOT))

from sil import (  # noqa: E402
    ExternalControllerServerProcess,
    LinkImpairmentConfig,
    UDPControllerClient,
    run_sil_episode,
)

from adcs.control.reference import NadirReferenceGenerator, compute_attitude_error  # noqa: E402
from adcs.deploy import CCRController, DeployMeasurements  # noqa: E402
from adcs.evaluation.metrics import SuccessCriteria  # noqa: E402
from adcs.faults import UNIT_DIM, FaultInjector, decode_unit_vector  # noqa: E402
from adcs.sensors import SensorSuite  # noqa: E402
from adcs.simulation.fast import FastSimulatorBackend  # noqa: E402
from adcs.utils import SeedManager, load_spacecraft_config  # noqa: E402
from adcs.utils.quaternion import quat_from_axis_angle, quat_multiply  # noqa: E402
from adcs.utils.seeding import EpisodeSeedBundle  # noqa: E402

OUT_DIR = V3_ROOT / "experiments" / "E043_pil_readiness" / "c6_sil"
NPZ_PATH = V3_ROOT / "src" / "adcs" / "deploy" / "artifacts" / "a10_seed90001_actor.npz"
BSK_PYTHON = V3_ROOT / ".venv_bsk" / "Scripts" / "python.exe"

STRATA = ("nominal", "bias_stiction", "partial_eff", "combined", "mismatch", "hard_infeas_probe")
FAST_SEEDS = list(range(8810, 8840))
BSK_SEEDS = list(range(8810, 8816))
DURATION_S = 160.0

DELAY_JITTER_SWEEP = [
    (float(d), float(j), 0.0, f"d{d}_j{j}_p0") for d in (0, 50, 100, 200) for j in (0, 10, 25)
] + [
    (0.0, 0.0, 0.01, "d0_j0_p1"),
    (100.0, 10.0, 0.01, "d100_j10_p1"),
]

BSK_CONDITIONS = [
    (0.0, 0.0, 0.0, "d0_j0_p0"),
    (100.0, 10.0, 0.0, "d100_j10_p0"),
    (200.0, 25.0, 0.0, "d200_j25_p0"),
    (0.0, 0.0, 0.01, "d0_j0_p1"),
]


def _make_spec(seed: int) -> tuple[str, Any]:
    strat = STRATA[(seed - 8810) % len(STRATA)]
    u = SeedManager(seed).spawn_rng("e43_c6_sil").uniform(0.0, 1.0, size=UNIT_DIM)
    fs = decode_unit_vector(u, region="val", stratum=strat, sample_seed=seed, duration_s=DURATION_S)
    return strat, fs.to_scenario_spec()


def _inprocess_fast_baseline(seed: int, zero_residual: bool) -> tuple[float, float, bool, int]:
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    _, spec = _make_spec(seed)
    sim = FastSimulatorBackend(sc_cfg)
    refgen = NadirReferenceGenerator()
    sen = SensorSuite(None, n_rw=sc_cfg.reaction_wheels.count)
    inj = FaultInjector(sc_cfg, spec.events)
    ctrl = CCRController(NPZ_PATH, precision="float32", zero_residual=zero_residual)

    seeds = EpisodeSeedBundle.from_episode_seed(seed)
    init_rng = SeedManager(seeds.initial_state_seed).spawn_rng("init")
    nu0 = float(init_rng.uniform(0.0, 360.0))
    st0 = sim.reset(true_anomaly_deg_init=nu0)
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
    ctrl.reset(q_ib_init=q_init, omega_init=w_init, time_s=0.0)

    dt = sc_cfg.simulation.control_period_s
    n_steps = int(round(spec.duration_s / dt))
    times = np.zeros(n_steps, dtype=np.float64)
    att_err = np.zeros(n_steps, dtype=np.float64)
    rate_err = np.zeros(n_steps, dtype=np.float64)
    m3_step = -1
    for k in range(n_steps):
        af, sf = inj.evaluate(tr.time_s)
        sim.set_fault_state(af)
        meas = sen.measure(tr, dt_s=dt, faults=sf)
        rf = refgen.compute(tr.time_s, tr.position_eci_m, tr.velocity_eci_m_s)
        ae = compute_attitude_error(tr.q_ib, tr.omega_body_rad_s, rf)
        times[k] = tr.time_s
        att_err[k] = float(np.rad2deg(ae.geodesic_angle_rad))
        rate_err[k] = float(np.linalg.norm(ae.omega_err_body_rad_s))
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
        if m3_step < 0 and cmd.mode_code == 3:
            m3_step = k
        tr = sim.step(cmd.rw_torque_cmd_nm, cmd.mtq_dipole_cmd_am2, dt).truth

    crit = SuccessCriteria()
    fault_onset = float(min((ev.start_s for ev in spec.events), default=0.0))
    eval_start = max(crit.eval_window_start_s, fault_onset + 20.0)
    mask = times >= eval_start
    if not np.any(mask):
        mask = np.ones(n_steps, dtype=bool)
    rms = float(np.sqrt(np.mean(att_err[mask] ** 2)))
    peak = float(np.max(att_err))
    sustain_steps = max(1, int(round(crit.sustained_duration_s / dt)))
    in_env = (att_err <= crit.theta_success_deg) & (rate_err <= crit.omega_success_rad_s)
    start_idx = int(np.searchsorted(times, fault_onset))
    recovered = False
    rec_time = float("nan")
    for idx in range(start_idx, max(start_idx, n_steps - sustain_steps + 1)):
        if bool(np.all(in_env[idx : idx + sustain_steps])):
            rec_time = float(times[idx] - fault_onset)
            recovered = True
            break
    loc = bool(
        not recovered or rec_time > crit.recovery_deadline_s or rms > crit.loc_steady_rms_deg
    )
    if not loc:
        pm = times >= (fault_onset + rec_time + crit.sustained_duration_s)
        if np.any(pm) and float(np.max(att_err[pm])) > crit.loc_peak_post_recovery_deg:
            loc = True
    return rms, peak, loc, m3_step


def _fast_seed_worker(seed: int) -> list[dict[str, Any]]:
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    strat, spec = _make_spec(seed)
    rows: list[dict[str, Any]] = []

    srv_cmd = [
        sys.executable,
        "-m",
        "sil.controller_server",
        "--port",
        "0",
        "--precision",
        "float32",
    ]
    with ExternalControllerServerProcess(srv_cmd, cwd=V3_ROOT) as srv:
        client = UDPControllerClient(port=srv.port, timeout_s=5.0)
        try:
            for zero_res in (False, True):
                in_rms, in_peak, in_loc, in_m3 = _inprocess_fast_baseline(seed, zero_res)
                for delay_ms, jitter_ms, loss_prob, cond_label in DELAY_JITTER_SWEEP:
                    lcfg = LinkImpairmentConfig(
                        mean_delay_ms=delay_ms,
                        jitter_std_ms=jitter_ms,
                        packet_loss_prob=loss_prob,
                        watchdog_limit_misses=2,
                        substep_s=0.01,
                    )
                    res = run_sil_episode(
                        sc_cfg=sc_cfg,
                        spec=spec,
                        seed=seed,
                        client=client,
                        link_cfg=lcfg,
                        backend="fast",
                        zero_residual=zero_res,
                    )
                    is_z = cond_label == "d0_j0_p0"
                    rows.append(
                        {
                            "backend": "fast",
                            "arm": res.arm,
                            "seed": seed,
                            "stratum": strat,
                            "condition": cond_label,
                            "delay_ms": delay_ms,
                            "jitter_ms": jitter_ms,
                            "packet_loss_prob": loss_prob,
                            "rms_deg": res.rms_deg,
                            "peak_deg": res.peak_deg,
                            "loc": int(res.loc),
                            "m3_step": res.m3_step,
                            "mean_rtt_us": res.mean_rtt_us,
                            "p99_rtt_us": res.p99_rtt_us,
                            "dropped_packets": res.dropped_packets,
                            "watchdog_trips": res.watchdog_trips,
                            "inproc_delta_rms_deg": abs(res.rms_deg - in_rms) if is_z else None,
                            "inproc_delta_peak_deg": abs(res.peak_deg - in_peak) if is_z else None,
                            "inproc_loc_agree": int(res.loc == in_loc) if is_z else None,
                            "inproc_delta_m3": abs(res.m3_step - in_m3) if is_z else None,
                        }
                    )
        finally:
            client.close()
    return rows


def _run_basilisk_worker() -> int:
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    rows: list[dict[str, Any]] = []
    srv_cmd = [
        sys.executable,
        "-m",
        "sil.controller_server",
        "--port",
        "0",
        "--precision",
        "float32",
    ]
    with ExternalControllerServerProcess(srv_cmd, cwd=V3_ROOT) as srv:
        client = UDPControllerClient(port=srv.port, timeout_s=5.0)
        try:
            for seed in BSK_SEEDS:
                strat, spec = _make_spec(seed)
                for zero_res in (False, True):
                    for delay_ms, jitter_ms, loss_prob, cond_label in BSK_CONDITIONS:
                        lcfg = LinkImpairmentConfig(
                            mean_delay_ms=delay_ms,
                            jitter_std_ms=jitter_ms,
                            packet_loss_prob=loss_prob,
                            watchdog_limit_misses=2,
                            substep_s=0.01,
                        )
                        res = run_sil_episode(
                            sc_cfg=sc_cfg,
                            spec=spec,
                            seed=seed,
                            client=client,
                            link_cfg=lcfg,
                            backend="basilisk",
                            zero_residual=zero_res,
                        )
                        rows.append(
                            {
                                "backend": "basilisk",
                                "arm": res.arm,
                                "seed": seed,
                                "stratum": strat,
                                "condition": cond_label,
                                "delay_ms": delay_ms,
                                "jitter_ms": jitter_ms,
                                "packet_loss_prob": loss_prob,
                                "rms_deg": res.rms_deg,
                                "peak_deg": res.peak_deg,
                                "loc": int(res.loc),
                                "m3_step": res.m3_step,
                                "mean_rtt_us": res.mean_rtt_us,
                                "p99_rtt_us": res.p99_rtt_us,
                                "dropped_packets": res.dropped_packets,
                                "watchdog_trips": res.watchdog_trips,
                            }
                        )
        finally:
            client.close()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_csv = OUT_DIR / "c6_basilisk_sil.csv"
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return 0


def _test_c99_udp_parity(fast_zero_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Run zero-delay lockstep episodes over UDP against WSL2 C99 `ccr_sil_server`."""
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    port = 19123
    wsl_ip = (
        subprocess.check_output(["wsl", "-d", "Ubuntu", "bash", "-lc", "hostname -I"], text=True)
        .strip()
        .split()[0]
    )
    wsl_cmd = [
        "wsl",
        "-d",
        "Ubuntu",
        "bash",
        "-lc",
        (
            "cd /mnt/e/Education/Master/Final_Project/codes/v3/embedded && "
            f"./ccr_sil_server {port} any"
        ),
    ]
    proc = subprocess.Popen(wsl_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert proc.stdout is not None
        t0 = time.monotonic()
        ready = False
        while time.monotonic() - t0 < 8.0:
            line = proc.stdout.readline()
            if "port=" in line:
                ready = True
                break
        if not ready:
            return {"tested": False, "error": "C99 server did not report ready"}

        client = UDPControllerClient(host=wsl_ip, port=port, timeout_s=3.0)
        try:
            checked = []
            max_d_rms = 0.0
            max_d_peak = 0.0
            for seed in (8810, 8813):
                _, spec = _make_spec(seed)
                for zero_res in (False, True):
                    res = run_sil_episode(
                        sc_cfg=sc_cfg,
                        spec=spec,
                        seed=seed,
                        client=client,
                        link_cfg=LinkImpairmentConfig(),
                        backend="fast",
                        zero_residual=zero_res,
                    )
                    ref = [
                        r
                        for r in fast_zero_rows
                        if r["seed"] == seed
                        and r["arm"] == res.arm
                        and r["condition"] == "d0_j0_p0"
                    ][0]
                    d_rms = abs(res.rms_deg - float(ref["rms_deg"]))
                    d_peak = abs(res.peak_deg - float(ref["peak_deg"]))
                    max_d_rms = max(max_d_rms, d_rms)
                    max_d_peak = max(max_d_peak, d_peak)
                    checked.append(
                        {
                            "seed": seed,
                            "arm": res.arm,
                            "c99_rms_deg": res.rms_deg,
                            "py_rms_deg": ref["rms_deg"],
                            "delta_rms_deg": d_rms,
                            "loc_agree": bool(res.loc == bool(ref["loc"])),
                            "mean_rtt_us": res.mean_rtt_us,
                        }
                    )
            return {
                "tested": True,
                "episodes": len(checked),
                "max_delta_rms_deg": max_d_rms,
                "max_delta_peak_deg": max_d_peak,
                "all_loc_agree": all(c["loc_agree"] for c in checked),
                "rows": checked,
            }
        finally:
            client.close()
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                proc.kill()
        subprocess.run(
            ["wsl", "-d", "Ubuntu", "bash", "-lc", "pkill -f ccr_sil_server || true"],
            capture_output=True,
            check=False,
        )


def _summarize(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    conds = sorted(
        {
            (
                float(r["delay_ms"]),
                float(r["jitter_ms"]),
                float(r["packet_loss_prob"]),
                str(r["condition"]),
            )
            for r in rows
        }
    )
    summary = []
    for delay_ms, jitter_ms, loss_p, cond in conds:
        entry: dict[str, Any] = {
            "condition": cond,
            "delay_ms": delay_ms,
            "jitter_ms": jitter_ms,
            "packet_loss_prob": loss_p,
        }
        for arm in ("A10_ccr_v3", "A7Z_zero_residual"):
            sub = [r for r in rows if r["condition"] == cond and r["arm"] == arm]
            rms_vals = [float(r["rms_deg"]) for r in sub]
            peak_vals = [float(r["peak_deg"]) for r in sub]
            locs = sum(int(r["loc"]) for r in sub)
            wds = sum(int(r["watchdog_trips"]) for r in sub)
            rtts = [float(r["mean_rtt_us"]) for r in sub]
            entry[arm] = {
                "n": len(sub),
                "median_rms_deg": float(np.median(rms_vals)),
                "p95_rms_deg": float(np.percentile(rms_vals, 95)),
                "median_peak_deg": float(np.median(peak_vals)),
                "loc_count": locs,
                "loc_rate": float(locs / max(len(sub), 1)),
                "watchdog_trips_total": wds,
                "median_mean_rtt_us": float(np.median(rtts)),
            }
        summary.append(entry)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute E-43 Part C6 UDP SIL sweeps")
    parser.add_argument("--basilisk-only", action="store_true")
    args = parser.parse_args()
    if args.basilisk_only:
        return _run_basilisk_worker()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    max_workers = min(6, os.cpu_count() or 4)
    fast_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=max_workers) as ex:
        futs = {ex.submit(_fast_seed_worker, s): s for s in FAST_SEEDS}
        for fut in as_completed(futs):
            fast_rows.extend(fut.result())
    fast_rows.sort(
        key=lambda r: (r["seed"], r["arm"], r["delay_ms"], r["jitter_ms"], r["packet_loss_prob"])
    )

    fast_csv = OUT_DIR / "c6_fast_sil.csv"
    with fast_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(fast_rows[0].keys()))
        writer.writeheader()
        writer.writerows(fast_rows)

    if not BSK_PYTHON.exists():
        raise FileNotFoundError(f"Missing .venv_bsk python at {BSK_PYTHON}")
    proc_bsk = subprocess.run(
        [str(BSK_PYTHON), str(Path(__file__).resolve()), "--basilisk-only"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc_bsk.returncode != 0:
        raise RuntimeError(f"Basilisk SIL worker failed:\n{proc_bsk.stdout}\n{proc_bsk.stderr}")

    with (OUT_DIR / "c6_basilisk_sil.csv").open("r", encoding="utf-8") as f:
        bsk_rows: list[dict[str, Any]] = [dict(row) for row in csv.DictReader(f)]
    for r in bsk_rows:
        for k in ("seed", "loc", "m3_step", "dropped_packets", "watchdog_trips"):
            r[k] = int(r[k])
        for k in (
            "delay_ms",
            "jitter_ms",
            "packet_loss_prob",
            "rms_deg",
            "peak_deg",
            "mean_rtt_us",
            "p99_rtt_us",
        ):
            r[k] = float(r[k])

    zero_rows = [r for r in fast_rows if r["condition"] == "d0_j0_p0"]
    inproc_max_d_rms = max(float(r["inproc_delta_rms_deg"]) for r in zero_rows)
    inproc_max_d_peak = max(float(r["inproc_delta_peak_deg"]) for r in zero_rows)
    inproc_loc_agrees = all(int(r["inproc_loc_agree"]) == 1 for r in zero_rows)
    inproc_max_d_m3 = max(int(r["inproc_delta_m3"]) for r in zero_rows)

    c99_parity = _test_c99_udp_parity(zero_rows)

    fast_summary = _summarize(fast_rows)
    bsk_summary = _summarize(bsk_rows)

    payload = {
        "fast_seeds": f"{FAST_SEEDS[0]}..{FAST_SEEDS[-1]}",
        "fast_n_episodes_per_condition_arm": len(FAST_SEEDS),
        "basilisk_seeds": f"{BSK_SEEDS[0]}..{BSK_SEEDS[-1]}",
        "basilisk_n_episodes_per_condition_arm": len(BSK_SEEDS),
        "zero_delay_inproc_parity": {
            "max_delta_rms_deg": inproc_max_d_rms,
            "max_delta_peak_deg": inproc_max_d_peak,
            "all_loc_agree": inproc_loc_agrees,
            "max_delta_m3_steps": inproc_max_d_m3,
        },
        "c99_udp_server_parity": c99_parity,
        "fast_sweep": fast_summary,
        "basilisk_sweep": bsk_summary,
    }
    (OUT_DIR / "c6_sil_summary.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    md = [
        "# E-43 Part C6 — UDP SIL Lockstep Harness Results",
        "",
        "Fresh `val` seeds `8810..8839` (`FastSimulatorBackend`, 30 eps/arm/condition) and "
        "`8810..8815` (`BasiliskBackend` via `.venv_bsk`, 6 eps/arm/condition).",
        "",
        "## Zero-Delay Lockstep vs In-Process Parity (60 rollouts)",
        f"- **Python UDP (`float32`):** `max |dRMS| = {inproc_max_d_rms:.3e} deg`, "
        f"`max |dPeak| = {inproc_max_d_peak:.3e} deg`, `LoC agree = {inproc_loc_agrees}`, "
        f"`max |dM3| = {inproc_max_d_m3} steps`",
        f"- **WSL2 C99 `ccr_sil_server` UDP parity:** tested={c99_parity.get('tested')}, "
        f"eps={c99_parity.get('episodes')}, max_dRMS={c99_parity.get('max_delta_rms_deg')}, "
        f"loc_agree={c99_parity.get('all_loc_agree')}",
        "",
        "## FastSimulatorBackend Link Sweep (30 val eps per arm per condition)",
        "",
        "| Condition | Delay (ms) | Jitter (ms) | Loss (%) | A10 Med RMS (deg) | A10 LoC | "
        "A7Z Med RMS (deg) | A7Z LoC | Watchdog Trips (A10/A7Z) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for e in fast_summary:
        a10 = e["A10_ccr_v3"]
        a7z = e["A7Z_zero_residual"]
        loss_pct = e["packet_loss_prob"] * 100
        md.append(
            f"| `{e['condition']}` | {e['delay_ms']:.0f} | {e['jitter_ms']:.0f} | "
            f"{loss_pct:.0f}% | {a10['median_rms_deg']:.4f} | {a10['loc_count']}/{a10['n']} | "
            f"{a7z['median_rms_deg']:.4f} | {a7z['loc_count']}/{a7z['n']} | "
            f"{a10['watchdog_trips_total']}/{a7z['watchdog_trips_total']} |"
        )

    md += [
        "",
        "## BasiliskBackend Link Sweep (6 val eps per arm per condition)",
        "",
        "| Condition | Delay (ms) | Jitter (ms) | Loss (%) | A10 Med RMS (deg) | A10 LoC | "
        "A7Z Med RMS (deg) | A7Z LoC |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for e in bsk_summary:
        a10 = e["A10_ccr_v3"]
        a7z = e["A7Z_zero_residual"]
        loss_pct = e["packet_loss_prob"] * 100
        md.append(
            f"| `{e['condition']}` | {e['delay_ms']:.0f} | {e['jitter_ms']:.0f} | "
            f"{loss_pct:.0f}% | {a10['median_rms_deg']:.4f} | {a10['loc_count']}/{a10['n']} | "
            f"{a7z['median_rms_deg']:.4f} | {a7z['loc_count']}/{a7z['n']} |"
        )
    (OUT_DIR / "c6_sil_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "fast_rows": len(fast_rows),
                "bsk_rows": len(bsk_rows),
                "inproc_max_d_rms": inproc_max_d_rms,
                "c99_tested": c99_parity.get("tested"),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
