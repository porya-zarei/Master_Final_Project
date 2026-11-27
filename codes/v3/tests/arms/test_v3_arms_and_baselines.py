"""V3-P5 invariant & unit tests covering all 17 v3 arms, A8_aftc, A9_rl_rta, and v3 M3 fix."""

from __future__ import annotations

import inspect
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from adcs.control import (
    V3_ARM_SPECS,
    V3_DEFAULT_EPS_G_NM,
    build_v3_arm,
    default_v3_supervisor_config,
)
from adcs.control.classical import AdaptiveSlidingModeFTC
from adcs.control.residual_rl import CCRControllerConfig, ZeroResidualPolicy
from adcs.control.safety import CBFQPFilter, GateConfig, RTAConfig, RTAController
from adcs.control.supervisor import (
    ControlValiditySupervisor,
    FaultSymptomExtractor,
    SupervisorConfig,
)
from adcs.estimation.capability import OracleCapabilityEstimator
from adcs.evaluation import EpisodeRunner
from adcs.evaluation.feasibility import (
    FeasibilityLabel,
    FeasibilityReport,
    PhysicalFeasibilityOracle,
)
from adcs.faults import build_default_scenario_catalog
from adcs.interfaces.types import (
    ActuatorCapabilityState,
    EstimatorOutput,
    FloatArray,
    MTQCapability,
    WheelCapability,
)
from adcs.utils import load_spacecraft_config

REPO_ROOT = Path(__file__).resolve().parents[2]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"


class _ConstantResidualPolicy:
    def __init__(self, action: tuple[float, float, float]) -> None:
        self._action = np.asarray(action, dtype=np.float64)

    def predict(self, obs: FloatArray, *, deterministic: bool = True) -> FloatArray:
        del obs, deterministic
        return self._action.copy()


def _make_est(*, gamma_obs: float = 0.95, valid: bool = True) -> EstimatorOutput:
    return EstimatorOutput(
        time_s=10.0,
        q_ib_est=np.array([1.0, 0.0, 0.0, 0.0]),
        omega_body_est_rad_s=np.array([0.01, -0.005, 0.002]),
        gyro_bias_est_rad_s=np.zeros(3),
        attitude_cov_rad2=np.eye(3) * 1e-6,
        rate_cov_rad2_s2=np.eye(3) * 1e-7,
        attitude_std_rad=np.full(3, 1e-3),
        rate_std_rad_s=np.full(3, 3e-4),
        gamma_obs=gamma_obs,
        sensor_status={"gyro": True, "star_tracker": True, "magnetometer": True},
        data_age_s=0.2,
        valid=valid,
    )


def _make_cap(
    *,
    effs: tuple[float, float, float] = (1.0, 1.0, 1.0),
    h_w: tuple[float, float, float] = (0.0, 0.0, 0.0),
    valid: bool = True,
    stale: bool = False,
) -> ActuatorCapabilityState:
    wheels = tuple(
        WheelCapability(
            axis_body=np.eye(3)[:, i],
            effectiveness_nom=effs[i],
            effectiveness_min=effs[i],
            effectiveness_max=effs[i],
            bias_est_nm=0.0,
            bias_bound_nm=0.0,
            torque_limit_nm=0.15,
            momentum_limit_nms=6.0,
            current_momentum_nms=h_w[i],
            available_pos_torque_nm=0.15 * effs[i],
            available_neg_torque_nm=0.15 * effs[i],
            saturated_torque=False,
            saturated_momentum=False,
            confidence=0.95,
            valid=valid,
        )
        for i in range(3)
    )
    mtqs = tuple(
        MTQCapability(
            axis_body=np.eye(3)[:, i],
            effectiveness_nom=1.0,
            effectiveness_min=0.9,
            effectiveness_max=1.0,
            dipole_limit_am2=2.0,
            instantaneous_torque_vector_nm=np.full(3, 1e-5),
            confidence=0.9,
            valid=valid,
        )
        for i in range(3)
    )
    return ActuatorCapabilityState(
        time_s=10.0,
        wheels=wheels,
        mtqs=mtqs,
        nominal_support_xyz=np.full(3, 0.15),
        conservative_support_xyz=np.asarray(effs) * 0.15,
        directional_margin_xyz=np.asarray(effs, dtype=np.float64),
        effective_rank=3,
        confidence=0.95,
        is_oracle=False,
        stale=stale,
        valid=valid,
    )


