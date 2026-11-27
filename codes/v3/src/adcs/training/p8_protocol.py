"""Pre-declared V3-P8 protocol definitions: 6 HP configs, selection rules, monitoring & eval."""

from __future__ import annotations

import concurrent.futures
import json
import math
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from adcs.control import V3_DEFAULT_EPS_G_NM, build_v3_arm
from adcs.control.residual_rl import TorchMLPResidualPolicy
from adcs.evaluation import EpisodeRunner, PhysicalFeasibilityOracle
from adcs.faults import (
    QUARANTINED_SEEDS,
    SEED_RANGES,
    ConcreteStratumName,
    FaultSample,
    FaultSpace,
)
from adcs.training.asymmetric import V3SACConfig, train_v3_sac
from adcs.training.v3_env import ObsMode, V3EnvTrainConfig, default_obs_mode_for_arm
from adcs.utils import load_spacecraft_config

H3_STRATA: tuple[ConcreteStratumName, ...] = (
    "nominal",
    "bias_stiction",
    "partial_eff",
    "combined",
    "mismatch",
)

E37_PRIMARY_ARMS: tuple[str, ...] = (
    "A4_unstructured_rl",
    "A6_rl_oracle_gate",
    "A9_rl_rta",
    "A10a_clean_obs",
    "A10b_asym_critic",
)
E37_SCREENING_SEEDS: tuple[int, ...] = (90101, 90102)
E38_TRAIN_SEEDS: tuple[int, ...] = (90001, 90002, 90003, 90004, 90005, 90006, 90007, 90008)

E38_STAGE1_TRAINED_ARMS: tuple[str, ...] = (
    "A4_unstructured_rl",
    "A6_rl_oracle_gate",
    "A9_rl_rta",
    "A10a_clean_obs",
    "A10b_asym_critic",
    "A4_unstructured_rl_eps0.06",
)
E38_STAGE2_TRAINED_ARMS: tuple[str, ...] = (
    "A10-eps0.025",
    "A10-lqr_backbone",
    "A10-noise_trained",
    "A10-aftc_backbone",
)
E38_A10_DEPLOYMENT_ONLY_ABLATIONS: tuple[str, ...] = (
    "A10-no_rho",
    "A10-no_alpha",
    "A10-no_G",
    "A10-no_supervisor",
    "A10-geom_G",
)
E38_NON_LEARNED_BASELINES: tuple[str, ...] = (
    "A3_strong_classical",
    "A8_aftc",
    "A7Z_zero_residual",
    "A7R_random_residual",
)

DELTA_FLOOR_DEG: float = 0.05

E37_STRATUM_VAL_SEEDS: dict[ConcreteStratumName, int] = {
    "nominal": 5100,
    "bias_stiction": 5200,
    "partial_eff": 5300,
    "combined": 5400,
    "mismatch": 5500,
}

# Strictly disjoint val seed blocks (still inside `val` 5000..9999) for E-38 selection & monitoring
E38_STRATUM_VAL_SEEDS: dict[ConcreteStratumName, int] = {
    "nominal": 5600,
    "bias_stiction": 5800,
    "partial_eff": 6000,
    "combined": 6200,
    "mismatch": 6400,
}

_EVAL_WORKER_STATE: dict[str, Any] = {}


