"""V3-P8 (E-38) Multi-Seed Training, A10a/b Val Selection, Exploratory AFTC & Candidate Freeze.

Executes across strictly disjoint seeds `90001..90008` (8 seeds x 200k steps, final checkpoints
ONLY, zero E030 reuse) and evaluates on a disjoint `n_val = 120` controllable `val` panel
(`24 x 5` H3 strata, `val` seeds `5600..6599`) with complete per-regime, tail-excess, M3 FA,
residual-activity, and AMEND-05 secondary monitoring.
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
    E38_A10_DEPLOYMENT_ONLY_ABLATIONS,
    E38_NON_LEARNED_BASELINES,
    E38_STAGE1_TRAINED_ARMS,
    E38_STAGE2_TRAINED_ARMS,
    E38_STRATUM_VAL_SEEDS,
    E38_TRAIN_SEEDS,
    H3_STRATA,
    build_controllable_val_panel,
    compute_a7z_ref_map,
    eps_g_for_trained_arm,
    obs_mode_for_arm,
    run_cached_val_evaluations,
    select_a10_variant,
    summarize_val_monitoring,
    train_p8_job_worker,
    verify_p8_seed_disjointness,
)
from adcs.utils import capture_run_metadata, sha256_canonical  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"
PROTOCOL_MD = REPO_ROOT / "RESEARCH_PROTOCOL_V3.md"


def _hp_for_stage1_arm(arm_id: str, selected_hps: dict[str, Any]) -> str:
    if arm_id == "A4_unstructured_rl_eps0.06":
        return str(selected_hps["A4_unstructured_rl"]["hp_id"])
    return str(selected_hps[arm_id]["hp_id"])


def _eval_arm_id_for_stage1(arm_id: str) -> str:
    if arm_id in ("A10a_clean_obs", "A10b_asym_critic"):
        return "A10_ccr_v3"
    return arm_id


def _run_train_batch(
    jobs: list[dict[str, Any]], workers: int, tag: str
) -> tuple[list[dict[str, Any]], float]:
    t0 = time.perf_counter()
    results: list[dict[str, Any]] = []
    if workers == 1:
        for j in jobs:
            res = train_p8_job_worker(j)
            results.append(res)
            print(
                f"  [{tag}] {res['arm_id']} / {res['hp_id']} / s{res['seed']} "
                f"({res['wall_time_s']:.1f}s, cached={res['resumed_cached']})",
                flush=True,
            )
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(train_p8_job_worker, j) for j in jobs]
            for fut in concurrent.futures.as_completed(futs):
                res = fut.result()
                results.append(res)
                print(
                    f"  [{tag} {len(results)}/{len(jobs)}] {res['arm_id']} / {res['hp_id']} / "
                    f"s{res['seed']} ({res['wall_time_s']:.1f}s, cached={res['resumed_cached']})",
                    flush=True,
                )
    results.sort(key=lambda r: (str(r["arm_id"]), int(r["seed"])))
    return results, time.perf_counter() - t0


def _plot_e38_summary(arm_df: pd.DataFrame, regime_df: pd.DataFrame, out_png: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2), dpi=150)

    order = [
        "A3_strong_classical",
        "A8_aftc",
        "A7Z_zero_residual",
        "A7R_random_residual",
        "A10_ccr_v3",
        "A10a_clean_obs",
        "A10b_asym_critic",
        "A9_rl_rta",
        "A6_rl_oracle_gate",
        "A4_unstructured_rl",
        "A4_unstructured_rl_eps0.06",
        "A10-eps0.025",
        "A10-lqr_backbone",
        "A10-noise_trained",
        "A10-aftc_backbone",
    ]
    sub = arm_df.set_index("arm_group")
    present = [a for a in order if a in sub.index]
    gmrs = [float(sub.loc[a, "gmr_reg_vs_a7z"]) for a in present]
    axes[0].barh(present, gmrs, color="#2b6cb0")
    axes[0].axvline(1.0, linestyle="--", color="black", linewidth=1.0)
    axes[0].axvline(1.25, linestyle=":", color="red", linewidth=1.0)
    axes[0].set_xlabel("GMR_reg vs A7Z (< 1 better)")
    axes[0].set_title("E-38 Validation Pointing Summary (n_val=120)")
    axes[0].invert_yaxis()
    axes[0].grid(alpha=0.3, axis="x")

    for arm in ("A10a_clean_obs", "A10b_asym_critic", "A8_aftc", "A10-aftc_backbone"):
        rsub = regime_df[regime_df["arm_group"] == arm].set_index("stratum")
        strata = [s for s in H3_STRATA if s in rsub.index]
        vals = [float(rsub.loc[s, "gmr_reg_vs_a7z"]) for s in strata]
        axes[1].plot(strata, vals, marker="o", linewidth=1.8, label=arm)
    axes[1].axhline(1.0, linestyle="--", color="black", linewidth=1.0, label="A7Z (1.0)")
    axes[1].set_ylabel("Stratum GMR_reg vs A7Z")
    axes[1].set_title("Per-Regime H3 Comparison on Validation")
    axes[1].tick_params(axis="x", rotation=20)
    axes[1].grid(alpha=0.3)
    axes[1].legend(fontsize=8)

    fig.tight_layout()
    fig.savefig(out_png)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--e37-selected-hps", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--pt-dir", type=Path, required=True)
    parser.add_argument("--workers-train", type=int, default=4)
    parser.add_argument("--workers-eval", type=int, default=10)
    parser.add_argument("--total-steps", type=int, default=200_000)
    parser.add_argument("--n-val-per-stratum", type=int, default=24)
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args()

    verify_p8_seed_disjointness()
    selected_hps = json.loads(args.e37_selected_hps.read_text(encoding="utf-8"))
    cfg_hash = sha256_canonical(
        {
            "experiment": "E-38",
            "selected_hps": {k: v["hp_id"] for k, v in selected_hps.items()},
            "seeds": E38_TRAIN_SEEDS,
            "total_steps": args.total_steps,
            "n_val_per_stratum": args.n_val_per_stratum,
            "eps_g_nm": V3_DEFAULT_EPS_G_NM,
        }
    )
    run_meta = capture_run_metadata(cfg_hash)
    if (not args.allow_dirty) and run_meta.git_dirty:
        raise RuntimeError(
            "Working tree is dirty; commit before launching E-38 or pass --allow-dirty."
        )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.pt_dir.mkdir(parents=True, exist_ok=True)
    t_start = time.perf_counter()

    # Stage 1: Train 6 arms x 8 seeds (48 jobs)
    stage1_jobs: list[dict[str, Any]] = []
    for arm_id in E38_STAGE1_TRAINED_ARMS:
        hp_id = _hp_for_stage1_arm(arm_id, selected_hps)
        eps_g = eps_g_for_trained_arm(arm_id)
        obs_m = obs_mode_for_arm(arm_id)
        for seed in E38_TRAIN_SEEDS:
            stage1_jobs.append(
                {
                    "spacecraft_yaml": str(SPACECRAFT_YAML),
                    "arm_id": arm_id,
                    "hp_id": hp_id,
                    "seed": seed,
                    "total_steps": args.total_steps,
                    "eps_g_nm": eps_g,
                    "obs_mode": obs_m,
                    "out_dir": str(args.out_dir / "checkpoints" / arm_id / f"seed_{seed}"),
                    "pt_file": str(args.pt_dir / arm_id / f"seed_{seed}" / "policy_checkpoint.pt"),
                    "require_clean_tree": not args.allow_dirty,
                }
            )
    print(
        f"[E-38 1/4] Stage 1 training ({len(stage1_jobs)} jobs x {args.total_steps:,})...",
        flush=True,
    )
    stage1_runs, train_s1_wall = _run_train_batch(stage1_jobs, args.workers_train, "S1")

    # Selection gate on disjoint controllable val panel (n_val = 120)
    print(
        f"[E-38 2/4] Evaluating A10a/A10b selection panel "
        f"({args.n_val_per_stratum} x {len(H3_STRATA)} strata)...",
        flush=True,
    )
    panel = build_controllable_val_panel(
        SPACECRAFT_YAML,
        stratum_seeds=E38_STRATUM_VAL_SEEDS,
        n_per_stratum=args.n_val_per_stratum,
    )
    eval_cache = args.out_dir / "eval_cache.jsonl"

    sel_tasks: list[dict[str, Any]] = []
    for base_arm in ("A7Z_zero_residual", "A3_strong_classical", "A8_aftc"):
        for fs, rep in panel:
            sel_tasks.append(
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
    for tr in stage1_runs:
        if tr["arm_id"] not in ("A10a_clean_obs", "A10b_asym_critic"):
            continue
        for fs, rep in panel:
            sel_tasks.append(
                {
                    "cache_key": (
                        f"{tr['arm_id']}__{tr['seed']}__{tr['npz_file_sha256'][:12]}__"
                        f"{fs.fault_sample_id}"
                    ),
                    "arm_group": str(tr["arm_id"]),
                    "eval_arm_id": "A10_ccr_v3",
                    "hp_id": str(tr["hp_id"]),
                    "train_seed": int(tr["seed"]),
                    "policy_dir": str(tr["out_dir"]),
                    "fault_sample": fs,
                    "oracle_report": rep,
                    "eps_g_nm": V3_DEFAULT_EPS_G_NM,
                }
            )

    sel_rows, eval_sel_wall = run_cached_val_evaluations(
        spacecraft_yaml=SPACECRAFT_YAML,
        tasks=sel_tasks,
        cache_jsonl=eval_cache,
        workers=args.workers_eval,
    )
    sel_df = pd.DataFrame(sel_rows)
    ref_map = compute_a7z_ref_map(sel_df)
    selection = select_a10_variant(sel_df, ref_map)
    selected_a10_arm = str(selection["selected_arm"])
    selected_obs_mode = selection["selected_obs_mode"]
    selected_a10_hp = str(selected_hps[selected_a10_arm]["hp_id"])
    selection["selected_hp_id"] = selected_a10_hp
    (args.out_dir / "a10_selection_decision.json").write_text(
        json.dumps(selection, indent=2), encoding="utf-8"
    )
    print(
        f"[E-38 2/4] Selected A10 variant: {selected_a10_arm} ({selected_obs_mode}, "
        f"hp={selected_a10_hp}) via {selection['deciding_step']}.",
        flush=True,
    )

    # Stage 2: Train 4 downstream arms x 8 seeds (32 jobs) using selected A10 HP & obs_mode
    stage2_jobs: list[dict[str, Any]] = []
    for arm_id in E38_STAGE2_TRAINED_ARMS:
        eps_g = eps_g_for_trained_arm(arm_id)
        obs_m = obs_mode_for_arm(arm_id, selected_obs_mode)
        for seed in E38_TRAIN_SEEDS:
            stage2_jobs.append(
                {
                    "spacecraft_yaml": str(SPACECRAFT_YAML),
                    "arm_id": arm_id,
                    "hp_id": selected_a10_hp,
                    "seed": seed,
                    "total_steps": args.total_steps,
                    "eps_g_nm": eps_g,
                    "obs_mode": obs_m,
                    "out_dir": str(args.out_dir / "checkpoints" / arm_id / f"seed_{seed}"),
                    "pt_file": str(args.pt_dir / arm_id / f"seed_{seed}" / "policy_checkpoint.pt"),
                    "require_clean_tree": not args.allow_dirty,
                }
            )
    print(
        f"[E-38 3/4] Stage 2 training ({len(stage2_jobs)} jobs x {args.total_steps:,})...",
        flush=True,
    )
    stage2_runs, train_s2_wall = _run_train_batch(stage2_jobs, args.workers_train, "S2")
    all_runs = stage1_runs + stage2_runs

    # Stage 3: Full monitoring eval across all remaining arms, deployment ablations & A7R
    print(
        "[E-38 4/4] Running full validation monitoring across all protocol & ablation arms...",
        flush=True,
    )
    rem_tasks: list[dict[str, Any]] = []
    # A7R_random_residual (paired per seed)
    for fs, rep in panel:
        rem_tasks.append(
            {
                "cache_key": f"A7R_random_residual__rand__0__{fs.fault_sample_id}",
                "arm_group": "A7R_random_residual",
                "eval_arm_id": "A7R_random_residual",
                "hp_id": "random",
                "train_seed": 0,
                "policy_dir": None,
                "fault_sample": fs,
                "oracle_report": rep,
                "eps_g_nm": V3_DEFAULT_EPS_G_NM,
                "random_seed": fs.sample_seed,
            }
        )
    # Remaining trained arms
    for tr in all_runs:
        if tr["arm_id"] in ("A10a_clean_obs", "A10b_asym_critic"):
            continue
        for fs, rep in panel:
            rem_tasks.append(
                {
                    "cache_key": (
                        f"{tr['arm_id']}__{tr['seed']}__{tr['npz_file_sha256'][:12]}__"
                        f"{fs.fault_sample_id}"
                    ),
                    "arm_group": str(tr["arm_id"]),
                    "eval_arm_id": _eval_arm_id_for_stage1(str(tr["arm_id"])),
                    "hp_id": str(tr["hp_id"]),
                    "train_seed": int(tr["seed"]),
                    "policy_dir": str(tr["out_dir"]),
                    "fault_sample": fs,
                    "oracle_report": rep,
                    "eps_g_nm": float(tr["eps_g_nm"]),
                }
            )
    # Canonical A10_ccr_v3 alias + 5 deployment-only ablations reusing selected A10 policies
    selected_a10_runs = [tr for tr in stage1_runs if tr["arm_id"] == selected_a10_arm]
    for tr in selected_a10_runs:
        for abl_arm in E38_A10_DEPLOYMENT_ONLY_ABLATIONS:
            for fs, rep in panel:
                rem_tasks.append(
                    {
                        "cache_key": (
                            f"{abl_arm}__{tr['seed']}__{tr['npz_file_sha256'][:12]}__"
                            f"{fs.fault_sample_id}"
                        ),
                        "arm_group": abl_arm,
                        "eval_arm_id": abl_arm,
                        "hp_id": str(tr["hp_id"]),
                        "train_seed": int(tr["seed"]),
                        "policy_dir": str(tr["out_dir"]),
                        "fault_sample": fs,
                        "oracle_report": rep,
                        "eps_g_nm": V3_DEFAULT_EPS_G_NM,
                    }
                )

    rem_rows, eval_rem_wall = run_cached_val_evaluations(
        spacecraft_yaml=SPACECRAFT_YAML,
        tasks=rem_tasks,
        cache_jsonl=eval_cache,
        workers=args.workers_eval,
    )
    a10_alias_df = sel_df[sel_df["arm_group"] == selected_a10_arm].copy()
    a10_alias_df["arm_group"] = "A10_ccr_v3"
    full_df = pd.concat([sel_df, a10_alias_df, pd.DataFrame(rem_rows)], ignore_index=True)

    analysis_dir = args.out_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    full_df.to_csv(analysis_dir / "e38_val_raw_episodes.csv", index=False)

    arm_rows: list[dict[str, Any]] = []
    for arm_grp, gdf in full_df.groupby("arm_group", sort=True):
        arm_rows.append({"arm_group": str(arm_grp), **summarize_val_monitoring(gdf, ref_map)})
    arm_df = pd.DataFrame(arm_rows)
    arm_df.to_csv(analysis_dir / "e38_arm_summary.csv", index=False)

    regime_rows: list[dict[str, Any]] = []
    for (arm_grp, stratum), gdf in full_df.groupby(["arm_group", "stratum"], sort=True):
        regime_rows.append(
            {
                "arm_group": str(arm_grp),
                "stratum": str(stratum),
                **summarize_val_monitoring(gdf, ref_map),
            }
        )
    regime_df = pd.DataFrame(regime_rows)
    regime_df.to_csv(analysis_dir / "e38_per_regime_monitoring.csv", index=False)

    seed_rows: list[dict[str, Any]] = []
    for (arm_grp, tseed), gdf in full_df.groupby(["arm_group", "train_seed"], sort=True):
        seed_rows.append(
            {
                "arm_group": str(arm_grp),
                "train_seed": int(tseed),
                **summarize_val_monitoring(gdf, ref_map),
            }
        )
    pd.DataFrame(seed_rows).to_csv(analysis_dir / "e38_per_seed_summary.csv", index=False)

    _plot_e38_summary(arm_df, regime_df, args.out_dir / "e38_val_comparison.png")

    # Build Candidate-Freeze Proposal referencing BOTH NPZ and external .pt hashes
    rel_exp_prefix = Path("codes/v3/experiments/E038_p8_multiseed_and_selection")
    frozen_policies: dict[str, list[dict[str, Any]]] = {}
    for tr in all_runs:
        arm_k = str(tr["arm_id"])
        rel_npz = (
            rel_exp_prefix / "checkpoints" / arm_k / f"seed_{tr['seed']}" / "policy_weights.npz"
        ).as_posix()
        frozen_policies.setdefault(arm_k, []).append(
            {
                "seed": int(tr["seed"]),
                "hp_id": str(tr["hp_id"]),
                "obs_mode": str(tr["obs_mode"]),
                "eps_g_nm": float(tr["eps_g_nm"]),
                "repo_npz_path": rel_npz,
                "weights_sha256": str(tr["weights_sha256"]),
                "npz_file_sha256": str(tr["npz_file_sha256"]),
                "external_pt_path": str(tr["pt_file"]),
                "pt_file_sha256": str(tr["pt_file_sha256"]),
            }
        )
    candidate_freeze = {
        "selected_a10_variant": selected_a10_arm,
        "selected_a10_hp_id": selected_a10_hp,
        "selected_a10_obs_mode": selected_obs_mode,
        "checkpoint_rule": "final_200k_checkpoint_only",
        "non_learned_baselines": list(E38_NON_LEARNED_BASELINES),
        "confirmatory_trained_arms": {
            "A10_ccr_v3": frozen_policies[selected_a10_arm],
            "unselected_appendix_variant": {
                "arm_id": str(selection["unselected_arm"]),
                "policies": frozen_policies[str(selection["unselected_arm"])],
            },
            "A4_unstructured_rl": frozen_policies["A4_unstructured_rl"],
            "A4_unstructured_rl_eps0.06": frozen_policies["A4_unstructured_rl_eps0.06"],
            "A6_rl_oracle_gate": frozen_policies["A6_rl_oracle_gate"],
            "A9_rl_rta": frozen_policies["A9_rl_rta"],
            "A10-eps0.025": frozen_policies["A10-eps0.025"],
            "A10-lqr_backbone": frozen_policies["A10-lqr_backbone"],
            "A10-noise_trained": frozen_policies["A10-noise_trained"],
        },
        "deployment_only_ablations_reusing_A10": {
            abl: {
                "source_arm": selected_a10_arm,
                "reused_policies_count": len(frozen_policies[selected_a10_arm]),
            }
            for abl in E38_A10_DEPLOYMENT_ONLY_ABLATIONS
        },
        "exploratory_outside_F1_F3_and_P6": {
            "A10-aftc_backbone": frozen_policies["A10-aftc_backbone"],
        },
    }
    (args.out_dir / "candidate_freeze_proposal.json").write_text(
        json.dumps(candidate_freeze, indent=2), encoding="utf-8"
    )

    total_wall_s = time.perf_counter() - t_start
    manifest = {
        "experiment_id": "E-38",
        "classification": "DEV",
        "git_dirty": run_meta.git_dirty,
        "git_commit": run_meta.git_commit,
        "timestamp_utc": run_meta.timestamp_utc,
        "wall_time_s": total_wall_s,
        "train_stage1_wall_time_s": train_s1_wall,
        "train_stage2_wall_time_s": train_s2_wall,
        "eval_selection_wall_time_s": eval_sel_wall,
        "eval_remaining_wall_time_s": eval_rem_wall,
        "total_steps_per_job": args.total_steps,
        "checkpoint_selection_rule": "final_checkpoint_only_200k",
        "eps_g_nm": V3_DEFAULT_EPS_G_NM,
        "n_val_samples": len(panel),
        "n_eval_episodes": int(len(full_df)),
        "seeds_used": {
            "train": "1000..4999",
            "val": E38_STRATUM_VAL_SEEDS,
            "sac_final": list(E38_TRAIN_SEEDS),
        },
        "locked_regions_accessed": False,
        "quarantined_100_109_touched": False,
        "config_hashes": {
            "spacecraft_config.yaml": sha256_canonical(SPACECRAFT_YAML.read_text(encoding="utf-8")),
            "RESEARCH_PROTOCOL_V3.md": sha256_canonical(PROTOCOL_MD.read_text(encoding="utf-8")),
            "e37_selected_hps.json": sha256_canonical(
                args.e37_selected_hps.read_text(encoding="utf-8")
            ),
        },
        "a10_selection": selection,
        "train_runs": all_runs,
        "run_metadata": run_meta.to_dict(),
    }
    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[E-38] Complete in {total_wall_s:.1f}s ({len(full_df)} eval eps).", flush=True)


if __name__ == "__main__":
    main()