def test_all_v3_arms_instantiate_and_run_cleanly() -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    short_s0 = replace(build_default_scenario_catalog()["S0_nominal_val"], duration_s=20.0)
    runner = EpisodeRunner(sc)
    assert len(V3_ARM_SPECS) == 20

    for arm_id, spec in V3_ARM_SPECS.items():
        pol = ZeroResidualPolicy() if spec.requires_policy else None
        ctrl, use_ora = build_v3_arm(arm_id, sc, pol, random_seed=11)
        assert use_ora is spec.use_oracle_capability
        log = runner.run_episode(
            ctrl,
            short_s0,
            seed=0,
            use_oracle_capability=use_ora,
            compute_feasibility_oracle=False,
        )
        assert np.isfinite(log.metrics.rms_attitude_err_deg)
        assert log.metrics.failure_reason != "non_finite_state"


@pytest.mark.parametrize("scenario_id", ["S0_nominal_val", "S4_rw_bias_stiction_test"])
def test_a7z_v3_bit_identical_to_a3(scenario_id: str) -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    scenario = build_default_scenario_catalog()[scenario_id]
    runner = EpisodeRunner(sc)

    a3, _ = build_v3_arm("A3_strong_classical", sc)
    a7z, _ = build_v3_arm("A7Z_zero_residual", sc)

    log_a3 = runner.run_episode(a3, scenario, seed=200, record_trace=True)
    log_a7z = runner.run_episode(a7z, scenario, seed=200, record_trace=True)

    assert len(log_a3.steps) == len(log_a7z.steps) > 0
    assert log_a7z.metrics.mean_rl_torque_nm == 0.0
    for s3, sz in zip(log_a3.steps, log_a7z.steps, strict=True):
        assert abs(sz.att_err_deg - s3.att_err_deg) <= 1e-15
        np.testing.assert_allclose(sz.rw_torque_cmd_nm, s3.rw_torque_cmd_nm, atol=1e-15, rtol=0.0)
        np.testing.assert_allclose(
            sz.mtq_dipole_cmd_am2, s3.mtq_dipole_cmd_am2, atol=1e-15, rtol=0.0
        )
        np.testing.assert_array_equal(sz.tau_rl_gated_nm, np.zeros(3, dtype=np.float64))


def test_a7r_v3_never_exceeds_gate_bound_and_zero_in_m3() -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    catalog = build_default_scenario_catalog()
    runner = EpisodeRunner(sc)
    ctrl, _ = build_v3_arm("A7R_random_residual", sc, eps_g_nm=0.06, random_seed=123)

    for sid in ("S4_rw_bias_stiction_test", "S2_rw1_stuck_torque_test"):
        log = runner.run_episode(ctrl, catalog[sid], seed=200, record_trace=True)
        for st in log.steps:
            gnorm = float(np.linalg.norm(st.tau_rl_gated_nm))
            assert gnorm <= 0.06 + 1e-12
            if st.mode == "M3_UNKNOWN_INVALID_UNSAFE" or st.rho <= 1e-9 or st.alpha <= 1e-9:
                assert gnorm == 0.0


