"""V3 fault-space RL training environment, asymmetric critic state, and parallel env pool.

Enforces pre-registered P8 invariants:
- Sampling strictly restricted to `train` region (`FaultSpace` seeds 1000..4999; zero held-out
  test/val/stress/reserve or quarantined 100..109 access).
- Actor observations ALWAYS use the 30-dim deployed observation layout (`OBS_DIM = 30`).
- `A10a_clean_obs` (`obs_mode="clean"`), `A10b_asym_critic` (`obs_mode="asymmetric"`, 49-dim
  privileged critic observation), and standard `"noisy"` arms (`A4`, `A6`, `A9`, `A10-eps0.025`,
  `A10-lqr_backbone`, `A10-noise_trained`) ALL run with their identical configured gate/RTA and
  supervisor in the training loop and identical v2 reward function (`RESEARCH_PROTOCOL_V3.md` §5.4).
"""

from __future__ import annotations

import multiprocessing as mp
import os
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

from adcs.control import V3_DEFAULT_EPS_G_NM, build_v3_arm
from adcs.control.reference import NadirReferenceGenerator, compute_attitude_error
from adcs.control.residual_rl.policy import ACTION_DIM, OBS_DIM
from adcs.estimation import (
    CapabilityEstimatorConfig,
    MEKFConfig,
    MultiplicativeEKF,
    OnlineCapabilityEstimator,
    OracleCapabilityEstimator,
)
from adcs.faults import (
    SEED_RANGES,
    UNIT_DIM,
    ConcreteStratumName,
    FaultInjector,
    FaultSpace,
    RegionName,
    decode_unit_vector,
)
from adcs.interfaces.types import (
    ActuatorCapabilityState,
    ActuatorCommand,
    EstimatorOutput,
    SensorMeasurement,
)
from adcs.sensors import SensorSuite, SensorSuiteConfig
from adcs.simulation.fast import FastSimulatorBackend
from adcs.utils.config import SpacecraftConfig, load_spacecraft_config
from adcs.utils.quaternion import quat_from_axis_angle, quat_multiply
from adcs.utils.seeding import SeedManager

ObsMode = Literal["noisy", "clean", "asymmetric"]

PRIVILEGED_EXTRA_DIM = 19
CRITIC_OBS_DIM_ASYM = OBS_DIM + PRIVILEGED_EXTRA_DIM  # 30 + 19 = 49

DEFAULT_TRAIN_STRATUM_WEIGHTS: tuple[tuple[ConcreteStratumName, float], ...] = (
    ("nominal", 0.20),
    ("bias_stiction", 0.20),
    ("partial_eff", 0.20),
    ("combined", 0.20),
    ("mismatch", 0.20),
)


def default_obs_mode_for_arm(arm_id: str) -> ObsMode:
    """Return canonical training observation mode for each pre-registered v3 learned arm."""
    if arm_id == "A10a_clean_obs":
        return "clean"
    if arm_id == "A10b_asym_critic":
        return "asymmetric"
    return "noisy"


@dataclass(frozen=True)
class V3EnvTrainConfig:
    """Configuration for V3 training environment across all learned arms."""

    arm_id: str = "A10b_asym_critic"
    eps_g_nm: float = V3_DEFAULT_EPS_G_NM
    region: RegionName = "train"
    episode_duration_s: float = 100.0
    obs_mode: ObsMode | None = None
    use_kulhavy_directional_forgetting: bool = True
    stratum_weights: tuple[tuple[ConcreteStratumName, float], ...] = DEFAULT_TRAIN_STRATUM_WEIGHTS
    # Unchanged v2 reward weights applied uniformly across learned arms (RESEARCH_PROTOCOL §5.4)
    w_att: float = 2.5
    att_log_scale_rad: float = 0.03
    w_rate: float = 4.0
    w_rl_effort: float = 6.0
    w_sat: float = 0.15
    w_gate_align: float = 2.0
    w_action_smooth: float = 0.05

    @property
    def resolved_obs_mode(self) -> ObsMode:
        return default_obs_mode_for_arm(self.arm_id) if self.obs_mode is None else self.obs_mode

    @property
    def critic_obs_dim(self) -> int:
        return CRITIC_OBS_DIM_ASYM if self.resolved_obs_mode == "asymmetric" else OBS_DIM


