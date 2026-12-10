"""Execute E-43 Part C2: Export A10 seed_90001 artifacts and verify 20-ep closed-loop equivalence.

Uses fresh `val` seeds `8500..8519` ONLY (zero locked test/reserve seeds, zero 100..109).
Pass threshold: max |Delta command| <= 1e-9 and max |Delta attitude error| <= 1e-9 deg.
"""

from __future__ import annotations

import json
import os
import sys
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

from adcs.control import V3_DEFAULT_EPS_G_NM, build_v3_arm  # noqa: E402
from adcs.control.reference import NadirReferenceGenerator  # noqa: E402
from adcs.control.residual_rl import TorchMLPResidualPolicy  # noqa: E402
from adcs.deploy import CCRController, DeployMeasurements, export_deploy_artifacts  # noqa: E402
from adcs.estimation import (  # noqa: E402
    CapabilityEstimatorConfig,
    MultiplicativeEKF,
    OnlineCapabilityEstimator,
)
from adcs.faults import UNIT_DIM, FaultInjector, decode_unit_vector  # noqa: E402
from adcs.sensors import SensorSuite  # noqa: E402
from adcs.simulation.fast import FastSimulatorBackend  # noqa: E402
from adcs.utils import SeedManager, load_spacecraft_config  # noqa: E402
from adcs.utils.quaternion import (  # noqa: E402
    quat_error,
    quat_from_axis_angle,
    quat_geodesic_angle,
    quat_multiply,
)
from adcs.utils.seeding import EpisodeSeedBundle  # noqa: E402

E40_CKPT = (
    V3_ROOT
    / "experiments"
    / "E040_p8_kulhavy_retrain_and_fresh_val"
    / "checkpoints"
    / "A10a_clean_obs"
    / "seed_90001"
)
OUT_DIR = V3_ROOT / "experiments" / "E043_pil_readiness" / "c2_equivalence"


