"""Predetermined E-40 retrain under Kulhavy RLS + single fresh val selection (`D-29`, `AMEND-08`).

Reruns the exact E-38 training matrix (identical E-37 HPs, arms, seeds `90001..90008`, `200k`
steps, final checkpoints ONLY) with Kulhavy (1987) rank-1 directional forgetting active by default,
followed by **one** pre-declared fresh `val` evaluation on unused seeds:
  nominal: 8090..8113, bias_stiction: 8140..8163, partial_eff: 8190..8213,
  combined: 8240..8263, mismatch: 8420..8443  (n_val = 120)
Adds appendix comparator `A3_v2_estimator`, deduplicates `A10_ccr_v3` aliases at source, and
records the empirical `A7R` seeding spread (`sample_seed` vs fixed `0..7`) for H3 interpretation.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import shutil
import sys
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

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from adcs.control import V3_DEFAULT_EPS_G_NM  # noqa: E402
from adcs.control.residual_rl import TorchMLPResidualPolicy  # noqa: E402
from adcs.estimation.capability import CapabilityEstimatorConfig  # noqa: E402
from adcs.evaluation.confirmatory import (  # noqa: E402
    compute_gmr_vs_ref,
    deduplicate_arm_aliases,
    summarize_a7r_gmr_noise_band,
    validate_no_duplicate_episodes,
)
from adcs.faults import ConcreteStratumName  # noqa: E402
from adcs.training.p8_protocol import (  # noqa: E402
    E38_A10_DEPLOYMENT_ONLY_ABLATIONS,
    E38_STAGE1_TRAINED_ARMS,
    E38_STAGE2_TRAINED_ARMS,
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
from adcs.utils import capture_run_metadata, load_spacecraft_config, sha256_canonical  # noqa: E402

SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"
PROTOCOL_MD = REPO_ROOT / "RESEARCH_PROTOCOL_V3.md"

# Pre-declared unused val seeds from E-39 / D-29 / AMEND-08
E40_FRESH_VAL_SEEDS: dict[ConcreteStratumName, int] = {
    "nominal": 8090,
    "bias_stiction": 8140,
    "partial_eff": 8190,
    "combined": 8240,
    "mismatch": 8420,
}

E40_NON_LEARNED_BASELINES: tuple[str, ...] = (
    "A3_strong_classical",
    "A3_v2_estimator",
    "A8_aftc",
    "A7Z_zero_residual",
    "A7R_random_residual",
)


def _hp_for_stage1_arm(arm_id: str, selected_hps: dict[str, Any]) -> str:
    if arm_id == "A4_unstructured_rl_eps0.06":
        return str(selected_hps["A4_unstructured_rl"]["hp_id"])
    return str(selected_hps[arm_id]["hp_id"])


def _eval_arm_id_for_stage1(arm_id: str) -> str:
    if arm_id in ("A10a_clean_obs", "A10b_asym_critic"):
        return "A10_ccr_v3"
    return arm_id


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _prepare_reused_e38_a6_runs(
    proposal_path: Path,
    out_dir: Path,
    pt_dir: Path,
    *,
    expected_hp_id: str,
) -> list[dict[str, Any]]:
    """Verify E-38 A6_rl_oracle_gate hashes and stage reused checkpoints for Go-B E-40."""
    proposal = json.loads(proposal_path.read_text(encoding="utf-8"))
    entries = proposal["confirmatory_trained_arms"]["A6_rl_oracle_gate"]
    expected_seeds = set(E38_TRAIN_SEEDS)
    found_seeds = {int(e["seed"]) for e in entries}
    if len(entries) != len(E38_TRAIN_SEEDS) or found_seeds != expected_seeds:
        raise ValueError(
            f"Expected A6 seeds {sorted(expected_seeds)}, "
            f"got {sorted(found_seeds)} in {proposal_path}"
        )

    workspace_root = REPO_ROOT.parents[1]
    reused: list[dict[str, Any]] = []
    for entry in sorted(entries, key=lambda e: int(e["seed"])):
        seed = int(entry["seed"])
        if str(entry["hp_id"]) != expected_hp_id:
            raise ValueError(
                f"E-38 A6 seed {seed} hp_id={entry['hp_id']!r} != expected {expected_hp_id!r}"
            )
        if abs(float(entry["eps_g_nm"]) - V3_DEFAULT_EPS_G_NM) > 1e-12:
            raise ValueError(f"E-38 A6 seed {seed} eps_g_nm={entry['eps_g_nm']!r} mismatch")
        if str(entry["obs_mode"]) != "noisy":
            raise ValueError(f"E-38 A6 seed {seed} obs_mode={entry['obs_mode']!r} != 'noisy'")

        src_npz = workspace_root / str(entry["repo_npz_path"])
        src_dir = src_npz.parent
        src_pt = Path(str(entry["external_pt_path"]))
        if not src_npz.exists():
            raise FileNotFoundError(f"Missing E-38 A6 npz: {src_npz}")
        if not src_pt.exists():
            raise FileNotFoundError(f"Missing E-38 A6 pt: {src_pt}")

        npz_sha = _file_sha256(src_npz)
        if npz_sha != str(entry["npz_file_sha256"]):
            raise ValueError(
                f"NPZ SHA-256 mismatch for E-38 A6 s{seed}: {npz_sha} != {entry['npz_file_sha256']}"
            )
        pt_sha = _file_sha256(src_pt)
        if pt_sha != str(entry["pt_file_sha256"]):
            raise ValueError(
                f"PT SHA-256 mismatch for E-38 A6 s{seed}: {pt_sha} != {entry['pt_file_sha256']}"
            )
        pol = TorchMLPResidualPolicy.load(src_dir)
        weights_sha = str(pol.metadata.get("weights_sha256", ""))
        if weights_sha != str(entry["weights_sha256"]):
            raise ValueError(
                f"weights_sha256 mismatch for E-38 A6 s{seed}: "
                f"{weights_sha} != {entry['weights_sha256']}"
            )

        dst_dir = out_dir / "checkpoints" / "A6_rl_oracle_gate" / f"seed_{seed}"
        dst_pt = pt_dir / "A6_rl_oracle_gate" / f"seed_{seed}" / "policy_checkpoint.pt"
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst_pt.parent.mkdir(parents=True, exist_ok=True)
        for p in src_dir.iterdir():
            if p.is_file():
                shutil.copy2(p, dst_dir / p.name)
        shutil.copy2(src_pt, dst_pt)

        if _file_sha256(dst_dir / "policy_weights.npz") != npz_sha:
            raise RuntimeError(f"Post-copy NPZ SHA-256 check failed for A6 s{seed}")
        if _file_sha256(dst_pt) != pt_sha:
            raise RuntimeError(f"Post-copy PT SHA-256 check failed for A6 s{seed}")

        old_sum = json.loads((src_dir / "train_summary.json").read_text(encoding="utf-8"))
        reused.append(
            {
                "arm_id": "A6_rl_oracle_gate",
                "hp_id": expected_hp_id,
                "seed": seed,
                "eps_g_nm": V3_DEFAULT_EPS_G_NM,
                "obs_mode": "noisy",
                "out_dir": str(dst_dir),
                "pt_file": str(dst_pt),
                "weights_sha256": weights_sha,
                "npz_file_sha256": npz_sha,
                "pt_file_sha256": pt_sha,
                "wall_time_s": float(old_sum.get("wall_time_s", 0.0)),
                "steps_per_sec": float(old_sum.get("steps_per_sec", 0.0)),
                "episodes_completed": int(old_sum.get("episodes", 0)),
                "resumed_cached": True,
                "reused_from_e38": True,
                "source_e38_npz_path": str(entry["repo_npz_path"]),
                "source_e38_pt_path": str(entry["external_pt_path"]),
            }
        )
    return reused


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


def _plot_e40_summary(arm_df: pd.DataFrame, regime_df: pd.DataFrame, out_png: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.4), dpi=150)

    order = [
        "A3_strong_classical",
        "A3_v2_estimator",
        "A8_aftc",
        "A7Z_zero_residual",
        "A7R_random_residual",
        "A7R_sample_seed_noise_band",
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
    axes[0].set_title("E-40 Post-Kulhavy Fresh Val Pointing (n_val=120)")
    axes[0].invert_yaxis()
    axes[0].grid(alpha=0.3, axis="x")

    for arm in ("A10_ccr_v3", "A8_aftc", "A10-aftc_backbone"):
        rsub = regime_df[regime_df["arm_group"] == arm].set_index("stratum")
        strata = [s for s in H3_STRATA if s in rsub.index]
        if strata:
            vals = [float(rsub.loc[s, "gmr_reg_vs_a7z"]) for s in strata]
            axes[1].plot(strata, vals, marker="o", linewidth=1.8, label=arm)
    axes[1].axhline(1.0, linestyle="--", color="black", linewidth=1.0, label="A7Z (1.0)")
    axes[1].set_ylabel("Stratum GMR_reg vs A7Z")
    axes[1].set_title("E-40 Per-Regime H3 Breakdown")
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
    parser.add_argument("--workers-train", type=int, default=3)
    parser.add_argument("--workers-eval", type=int, default=12)
    parser.add_argument("--total-steps", type=int, default=200_000)
    parser.add_argument("--n-val-per-stratum", type=int, default=24)
    parser.add_argument("--allow-dirty", action="store_true")
    parser.add_argument("--dry-run-estimate", action="store_true")
    parser.add_argument(
        "--reuse-e38-a6",
        type=Path,
        default=None,
        help="Optional path to E-38 candidate_freeze_proposal.json for verified Go-B A6 reuse.",
    )
    args = parser.parse_args()

    verify_p8_seed_disjointness()
    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    cap_default = CapabilityEstimatorConfig.from_spacecraft(sc_cfg)
    if not cap_default.use_kulhavy_directional_forgetting:
        raise RuntimeError("E-40 requires use_kulhavy_directional_forgetting=True by default.")

    selected_hps = json.loads(args.e37_selected_hps.read_text(encoding="utf-8"))
    reuse_a6 = args.reuse_e38_a6 is not None
    if args.dry_run_estimate:
        panel = build_controllable_val_panel(
            SPACECRAFT_YAML,
            stratum_seeds=E40_FRESH_VAL_SEEDS,
            n_per_stratum=args.n_val_per_stratum,
        )
        all_jobs = (len(E38_STAGE1_TRAINED_ARMS) + len(E38_STAGE2_TRAINED_ARMS)) * len(
            E38_TRAIN_SEEDS
        )
        n_jobs = all_jobs - (len(E38_TRAIN_SEEDS) if reuse_a6 else 0)
        # Observed E-38 wall: 50.84 single-job hours for 80 jobs -> scaled linearly for 72 vs 80
        est_train_single_h = 50.84 * (float(n_jobs) / float(all_jobs)) * (
            float(args.total_steps) / 200_000.0
        )
        est_train_wall_h = est_train_single_h / max(1, int(args.workers_train))
        est_eval_wall_h = 1.80
        summary = {
            "experiment": "E-40",
            "mode": "Go-B_reuse_A6" if reuse_a6 else "Go-A_full_80",
            "kulhavy_default": True,
            "n_trained_jobs": n_jobs,
            "n_reused_a6_jobs": len(E38_TRAIN_SEEDS) if reuse_a6 else 0,
            "total_steps_per_job": args.total_steps,
            "workers_train": args.workers_train,
            "est_train_single_job_hours": round(est_train_single_h, 2),
            "est_train_wall_hours": round(est_train_wall_h, 2),
            "est_eval_wall_hours": est_eval_wall_h,
            "est_total_wall_hours": round(est_train_wall_h + est_eval_wall_h, 2),
            "exceeds_12h_gate": (est_train_wall_h + est_eval_wall_h) > 12.0,
            "fresh_val_panel_count": len(panel),
            "fresh_val_seed_ranges": {
                k: [v, v + args.n_val_per_stratum - 1]
                for k, v in E40_FRESH_VAL_SEEDS.items()
            },
            "non_learned_baselines": list(E40_NON_LEARNED_BASELINES),
        }
        print(json.dumps(summary, indent=2), flush=True)
        return

    cfg_hash = sha256_canonical(
        {
            "experiment": "E-40",
            "kulhavy_directional_forgetting": True,
            "reuse_e38_a6": reuse_a6,
            "selected_hps": {k: v["hp_id"] for k, v in selected_hps.items()},
            "seeds": E38_TRAIN_SEEDS,
            "total_steps": args.total_steps,
            "val_seeds": E40_FRESH_VAL_SEEDS,
            "n_val_per_stratum": args.n_val_per_stratum,
            "eps_g_nm": V3_DEFAULT_EPS_G_NM,
        }
    )
    run_meta = capture_run_metadata(cfg_hash)
    if (not args.allow_dirty) and run_meta.git_dirty:
        raise RuntimeError(
            "Working tree is dirty; commit before launching E-40 or pass --allow-dirty."
        )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.pt_dir.mkdir(parents=True, exist_ok=True)
    t_start = time.perf_counter()

    reused_a6_runs: list[dict[str, Any]] = []
    if args.reuse_e38_a6 is not None:
        a6_hp = _hp_for_stage1_arm("A6_rl_oracle_gate", selected_hps)
        reused_a6_runs = _prepare_reused_e38_a6_runs(
            args.reuse_e38_a6,
            args.out_dir,
            args.pt_dir,
            expected_hp_id=a6_hp,
        )
        print(
            f"[E-40 Go-B] Verified & staged {len(reused_a6_runs)} reused E-38 A6 checkpoints.",
            flush=True,
        )

    # Stage 1: Train 5 (Go-B) or 6 (Go-A) arms x 8 seeds under Kulhavy RLS
    stage1_jobs: list[dict[str, Any]] = []
    for arm_id in E38_STAGE1_TRAINED_ARMS:
        if reuse_a6 and arm_id == "A6_rl_oracle_gate":
            continue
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
        f"[E-40 1/4] Stage 1 training ({len(stage1_jobs)} jobs x {args.total_steps:,}"
        f"{', Go-B reused A6=8' if reuse_a6 else ''})...",
        flush=True,
    )
    stage1_runs, train_s1_wall = _run_train_batch(stage1_jobs, args.workers_train, "S1")
    stage1_runs.extend(reused_a6_runs)
    stage1_runs.sort(key=lambda r: (str(r["arm_id"]), int(r["seed"])))

    # Stage 2 election on pre-declared unused val panel (8090..8443, n_val=120)
    print(
        f"[E-40 2/4] Evaluating A10a/A10b on fresh unused val panel "
        f"({args.n_val_per_stratum} x {len(H3_STRATA)} strata)...",
        flush=True,
    )
    panel = build_controllable_val_panel(
        SPACECRAFT_YAML,
        stratum_seeds=E40_FRESH_VAL_SEEDS,
        n_per_stratum=args.n_val_per_stratum,
    )
    eval_cache = args.out_dir / "eval_cache.jsonl"

    sel_tasks: list[dict[str, Any]] = []
    for base_arm in ("A7Z_zero_residual", "A3_strong_classical", "A3_v2_estimator", "A8_aftc"):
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
        f"[E-40 2/4] Selected A10 variant: {selected_a10_arm} ({selected_obs_mode}, "
        f"hp={selected_a10_hp}) via {selection['deciding_step']}.",
        flush=True,
    )

    # Stage 2: Train remaining 4 arms (32 jobs) using selected A10 HP & obs_mode
    stage2_jobs: list[dict[str, Any]] = []
    for arm_id in E38_STAGE2_TRAINED_ARMS:
        eps_g = eps_g_for_trained_arm(arm_id)
        obs_m = "noisy" if arm_id == "A10-noise_trained" else selected_obs_mode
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
        f"[E-40 3/4] Stage 2 training ({len(stage2_jobs)} jobs x {args.total_steps:,})...",
        flush=True,
    )
    stage2_runs, train_s2_wall = _run_train_batch(stage2_jobs, args.workers_train, "S2")
    all_runs = stage1_runs + stage2_runs

    # Evaluate remaining baselines, A7R (fixed 8 seeds + sample_seed band), trained & ablations
    print(
        f"[E-40 4/4] Evaluating remaining arms & ablations on fresh panel (n_val={len(panel)})...",
        flush=True,
    )
    rem_tasks: list[dict[str, Any]] = []
    # Fixed 8-seed A7R (unconfounded appendix baseline)
    for rseed in range(8):
        for fs, rep in panel:
            rem_tasks.append(
                {
                    "cache_key": f"A7R_random_residual__fixed__{rseed}__{fs.fault_sample_id}",
                    "arm_group": "A7R_random_residual",
                    "eval_arm_id": "A7R_random_residual",
                    "hp_id": "random_fixed",
                    "train_seed": rseed,
                    "policy_dir": None,
                    "fault_sample": fs,
                    "oracle_report": rep,
                    "eps_g_nm": V3_DEFAULT_EPS_G_NM,
                    "random_seed": rseed,
                }
            )
    # Per-episode fs.sample_seed A7R (labelled explicitly to measure E-38-style GMR noise band)
    for fs, rep in panel:
        rem_tasks.append(
            {
                "cache_key": f"A7R_sample_seed_noise_band__0__{fs.fault_sample_id}",
                "arm_group": "A7R_sample_seed_noise_band",
                "eval_arm_id": "A7R_random_residual",
                "hp_id": "random_sample_seed",
                "train_seed": 0,
                "policy_dir": None,
                "fault_sample": fs,
                "oracle_report": rep,
                "eps_g_nm": V3_DEFAULT_EPS_G_NM,
                "random_seed": fs.sample_seed,
            }
        )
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
    for abl_id in E38_A10_DEPLOYMENT_ONLY_ABLATIONS:
        for tr in stage1_runs:
            if tr["arm_id"] != selected_a10_arm:
                continue
            for fs, rep in panel:
                rem_tasks.append(
                    {
                        "cache_key": (
                            f"{abl_id}__{selected_a10_arm}__{tr['seed']}__"
                            f"{tr['npz_file_sha256'][:12]}__{fs.fault_sample_id}"
                        ),
                        "arm_group": abl_id,
                        "eval_arm_id": abl_id,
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
    # Deduplicate at source: rename selected_a10_arm -> A10_ccr_v3 (NO duplicate copy rows!)
    raw_df = pd.concat([sel_df, pd.DataFrame(rem_rows)], ignore_index=True)
    full_df = deduplicate_arm_aliases(raw_df, selected_a10_variant=selected_a10_arm)
    validate_no_duplicate_episodes(full_df, selected_a10_variant=selected_a10_arm)

    analysis_dir = args.out_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    full_df.to_csv(analysis_dir / "e40_val_raw_episodes.csv", index=False)

    arm_rows: list[dict[str, Any]] = []
    for arm_grp, gdf in full_df.groupby("arm_group", sort=True):
        arm_rows.append({"arm_group": str(arm_grp), **summarize_val_monitoring(gdf, ref_map)})
    arm_df = pd.DataFrame(arm_rows)
    arm_df.to_csv(analysis_dir / "e40_arm_summary.csv", index=False)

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
    regime_df.to_csv(analysis_dir / "e40_per_regime_monitoring.csv", index=False)

    seed_rows: list[dict[str, Any]] = []
    for (arm_grp, tseed), gdf in full_df.groupby(["arm_group", "train_seed"], sort=True):
        seed_rows.append(
            {
                "arm_group": str(arm_grp),
                "train_seed": int(tseed),
                **summarize_val_monitoring(gdf, ref_map),
            }
        )
    pd.DataFrame(seed_rows).to_csv(analysis_dir / "e40_per_seed_summary.csv", index=False)

    a7r_band = summarize_a7r_gmr_noise_band(
        gmr_by_mode={
            "A7R_fixed_8seeds": compute_gmr_vs_ref(
                full_df[full_df["arm_group"] == "A7R_random_residual"], ref_map
            ),
            "A7R_sample_seed": compute_gmr_vs_ref(
                full_df[full_df["arm_group"] == "A7R_sample_seed_noise_band"], ref_map
            ),
        },
        n_val=len(panel),
    )
    (analysis_dir / "a7r_gmr_noise_band.json").write_text(
        json.dumps(a7r_band, indent=2), encoding="utf-8"
    )
    _plot_e40_summary(arm_df, regime_df, args.out_dir / "e40_val_comparison.png")

    rel_exp_prefix = Path("codes/v3/experiments/E040_p8_kulhavy_retrain_and_fresh_val")
    frozen_policies: dict[str, list[dict[str, Any]]] = {}
    for tr in all_runs:
        arm_k = str(tr["arm_id"])
        rel_npz = (
            rel_exp_prefix / "checkpoints" / arm_k / f"seed_{tr['seed']}" / "policy_weights.npz"
        ).as_posix()
        item: dict[str, Any] = {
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
        if tr.get("reused_from_e38"):
            item["reused_from_e38"] = True
            item["source_e38_npz_path"] = str(tr["source_e38_npz_path"])
            item["source_e38_pt_path"] = str(tr["source_e38_pt_path"])
        frozen_policies.setdefault(arm_k, []).append(item)
    candidate_freeze = {
        "kulhavy_directional_forgetting": True,
        "a6_reuse_mode": "Go-B_reused_from_E038" if reuse_a6 else "Go-A_retrained",
        "selected_a10_variant": selected_a10_arm,
        "selected_a10_hp_id": selected_a10_hp,
        "selected_a10_obs_mode": selected_obs_mode,
        "checkpoint_rule": "final_200k_checkpoint_only",
        "non_learned_baselines": list(E40_NON_LEARNED_BASELINES),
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
        "experiment_id": "E-40",
        "classification": "DEV",
        "kulhavy_directional_forgetting": True,
        "a6_reuse_mode": "Go-B_reused_from_E038" if reuse_a6 else "Go-A_retrained",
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
            "val_fresh_unused": E40_FRESH_VAL_SEEDS,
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
        "a7r_gmr_noise_band": a7r_band,
        "train_runs": all_runs,
        "run_metadata": run_meta.to_dict(),
    }
    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[E-40] Complete in {total_wall_s:.1f}s ({len(full_df)} eval eps).", flush=True)


if __name__ == "__main__":
    main()
