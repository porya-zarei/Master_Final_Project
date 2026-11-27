"""V3-P8 Vectorized Asymmetric Soft Actor-Critic (SAC) Trainer.

Supports symmetric (`obs_mode in {"noisy", "clean"}`, `critic_obs_dim == 30`) and asymmetric
privileged-critic (`obs_mode == "asymmetric"`, `critic_obs_dim == 49` for `A10b_asym_critic`)
training under strict deployment separation:
- The exported `TorchMLPResidualPolicy` (`30 -> 64 -> 64 -> 3`) reads ONLY the 30-dim
  onboard actor observation and NEVER accesses privileged critic state.
- Captures `run_metadata` BEFORE creating any output directories so clean-tree runs record
  `git_dirty: false`.
- Supports atomic `.tmp -> os.replace` checkpoint/resume and multi-milestone NPZ snapshots.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

os.environ.setdefault("TORCH_COMPILE_DISABLE", "1")
os.environ.setdefault(
    "TORCHINDUCTOR_CACHE_DIR",
    os.path.join(tempfile.gettempdir(), "torchinductor_adcs"),
)

import torch  # noqa: E402
import torch.nn as nn  # noqa: E402
import torch.nn.functional as F  # noqa: E402

from adcs.control.residual_rl.policy import (  # noqa: E402
    ACTION_DIM,
    OBS_DIM,
    NumpyMLPWeights,
    TorchMLPResidualPolicy,
)
from adcs.training.v3_env import SubprocV3EnvPool, V3EnvTrainConfig  # noqa: E402
from adcs.utils.config import SpacecraftConfig  # noqa: E402
from adcs.utils.logging import capture_run_metadata, write_jsonl  # noqa: E402
from adcs.utils.seeding import sha256_canonical  # noqa: E402

_HALF_LOG_2PI = 0.5 * math.log(2.0 * math.pi)


@dataclass(frozen=True)
class V3SACConfig:
    """Hyperparameters and resume/milestone controls for V3-P8 vectorized SAC."""

    total_steps: int = 150_000
    warmup_steps: int = 2_000
    n_envs: int = 4
    batch_size: int = 256
    buffer_size: int = 200_000
    gamma: float = 0.99
    tau_polyak: float = 0.005
    actor_lr: float = 3e-4
    critic_lr: float = 3e-4
    alpha_lr: float = 3e-4
    hidden_dim: int = 64
    critic_hidden_dim: int = 128
    utd_ratio: float = 0.5
    seed: int = 90101
    cosine_lr_decay: bool = True
    target_entropy_scale: float = 1.0
    eval_milestones: tuple[int, ...] = (30_000, 60_000, 100_000, 150_000, 200_000)
    checkpoint_every_steps: int = 25_000
    prune_replay_buffer_on_finish: bool = False
    require_clean_tree: bool = False


@dataclass
class V3SACTrainResult:
    """Artifacts returned after vectorized asymmetric/symmetric SAC training."""

    policy: TorchMLPResidualPolicy
    weights_sha256: str
    checkpoint_dir: Path | None
    milestone_dirs: dict[int, Path]
    episode_returns: list[float]
    wall_time_s: float
    steps_per_sec: float
    npz_file_sha256: str = ""
    pt_file_sha256: str = ""
    pt_archive_path: Path | None = None


class _FastSquashedGaussianActor(nn.Module):
    """Lightweight 30-dim squashed-Gaussian MLP actor without Python Distribution overhead."""

    def __init__(self, obs_dim: int, act_dim: int, hidden: int = 64) -> None:
        super().__init__()
        self.fc1 = nn.Linear(obs_dim, hidden)
        self.fc2 = nn.Linear(hidden, hidden)
        self.mean = nn.Linear(hidden, act_dim)
        self.log_std = nn.Linear(hidden, act_dim)
        nn.init.uniform_(self.mean.weight, -3e-3, 3e-3)
        nn.init.zeros_(self.mean.bias)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        h = F.relu(self.fc1(x))
        h = F.relu(self.fc2(h))
        mean = self.mean(h)
        log_std = torch.clamp(self.log_std(h), -5.0, 2.0)
        return mean, log_std

    def sample(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        mean, log_std = self.forward(x)
        std = log_std.exp()
        eps = torch.randn_like(mean)
        u = mean + std * eps
        a = torch.tanh(u)
        log_prob = -0.5 * eps.pow(2) - _HALF_LOG_2PI - log_std - torch.log(1.0 - a.pow(2) + 1e-6)
        return a, log_prob.sum(dim=-1, keepdim=True)

    def to_numpy_weights(self) -> NumpyMLPWeights:
        return NumpyMLPWeights(
            w1=self.fc1.weight.detach().cpu().numpy().astype(np.float64),
            b1=self.fc1.bias.detach().cpu().numpy().astype(np.float64),
            w2=self.fc2.weight.detach().cpu().numpy().astype(np.float64),
            b2=self.fc2.bias.detach().cpu().numpy().astype(np.float64),
            w_mean=self.mean.weight.detach().cpu().numpy().astype(np.float64),
            b_mean=self.mean.bias.detach().cpu().numpy().astype(np.float64),
        )


class _AsymmetricTwinCritic(nn.Module):
    """Twin Q-critics accepting symmetric (30-dim) or privileged asymmetric (49-dim) inputs."""

    def __init__(self, critic_obs_dim: int, act_dim: int, hidden: int = 128) -> None:
        super().__init__()
        self.q1 = nn.Sequential(
            nn.Linear(critic_obs_dim + act_dim, hidden),
            nn.ReLU(),
            nn.Linear(hidden, hidden),
            nn.ReLU(),
            nn.Linear(hidden, 1),
        )
        self.q2 = nn.Sequential(
            nn.Linear(critic_obs_dim + act_dim, hidden),
            nn.ReLU(),
            nn.Linear(hidden, hidden),
            nn.ReLU(),
            nn.Linear(hidden, 1),
        )

    def forward(
        self, critic_obs: torch.Tensor, act: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor]:
        xu = torch.cat([critic_obs, act], dim=-1)
        return self.q1(xu), self.q2(xu)


class _AsymmetricReplayBuffer:
    """Circular numpy replay buffer storing aligned (actor_obs, critic_obs) transitions."""

    def __init__(
        self,
        capacity: int,
        actor_obs_dim: int,
        critic_obs_dim: int,
        act_dim: int,
        seed: int,
    ) -> None:
        self.capacity = int(capacity)
        self.actor_obs = np.zeros((capacity, actor_obs_dim), dtype=np.float32)
        self.next_actor_obs = np.zeros((capacity, actor_obs_dim), dtype=np.float32)
        self.critic_obs = np.zeros((capacity, critic_obs_dim), dtype=np.float32)
        self.next_critic_obs = np.zeros((capacity, critic_obs_dim), dtype=np.float32)
        self.act = np.zeros((capacity, act_dim), dtype=np.float32)
        self.rew = np.zeros((capacity, 1), dtype=np.float32)
        self.done = np.zeros((capacity, 1), dtype=np.float32)
        self.ptr = 0
        self.size = 0
        self._rng = np.random.default_rng(seed)

    def add_batch(
        self,
        actor_obs: np.ndarray,
        critic_obs: np.ndarray,
        act: np.ndarray,
        rew: np.ndarray,
        next_actor_obs: np.ndarray,
        next_critic_obs: np.ndarray,
        terminated: np.ndarray,
    ) -> None:
        n = int(actor_obs.shape[0])
        idx = (np.arange(n) + self.ptr) % self.capacity
        self.actor_obs[idx] = actor_obs
        self.critic_obs[idx] = critic_obs
        self.act[idx] = act
        self.rew[idx, 0] = rew
        self.next_actor_obs[idx] = next_actor_obs
        self.next_critic_obs[idx] = next_critic_obs
        self.done[idx, 0] = terminated.astype(np.float32)
        self.ptr = int((self.ptr + n) % self.capacity)
        self.size = min(self.size + n, self.capacity)

    def sample(self, batch_size: int) -> tuple[torch.Tensor, ...]:
        idx = self._rng.integers(0, self.size, size=batch_size)
        return (
            torch.from_numpy(self.actor_obs[idx]),
            torch.from_numpy(self.critic_obs[idx]),
            torch.from_numpy(self.act[idx]),
            torch.from_numpy(self.rew[idx]),
            torch.from_numpy(self.next_actor_obs[idx]),
            torch.from_numpy(self.next_critic_obs[idx]),
            torch.from_numpy(self.done[idx]),
        )

    def state_dict(self) -> dict[str, Any]:
        return {
            "actor_obs": self.actor_obs[: self.size].copy(),
            "next_actor_obs": self.next_actor_obs[: self.size].copy(),
            "critic_obs": self.critic_obs[: self.size].copy(),
            "next_critic_obs": self.next_critic_obs[: self.size].copy(),
            "act": self.act[: self.size].copy(),
            "rew": self.rew[: self.size].copy(),
            "done": self.done[: self.size].copy(),
            "ptr": self.ptr,
            "size": self.size,
            "rng_state": self._rng.bit_generator.state,
        }

    def load_state_dict(self, state: dict[str, Any]) -> None:
        s = int(state["size"])
        self.actor_obs[:s] = state["actor_obs"]
        self.next_actor_obs[:s] = state["next_actor_obs"]
        self.critic_obs[:s] = state["critic_obs"]
        self.next_critic_obs[:s] = state["next_critic_obs"]
        self.act[:s] = state["act"]
        self.rew[:s] = state["rew"]
        self.done[:s] = state["done"]
        self.ptr = int(state["ptr"])
        self.size = s
        self._rng.bit_generator.state = state["rng_state"]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65_536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _save_atomic_training_state(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".pt.tmp")
    torch.save(payload, tmp_path)
    os.replace(tmp_path, path)


def _export_policy_snapshot(
    *,
    actor: _FastSquashedGaussianActor,
    action_scale_nm: float,
    out_dir: Path,
    base_meta: dict[str, Any],
    env_step: int,
) -> tuple[TorchMLPResidualPolicy, str]:
    policy = TorchMLPResidualPolicy(
        actor.to_numpy_weights(),
        action_scale_nm=action_scale_nm,
        metadata={**base_meta, "env_step": int(env_step)},
    )
    weights_hash = policy.save(out_dir)
    return policy, weights_hash


def train_v3_sac(
    *,
    sc_config_path: str | os.PathLike[str],
    sc_config: SpacecraftConfig,
    train_config: V3EnvTrainConfig,
    sac_config: V3SACConfig | None = None,
    checkpoint_dir: str | Path | None = None,
    arm_label: str | None = None,
    resume: bool = True,
    max_session_steps: int | None = None,
    pt_archive_path: str | Path | None = None,
) -> V3SACTrainResult:
    """Train a 30-dim actor via vectorized symmetric/asymmetric SAC on `train` FaultSpace."""
    cfg = V3SACConfig() if sac_config is None else sac_config
    label = train_config.arm_id if arm_label is None else arm_label
    critic_obs_dim = train_config.critic_obs_dim

    # Capture run metadata BEFORE creating any output directories so git_dirty stays accurate
    config_hash = sha256_canonical(
        {
            "arm_label": label,
            "env": asdict(train_config),
            "sac": asdict(cfg),
        }
    )
    run_meta_obj = capture_run_metadata(config_hash)
    if cfg.require_clean_tree and run_meta_obj.git_dirty:
        raise RuntimeError(
            "train_v3_sac(require_clean_tree=True) refused to start on dirty working tree."
        )
    run_meta_dict = run_meta_obj.to_dict()

    try:
        torch.set_num_threads(1)
    except Exception:
        pass
    np.random.seed(cfg.seed)
    torch.manual_seed(cfg.seed)
    act_rng = np.random.default_rng(cfg.seed + 1)

    actor = _FastSquashedGaussianActor(OBS_DIM, ACTION_DIM, cfg.hidden_dim)
    critic = _AsymmetricTwinCritic(critic_obs_dim, ACTION_DIM, cfg.critic_hidden_dim)
    target_critic = _AsymmetricTwinCritic(critic_obs_dim, ACTION_DIM, cfg.critic_hidden_dim)
    target_critic.load_state_dict(critic.state_dict())

    actor_opt = torch.optim.Adam(actor.parameters(), lr=cfg.actor_lr)
    critic_opt = torch.optim.Adam(critic.parameters(), lr=cfg.critic_lr)
    target_entropy = -float(ACTION_DIM) * float(cfg.target_entropy_scale)
    log_alpha = torch.zeros(1, requires_grad=True)
    alpha_opt = torch.optim.Adam([log_alpha], lr=cfg.alpha_lr)

    buf = _AsymmetricReplayBuffer(
        cfg.buffer_size, OBS_DIM, critic_obs_dim, ACTION_DIM, seed=cfg.seed
    )

    out_path = None if checkpoint_dir is None else Path(checkpoint_dir)
    state_path = None if out_path is None else out_path / "training_state.pt"

    env_step = 0
    prior_wall_s = 0.0
    utd_accum = 0.0
    episode_returns: list[float] = []
    curve_records: list[dict[str, Any]] = []
    ep_counters: list[int] | None = None
    saved_milestones: set[int] = set()
    milestone_dirs: dict[int, Path] = {}

    if resume and state_path is not None and state_path.exists():
        ckpt = torch.load(state_path, weights_only=False)
        if ckpt.get("config_hash") != config_hash:
            raise ValueError(
                f"Resume config_hash mismatch in {state_path}: "
                f"{ckpt.get('config_hash')} != {config_hash}"
            )
        actor.load_state_dict(ckpt["actor"])
        critic.load_state_dict(ckpt["critic"])
        target_critic.load_state_dict(ckpt["target_critic"])
        actor_opt.load_state_dict(ckpt["actor_opt"])
        critic_opt.load_state_dict(ckpt["critic_opt"])
        with torch.no_grad():
            log_alpha.copy_(ckpt["log_alpha"])
        alpha_opt.load_state_dict(ckpt["alpha_opt"])
        buf.load_state_dict(ckpt["buffer"])
        act_rng.bit_generator.state = ckpt["act_rng_state"]
        torch.set_rng_state(ckpt["torch_rng_state"])
        env_step = int(ckpt["env_step"])
        prior_wall_s = float(ckpt.get("wall_time_s", 0.0))
        utd_accum = float(ckpt.get("utd_accum", 0.0))
        episode_returns = list(ckpt["episode_returns"])
        curve_records = list(ckpt["curve_records"])
        ep_counters = list(ckpt["ep_counters"])
        saved_milestones = set(int(m) for m in ckpt["saved_milestones"])
        if out_path is not None:
            for ms in sorted(saved_milestones):
                ms_dir = out_path / "milestones" / f"step_{ms:07d}"
                if ms_dir.exists():
                    milestone_dirs[ms] = ms_dir

    milestones_sorted = sorted(int(m) for m in cfg.eval_milestones if 0 < int(m) <= cfg.total_steps)
    next_ckpt_step = (
        ((env_step // max(cfg.checkpoint_every_steps, 1)) + 1) * cfg.checkpoint_every_steps
        if cfg.checkpoint_every_steps > 0
        else cfg.total_steps + 1
    )

    t0 = time.perf_counter()
    target_stop_step = (
        cfg.total_steps
        if max_session_steps is None
        else min(cfg.total_steps, env_step + int(max_session_steps))
    )
    with SubprocV3EnvPool(
        sc_config_path=sc_config_path,
        sc_config=sc_config,
        train_config=train_config,
        n_envs=cfg.n_envs,
        base_seed=cfg.seed,
        ep_counters=ep_counters,
    ) as pool:
        actor_obs, critic_obs = pool.current_obs()
        action_scale_nm = pool.action_scale_nm

        base_meta: dict[str, Any] = {
            "arm_label": label,
            "arm_id": train_config.arm_id,
            "obs_mode": train_config.resolved_obs_mode,
            "critic_obs_dim": critic_obs_dim,
            "env_config": asdict(train_config),
            "sac_config": asdict(cfg),
            "config_hash": config_hash,
            "run_metadata": run_meta_dict,
        }

        while env_step < target_stop_step:
            if env_step < cfg.warmup_steps:
                actions = act_rng.uniform(-1.0, 1.0, size=(cfg.n_envs, ACTION_DIM)).astype(
                    np.float32
                )
            else:
                with torch.no_grad():
                    obs_t = torch.from_numpy(actor_obs)
                    act_t, _ = actor.sample(obs_t)
                    actions = act_t.cpu().numpy().astype(np.float32)

            next_actor, next_critic, f_actor, f_critic, rews, terms, completed = pool.step(actions)
            buf.add_batch(actor_obs, critic_obs, actions, rews, f_actor, f_critic, terms)
            actor_obs = next_actor
            critic_obs = next_critic
            env_step += cfg.n_envs

            for ep_rec in completed:
                episode_returns.append(float(ep_rec["return"]))
                curve_records.append(
                    {
                        "episode": len(episode_returns),
                        "env_step": env_step,
                        **ep_rec,
                    }
                )

            if env_step >= cfg.warmup_steps and buf.size >= cfg.batch_size:
                if cfg.cosine_lr_decay:
                    frac = min(1.0, env_step / max(cfg.total_steps, 1))
                    cos_f = 0.5 * (1.0 + math.cos(math.pi * frac))
                    critic_opt.param_groups[0]["lr"] = (
                        0.1 * cfg.critic_lr + (0.9 * cfg.critic_lr) * cos_f
                    )
                    actor_opt.param_groups[0]["lr"] = (
                        0.1 * cfg.actor_lr + (0.9 * cfg.actor_lr) * cos_f
                    )

                utd_accum += float(cfg.n_envs) * float(cfg.utd_ratio)
                n_updates = int(math.floor(utd_accum + 1e-12))
                utd_accum = max(0.0, utd_accum - n_updates)

                for _ in range(n_updates):
                    b_act_obs, b_crt_obs, b_act, b_rew, b_n_act_obs, b_n_crt_obs, b_done = (
                        buf.sample(cfg.batch_size)
                    )
                    alpha_ent = log_alpha.exp().detach()

                    with torch.no_grad():
                        next_a, next_lp = actor.sample(b_n_act_obs)
                        tq1, tq2 = target_critic(b_n_crt_obs, next_a)
                        min_tq = torch.min(tq1, tq2) - alpha_ent * next_lp
                        y = b_rew + cfg.gamma * (1.0 - b_done) * min_tq

                    q1, q2 = critic(b_crt_obs, b_act)
                    c_loss = F.mse_loss(q1, y) + F.mse_loss(q2, y)
                    critic_opt.zero_grad()
                    c_loss.backward()
                    torch.nn.utils.clip_grad_norm_(critic.parameters(), 5.0)
                    critic_opt.step()

                    pi_a, pi_lp = actor.sample(b_act_obs)
                    pq1, pq2 = critic(b_crt_obs, pi_a)
                    a_loss = (alpha_ent * pi_lp - torch.min(pq1, pq2)).mean()
                    actor_opt.zero_grad()
                    a_loss.backward()
                    torch.nn.utils.clip_grad_norm_(actor.parameters(), 5.0)
                    actor_opt.step()

                    alpha_loss = -(log_alpha * (pi_lp.detach() + target_entropy)).mean()
                    alpha_opt.zero_grad()
                    alpha_loss.backward()
                    alpha_opt.step()

                    with torch.no_grad():
                        for p, tp in zip(
                            critic.parameters(), target_critic.parameters(), strict=True
                        ):
                            tp.data.mul_(1.0 - cfg.tau_polyak).add_(cfg.tau_polyak * p.data)

            if out_path is not None:
                for ms in milestones_sorted:
                    if ms not in saved_milestones and env_step >= ms:
                        ms_dir = out_path / "milestones" / f"step_{ms:07d}"
                        _export_policy_snapshot(
                            actor=actor,
                            action_scale_nm=action_scale_nm,
                            out_dir=ms_dir,
                            base_meta=base_meta,
                            env_step=env_step,
                        )
                        saved_milestones.add(ms)
                        milestone_dirs[ms] = ms_dir

                if state_path is not None and env_step >= next_ckpt_step:
                    elapsed_so_far = prior_wall_s + (time.perf_counter() - t0)
                    _save_atomic_training_state(
                        state_path,
                        {
                            "config_hash": config_hash,
                            "env_step": env_step,
                            "wall_time_s": elapsed_so_far,
                            "utd_accum": utd_accum,
                            "episode_returns": episode_returns,
                            "curve_records": curve_records,
                            "ep_counters": pool.ep_counters,
                            "saved_milestones": sorted(saved_milestones),
                            "actor": actor.state_dict(),
                            "critic": critic.state_dict(),
                            "target_critic": target_critic.state_dict(),
                            "actor_opt": actor_opt.state_dict(),
                            "critic_opt": critic_opt.state_dict(),
                            "log_alpha": log_alpha.detach().clone(),
                            "alpha_opt": alpha_opt.state_dict(),
                            "buffer": buf.state_dict(),
                            "act_rng_state": act_rng.bit_generator.state,
                            "torch_rng_state": torch.get_rng_state(),
                        },
                    )
                    next_ckpt_step += cfg.checkpoint_every_steps

        wall_s = prior_wall_s + (time.perf_counter() - t0)
        final_ep_counters = pool.ep_counters

    final_meta = {
        **base_meta,
        "wall_time_s": wall_s,
        "episodes_completed": len(episode_returns),
        "env_step": env_step,
    }
    policy = TorchMLPResidualPolicy(
        actor.to_numpy_weights(),
        action_scale_nm=action_scale_nm,
        metadata=final_meta,
    )

    npz_file_sha256 = ""
    pt_file_sha256 = ""
    resolved_pt_path: Path | None = None
    if out_path is not None:
        out_path.mkdir(parents=True, exist_ok=True)
        weights_hash = policy.save(out_path)
        npz_file_sha256 = _sha256_file(out_path / "policy_weights.npz")
        write_jsonl(out_path / "training_curve.jsonl", curve_records)

        if pt_archive_path is not None:
            pt_cand = Path(pt_archive_path)
            resolved_pt_path = (
                pt_cand if pt_cand.suffix == ".pt" else pt_cand / "policy_checkpoint.pt"
            )
        else:
            resolved_pt_path = out_path / "policy_checkpoint.pt"

        _save_atomic_training_state(
            resolved_pt_path,
            {
                "config_hash": config_hash,
                "arm_label": label,
                "arm_id": train_config.arm_id,
                "obs_mode": train_config.resolved_obs_mode,
                "env_step": env_step,
                "wall_time_s": wall_s,
                "weights_sha256": weights_hash,
                "npz_file_sha256": npz_file_sha256,
                "episode_returns": episode_returns,
                "actor": actor.state_dict(),
                "critic": critic.state_dict(),
                "target_critic": target_critic.state_dict(),
                "log_alpha": log_alpha.detach().clone(),
                "actor_opt": actor_opt.state_dict(),
                "critic_opt": critic_opt.state_dict(),
                "alpha_opt": alpha_opt.state_dict(),
            },
        )
        pt_file_sha256 = _sha256_file(resolved_pt_path)

        # Keep full replay state while training is incomplete or when pruning is disabled
        if (env_step < cfg.total_steps) or (not cfg.prune_replay_buffer_on_finish):
            if state_path is not None:
                _save_atomic_training_state(
                    state_path,
                    {
                        "config_hash": config_hash,
                        "env_step": env_step,
                        "wall_time_s": wall_s,
                        "utd_accum": utd_accum,
                        "episode_returns": episode_returns,
                        "curve_records": curve_records,
                        "ep_counters": final_ep_counters,
                        "saved_milestones": sorted(saved_milestones),
                        "actor": actor.state_dict(),
                        "critic": critic.state_dict(),
                        "target_critic": target_critic.state_dict(),
                        "actor_opt": actor_opt.state_dict(),
                        "critic_opt": critic_opt.state_dict(),
                        "log_alpha": log_alpha.detach().clone(),
                        "alpha_opt": alpha_opt.state_dict(),
                        "buffer": buf.state_dict(),
                        "act_rng_state": act_rng.bit_generator.state,
                        "torch_rng_state": torch.get_rng_state(),
                    },
                )
        elif state_path is not None and state_path.exists():
            state_path.unlink()

        meta_path = out_path / "policy_meta.json"
        if meta_path.exists():
            meta_obj = json.loads(meta_path.read_text(encoding="utf-8"))
            meta_obj["npz_file_sha256"] = npz_file_sha256
            meta_obj["pt_file_sha256"] = pt_file_sha256
            meta_obj["pt_archive_path"] = str(resolved_pt_path)
            meta_path.write_text(json.dumps(meta_obj, indent=2, sort_keys=True), encoding="utf-8")

        (out_path / "train_summary.json").write_text(
            json.dumps(
                {
                    "arm_label": label,
                    "arm_id": train_config.arm_id,
                    "obs_mode": train_config.resolved_obs_mode,
                    "env_step": env_step,
                    "weights_sha256": weights_hash,
                    "npz_file_sha256": npz_file_sha256,
                    "pt_file_sha256": pt_file_sha256,
                    "pt_archive_path": str(resolved_pt_path),
                    "wall_time_s": wall_s,
                    "steps_per_sec": env_step / max(wall_s, 1e-6),
                    "episodes": len(episode_returns),
                    "mean_last5_return": (
                        float(np.mean(episode_returns[-5:])) if episode_returns else float("nan")
                    ),
                    "config_hash": config_hash,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    else:
        weights_hash = sha256_canonical({"w1": np.round(policy.weights.w1, 6)})

    return V3SACTrainResult(
        policy=policy,
        weights_sha256=weights_hash,
        checkpoint_dir=out_path,
        milestone_dirs=milestone_dirs,
        episode_returns=episode_returns,
        wall_time_s=wall_s,
        steps_per_sec=env_step / max(wall_s, 1e-6),
        npz_file_sha256=npz_file_sha256,
        pt_file_sha256=pt_file_sha256,
        pt_archive_path=resolved_pt_path,
    )