def _eval_one_pair(task: tuple[str, int, str]) -> list[dict[str, Any]]:
    strat, seed, npz_str = task
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    pol = TorchMLPResidualPolicy.load(E40_CKPT)
    rng = SeedManager(seed).spawn_rng("e43_c2_equiv")
    u = rng.uniform(0.0, 1.0, size=UNIT_DIM)
    fs = decode_unit_vector(u, region="val", stratum=strat, sample_seed=seed, duration_s=160.0)
    spec = fs.to_scenario_spec()

    out_rows: list[dict[str, Any]] = []
    for zero_res in (False, True):
        arm_name = "A7Z_zero_residual" if zero_res else "A10_ccr_v3"
        ref_ctrl, _ = build_v3_arm(
            arm_name, sc_cfg, None if zero_res else pol, eps_g_nm=V3_DEFAULT_EPS_G_NM
        )
        dep_ctrl = CCRController(npz_str, precision="float64", zero_residual=zero_res)

        sim_r = FastSimulatorBackend(sc_cfg)
        sim_d = FastSimulatorBackend(sc_cfg)
        refgen_r = NadirReferenceGenerator()
        refgen_d = NadirReferenceGenerator()
        sen_r = SensorSuite(None, n_rw=sc_cfg.reaction_wheels.count)
        sen_d = SensorSuite(None, n_rw=sc_cfg.reaction_wheels.count)
        mekf_r = MultiplicativeEKF()
        cap_r = OnlineCapabilityEstimator(
            sc_cfg,
            CapabilityEstimatorConfig.from_spacecraft(
                sc_cfg, use_kulhavy_directional_forgetting=True
            ),
        )
        inj_r = FaultInjector(sc_cfg, spec.events)
        inj_d = FaultInjector(sc_cfg, spec.events)

        seeds = EpisodeSeedBundle.from_episode_seed(seed)
        init_rng = SeedManager(seeds.initial_state_seed).spawn_rng("init")
        nu0 = float(init_rng.uniform(0.0, 360.0))
        st0 = sim_r.reset(true_anomaly_deg_init=nu0)
        ref0 = refgen_r.compute(st0.time_s, st0.position_eci_m, st0.velocity_eci_m_s)
        axis = init_rng.normal(size=3)
        axis = axis / max(float(np.linalg.norm(axis)), 1e-9)
        q_init = quat_multiply(
            ref0.q_ir, quat_from_axis_angle(axis, np.deg2rad(spec.initial_attitude_err_deg))
        )
        w_dir = init_rng.normal(size=3)
        w_dir = w_dir / max(float(np.linalg.norm(w_dir)), 1e-9)
        w_init = ref0.omega_ref_inertial_in_ref_rad_s + w_dir * spec.initial_rate_err_rad_s
        h_init = np.asarray(spec.initial_wheel_momentum_nms, dtype=np.float64)

        tr_r = sim_r.reset(
            q_ib_init=q_init,
            omega_body_init=w_init,
            wheel_momentum_init=h_init,
            true_anomaly_deg_init=nu0,
        )
        tr_d = sim_d.reset(
            q_ib_init=q_init,
            omega_body_init=w_init,
            wheel_momentum_init=h_init,
            true_anomaly_deg_init=nu0,
        )
        refgen_r.reset()
        refgen_d.reset()
        sen_r.reset(seed=seeds.sensor_noise_seed, q_ib_init=q_init)
        sen_d.reset(seed=seeds.sensor_noise_seed, q_ib_init=q_init)
        mekf_r.reset(q_ib_init=q_init, omega_init=w_init, time_s=0.0)
        cap_r.reset()
        ref_ctrl.reset()
        dep_ctrl.reset(q_ib_init=q_init, omega_init=w_init, time_s=0.0)

        dt = sc_cfg.simulation.control_period_s
        n_steps = int(round(spec.duration_s / dt))
        last_cmd_r = None
        max_du_rw = 0.0
        max_du_mtq = 0.0
        max_derr_deg = 0.0
        mode_mismatches = 0

        for _ in range(n_steps):
            af_r, sf_r = inj_r.evaluate(tr_r.time_s)
            af_d, sf_d = inj_d.evaluate(tr_d.time_s)
            sim_r.set_fault_state(af_r)
            sim_d.set_fault_state(af_d)

            m_r = sen_r.measure(tr_r, dt_s=dt, faults=sf_r)
            m_d = sen_d.measure(tr_d, dt_s=dt, faults=sf_d)
            rf_r = refgen_r.compute(tr_r.time_s, tr_r.position_eci_m, tr_r.velocity_eci_m_s)
            rf_d = refgen_d.compute(tr_d.time_s, tr_d.position_eci_m, tr_d.velocity_eci_m_s)

            est_r = mekf_r.update(m_r, dt_s=dt)
            cest_r = cap_r.estimate(
                time_s=tr_r.time_s,
                measurement=m_r,
                last_command=last_cmd_r,
                b_field_body_t=m_r.mag_body_t,
                dt_s=dt,
            )
            out_r = ref_ctrl.compute(
                estimator_out=est_r,
                reference=rf_r,
                capability=cest_r,
                measurement=m_r,
                dt_s=dt,
            )
            dm = DeployMeasurements(
                time_s=m_d.time_s,
                gyro_rad_s=m_d.gyro_rad_s,
                gyro_valid=m_d.gyro_valid,
                st_q_ib=m_d.star_tracker_q_ib,
                st_valid=m_d.star_tracker_valid,
                st_age_s=m_d.star_tracker_age_s,
                mag_body_t=m_d.mag_body_t,
                mag_valid=m_d.mag_valid,
                rw_speed_rad_s=m_d.rw_speed_rad_s,
                rw_speed_valid=m_d.rw_speed_valid,
                ref_q_ir=rf_d.q_ir,
                ref_omega_r=rf_d.omega_ref_inertial_in_ref_rad_s,
            )
            out_d = dep_ctrl.step(dm, dt)

            max_du_rw = max(
                max_du_rw,
                float(np.max(np.abs(out_r.command.rw_torque_cmd_nm - out_d.rw_torque_cmd_nm))),
            )
            max_du_mtq = max(
                max_du_mtq,
                float(np.max(np.abs(out_r.command.mtq_dipole_cmd_am2 - out_d.mtq_dipole_cmd_am2))),
            )
            err_r = float(np.rad2deg(quat_geodesic_angle(quat_error(rf_r.q_ir, tr_r.q_ib))))
            err_d = float(np.rad2deg(quat_geodesic_angle(quat_error(rf_d.q_ir, tr_d.q_ib))))
            max_derr_deg = max(max_derr_deg, abs(err_r - err_d))
            if out_r.mode.value != out_d.mode:
                mode_mismatches += 1

            tr_r = sim_r.step(
                out_r.command.rw_torque_cmd_nm, out_r.command.mtq_dipole_cmd_am2, dt
            ).truth
            tr_d = sim_d.step(out_d.rw_torque_cmd_nm, out_d.mtq_dipole_cmd_am2, dt).truth
            last_cmd_r = out_r.command

        out_rows.append(
            {
                "arm": arm_name,
                "seed": seed,
                "stratum": strat,
                "n_steps": n_steps,
                "max_delta_rw_nm": max_du_rw,
                "max_delta_mtq_am2": max_du_mtq,
                "max_delta_cmd": max(max_du_rw, max_du_mtq),
                "max_delta_att_err_deg": max_derr_deg,
                "mode_mismatches": mode_mismatches,
                "pass_1e_9": bool(max(max_du_rw, max_du_mtq) <= 1e-9 and max_derr_deg <= 1e-9),
            }
        )
    return out_rows


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    export_info = export_deploy_artifacts(ckpt_dir=E40_CKPT)
    npz_path = V3_ROOT / "src" / "adcs" / "deploy" / "artifacts" / "a10_seed90001_actor.npz"

    schedule = [
        ("nominal", 8500),
        ("nominal", 8501),
        ("nominal", 8502),
        ("bias_stiction", 8503),
        ("bias_stiction", 8504),
        ("bias_stiction", 8505),
        ("partial_eff", 8506),
        ("partial_eff", 8507),
        ("partial_eff", 8508),
        ("combined", 8509),
        ("combined", 8510),
        ("combined", 8511),
        ("mismatch", 8512),
        ("mismatch", 8513),
        ("mismatch", 8514),
        ("hard_infeas_probe", 8515),
        ("hard_infeas_probe", 8516),
        ("hard_infeas_probe", 8517),
        ("hard_infeas_probe", 8518),
        ("hard_infeas_probe", 8519),
    ]

    workers = min(10, max(1, (os.cpu_count() or 4) - 2))
    tasks = [(s, sd, str(npz_path)) for s, sd in schedule]
    rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for chunk in ex.map(_eval_one_pair, tasks):
            rows.extend(chunk)

    df = pd.DataFrame(rows).sort_values(["seed", "arm"]).reset_index(drop=True)
    df.to_csv(OUT_DIR / "c2_equivalence.csv", index=False)

    summary = {
        "n_episodes_per_arm": 20,
        "n_total_rollouts": int(len(df)),
        "total_steps_evaluated": int(df["n_steps"].sum()),
        "seed_range": "8500..8519 (val split ONLY)",
        "max_delta_rw_nm": float(df["max_delta_rw_nm"].max()),
        "max_delta_mtq_am2": float(df["max_delta_mtq_am2"].max()),
        "max_delta_cmd": float(df["max_delta_cmd"].max()),
        "max_delta_att_err_deg": float(df["max_delta_att_err_deg"].max()),
        "total_mode_mismatches": int(df["mode_mismatches"].sum()),
        "passed_count": int(df["pass_1e_9"].sum()),
        "all_passed": bool(df["pass_1e_9"].all()),
        "export": export_info,
    }
    (OUT_DIR / "c2_equivalence_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    md_lines = [
        "# E-43 Part C2 — Pure-NumPy Deploy Controller Equivalence & Export",
        "",
        f"- **Exported artifacts:** `{export_info['exported_npz']}` "
        f"(`{export_info['exported_npz_sha256'][:16]}...`), "
        f"`{export_info['exported_onnx']}` "
        f"(IR v{export_info['onnx_ir_version']}, opset {export_info['onnx_opset_version']})",
        f"- **Seeds:** `{summary['seed_range']}` ({summary['n_total_rollouts']} rollouts, "
        f"{summary['total_steps_evaluated']:,} closed-loop steps across "
        "A10_ccr_v3 and A7Z_zero_residual)",
        f"- **Worst `max |Delta command|`:** `{summary['max_delta_cmd']:.3e}` "
        "(threshold `<= 1.0e-9`)",
        f"- **Worst `max |Delta att_err_deg|`:** `{summary['max_delta_att_err_deg']:.3e} deg` "
        "(threshold `<= 1.0e-9 deg`)",
        f"- **Verdict:** **{'PASS' if summary['all_passed'] else 'FAIL'}** "
        f"(`{summary['passed_count']}/{summary['n_total_rollouts']}`, "
        f"`{summary['total_mode_mismatches']}` supervisor mode mismatches)",
        "",
        "| Arm | Episodes | Max `|d_rw_cmd|` (N*m) | Max `|d_mtq_cmd|` (A*m^2) | "
        "Max `|d_att|` (deg) | Mode Mismatches | Pass (`<= 1e-9`) |",
        "|---|---|---|---|---|---|---|",
    ]
    for arm_name, grp in df.groupby("arm", sort=True):
        verdict = "PASS" if grp["pass_1e_9"].all() else "FAIL"
        md_lines.append(
            f"| `{arm_name}` | {len(grp)} | {grp['max_delta_rw_nm'].max():.3e} | "
            f"{grp['max_delta_mtq_am2'].max():.3e} | "
            f"{grp['max_delta_att_err_deg'].max():.3e} | "
            f"{int(grp['mode_mismatches'].sum())} | {verdict} |"
        )
    (OUT_DIR / "c2_equivalence.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "all_passed": summary["all_passed"],
                "max_delta_cmd": summary["max_delta_cmd"],
                "max_delta_att_err_deg": summary["max_delta_att_err_deg"],
                "mode_mismatches": summary["total_mode_mismatches"],
            }
        )
    )
    return 0 if summary["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
