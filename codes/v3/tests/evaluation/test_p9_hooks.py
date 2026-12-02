"""Unit tests for V3-P9 Basilisk fault hooks, delay queue, and H8 quantization (V3-P9)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from adcs.actuators import ActuatorFaultState, MTQFaultParams, RWFaultParams
from adcs.control.classical import StrongClassicalController
from adcs.control.residual_rl import TorchMLPResidualPolicy, quantize_policy_weights
from adcs.control.residual_rl.policy import NumpyMLPWeights
from adcs.evaluation import EpisodeRunner
from adcs.faults import ScenarioSpec
from adcs.sensors import SensorSuite, SensorSuiteConfig
from adcs.simulation.basilisk import (
    BasiliskBackend,
    mrp_bn_to_quat_ib,
    quat_ib_to_mrp_bn,
)
from adcs.simulation.fast import FastSimulatorBackend
from adcs.utils import load_spacecraft_config

REPO_ROOT = Path(__file__).resolve().parents[2]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"


def test_runner_default_kw_bit_identical_and_delay_hook() -> None:
    cfg = load_spacecraft_config(SPACECRAFT_YAML)
    spec = ScenarioSpec(
        scenario_id="p9_unit_nom",
        category="nominal",
        split="val",
        description="short smoke",
        duration_s=10.0,
        initial_attitude_err_deg=15.0,
        initial_rate_err_rad_s=0.01,
    )
    runner = EpisodeRunner(cfg)
    log_a = runner.run_episode(
        StrongClassicalController(cfg),
        spec,
        seed=501,
        v3_window_mode=True,
        compute_feasibility_oracle=False,
    )
    log_b = runner.run_episode(
        StrongClassicalController(cfg),
        spec,
        seed=501,
        v3_window_mode=True,
        compute_feasibility_oracle=False,
        backend="fast",
        control_delay_steps=0,
        rw_lag_scale_mult=1.0,
    )
    assert log_a.metrics.full_rms_attitude_err_deg == log_b.metrics.full_rms_attitude_err_deg
    assert log_a.metrics.rw_effort_nms == log_b.metrics.rw_effort_nms

    log_delayed = runner.run_episode(
        StrongClassicalController(cfg),
        spec,
        seed=501,
        v3_window_mode=True,
        compute_feasibility_oracle=False,
        control_delay_steps=2,
        rw_lag_scale_mult=2.0,
    )
    assert (
        log_delayed.metrics.full_rms_attitude_err_deg != log_a.metrics.full_rms_attitude_err_deg
    )


def test_sensor_quantization_bias_and_policy_precision() -> None:
    cfg = load_spacecraft_config(SPACECRAFT_YAML)
    sim = FastSimulatorBackend(cfg)
    truth = sim.reset()

    s_nom = SensorSuite(SensorSuiteConfig(), n_rw=3)
    s_nom.reset(seed=42, q_ib_init=truth.q_ib)
    m_nom = s_nom.measure(truth, dt_s=0.2)

    s_q = SensorSuite(
        SensorSuiteConfig(
            star_tracker_quant_lsb_rad=1e-3,
            gyro_quant_lsb_rad_s=5e-4,
            rw_speed_quant_lsb_rad_s=0.1,
            mag_quant_lsb_t=1e-6,
            gyro_static_bias_rad_s=(1e-3, 0.0, 0.0),
            star_tracker_static_bias_rad=(2e-3, 0.0, 0.0),
        ),
        n_rw=3,
    )
    s_q.reset(seed=42, q_ib_init=truth.q_ib)
    m_q = s_q.measure(truth, dt_s=0.2)

    assert np.isclose(np.linalg.norm(m_q.star_tracker_q_ib), 1.0, atol=1e-12)
    assert not np.allclose(m_q.gyro_rad_s, m_nom.gyro_rad_s)
    assert not np.allclose(m_q.star_tracker_q_ib, m_nom.star_tracker_q_ib)

    rng = np.random.default_rng(0)
    pol = TorchMLPResidualPolicy(
        NumpyMLPWeights(
            w1=rng.normal(0.0, 0.2, size=(16, 30)),
            b1=rng.normal(0.0, 0.05, size=(16,)),
            w2=rng.normal(0.0, 0.2, size=(16, 16)),
            b2=rng.normal(0.0, 0.05, size=(16,)),
            w_mean=rng.normal(0.0, 0.2, size=(3, 16)),
            b_mean=rng.normal(0.0, 0.01, size=(3,)),
        ),
        action_scale_nm=0.015,
    )
    obs = rng.normal(size=30)
    a64 = quantize_policy_weights(pol, "float64").predict(obs)
    a32 = quantize_policy_weights(pol, "float32").predict(obs)
    a8 = quantize_policy_weights(pol, "int8").predict(obs)
    assert np.allclose(a64, pol.predict(obs), atol=1e-12)
    assert np.allclose(a32, a64, atol=1e-6)
    assert np.all(np.abs(a8 - a64) < 0.05)


def test_basilisk_set_fault_state_with_mock_runtime() -> None:
    cfg = load_spacecraft_config(SPACECRAFT_YAML)

    class _MockRuntime:
        def __init__(self, fast: FastSimulatorBackend) -> None:
            self.fast = fast

        def advance(self, rw_cmd: np.ndarray, mtq_cmd: np.ndarray, dt: float) -> None:
            self.fast.step(rw_cmd, mtq_cmd, dt_s=dt)

        def read_state(self) -> dict[str, Any]:
            st = self.fast.get_truth_state()
            b_eci = self.fast.mag_model.field_eci_t(st.position_eci_m, st.time_s)
            return {
                "time_s": st.time_s,
                "r_eci_m": st.position_eci_m,
                "v_eci_m_s": st.velocity_eci_m_s,
                "sigma_bn": quat_ib_to_mrp_bn(st.q_ib),
                "omega_bn_b": st.omega_body_rad_s,
                "wheel_momentum_nms": st.wheel_momentum_nms,
                "rw_torque_nm": st.rw_torque_achieved_nm,
                "mtq_dipole_am2": st.mtq_dipole_achieved_am2,
                "b_eci_t": b_eci,
                "disturbance_nm": st.disturbance_torque_body_nm,
            }

    def _builder(
        sc_cfg: Any,
        spec: Any,
        sigma0: np.ndarray,
        w0: np.ndarray,
        h0: np.ndarray,
        nu0: float,
    ) -> _MockRuntime:
        del spec
        fast = FastSimulatorBackend(sc_cfg)
        fast.reset(
            q_ib_init=mrp_bn_to_quat_ib(sigma0),
            omega_body_init=w0,
            wheel_momentum_init=h0,
            true_anomaly_deg_init=nu0,
        )
        return _MockRuntime(fast)

    bsk = BasiliskBackend(
        cfg,
        _bsk_modules={"build_runtime": _builder},
        rw_time_constant_override_s=0.2,
    )
    bsk.reset()
    bsk.set_fault_state(
        ActuatorFaultState(
            rw=RWFaultParams.nominal(cfg.reaction_wheels),
            mtq=MTQFaultParams.nominal(cfg.magnetorquers),
        )
    )
    out = bsk.step(np.array([0.01, 0.0, 0.0]), np.zeros(3))
    assert out.truth.time_s > 0.0
