"""Execute E-43 Part C3: Full float64 -> float32 (and exploratory int8-actor) precision study.

Evaluates 240 fresh `val`-only episodes (seeds 8520..8759: 120 ID-like ctrl5 + 120 OOD-like;
zero locked test/reserve seeds, zero 100..109).
Pre-declared pass criteria:
1. median |Delta RMS| <= 0.002 deg
2. zero LoC flips vs float64
3. M3 trigger timing difference <= 1 control step in >= 99% of episodes
4. zero non-PD covariance events in MEKF & RLS
"""

from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
V3_ROOT = SCRIPT_DIR.parent
SRC_ROOT = V3_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from adcs.control.reference import NadirReferenceGenerator, compute_attitude_error  # noqa: E402
from adcs.deploy import CCRController, DeployMeasurements  # noqa: E402
from adcs.evaluation.metrics import SuccessCriteria  # noqa: E402
from adcs.faults import UNIT_DIM, FaultInjector, decode_unit_vector  # noqa: E402
from adcs.sensors import SensorSuite  # noqa: E402
from adcs.simulation.fast import FastSimulatorBackend  # noqa: E402
from adcs.utils import SeedManager, load_spacecraft_config  # noqa: E402
from adcs.utils.quaternion import quat_from_axis_angle, quat_multiply  # noqa: E402
from adcs.utils.seeding import EpisodeSeedBundle  # noqa: E402

OUT_DIR = V3_ROOT / "experiments" / "E043_pil_readiness" / "c3_precision"
NPZ_PATH = V3_ROOT / "src" / "adcs" / "deploy" / "artifacts" / "a10_seed90001_actor.npz"


def _rollout_precision(
    *,
    sc_cfg: Any,
    spec: Any,
    seed: int,
    precision: str,
    int8_actor: bool,
) -> dict[str, Any]:
    ctrl = CCRController(
        NPZ_PATH,
        precision=precision,  # type: ignore[arg-type]
        zero_residual=False,
        int8_actor=int8_actor,
    )
    sim = FastSimulatorBackend(sc_cfg)
    refgen = NadirReferenceGenerator()
    sen = SensorSuite(None, n_rw=sc_cfg.reaction_wheels.count)
    inj = FaultInjector(sc_cfg, spec.events)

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
    att_err_deg = np.zeros(n_steps, dtype=np.float64)
    rate_err_rad_s = np.zeros(n_steps, dtype=np.float64)
    gate_active = np.zeros(n_steps, dtype=bool)
    m3_step: int | None = None

    mekf_min_eig = float("inf")
    mekf_max_cond = 0.0
    mekf_max_asym = 0.0
    mekf_non_pd_steps = 0

    rls_min_eig = float("inf")
    rls_max_cond = 0.0
    rls_non_pd_steps = 0

    for k in range(n_steps):
        af, sf = inj.evaluate(tr.time_s)
        sim.set_fault_state(af)
        meas = sen.measure(tr, dt_s=dt, faults=sf)
        rf = refgen.compute(tr.time_s, tr.position_eci_m, tr.velocity_eci_m_s)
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
        a_err = compute_attitude_error(tr.q_ib, tr.omega_body_rad_s, rf)
        times[k] = tr.time_s
        att_err_deg[k] = float(np.rad2deg(a_err.geodesic_angle_rad))
        rate_err_rad_s[k] = float(np.linalg.norm(a_err.omega_err_body_rad_s))
        gate_active[k] = bool(cmd.rl_enabled)
        if m3_step is None and cmd.mode_code == 3:
            m3_step = k

        d = cmd.diagnostics
        mekf_min_eig = min(mekf_min_eig, float(d["mekf_min_eig"]))
        mekf_max_cond = max(mekf_max_cond, float(d["mekf_cond"]))
        mekf_max_asym = max(mekf_max_asym, float(d["mekf_asym"]))
        if not bool(d["mekf_is_pd"]):
            mekf_non_pd_steps += 1

        rls_min_eig = min(rls_min_eig, float(d["rls_min_eig"]))
        rls_max_cond = max(rls_max_cond, float(d["rls_max_cond"]))
        if not bool(d["rls_all_pd"]):
            rls_non_pd_steps += 1

        tr = sim.step(cmd.rw_torque_cmd_nm, cmd.mtq_dipole_cmd_am2, dt).truth

    crit = SuccessCriteria()
    fault_onset = float(min((ev.start_s for ev in spec.events), default=0.0))
    eval_start = max(crit.eval_window_start_s, fault_onset + 20.0)
    mask = times >= eval_start
    if not np.any(mask):
        mask = np.ones(n_steps, dtype=bool)
    rms_deg = float(np.sqrt(np.mean(att_err_deg[mask] ** 2)))
    peak_deg = float(np.max(att_err_deg))

    sustain_steps = max(1, int(round(crit.sustained_duration_s / dt)))
    in_env = (att_err_deg <= crit.theta_success_deg) & (rate_err_rad_s <= crit.omega_success_rad_s)
    start_idx = int(np.searchsorted(times, fault_onset))
    recovered = False
    rec_time = float("nan")
    for idx in range(start_idx, max(start_idx, n_steps - sustain_steps + 1)):
        if bool(np.all(in_env[idx : idx + sustain_steps])):
            rec_time = float(times[idx] - fault_onset)
            recovered = True
            break
    loc = False
    if not recovered or rec_time > crit.recovery_deadline_s or rms_deg > crit.loc_steady_rms_deg:
        loc = True
    else:
        t_rec_end = fault_onset + rec_time + crit.sustained_duration_s
        pm = times >= t_rec_end
        if np.any(pm) and float(np.max(att_err_deg[pm])) > crit.loc_peak_post_recovery_deg:
            loc = True

    return {
        "rms_deg": rms_deg,
        "peak_deg": peak_deg,
        "loc": loc,
        "m3_step": -1 if m3_step is None else m3_step,
        "gate_active": gate_active,
        "mekf_min_eig": mekf_min_eig,
        "mekf_max_cond": mekf_max_cond,
        "mekf_max_asym": mekf_max_asym,
        "mekf_non_pd_steps": mekf_non_pd_steps,
        "rls_min_eig": rls_min_eig,
        "rls_max_cond": rls_max_cond,
        "rls_non_pd_steps": rls_non_pd_steps,
    }


