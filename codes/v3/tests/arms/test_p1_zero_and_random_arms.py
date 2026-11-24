"""Unit & invariant tests for P1 diagnostic arms (A7Z zero-residual & A7R random-residual)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from adcs.control.allocation import AllocationConfig
from adcs.control.classical import StrongClassicalController
from adcs.control.residual_rl import (
    CCRController,
    CCRControllerConfig,
    RandomResidualPolicy,
    ZeroResidualPolicy,
)
from adcs.control.safety import GateConfig
from adcs.estimation.capability import OracleCapabilityEstimator
from adcs.evaluation import EpisodeRunner
from adcs.faults import build_default_scenario_catalog
from adcs.interfaces.types import ActuatorCapabilityState, WheelCapability
from adcs.utils import load_spacecraft_config

REPO_ROOT = Path(__file__).resolve().parents[2]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"


def _default_cap_alloc() -> AllocationConfig:
    return AllocationConfig(
        capability_aware=True,
        compensate_bias=True,
        mtq_assist_enabled=True,
        mtq_unload_gain=0.004,
    )


@pytest.mark.parametrize("scenario_id", ["S0_nominal_val", "S4_rw_bias_stiction_test"])
def test_a7z_eso_bit_identical_to_a3(scenario_id: str) -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    scenario = build_default_scenario_catalog()[scenario_id]
    runner = EpisodeRunner(sc)

    a3 = StrongClassicalController(sc)
    a7z_eso = CCRController(
        sc,
        None,
        CCRControllerConfig(
            name="A7Z_eso",
            use_eso_backbone=True,
            residual_mode="zero",
            allocation=_default_cap_alloc(),
            gate=GateConfig(),
        ),
    )

    log_a3 = runner.run_episode(a3, scenario, seed=200, record_trace=True)
    log_a7z = runner.run_episode(a7z_eso, scenario, seed=200, record_trace=True)

    assert len(log_a3.steps) == len(log_a7z.steps) > 0
    assert log_a7z.metrics.mean_rl_torque_nm == 0.0

    for s_a3, s_a7z in zip(log_a3.steps, log_a7z.steps, strict=True):
        assert abs(s_a7z.att_err_deg - s_a3.att_err_deg) <= 1e-15
        assert abs(s_a7z.rate_err_rad_s - s_a3.rate_err_rad_s) <= 1e-15
        np.testing.assert_allclose(
            s_a7z.rw_torque_cmd_nm, s_a3.rw_torque_cmd_nm, atol=1e-15, rtol=0.0
        )
        np.testing.assert_allclose(
            s_a7z.mtq_dipole_cmd_am2, s_a3.mtq_dipole_cmd_am2, atol=1e-15, rtol=0.0
        )
        np.testing.assert_allclose(
            s_a7z.tau_allocated_nm, s_a3.tau_allocated_nm, atol=1e-15, rtol=0.0
        )
        np.testing.assert_array_equal(s_a7z.tau_rl_gated_nm, np.zeros(3, dtype=np.float64))


def test_a7z_lqr_matches_zero_policy_and_zero_residual() -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    scenario = build_default_scenario_catalog()["S0_nominal_val"]
    runner = EpisodeRunner(sc)

    cfg_mode = CCRControllerConfig(
        name="A7Z_lqr",
        use_eso_backbone=False,
        residual_mode="zero",
        allocation=_default_cap_alloc(),
        gate=GateConfig(),
    )
    cfg_pol = CCRControllerConfig(
        name="A7Z_lqr_pol",
        use_eso_backbone=False,
        residual_mode="policy",
        allocation=_default_cap_alloc(),
        gate=GateConfig(),
    )
    ctrl_mode = CCRController(sc, None, cfg_mode)
    ctrl_pol = CCRController(sc, ZeroResidualPolicy(), cfg_pol)

    log_mode = runner.run_episode(ctrl_mode, scenario, seed=200, record_trace=True)
    log_pol = runner.run_episode(ctrl_pol, scenario, seed=200, record_trace=True)

    assert log_mode.metrics.mean_rl_torque_nm == 0.0
    assert log_mode.metrics.rms_attitude_err_deg == log_pol.metrics.rms_attitude_err_deg
    for s1, s2 in zip(log_mode.steps, log_pol.steps, strict=True):
        assert s1.att_err_deg == s2.att_err_deg
        np.testing.assert_array_equal(s1.tau_rl_gated_nm, np.zeros(3, dtype=np.float64))
        np.testing.assert_array_equal(s1.rw_torque_cmd_nm, s2.rw_torque_cmd_nm)


def test_a7r_random_residual_determinism_and_gate_bounds() -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    catalog = build_default_scenario_catalog()
    runner = EpisodeRunner(sc)

    cfg_123 = CCRControllerConfig(
        name="A7R_random_eso",
        use_eso_backbone=True,
        residual_mode="random",
        random_residual_seed=123,
        random_residual_scale=1.0,
        allocation=_default_cap_alloc(),
        gate=GateConfig(),
    )
    cfg_456 = CCRControllerConfig(
        name="A7R_random_eso_other",
        use_eso_backbone=True,
        residual_mode="random",
        random_residual_seed=456,
        random_residual_scale=1.0,
        allocation=_default_cap_alloc(),
        gate=GateConfig(),
    )

    s4 = catalog["S4_rw_bias_stiction_test"]
    ctrl = CCRController(sc, None, cfg_123)
    log_a = runner.run_episode(ctrl, s4, seed=200, record_trace=True)
    log_b = runner.run_episode(ctrl, s4, seed=200, record_trace=True)

    ctrl_diff = CCRController(sc, None, cfg_456)
    log_c = runner.run_episode(ctrl_diff, s4, seed=200, record_trace=True)

    assert log_a.metrics.to_dict()["rms_attitude_err_deg"] == log_b.metrics.to_dict()[
        "rms_attitude_err_deg"
    ]
    for sa, sb in zip(log_a.steps, log_b.steps, strict=True):
        np.testing.assert_array_equal(sa.tau_rl_raw_nm, sb.tau_rl_raw_nm)
        np.testing.assert_array_equal(sa.tau_rl_gated_nm, sb.tau_rl_gated_nm)

    assert not np.allclose(log_a.steps[0].tau_rl_raw_nm, log_c.steps[0].tau_rl_raw_nm)

    max_res = GateConfig().max_residual_torque_nm
    assert max_res is not None
    for sid in ("S4_rw_bias_stiction_test", "S2_rw1_stuck_torque_test"):
        log_chk = runner.run_episode(ctrl, catalog[sid], seed=200, record_trace=True)
        for s in log_chk.steps:
            gated_norm = float(np.linalg.norm(s.tau_rl_gated_nm))
            assert gated_norm <= max_res + 1e-12
            if s.mode == "M3_UNKNOWN_INVALID_UNSAFE" or s.rho <= 1e-9 or s.alpha <= 1e-9:
                assert gated_norm == 0.0


def test_zero_and_random_arms_invalid_config_rejected() -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    bad_mode_cfg = CCRControllerConfig(residual_mode="invalid")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="Unsupported residual_mode"):
        CCRController(sc, None, bad_mode_cfg)

    with pytest.raises(ValueError, match="bound"):
        RandomResidualPolicy(seed=0, bound=-0.1)
    with pytest.raises(ValueError, match="bound"):
        RandomResidualPolicy(seed=0, bound=1.5)

    bad_scale_cfg = CCRControllerConfig(residual_mode="random", random_residual_scale=1.5)
    with pytest.raises(ValueError, match="bound"):
        CCRController(sc, None, bad_scale_cfg)


def test_p1_arms_no_oracle_leakage(monkeypatch: pytest.MonkeyPatch) -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    scenario = build_default_scenario_catalog()["S1_rw2_severe25_test"]
    runner = EpisodeRunner(sc)

    def _run_with_arms() -> tuple[float, float]:
        c_zero = CCRController(
            sc,
            None,
            CCRControllerConfig(
                name="A7Z_eso",
                use_eso_backbone=True,
                residual_mode="zero",
                allocation=_default_cap_alloc(),
            ),
        )
        c_rand = CCRController(
            sc,
            None,
            CCRControllerConfig(
                name="A7R_random_eso",
                use_eso_backbone=True,
                residual_mode="random",
                random_residual_seed=99,
                allocation=_default_cap_alloc(),
            ),
        )
        m_z = runner.run_episode(c_zero, scenario, seed=200, use_oracle_capability=False).metrics
        m_r = runner.run_episode(c_rand, scenario, seed=200, use_oracle_capability=False).metrics
        return m_z.rms_attitude_err_deg, m_r.rms_attitude_err_deg

    rms_z_orig, rms_r_orig = _run_with_arms()

    def _poisoned_oracle_estimate(self: Any, **kwargs: Any) -> ActuatorCapabilityState:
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
            nominal_support_xyz=np.zeros(3, dtype=np.float64),
            conservative_support_xyz=np.zeros(3, dtype=np.float64),
            directional_margin_xyz=np.zeros(3, dtype=np.float64),
            effective_rank=3,
            confidence=0.0,
            is_oracle=True,
            stale=False,
            valid=True,
        )

    monkeypatch.setattr(OracleCapabilityEstimator, "estimate", _poisoned_oracle_estimate)
    rms_z_pois, rms_r_pois = _run_with_arms()

    assert rms_z_orig == rms_z_pois
    assert rms_r_orig == rms_r_pois


def test_paired_diagnostic_table_handles_multiseed_merge() -> None:
    script_path = REPO_ROOT / "scripts" / "run_v3_diagnostic.py"
    spec = importlib.util.spec_from_file_location("run_v3_diagnostic", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    train_seeds = [42, 107, 211]
    rows: list[dict[str, Any]] = []
    scenarios = [("S0_nominal_test", "S0"), ("S4_rw_bias_stiction_test", "S4")]
    seed_offsets = {
        "A7_ccr_v2_eso": {42: -0.1, 107: 0.0, 211: 0.1},
        "A7R_random_eso": {42: 0.05, 107: 0.05, 211: 0.05},
        "A7_ccr_v2_full": {42: -0.05, 107: 0.0, 211: 0.05},
        "Abl_A7_clean_trained": {42: -0.3, 107: -0.2, 211: -0.1},
        "A7R_random_lqr": {42: 0.02, 107: 0.02, 211: 0.02},
    }
    for sid, cat in scenarios:
        for eseed in (200, 201):
            for arm in ("A3_strong_classical", "A7Z_eso", "A7Z_lqr"):
                rows.append(
                    {
                        "scenario_id": sid,
                        "category": cat,
                        "controller_arm": arm,
                        "seed": eseed,
                        "train_seed": 42,
                        "rms_attitude_err_deg": 1.0,
                        "loss_of_control": False,
                    }
                )
            for arm, offsets in seed_offsets.items():
                for ts in train_seeds:
                    rows.append(
                        {
                            "scenario_id": sid,
                            "category": cat,
                            "controller_arm": arm,
                            "seed": eseed,
                            "train_seed": ts,
                            "rms_attitude_err_deg": 1.0 + offsets[ts],
                            "loss_of_control": False,
                        }
                    )

    out_df = mod._compute_paired_diagnostic_table(pd.DataFrame(rows), train_seeds)
    ctrl_clean = out_df[
        (out_df["scope"] == "Controllable-7")
        & (out_df["arm"] == "Abl_A7_clean_trained")
        & (out_df["reference_arm"] == "A7Z_lqr")
    ].iloc[0]
    assert ctrl_clean["n_pairs"] == 4
    assert ctrl_clean["mean_diff"] == pytest.approx(-0.2, abs=1e-12)
    assert ctrl_clean["median_diff"] == pytest.approx(-0.2, abs=1e-12)
    assert ctrl_clean["p95_diff"] == pytest.approx(-0.2, abs=1e-12)
    assert ctrl_clean["seed_42_mean_diff"] == pytest.approx(-0.3, abs=1e-12)
    assert ctrl_clean["seed_107_mean_diff"] == pytest.approx(-0.2, abs=1e-12)
    assert ctrl_clean["seed_211_mean_diff"] == pytest.approx(-0.1, abs=1e-12)

    s4_eso = out_df[
        (out_df["scope"] == "S4")
        & (out_df["arm"] == "A7_ccr_v2_eso")
        & (out_df["reference_arm"] == "A7Z_eso")
    ].iloc[0]
    assert s4_eso["n_pairs"] == 2
    assert s4_eso["mean_diff"] == pytest.approx(0.0, abs=1e-12)
    assert s4_eso["seed_42_mean_diff"] == pytest.approx(-0.1, abs=1e-12)
    assert s4_eso["seed_107_mean_diff"] == pytest.approx(0.0, abs=1e-12)
    assert s4_eso["seed_211_mean_diff"] == pytest.approx(0.1, abs=1e-12)