@dataclass(frozen=True)
class P8HPConfig:
    """One pre-declared SAC hyperparameter configuration for equal E-37 HP parity search."""

    hp_id: str
    actor_lr: float
    critic_lr: float
    alpha_lr: float
    gamma: float
    tau_polyak: float
    batch_size: int
    utd_ratio: float
    critic_hidden_dim: int
    cosine_lr_decay: bool
    target_entropy_scale: float

    def to_sac_config(
        self,
        *,
        seed: int,
        total_steps: int = 200_000,
        warmup_steps: int = 2_000,
        require_clean_tree: bool = False,
        checkpoint_every_steps: int = 25_000,
        prune_replay_buffer_on_finish: bool = True,
    ) -> V3SACConfig:
        return V3SACConfig(
            total_steps=int(total_steps),
            warmup_steps=int(min(warmup_steps, max(64, total_steps // 4))),
            n_envs=4,
            batch_size=int(self.batch_size),
            buffer_size=200_000,
            gamma=float(self.gamma),
            tau_polyak=float(self.tau_polyak),
            actor_lr=float(self.actor_lr),
            critic_lr=float(self.critic_lr),
            alpha_lr=float(self.alpha_lr),
            hidden_dim=64,
            critic_hidden_dim=int(self.critic_hidden_dim),
            utd_ratio=float(self.utd_ratio),
            seed=int(seed),
            cosine_lr_decay=bool(self.cosine_lr_decay),
            target_entropy_scale=float(self.target_entropy_scale),
            eval_milestones=(),
            checkpoint_every_steps=int(checkpoint_every_steps),
            prune_replay_buffer_on_finish=bool(prune_replay_buffer_on_finish),
            require_clean_tree=bool(require_clean_tree),
        )


P8_HP_CONFIGS: tuple[P8HPConfig, ...] = (
    P8HPConfig(
        hp_id="hp0_base",
        actor_lr=3e-4,
        critic_lr=3e-4,
        alpha_lr=3e-4,
        gamma=0.99,
        tau_polyak=0.005,
        batch_size=256,
        utd_ratio=0.5,
        critic_hidden_dim=128,
        cosine_lr_decay=True,
        target_entropy_scale=1.0,
    ),
    P8HPConfig(
        hp_id="hp1_low_lr",
        actor_lr=1e-4,
        critic_lr=1e-4,
        alpha_lr=1e-4,
        gamma=0.99,
        tau_polyak=0.005,
        batch_size=256,
        utd_ratio=0.5,
        critic_hidden_dim=128,
        cosine_lr_decay=True,
        target_entropy_scale=1.0,
    ),
    P8HPConfig(
        hp_id="hp2_ttur_critic",
        actor_lr=1.5e-4,
        critic_lr=5e-4,
        alpha_lr=3e-4,
        gamma=0.99,
        tau_polyak=0.005,
        batch_size=256,
        utd_ratio=0.5,
        critic_hidden_dim=256,
        cosine_lr_decay=True,
        target_entropy_scale=1.0,
    ),
    P8HPConfig(
        hp_id="hp3_long_horizon",
        actor_lr=3e-4,
        critic_lr=3e-4,
        alpha_lr=3e-4,
        gamma=0.995,
        tau_polyak=0.002,
        batch_size=256,
        utd_ratio=0.5,
        critic_hidden_dim=128,
        cosine_lr_decay=True,
        target_entropy_scale=1.0,
    ),
    P8HPConfig(
        hp_id="hp4_low_entropy_utd",
        actor_lr=2e-4,
        critic_lr=3e-4,
        alpha_lr=2e-4,
        gamma=0.99,
        tau_polyak=0.005,
        batch_size=256,
        utd_ratio=0.75,
        critic_hidden_dim=128,
        cosine_lr_decay=True,
        target_entropy_scale=1.5,
    ),
    P8HPConfig(
        hp_id="hp5_const_lr_large_batch",
        actor_lr=2e-4,
        critic_lr=2e-4,
        alpha_lr=2e-4,
        gamma=0.99,
        tau_polyak=0.005,
        batch_size=512,
        utd_ratio=0.5,
        critic_hidden_dim=256,
        cosine_lr_decay=False,
        target_entropy_scale=1.0,
    ),
)

P8_HP_MAP: dict[str, P8HPConfig] = {cfg.hp_id: cfg for cfg in P8_HP_CONFIGS}
P8_HP_ORDER: dict[str, int] = {cfg.hp_id: idx for idx, cfg in enumerate(P8_HP_CONFIGS)}


def verify_p8_seed_disjointness() -> None:
    """Assert E-37/E-38 training seeds are strictly disjoint from each other and eval/quarantine."""
    e37 = set(E37_SCREENING_SEEDS)
    e38 = set(E38_TRAIN_SEEDS)
    if e37 & e38:
        raise ValueError(f"E-37 and E-38 training seeds overlap: {e37 & e38}")
    for seed in e37 | e38:
        if seed in QUARANTINED_SEEDS:
            raise ValueError(f"Training seed {seed} touches quarantined 100..109 range")
        for region_name, (lo, hi) in SEED_RANGES.items():
            if lo <= seed <= hi:
                raise ValueError(
                    f"Training seed {seed} overlaps FaultSpace region {region_name} [{lo}, {hi}]"
                )


def eps_g_for_trained_arm(arm_id: str) -> float:
    """Return locked residual authority clamp (N*m) for each v3 trained arm."""
    if arm_id == "A4_unstructured_rl_eps0.06":
        return 0.06
    if arm_id == "A10-eps0.025":
        return 0.025
    return V3_DEFAULT_EPS_G_NM


def obs_mode_for_arm(arm_id: str, selected_a10_obs_mode: ObsMode | None = None) -> ObsMode:
    """Resolve observation mode, honoring A10 selection on downstream ablations."""
    if arm_id in ("A10-eps0.025", "A10-lqr_backbone", "A10-aftc_backbone"):
        if selected_a10_obs_mode is None:
            raise ValueError(f"{arm_id} requires selected_a10_obs_mode from A10a/b selection.")
        return selected_a10_obs_mode
    if arm_id == "A10-noise_trained":
        return "noisy"
    return default_obs_mode_for_arm(arm_id)


def compute_iqm(vals: np.ndarray) -> float:
    clean = np.sort(vals[np.isfinite(vals)])
    n = len(clean)
    if n == 0:
        return float("nan")
    lo = int(math.floor(0.25 * n))
    hi = int(math.ceil(0.75 * n))
    trimmed = clean[lo:hi] if hi > lo else clean
    return float(np.mean(trimmed))


def compute_cvar10(vals: np.ndarray) -> float:
    clean = np.sort(vals[np.isfinite(vals)])
    if len(clean) == 0:
        return float("nan")
    k = max(1, int(math.ceil(0.10 * len(clean))))
    return float(np.mean(clean[-k:]))


def compute_rmst_80(recs: np.ndarray, rec_times: np.ndarray) -> float:
    eff = np.where(recs & np.isfinite(rec_times), np.minimum(rec_times, 80.0), 80.0)
    return float(np.mean(eff))


def compute_a7z_ref_map(raw_df: pd.DataFrame) -> dict[str, tuple[float, float]]:
    """Map fault_sample_id -> (a7z_rms_deg, a7z_rmst_80s) for matched-pair monitoring."""
    a7z = raw_df[raw_df["arm_group"] == "A7Z_zero_residual"]
    ref_map: dict[str, tuple[float, float]] = {}
    for _, row in a7z.iterrows():
        rec_t = float(row["recovery_time_s"])
        rmst_i = rec_t if bool(row["recovered"]) and np.isfinite(rec_t) else 80.0
        ref_map[str(row["fault_sample_id"])] = (
            float(row["rms_attitude_err_deg"]),
            min(rmst_i, 80.0),
        )
    return ref_map


def summarize_val_monitoring(
    sub: pd.DataFrame,
    ref_map: dict[str, tuple[float, float]],
) -> dict[str, Any]:
    """Compute pre-registered P8 val monitoring metrics, excess tails, FA & AMEND-05 stats."""
    rms = sub["rms_attitude_err_deg"].to_numpy(dtype=np.float64)
    rec = sub["recovered"].to_numpy(dtype=bool)
    rect = sub["recovery_time_s"].to_numpy(dtype=np.float64)
    rmst = compute_rmst_80(rec, rect)

    sub_copy = sub.copy()
    sub_copy["_rmst_i"] = np.where(rec & np.isfinite(rect), np.minimum(rect, 80.0), 80.0)
    by_sample = sub_copy.groupby("fault_sample_id", sort=False).agg(
        rms=("rms_attitude_err_deg", "mean"),
        rmst=("_rmst_i", "mean"),
        loc_any=("loss_of_control", "max"),
    )

    log_ratios: list[float] = []
    delta_rmsts: list[float] = []
    sample_excesses: list[float] = []
    single_excesses: list[float] = []
    for fid, row in by_sample.iterrows():
        ref_rms, ref_rmst = ref_map[str(fid)]
        m_rms = float(row["rms"])
        log_ratios.append(math.log((m_rms + DELTA_FLOOR_DEG) / (ref_rms + DELTA_FLOOR_DEG)))
        delta_rmsts.append(float(row["rmst"]) - ref_rmst)
        sample_excesses.append(m_rms - ref_rms)

    for _, row in sub_copy.iterrows():
        ref_rms, _ = ref_map[str(row["fault_sample_id"])]
        single_excesses.append(float(row["rms_attitude_err_deg"]) - ref_rms)

    return {
        "n_rows": int(len(sub)),
        "n_unique_samples": int(len(by_sample)),
        "loc_pct": float(100.0 * sub["loss_of_control"].mean()),
        "cluster_any_loc_count": int(by_sample["loc_any"].sum()),
        "recovered_pct": float(100.0 * sub["recovered"].mean()),
        "rms_median_deg": float(np.median(rms)),
        "rms_iqm_deg": compute_iqm(rms),
        "rms_p95_deg": float(np.percentile(rms, 95)),
        "rms_cvar10_deg": compute_cvar10(rms),
        "rmst_80s": rmst,
        "gmr_reg_vs_a7z": float(math.exp(np.mean(log_ratios))) if log_ratios else float("nan"),
        "delta_rmst_vs_a7z_s": float(np.mean(delta_rmsts)) if delta_rmsts else float("nan"),
        "max_excess_over_a7z_deg": float(np.max(sample_excesses)) if sample_excesses else 0.0,
        "max_single_ep_excess_over_a7z_deg": (
            float(np.max(single_excesses)) if single_excesses else 0.0
        ),
        "m3_fa_pct": float(100.0 * sub["infeasibility_detected"].mean()),
        "mean_rho_x_alpha": float(sub["mean_rho_x_alpha"].mean()),
        "mean_rl_torque_nm": float(sub["mean_rl_torque_nm"].mean()),
        "max_rl_gated_norm_nm": float(sub["max_rl_gated_norm_nm"].max()),
        "rl_active_pct": float(100.0 * sub["rl_active_fraction"].mean()),
        "rta_intervention_pct": float(100.0 * sub["rta_intervention_fraction"].mean()),
        "rw_torque_rate_rms_nm_s": float(sub["rw_torque_rate_rms_nm_s"].mean()),
        "rw_torque_tv_nm": float(sub["rw_torque_tv_nm"].mean()),
        "rw_speed_zero_crossings": float(sub["rw_speed_zero_crossings"].mean()),
        "effort_normalized_pointing_deg_nms": float(
            sub["effort_normalized_pointing_deg_nms"].mean()
        ),
        "rw_effort_nms": float(sub["rw_effort_nms"].mean()),
        "rw_saturation_pct": float(100.0 * sub["rw_saturation_fraction"].mean()),
        "infeasible_no_loc_pct": float(100.0 * sub["infeasible_no_loc"].mean()),
    }


def select_e37_winning_hp(arm_summary_df: pd.DataFrame) -> str:
    """Select one winning HP config for a single arm under pre-declared E-37 val rules."""
    if arm_summary_df.empty:
        raise ValueError("Cannot select winning HP from empty DataFrame.")
    min_loc = float(arm_summary_df["loc_pct"].min())
    eligible = arm_summary_df[arm_summary_df["loc_pct"] <= min_loc + 1.0 + 1e-12].copy()
    min_gmr = float(eligible["gmr_reg_vs_a7z"].min())
    near_best = eligible[eligible["gmr_reg_vs_a7z"] <= min_gmr + 0.005 + 1e-12].copy()
    near_best["_hp_idx"] = near_best["hp_id"].map(lambda x: P8_HP_ORDER[str(x)])
    ordered = near_best.sort_values(
        by=["rmst_80s", "rms_cvar10_deg", "max_excess_over_a7z_deg", "_hp_idx"],
        ascending=[True, True, True, True],
    )
    return str(ordered.iloc[0]["hp_id"])


def select_a10_variant(
    raw_df: pd.DataFrame,
    ref_map: dict[str, tuple[float, float]],
) -> dict[str, Any]:
    """Execute unchanged RESEARCH_PROTOCOL_V3.md §5.5 A10a vs A10b selection strictly on val."""
    a_df = raw_df[raw_df["arm_group"] == "A10a_clean_obs"].copy()
    b_df = raw_df[raw_df["arm_group"] == "A10b_asym_critic"].copy()
    if a_df.empty or b_df.empty:
        raise ValueError("Both A10a_clean_obs and A10b_asym_critic must be evaluated before §5.5.")

    def _stats(df: pd.DataFrame) -> dict[str, Any]:
        by_s = df.groupby("fault_sample_id", sort=True).agg(
            rms=("rms_attitude_err_deg", "mean"),
            loc_any=("loss_of_control", "max"),
        )
        log_rs = [
            math.log((float(r["rms"]) + DELTA_FLOOR_DEG) / (ref_map[str(fid)][0] + DELTA_FLOOR_DEG))
            for fid, r in by_s.iterrows()
        ]
        seed_means: dict[int, float] = {}
        for seed, sdf in df.groupby("train_seed", sort=True):
            s_logs = [
                math.log(
                    (float(row["rms_attitude_err_deg"]) + DELTA_FLOOR_DEG)
                    / (ref_map[str(row["fault_sample_id"])][0] + DELTA_FLOOR_DEG)
                )
                for _, row in sdf.iterrows()
            ]
            seed_means[int(seed)] = float(np.mean(s_logs))
        seed_vals = np.asarray(list(seed_means.values()), dtype=np.float64)
        seed_var = float(np.var(seed_vals, ddof=1)) if len(seed_vals) >= 2 else 0.0
        return {
            "p_loc_pct": float(100.0 * df["loss_of_control"].mean()),
            "cluster_any_loc": int(by_s["loc_any"].sum()),
            "n_unique_samples": int(len(by_s)),
            "gmr_reg": float(math.exp(np.mean(log_rs))),
            "seed_mean_log_r": {str(k): v for k, v in seed_means.items()},
            "seed_var_log_r": seed_var,
        }

    sa = _stats(a_df)
    sb = _stats(b_df)
    if sa["n_unique_samples"] != sb["n_unique_samples"]:
        raise ValueError("Paired sample count mismatch between A10a and A10b.")

    loc_diff_pp = abs(sa["p_loc_pct"] - sb["p_loc_pct"])
    cluster_diff = abs(sa["cluster_any_loc"] - sb["cluster_any_loc"])
    gmr_diff = abs(sa["gmr_reg"] - sb["gmr_reg"])
    var_a, var_b = sa["seed_var_log_r"], sb["seed_var_log_r"]
    max_var = max(var_a, var_b)
    var_ratio = (min(var_a, var_b) / max_var) if max_var > 0.0 else 1.0

    if loc_diff_pp >= 1.0 and cluster_diff >= 2:
        selected = "A10a_clean_obs" if sa["p_loc_pct"] < sb["p_loc_pct"] else "A10b_asym_critic"
        deciding_step = "step_1_safety_loc"
    elif gmr_diff >= 0.02:
        selected = "A10a_clean_obs" if sa["gmr_reg"] < sb["gmr_reg"] else "A10b_asym_critic"
        deciding_step = "step_2_pointing_gmr_reg"
    elif max_var > 0.0 and var_ratio <= 0.80:
        selected = "A10a_clean_obs" if var_a < var_b else "A10b_asym_critic"
        deciding_step = "step_3_seed_variance"
    else:
        selected = "A10b_asym_critic"
        deciding_step = "step_4_deployment_consistency_tiebreak"

    unselected = "A10b_asym_critic" if selected == "A10a_clean_obs" else "A10a_clean_obs"
    selected_obs_mode: ObsMode = "clean" if selected == "A10a_clean_obs" else "asymmetric"
    return {
        "selected_arm": selected,
        "unselected_arm": unselected,
        "selected_obs_mode": selected_obs_mode,
        "deciding_step": deciding_step,
        "A10a_clean_obs": sa,
        "A10b_asym_critic": sb,
        "loc_diff_pp": loc_diff_pp,
        "cluster_any_loc_diff": cluster_diff,
        "gmr_diff": gmr_diff,
        "seed_var_ratio": var_ratio,
    }


def build_controllable_val_panel(
    spacecraft_yaml: Path,
    *,
    stratum_seeds: dict[ConcreteStratumName, int],
    n_per_stratum: int,
) -> list[tuple[FaultSample, Any]]:
    """Sample deterministic balanced controllable `val` panel across H3 strata."""
    sc_cfg = load_spacecraft_config(spacecraft_yaml)
    oracle = PhysicalFeasibilityOracle(sc_cfg)
    fs_space = FaultSpace()
    panel: list[tuple[FaultSample, Any]] = []
    for stratum in H3_STRATA:
        seed0 = stratum_seeds[stratum]
        draws = fs_space.sample(
            "val",
            max(n_per_stratum * 3, 36),
            seed=seed0,
            method="sobol",
            stratum=stratum,
            duration_s=160.0,
        )
        kept = 0
        for fs in draws:
            rep = oracle.evaluate(
                fs.to_scenario_spec(), seed=fs.sample_seed, run_trajectory_opt=False
            )
            if rep.label == "controllable":
                panel.append((fs, rep))
                kept += 1
                if kept == n_per_stratum:
                    break
        if kept < n_per_stratum:
            raise RuntimeError(
                f"Only found {kept}/{n_per_stratum} controllable val samples for {stratum}"
            )
    return panel


def _eval_worker_init(sc_yaml_str: str) -> None:
    sc_cfg = load_spacecraft_config(sc_yaml_str)
    _EVAL_WORKER_STATE["sc_cfg"] = sc_cfg
    _EVAL_WORKER_STATE["runner"] = EpisodeRunner(sc_cfg)
    _EVAL_WORKER_STATE["policies"] = {}


def _eval_worker_task(task: dict[str, Any]) -> dict[str, Any]:
    sc_cfg = _EVAL_WORKER_STATE["sc_cfg"]
    runner: EpisodeRunner = _EVAL_WORKER_STATE["runner"]
    p_dir = task["policy_dir"]
    policy: TorchMLPResidualPolicy | None = None
    if p_dir is not None:
        cache: dict[str, TorchMLPResidualPolicy] = _EVAL_WORKER_STATE["policies"]
        if p_dir not in cache:
            cache[p_dir] = TorchMLPResidualPolicy.load(p_dir)
        policy = cache[p_dir]

    fs: FaultSample = task["fault_sample"]
    rep = task["oracle_report"]
    ctrl, use_ora = build_v3_arm(
        str(task["eval_arm_id"]),
        sc_cfg,
        policy,
        eps_g_nm=float(task["eps_g_nm"]),
        random_seed=int(task.get("random_seed", 0)),
    )
    ep = runner.run_episode(
        ctrl,
        fs.to_scenario_spec(),
        seed=fs.sample_seed,
        use_oracle_capability=use_ora,
        record_trace=False,
        log_level="summary",
        v3_window_mode=True,
        compute_feasibility_oracle=True,
        oracle_report=rep,
    )
    m = ep.metrics
    return {
        "cache_key": str(task["cache_key"]),
        "arm_group": str(task["arm_group"]),
        "eval_arm_id": str(task["eval_arm_id"]),
        "hp_id": str(task["hp_id"]),
        "train_seed": int(task["train_seed"]),
        "fault_sample_id": fs.fault_sample_id,
        "stratum": fs.stratum,
        "sample_seed": fs.sample_seed,
        "eps_g_nm": float(task["eps_g_nm"]),
        "rms_attitude_err_deg": float(m.rms_attitude_err_deg),
        "recovery_time_s": float(m.recovery_time_s),
        "recovered": bool(m.recovered),
        "loss_of_control": bool(m.loss_of_control),
        "failure_reason": m.failure_reason or "",
        "infeasibility_detected": bool(m.infeasibility_detected),
        "mean_rho": float(m.mean_rho),
        "mean_alpha": float(m.mean_alpha),
        "mean_rho_x_alpha": float(m.mean_rho * m.mean_alpha),
        "mean_rl_torque_nm": float(m.mean_rl_torque_nm),
        "max_rl_gated_norm_nm": float(m.max_rl_gated_norm_nm),
        "rl_active_fraction": float(m.rl_active_fraction),
        "rta_intervention_fraction": float(m.rta_intervention_fraction),
        "rw_torque_rate_rms_nm_s": float(m.rw_torque_rate_rms_nm_s),
        "rw_torque_tv_nm": float(m.rw_torque_tv_nm),
        "rw_speed_zero_crossings": int(m.rw_speed_zero_crossings),
        "effort_normalized_pointing_deg_nms": float(m.effort_normalized_pointing_deg_nms),
        "rw_effort_nms": float(m.rw_effort_nms),
        "rw_saturation_fraction": float(m.rw_saturation_fraction),
        "infeasible_no_loc": bool(m.infeasible_no_loc),
    }


def run_cached_val_evaluations(
    *,
    spacecraft_yaml: Path,
    tasks: Sequence[dict[str, Any]],
    cache_jsonl: Path,
    workers: int,
) -> tuple[list[dict[str, Any]], float]:
    """Run paired val episodes with append-only JSONL resume caching."""
    cached: dict[str, dict[str, Any]] = {}
    if cache_jsonl.exists():
        with cache_jsonl.open("r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if not s:
                    continue
                try:
                    rec = json.loads(s)
                    if "cache_key" in rec:
                        cached[str(rec["cache_key"])] = rec
                except json.JSONDecodeError:
                    continue

    missing = [t for t in tasks if str(t["cache_key"]) not in cached]
    t0 = time.perf_counter()
    if missing:
        cache_jsonl.parent.mkdir(parents=True, exist_ok=True)
        with (
            cache_jsonl.open("a", encoding="utf-8") as f_out,
            concurrent.futures.ProcessPoolExecutor(
                max_workers=max(1, int(workers)),
                initializer=_eval_worker_init,
                initargs=(str(spacecraft_yaml),),
            ) as ex,
        ):
            for rec in ex.map(_eval_worker_task, missing, chunksize=4):
                cached[str(rec["cache_key"])] = rec
                f_out.write(json.dumps(rec) + "\n")
                f_out.flush()
    wall_s = time.perf_counter() - t0
    rows = [cached[str(t["cache_key"])] for t in tasks]
    return rows, wall_s


def train_p8_job_worker(job: dict[str, Any]) -> dict[str, Any]:
    """Train or resume-skip a single P8 SAC job and return verified NPZ + PT metadata."""
    sc_yaml = Path(job["spacecraft_yaml"])
    sc_cfg = load_spacecraft_config(sc_yaml)
    arm_id = str(job["arm_id"])
    hp_cfg = P8_HP_MAP[str(job["hp_id"])]
    seed = int(job["seed"])
    total_steps = int(job["total_steps"])
    eps_g_nm = float(job["eps_g_nm"])
    obs_mode: ObsMode = job["obs_mode"]
    out_dir = Path(job["out_dir"])
    pt_file = Path(job["pt_file"])
    require_clean = bool(job["require_clean_tree"])

    train_cfg = V3EnvTrainConfig(
        arm_id=arm_id,
        eps_g_nm=eps_g_nm,
        episode_duration_s=100.0,
        obs_mode=obs_mode,
    )
    sac_cfg = hp_cfg.to_sac_config(
        seed=seed,
        total_steps=total_steps,
        require_clean_tree=require_clean,
    )

    summary_path = out_dir / "train_summary.json"
    npz_path = out_dir / "policy_weights.npz"
    if summary_path.exists() and npz_path.exists() and pt_file.exists():
        try:
            old_sum = json.loads(summary_path.read_text(encoding="utf-8"))
            if (
                int(old_sum.get("env_step", -1)) == total_steps
                and old_sum.get("npz_file_sha256")
                and old_sum.get("pt_file_sha256")
            ):
                return {
                    "arm_id": arm_id,
                    "hp_id": hp_cfg.hp_id,
                    "seed": seed,
                    "eps_g_nm": eps_g_nm,
                    "obs_mode": obs_mode,
                    "out_dir": str(out_dir),
                    "pt_file": str(pt_file),
                    "weights_sha256": str(old_sum["weights_sha256"]),
                    "npz_file_sha256": str(old_sum["npz_file_sha256"]),
                    "pt_file_sha256": str(old_sum["pt_file_sha256"]),
                    "wall_time_s": float(old_sum["wall_time_s"]),
                    "steps_per_sec": float(old_sum["steps_per_sec"]),
                    "episodes_completed": int(old_sum["episodes"]),
                    "resumed_cached": True,
                }
        except Exception:
            pass

    res = train_v3_sac(
        sc_config_path=sc_yaml,
        sc_config=sc_cfg,
        train_config=train_cfg,
        sac_config=sac_cfg,
        checkpoint_dir=out_dir,
        arm_label=arm_id,
        resume=True,
        pt_archive_path=pt_file,
    )
    return {
        "arm_id": arm_id,
        "hp_id": hp_cfg.hp_id,
        "seed": seed,
        "eps_g_nm": eps_g_nm,
        "obs_mode": obs_mode,
        "out_dir": str(out_dir),
        "pt_file": str(res.pt_archive_path),
        "weights_sha256": res.weights_sha256,
        "npz_file_sha256": res.npz_file_sha256,
        "pt_file_sha256": res.pt_file_sha256,
        "wall_time_s": float(res.wall_time_s),
        "steps_per_sec": float(res.steps_per_sec),
        "episodes_completed": len(res.episode_returns),
        "resumed_cached": False,
    }