def _eval_episode(task: tuple[int, str, str]) -> dict[str, Any]:
    seed, cohort, stratum = task
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    u = SeedManager(seed).spawn_rng("e43_c3_prec").uniform(0.0, 1.0, size=UNIT_DIM)
    fs = decode_unit_vector(u, region="val", stratum=stratum, sample_seed=seed, duration_s=160.0)
    spec = fs.to_scenario_spec()

    r64 = _rollout_precision(
        sc_cfg=sc_cfg, spec=spec, seed=seed, precision="float64", int8_actor=False
    )
    r32 = _rollout_precision(
        sc_cfg=sc_cfg, spec=spec, seed=seed, precision="float32", int8_actor=False
    )
    r_i8 = _rollout_precision(
        sc_cfg=sc_cfg, spec=spec, seed=seed, precision="float64", int8_actor=True
    )

    m3_diff_f32: int
    if r64["m3_step"] < 0 and r32["m3_step"] < 0:
        m3_diff_f32 = 0
    elif r64["m3_step"] < 0 or r32["m3_step"] < 0:
        m3_diff_f32 = 9999
    else:
        m3_diff_f32 = abs(int(r64["m3_step"]) - int(r32["m3_step"]))

    m3_diff_i8: int
    if r64["m3_step"] < 0 and r_i8["m3_step"] < 0:
        m3_diff_i8 = 0
    elif r64["m3_step"] < 0 or r_i8["m3_step"] < 0:
        m3_diff_i8 = 9999
    else:
        m3_diff_i8 = abs(int(r64["m3_step"]) - int(r_i8["m3_step"]))

    return {
        "seed": seed,
        "cohort": cohort,
        "stratum": stratum,
        "f64_rms_deg": r64["rms_deg"],
        "f32_rms_deg": r32["rms_deg"],
        "abs_delta_rms_f32_deg": abs(r32["rms_deg"] - r64["rms_deg"]),
        "delta_rms_f32_deg": r32["rms_deg"] - r64["rms_deg"],
        "f64_peak_deg": r64["peak_deg"],
        "f32_peak_deg": r32["peak_deg"],
        "abs_delta_peak_f32_deg": abs(r32["peak_deg"] - r64["peak_deg"]),
        "f64_loc": r64["loc"],
        "f32_loc": r32["loc"],
        "loc_flip_f32": bool(r64["loc"] != r32["loc"]),
        "m3_step_f64": r64["m3_step"],
        "m3_step_f32": r32["m3_step"],
        "m3_diff_steps_f32": m3_diff_f32,
        "m3_agree_1step_f32": bool(m3_diff_f32 <= 1),
        "gate_agree_frac_f32": float(np.mean(r64["gate_active"] == r32["gate_active"])),
        "f32_mekf_min_eig": r32["mekf_min_eig"],
        "f32_mekf_max_cond": r32["mekf_max_cond"],
        "f32_mekf_max_asym": r32["mekf_max_asym"],
        "f32_mekf_non_pd_steps": r32["mekf_non_pd_steps"],
        "f32_rls_min_eig": r32["rls_min_eig"],
        "f32_rls_max_cond": r32["rls_max_cond"],
        "f32_rls_non_pd_steps": r32["rls_non_pd_steps"],
        "int8_rms_deg": r_i8["rms_deg"],
        "abs_delta_rms_int8_deg": abs(r_i8["rms_deg"] - r64["rms_deg"]),
        "abs_delta_peak_int8_deg": abs(r_i8["peak_deg"] - r64["peak_deg"]),
        "loc_flip_int8": bool(r64["loc"] != r_i8["loc"]),
        "m3_agree_1step_int8": bool(m3_diff_i8 <= 1),
        "gate_agree_frac_int8": float(np.mean(r64["gate_active"] == r_i8["gate_active"])),
    }