def test_a9_rta_never_increases_barrier_violation_vs_backup() -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    rta = CBFQPFilter(sc, RTAConfig())
    rng = np.random.default_rng(2026)

    for _ in range(200):
        att_deg = float(rng.uniform(0.0, 40.0))
        att_dir = rng.normal(size=3)
        att_dir /= max(float(np.linalg.norm(att_dir)), 1e-9)
        rate_vec = rng.normal(scale=0.05, size=3)
        x_err = np.concatenate([att_dir * np.deg2rad(att_deg), rate_vec])
        omega_body = rate_vec + np.array([0.0, -0.0011, 0.0])
        h_w = rng.uniform(-5.9, 5.9, size=3)
        effs = tuple(float(x) for x in rng.uniform(0.25, 1.0, size=3))
        cap = _make_cap(effs=effs, h_w=(float(h_w[0]), float(h_w[1]), float(h_w[2])))
        est = _make_est(gamma_obs=0.9)
        tau_bak = -0.5 * x_err[:3] - 6.0 * x_err[3:]
        tau_des = rng.uniform(-0.5, 0.5, size=3)
        res = rta.filter(
            tau_des=tau_des,
            tau_backup=tau_bak,
            x_err=x_err,
            omega_body=omega_body,
            wheel_h_est=h_w,
            d_hat_eso=np.zeros(3),
            capability=cap,
            estimator_out=est,
            policy_valid=True,
        )
        lo, hi = rta._achievable_box(cap)
        assert np.all(res.tau_safe >= lo - 1e-12)
        assert np.all(res.tau_safe <= hi + 1e-12)
        viol_safe = res.constraint_a @ res.tau_safe - res.constraint_b_eff
        viol_bak = res.constraint_a @ res.tau_backup - res.constraint_b_eff
        assert float(np.max(viol_safe)) <= 1e-11
        assert float(np.max(viol_safe)) <= max(0.0, float(np.max(viol_bak))) + 1e-11

    # Simplex hard fallback cases
    cap_ok = _make_cap()
    est_ok = _make_est(gamma_obs=0.9)
    tau_bak = np.array([0.02, -0.01, 0.03])
    simplex_cases = [
        dict(tau_des=None, est=est_ok, cap=cap_ok, pv=True),
        dict(tau_des=np.array([np.nan, 0.0, 0.0]), est=est_ok, cap=cap_ok, pv=True),
        dict(
            tau_des=np.array([0.05, 0.05, 0.05]),
            est=_make_est(gamma_obs=0.10),
            cap=cap_ok,
            pv=True,
        ),
        dict(
            tau_des=np.array([0.05, 0.05, 0.05]),
            est=est_ok,
            cap=_make_cap(valid=False),
            pv=True,
        ),
        dict(
            tau_des=np.array([0.05, 0.05, 0.05]),
            est=est_ok,
            cap=_make_cap(stale=True),
            pv=True,
        ),
    ]
    for case in simplex_cases:
        res_s = rta.filter(
            tau_des=case["tau_des"],  # type: ignore[arg-type]
            tau_backup=tau_bak,
            x_err=np.zeros(6),
            omega_body=np.zeros(3),
            wheel_h_est=np.zeros(3),
            d_hat_eso=np.zeros(3),
            capability=case["cap"],  # type: ignore[arg-type]
            estimator_out=case["est"],  # type: ignore[arg-type]
            policy_valid=bool(case["pv"]),
        )
        assert res_s.reason == "simplex_backup_switch"
        assert res_s.intervened is True
        np.testing.assert_allclose(res_s.tau_safe, tau_bak, atol=1e-12)

    # Closed-loop intervention logging on S3_momentum_sat_val with adversarial pushing policy
    runner = EpisodeRunner(sc)
    adv_ctrl = RTAController(sc, _ConstantResidualPolicy((1.0, 1.0, 1.0)))
    s3_val = build_default_scenario_catalog()["S3_momentum_sat_val"]
    log_s3 = runner.run_episode(adv_ctrl, s3_val, seed=200)
    assert log_s3.metrics.rta_intervention_fraction > 0.0
    assert np.isfinite(log_s3.metrics.rms_attitude_err_deg)


