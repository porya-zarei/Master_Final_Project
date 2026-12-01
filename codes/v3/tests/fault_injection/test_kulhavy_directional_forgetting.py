"""Unit & regression tests for Kulhavy (1987) directional forgetting & A3_v2_estimator."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from adcs.control import build_v3_arm
from adcs.estimation import CapabilityEstimatorConfig, OnlineCapabilityEstimator
from adcs.evaluation import EpisodeRunner
from adcs.faults import build_default_scenario_catalog
from adcs.interfaces import ActuatorCommand, SensorMeasurement
from adcs.utils import load_spacecraft_config

REPO_ROOT = Path(__file__).resolve().parents[2]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"


def _make_collinear_measurement(t_s: float, rw_speeds: np.ndarray) -> SensorMeasurement:
    return SensorMeasurement(
        time_s=t_s,
        gyro_rad_s=np.zeros(3),
        gyro_valid=True,
        star_tracker_q_ib=np.array([1.0, 0.0, 0.0, 0.0]),
        star_tracker_valid=True,
        star_tracker_age_s=0.0,
        mag_body_t=np.array([2e-5, 0.0, 3e-5]),
        mag_valid=True,
        rw_speed_rad_s=rw_speeds.copy(),
        rw_speed_valid=(True, True, True),
    )


def test_kulhavy_directional_forgetting_is_v3_default() -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    cfg = CapabilityEstimatorConfig.from_spacecraft(sc)
    assert cfg.use_kulhavy_directional_forgetting is True
    legacy = CapabilityEstimatorConfig.from_spacecraft(
        sc, use_kulhavy_directional_forgetting=False
    )
    assert legacy.use_kulhavy_directional_forgetting is False


def test_kulhavy_prevents_collinear_healthy_gain_collapse() -> None:
    """Under steady bias cancellation u_eff = -b_true, Kulhavy preserves healthy g_hat."""
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    dt = sc.simulation.control_period_s
    rotor_j = float(sc.reaction_wheels.rotor_inertia_kg_m2)

    est_kul = OnlineCapabilityEstimator(
        sc, CapabilityEstimatorConfig.from_spacecraft(sc, use_kulhavy_directional_forgetting=True)
    )
    est_iso = OnlineCapabilityEstimator(
        sc, CapabilityEstimatorConfig.from_spacecraft(sc, use_kulhavy_directional_forgetting=False)
    )
    est_kul.reset()
    est_iso.reset()

    rng = np.random.default_rng(7)
    u_cmd = np.array([-0.025, 0.0, 0.0], dtype=np.float64)
    b_true = np.array([0.025, 0.0, 0.0], dtype=np.float64)  # g_true = 1.0, tau_true ~= 0
    rw_speeds_k = np.zeros(3, dtype=np.float64)
    rw_speeds_i = np.zeros(3, dtype=np.float64)
    cmd = ActuatorCommand(
        rw_torque_cmd_nm=u_cmd,
        mtq_dipole_cmd_am2=np.zeros(3),
        tau_request_nm=np.zeros(3),
        tau_allocated_nm=np.zeros(3),
    )

    min_g_kul = 1.0
    min_g_iso = 1.0
    for step in range(700):
        t_s = step * dt
        last = None if step == 0 else cmd
        meas_k = _make_collinear_measurement(t_s, rw_speeds_k)
        meas_i = _make_collinear_measurement(t_s, rw_speeds_i)
        out_k = est_kul.estimate(
            time_s=t_s,
            measurement=meas_k,
            last_command=last,
            b_field_body_t=meas_k.mag_body_t,
            dt_s=dt,
        )
        out_i = est_iso.estimate(
            time_s=t_s,
            measurement=meas_i,
            last_command=last,
            b_field_body_t=meas_i.mag_body_t,
            dt_s=dt,
        )
        min_g_kul = min(min_g_kul, out_k.wheels[0].effectiveness_nom)
        min_g_iso = min(min_g_iso, out_i.wheels[0].effectiveness_nom)

        # Tachometer torque-equivalent noise triggers covariance walk under isotropic forgetting
        tau_noise = rng.normal(0.0, 0.004, size=3)
        tau_true = 1.0 * u_cmd + b_true
        delta_w = -((tau_true + tau_noise) * dt / rotor_j)
        rw_speeds_k = rw_speeds_k + delta_w
        rw_speeds_i = rw_speeds_i + delta_w

    assert min_g_kul > 0.85
    assert est_kul._p[0, 0, 0] < 0.25
    assert est_kul._p[0, 0, 0] < est_iso._p[0, 0, 0]
    assert min_g_iso < min_g_kul


def test_a3_v2_estimator_uses_legacy_isotropic_rls_and_diverges_on_s4() -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    cat = build_default_scenario_catalog()
    runner = EpisodeRunner(sc)

    a3_new, ora_new = build_v3_arm("A3_strong_classical", sc)
    a3_v2, ora_v2 = build_v3_arm("A3_v2_estimator", sc)
    assert not ora_new and not ora_v2
    assert getattr(a3_new, "preferred_capability_config", None) is None
    pref_v2 = getattr(a3_v2, "preferred_capability_config", None)
    assert pref_v2 is not None and pref_v2.use_kulhavy_directional_forgetting is False

    ep_new = runner.run_episode(
        a3_new, cat["S4_rw_bias_stiction_test"], seed=220, compute_feasibility_oracle=False
    )
    ep_v2 = runner.run_episode(
        a3_v2, cat["S4_rw_bias_stiction_test"], seed=220, compute_feasibility_oracle=False
    )
    assert ep_new.metrics.rms_attitude_err_deg < ep_v2.metrics.rms_attitude_err_deg
    assert ep_new.metrics.m3_entry_count == 0


def test_a6_oracle_capability_bit_identical_across_rls_flag() -> None:
    """Privileged A6 reads OracleCapabilityEstimator and is invariant to RLS flag."""
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    cat = build_default_scenario_catalog()
    a6, use_ora = build_v3_arm("A6_rl_oracle_gate", sc)
    assert use_ora is True
    # Confirm OracleCapabilityEstimator outputs identical results without reading Online RLS
    r_kul = EpisodeRunner(
        sc,
        capability_config=CapabilityEstimatorConfig.from_spacecraft(
            sc, use_kulhavy_directional_forgetting=True
        ),
    )
    r_iso = EpisodeRunner(
        sc,
        capability_config=CapabilityEstimatorConfig.from_spacecraft(
            sc, use_kulhavy_directional_forgetting=False
        ),
    )
    a6_2, _ = build_v3_arm("A6_rl_oracle_gate", sc)
    ep_k = r_kul.run_episode(
        a6, cat["S4_rw_bias_stiction_test"], seed=220, use_oracle_capability=True
    )
    ep_i = r_iso.run_episode(
        a6_2, cat["S4_rw_bias_stiction_test"], seed=220, use_oracle_capability=True
    )
    assert ep_k.metrics.rms_attitude_err_deg == ep_i.metrics.rms_attitude_err_deg