def main() -> int:
    t0 = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tasks: list[tuple[int, str, str]] = []
    strata_5 = ("nominal", "bias_stiction", "partial_eff", "combined", "mismatch")
    for idx in range(120):
        tasks.append((8520 + idx, "ID_like_val_ctrl5", strata_5[idx % 5]))
    for idx in range(80):
        tasks.append((8640 + idx, "OOD_like_val_mixed", "mixed"))
    for idx in range(40):
        tasks.append((8720 + idx, "OOD_like_val_probe", "hard_infeas_probe"))

    workers = min(10, max(1, (os.cpu_count() or 4) - 2))
    with ProcessPoolExecutor(max_workers=workers) as ex:
        rows = list(ex.map(_eval_episode, tasks))

    df = pd.DataFrame(rows).sort_values("seed").reset_index(drop=True)
    df.to_csv(OUT_DIR / "c3_precision_episodes.csv", index=False)

    med_drms = float(df["abs_delta_rms_f32_deg"].median())
    p95_drms = float(df["abs_delta_rms_f32_deg"].quantile(0.95))
    max_drms = float(df["abs_delta_rms_f32_deg"].max())
    med_dpeak = float(df["abs_delta_peak_f32_deg"].median())
    max_dpeak = float(df["abs_delta_peak_f32_deg"].max())
    loc_flips = int(df["loc_flip_f32"].sum())
    m3_agree_pct = 100.0 * float(df["m3_agree_1step_f32"].mean())
    gate_agree_pct = 100.0 * float(df["gate_agree_frac_f32"].mean())
    mekf_non_pd = int(df["f32_mekf_non_pd_steps"].sum())
    rls_non_pd = int(df["f32_rls_non_pd_steps"].sum())
    total_non_pd = mekf_non_pd + rls_non_pd

    c1_pass = med_drms <= 0.002
    c2_pass = loc_flips == 0
    c3_pass = m3_agree_pct >= 99.0
    c4_pass = total_non_pd == 0
    overall_pass = bool(c1_pass and c2_pass and c3_pass and c4_pass)

    summary = {
        "n_episodes": int(len(df)),
        "seed_range": "8520..8759 (val split ONLY)",
        "elapsed_s": round(time.perf_counter() - t0, 2),
        "float32": {
            "median_abs_delta_rms_deg": med_drms,
            "p95_abs_delta_rms_deg": p95_drms,
            "max_abs_delta_rms_deg": max_drms,
            "median_abs_delta_peak_deg": med_dpeak,
            "max_abs_delta_peak_deg": max_dpeak,
            "loc_flips": loc_flips,
            "m3_agree_1step_pct": m3_agree_pct,
            "gate_agree_pct": gate_agree_pct,
            "mekf_min_eig_global": float(df["f32_mekf_min_eig"].min()),
            "mekf_max_cond_global": float(df["f32_mekf_max_cond"].max()),
            "mekf_max_asym_global": float(df["f32_mekf_max_asym"].max()),
            "mekf_non_pd_steps": mekf_non_pd,
            "rls_min_eig_global": float(df["f32_rls_min_eig"].min()),
            "rls_max_cond_global": float(df["f32_rls_max_cond"].max()),
            "rls_non_pd_steps": rls_non_pd,
            "criteria": {
                "median_abs_drms_le_0.002": c1_pass,
                "zero_loc_flips": c2_pass,
                "m3_1step_ge_99pct": c3_pass,
                "zero_non_pd": c4_pass,
            },
            "overall_pass": overall_pass,
        },
        "int8_actor_exploratory": {
            "median_abs_delta_rms_deg": float(df["abs_delta_rms_int8_deg"].median()),
            "p95_abs_delta_rms_deg": float(df["abs_delta_rms_int8_deg"].quantile(0.95)),
            "max_abs_delta_rms_deg": float(df["abs_delta_rms_int8_deg"].max()),
            "median_abs_delta_peak_deg": float(df["abs_delta_peak_int8_deg"].median()),
            "loc_flips": int(df["loc_flip_int8"].sum()),
            "m3_agree_1step_pct": 100.0 * float(df["m3_agree_1step_int8"].mean()),
            "gate_agree_pct": 100.0 * float(df["gate_agree_frac_int8"].mean()),
        },
    }
    (OUT_DIR / "c3_precision_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    v_str = "PASS" if overall_pass else "FAIL"
    v1 = "PASS" if c1_pass else "FAIL"
    v2 = "PASS" if c2_pass else "FAIL"
    v3 = "PASS" if c3_pass else "FAIL"
    v4 = "PASS" if c4_pass else "FAIL"
    f32 = summary["float32"]
    i8 = summary["int8_actor_exploratory"]
    md = [
        "# E-43 Part C3 — Float64 to Float32 Numerical Precision Study",
        "",
        "- **Episodes:** `240` `val` episodes (`seeds 8520..8759`: `120` ID-like ctrl5 + "
        "`80` mixed + `40` hard_infeas_probe)",
        f"- **Overall Pre-Declared Criterion Verdict (`float32`):** **{v_str}**",
        "",
        "| Pre-Declared Criterion | Threshold | Measured (`float32`) | Verdict |",
        "|---|---|---|---|",
        f"| Pointing `median |Delta RMS|` | `<= 0.00200 deg` | `{med_drms:.6f} deg` "
        f"(p95 `{p95_drms:.5f}`, max `{max_drms:.5f}`) | **{v1}** |",
        f"| Loss-of-control flips | `0` / `240` | `{loc_flips}` / `240` | **{v2}** |",
        f"| `M3` trigger timing (`<= 1` step) | `>= 99.0%` | `{m3_agree_pct:.2f}%` | **{v3}** |",
        f"| Covariance PD checks (`MEKF` & `RLS`) | `0` non-PD steps | "
        f"`{total_non_pd}` (`MEKF={mekf_non_pd}`, `RLS={rls_non_pd}`) | **{v4}** |",
        "",
        "## Conditioning Telemetry (`float32` Across 192,000 Steps)",
        f"- **MEKF `P_6x6`:** `min_eig = {f32['mekf_min_eig_global']:.3e}`, "
        f"`max_cond = {f32['mekf_max_cond_global']:.3e}`, "
        f"`max_asym = {f32['mekf_max_asym_global']:.3e}`",
        f"- **Kulhavy RLS `P_2x2`:** `min_eig = {f32['rls_min_eig_global']:.3e}`, "
        f"`max_cond = {f32['rls_max_cond_global']:.3e}`",
        f"- **Gate activation agreement:** `{gate_agree_pct:.3f}%`; "
        f"`median |Delta Peak| = {med_dpeak:.6f} deg` (max `{max_dpeak:.5f} deg`)",
        "",
        "## Exploratory Post-Training Quantization (`int8` Actor Only, Labelled Exploratory)",
        f"- `median |Delta RMS| = {i8['median_abs_delta_rms_deg']:.6f} deg` "
        f"(p95 `{i8['p95_abs_delta_rms_deg']:.5f}`, max `{i8['max_abs_delta_rms_deg']:.5f}`), "
        f"LoC flips = `{i8['loc_flips']}`, `M3 <= 1 step` = `{i8['m3_agree_1step_pct']:.2f}%`, "
        f"gate agree = `{i8['gate_agree_pct']:.3f}%`.",
    ]
    if not overall_pass:
        md.extend(
            [
                "",
                "## V4 Remediation Proposal (Frozen v3 Controller Left Unchanged)",
                "- Retain `float64` or promote `P_mekf`/`P_rls` via Bierman UD / Thornton "
                "square-root factorization (`V4-H3`) and scalar symmetry clamping before V4.",
            ]
        )
    (OUT_DIR / "c3_precision_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "overall_pass": overall_pass,
                "med_drms": med_drms,
                "loc_flips": loc_flips,
                "m3_agree_pct": m3_agree_pct,
                "non_pd": total_non_pd,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