class V3ResidualEnv:
    """Single-instance V3 training environment over disjoint `train` FaultSpace."""

    def __init__(
        self,
        sc_config: SpacecraftConfig,
        train_config: V3EnvTrainConfig | None = None,
        sensor_config: SensorSuiteConfig | None = None,
        mekf_config: MEKFConfig | None = None,
    ) -> None:
        self.sc_cfg = sc_config
        self.cfg = V3EnvTrainConfig() if train_config is None else train_config
        if self.cfg.region != "train":
            raise ValueError(
                f"V3ResidualEnv strictly permits region='train', got {self.cfg.region!r}."
            )
        weights = np.array([w for _, w in self.cfg.stratum_weights], dtype=np.float64)
        if len(weights) == 0 or float(np.sum(weights)) <= 0.0 or np.any(weights < 0.0):
            raise ValueError(f"Invalid stratum_weights: {self.cfg.stratum_weights!r}")
        self._strata: tuple[ConcreteStratumName, ...] = tuple(
            s for s, _ in self.cfg.stratum_weights
        )
        self._stratum_probs = weights / float(np.sum(weights))

        self.obs_mode: ObsMode = self.cfg.resolved_obs_mode
        self.critic_obs_dim: int = self.cfg.critic_obs_dim
        self.dt = float(sc_config.simulation.control_period_s)
        self.max_steps = int(round(self.cfg.episode_duration_s / self.dt))

        self._controller, self._use_oracle_cap = build_v3_arm(
            self.cfg.arm_id,
            sc_config,
            policy=None,
            eps_g_nm=float(self.cfg.eps_g_nm),
        )
        if not hasattr(self._controller, "build_observation_and_context") or not hasattr(
            self._controller, "apply_raw_action"
        ):
            raise ValueError(f"Arm {self.cfg.arm_id!r} is not a policy-trainable residual arm.")

        self._rng = SeedManager(SEED_RANGES["train"][0]).spawn_rng("v3_env_train")
        self._sim: FastSimulatorBackend | None = None
        self._ref_gen = NadirReferenceGenerator()
        self._sensors = SensorSuite(sensor_config, n_rw=sc_config.reaction_wheels.count)
        self._mekf = MultiplicativeEKF(mekf_config)
        self._online_cap = OnlineCapabilityEstimator(
            sc_config,
            cfg=CapabilityEstimatorConfig.from_spacecraft(
                sc_config,
                use_kulhavy_directional_forgetting=bool(self.cfg.use_kulhavy_directional_forgetting),
            ),
        )
        self._oracle_cap = OracleCapabilityEstimator(sc_config)
        self._injector = FaultInjector(sc_config, ())

        self._step_idx = 0
        self._ep_return = 0.0
        self._cached_ctx: dict[str, object] = {}
        self._cached_est: EstimatorOutput | None = None
        self._cached_cap: Any = None
        self._cached_meas: SensorMeasurement | None = None
        self._last_cmd: ActuatorCommand | None = None
        self._prev_action = np.zeros(ACTION_DIM, dtype=np.float64)
        self._current_inertia_scale = np.ones(3, dtype=np.float64)
        self._last_sample_seed = SEED_RANGES["train"][0]

    def _build_observations(self) -> tuple[np.ndarray, np.ndarray]:
        assert self._sim is not None
        truth = self._sim.get_truth_state()
        act_faults, sens_faults = self._injector.evaluate(truth.time_s)
        self._sim.set_fault_state(act_faults)
        ref = self._ref_gen.compute(truth.time_s, truth.position_eci_m, truth.velocity_eci_m_s)
        n_rw = self.sc_cfg.reaction_wheels.count
        cap_ora: ActuatorCapabilityState | None = None

        if self.obs_mode == "clean":
            meas = SensorMeasurement(
                time_s=truth.time_s,
                gyro_rad_s=truth.omega_body_rad_s.copy(),
                gyro_valid=True,
                star_tracker_q_ib=truth.q_ib.copy(),
                star_tracker_valid=True,
                star_tracker_age_s=0.0,
                mag_body_t=truth.b_field_body_t.copy(),
                mag_valid=True,
                rw_speed_rad_s=truth.wheel_speed_rad_s.copy(),
                rw_speed_valid=(True,) * n_rw,
            )
            est_out = EstimatorOutput(
                time_s=truth.time_s,
                q_ib_est=truth.q_ib.copy(),
                omega_body_est_rad_s=truth.omega_body_rad_s.copy(),
                gyro_bias_est_rad_s=np.zeros(3, dtype=np.float64),
                attitude_cov_rad2=np.eye(3, dtype=np.float64) * 1e-10,
                rate_cov_rad2_s2=np.eye(3, dtype=np.float64) * 1e-10,
                attitude_std_rad=np.full(3, 1e-5, dtype=np.float64),
                rate_std_rad_s=np.full(3, 1e-5, dtype=np.float64),
                gamma_obs=1.0,
                sensor_status={"gyro": True, "star_tracker": True, "magnetometer": True},
                data_age_s=0.0,
                valid=True,
            )
            cap = self._oracle_cap.estimate(
                time_s=truth.time_s,
                measurement=meas,
                last_command=self._last_cmd,
                b_field_body_t=truth.b_field_body_t,
                dt_s=self.dt,
                truth_override={
                    "actuator_faults": act_faults,
                    "wheel_momentum_nms": truth.wheel_momentum_nms,
                    "b_field_body_t": truth.b_field_body_t,
                },
            )
            cap_ora = cap
        else:
            meas = self._sensors.measure(truth, dt_s=self.dt, faults=sens_faults)
            est_out = self._mekf.update(meas, dt_s=self.dt)
            if self._use_oracle_cap or self.obs_mode == "asymmetric":
                cap_ora = self._oracle_cap.estimate(
                    time_s=truth.time_s,
                    measurement=meas,
                    last_command=self._last_cmd,
                    b_field_body_t=truth.b_field_body_t,
                    dt_s=self.dt,
                    truth_override={
                        "actuator_faults": act_faults,
                        "wheel_momentum_nms": truth.wheel_momentum_nms,
                        "b_field_body_t": truth.b_field_body_t,
                    },
                )
            else:
                cap_ora = None

            if self._use_oracle_cap:
                assert cap_ora is not None
                cap = cap_ora
            else:
                cap = self._online_cap.estimate(
                    time_s=truth.time_s,
                    measurement=meas,
                    last_command=self._last_cmd,
                    b_field_body_t=meas.mag_body_t,
                    dt_s=self.dt,
                )

        actor_obs, ctx = self._controller.build_observation_and_context(
            estimator_out=est_out,
            reference=ref,
            capability=cap,
            measurement=meas,
            dt_s=self.dt,
        )
        actor_f32 = actor_obs.astype(np.float32)

        if self.obs_mode == "asymmetric":
            assert cap_ora is not None
            true_err = compute_attitude_error(truth.q_ib, truth.omega_body_rad_s, ref)
            tau_lim = max(float(self.sc_cfg.reaction_wheels.torque_limit_nominal_nm), 1e-6)
            t_rot = np.clip(true_err.rotvec_rad / 0.5, -3.0, 3.0)
            t_rate = np.clip(true_err.omega_err_body_rad_s / 0.05, -3.0, 3.0)
            t_eff = np.clip(
                np.array([w.effectiveness_nom for w in cap_ora.wheels[:3]], dtype=np.float64),
                0.0,
                1.25,
            )
            t_bias = np.clip(
                np.array([w.bias_est_nm / tau_lim for w in cap_ora.wheels[:3]], dtype=np.float64),
                -2.0,
                2.0,
            )
            t_dir = np.clip(cap_ora.directional_margin_xyz, 0.0, 1.0)
            t_dist = np.clip(truth.disturbance_torque_body_nm / tau_lim, -3.0, 3.0)
            j_dev = float(
                np.clip(
                    np.sqrt(np.mean(np.square(self._current_inertia_scale - 1.0))) / 0.30,
                    0.0,
                    2.0,
                )
            )
            priv = np.concatenate(
                [
                    t_rot,
                    t_rate,
                    t_eff,
                    t_bias,
                    t_dir,
                    t_dist,
                    np.array([j_dev], dtype=np.float64),
                ]
            ).astype(np.float32)
            priv = np.where(np.isfinite(priv), priv, np.float32(0.0))
            critic_f32 = np.concatenate([actor_f32, priv]).astype(np.float32)
            assert critic_f32.shape == (CRITIC_OBS_DIM_ASYM,)
        else:
            critic_f32 = actor_f32

        self._cached_ctx = ctx
        self._cached_est = est_out
        self._cached_cap = cap
        self._cached_meas = meas
        return actor_f32, critic_f32

    def reset(
        self,
        *,
        seed: int | None = None,
    ) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
        if seed is not None:
            self._rng = SeedManager(int(seed)).spawn_rng("v3_env_train")

        lo, hi = SEED_RANGES["train"]
        sample_seed = int(self._rng.integers(lo, hi + 1))
        FaultSpace.validate_region_seed("train", sample_seed, 1)
        self._last_sample_seed = sample_seed

        stratum_idx = int(self._rng.choice(len(self._strata), p=self._stratum_probs))
        stratum = self._strata[stratum_idx]
        u = self._rng.random(UNIT_DIM, dtype=np.float64)
        fs = decode_unit_vector(
            u,
            region="train",
            stratum=stratum,
            sample_seed=sample_seed,
            duration_s=self.cfg.episode_duration_s,
        )

        self._current_inertia_scale = np.asarray(fs.inertia_scale_xyz, dtype=np.float64)
        inertia_true = self.sc_cfg.inertia_matrix_kg_m2 * np.diag(self._current_inertia_scale)
        self._sim = FastSimulatorBackend(
            self.sc_cfg,
            inertia_override_kg_m2=inertia_true,
            residual_dipole_override_am2=np.asarray(fs.residual_dipole_am2, dtype=np.float64),
            rw_time_constant_override_s=(
                self.sc_cfg.reaction_wheels.time_constant_s * fs.rw_time_constant_scale
            ),
        )
        self._injector = FaultInjector(self.sc_cfg, fs.events)

        nu0 = float(self._rng.uniform(0.0, 360.0))
        st0 = self._sim.reset(true_anomaly_deg_init=nu0)
        self._ref_gen.reset()
        ref0 = self._ref_gen.compute(st0.time_s, st0.position_eci_m, st0.velocity_eci_m_s)

        ax = self._rng.normal(size=3)
        ax /= max(float(np.linalg.norm(ax)), 1e-9)
        q_init = quat_multiply(
            ref0.q_ir,
            quat_from_axis_angle(ax, np.deg2rad(fs.initial_attitude_err_deg)),
        )
        w_dir = self._rng.normal(size=3)
        w_dir /= max(float(np.linalg.norm(w_dir)), 1e-9)
        w_init = ref0.omega_ref_inertial_in_ref_rad_s + w_dir * fs.initial_rate_err_rad_s
        h_init = np.asarray(fs.initial_wheel_momentum_nms, dtype=np.float64)

        self._sim.reset(
            q_ib_init=q_init,
            omega_body_init=w_init,
            wheel_momentum_init=h_init,
            true_anomaly_deg_init=nu0,
        )
        self._ref_gen.reset()
        sens_seed = int(self._rng.integers(lo, hi + 1))
        self._sensors.reset(seed=sens_seed, q_ib_init=q_init)
        self._mekf.reset(q_ib_init=q_init, omega_init=w_init, time_s=0.0)
        self._online_cap.reset()
        self._oracle_cap.reset()
        self._controller.reset()

        self._step_idx = 0
        self._ep_return = 0.0
        self._last_cmd = None
        self._prev_action = np.zeros(ACTION_DIM, dtype=np.float64)

        actor_obs, critic_obs = self._build_observations()
        return (
            actor_obs,
            critic_obs,
            {
                "stratum": stratum,
                "sample_seed": sample_seed,
                "fault_sample_id": fs.fault_sample_id,
                "critic_obs": critic_obs,
            },
        )

    def step(
        self, action: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray, float, bool, bool, dict[str, Any]]:
        assert (
            self._sim is not None
            and self._cached_est is not None
            and self._cached_meas is not None
        )
        act = np.clip(np.asarray(action, dtype=np.float64), -1.0, 1.0)
        ctrl_out = self._controller.apply_raw_action(
            raw_action_norm=act,
            ctx=self._cached_ctx,
            estimator_out=self._cached_est,
            capability=self._cached_cap,
            measurement=self._cached_meas,
            dt_s=self.dt,
        )
        self._last_cmd = ctrl_out.command
        truth = self._sim.step(
            ctrl_out.command.rw_torque_cmd_nm,
            ctrl_out.command.mtq_dipole_cmd_am2,
            dt_s=self.dt,
        ).truth
        self._step_idx += 1

        ref_next = self._ref_gen.compute(truth.time_s, truth.position_eci_m, truth.velocity_eci_m_s)
        true_err = compute_attitude_error(truth.q_ib, truth.omega_body_rad_s, ref_next)
        att_rad = true_err.geodesic_angle_rad
        rate_norm = float(np.linalg.norm(true_err.omega_err_body_rad_s))

        sat_flag = (
            1.0
            if (
                any(truth.actuator_status.rw_torque_saturated)
                or any(truth.actuator_status.rw_momentum_saturated)
            )
            else 0.0
        )
        rl_raw = ctrl_out.gate_decision.tau_rl_raw_nm
        rl_gated = ctrl_out.gate_decision.tau_rl_gated_nm
        rl_scale = max(float(self._controller._action_scale_nm), 1e-6)
        rl_raw_n = rl_raw / rl_scale
        rl_diff_n = (rl_raw - rl_gated) / rl_scale
        act_delta_sq = float(np.sum(np.square(act - self._prev_action)))

        reward = (
            -self.cfg.w_att * float(np.log1p(att_rad / self.cfg.att_log_scale_rad))
            - self.cfg.w_rate * rate_norm
            - (self.cfg.w_rl_effort * 0.0036) * float(np.dot(rl_raw_n, rl_raw_n))
            - self.cfg.w_sat * sat_flag
            - (self.cfg.w_gate_align * 0.06) * float(np.linalg.norm(rl_diff_n))
            - self.cfg.w_action_smooth * act_delta_sq
        )
        self._prev_action = act.copy()
        self._ep_return += float(reward)

        terminated = bool(att_rad > np.deg2rad(150.0) or rate_norm > 1.0)
        if terminated:
            reward -= 25.0
            self._ep_return -= 25.0
        truncated = self._step_idx >= self.max_steps

        next_actor, next_critic = self._build_observations()
        info: dict[str, Any] = {
            "att_err_deg": float(np.rad2deg(att_rad)),
            "rate_err_rad_s": rate_norm,
            "rho": ctrl_out.gate_decision.rho,
            "alpha": ctrl_out.gate_decision.alpha,
            "mode": ctrl_out.mode.value,
            "episode_return": self._ep_return,
            "episode_length": self._step_idx,
            "critic_obs": next_critic,
        }
        return next_actor, next_critic, float(reward), terminated, truncated, info