def test_all_deployed_v3_arms_zero_oracle_leakage(monkeypatch: pytest.MonkeyPatch) -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    scenario = replace(
        build_default_scenario_catalog()["S1_rw2_severe25_test"], duration_s=45.0
    )
    runner = EpisodeRunner(sc)
    pol = _ConstantResidualPolicy((0.3, -0.25, 0.2))

    deployable_arms = [arm_id for arm_id, spec in V3_ARM_SPECS.items() if spec.deployable]
    assert "A6_rl_oracle_gate" not in deployable_arms
    assert V3_ARM_SPECS["A6_rl_oracle_gate"].use_oracle_capability is True

    baseline_rms: dict[str, float] = {}
    for arm_id in deployable_arms:
        p_in = pol if V3_ARM_SPECS[arm_id].requires_policy else None
        ctrl, use_ora = build_v3_arm(arm_id, sc, p_in)
        assert use_ora is False
        baseline_rms[arm_id] = runner.run_episode(
            ctrl,
            scenario,
            seed=200,
            use_oracle_capability=use_ora,
            compute_feasibility_oracle=False,
        ).metrics.rms_attitude_err_deg

    def _poisoned_oracle(self: Any, **kwargs: Any) -> ActuatorCapabilityState:
        del self, kwargs
        wheels = tuple(
            WheelCapability(
                axis_body=sc.reaction_wheels.axis_matrix_body[:, i].copy(),
                effectiveness_nom=0.0,
                effectiveness_min=0.0,
                effectiveness_max=0.0,
                bias_est_nm=99.0,
                bias_bound_nm=99.0,
                torque_limit_nm=0.0,
                momentum_limit_nms=0.0,
                current_momentum_nms=0.0,
                available_pos_torque_nm=0.0,
                available_neg_torque_nm=0.0,
                saturated_torque=True,
                saturated_momentum=True,
                confidence=0.0,
                valid=False,
            )
            for i in range(sc.reaction_wheels.count)
        )
        return ActuatorCapabilityState(
            time_s=0.0,
            wheels=wheels,
            mtqs=(),
            nominal_support_xyz=np.zeros(3),
            conservative_support_xyz=np.zeros(3),
            directional_margin_xyz=np.zeros(3),
            effective_rank=3,
            confidence=0.0,
            is_oracle=True,
            stale=False,
            valid=True,
        )

    monkeypatch.setattr(OracleCapabilityEstimator, "estimate", _poisoned_oracle)
    for arm_id in deployable_arms:
        p_in = pol if V3_ARM_SPECS[arm_id].requires_policy else None
        ctrl, use_ora = build_v3_arm(arm_id, sc, p_in)
        poisoned_rms = runner.run_episode(
            ctrl,
            scenario,
            seed=200,
            use_oracle_capability=use_ora,
            compute_feasibility_oracle=False,
        ).metrics.rms_attitude_err_deg
        assert poisoned_rms == baseline_rms[arm_id], f"Oracle leakage detected in {arm_id}"


def test_a8_aftc_competence_and_stability() -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    catalog = build_default_scenario_catalog()
    runner = EpisodeRunner(sc)

    checks = [
        ("S0_nominal_val", 0.5),
        ("S1_rw2_severe25_test", 1.0),
        ("S4_rw_bias_stiction_test", 1.0),
        ("S6_sensor_fault_test", 1.5),
    ]
    for sid, max_rms in checks:
        ctrl, _ = build_v3_arm("A8_aftc", sc)
        m = runner.run_episode(ctrl, catalog[sid], seed=200).metrics
        assert m.loss_of_control is False, f"A8_aftc LoC on {sid}: {m.failure_reason}"
        assert m.rms_attitude_err_deg < max_rms, f"A8_aftc {sid} RMS={m.rms_attitude_err_deg:.3f}"


def test_v3_m3_physics_infeasibility_fixes_s0_false_alarms_and_detects_s2_s3() -> None:
    # Default GateConfig / SupervisorConfig keeps v2 flag off
    assert SupervisorConfig().use_v3_physics_infeasibility is False
    assert default_v3_supervisor_config().use_v3_physics_infeasibility is True
    assert GateConfig().max_residual_torque_nm == pytest.approx(0.06)

    sc = load_spacecraft_config(SPACECRAFT_YAML)
    catalog = build_default_scenario_catalog()
    runner = EpisodeRunner(sc)

    # S0 large 35 deg slew: 0/5 false alarms (vs 2/5 in v2!)
    for seed in range(200, 205):
        ctrl, _ = build_v3_arm("A10_ccr_v3", sc, _ConstantResidualPolicy((0.5, -0.5, 0.5)))
        m0 = runner.run_episode(ctrl, catalog["S0_nominal_test"], seed=seed).metrics
        assert m0.infeasibility_detected is False, f"False alarm on S0 seed={seed}"

    # S2 stuck torque: 3/3 true positive detection AFTER 25s fault onset + RL suppressed
    for seed in range(200, 203):
        ctrl, _ = build_v3_arm("A10_ccr_v3", sc, _ConstantResidualPolicy((0.5, -0.5, 0.5)))
        m2 = runner.run_episode(ctrl, catalog["S2_rw1_stuck_torque_test"], seed=seed).metrics
        assert m2.infeasibility_detected is True
        assert m2.correct_infeasibility_response is True
        assert m2.m3_auth_infeas_latch_time_s >= 25.0

    # S3 momentum saturation: 3/3 true positive detection AFTER 12s disturbance onset
    for seed in range(200, 203):
        ctrl, _ = build_v3_arm("A10_ccr_v3", sc, _ConstantResidualPolicy((0.5, -0.5, 0.5)))
        m3 = runner.run_episode(ctrl, catalog["S3_momentum_sat_test"], seed=seed).metrics
        assert m3.infeasibility_detected is True
        assert m3.correct_infeasibility_response is True
        assert m3.m3_auth_infeas_latch_time_s >= 12.0


