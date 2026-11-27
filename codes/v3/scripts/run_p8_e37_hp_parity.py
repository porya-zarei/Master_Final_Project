"""V3-P8 (E-37) Equal Hyperparameter Parity Screening (`5 arms x 6 HPs x 2 seeds = 60 runs`).

Strictly trains on `train` FaultSpace (`1000..4999`) with screening seeds `{90101, 90102}`,
evaluates final checkpoints ONLY on `n_val = 60` (`12 x 5` H3 strata, `val` seeds `5100..5599`),
records dual NPZ + external `.pt` SHA-256 hashes, and selects each arm's winning HP config.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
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
import pandas as pd  # noqa: E402

from adcs.control import V3_DEFAULT_EPS_G_NM  # noqa: E402
from adcs.training.p8_protocol import (  # noqa: E402
    E37_PRIMARY_ARMS,
    E37_SCREENING_SEEDS,
    E37_STRATUM_VAL_SEEDS,
    H3_STRATA,
    P8_HP_CONFIGS,
    build_controllable_val_panel,
    compute_a7z_ref_map,
    run_cached_val_evaluations,
    select_e37_winning_hp,
    summarize_val_monitoring,
    train_p8_job_worker,
    verify_p8_seed_disjointness,
)
from adcs.training.v3_env import default_obs_mode_for_arm  # noqa: E402
from adcs.utils import capture_run_metadata, sha256_canonical  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"
PROTOCOL_MD = REPO_ROOT / "RESEARCH_PROTOCOL_V3.md"


def _eval_arm_id_for_e37(arm_id: str) -> str:
    if arm_id in ("A10a_clean_obs", "A10b_asym_critic"):
        return "A10_ccr_v3"
    return arm_id


def _plot_e37_comparison(summary_df: pd.DataFrame, out_png: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), dpi=150)
    hp_ids = [cfg.hp_id for cfg in P8_HP_CONFIGS]
    x = range(len(hp_ids))

    for arm in E37_PRIMARY_ARMS:
        sub = summary_df[summary_df["arm_group"] == arm].set_index("hp_id")
        gmrs = [float(sub.loc[h, "gmr_reg_vs_a7z"]) for h in hp_ids]
        locs = [float(sub.loc[h, "loc_pct"]) for h in hp_ids]
        axes[0].plot(x, gmrs, marker="o", linewidth=1.8, label=arm)
        axes[1].plot(x, locs, marker="s", linewidth=1.8, label=arm)

    axes[0].axhline(1.0, linestyle="--", color="black", linewidth=1.0, label="A7Z (1.0)")
    axes[0].set_xticks(list(x))
    axes[0].set_xticklabels(hp_ids, rotation=25, ha="right", fontsize=8)
    axes[0].set_ylabel("GMR_reg vs A7Z (< 1 better)")
    axes[0].set_title("E-37 Validation Pointing Across 6 HPs")
    axes[0].grid(alpha=0.3)
    axes[0].legend(fontsize=8)

    axes[1].set_xticks(list(x))
    axes[1].set_xticklabels(hp_ids, rotation=25, ha="right", fontsize=8)
    axes[1].set_ylabel("Controllable LoC (%)")
    axes[1].set_title("E-37 Validation Safety Across 6 HPs")
    axes[1].grid(alpha=0.3)
    axes[1].legend(fontsize=8)

    fig.tight_layout()
    fig.savefig(out_png)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--pt-dir", type=Path, required=True)
    parser.add_argument("--workers-train", type=int, default=4)
    parser.add_argument("--workers-eval", type=int, default=10)
    parser.add_argument("--total-steps", type=int, default=200_000)
    parser.add_argument("--n-val-per-stratum", type=int, default=12)
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args()

    verify_p8_seed_disjointness()
    cfg_hash = sha256_canonical(
        {
            "experiment": "E-37",
            "arms": E37_PRIMARY_ARMS,
            "hp_configs": [cfg.hp_id for cfg in P8_HP_CONFIGS],
            "seeds": E37_SCREENING_SEEDS,
            "total_steps": args.total_steps,
            "n_val_per_stratum": args.n_val_per_stratum,
            "eps_g_nm": V3_DEFAULT_EPS_G_NM,
        }
    )
    run_meta = capture_run_metadata(cfg_hash)
    if (not args.allow_dirty) and run_meta.git_dirty:
        raise RuntimeError(
            "Working tree is dirty; commit before launching E-37 or pass --allow-dirty."
        )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.pt_dir.mkdir(parents=True, exist_ok=True)
    t_start = time.perf_counter()

    train_jobs: list[dict[str, Any]] = []
    for arm_id in E37_PRIMARY_ARMS:
        for hp_cfg in P8_HP_CONFIGS:
            for seed in E37_SCREENING_SEEDS:
                out_sub = args.out_dir / "checkpoints" / arm_id / hp_cfg.hp_id / f"seed_{seed}"
                pt_sub = (
                    args.pt_dir / arm_id / hp_cfg.hp_id / f"seed_{seed}" / "policy_checkpoint.pt"
                )
                train_jobs.append(
                    {
                        "spacecraft_yaml": str(SPACECRAFT_YAML),
                        "arm_id": arm_id,
                        "hp_id": hp_cfg.hp_id,
                        "seed": seed,
                        "total_steps": args.total_steps,
                        "eps_g_nm": V3_DEFAULT_EPS_G_NM,
                        "obs_mode": default_obs_mode_for_arm(arm_id),
                        "out_dir": str(out_sub),
                        "pt_file": str(pt_sub),
                        "require_clean_tree": not args.allow_dirty,
                    }
                )

    print(
        f"[E-37 1/3] Running {len(train_jobs)} x {args.total_steps:,}-step training jobs "
        f"({args.workers_train} workers)...",
        flush=True,
    )
    t_train0 = time.perf_counter()
    train_results: list[dict[str, Any]] = []
    if args.workers_train == 1:
        for j in train_jobs:
            res = train_p8_job_worker(j)
            train_results.append(res)
            print(
                f"  done {res['arm_id']} / {res['hp_id']} / s{res['seed']} "
                f"({res['wall_time_s']:.1f}s, cached={res['resumed_cached']})",
                flush=True,
            )
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers_train) as ex:
            futs = [ex.submit(train_p8_job_worker, j) for j in train_jobs]
            for fut in concurrent.futures.as_completed(futs):
                res = fut.result()
                train_results.append(res)
                print(
                    f"  done [{len(train_results)}/{len(train_jobs)}] {res['arm_id']} / "
                    f"{res['hp_id']} / s{res['seed']} ({res['wall_time_s']:.1f}s, "
                    f"cached={res['resumed_cached']})",
                    flush=True,
                )
    train_results.sort(key=lambda r: (str(r["arm_id"]), str(r["hp_id"]), int(r["seed"])))
    train_wall_s = time.perf_counter() - t_train0

    print(
        f"[E-37 2/3] Building val panel ({args.n_val_per_stratum} x {len(H3_STRATA)} strata) "
        f"and evaluating final checkpoints...",
        flush=True,
    )
    panel = build_controllable_val_panel(
        SPACECRAFT_YAML,
        stratum_seeds=E37_STRATUM_VAL_SEEDS,
        n_per_stratum=args.n_val_per_stratum,
    )
    eval_tasks: list[dict[str, Any]] = []
    for base_arm in ("A7Z_zero_residual", "A3_strong_classical", "A8_aftc"):
        for fs, rep in panel:
            eval_tasks.append(
                {
                    "cache_key": f"{base_arm}__base__0__{fs.fault_sample_id}",
                    "arm_group": base_arm,
                    "eval_arm_id": base_arm,
                    "hp_id": "baseline",
                    "train_seed": 0,
                    "policy_dir": None,
                    "fault_sample": fs,
                    "oracle_report": rep,
                    "eps_g_nm": V3_DEFAULT_EPS_G_NM,
                }
            )
    for tr in train_results:
        eval_arm = _eval_arm_id_for_e37(str(tr["arm_id"]))
        for fs, rep in panel:
            eval_tasks.append(
                {
                    "cache_key": (
                        f"{tr['arm_id']}__{tr['hp_id']}__{tr['seed']}__"
                        f"{tr['npz_file_sha256'][:12]}__{fs.fault_sample_id}"
                    ),
                    "arm_group": str(tr["arm_id"]),
                    "eval_arm_id": eval_arm,
                    "hp_id": str(tr["hp_id"]),
                    "train_seed": int(tr["seed"]),
                    "policy_dir": str(tr["out_dir"]),
                    "fault_sample": fs,
                    "oracle_report": rep,
                    "eps_g_nm": V3_DEFAULT_EPS_G_NM,
                }
            )

    eval_rows, eval_wall_s = run_cached_val_evaluations(
        spacecraft_yaml=SPACECRAFT_YAML,
        tasks=eval_tasks,
        cache_jsonl=args.out_dir / "eval_cache.jsonl",
        workers=args.workers_eval,
    )
    raw_df = pd.DataFrame(eval_rows)
    analysis_dir = args.out_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    raw_df.to_csv(analysis_dir / "e37_raw_episodes.csv", index=False)

    ref_map = compute_a7z_ref_map(raw_df)
    summary_rows: list[dict[str, Any]] = []
    for (arm_grp, hp_id), gdf in raw_df.groupby(["arm_group", "hp_id"], sort=True):
        stats = summarize_val_monitoring(gdf, ref_map)
        summary_rows.append({"arm_group": str(arm_grp), "hp_id": str(hp_id), **stats})
    summary_df = pd.DataFrame(summary_rows)
    summary_df.to_csv(analysis_dir / "e37_arm_hp_summary.csv", index=False)

    selected_hps: dict[str, dict[str, Any]] = {}
    for arm in E37_PRIMARY_ARMS:
        arm_sub = summary_df[summary_df["arm_group"] == arm]
        best_hp = select_e37_winning_hp(arm_sub)
        best_row = arm_sub[arm_sub["hp_id"] == best_hp].iloc[0].to_dict()
        selected_hps[arm] = {
            "hp_id": best_hp,
            "summary": best_row,
        }
    (args.out_dir / "e37_selected_hps.json").write_text(
        json.dumps(selected_hps, indent=2), encoding="utf-8"
    )

    # Per-regime H3 monitoring for selected winning HPs + baselines
    regime_rows: list[dict[str, Any]] = []
    for arm_grp in ("A7Z_zero_residual", "A3_strong_classical", "A8_aftc"):
        sub = raw_df[raw_df["arm_group"] == arm_grp]
        for stratum, gdf in sub.groupby("stratum", sort=True):
            regime_rows.append(
                {
                    "arm_group": arm_grp,
                    "hp_id": "baseline",
                    "stratum": str(stratum),
                    **summarize_val_monitoring(gdf, ref_map),
                }
            )
    for arm in E37_PRIMARY_ARMS:
        win_hp = selected_hps[arm]["hp_id"]
        sub = raw_df[(raw_df["arm_group"] == arm) & (raw_df["hp_id"] == win_hp)]
        for stratum, gdf in sub.groupby("stratum", sort=True):
            regime_rows.append(
                {
                    "arm_group": arm,
                    "hp_id": win_hp,
                    "stratum": str(stratum),
                    **summarize_val_monitoring(gdf, ref_map),
                }
            )
    pd.DataFrame(regime_rows).to_csv(analysis_dir / "e37_per_regime_monitoring.csv", index=False)

    _plot_e37_comparison(summary_df, args.out_dir / "e37_hp_comparison.png")

    total_wall_s = time.perf_counter() - t_start
    manifest = {
        "experiment_id": "E-37",
        "classification": "DEV",
        "git_dirty": run_meta.git_dirty,
        "git_commit": run_meta.git_commit,
        "timestamp_utc": run_meta.timestamp_utc,
        "wall_time_s": total_wall_s,
        "train_wall_time_s": train_wall_s,
        "eval_wall_time_s": eval_wall_s,
        "total_steps_per_job": args.total_steps,
        "checkpoint_selection_rule": "final_checkpoint_only_200k",
        "eps_g_nm": V3_DEFAULT_EPS_G_NM,
        "n_val_samples": len(panel),
        "n_eval_episodes": len(eval_tasks),
        "seeds_used": {
            "train": "1000..4999",
            "val": E37_STRATUM_VAL_SEEDS,
            "sac_screening": list(E37_SCREENING_SEEDS),
        },
        "locked_regions_accessed": False,
        "quarantined_100_109_touched": False,
        "config_hashes": {
            "spacecraft_config.yaml": sha256_canonical(SPACECRAFT_YAML.read_text(encoding="utf-8")),
            "RESEARCH_PROTOCOL_V3.md": sha256_canonical(PROTOCOL_MD.read_text(encoding="utf-8")),
        },
        "selected_hps": selected_hps,
        "train_runs": train_results,
        "run_metadata": run_meta.to_dict(),
    }
    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(
        f"[E-37 3/3] Complete in {total_wall_s:.1f}s. Selected HPs: "
        + json.dumps({k: v["hp_id"] for k, v in selected_hps.items()}),
        flush=True,
    )


if __name__ == "__main__":
    main()
