"""C2 deployment extraction, ONNX parity, state serialization, and closed-loop equivalence tests."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

V3_ROOT = Path(__file__).resolve().parents[2]
E40_CKPT = (
    V3_ROOT
    / "experiments"
    / "E040_p8_kulhavy_retrain_and_fresh_val"
    / "checkpoints"
    / "A10a_clean_obs"
    / "seed_90001"
)

import adcs.deploy as deploy_pkg  # noqa: E402
from adcs.control import V3_DEFAULT_EPS_G_NM, build_v3_arm  # noqa: E402
from adcs.control.reference import NadirReferenceGenerator  # noqa: E402
from adcs.control.residual_rl import TorchMLPResidualPolicy  # noqa: E402
from adcs.deploy import (  # noqa: E402
    CCRController,
    DeployMeasurements,
    export_deploy_artifacts,
    parse_onnx_and_eval,
)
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


def _sample_deploy_episode(seed: int, stratum: str) -> tuple[bool, object, object]:
    rng = SeedManager(seed).spawn_rng("e43_c2_equiv")
    u = rng.uniform(0.0, 1.0, size=UNIT_DIM)
    fs = decode_unit_vector(u, region="val", stratum=stratum, sample_seed=seed, duration_s=160.0)
    return True, fs.to_scenario_spec(), fs


def test_deploy_module_is_standalone() -> None:
    """Ensure `adcs.deploy.controller` does not import torch, scipy, or simulation modules."""
    ctrl_src = (V3_ROOT / "src" / "adcs" / "deploy" / "controller.py").read_text(encoding="utf-8")
    for forbidden in ("import torch", "import scipy", "from scipy", "adcs.simulation"):
        assert forbidden not in ctrl_src
    assert hasattr(deploy_pkg, "CCRController")


def test_export_artifacts_and_onnx_parity(tmp_path: Path) -> None:
    """Verify actor export matches sealed SHA-256 and ONNX protobuf executes identically."""
    info = export_deploy_artifacts(ckpt_dir=E40_CKPT, out_dir=tmp_path)
    assert info["onnx_ir_version"] == 8
    assert info["onnx_opset_version"] == 17
    assert info["onnx_ops"] == ["Gemm", "Relu", "Gemm", "Relu", "Gemm", "Tanh"]
    assert info["onnx_float32_selfcheck_max_abs_diff"] <= 1e-6

    onnx_bytes = (tmp_path / "a10_seed90001_actor.onnx").read_bytes()
    rng = np.random.default_rng(8500)
    obs = rng.uniform(-1.5, 1.5, size=(30,)).astype(np.float64)
    decoded = parse_onnx_and_eval(onnx_bytes, obs)
    ctrl_f32 = CCRController(tmp_path / "a10_seed90001_actor.npz", precision="float32")
    y_ctrl = ctrl_f32._forward_actor(obs)
    assert np.max(np.abs(decoded["action_norm"] - y_ctrl)) <= 1e-6


def test_state_serialization_roundtrip(tmp_path: Path) -> None:
    """State JSON round-trip preserves bit-identical trajectory on restart."""
    export_deploy_artifacts(ckpt_dir=E40_CKPT, out_dir=tmp_path)
    npz_path = tmp_path / "a10_seed90001_actor.npz"
    c1 = CCRController(npz_path, precision="float64")
    c2 = CCRController(npz_path, precision="float64")

    q0 = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float64)
    w0 = np.array([0.002, -0.001, 0.0015], dtype=np.float64)
    c1.reset(q_ib_init=q0, omega_init=w0, time_s=0.0)

    rng = np.random.default_rng(8501)
    for k in range(30):
        m = DeployMeasurements(
            time_s=0.2 * k,
            gyro_rad_s=w0 + rng.normal(0.0, 1e-4, size=3),
            gyro_valid=True,
            st_q_ib=q0,
            st_valid=True,
            st_age_s=0.0,
            mag_body_t=np.array([2e-5, -1e-5, 3e-5]),
            mag_valid=True,
            rw_speed_rad_s=np.array([10.0, -5.0, 2.0]) + 0.1 * k,
            rw_speed_valid=(True, True, True),
            ref_q_ir=np.array([1.0, 0.0, 0.0, 0.0]),
            ref_omega_r=np.array([0.0, -0.00108, 0.0]),
        )
        out1 = c1.step(m, 0.2)
        if k == 14:
            blob = json.dumps(c1.get_state())
            c2.reset(q_ib_init=q0, omega_init=w0, time_s=0.0)
            c2.set_state(json.loads(blob))
        elif k > 14:
            out2 = c2.step(m, 0.2)
            assert np.array_equal(out1.rw_torque_cmd_nm, out2.rw_torque_cmd_nm)
            assert np.array_equal(out1.mtq_dipole_cmd_am2, out2.mtq_dipole_cmd_am2)
            assert out1.mode_code == out2.mode_code


def test_closed_loop_equivalence_a10_and_a7z() -> None:
    """Verify <= 1e-9 command & attitude-error parity on dev val trajectories (seeds 8500..8504)."""
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    pol = TorchMLPResidualPolicy.load(E40_CKPT)
    artifacts_dir = V3_ROOT / "src" / "adcs" / "deploy" / "artifacts"
    if not (artifacts_dir / "a10_seed90001_actor.npz").exists():
        export_deploy_artifacts(ckpt_dir=E40_CKPT, out_dir=artifacts_dir)
    npz_path = artifacts_dir / "a10_seed90001_actor.npz"

    strata = ("nominal", "bias_stiction", "partial_eff", "combined", "hard_infeas_probe")
    for idx, strat in enumerate(strata):
        seed = 8500 + idx
        _, spec, _ = _sample_deploy_episode(seed, strat)
        for zero_res in (False, True):
            arm_name = "A7Z_zero_residual" if zero_res else "A10_ccr_v3"
            ref_ctrl, _ = build_v3_arm(
                arm_name, sc_cfg, None if zero_res else pol, eps_g_nm=V3_DEFAULT_EPS_G_NM
            )
            dep_ctrl = CCRController(npz_path, precision="float64", zero_residual=zero_res)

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
            max_du = 0.0
            max_derr = 0.0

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
                    estimator_out=est_r, reference=rf_r, capability=cest_r, measurement=m_r, dt_s=dt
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

                max_du = max(
                    max_du,
                    float(np.max(np.abs(out_r.command.rw_torque_cmd_nm - out_d.rw_torque_cmd_nm))),
                    float(
                        np.max(np.abs(out_r.command.mtq_dipole_cmd_am2 - out_d.mtq_dipole_cmd_am2))
                    ),
                )
                err_r = float(np.rad2deg(quat_geodesic_angle(quat_error(rf_r.q_ir, tr_r.q_ib))))
                err_d = float(np.rad2deg(quat_geodesic_angle(quat_error(rf_d.q_ir, tr_d.q_ib))))
                max_derr = max(max_derr, abs(err_r - err_d))

                tr_r = sim_r.step(
                    out_r.command.rw_torque_cmd_nm, out_r.command.mtq_dipole_cmd_am2, dt
                ).truth
                tr_d = sim_d.step(out_d.rw_torque_cmd_nm, out_d.mtq_dipole_cmd_am2, dt).truth
                last_cmd_r = out_r.command

            assert max_du <= 1e-9, f"{arm_name} seed={seed} max_du={max_du}"
            assert max_derr <= 1e-9, f"{arm_name} seed={seed} max_derr={max_derr}"
