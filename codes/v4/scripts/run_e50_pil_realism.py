"""Execute E-50 (V4-P7): Sensor/Actuator Realism Study on Live T1 & T2-RT."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Literal

import numpy as np
import paramiko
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
from adcs.faults import FaultInjector, ScenarioSpec, decode_unit_vector
from adcs.faults.space import UNIT_DIM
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
from codes.v4.peh.realism import REALISM_PROFILES, PEHRealismChannel, RealismProfileName

NPZ_PATH = V3_SRC / "adcs" / "deploy" / "artifacts" / "a10_seed90001_actor.npz"
SEALED_MANIFEST_PATH = V4_ROOT / "P4_SEALED_MANIFEST.json"
OUT_DIR = V4_ROOT / "experiments" / "E050_pil_realism"

Stratum5 = Literal["nominal", "bias_stiction", "partial_eff", "combined", "mismatch"]
STRATA_5: tuple[Stratum5, ...] = (
    "nominal",
    "bias_stiction",
    "partial_eff",
    "combined",
    "mismatch",
)
PROFILE_ORDER: tuple[RealismProfileName, ...] = (
    "ideal_baseline",
    "realism_nominal",
    "realism_severe",
)
TARGETS: tuple[str, ...] = ("t2_rt_f32", "t1_f32")
SEEDS: tuple[int, ...] = tuple(range(75000, 75015))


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
        if _sha256_file(fp) != str(meta["sha256"]):
            raise RuntimeError(f"Sealed manifest mismatch for {rel}")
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


def _paired_gmr_and_p(
    a_vals: np.ndarray, b_vals: np.ndarray, *, rng: np.random.Generator, n_boot: int = 5000
) -> tuple[float, float, float, float]:
    log_r = np.log((a_vals + 0.05) / (b_vals + 0.05))
    gmr = float(np.exp(np.mean(log_r)))
    bidx = rng.integers(0, len(log_r), size=(n_boot, len(log_r)))
    ci_lo, ci_hi = np.percentile(np.exp(np.mean(log_r[bidx], axis=1)), [2.5, 97.5])
    if float(np.max(np.abs(log_r))) == 0.0:
        p_raw = 1.0
    else:
        p_raw = float(wilcoxon(log_r).pvalue)
    return gmr, float(ci_lo), float(ci_hi), p_raw


def _holm_adjust(p_vals: list[float]) -> list[float]:
    m = len(p_vals)
    order = sorted(range(m), key=lambda i: p_vals[i])
    adj = [1.0] * m
    prev = 0.0
    for rank, idx in enumerate(order):
        val = min(1.0, p_vals[idx] * float(m - rank))
        prev = max(prev, val)
        adj[idx] = prev
    return adj


def _query_t2_status(host: str, user: str, password: str) -> dict[str, Any]:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(host, username=user, password=password, timeout=15)
    try:
        _, stdout, _ = client.exec_command(
            "echo THROTTLED=$(vcgencmd get_throttled); "
            "echo TEMP=$(vcgencmd measure_temp); "
            "ps -eo pid,comm,min_flt,maj_flt | grep ccr_t2_ || true",
            timeout=20,
        )
        out = stdout.read().decode("utf-8", errors="replace")
    finally:
        client.close()
    res: dict[str, Any] = {"procs": {}}
    for line in out.splitlines():
        if line.startswith("THROTTLED="):
            res["throttled"] = line.split("=", 1)[1].strip()
        elif line.startswith("TEMP="):
            res["temp"] = line.split("=", 1)[1].strip()
        elif "ccr_t2_" in line:
            parts = line.split()
            if len(parts) >= 4:
                res["procs"][parts[1]] = {
                    "pid": int(parts[0]),
                    "min_flt": int(parts[2]),
                    "maj_flt": int(parts[3]),
                }
    return res


def _open_target(
    target: str, *, com_port: str, baud: int, t2_ip: str, port_f32: int
) -> PILTransport:
    if target == "t1_f32":
        return SerialCobsTransport(com_port, baudrate=baud, timeout_s=2.0)
    return UdpTransport(t2_ip, port_f32, timeout_s=2.0)


def _target_expected(target: str, manifest: dict[str, Any]) -> tuple[int, int, str]:
    if target == "t1_f32":
        return TGT_T1_STM32H5, PREC_FLOAT32, str(manifest["target_binaries"]["T1_ccr_v4_t1_bin"])
    return TGT_T2_RPI5, PREC_FLOAT32, str(manifest["target_binaries"]["T2_ccr_t2_f32"])


def _run_realism_episode(
    *,
    sc_cfg: SpacecraftConfig,
    spec: ScenarioSpec,
    seed: int,
    stratum: Stratum5,
    profile_name: RealismProfileName,
    target: str,
    tr: PILTransport,
    zero_residual: bool,
    exp_tgt_id: int,
    exp_bin_sha: str,
    exp_wgt_sha: str,
) -> dict[str, Any]:
    """Run one 160 s closed-loop PIL Mode L episode through PEHRealismChannel."""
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

    dt = float(sc_cfg.simulation.control_period_s)
    dt_us = round(dt * 1e6)
    channel = PEHRealismChannel(
        REALISM_PROFILES[profile_name],
        seed=seed,
        dt_s=dt,
        rw_full_scale_nm=float(sc_cfg.reaction_wheels.torque_limit_peak_nm),
        mtq_full_scale_am2=float(sc_cfg.magnetorquers.dipole_limit_per_axis_am2),
    )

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
    channel.reset()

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
    max_step_us = 0.0
    base_flags = (FLAG_ZERO_RES if zero_residual else 0) | FLAG_STEP_RESP_PAIR
    rw_impulse = 0.0
    mtq_impulse = 0.0

    for k in range(n_steps):
        t_k = float(tr_state.time_s)
        af, sf = inj.evaluate(t_k)
        sim.set_fault_state(af)
        raw_meas = sen.measure(tr_state, dt_s=dt, faults=sf)
        meas = channel.filter_measurement(raw_meas)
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
        step_us = (
            float(act.step_cycles_or_ns) * (1e6 / float(hello.clock_hz))
            if target == "t1_f32"
            else float(act.step_cycles_or_ns) * 1e-3
        )
        max_step_us = max(max_step_us, step_us)

        rw_cmd = np.asarray(act.rw_torque_cmd, dtype=np.float64)
        mtq_cmd = np.asarray(act.mtq_dipole_cmd, dtype=np.float64)
        rw_eff, mtq_eff = channel.apply_actuator_command(rw_cmd, mtq_cmd)
        rw_impulse += float(np.linalg.norm(rw_eff)) * dt
        mtq_impulse += float(np.linalg.norm(mtq_eff)) * dt
        tr_state = sim.step(rw_eff, mtq_eff, dt).truth

    fault_onset = float(min((ev.start_s for ev in spec.events), default=0.0))
    rms_deg, peak_deg, loc = evaluate_sil_trajectory(times, att, rate, dt=dt, fault_onset=fault_onset)
    arm = "A7Z_zero_residual" if zero_residual else "A10_ccr_v3"
    return {
        "target": target,
        "profile": profile_name,
        "seed": seed,
        "stratum": stratum,
        "arm": arm,
        "rms_deg": float(rms_deg),
        "peak_deg": float(peak_deg),
        "loc": bool(loc),
        "m3_step": m3_step,
        "max_target_step_us": round(max_step_us, 3),
        "mag_blanked_steps": channel.mag_blanked_steps,
        "st_jittered_steps": channel.st_jittered_steps,
        "rw_impulse_nms": round(rw_impulse, 6),
        "mtq_impulse_am2s": round(mtq_impulse, 6),
        "recovered_finite": bool(np.isfinite(rms_deg) and np.isfinite(peak_deg)),
    }


def _analyze(
    rows: list[dict[str, Any]], meta: dict[str, Any], wall_s: float
) -> dict[str, Any]:
    rng = np.random.default_rng(75099)
    summary_rows: list[dict[str, Any]] = []
    attr_rows: list[dict[str, Any]] = []
    p_raw_list: list[float] = []
    attr_keys: list[tuple[str, str]] = []

    by_tp: dict[tuple[str, str, str], dict[int, dict[str, Any]]] = {}
    for r in rows:
        key = (str(r["target"]), str(r["profile"]), str(r["arm"]))
        by_tp.setdefault(key, {})[int(r["seed"])] = r

    for target in TARGETS:
        for prof in PROFILE_ORDER:
            for arm in ("A10_ccr_v3", "A7Z_zero_residual"):
                ep_map = by_tp[(target, prof, arm)]
                rms = np.array([float(ep_map[s]["rms_deg"]) for s in SEEDS], dtype=np.float64)
                ideal_map = by_tp[(target, "ideal_baseline", arm)]
                rms_id = np.array([float(ideal_map[s]["rms_deg"]) for s in SEEDS], dtype=np.float64)
                loc_cnt = sum(1 for s in SEEDS if bool(ep_map[s]["loc"]))
                gmr_deg, d_lo, d_hi, _ = _paired_gmr_and_p(rms, rms_id, rng=rng)
                summary_rows.append(
                    {
                        "target": target,
                        "profile": prof,
                        "arm": arm,
                        "n": len(SEEDS),
                        "loc_count": loc_cnt,
                        "loc_ub95_pct": round(_clopper_pearson_ub95(loc_cnt, len(SEEDS)) * 100.0, 3),
                        "median_rms_deg": round(float(np.median(rms)), 6),
                        "p95_rms_deg": round(float(np.percentile(rms, 95)), 6),
                        "max_rms_deg": round(float(np.max(rms)), 6),
                        "gmr_vs_ideal": round(gmr_deg, 6),
                        "gmr_vs_ideal_ci95_lo": round(d_lo, 6),
                        "gmr_vs_ideal_ci95_hi": round(d_hi, 6),
                        "median_mag_blanked_steps": int(
                            np.median([int(ep_map[s]["mag_blanked_steps"]) for s in SEEDS])
                        ),
                    }
                )

            a10_map = by_tp[(target, prof, "A10_ccr_v3")]
            a7z_map = by_tp[(target, prof, "A7Z_zero_residual")]
            a10_rms = np.array([float(a10_map[s]["rms_deg"]) for s in SEEDS], dtype=np.float64)
            a7z_rms = np.array([float(a7z_map[s]["rms_deg"]) for s in SEEDS], dtype=np.float64)
            gmr, lo, hi, p_raw = _paired_gmr_and_p(a10_rms, a7z_rms, rng=rng)
            p_raw_list.append(p_raw)
            attr_keys.append((target, prof))
            attr_rows.append(
                {
                    "target": target,
                    "profile": prof,
                    "n_pairs": len(SEEDS),
                    "a10_loc": sum(1 for s in SEEDS if bool(a10_map[s]["loc"])),
                    "a7z_loc": sum(1 for s in SEEDS if bool(a7z_map[s]["loc"])),
                    "a10_med_rms_deg": round(float(np.median(a10_rms)), 6),
                    "a7z_med_rms_deg": round(float(np.median(a7z_rms)), 6),
                    "gmr_a10_over_a7z": round(gmr, 6),
                    "gmr_ci95_lo": round(lo, 6),
                    "gmr_ci95_hi": round(hi, 6),
                    "p_raw": p_raw,
                }
            )

    p_holm = _holm_adjust(p_raw_list)
    for row, ph in zip(attr_rows, p_holm):
        row["p_holm"] = round(ph, 6)
        row["p_raw"] = round(float(row["p_raw"]), 6)

    cross_target: list[dict[str, Any]] = []
    max_cross_drms = 0.0
    cross_loc_flips = 0
    for prof in PROFILE_ORDER:
        deltas: list[float] = []
        prof_flips = 0
        for arm in ("A10_ccr_v3", "A7Z_zero_residual"):
            t1m = by_tp[("t1_f32", prof, arm)]
            t2m = by_tp[("t2_rt_f32", prof, arm)]
            for s in SEEDS:
                deltas.append(abs(float(t1m[s]["rms_deg"]) - float(t2m[s]["rms_deg"])))
                if bool(t1m[s]["loc"]) != bool(t2m[s]["loc"]):
                    prof_flips += 1
                    cross_loc_flips += 1
        d_arr = np.asarray(deltas, dtype=np.float64)
        max_cross_drms = max(max_cross_drms, float(np.max(d_arr)))
        cross_target.append(
            {
                "profile": prof,
                "n_pairs": len(deltas),
                "loc_flips": prof_flips,
                "median_abs_drms_deg": float(np.median(d_arr)),
                "max_abs_drms_deg": float(np.max(d_arr)),
            }
        )

    _write_csv(OUT_DIR / "e50_episodes.csv", rows)
    _write_csv(OUT_DIR / "e50_summary_table.csv", summary_rows)
    _write_csv(OUT_DIR / "e50_attribution.csv", attr_rows)

    all_finite = all(bool(r["recovered_finite"]) for r in rows)
    t1_up_ok = int(meta["t1_uptime_post_us"]) > int(meta["t1_uptime_pre_us"])
    pre_p = meta["t2_pre"]["procs"].get("ccr_t2_f32", {})
    post_p = meta["t2_post"]["procs"].get("ccr_t2_f32", {})
    min_d = int(post_p.get("min_flt", -1)) - int(pre_p.get("min_flt", 0))
    maj_d = int(post_p.get("maj_flt", -1)) - int(pre_p.get("maj_flt", 0))
    t2_ok = (
        meta["t2_pre"].get("throttled") == "throttled=0x0"
        and meta["t2_post"].get("throttled") == "throttled=0x0"
        and min_d == 0
        and maj_d == 0
    )

    summary = {
        "experiment_id": "E-50",
        "phase": "V4-P7",
        "seal_tag": "v4-pil-freeze",
        "wall_time_s": round(wall_s, 2),
        "total_episodes": len(rows),
        "all_finite": all_finite,
        "cross_target_t1_vs_t2": cross_target,
        "cross_target_loc_flips": cross_loc_flips,
        "cross_target_max_abs_drms_deg": round(max_cross_drms, 8),
        "attribution": attr_rows,
        "summary_table": summary_rows,
        "hardware_health": {
            "t1_uptime_pre_us": int(meta["t1_uptime_pre_us"]),
            "t1_uptime_post_us": int(meta["t1_uptime_post_us"]),
            "t1_zero_iwdg_resets": t1_up_ok,
            "t2_pid_pre": pre_p.get("pid"),
            "t2_pid_post": post_p.get("pid"),
            "t2_minflt_delta": min_d,
            "t2_majflt_delta": maj_d,
            "t2_throttled_pre": meta["t2_pre"].get("throttled"),
            "t2_throttled_post": meta["t2_post"].get("throttled"),
            "t2_temp_post": meta["t2_post"].get("temp"),
            "t2_health_ok": t2_ok,
        },
        "overall_pass": bool(all_finite and cross_loc_flips == 0 and t1_up_ok and t2_ok),
    }
    (OUT_DIR / "e50_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Execute E-50 V4-P7 Sensor/Actuator Realism Study.")
    ap.add_argument("--com", default="COM18")
    ap.add_argument("--baud", type=int, default=921600)
    ap.add_argument("--t2-ip", default=os.environ.get("CCR_T2_ETH_LINKLOCAL_IP", "<RPI_ETH_LINKLOCAL_IP>"))
    ap.add_argument("--ssh-host", default=os.environ.get("CCR_T2_ETH_LINKLOCAL_IP", "<RPI_ETH_LINKLOCAL_IP>"))
    ap.add_argument("--ssh-user", default=os.environ.get("CCR_T2_USER", "<T2_USER>"))
    ap.add_argument("--ssh-pass", default=os.environ.get("CCR_T2_PASS", ""))
    ap.add_argument("--port-f32", type=int, default=55400)
    args = ap.parse_args(argv)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ckpt_dir = OUT_DIR / "_ckpt"
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    manifest = _verify_sealed_manifest()
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    exp_wgt_sha = expected_f32_weights_sha256(NPZ_PATH)

    t0 = time.perf_counter()
    meta_path = ckpt_dir / "hw_meta.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    else:
        tr_t1 = _open_target(
            "t1_f32", com_port=args.com, baud=args.baud, t2_ip=args.t2_ip, port_f32=args.port_f32
        )
        tr_t1.connect()
        try:
            t1_pre = tr_t1.send_hello(seq=1).uptime_us
        finally:
            tr_t1.close()
        t2_pre = _query_t2_status(args.ssh_host, args.ssh_user, args.ssh_pass)
        meta = {"t1_uptime_pre_us": t1_pre, "t2_pre": t2_pre}
        meta_path.write_text(json.dumps(meta), encoding="utf-8")

    rows: list[dict[str, Any]] = []
    for target in TARGETS:
        tgt_id, _, exp_bin = _target_expected(target, manifest)
        for prof in PROFILE_ORDER:
            for idx, seed in enumerate(SEEDS):
                strat = STRATA_5[idx % len(STRATA_5)]
                u = SeedManager(seed).spawn_rng("v4_p7_spec").uniform(0.0, 1.0, size=UNIT_DIM)
                spec = decode_unit_vector(
                    u, region="val", stratum=strat, sample_seed=seed, duration_s=160.0
                ).to_scenario_spec()
                for zr in (False, True):
                    arm = "A7Z_zero_residual" if zr else "A10_ccr_v3"
                    cp = ckpt_dir / f"{target}_{prof}_{seed}_{arm}.json"
                    if cp.exists():
                        rows.append(json.loads(cp.read_text(encoding="utf-8")))
                        continue
                    print(
                        f"[E-50 {target}] {prof} seed={seed} ({strat}) {arm}...",
                        flush=True,
                    )
                    tr = _open_target(
                        target,
                        com_port=args.com,
                        baud=args.baud,
                        t2_ip=args.t2_ip,
                        port_f32=args.port_f32,
                    )
                    tr.connect()
                    try:
                        row = _run_realism_episode(
                            sc_cfg=sc_cfg,
                            spec=spec,
                            seed=seed,
                            stratum=strat,
                            profile_name=prof,
                            target=target,
                            tr=tr,
                            zero_residual=zr,
                            exp_tgt_id=tgt_id,
                            exp_bin_sha=exp_bin,
                            exp_wgt_sha=exp_wgt_sha,
                        )
                    finally:
                        tr.close()
                    cp.write_text(json.dumps(row), encoding="utf-8")
                    rows.append(row)

    tr_t1 = _open_target(
        "t1_f32", com_port=args.com, baud=args.baud, t2_ip=args.t2_ip, port_f32=args.port_f32
    )
    tr_t1.connect()
    try:
        meta["t1_uptime_post_us"] = tr_t1.send_hello(seq=2).uptime_us
    finally:
        tr_t1.close()
    meta["t2_post"] = _query_t2_status(args.ssh_host, args.ssh_user, args.ssh_pass)
    meta_path.write_text(json.dumps(meta), encoding="utf-8")

    wall_s = time.perf_counter() - t0
    summary = _analyze(rows, meta, wall_s)
    print(json.dumps(summary, indent=2))
    return 0 if summary["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