def _env_worker_main(
    conn: Any,
    sc_config_path_str: str,
    train_cfg: V3EnvTrainConfig,
    worker_seed: int,
    ep_start_idx: int,
) -> None:
    for _env_var in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ):
        os.environ.setdefault(_env_var, "1")

    sc_cfg = load_spacecraft_config(sc_config_path_str)
    env = V3ResidualEnv(sc_cfg, train_cfg)
    ep_idx = int(ep_start_idx)
    actor_obs, critic_obs, _ = env.reset(seed=worker_seed + ep_idx * 17)

    try:
        while True:
            cmd, payload = conn.recv()
            if cmd == "step":
                n_act, n_crit, rew, term, trunc, info = env.step(payload)
                done = term or trunc
                if done:
                    ep_idx += 1
                    r_act, r_crit, _ = env.reset(seed=worker_seed + ep_idx * 17)
                    conn.send(
                        (
                            r_act,
                            r_crit,
                            n_act,
                            n_crit,
                            rew,
                            term,
                            trunc,
                            info["episode_return"],
                            info["episode_length"],
                            info["att_err_deg"],
                            ep_idx,
                        )
                    )
                else:
                    conn.send(
                        (
                            n_act,
                            n_crit,
                            n_act,
                            n_crit,
                            rew,
                            False,
                            False,
                            0.0,
                            0,
                            info["att_err_deg"],
                            ep_idx,
                        )
                    )
            elif cmd == "get_init":
                conn.send((actor_obs, critic_obs, ep_idx))
            elif cmd == "close":
                conn.close()
                break
    except EOFError:
        pass