def test_a8_aftc_and_v3_m3_strictly_onboard_zero_oracle_and_truth_leakage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify A8_aftc and v3 M3 supervisor read strictly onboard signals (no oracle/truth)."""
    forbidden_tokens = ("truth", "fault", "h_true", "oracle", "feasibility")
    for fn in (
        AdaptiveSlidingModeFTC.compute,
        FaultSymptomExtractor.update,
        ControlValiditySupervisor.update,
    ):
        sig_params = [name.lower() for name in inspect.signature(fn).parameters]
        for pname in sig_params:
            assert not any(tok in pname for tok in forbidden_tokens), (
                f"Suspicious truth/oracle parameter {pname!r} in {fn.__qualname__}"
            )

    sc = load_spacecraft_config(SPACECRAFT_YAML)
    catalog = build_default_scenario_catalog()
    runner = EpisodeRunner(sc)
    pol = _ConstantResidualPolicy((0.3, -0.25, 0.2))

    # Spy on runtime capability objects received by A8_aftc and ControlValiditySupervisor
    observed_cap_flags: list[tuple[str, bool]] = []
    orig_a8_compute = AdaptiveSlidingModeFTC.compute
    orig_sup_update = ControlValiditySupervisor.update

    def _spy_a8(self: AdaptiveSlidingModeFTC, **kwargs: Any) -> Any:
        observed_cap_flags.append(("A8_aftc", bool(kwargs["capability"].is_oracle)))
        return orig_a8_compute(self, **kwargs)

    def _spy_sup(self: ControlValiditySupervisor, **kwargs: Any) -> Any:
        observed_cap_flags.append(("M3_supervisor", bool(kwargs["capability"].is_oracle)))
        return orig_sup_update(self, **kwargs)

    monkeypatch.setattr(AdaptiveSlidingModeFTC, "compute", _spy_a8)
    monkeypatch.setattr(ControlValiditySupervisor, "update", _spy_sup)

    cases = [
        ("S0_nominal_test", 50.0, "infeasible", -0.99),
        ("S1_rw2_severe25_test", 50.0, "infeasible", -0.99),
        ("S2_rw1_stuck_torque_test", 55.0, "controllable", +0.99),
    ]
    baseline: dict[tuple[str, str], Any] = {}
    for sid, dur_s, _, _ in cases:
        scen = replace(catalog[sid], duration_s=dur_s)
        for arm_id in ("A8_aftc", "A10_ccr_v3"):
            ctrl, use_ora = build_v3_arm(
                arm_id, sc, pol if arm_id == "A10_ccr_v3" else None
            )
            assert use_ora is False
            log = runner.run_episode(
                ctrl,
                scen,
                seed=200,
                record_trace=True,
                compute_feasibility_oracle=True,
            )
            baseline[(sid, arm_id)] = log

    assert len(observed_cap_flags) > 0
    assert all(is_ora is False for _, is_ora in observed_cap_flags)
    assert baseline[("S0_nominal_test", "A10_ccr_v3")].metrics.infeasibility_detected is False
    assert (
        baseline[("S2_rw1_stuck_torque_test", "A10_ccr_v3")].metrics.infeasibility_detected
        is True
    )

    # Poison BOTH OracleCapabilityEstimator and PhysicalFeasibilityOracle (flipped labels/margins)
    def _poisoned_cap_oracle(self: Any, **kwargs: Any) -> ActuatorCapabilityState:
        del self, kwargs
        return ActuatorCapabilityState(
            time_s=0.0,
            wheels=tuple(
                WheelCapability(
                    axis_body=sc.reaction_wheels.axis_matrix_body[:, i].copy(),
                    effectiveness_nom=0.0,
                    effectiveness_min=0.0,
                    effectiveness_max=0.0,
                    bias_est_nm=99.0,
                    bias_bound_nm=99.0,
                    torque_limit_nm=0.0,
                    momentum_limit_nms=0.0,
                    current_momentum_nms=0.0,
                    available_pos_torque_nm=0.0,
                    available_neg_torque_nm=0.0,
                    saturated_torque=True,
                    saturated_momentum=True,
                    confidence=0.0,
                    valid=False,
                )
                for i in range(sc.reaction_wheels.count)
            ),
            mtqs=(),
            nominal_support_xyz=np.zeros(3),
            conservative_support_xyz=np.zeros(3),
            directional_margin_xyz=np.zeros(3),
            effective_rank=0,
            confidence=0.0,
            is_oracle=True,
            stale=False,
            valid=True,
        )

    flip_map: dict[str, tuple[FeasibilityLabel, float]] = {
        sid: (lbl, mrg) for sid, _, lbl, mrg in cases
    }

    def _poisoned_feas_oracle(
        self: Any,
        scenario: Any,
        seed: int = 0,
        run_trajectory_opt: bool = False,
    ) -> FeasibilityReport:
        del self, run_trajectory_opt
        fake_label, fake_margin = flip_map[scenario.scenario_id]
        times = np.array([0.0, float(scenario.duration_s)], dtype=np.float64)
        margins = np.full(2, float(fake_margin), dtype=np.float64)
        return FeasibilityReport(
            scenario_id=scenario.scenario_id,
            seed=seed,
            label=fake_label,
            margin=float(fake_margin),
            torque_margin=float(fake_margin),
            momentum_margin=float(fake_margin),
            time_avg_rw_rank=0.0 if fake_margin < 0 else 3.0,
            min_rw_rank=0 if fake_margin < 0 else 3,
            oracle_infeas_onset_s=0.0 if fake_margin < 0 else None,
            times_s=times,
            torque_margin_trace=margins.copy(),
            momentum_margin_trace=margins.copy(),
            combined_margin_trace=margins.copy(),
            rw_rank_trace=np.full(2, 0 if fake_margin < 0 else 3, dtype=np.int64),
            boundary_band=0.05,
            traj_opt=None,
        )

    monkeypatch.setattr(OracleCapabilityEstimator, "estimate", _poisoned_cap_oracle)
    monkeypatch.setattr(PhysicalFeasibilityOracle, "evaluate", _poisoned_feas_oracle)

    for sid, dur_s, _, _ in cases:
        scen = replace(catalog[sid], duration_s=dur_s)
        for arm_id in ("A8_aftc", "A10_ccr_v3"):
            ctrl, use_ora = build_v3_arm(
                arm_id, sc, pol if arm_id == "A10_ccr_v3" else None
            )
            poisoned = runner.run_episode(
                ctrl,
                scen,
                seed=200,
                record_trace=True,
                compute_feasibility_oracle=True,
            )
            base = baseline[(sid, arm_id)]
            assert poisoned.metrics.rms_attitude_err_deg == base.metrics.rms_attitude_err_deg
            assert poisoned.metrics.infeasibility_detected == base.metrics.infeasibility_detected
            np.testing.assert_equal(
                poisoned.metrics.m3_auth_infeas_latch_time_s,
                base.metrics.m3_auth_infeas_latch_time_s,
            )
            assert poisoned.metrics.max_infeasibility_score == base.metrics.max_infeasibility_score
            assert len(poisoned.steps) == len(base.steps)
            for sp, sb in zip(poisoned.steps, base.steps, strict=True):
                np.testing.assert_array_equal(sp.rw_torque_cmd_nm, sb.rw_torque_cmd_nm)
                np.testing.assert_array_equal(sp.mtq_dipole_cmd_am2, sb.mtq_dipole_cmd_am2)
                assert sp.mode == sb.mode
                assert sp.authority_infeasible == sb.authority_infeasible


def test_v3_default_eps_g_015_appendix_arms_and_secondary_metrics() -> None:
    """Verify AMEND-05 default 0.015 N*m clamp, appendix arms, and pre-declared metrics."""
    assert V3_DEFAULT_EPS_G_NM == pytest.approx(0.015)
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    pol = _ConstantResidualPolicy((0.5, -0.5, 0.5))

    for arm_id in (
        "A4_unstructured_rl",
        "A6_rl_oracle_gate",
        "A10_ccr_v3",
        "A10a_clean_obs",
        "A10b_asym_critic",
        "A10-noise_trained",
        "A10-lqr_backbone",
    ):
        ctrl, _ = build_v3_arm(arm_id, sc, pol)
        assert ctrl.cfg.action_scale_nm == pytest.approx(0.015)
        assert ctrl.gate.cfg.max_residual_torque_nm == pytest.approx(0.015)

    rta_ctrl, _ = build_v3_arm("A9_rl_rta", sc, pol)
    assert rta_ctrl.cfg.action_scale_nm == pytest.approx(0.015)

    a10_025, _ = build_v3_arm("A10-eps0.025", sc, pol)
    assert V3_ARM_SPECS["A10-eps0.025"].role == "appendix"
    assert a10_025.cfg.action_scale_nm == pytest.approx(0.025)
    assert a10_025.gate.cfg.max_residual_torque_nm == pytest.approx(0.025)

    a4_060, _ = build_v3_arm("A4_unstructured_rl_eps0.06", sc, pol)
    assert V3_ARM_SPECS["A4_unstructured_rl_eps0.06"].role == "appendix"
    assert a4_060.cfg.action_scale_nm == pytest.approx(0.06)
    assert a4_060.gate.cfg.max_residual_torque_nm == pytest.approx(0.06)

    # Pre-declared secondary metrics & oracle-infeasible graceful-degradation flag
    runner = EpisodeRunner(sc)
    cat = build_default_scenario_catalog()
    a8_s0, _ = build_v3_arm("A8_aftc", sc)
    m_s0 = runner.run_episode(
        a8_s0, replace(cat["S0_nominal_val"], duration_s=60.0), seed=200
    ).metrics
    assert m_s0.rw_torque_rate_rms_nm_s >= 0.0
    assert m_s0.rw_torque_tv_nm > 0.0
    assert m_s0.rw_speed_zero_crossings >= 0
    assert m_s0.effort_normalized_pointing_deg_nms > 0.0
    assert m_s0.physically_infeasible is False
    assert m_s0.infeasible_no_loc is False

    a8_s2, _ = build_v3_arm("A8_aftc", sc)
    m_s2 = runner.run_episode(a8_s2, cat["S2_rw0_lock_val"], seed=200).metrics
    assert m_s2.physically_infeasible is True
    assert m_s2.loss_of_control is False
    assert m_s2.infeasible_no_loc is True


def test_a10_aftc_backbone_parity_and_zero_leakage() -> None:
    """Verify A8_aftc compute_base_torque refactor & exploratory A10-aftc_backbone arm."""
    assert V3_ARM_SPECS["A10-aftc_backbone"].role == "exploratory"
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    cat = build_default_scenario_catalog()
    runner = EpisodeRunner(sc)

    for sid in ("S0_nominal_val", "S4_rw_bias_stiction_test", "S2_rw1_stuck_torque_test"):
        scen = replace(cat[sid], duration_s=50.0)
        a8, _ = build_v3_arm("A8_aftc", sc)
        a10_aftc_zero, use_ora = build_v3_arm("A10-aftc_backbone", sc, ZeroResidualPolicy())
        assert use_ora is False
        assert isinstance(a10_aftc_zero.cfg, CCRControllerConfig)
        assert a10_aftc_zero.cfg.action_scale_nm == pytest.approx(V3_DEFAULT_EPS_G_NM)
        assert a10_aftc_zero.cfg.use_eso_backbone is False
        assert a10_aftc_zero.cfg.aftc_backbone is not None
        assert a10_aftc_zero.cfg.supervisor.use_v3_physics_infeasibility is True

        log_a8 = runner.run_episode(a8, scen, seed=200, record_trace=True)
        log_zero = runner.run_episode(a10_aftc_zero, scen, seed=200, record_trace=True)
        for s8, sz in zip(log_a8.steps, log_zero.steps, strict=True):
            np.testing.assert_allclose(sz.tau_base_nm, s8.tau_base_nm, atol=1e-15, rtol=0.0)
            np.testing.assert_allclose(
                sz.rw_torque_cmd_nm, s8.rw_torque_cmd_nm, atol=1e-15, rtol=0.0
            )
            np.testing.assert_array_equal(sz.tau_rl_gated_nm, np.zeros(3, dtype=np.float64))
