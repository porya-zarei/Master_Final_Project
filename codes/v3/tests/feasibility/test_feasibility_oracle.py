"""Unit and physical-invariant tests for the V3-P3 trajectory-independent feasibility oracle."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from adcs.control.allocation import AllocationConfig
from adcs.control.classical import StrongClassicalController
from adcs.control.residual_rl import (
    CCRController,
    CCRControllerConfig,
    ZeroResidualPolicy,
)
from adcs.control.safety import GateConfig
from adcs.evaluation import EpisodeRunner, PhysicalFeasibilityOracle
from adcs.faults import FaultEvent, ScenarioSpec, build_default_scenario_catalog
from adcs.utils import load_spacecraft_config

REPO_ROOT = Path(__file__).resolve().parents[2]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"


def _make_a7z_eso(sc_cfg):  # type: ignore[no-untyped-def]
    cap_alloc = AllocationConfig(
        capability_aware=True,
        compensate_bias=True,
        mtq_assist_enabled=True,
        mtq_unload_gain=0.004,
    )
    return CCRController(
        sc_cfg,
        ZeroResidualPolicy(),
        CCRControllerConfig(
            name="A7Z_eso",
            use_eso_backbone=True,
            allocation=cap_alloc,
            gate=GateConfig(),
        ),
    )


def test_known_feasible_and_infeasible_catalog_scenarios() -> None:
    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    cat = build_default_scenario_catalog()
    oracle = PhysicalFeasibilityOracle(sc_cfg)

    controllable_ids = [
        "S0_nominal_test",
        "S1_rw2_severe25_test",
        "S4_rw_bias_stiction_test",
        "S5_mtq_degraded_test",
        "S6_sensor_fault_test",
        "S7_inertia_mismatch_test",
        "S8_combined_rw_sensor_test",
    ]
    infeasible_ids = [
        "S2_rw0_lock_val",
        "S2_rw1_stuck_torque_test",
        "S3_momentum_sat_val",
        "S3_momentum_sat_test",
    ]

    for sid in controllable_ids:
        rep = oracle.evaluate(cat[sid], seed=210, run_trajectory_opt=True)
        assert rep.label == "controllable", f"{sid}: got {rep.label} (margin={rep.margin:.4f})"
        assert rep.margin > oracle.cfg.boundary_band
        assert rep.traj_opt is not None and rep.traj_opt.combined_feasible is True, sid
        assert rep.oracle_infeas_onset_s is None

    for sid in infeasible_ids:
        rep = oracle.evaluate(cat[sid], seed=210, run_trajectory_opt=True)
        assert rep.label == "infeasible", f"{sid}: got {rep.label} (margin={rep.margin:.4f})"
        assert rep.margin < -oracle.cfg.boundary_band
        assert rep.traj_opt is not None and rep.traj_opt.combined_feasible is False, sid
        assert rep.oracle_infeas_onset_s is not None


def test_monotonicity_in_effectiveness_stuck_torque_and_momentum() -> None:
    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    oracle = PhysicalFeasibilityOracle(sc_cfg)

    # 1. Effectiveness degradation monotonicity
    eff_margins = []
    eff_labels = []
    for eff in (1.0, 0.5, 0.2, 0.05, 0.0):
        sc = ScenarioSpec(
            scenario_id=f"mono_eff_{eff}",
            category="S1",
            split="dev",
            description="Effectiveness monotonicity sweep",
            events=(
                FaultEvent("rw_effectiveness_loss", start_s=15.0, target_index=0, severity=eff),
            ),
        )
        rep = oracle.evaluate(sc, seed=211)
        eff_margins.append(rep.margin)
        eff_labels.append(rep.label)
    for k in range(len(eff_margins) - 1):
        assert eff_margins[k] >= eff_margins[k + 1] - 1e-12
    assert eff_labels[0] == "controllable"
    assert eff_labels[-1] == "infeasible"

    # 2. Stuck torque monotonicity (no-fault nominal vs rw_stuck_torque 0.0..0.04 Nm)
    stuck_margins = []
    stuck_labels = []
    stuck_cases: list[float | None] = [None, 0.0, 0.002, 0.01, 0.02, 0.04]
    for stq in stuck_cases:
        events = (
            ()
            if stq is None
            else (FaultEvent("rw_stuck_torque", start_s=20.0, target_index=1, severity=stq),)
        )
        sc = ScenarioSpec(
            scenario_id=f"mono_stuck_{stq}",
            category="S2",
            split="dev",
            description="Stuck torque monotonicity sweep",
            events=events,
        )
        rep = oracle.evaluate(sc, seed=211)
        stuck_margins.append(rep.margin)
        stuck_labels.append(rep.label)
    for k in range(len(stuck_margins) - 1):
        assert stuck_margins[k] >= stuck_margins[k + 1] - 1e-12
    assert stuck_labels[0] == "controllable"
    assert stuck_labels[1] == "infeasible"
    assert stuck_labels[-1] == "infeasible"

    # 3. Initial momentum monotonicity under sustained +0.015 Nm disturbance
    mom_margins = []
    mom_labels = []
    for h0 in (0.0, 4.0, 5.2, 5.7, 5.95):
        sc = ScenarioSpec(
            scenario_id=f"mono_mom_{h0}",
            category="S3",
            split="dev",
            description="Momentum monotonicity sweep",
            initial_wheel_momentum_nms=(h0, 0.0, 0.0),
            events=(
                FaultEvent(
                    "disturbance_torque",
                    start_s=10.0,
                    severity=0.015,
                    extra={"torque_nm": [0.015, 0.0, 0.0]},
                ),
            ),
        )
        rep = oracle.evaluate(sc, seed=211)
        mom_margins.append(rep.margin)
        mom_labels.append(rep.label)
    for k in range(len(mom_margins) - 1):
        assert mom_margins[k] >= mom_margins[k + 1] - 1e-12
    assert mom_labels[0] == "controllable"
    assert mom_labels[-1] == "infeasible"


def test_oracle_has_zero_controller_dependence_and_no_controller_leakage() -> None:
    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    cat = build_default_scenario_catalog()
    oracle = PhysicalFeasibilityOracle(sc_cfg)
    scenario = cat["S4_rw_bias_stiction_test"]

    rep_a = oracle.evaluate(scenario, seed=212, run_trajectory_opt=False)
    rep_b = oracle.evaluate(scenario, seed=212, run_trajectory_opt=False)
    assert rep_a.label == rep_b.label
    assert rep_a.margin == rep_b.margin
    assert np.array_equal(rep_a.combined_margin_trace, rep_b.combined_margin_trace)

    # Spy verifies EpisodeRunner never passes oracle_report or oracle_margin into compute()
    class _SpyController(StrongClassicalController):
        def __init__(self, sc):  # type: ignore[no-untyped-def]
            super().__init__(sc)
            self.saw_oracle_kw = False

        def compute(self, *, estimator_out, reference, capability, measurement, dt_s):  # type: ignore[override]
            assert not capability.is_oracle
            assert "oracle_report" not in capability.diagnostics
            assert "oracle_margin" not in estimator_out.diagnostics
            return super().compute(
                estimator_out=estimator_out,
                reference=reference,
                capability=capability,
                measurement=measurement,
                dt_s=dt_s,
            )

    runner = EpisodeRunner(sc_cfg)
    spy = _SpyController(sc_cfg)
    a7z = _make_a7z_eso(sc_cfg)

    log_spy = runner.run_episode(spy, scenario, seed=212, v3_window_mode=True)
    log_a7z = runner.run_episode(a7z, scenario, seed=212, v3_window_mode=True)

    assert log_spy.metrics.oracle_label == log_a7z.metrics.oracle_label == "controllable"
    assert log_spy.metrics.oracle_margin == pytest.approx(log_a7z.metrics.oracle_margin, abs=0.0)
    assert np.isclose(log_spy.metrics.oracle_margin, rep_a.margin, atol=0.0)


def test_v3_window_mode_and_runner_instrumentation() -> None:
    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    cat = build_default_scenario_catalog()
    runner = EpisodeRunner(sc_cfg)

    # Late-onset 160s controllable episode must shift eval_window_start to max(40, onset + 20) = 75s
    late_sc = ScenarioSpec(
        scenario_id="late_onset_eff_160s",
        category="S1",
        split="dev",
        description="Late onset rw_effectiveness_loss at t=55s in 160s episode",
        duration_s=160.0,
        events=(FaultEvent("rw_effectiveness_loss", start_s=55.0, target_index=0, severity=0.5),),
    )
    a7z = _make_a7z_eso(sc_cfg)
    log_late = runner.run_episode(
        a7z, late_sc, seed=213, log_level="diagnostic", v3_window_mode=True
    )
    assert log_late.metrics.oracle_label == "controllable"
    assert log_late.metrics.physically_infeasible is False
    assert log_late.metrics.loss_of_control is False
    assert len(log_late.steps) == 800
    assert np.isfinite(log_late.steps[0].oracle_margin_t)

    # Infeasible episode must populate oracle onset, M3 latch time, and non-negative latency
    log_s2 = runner.run_episode(
        _make_a7z_eso(sc_cfg),
        cat["S2_rw1_stuck_torque_test"],
        seed=214,
        log_level="summary",
        v3_window_mode=True,
    )
    assert log_s2.metrics.oracle_label == "infeasible"
    assert log_s2.metrics.physically_infeasible is True
    assert log_s2.metrics.infeasibility_detected is True
    assert np.isfinite(log_s2.metrics.oracle_infeas_onset_s)
    assert np.isfinite(log_s2.metrics.m3_auth_infeas_latch_time_s)
    assert np.isfinite(log_s2.metrics.infeas_detection_latency_s)
    assert log_s2.metrics.infeas_detection_latency_s >= -0.5
    assert log_s2.metrics.m3_entry_count >= 1
    assert log_s2.metrics.m3_fraction > 0.5


def test_oracle_generalizes_to_4wheel_pyramid_config() -> None:
    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    s2 = 1.0 / np.sqrt(2.0)
    a_pyr = np.array(
        [
            [s2, -s2, 0.0, 0.0],
            [0.0, 0.0, s2, -s2],
            [s2, s2, s2, s2],
        ],
        dtype=np.float64,
    )
    rw4 = replace(sc_cfg.reaction_wheels, count=4, axis_matrix_body=a_pyr)
    sc_pyr = replace(sc_cfg, reaction_wheels=rw4)
    oracle4 = PhysicalFeasibilityOracle(sc_pyr)

    sc_one_lock = ScenarioSpec(
        scenario_id="pyr_one_lock",
        category="S2",
        split="dev",
        description="4-wheel pyramid stays rank 3 with 1 locked wheel",
        events=(FaultEvent("rw_lock", start_s=15.0, target_index=0, severity=0.0),),
    )
    rep_one = oracle4.evaluate(sc_one_lock, seed=210, run_trajectory_opt=True)
    assert rep_one.min_rw_rank == 3
    assert rep_one.label == "controllable"
    assert rep_one.traj_opt is not None and rep_one.traj_opt.combined_feasible is True

    sc_two_lock = ScenarioSpec(
        scenario_id="pyr_two_lock",
        category="S2",
        split="dev",
        description="4-wheel pyramid loses rank with 2 locked wheels",
        events=(
            FaultEvent("rw_lock", start_s=15.0, target_index=0, severity=0.0),
            FaultEvent("rw_lock", start_s=15.0, target_index=1, severity=0.0),
        ),
    )
    rep_two = oracle4.evaluate(sc_two_lock, seed=210, run_trajectory_opt=True)
    assert rep_two.min_rw_rank == 2
    assert rep_two.label == "infeasible"
    assert rep_two.traj_opt is not None and rep_two.traj_opt.combined_feasible is False