class SubprocV3EnvPool:
    """Vectorized V3 training pool supporting n_envs=1 inline or Windows-spawn Pipe workers."""

    def __init__(
        self,
        *,
        sc_config_path: str | os.PathLike[str],
        sc_config: SpacecraftConfig,
        train_config: V3EnvTrainConfig,
        n_envs: int,
        base_seed: int,
        ep_counters: list[int] | None = None,
    ) -> None:
        if n_envs < 1:
            raise ValueError(f"n_envs must be >= 1, got {n_envs}")
        self.n_envs = int(n_envs)
        self.train_cfg = train_config
        self.critic_obs_dim = train_config.critic_obs_dim
        self.action_scale_nm: float
        self._closed = False
        self._ep_counters = (
            [0] * self.n_envs if ep_counters is None else [int(c) for c in ep_counters]
        )

        # Resolve action scale cleanly once from arm factory
        probe_ctrl, _ = build_v3_arm(
            train_config.arm_id,
            sc_config,
            policy=None,
            eps_g_nm=float(train_config.eps_g_nm),
        )
        self.action_scale_nm = float(probe_ctrl._action_scale_nm)

        self._inline_env: V3ResidualEnv | None = None
        self._conns: list[Any] = []
        self._procs: list[Any] = []
        self._actor_obs = np.zeros((self.n_envs, OBS_DIM), dtype=np.float32)
        self._critic_obs = np.zeros((self.n_envs, self.critic_obs_dim), dtype=np.float32)

        if self.n_envs == 1:
            self._inline_env = V3ResidualEnv(sc_config, train_config)
            a0, c0, _ = self._inline_env.reset(seed=base_seed + self._ep_counters[0] * 17)
            self._actor_obs[0] = a0
            self._critic_obs[0] = c0
        else:
            ctx = mp.get_context("spawn")
            sc_path_str = os.fspath(sc_config_path)
            for i in range(self.n_envs):
                parent_conn, child_conn = ctx.Pipe()
                w_seed = int(base_seed + i * 10_007)
                proc = ctx.Process(
                    target=_env_worker_main,
                    args=(child_conn, sc_path_str, train_config, w_seed, self._ep_counters[i]),
                    daemon=True,
                )
                proc.start()
                child_conn.close()
                self._conns.append(parent_conn)
                self._procs.append(proc)
            for i, conn in enumerate(self._conns):
                conn.send(("get_init", None))
                a0, c0, ep_i = conn.recv()
                self._actor_obs[i] = a0
                self._critic_obs[i] = c0
                self._ep_counters[i] = int(ep_i)
        self._base_seed = int(base_seed)

    @property
    def ep_counters(self) -> list[int]:
        return list(self._ep_counters)

    def current_obs(self) -> tuple[np.ndarray, np.ndarray]:
        return self._actor_obs.copy(), self._critic_obs.copy()

    def step(
        self, actions: np.ndarray
    ) -> tuple[
        np.ndarray,
        np.ndarray,
        np.ndarray,
        np.ndarray,
        np.ndarray,
        np.ndarray,
        list[dict[str, Any]],
    ]:
        acts = np.asarray(actions, dtype=np.float64)
        rewards = np.zeros(self.n_envs, dtype=np.float32)
        terminateds = np.zeros(self.n_envs, dtype=bool)
        truncateds = np.zeros(self.n_envs, dtype=bool)
        final_actors = np.zeros((self.n_envs, OBS_DIM), dtype=np.float32)
        final_critics = np.zeros((self.n_envs, self.critic_obs_dim), dtype=np.float32)
        completed: list[dict[str, Any]] = []

        if self._inline_env is not None:
            n_act, n_crit, rew, term, trunc, info = self._inline_env.step(acts[0])
            final_actors[0] = n_act
            final_critics[0] = n_crit
            rewards[0] = float(rew)
            terminateds[0] = term
            truncateds[0] = trunc
            if term or trunc:
                self._ep_counters[0] += 1
                completed.append(
                    {
                        "env_idx": 0,
                        "return": float(info["episode_return"]),
                        "length": int(info["episode_length"]),
                        "final_att_err_deg": float(info["att_err_deg"]),
                    }
                )
                r_act, r_crit, _ = self._inline_env.reset(
                    seed=self._base_seed + self._ep_counters[0] * 17
                )
                self._actor_obs[0] = r_act
                self._critic_obs[0] = r_crit
            else:
                self._actor_obs[0] = n_act
                self._critic_obs[0] = n_crit
        else:
            for i, conn in enumerate(self._conns):
                conn.send(("step", acts[i]))
            for i, conn in enumerate(self._conns):
                r_act, r_crit, f_act, f_crit, rew, term, trunc, ep_ret, ep_len, att_d, ep_i = (
                    conn.recv()
                )
                self._actor_obs[i] = r_act
                self._critic_obs[i] = r_crit
                final_actors[i] = f_act
                final_critics[i] = f_crit
                rewards[i] = float(rew)
                terminateds[i] = bool(term)
                truncateds[i] = bool(trunc)
                self._ep_counters[i] = int(ep_i)
                if term or trunc:
                    completed.append(
                        {
                            "env_idx": i,
                            "return": float(ep_ret),
                            "length": int(ep_len),
                            "final_att_err_deg": float(att_d),
                        }
                    )

        return (
            self._actor_obs.copy(),
            self._critic_obs.copy(),
            final_actors,
            final_critics,
            rewards,
            terminateds,
            completed,
        )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for conn in self._conns:
            try:
                conn.send(("close", None))
            except Exception:
                pass
            try:
                conn.close()
            except Exception:
                pass
        for proc in self._procs:
            proc.join(timeout=5.0)
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=2.0)

    def __enter__(self) -> SubprocV3EnvPool:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        del exc_type, exc, tb
        self.close()
