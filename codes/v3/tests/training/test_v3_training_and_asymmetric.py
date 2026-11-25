"""V3-P8 unit tests: train-only enforcement, asymmetric critic zero-leakage & vectorized resume."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest

from adcs.control import build_v3_arm
from adcs.control.residual_rl import OBS_DIM, TorchMLPResidualPolicy
from adcs.estimation import OracleCapabilityEstimator
from adcs.evaluation import EpisodeRunner
from adcs.faults import QUARANTINED_SEEDS, SEED_RANGES, build_default_scenario_catalog
from adcs.interfaces.types import ActuatorCapabilityState, WheelCapability
from adcs.training import (
    CRITIC_OBS_DIM_ASYM,
    V3EnvTrainConfig,
    V3ResidualEnv,
    V3SACConfig,
    train_v3_sac,
)
from adcs.utils import load_spacecraft_config

REPO_ROOT = Path(__file__).resolve().parents[2]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"


def test_v3_env_train_only_enforcement_and_all_learned_arms() -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)

    for bad_region in ("val", "test_ID", "test_OOD", "stress", "test_reserve"):
        with pytest.raises(ValueError, match="region='train'"):
            V3ResidualEnv(
                sc,
                V3EnvTrainConfig(arm_id="A10b_asym_critic", region=bad_region),  # type: ignore[arg-type]
            )

    lo, hi = SEED_RANGES["train"]
    learned_arms = (
        ("A4_unstructured_rl", 0.015, "noisy", OBS_DIM),
        ("A4_unstructured_rl_eps0.06", 0.06, "noisy", OBS_DIM),
        ("A6_rl_oracle_gate", 0.015, "noisy", OBS_DIM),
        ("A9_rl_rta", 0.015, "noisy", OBS_DIM),
        ("A10a_clean_obs", 0.015, "clean", OBS_DIM),
        ("A10b_asym_critic", 0.015, "asymmetric", CRITIC_OBS_DIM_ASYM),
        ("A10-eps0.025", 0.025, "noisy", OBS_DIM),
        ("A10-lqr_backbone", 0.015, "noisy", OBS_DIM),
        ("A10-noise_trained", 0.015, "noisy", OBS_DIM),
    )
    for arm_id, eps_g, expected_mode, expected_cdim in learned_arms:
        env = V3ResidualEnv(
            sc,
            V3EnvTrainConfig(
                arm_id=arm_id,
                eps_g_nm=eps_g,
                episode_duration_s=10.0,
            ),
        )
        assert env.obs_mode == expected_mode
        assert env.critic_obs_dim == expected_cdim
        a_obs, c_obs, info = env.reset(seed=90101)
        assert a_obs.shape == (OBS_DIM,)
        assert c_obs.shape == (expected_cdim,)
        assert info["critic_obs"].shape == (expected_cdim,)
        assert lo <= env._last_sample_seed <= hi
        assert env._last_sample_seed not in QUARANTINED_SEEDS

        na, nc, rew, _, _, step_info = env.step(np.array([0.2, -0.3, 0.4], dtype=np.float64))
        assert na.shape == (OBS_DIM,)
        assert nc.shape == (expected_cdim,)
        assert np.isfinite(rew)
        assert step_info["critic_obs"].shape == (expected_cdim,)


def test_asymmetric_critic_actor_zero_truth_leakage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    ckpt_dir = tmp_path / "a10b_zero_leak"
    res = train_v3_sac(
        sc_config_path=SPACECRAFT_YAML,
        sc_config=sc,
        train_config=V3EnvTrainConfig(
            arm_id="A10b_asym_critic",
            eps_g_nm=0.015,
            episode_duration_s=12.0,
        ),
        sac_config=V3SACConfig(
            total_steps=160,
            warmup_steps=64,
            n_envs=2,
            batch_size=32,
            buffer_size=1_000,
            utd_ratio=0.5,
            seed=90101,
            eval_milestones=(80, 160),
            checkpoint_every_steps=80,
        ),
        checkpoint_dir=ckpt_dir,
        arm_label="A10b_asym_critic",
        resume=False,
    )
    assert res.policy.weights.w1.shape == (64, OBS_DIM)
    assert 80 in res.milestone_dirs and 160 in res.milestone_dirs

    loaded = TorchMLPResidualPolicy.load(ckpt_dir)
    assert loaded.metadata["critic_obs_dim"] == CRITIC_OBS_DIM_ASYM
    assert loaded.metadata["obs_mode"] == "asymmetric"

    # Deployed A10_ccr_v3 actor must match identically when OracleCapabilityEstimator is poisoned
    scen = build_default_scenario_catalog()["S4_rw_bias_stiction_test"]
    runner = EpisodeRunner(sc)
    ctrl_base, use_ora_base = build_v3_arm("A10_ccr_v3", sc, loaded, eps_g_nm=0.015)
    assert use_ora_base is False
    base_log = runner.run_episode(ctrl_base, scen, seed=200, record_trace=True)

    def _poison_oracle(*args: Any, **kwargs: Any) -> ActuatorCapabilityState:
        del args, kwargs
        return ActuatorCapabilityState(
            time_s=0.0,
            wheels=tuple(
                WheelCapability(
                    axis_body=np.eye(3)[i],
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

    monkeypatch.setattr(OracleCapabilityEstimator, "estimate", _poison_oracle)
    ctrl_pois, _ = build_v3_arm("A10_ccr_v3", sc, loaded, eps_g_nm=0.015)
    pois_log = runner.run_episode(ctrl_pois, scen, seed=200, record_trace=True)
    for sb, sp in zip(base_log.steps, pois_log.steps, strict=True):
        np.testing.assert_array_equal(sb.rw_torque_cmd_nm, sp.rw_torque_cmd_nm)
        np.testing.assert_array_equal(sb.mtq_dipole_cmd_am2, sp.mtq_dipole_cmd_am2)


def test_v3_sac_vectorized_determinism_and_atomic_resume(tmp_path: Path) -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    env_cfg = V3EnvTrainConfig(
        arm_id="A10b_asym_critic",
        eps_g_nm=0.015,
        episode_duration_s=10.0,
    )
    sac_full = V3SACConfig(
        total_steps=200,
        warmup_steps=40,
        n_envs=2,
        batch_size=32,
        buffer_size=1_000,
        utd_ratio=0.5,
        seed=90102,
        eval_milestones=(100, 200),
        checkpoint_every_steps=100,
    )

    dir_a = tmp_path / "run_a"
    dir_b = tmp_path / "run_b"
    res_a = train_v3_sac(
        sc_config_path=SPACECRAFT_YAML,
        sc_config=sc,
        train_config=env_cfg,
        sac_config=sac_full,
        checkpoint_dir=dir_a,
        resume=False,
    )
    res_b = train_v3_sac(
        sc_config_path=SPACECRAFT_YAML,
        sc_config=sc,
        train_config=env_cfg,
        sac_config=sac_full,
        checkpoint_dir=dir_b,
        resume=False,
    )
    assert res_a.weights_sha256 == res_b.weights_sha256

    # Interrupted cleanly at 100 steps (episode boundary) and resumed bit-identically to 200 steps
    dir_res = tmp_path / "run_resume"
    train_v3_sac(
        sc_config_path=SPACECRAFT_YAML,
        sc_config=sc,
        train_config=env_cfg,
        sac_config=sac_full,
        checkpoint_dir=dir_res,
        resume=False,
        max_session_steps=100,
    )
    assert (dir_res / "milestones" / "step_0000100" / "policy_weights.npz").exists()
    assert (dir_res / "training_state.pt").exists()

    # Changing seed mismatches config_hash and must fail loudly
    with pytest.raises(ValueError, match="config_hash mismatch"):
        train_v3_sac(
            sc_config_path=SPACECRAFT_YAML,
            sc_config=sc,
            train_config=env_cfg,
            sac_config=V3SACConfig(
                total_steps=200,
                warmup_steps=40,
                n_envs=2,
                batch_size=32,
                buffer_size=1_000,
                utd_ratio=0.5,
                seed=90101,
                eval_milestones=(100, 200),
                checkpoint_every_steps=100,
            ),
            checkpoint_dir=dir_res,
            resume=True,
        )

    res_resumed = train_v3_sac(
        sc_config_path=SPACECRAFT_YAML,
        sc_config=sc,
        train_config=env_cfg,
        sac_config=sac_full,
        checkpoint_dir=dir_res,
        resume=True,
    )
    assert res_resumed.weights_sha256 == res_a.weights_sha256
    assert (dir_res / "policy_weights.npz").exists()
    assert (dir_res / "policy_meta.json").exists()
    assert (dir_res / "milestones" / "step_0000200" / "policy_weights.npz").exists()
