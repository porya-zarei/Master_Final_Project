"""Execute E-45 (V4-P2): T1 NUCLEO-H563ZI Open-Loop Golden Replay (70 eps) & Closed-Loop Smoke (10 eps)."""

from __future__ import annotations

import csv
import json
import shutil
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np

V4_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = V4_ROOT.parents[1]
V3_ROOT = V4_ROOT.parent / "v3"
V3_SRC = V3_ROOT / "src"
for p in (str(REPO_ROOT), str(V3_SRC)):
    if p not in sys.path:
        sys.path.insert(0, str(p))

from adcs.control.reference import NadirReferenceGenerator
from adcs.faults import FaultInjector, decode_unit_vector
from adcs.faults.space import UNIT_DIM, ScenarioSpec
from adcs.sensors import SensorSuite
from adcs.simulation.fast import FastSimulatorBackend
from adcs.utils import SeedManager, SpacecraftConfig, load_spacecraft_config
from adcs.utils.quaternion import quat_from_axis_angle, quat_multiply
from adcs.utils.seeding import EpisodeSeedBundle

from codes.v4.peh import (
    ExternalSilServer,
    SerialCobsTransport,
    UdpTransport,
    expected_f32_weights_sha256,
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
    RUN_MODE_L,
    TGT_T1_STM32H5,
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
from codes.v4.peh.transport import TransportTimeoutError

NPZ_PATH = V3_SRC / "adcs" / "deploy" / "artifacts" / "a10_seed90001_actor.npz"
FLASH_LOG_PATH = V4_ROOT / "experiments" / "E045_t1_bringup_golden" / "flash_verify_log.json"
OUT_DIR = V4_ROOT / "experiments" / "E045_t1_bringup_golden"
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


def _make_e43_golden_spec(idx: int) -> tuple[int, str, bool, ScenarioSpec]:
    seed = 8760 + idx
    strat = STRATA_6[idx % len(STRATA_6)]
    zero_res = idx >= 45
    u = SeedManager(seed).spawn_rng("e43_c4_golden").uniform(0.0, 1.0, size=UNIT_DIM)
    fs = decode_unit_vector(u, region="val", stratum=strat, sample_seed=seed, duration_s=160.0)
    return seed, strat, zero_res, fs.to_scenario_spec()


def _make_v4_dev_spec(seed: int) -> tuple[str, ScenarioSpec]:
    strat = STRATA_5[(seed - 70200) % len(STRATA_5)]
    u = SeedManager(seed).spawn_rng("v4_p2_dev").uniform(0.0, 1.0, size=UNIT_DIM)
    fs = decode_unit_vector(u, region="val", stratum=strat, sample_seed=seed, duration_s=160.0)
    return strat, fs.to_scenario_spec()


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def _replay_one_openloop(
    *,
    tr: SerialCobsTransport,
    host_tr: UdpTransport,
    sc_cfg: SpacecraftConfig,
    spec: ScenarioSpec,
    seed: int,
    stratum: str,
    zero_residual: bool,
    group_label: str,
    seq_start: int,
    clock_hz: int,
    outlier_log: list[dict[str, Any]],
) -> tuple[dict[str, Any], np.ndarray, int]:
    """Generate Host C99 f32 trajectory and stream exact sensor inputs open-loop to T1."""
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
    h_init = np.asarray(spec.initial_wheel_momentum_nms, dtype=np.float64)

    tr_state = sim.reset(
        q_ib_init=q_init,
        omega_body_init=w_init,
        wheel_momentum_init=h_init,
        true_anomaly_deg_init=nu0,
    )
    refgen.reset()
    sen.reset(seed=seeds.sensor_noise_seed, q_ib_init=q_init)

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
    tr.exchange(MSG_CFG_RESET, seq=seq, payload=cfg_pl, flags=cfg_flags)
    seq += 1

    base_flags = cfg_flags | FLAG_STEP_RESP_PAIR

    max_drw = 0.0
    max_dmtq = 0.0
    max_drl = 0.0
    max_dtau_body = 0.0
    max_drho = 0.0
    max_dalpha = 0.0
    max_dgamma = 0.0
    mode_mismatch_steps = 0
    max_consec_mode_mismatch = 0
    cur_consec_mismatch = 0
    max_stack_hwm = 0
    rtts_us: list[float] = []
    cycles_mat = np.zeros((n_steps, 9), dtype=np.uint32)

    for k in range(n_steps):
        t_k = float(tr_state.time_s)
        af, sf = inj.evaluate(t_k)
        sim.set_fault_state(af)
        meas = sen.measure(tr_state, dt_s=dt, faults=sf)
        rf = refgen.compute(t_k, tr_state.position_eci_m, tr_state.velocity_eci_m_s)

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

        pl = pack_sensor_frame(
            host_tx_us=0,
            sim_time_us=round(t_k * 1e6),
            dt_us=dt_us,
            st_age_ms=round(meas.star_tracker_age_s * 1e3),
            valid_flags=valid_flags,
            q_st_meas=meas.star_tracker_q_ib,
            omega_gyro_meas=meas.gyro_rad_s,
            mag_body_meas=meas.mag_body_t,
            rw_speed_meas=meas.rw_speed_rad_s,
            q_ref=rf.q_ir,
            omega_ref=rf.omega_ref_inertial_in_ref_rad_s,
        )
        fr_h, _ = host_tr.exchange(MSG_SENSOR, seq=seq, payload=pl, flags=base_flags)
        fr, rtt_us = tr.exchange(MSG_SENSOR, seq=seq, payload=pl, flags=base_flags)
        seq += 1
        rtts_us.append(rtt_us)

        ref_act, ref_tel = parse_actuator_and_telemetry(fr_h.payload)
        assert ref_tel is not None
        act, tel = parse_actuator_and_telemetry(fr.payload)
        assert tel is not None
        cycles_mat[k, :] = np.asarray(tel.block_time, dtype=np.uint32)
        max_stack_hwm = max(max_stack_hwm, tel.stack_hwm_bytes)

        drw = float(np.max(np.abs(np.asarray(act.rw_torque_cmd) - np.asarray(ref_act.rw_torque_cmd))))
        dmtq = float(np.max(np.abs(np.asarray(act.mtq_dipole_cmd) - np.asarray(ref_act.mtq_dipole_cmd))))
        drl = float(np.max(np.abs(np.asarray(act.tau_rl_gated) - np.asarray(ref_act.tau_rl_gated))))

        b_vec = np.asarray(meas.mag_body_t, dtype=np.float64)
        tau_rw_d = np.asarray(act.rw_torque_cmd, dtype=np.float64) - np.asarray(ref_act.rw_torque_cmd, dtype=np.float64)
        mtq_d = np.asarray(act.mtq_dipole_cmd, dtype=np.float64) - np.asarray(ref_act.mtq_dipole_cmd, dtype=np.float64)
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

        if dmtq > 0.02 or drw > 1e-4 or drl > 1e-4:
            outlier_log.append(
                {
                    "group": group_label,
                    "arm": "A7Z_zero_residual" if zero_residual else "A10_ccr_v3",
                    "seed": seed,
                    "stratum": stratum,
                    "step_k": k,
                    "drw_nm": drw,
                    "dmtq_am2": dmtq,
                    "drl_nm": drl,
                    "dtau_body_nm": dtau_body,
                    "b_norm_t": float(np.linalg.norm(b_vec)),
                }
            )

        if int(act.sup_mode) != int(ref_act.sup_mode):
            mode_mismatch_steps += 1
            cur_consec_mismatch += 1
            max_consec_mode_mismatch = max(max_consec_mode_mismatch, cur_consec_mismatch)
        else:
            cur_consec_mismatch = 0

        tr_state = sim.step(ref_act.rw_torque_cmd, ref_act.mtq_dipole_cmd, dt).truth

    tot_us = cycles_mat[:, 8].astype(np.float64) * (1e6 / float(clock_hz))
    row: dict[str, Any] = {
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
        "max_stack_hwm_bytes": max_stack_hwm,
        "mean_rtt_us": float(np.mean(rtts_us)),
        "p99_rtt_us": float(np.percentile(rtts_us, 99)),
        "med_step_cycles": int(np.median(cycles_mat[:, 8])),
        "max_step_cycles": int(np.max(cycles_mat[:, 8])),
        "med_step_us": float(np.median(tot_us)),
        "max_step_us": float(np.max(tot_us)),
        "pass_pil_tol": bool(
            max_drw <= 1e-4
            and max_drl <= 1e-4
            and (max_dmtq <= 2e-2 or max_dtau_body <= 1e-5)
            and max_consec_mode_mismatch <= 1
        ),
    }
    return row, cycles_mat, seq


def main() -> int:
    t0_wall = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    flash_log = json.loads(FLASH_LOG_PATH.read_text(encoding="utf-8"))
    exp_bin_sha = str(flash_log["bin_sha256"])
    exp_wgt_sha = expected_f32_weights_sha256(NPZ_PATH)
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")

    openloop_rows: list[dict[str, Any]] = []
    outlier_log: list[dict[str, Any]] = []
    all_cycles: list[np.ndarray] = []
    closed_rows: list[dict[str, Any]] = []
    serial_reconnects = 0

    ckpt_dir = OUT_DIR / "_ckpt"
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    ol_tasks: list[tuple[int, int, str, bool, ScenarioSpec, str]] = []
    for idx in range(50):
        seed, strat, zero_res, spec = _make_e43_golden_spec(idx)
        ol_tasks.append((idx, seed, strat, zero_res, spec, "e43_c4_golden"))
    ep_idx = len(ol_tasks)
    for seed in range(70200, 70210):
        strat, spec = _make_v4_dev_spec(seed)
        for zero_res in (False, True):
            ol_tasks.append((ep_idx, seed, strat, zero_res, spec, "v4_p2_dev"))
            ep_idx += 1

    wsl_ip = get_wsl_host_ip("Ubuntu")
    cmd_udp = ["wsl", "-d", "Ubuntu", "bash", "-lc", f"{WSL_BIN} --udp 19135 --any"]

    tr = SerialCobsTransport("COM18", baudrate=921600, timeout_s=2.0)

    def _connect_and_verify_hello(hello_seq: int) -> Any:
        tr.connect()
        hello_rsp = tr.send_hello(seq=hello_seq)
        verify_hello(
            hello_rsp,
            expected_weights_sha=exp_wgt_sha,
            expected_target_id=TGT_T1_STM32H5,
            expected_precision=PREC_FLOAT32,
            expected_binary_sha=exp_bin_sha,
        )
        return hello_rsp

    def _reconnect_after_error(hello_seq: int) -> None:
        nonlocal serial_reconnects
        serial_reconnects += 1
        tr.close()
        time.sleep(1.0)
        _connect_and_verify_hello(hello_seq)

    hello = _connect_and_verify_hello(hello_seq=1)
    try:
        clk_hz = int(hello.clock_hz)
        seq = 100

        with ExternalSilServer(cmd_udp) as srv_host:
            host_tr = UdpTransport(wsl_ip, srv_host.port, timeout_s=2.0)
            host_tr.connect()
            try:
                for idx, seed, strat, zero_res, spec, grp_lbl in ol_tasks:
                    ckpt_json = ckpt_dir / f"ol_{idx:03d}.json"
                    ckpt_npz = ckpt_dir / f"ol_{idx:03d}.npz"
                    if ckpt_json.exists() and ckpt_npz.exists():
                        meta = json.loads(ckpt_json.read_text(encoding="utf-8"))
                        with np.load(ckpt_npz) as zf:
                            cmat = np.asarray(zf["cycles"], dtype=np.uint32)
                        openloop_rows.append(meta["row"])
                        outlier_log.extend(meta.get("outliers", []))
                        all_cycles.append(cmat)
                        seq = max(seq, int(meta["next_seq"]))
                        continue

                    row: dict[str, Any]
                    cmat_ep: np.ndarray
                    ep_outliers: list[dict[str, Any]]
                    for attempt in range(2):
                        ep_outliers = []
                        try:
                            row, cmat_ep, seq = _replay_one_openloop(
                                tr=tr,
                                host_tr=host_tr,
                                sc_cfg=sc_cfg,
                                spec=spec,
                                seed=seed,
                                stratum=strat,
                                zero_residual=zero_res,
                                group_label=grp_lbl,
                                seq_start=seq,
                                clock_hz=clk_hz,
                                outlier_log=ep_outliers,
                            )
                            break
                        except (OSError, TransportTimeoutError):
                            if attempt >= 1:
                                raise
                            _reconnect_after_error(hello_seq=seq + 1000)
                            seq += 2000

                    openloop_rows.append(row)
                    outlier_log.extend(ep_outliers)
                    all_cycles.append(cmat_ep)
                    ckpt_npz_tmp = ckpt_dir / f"ol_{idx:03d}.tmp.npz"
                    np.savez(ckpt_npz_tmp, cycles=cmat_ep)
                    ckpt_npz_tmp.replace(ckpt_npz)
                    ckpt_json.write_text(
                        json.dumps({"next_seq": seq, "row": row, "outliers": ep_outliers}),
                        encoding="utf-8",
                    )
            finally:
                host_tr.close()

        # Re-open cleanly between Part A and Part B
        tr.close()
        time.sleep(0.2)
        seq += 10
        _connect_and_verify_hello(hello_seq=seq)
        seq += 10

        # Part B: Closed-loop Mode L smoke (70200..70204 x A10 + A7Z = 10 eps)
        for seed in range(70200, 70205):
            strat, spec = _make_v4_dev_spec(seed)
            for zero_res in (False, True):
                py_rms, py_pk, py_loc = run_inproc_float32_baseline(
                    sc_cfg=sc_cfg,
                    spec=spec,
                    seed=seed,
                    npz_path=NPZ_PATH,
                    zero_residual=zero_res,
                )
                for attempt in range(2):
                    try:
                        res_t1 = run_pil_episode(
                            sc_cfg=sc_cfg,
                            spec=spec,
                            seed=seed,
                            transport=tr,
                            npz_path=NPZ_PATH,
                            zero_residual=zero_res,
                            run_mode="L",
                            expected_target_id=TGT_T1_STM32H5,
                            expected_precision=PREC_FLOAT32,
                            expected_binary_sha=exp_bin_sha,
                        )
                        break
                    except (OSError, TransportTimeoutError):
                        if attempt >= 1:
                            raise
                        seq += 1000
                        _reconnect_after_error(hello_seq=seq)
                d = asdict(res_t1)
                d["stratum"] = strat
                d["py_f32_rms_deg"] = py_rms
                d["py_f32_peak_deg"] = py_pk
                d["py_loc"] = py_loc
                d["delta_rms_deg"] = abs(res_t1.rms_deg - py_rms)
                d["loc_agree"] = bool(res_t1.loc == py_loc)
                closed_rows.append(d)
    finally:
        tr.close()

    _write_csv(OUT_DIR / "e45_openloop_golden.csv", openloop_rows)
    _write_csv(OUT_DIR / "e45_closedloop_smoke.csv", closed_rows)

    stacked = np.vstack(all_cycles)
    block_rows: list[dict[str, Any]] = []
    for b_idx, b_name in enumerate(BLOCK_NAMES):
        col = stacked[:, b_idx].astype(np.float64)
        med_c = float(np.median(col))
        p95_c = float(np.percentile(col, 95))
        p99_c = float(np.percentile(col, 99))
        max_c = float(np.max(col))
        us_scale = 1e6 / float(clk_hz)
        block_rows.append(
            {
                "block": b_name,
                "samples": int(col.size),
                "median_cycles": round(med_c, 1),
                "p95_cycles": round(p95_c, 1),
                "p99_cycles": round(p99_c, 1),
                "max_cycles": int(max_c),
                "median_us": round(med_c * us_scale, 3),
                "p95_us": round(p95_c * us_scale, 3),
                "p99_us": round(p99_c * us_scale, 3),
                "max_us": round(max_c * us_scale, 3),
                "pct_of_200ms_step": round((max_c * us_scale) / 200_000.0 * 100.0, 4),
            }
        )
    _write_csv(OUT_DIR / "e45_block_timing_dwt.csv", block_rows)

    max_rw_all = max(float(r["max_drw_nm"]) for r in openloop_rows)
    max_mtq_all = max(float(r["max_dmtq_am2"]) for r in openloop_rows)
    max_rl_all = max(float(r["max_drl_nm"]) for r in openloop_rows)
    max_body_all = max(float(r["max_dtau_body_nm"]) for r in openloop_rows)
    max_stack_hwm = max(int(r["max_stack_hwm_bytes"]) for r in openloop_rows)
    all_ol_pass = all(bool(r["pass_pil_tol"]) for r in openloop_rows)
    tot_block = block_rows[-1]
    closed_dr = [float(r["delta_rms_deg"]) for r in closed_rows]
    all_cl_loc = all(bool(r["loc_agree"]) for r in closed_rows)

    openloop_rep: dict[str, Any] = {
        "episodes": len(openloop_rows),
        "total_steps": int(stacked.shape[0]),
        "max_drw_nm": max_rw_all,
        "max_dmtq_am2": max_mtq_all,
        "max_drl_nm": max_rl_all,
        "max_dtau_body_nm": max_body_all,
        "max_drho": max(float(r["max_drho"]) for r in openloop_rows),
        "max_dalpha": max(float(r["max_dalpha"]) for r in openloop_rows),
        "max_dgamma": max(float(r["max_dgamma"]) for r in openloop_rows),
        "total_mode_mismatch_steps": sum(int(r["mode_mismatch_steps"]) for r in openloop_rows),
        "max_consec_mode_mismatch": max(int(r["max_consec_mode_mismatch"]) for r in openloop_rows),
        "outlier_steps_count": len(outlier_log),
        "outliers": outlier_log[:20],
        "pass_all_episodes": all_ol_pass,
    }
    timing_mem_rep: dict[str, Any] = {
        "clock_hz": clk_hz,
        "total_median_cycles": tot_block["median_cycles"],
        "total_p99_cycles": tot_block["p99_cycles"],
        "total_max_cycles": tot_block["max_cycles"],
        "total_median_us": tot_block["median_us"],
        "total_p99_us": tot_block["p99_us"],
        "total_max_us": tot_block["max_us"],
        "pct_of_200ms_step": tot_block["pct_of_200ms_step"],
        "margin_factor_vs_200ms": round(200_000.0 / float(tot_block["max_us"]), 2),
        "pass_p_h2_20pct": bool(int(tot_block["max_cycles"]) <= 10_000_000),
        "stack_reserved_bytes": 16384,
        "stack_hwm_bytes": max_stack_hwm,
        "stack_hwm_pct": round(float(max_stack_hwm) / 16384.0 * 100.0, 2),
        "pass_p_h3_50pct": bool(max_stack_hwm <= 8192),
    }
    closed_rep: dict[str, Any] = {
        "episodes": len(closed_rows),
        "median_delta_rms_deg": float(np.median(closed_dr)),
        "max_delta_rms_deg": float(np.max(closed_dr)),
        "all_loc_agree": all_cl_loc,
        "pass_p_h1": bool(
            float(np.median(closed_dr)) <= 0.002
            and float(np.max(closed_dr)) <= 0.01
            and all_cl_loc
        ),
    }
    summary: dict[str, Any] = {
        "experiment_id": "E-45",
        "phase": "V4-P2",
        "target": "T1_NUCLEO_H563ZI",
        "wall_time_s": round(time.perf_counter() - t0_wall, 2),
        "serial_reconnects": serial_reconnects,
        "flash_verify": {
            "bin_sha256": exp_bin_sha,
            "weights_sha256": exp_wgt_sha,
            "clock_hz": clk_hz,
            "tzen": flash_log["tzen"],
        },
        "openloop_golden": openloop_rep,
        "dwt_timing_and_stack": timing_mem_rep,
        "closedloop_smoke": closed_rep,
    }
    (OUT_DIR / "e45_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    shutil.rmtree(ckpt_dir, ignore_errors=True)

    md = [
        "# E-45 Report — `V4-P2` T1 `NUCLEO-H563ZI` Bring-up & Golden Replay",
        "",
        f"- **Wall Time:** `{summary['wall_time_s']} s` | **Clock:** `{clk_hz / 1e6:.1f} MHz` | **TZEN:** `{flash_log['tzen']['value']}`",
        (
            f"- **Open-Loop Golden (`{openloop_rep['episodes']}` eps, `{openloop_rep['total_steps']}` steps):** "
            f"max `|dRW|={max_rw_all:.3e} N*m`, max `|dMTQ|={max_mtq_all:.3e} A*m^2`, "
            f"max `|dRL|={max_rl_all:.3e} N*m`, max `|dtau_body|={max_body_all:.3e} N*m`, "
            f"PASS=`{all_ol_pass}`"
        ),
        (
            f"- **Measured Target `DWT->CYCCNT` Timing:** med `{tot_block['median_cycles']}` cyc (`{tot_block['median_us']} us`), "
            f"p99 `{tot_block['p99_cycles']}` cyc (`{tot_block['p99_us']} us`), "
            f"max `{tot_block['max_cycles']}` cyc (`{tot_block['max_us']} us` = `{tot_block['pct_of_200ms_step']}%` of `200 ms`, "
            f"`{timing_mem_rep['margin_factor_vs_200ms']}x` margin)"
        ),
        (
            f"- **Stack High-Water Mark (`P-H3`):** `{max_stack_hwm}` / `16384` B (`{timing_mem_rep['stack_hwm_pct']}%`), "
            f"PASS=`{timing_mem_rep['pass_p_h3_50pct']}`"
        ),
        (
            f"- **Closed-Loop Smoke (`{closed_rep['episodes']}` eps):** med `|dRMS|={closed_rep['median_delta_rms_deg']:.3e} deg`, "
            f"max `{closed_rep['max_delta_rms_deg']:.3e} deg`, LoC agree=`{all_cl_loc}`, PASS=`{closed_rep['pass_p_h1']}`"
        ),
    ]
    (OUT_DIR / "e45_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    ok = (
        openloop_rep["pass_all_episodes"]
        and timing_mem_rep["pass_p_h2_20pct"]
        and timing_mem_rep["pass_p_h3_50pct"]
        and closed_rep["pass_p_h1"]
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
