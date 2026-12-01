"""Bit-identity verification proving A6_rl_oracle_gate is independent of Kulhavy RLS."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from adcs.control import V3_DEFAULT_EPS_G_NM, build_v3_arm
from adcs.control.residual_rl import TorchMLPResidualPolicy
from adcs.control.residual_rl.policy import ACTION_DIM
from adcs.estimation import CapabilityEstimatorConfig
from adcs.evaluation import EpisodeRunner, PhysicalFeasibilityOracle
from adcs.faults import FaultSpace, build_default_scenario_catalog
from adcs.training.asymmetric import train_v3_sac
from adcs.training.p8_protocol import E38_STRATUM_VAL_SEEDS, P8_HP_MAP
from adcs.training.v3_env import V3EnvTrainConfig, V3ResidualEnv
from adcs.utils import load_spacecraft_config

REPO_ROOT = Path(__file__).resolve().parents[2]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"
E38_A6_S90001_DIR = (
    REPO_ROOT
    / "experiments"
    / "E038_p8_multiseed_and_selection"
    / "checkpoints"
    / "A6_rl_oracle_gate"
    / "seed_90001"
)


class _RecordingPolicy:
    """Wrapper recording exact actor observations and raw actions emitted during evaluation."""

    def __init__(self, inner: TorchMLPResidualPolicy) -> None:
        self._inner = inner
        self.observations: list[np.ndarray] = []
        self.raw_actions: list[np.ndarray] = []

    def reset(self) -> None:
        self.observations.clear()
        self.raw_actions.clear()

    def predict(self, obs: np.ndarray, *, deterministic: bool = True) -> np.ndarray:
        self.observations.append(np.asarray(obs, dtype=np.float64).copy())
        act = self._inner.predict(obs, deterministic=deterministic)
        self.raw_actions.append(np.asarray(act, dtype=np.float64).copy())
        return act


def _first_controllable_val_sample(stratum: str) -> tuple[object, object]:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    oracle = PhysicalFeasibilityOracle(sc)
    fs_space = FaultSpace()
    seed0 = E38_STRATUM_VAL_SEEDS[stratum]  # type: ignore[index]
    for fs in fs_space.sample(
        "val",
        48,
        seed=seed0,
        method="sobol",
        stratum=stratum,  # type: ignore[arg-type]
        duration_s=160.0,
    ):
        rep = oracle.evaluate(fs.to_scenario_spec(), seed=fs.sample_seed, run_trajectory_opt=False)
        if rep.label == "controllable":
            return fs, rep
    raise RuntimeError(f"No controllable val sample found for stratum={stratum}")


def test_a6_training_rollout_bit_identical_with_kulhavy_toggled(tmp_path: Path) -> None:
    """Short 2k-step A6 SAC training & inline 100-step env rollout are bit-identical."""
    sc = load_spacecraft_config(SPACECRAFT_YAML)

    # 1. Deterministic 100-step V3ResidualEnv rollout with fixed actions
    env_on = V3ResidualEnv(
        sc,
        V3EnvTrainConfig(
            arm_id="A6_rl_oracle_gate",
            eps_g_nm=V3_DEFAULT_EPS_G_NM,
            obs_mode="noisy",
            use_kulhavy_directional_forgetting=True,
        ),
    )
    env_off = V3ResidualEnv(
        sc,
        V3EnvTrainConfig(
            arm_id="A6_rl_oracle_gate",
            eps_g_nm=V3_DEFAULT_EPS_G_NM,
            obs_mode="noisy",
            use_kulhavy_directional_forgetting=False,
        ),
    )
    a0_on, c0_on, _ = env_on.reset(seed=90001)
    a0_off, c0_off, _ = env_off.reset(seed=90001)
    assert np.array_equal(a0_on, a0_off)
    assert np.array_equal(c0_on, c0_off)

    rng = np.random.default_rng(1234)
    for _ in range(100):
        act = rng.uniform(-1.0, 1.0, size=(ACTION_DIM,))
        na_on, nc_on, r_on, t_on, tr_on, info_on = env_on.step(act)
        na_off, nc_off, r_off, t_off, tr_off, info_off = env_off.step(act)
        assert np.array_equal(na_on, na_off)
        assert np.array_equal(nc_on, nc_off)
        assert r_on == r_off
        assert t_on == t_off and tr_on == tr_off
        assert info_on["rho"] == info_off["rho"]
        assert info_on["alpha"] == info_off["alpha"]
        assert info_on["mode"] == info_off["mode"]

    # 2. Full vectorized 2,000-step SAC training run on fixed seed 90001
    sac_cfg = P8_HP_MAP["hp5_const_lr_large_batch"].to_sac_config(
        seed=90001,
        total_steps=2_000,
        warmup_steps=500,
        checkpoint_every_steps=0,
    )
    res_on = train_v3_sac(
        sc_config_path=SPACECRAFT_YAML,
        sc_config=sc,
        train_config=V3EnvTrainConfig(
            arm_id="A6_rl_oracle_gate",
            eps_g_nm=V3_DEFAULT_EPS_G_NM,
            obs_mode="noisy",
            use_kulhavy_directional_forgetting=True,
        ),
        sac_config=sac_cfg,
        checkpoint_dir=tmp_path / "kulhavy_on",
        resume=False,
    )
    res_off = train_v3_sac(
        sc_config_path=SPACECRAFT_YAML,
        sc_config=sc,
        train_config=V3EnvTrainConfig(
            arm_id="A6_rl_oracle_gate",
            eps_g_nm=V3_DEFAULT_EPS_G_NM,
            obs_mode="noisy",
            use_kulhavy_directional_forgetting=False,
        ),
        sac_config=sac_cfg,
        checkpoint_dir=tmp_path / "kulhavy_off",
        resume=False,
    )
    assert res_on.weights_sha256 == res_off.weights_sha256
    assert res_on.npz_file_sha256 == res_off.npz_file_sha256
    assert res_on.episode_returns == res_off.episode_returns
    npz_on = np.load(tmp_path / "kulhavy_on" / "policy_weights.npz")
    npz_off = np.load(tmp_path / "kulhavy_off" / "policy_weights.npz")
    assert list(npz_on.files) == list(npz_off.files)
    for key in npz_on.files:
        assert np.array_equal(npz_on[key], npz_off[key]), f"Weight array {key} differed"


def test_a6_eval_episodes_bit_identical_with_kulhavy_toggled() -> None:
    """4 evaluation episodes (incl. combined fault & infeasible S2) are bit-identical."""
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    base_policy = TorchMLPResidualPolicy.load(E38_A6_S90001_DIR)

    runner_on = EpisodeRunner(
        sc,
        capability_config=CapabilityEstimatorConfig.from_spacecraft(
            sc, use_kulhavy_directional_forgetting=True
        ),
    )
    runner_off = EpisodeRunner(
        sc,
        capability_config=CapabilityEstimatorConfig.from_spacecraft(
            sc, use_kulhavy_directional_forgetting=False
        ),
    )

    fs_nom, rep_nom = _first_controllable_val_sample("nominal")
    fs_bias, rep_bias = _first_controllable_val_sample("bias_stiction")
    fs_comb, rep_comb = _first_controllable_val_sample("combined")
    s2_infeas = build_default_scenario_catalog()["S2_rw0_lock_val"]

    eval_cases = [
        (fs_nom.to_scenario_spec(), fs_nom.sample_seed, True, rep_nom),  # type: ignore[attr-defined]
        (fs_bias.to_scenario_spec(), fs_bias.sample_seed, True, rep_bias),  # type: ignore[attr-defined]
        (fs_comb.to_scenario_spec(), fs_comb.sample_seed, True, rep_comb),  # type: ignore[attr-defined]
        (s2_infeas, 220, False, None),
    ]

    for spec, ep_seed, v3_win, ora_rep in eval_cases:
        pol_on = _RecordingPolicy(base_policy)
        pol_off = _RecordingPolicy(base_policy)
        ctrl_on, use_ora_on = build_v3_arm("A6_rl_oracle_gate", sc, pol_on)
        ctrl_off, use_ora_off = build_v3_arm("A6_rl_oracle_gate", sc, pol_off)
        assert use_ora_on is True and use_ora_off is True

        log_on = runner_on.run_episode(
            ctrl_on,
            spec,
            seed=ep_seed,
            use_oracle_capability=True,
            record_trace=True,
            log_level="trace",
            v3_window_mode=v3_win,
            compute_feasibility_oracle=True,
            oracle_report=ora_rep,  # type: ignore[arg-type]
        )
        log_off = runner_off.run_episode(
            ctrl_off,
            spec,
            seed=ep_seed,
            use_oracle_capability=True,
            record_trace=True,
            log_level="trace",
            v3_window_mode=v3_win,
            compute_feasibility_oracle=True,
            oracle_report=ora_rep,  # type: ignore[arg-type]
        )

        assert len(pol_on.observations) == len(pol_off.observations) == len(log_on.steps)
        assert len(log_on.steps) == len(log_off.steps)

        for idx, (s_on, s_off) in enumerate(zip(log_on.steps, log_off.steps, strict=True)):
            assert np.array_equal(pol_on.observations[idx], pol_off.observations[idx])
            assert np.array_equal(pol_on.raw_actions[idx], pol_off.raw_actions[idx])
            assert s_on.mode == s_off.mode
            assert s_on.authority_infeasible == s_off.authority_infeasible
            assert s_on.rho == s_off.rho and s_on.alpha == s_off.alpha
            assert np.array_equal(s_on.tau_rl_raw_nm, s_off.tau_rl_raw_nm)
            assert np.array_equal(s_on.tau_rl_gated_nm, s_off.tau_rl_gated_nm)
            assert np.array_equal(s_on.rw_torque_cmd_nm, s_off.rw_torque_cmd_nm)
            assert np.array_equal(s_on.mtq_dipole_cmd_am2, s_off.mtq_dipole_cmd_am2)
            assert np.array_equal(s_on.tau_request_nm, s_off.tau_request_nm)
            assert np.array_equal(s_on.tau_allocated_nm, s_off.tau_allocated_nm)
            assert s_on.att_err_deg == s_off.att_err_deg

        assert log_on.metrics.rms_attitude_err_deg == log_off.metrics.rms_attitude_err_deg
        assert np.array_equal(
            np.asarray([log_on.metrics.infeas_detection_latency_s], dtype=np.float64),
            np.asarray([log_off.metrics.infeas_detection_latency_s], dtype=np.float64),
            equal_nan=True,
        )
        assert np.array_equal(
            np.asarray([log_on.metrics.recovery_time_s], dtype=np.float64),
            np.asarray([log_off.metrics.recovery_time_s], dtype=np.float64),
            equal_nan=True,
        )
        assert log_on.metrics.infeasibility_detected == log_off.metrics.infeasibility_detected
        assert log_on.metrics.loss_of_control == log_off.metrics.loss_of_control
