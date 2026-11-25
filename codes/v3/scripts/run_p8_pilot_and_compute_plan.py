"""V3-P8 (E-36) Training Throughput Benchmark, Convergence Pilot & Compute Plan.

Strictly uses ONLY `train` (`1000..4999`) for RL rollouts and `val` (`5100..5599`) for
paired milestone evaluation (zero test/stress/reserve or quarantined 100..109 seeds touched):
1. Profiles single-env v2 baseline (`ADCSResidualEnv`/`train_sac`) vs vectorized
   `V3ResidualEnv`/`train_v3_sac` (`n_envs=4, utd=0.5, batch=256`) at 1, 2, and 4 parallel jobs.
2. Runs 200k-step convergence pilot for `A10a_clean_obs` and `A10b_asym_critic` across
   screening seeds `{90101, 90102}` at locked `eps_g = 0.015 N*m` with milestone snapshots.
3. Evaluates all 20 milestone checkpoints behind the full noisy gate (`A10_ccr_v3`) alongside
   `A7Z_zero_residual`, `A3_strong_classical`, and `A8_aftc` on `n_val = 60` paired
   controllable `val` samples (`12` x `5` H3 strata), computing median, IQM, p95, CVaR_10,
   RMST(80 s), GMR_reg vs A7Z, residual activity (`rho*alpha`, gated norm), and M3 FA rate.
4. Projects exact wall-hours & compute-hours for `E-37` (HP parity) and `E-38` (`n_train = 8`
   vs `5`) in `compute_plan.json` for HITL Gate #3.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import shutil
import time
from pathlib import Path
from typing import Any

for _env_var in (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
):
    os.environ.setdefault(_env_var, "1")

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from adcs.control import V3_DEFAULT_EPS_G_NM, build_v3_arm  # noqa: E402
from adcs.control.residual_rl import CCRControllerConfig, TorchMLPResidualPolicy  # noqa: E402
from adcs.control.safety import GateConfig  # noqa: E402
from adcs.evaluation import EpisodeRunner, PhysicalFeasibilityOracle  # noqa: E402
from adcs.faults import FaultSample, FaultSpace  # noqa: E402
from adcs.training import (  # noqa: E402
    ADCSResidualEnv,
    EnvTrainConfig,
    SACConfig,
    V3EnvTrainConfig,
    V3SACConfig,
    train_sac,
    train_v3_sac,
)
from adcs.utils import capture_run_metadata, load_spacecraft_config, sha256_canonical  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"
PROTOCOL_MD = REPO_ROOT / "RESEARCH_PROTOCOL_V3.md"

PILOT_ARMS = ("A10a_clean_obs", "A10b_asym_critic")
SCREENING_SEEDS = (90101, 90102)
H3_STRATA = ("nominal", "bias_stiction", "partial_eff", "combined", "mismatch")
STRATUM_VAL_SEEDS = {
    "nominal": 5100,
    "bias_stiction": 5200,
    "partial_eff": 5300,
    "combined": 5400,
    "mismatch": 5500,
}

_EVAL_STATE: dict[str, Any] = {}


def _run_v2_throughput_bench(bench_dir: Path, steps: int = 2_000) -> dict[str, Any]:
    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    env_cfg = EnvTrainConfig(
        episode_duration_s=100.0,
        ccr_config=CCRControllerConfig(
            name="bench_v2",
            action_scale_nm=V3_DEFAULT_EPS_G_NM,
            use_eso_backbone=True,
            gate=GateConfig(max_residual_torque_nm=V3_DEFAULT_EPS_G_NM),
        ),
    )
    env = ADCSResidualEnv(sc_cfg, env_cfg)
    sac_cfg = SACConfig(
        total_steps=steps,
        warmup_steps=500,
        batch_size=128,
        buffer_size=20_000,
        updates_per_step=1,
        seed=90101,
    )
    t0 = time.perf_counter()
    train_sac(
        env,
        sac_cfg,
        checkpoint_dir=bench_dir / "v2_baseline",
        arm_label="v2_baseline",
    )
    dt = time.perf_counter() - t0
    return {
        "name": "v2_baseline_1env_utd1_b128",
        "total_env_steps": steps,
        "wall_time_s": dt,
        "aggregate_steps_per_sec": steps / max(dt, 1e-6),
        "per_job_steps_per_sec": steps / max(dt, 1e-6),
    }


def _v3_bench_job(args: tuple[str, int, int, str]) -> dict[str, Any]:
    arm_id, seed, steps, out_dir_str = args
    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    res = train_v3_sac(
        sc_config_path=SPACECRAFT_YAML,
        sc_config=sc_cfg,
        train_config=V3EnvTrainConfig(
            arm_id=arm_id,
            eps_g_nm=V3_DEFAULT_EPS_G_NM,
            episode_duration_s=100.0,
        ),
        sac_config=V3SACConfig(
            total_steps=steps,
            warmup_steps=500,
            n_envs=4,
            batch_size=256,
            buffer_size=20_000,
            utd_ratio=0.5,
            seed=seed,
            eval_milestones=(),
            checkpoint_every_steps=0,
        ),
        checkpoint_dir=Path(out_dir_str),
        resume=False,
    )
    return {"wall_time_s": res.wall_time_s, "steps_per_sec": res.steps_per_sec}


def _run_throughput_profile(scratch_dir: Path, bench_steps: int = 2_000) -> dict[str, Any]:
    bench_dir = scratch_dir / "_throughput_bench"
    if bench_dir.exists():
        shutil.rmtree(bench_dir)
    bench_dir.mkdir(parents=True, exist_ok=True)

    print("[1/4] Profiling baseline v2 vs vectorized v3 SAC throughput...", flush=True)
    v2_res = _run_v2_throughput_bench(bench_dir, steps=bench_steps)

    configs: list[dict[str, Any]] = [v2_res]
    for n_jobs in (1, 2, 4):
        jobs = [
            (
                "A10b_asym_critic",
                90101 + j,
                bench_steps,
                str(bench_dir / f"v3_n{n_jobs}_j{j}"),
            )
            for j in range(n_jobs)
        ]
        t0 = time.perf_counter()
        if n_jobs == 1:
            job_res = [_v3_bench_job(jobs[0])]
        else:
            with concurrent.futures.ProcessPoolExecutor(max_workers=n_jobs) as ex:
                job_res = list(ex.map(_v3_bench_job, jobs))
        wall = time.perf_counter() - t0
        agg_sps = (n_jobs * bench_steps) / max(wall, 1e-6)
        per_sps = float(np.mean([r["steps_per_sec"] for r in job_res]))
        configs.append(
            {
                "name": f"v3_jobs{n_jobs}_nenvs4_utd0.5_b256",
                "n_parallel_jobs": n_jobs,
                "n_envs_per_job": 4,
                "total_env_steps": n_jobs * bench_steps,
                "wall_time_s": wall,
                "aggregate_steps_per_sec": agg_sps,
                "per_job_steps_per_sec": per_sps,
                "speedup_vs_v2": agg_sps / max(v2_res["aggregate_steps_per_sec"], 1e-6),
            }
        )

    v3_entries = [c for c in configs if c["name"].startswith("v3_")]
    best = max(v3_entries, key=lambda c: float(c["aggregate_steps_per_sec"]))
    profile = {
        "v2_baseline": v2_res,
        "benchmarks": configs,
        "best_config": best,
        "recommended_parallel_jobs": int(best["n_parallel_jobs"]),
        "recommended_aggregate_steps_per_sec": float(best["aggregate_steps_per_sec"]),
        "recommended_speedup_vs_v2": float(best["speedup_vs_v2"]),
    }
    shutil.rmtree(bench_dir, ignore_errors=True)
    return profile


def _train_pilot_worker(task: dict[str, Any]) -> dict[str, Any]:
    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    arm_id = str(task["arm_id"])
    seed = int(task["seed"])
    ckpt_dir = Path(task["checkpoint_dir"])
    res = train_v3_sac(
        sc_config_path=SPACECRAFT_YAML,
        sc_config=sc_cfg,
        train_config=V3EnvTrainConfig(
            arm_id=arm_id,
            eps_g_nm=V3_DEFAULT_EPS_G_NM,
            episode_duration_s=100.0,
        ),
        sac_config=V3SACConfig(
            total_steps=int(task["pilot_steps"]),
            warmup_steps=2_000,
            n_envs=4,
            batch_size=256,
            buffer_size=200_000,
            utd_ratio=0.5,
            seed=seed,
            eval_milestones=tuple(int(m) for m in task["milestones"]),
            checkpoint_every_steps=25_000,
            require_clean_tree=bool(task["require_clean_tree"]),
        ),
        checkpoint_dir=ckpt_dir,
        arm_label=arm_id,
        resume=True,
    )
    return {
        "arm_id": arm_id,
        "seed": seed,
        "checkpoint_dir": str(ckpt_dir),
        "weights_sha256": res.weights_sha256,
        "wall_time_s": res.wall_time_s,
        "steps_per_sec": res.steps_per_sec,
        "episodes_completed": len(res.episode_returns),
        "milestone_dirs": {str(k): str(v) for k, v in res.milestone_dirs.items()},
    }


def _build_val_panel(n_per_stratum: int = 12) -> list[tuple[FaultSample, Any]]:
    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    oracle = PhysicalFeasibilityOracle(sc_cfg)
    fs_space = FaultSpace()
    panel: list[tuple[FaultSample, Any]] = []
    for stratum in H3_STRATA:
        seed0 = STRATUM_VAL_SEEDS[stratum]
        draws = fs_space.sample(
            "val",
            max(n_per_stratum * 2, 24),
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
                f"Only found {kept}/{n_per_stratum} controllable samples for {stratum}"
            )
    return panel


def _eval_worker_init(sc_yaml_str: str) -> None:
    sc_cfg = load_spacecraft_config(sc_yaml_str)
    _EVAL_STATE["sc_cfg"] = sc_cfg
    _EVAL_STATE["runner"] = EpisodeRunner(sc_cfg)
    _EVAL_STATE["policies"] = {}


def _eval_val_task(task: dict[str, Any]) -> dict[str, Any]:
    sc_cfg = _EVAL_STATE["sc_cfg"]
    runner: EpisodeRunner = _EVAL_STATE["runner"]
    p_dir = task["policy_dir"]
    policy: TorchMLPResidualPolicy | None = None
    if p_dir is not None:
        cache: dict[str, TorchMLPResidualPolicy] = _EVAL_STATE["policies"]
        if p_dir not in cache:
            cache[p_dir] = TorchMLPResidualPolicy.load(p_dir)
        policy = cache[p_dir]

    fs: FaultSample = task["fault_sample"]
    rep = task["oracle_report"]
    ctrl, use_ora = build_v3_arm(
        str(task["eval_arm_id"]), sc_cfg, policy, eps_g_nm=V3_DEFAULT_EPS_G_NM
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
        "arm_group": str(task["arm_group"]),
        "milestone_step": int(task["milestone_step"]),
        "train_seed": int(task["train_seed"]),
        "fault_sample_id": fs.fault_sample_id,
        "stratum": fs.stratum,
        "sample_seed": fs.sample_seed,
        "rms_attitude_err_deg": float(m.rms_attitude_err_deg),
        "recovery_time_s": float(m.recovery_time_s),
        "recovered": bool(m.recovered),
        "loss_of_control": bool(m.loss_of_control),
        "mean_rho": float(m.mean_rho),
        "mean_alpha": float(m.mean_alpha),
        "mean_rho_x_alpha": float(m.mean_rho * m.mean_alpha),
        "mean_rl_torque_nm": float(m.mean_rl_torque_nm),
        "max_rl_gated_norm_nm": float(m.max_rl_gated_norm_nm),
        "rl_active_fraction": float(m.rl_active_fraction),
        "infeasibility_detected": bool(m.infeasibility_detected),
        "m3_fraction": float(m.m3_fraction),
    }


def _compute_iqm(vals: np.ndarray) -> float:
    clean = np.sort(vals[np.isfinite(vals)])
    n = len(clean)
    if n == 0:
        return float("nan")
    lo = int(math.floor(0.25 * n))
    hi = int(math.ceil(0.75 * n))
    trimmed = clean[lo:hi] if hi > lo else clean
    return float(np.mean(trimmed))


def _compute_cvar10(vals: np.ndarray) -> float:
    clean = np.sort(vals[np.isfinite(vals)])
    if len(clean) == 0:
        return float("nan")
    k = max(1, int(math.ceil(0.10 * len(clean))))
    return float(np.mean(clean[-k:]))


def _compute_rmst_80(recs: np.ndarray, rec_times: np.ndarray) -> float:
    eff = np.where(recs & np.isfinite(rec_times), np.minimum(rec_times, 80.0), 80.0)
    return float(np.mean(eff))


def _summarize_group(sub: pd.DataFrame, ref_map: dict[str, tuple[float, float]]) -> dict[str, Any]:
    rms = sub["rms_attitude_err_deg"].to_numpy(dtype=np.float64)
    rec = sub["recovered"].to_numpy(dtype=bool)
    rect = sub["recovery_time_s"].to_numpy(dtype=np.float64)
    rmst = _compute_rmst_80(rec, rect)

    # Paired regularized log-RMS ratio vs A7Z_zero_residual averaged per fault_sample_id first
    by_sample = sub.groupby("fault_sample_id", sort=False).agg(
        rms=("rms_attitude_err_deg", "mean"),
        rec=("recovered", "mean"),
        rect=(
            "recovery_time_s",
            lambda x: float(np.mean(np.where(np.isfinite(x), np.minimum(x, 80.0), 80.0))),
        ),
    )
    log_ratios: list[float] = []
    delta_rmsts: list[float] = []
    for fid, row in by_sample.iterrows():
        ref_rms, ref_rmst = ref_map[str(fid)]
        log_ratios.append(math.log((float(row["rms"]) + 0.05) / (ref_rms + 0.05)))
        delta_rmsts.append(float(row["rect"]) - ref_rmst)

    gmr_reg = float(math.exp(np.mean(log_ratios))) if log_ratios else float("nan")
    delta_rmst_s = float(np.mean(delta_rmsts)) if delta_rmsts else float("nan")

    return {
        "n_rows": int(len(sub)),
        "n_unique_samples": int(len(by_sample)),
        "loc_pct": float(100.0 * sub["loss_of_control"].mean()),
        "recovered_pct": float(100.0 * sub["recovered"].mean()),
        "rms_median_deg": float(np.median(rms)),
        "rms_iqm_deg": _compute_iqm(rms),
        "rms_p95_deg": float(np.percentile(rms, 95)),
        "rms_cvar10_deg": _compute_cvar10(rms),
        "rmst_80s": rmst,
        "gmr_reg_vs_a7z": gmr_reg,
        "delta_rmst_vs_a7z_s": delta_rmst_s,
        "mean_rho_x_alpha": float(sub["mean_rho_x_alpha"].mean()),
        "mean_rl_torque_nm": float(sub["mean_rl_torque_nm"].mean()),
        "rl_active_pct": float(100.0 * sub["rl_active_fraction"].mean()),
        "m3_fa_pct": float(100.0 * sub["infeasibility_detected"].mean()),
    }


def _plot_learning_curves(curves_df: pd.DataFrame, out_png: Path) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(11, 7.5), dpi=150)
    a7z = curves_df[curves_df["arm_group"] == "A7Z_zero_residual"].iloc[0]
    a3 = curves_df[curves_df["arm_group"] == "A3_strong_classical"].iloc[0]
    a8 = curves_df[curves_df["arm_group"] == "A8_aftc"].iloc[0]

    for ax, col, ylabel, title in (
        (
            axes[0, 0],
            "gmr_reg_vs_a7z",
            "GMR_reg vs A7Z (< 1 better)",
            "Normalized Pointing Ratio vs A7Z",
        ),
        (axes[0, 1], "rms_iqm_deg", "RMS Attitude Error IQM (deg)", "Validation Pointing IQM"),
        (axes[1, 0], "rms_cvar10_deg", "CVaR_10 RMS Error (deg)", "Validation Worst-10% Tail"),
        (axes[1, 1], "m3_fa_pct", "M3 False-Alarm Rate (%)", "Controllable M3 False Alarms"),
    ):
        for arm, marker in (("A10a_clean_obs", "o"), ("A10b_asym_critic", "s")):
            sub = curves_df[curves_df["arm_group"] == arm].sort_values("milestone_step")
            ax.plot(
                sub["milestone_step"] / 1000.0, sub[col], marker=marker, linewidth=2.0, label=arm
            )
        ax.axhline(
            float(a7z[col]), linestyle="--", color="black", linewidth=1.2, label="A7Z_zero_residual"
        )
        ax.axhline(float(a8[col]), linestyle=":", color="tab:green", linewidth=1.3, label="A8_aftc")
        if col == "gmr_reg_vs_a7z":
            ax.axhline(0.85, linestyle="-.", color="tab:red", linewidth=1.0, label="H3 0.85x")
        ax.set_xlabel("Training Steps (k)")
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    _ = a3  # kept for clean reference parity
    fig.tight_layout()
    fig.savefig(out_png)
    plt.close(fig)


def _build_compute_plan(
    *,
    profile: dict[str, Any],
    curves_df: pd.DataFrame,
    eval_wall_s: float,
    n_eval_eps: int,
    pilot_steps: int,
) -> dict[str, Any]:
    agg_sps = float(profile["recommended_aggregate_steps_per_sec"])
    n_jobs = int(profile["recommended_parallel_jobs"])
    per_job_sps = float(profile["best_config"]["per_job_steps_per_sec"])
    eval_eps_per_s = n_eval_eps / max(eval_wall_s, 1e-6)

    def _plan_scenario(step_budget: int, hp_configs: int, n_train: int) -> dict[str, Any]:
        # E-37 HP parity: 5 primary learned arms (A4, A6, A9, A10a, A10b) x hp_configs x 2 seeds
        e37_train_jobs = 5 * hp_configs * 2
        e37_steps = e37_train_jobs * step_budget
        e37_train_wall_h = (e37_steps / max(agg_sps, 1e-6)) / 3600.0
        # Evaluate each HP screening run on 60 val samples (+ baselines amortized)
        e37_eval_eps = e37_train_jobs * 60 + 180
        e37_eval_wall_h = (e37_eval_eps / max(eval_eps_per_s, 1e-6)) / 3600.0

        # E-38 Final multi-seed training: 8 protocol arms (A4, A6, A9, A10a, A10b, A10-eps0.025,
        # A10-lqr_backbone, A10-noise_trained) + secondary A4@0.06 (= 9 arms) x n_train seeds
        # Note: A10a/A10b reuse 2 screening policies if desired or train clean n_train each
        e38_arms = 9
        e38_train_jobs = e38_arms * n_train
        e38_steps = e38_train_jobs * step_budget
        e38_train_wall_h = (e38_steps / max(agg_sps, 1e-6)) / 3600.0
        e38_val_sel_eps = (2 * n_train + 1) * 120
        e38_val_sel_wall_h = (e38_val_sel_eps / max(eval_eps_per_s, 1e-6)) / 3600.0

        total_wall_h = e37_train_wall_h + e37_eval_wall_h + e38_train_wall_h + e38_val_sel_wall_h
        single_job_compute_h = (
            (e37_steps + e38_steps) / max(per_job_sps, 1e-6)
        ) / 3600.0 + e37_eval_wall_h + e38_val_sel_wall_h
        return {
            "step_budget": step_budget,
            "hp_configs": hp_configs,
            "n_train": n_train,
            "e37_train_jobs": e37_train_jobs,
            "e38_train_jobs": e38_train_jobs,
            "e37_wall_hours": round(e37_train_wall_h + e37_eval_wall_h, 2),
            "e38_wall_hours": round(e38_train_wall_h + e38_val_sel_wall_h, 2),
            "total_campaign_wall_hours": round(total_wall_h, 2),
            "equivalent_single_job_hours": round(single_job_compute_h, 2),
            "exceeds_48_wall_hours": total_wall_h > 48.0,
            "exceeds_48_single_job_hours": single_job_compute_h > 48.0,
        }

    # Check convergence gain between 150k and 200k on val
    a10b_curve = curves_df[curves_df["arm_group"] == "A10b_asym_critic"].set_index("milestone_step")
    delta_150_200 = None
    if 150_000 in a10b_curve.index and 200_000 in a10b_curve.index:
        delta_150_200 = float(
            a10b_curve.loc[200_000, "gmr_reg_vs_a7z"] - a10b_curve.loc[150_000, "gmr_reg_vs_a7z"]
        )

    scenarios = {
        "full_6cfg_8seeds_150k": _plan_scenario(150_000, 6, 8),
        "full_6cfg_8seeds_200k": _plan_scenario(200_000, 6, 8),
        "trimmed_4cfg_5seeds_150k": _plan_scenario(150_000, 4, 5),
        "trimmed_6cfg_5seeds_150k": _plan_scenario(150_000, 6, 5),
    }
    return {
        "recommended_parallel_jobs": n_jobs,
        "measured_aggregate_steps_per_sec": round(agg_sps, 2),
        "measured_per_job_steps_per_sec": round(per_job_sps, 2),
        "measured_eval_episodes_per_sec_10workers": round(eval_eps_per_s, 3),
        "pilot_steps_tested": pilot_steps,
        "a10b_gmr_delta_150k_to_200k": delta_150_200,
        "scenarios": scenarios,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--pilot-steps", type=int, default=200_000)
    parser.add_argument("--n-val-per-stratum", type=int, default=12)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args()

    milestones = tuple(
        m for m in (30_000, 60_000, 100_000, 150_000, 200_000) if m <= args.pilot_steps
    )
    cfg_hash = sha256_canonical(
        {
            "experiment": "E-36",
            "pilot_steps": args.pilot_steps,
            "milestones": milestones,
            "n_val_per_stratum": args.n_val_per_stratum,
            "eps_g_nm": V3_DEFAULT_EPS_G_NM,
        }
    )
    run_meta = capture_run_metadata(cfg_hash)
    if (not args.allow_dirty) and run_meta.git_dirty:
        raise RuntimeError(
            "Working tree is dirty; pass --allow-dirty for dev smoke or commit first."
        )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    t_campaign_start = time.perf_counter()

    profile = _run_throughput_profile(args.out_dir)
    (args.out_dir / "throughput_profile.json").write_text(
        json.dumps(profile, indent=2), encoding="utf-8"
    )
    print(
        f"[1/4] Throughput complete: v2={profile['v2_baseline']['aggregate_steps_per_sec']:.1f} "
        f"steps/s, best v3={profile['recommended_aggregate_steps_per_sec']:.1f} steps/s "
        f"({profile['recommended_speedup_vs_v2']:.2f}x via "
        f"{profile['recommended_parallel_jobs']} parallel jobs)",
        flush=True,
    )

    # [2/4] Convergence pilot (4 jobs: A10a, A10b x seeds 90101, 90102)
    train_tasks = [
        {
            "arm_id": arm_id,
            "seed": seed,
            "pilot_steps": args.pilot_steps,
            "milestones": milestones,
            "require_clean_tree": not args.allow_dirty,
            "checkpoint_dir": str(args.out_dir / "checkpoints" / arm_id / f"seed_{seed}"),
        }
        for arm_id in PILOT_ARMS
        for seed in SCREENING_SEEDS
    ]
    n_train_workers = min(len(train_tasks), max(1, int(profile["recommended_parallel_jobs"])))
    print(
        f"[2/4] Launching {len(train_tasks)} x {args.pilot_steps:,}-step pilot trainings "
        f"({n_train_workers} concurrent learners)...",
        flush=True,
    )
    t_train0 = time.perf_counter()
    if n_train_workers == 1:
        train_results = [_train_pilot_worker(t) for t in train_tasks]
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=n_train_workers) as ex:
            train_results = list(ex.map(_train_pilot_worker, train_tasks))
    train_wall_s = time.perf_counter() - t_train0
    print(f"[2/4] Pilot training finished in {train_wall_s:.1f} s.", flush=True)

    # [3/4] Evaluate all 20 milestone checkpoints + A7Z, A3, A8_aftc on n_val paired samples
    panel = _build_val_panel(n_per_stratum=args.n_val_per_stratum)
    eval_tasks: list[dict[str, Any]] = []
    for base_arm in ("A7Z_zero_residual", "A3_strong_classical", "A8_aftc"):
        for fs, rep in panel:
            eval_tasks.append(
                {
                    "arm_group": base_arm,
                    "eval_arm_id": base_arm,
                    "milestone_step": 0,
                    "train_seed": 0,
                    "policy_dir": None,
                    "fault_sample": fs,
                    "oracle_report": rep,
                }
            )
    for tr in train_results:
        for ms_str, ms_dir in tr["milestone_dirs"].items():
            for fs, rep in panel:
                eval_tasks.append(
                    {
                        "arm_group": tr["arm_id"],
                        "eval_arm_id": "A10_ccr_v3",
                        "milestone_step": int(ms_str),
                        "train_seed": int(tr["seed"]),
                        "policy_dir": ms_dir,
                        "fault_sample": fs,
                        "oracle_report": rep,
                    }
                )

    print(
        f"[3/4] Evaluating {len(eval_tasks)} paired val episodes across {args.workers} workers...",
        flush=True,
    )
    t_eval0 = time.perf_counter()
    with concurrent.futures.ProcessPoolExecutor(
        max_workers=args.workers,
        initializer=_eval_worker_init,
        initargs=(str(SPACECRAFT_YAML),),
    ) as ex:
        eval_rows = list(ex.map(_eval_val_task, eval_tasks))
    eval_wall_s = time.perf_counter() - t_eval0

    raw_df = pd.DataFrame(eval_rows)
    analysis_dir = args.out_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    raw_df.to_csv(analysis_dir / "val_raw_episodes.csv", index=False)

    # Reference map from A7Z_zero_residual
    a7z_sub = raw_df[raw_df["arm_group"] == "A7Z_zero_residual"]
    ref_map: dict[str, tuple[float, float]] = {}
    for _, r in a7z_sub.iterrows():
        rmst_i = (
            float(r["recovery_time_s"])
            if r["recovered"] and np.isfinite(r["recovery_time_s"])
            else 80.0
        )
        ref_map[str(r["fault_sample_id"])] = (float(r["rms_attitude_err_deg"]), min(rmst_i, 80.0))

    curve_rows: list[dict[str, Any]] = []
    for (arm_grp, ms_step), gdf in raw_df.groupby(["arm_group", "milestone_step"], sort=True):
        s = _summarize_group(gdf, ref_map)
        curve_rows.append({"arm_group": str(arm_grp), "milestone_step": int(ms_step), **s})
    curves_df = pd.DataFrame(curve_rows)
    curves_df.to_csv(analysis_dir / "val_milestone_curves.csv", index=False)

    # Per-regime H3 diagnostics at final milestone + baselines
    max_ms = max(milestones)
    final_df = raw_df[
        (raw_df["arm_group"].isin(["A7Z_zero_residual", "A3_strong_classical", "A8_aftc"]))
        | (raw_df["milestone_step"] == max_ms)
    ]
    regime_rows: list[dict[str, Any]] = []
    for (arm_grp, stratum), gdf in final_df.groupby(["arm_group", "stratum"], sort=True):
        s = _summarize_group(gdf, ref_map)
        regime_rows.append({"arm_group": str(arm_grp), "stratum": str(stratum), **s})
    for arm_grp, gdf in final_df.groupby("arm_group", sort=True):
        s = _summarize_group(gdf, ref_map)
        regime_rows.append({"arm_group": str(arm_grp), "stratum": "ALL_CONTROLLABLE", **s})
    pd.DataFrame(regime_rows).to_csv(
        analysis_dir / "val_per_regime_h3_diagnostics.csv", index=False
    )

    _plot_learning_curves(curves_df, args.out_dir / "learning_curves.png")

    compute_plan = _build_compute_plan(
        profile=profile,
        curves_df=curves_df,
        eval_wall_s=eval_wall_s,
        n_eval_eps=len(eval_tasks),
        pilot_steps=args.pilot_steps,
    )
    (args.out_dir / "compute_plan.json").write_text(
        json.dumps(compute_plan, indent=2), encoding="utf-8"
    )

    total_wall_s = time.perf_counter() - t_campaign_start
    manifest = {
        "experiment_id": "E-36",
        "classification": "DEV",
        "git_dirty": run_meta.git_dirty,
        "git_commit": run_meta.git_commit,
        "timestamp_utc": run_meta.timestamp_utc,
        "wall_time_s": total_wall_s,
        "train_wall_time_s": train_wall_s,
        "eval_wall_time_s": eval_wall_s,
        "n_val_samples": len(panel),
        "n_eval_episodes": len(eval_tasks),
        "pilot_steps": args.pilot_steps,
        "milestones": list(milestones),
        "eps_g_nm": V3_DEFAULT_EPS_G_NM,
        "seeds_used": {
            "train": "1000..4999",
            "val": "5100..5599",
            "sac_screening": list(SCREENING_SEEDS),
        },
        "locked_regions_accessed": False,
        "quarantined_100_109_touched": False,
        "config_hashes": {
            "spacecraft_config.yaml": sha256_canonical(SPACECRAFT_YAML.read_text(encoding="utf-8")),
            "RESEARCH_PROTOCOL_V3.md": sha256_canonical(PROTOCOL_MD.read_text(encoding="utf-8")),
        },
        "train_runs": train_results,
        "run_metadata": run_meta.to_dict(),
    }
    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "wall_time_s": round(total_wall_s, 1),
                "git_dirty": run_meta.git_dirty,
                "throughput_best": profile["best_config"],
                "compute_plan_scenarios": compute_plan["scenarios"],
            },
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
