"""Standalone v2-parity regression tests (AGENT_MISSION.md §6.8).

Verifies that adcs-rl 0.2.0 (codes/v3) reproduces frozen v2 (0.1.0, tag v2-final)
episode trajectories and metrics bit-for-bit across classical (A3_strong_classical),
zero-residual CCR (A7Z_lqr), and nonzero ESO-backed CCR (A7C_eso) configurations,
without importing or reading codes/v2/.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest

from adcs.control.allocation import AllocationConfig
from adcs.control.classical import StrongClassicalController
from adcs.control.residual_rl import CCRController, CCRControllerConfig, ZeroResidualPolicy
from adcs.control.safety import GateConfig
from adcs.estimation.capability import CapabilityEstimatorConfig
from adcs.evaluation import EpisodeRunner
from adcs.faults import build_default_scenario_catalog
from adcs.utils import load_spacecraft_config

REPO_ROOT = Path(__file__).resolve().parents[2]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"

EXPECTED_SPACECRAFT_RAW_HASH = (
    "00b08061283d84e03adf1b5e3a531eeea317d42f1f0156787f611460fd9ccc9f"
)

GOLDEN_METRICS: dict[str, dict[str, Any]] = {
    "A3_S0": {
        "schema_version": "1.0.0",
        "scenario_id": "S0_nominal_test",
        "category": "S0",
        "split": "test",
        "controller_arm": "A3_strong_classical",
        "seed": 100,
        "rms_attitude_err_deg": 0.19237315714842165,
        "recovery_time_s": 32.40000000000019,
        "recovered": True,
        "loss_of_control": False,
        "failure_reason": None,
        "physically_infeasible": False,
        "full_rms_attitude_err_deg": 10.747856575448683,
        "peak_attitude_err_deg": 36.60954757411042,
        "p95_attitude_err_deg": 0.5020275213876659,
        "p99_attitude_err_deg": 0.7305008804882229,
        "rms_rate_err_rad_s": 0.0003936777899866197,
        "peak_rate_err_rad_s": 0.04073418399264467,
        "rw_effort_nms": 1.9852520282217077,
        "rw_energy_proxy": 0.17769194344823372,
        "mtq_effort_am2_s": 395.2307564900955,
        "rw_saturation_fraction": 0.0,
        "req_vs_achieved_torque_rms_nm": 0.037657543118974256,
        "mean_rho": 0.0,
        "mean_alpha": 0.0,
        "mean_rl_torque_nm": 0.0,
        "gate_reject_count": 0,
        "mode_transition_count": 0,
        "infeasibility_detected": False,
        "correct_infeasibility_response": False,
    },
    "A3_S4": {
        "schema_version": "1.0.0",
        "scenario_id": "S4_rw_bias_stiction_test",
        "category": "S4",
        "split": "test",
        "controller_arm": "A3_strong_classical",
        "seed": 100,
        "rms_attitude_err_deg": 0.7232261543507742,
        "recovery_time_s": 7.400000000000105,
        "recovered": True,
        "loss_of_control": False,
        "failure_reason": None,
        "physically_infeasible": False,
        "full_rms_attitude_err_deg": 5.561902300077017,
        "peak_attitude_err_deg": 20.62451379956796,
        "p95_attitude_err_deg": 1.8500938372476123,
        "p99_attitude_err_deg": 2.2615167194545163,
        "rms_rate_err_rad_s": 0.002649572563740701,
        "peak_rate_err_rad_s": 0.023630637585732847,
        "rw_effort_nms": 2.008252014709843,
        "rw_energy_proxy": 0.12513956728686987,
        "mtq_effort_am2_s": 412.4868253325551,
        "rw_saturation_fraction": 0.0,
        "req_vs_achieved_torque_rms_nm": 0.030393678332829122,
        "mean_rho": 0.0,
        "mean_alpha": 0.0,
        "mean_rl_torque_nm": 0.0,
        "gate_reject_count": 0,
        "mode_transition_count": 0,
        "infeasibility_detected": False,
        "correct_infeasibility_response": False,
    },
    "A3_S8": {
        "schema_version": "1.0.0",
        "scenario_id": "S8_combined_rw_sensor_test",
        "category": "S8",
        "split": "test",
        "controller_arm": "A3_strong_classical",
        "seed": 100,
        "rms_attitude_err_deg": 0.17746556541978212,
        "recovery_time_s": 12.600000000000136,
        "recovered": True,
        "loss_of_control": False,
        "failure_reason": None,
        "physically_infeasible": False,
        "full_rms_attitude_err_deg": 7.066730117717614,
        "peak_attitude_err_deg": 25.696587389870853,
        "p95_attitude_err_deg": 0.36462699368749235,
        "p99_attitude_err_deg": 0.46539510336099593,
        "rms_rate_err_rad_s": 0.00022621899566902814,
        "peak_rate_err_rad_s": 0.03003759503221512,
        "rw_effort_nms": 1.582918438492992,
        "rw_energy_proxy": 0.13062319957485038,
        "mtq_effort_am2_s": 414.10616820462315,
        "rw_saturation_fraction": 0.0,
        "req_vs_achieved_torque_rms_nm": 0.015228527889594496,
        "mean_rho": 0.0,
        "mean_alpha": 0.0,
        "mean_rl_torque_nm": 0.0,
        "gate_reject_count": 0,
        "mode_transition_count": 0,
        "infeasibility_detected": False,
        "correct_infeasibility_response": False,
    },
    "A7Z_lqr_S0": {
        "schema_version": "1.0.0",
        "scenario_id": "S0_nominal_test",
        "category": "S0",
        "split": "test",
        "controller_arm": "A7Z_lqr",
        "seed": 100,
        "rms_attitude_err_deg": 0.19891124788435802,
        "recovery_time_s": 32.40000000000019,
        "recovered": True,
        "loss_of_control": False,
        "failure_reason": None,
        "physically_infeasible": False,
        "full_rms_attitude_err_deg": 10.774510370832738,
        "peak_attitude_err_deg": 36.60682656582822,
        "p95_attitude_err_deg": 0.5228857803390621,
        "p99_attitude_err_deg": 0.7528375126405102,
        "rms_rate_err_rad_s": 0.0003909325576651208,
        "peak_rate_err_rad_s": 0.04011634943809618,
        "rw_effort_nms": 1.9176815327992767,
        "rw_energy_proxy": 0.17481608067515464,
        "mtq_effort_am2_s": 395.5584556040992,
        "rw_saturation_fraction": 0.0,
        "req_vs_achieved_torque_rms_nm": 0.03866326006859305,
        "mean_rho": 0.2019482122481168,
        "mean_alpha": 0.27726824437391817,
        "mean_rl_torque_nm": 0.0,
        "gate_reject_count": 416,
        "mode_transition_count": 5,
        "infeasibility_detected": True,
        "correct_infeasibility_response": False,
    },
    "A7Z_lqr_S8": {
        "schema_version": "1.0.0",
        "scenario_id": "S8_combined_rw_sensor_test",
        "category": "S8",
        "split": "test",
        "controller_arm": "A7Z_lqr",
        "seed": 100,
        "rms_attitude_err_deg": 0.1510733999679742,
        "recovery_time_s": 12.000000000000128,
        "recovered": True,
        "loss_of_control": False,
        "failure_reason": None,
        "physically_infeasible": False,
        "full_rms_attitude_err_deg": 7.164916558857156,
        "peak_attitude_err_deg": 25.695824716042345,
        "p95_attitude_err_deg": 0.29545528692679424,
        "p99_attitude_err_deg": 0.3827367317295167,
        "rms_rate_err_rad_s": 0.00018832663036078798,
        "peak_rate_err_rad_s": 0.02791494247230013,
        "rw_effort_nms": 1.459570009364316,
        "rw_energy_proxy": 0.11926389040815133,
        "mtq_effort_am2_s": 413.608135911252,
        "rw_saturation_fraction": 0.0,
        "req_vs_achieved_torque_rms_nm": 0.015525923833998576,
        "mean_rho": 0.20155984397136967,
        "mean_alpha": 0.18648349536757802,
        "mean_rl_torque_nm": 0.0,
        "gate_reject_count": 428,
        "mode_transition_count": 8,
        "infeasibility_detected": True,
        "correct_infeasibility_response": False,
    },
    "A7C_eso_S4": {
        "schema_version": "1.0.0",
        "scenario_id": "S4_rw_bias_stiction_test",
        "category": "S4",
        "split": "test",
        "controller_arm": "A7C_eso",
        "seed": 100,
        "rms_attitude_err_deg": 0.1704176529528896,
        "recovery_time_s": 6.600000000000094,
        "recovered": True,
        "loss_of_control": False,
        "failure_reason": None,
        "physically_infeasible": False,
        "full_rms_attitude_err_deg": 5.467685792990553,
        "peak_attitude_err_deg": 20.620011796877694,
        "p95_attitude_err_deg": 0.3063470334943544,
        "p99_attitude_err_deg": 0.3839029066875176,
        "rms_rate_err_rad_s": 0.0006944123619210561,
        "peak_rate_err_rad_s": 0.024428677931555842,
        "rw_effort_nms": 1.7518437205925446,
        "rw_energy_proxy": 0.10922339260983693,
        "mtq_effort_am2_s": 412.5599705380606,
        "rw_saturation_fraction": 0.0,
        "req_vs_achieved_torque_rms_nm": 0.015674979667241483,
        "mean_rho": 0.24185314922887385,
        "mean_alpha": 0.29683705231286495,
        "mean_rl_torque_nm": 0.0023749857919939115,
        "gate_reject_count": 335,
        "mode_transition_count": 2,
        "infeasibility_detected": False,
        "correct_infeasibility_response": False,
    },
}


class _ConstantDeterministicPolicy:
    """Fixed normalized action policy for deterministic CCR v2 parity checks."""

    def __init__(self, action: list[float]) -> None:
        self._action = np.asarray(action, dtype=np.float64)

    def predict(self, obs: np.ndarray, *, deterministic: bool = True) -> np.ndarray:
        del obs, deterministic
        return self._action.copy()


def _make_controller(case_key: str) -> Any:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    cap_alloc = AllocationConfig(
        capability_aware=True,
        compensate_bias=True,
        mtq_assist_enabled=True,
        mtq_unload_gain=0.004,
    )
    if case_key.startswith("A3_"):
        return StrongClassicalController(sc)
    if case_key.startswith("A7Z_lqr_"):
        cfg = CCRControllerConfig(
            name="A7Z_lqr",
            use_eso_backbone=False,
            allocation=cap_alloc,
            gate=GateConfig(),
        )
        return CCRController(sc, ZeroResidualPolicy(), cfg)
    if case_key == "A7C_eso_S4":
        cfg = CCRControllerConfig(
            name="A7C_eso",
            use_eso_backbone=True,
            allocation=cap_alloc,
            gate=GateConfig(),
        )
        return CCRController(sc, _ConstantDeterministicPolicy([0.5, -0.3, 0.2]), cfg)
    raise ValueError(f"Unknown parity case: {case_key}")


def test_spacecraft_config_hash_matches_v2_final() -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    assert sc.raw_hash == EXPECTED_SPACECRAFT_RAW_HASH


@pytest.mark.parametrize("case_key", list(GOLDEN_METRICS.keys()))
def test_v2_episode_parity_regression(case_key: str) -> None:
    expected = GOLDEN_METRICS[case_key]
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    cat = build_default_scenario_catalog()
    # Explicit legacy v2 isotropic RLS flag=False required for bit-identity regression parity
    legacy_cap_cfg = CapabilityEstimatorConfig.from_spacecraft(
        sc, use_kulhavy_directional_forgetting=False
    )
    runner = EpisodeRunner(sc, capability_config=legacy_cap_cfg)

    ctrl = _make_controller(case_key)
    log = runner.run_episode(
        ctrl,
        cat[expected["scenario_id"]],
        seed=int(expected["seed"]),
        use_oracle_capability=False,
        record_trace=False,
    )
    actual = log.metrics.to_dict()
    actual.pop("mean_cycle_time_ms", None)

    for key, exp_val in expected.items():
        act_val = actual[key]
        if isinstance(exp_val, (bool, str)) or exp_val is None:
            assert act_val == exp_val, f"{case_key}.{key}: got {act_val!r}, expected {exp_val!r}"
        elif isinstance(exp_val, int):
            assert act_val == exp_val, f"{case_key}.{key}: got {act_val!r}, expected {exp_val!r}"
        else:
            assert float(act_val) == pytest.approx(float(exp_val), abs=1e-12, rel=0.0), (
                f"{case_key}.{key}: got {act_val!r}, expected {exp_val!r}"
            )
