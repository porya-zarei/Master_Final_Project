"""CLI driver for V3-P7 (dev falsification) and V3-P11 (final test falsification).

Executes Sobol QMC, CMA-ES, and Au & Beck Subset Simulation across FaultSpace regions,
maintains an append-only SHA-256 episode cache and resumable checkpoints, reports
boundary and `infeasible_no_loc` samples separately, and archives plots & manifest.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Literal

for _env_var in (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
):
    os.environ.setdefault(_env_var, "1")

import pandas as pd  # noqa: E402

from adcs.control import V3_DEFAULT_EPS_G_NM  # noqa: E402
from adcs.evaluation.falsification import (  # noqa: E402
    ADCSFalsificationEvaluator,
    ArmTarget,
    CMAESSearcher,
    FalsificationCache,
    FalsificationRunConfig,
    SobolRandomSearcher,
    SubsetSimulationSearcher,
    annotate_worst_cases,
    build_falsification_tables,
    plot_failure_maps,
    plot_searcher_and_coverage,
    validate_falsification_access,
)
from adcs.evaluation.falsification.engine import _worker_init  # noqa: E402
from adcs.faults import (  # noqa: E402
    SEED_RANGES,
    UNIT_DIM,
    RegionName,
)
from adcs.utils import capture_run_metadata  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = REPO_ROOT.parents[1]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"
DEFAULT_POLICY_DIR = (
    REPO_ROOT
    / "experiments"
    / "E030_p1_diagnostic"
    / "checkpoints"
    / "A7_ccr_v2_eso"
    / "seed_42"
)
DEFAULT_ARMS = (
    "A3_strong_classical",
    "A8_aftc",
    "A7Z_zero_residual",
    "A4_unstructured_rl",
    "A4_unstructured_rl_eps0.06",
    "A9_rl_rta",
    "A10_ccr_v3",
    "v2_A7_ccr_v2_eso_eps0.06",
)
# Final confirmatory test-region falsification list (V3-P10 addition item 2)
FINAL_TEST_FALSIFICATION_ARMS = (
    "A10_ccr_v3",
    "A7Z_zero_residual",
    "A3_strong_classical",
    "A8_aftc",
    "A9_rl_rta",
    "A4_unstructured_rl",
    "A10-no_alpha",
    "A10-no_G",
    "A10-no_supervisor",
)


def _check_clean_git_tree(*, allow_dirty: bool) -> bool:
    proc = subprocess.run(
        ["git", "-C", str(WORKSPACE_ROOT), "status", "--porcelain"],
        capture_output=True,
        text=True,
        check=False,
    )
    dirty = bool(proc.stdout.strip())
    if dirty and (not allow_dirty):
        raise RuntimeError(
            "Clean-tree integrity rule (§6.2): commit changes before running registry "
            "falsification, or pass --allow-dirty for exploratory DEV runs."
        )
    return dirty


def _build_arm_target(arm_name: str, policy_dir: Path) -> ArmTarget:
    p_str = str(policy_dir)
    if arm_name == "A3_strong_classical":
        return ArmTarget(arm_id="A3_strong_classical", label="A3_strong_classical")
    if arm_name == "A8_aftc":
        return ArmTarget(arm_id="A8_aftc", label="A8_aftc")
    if arm_name == "A7Z_zero_residual":
        return ArmTarget(
            arm_id="A7Z_zero_residual",
            label="A7Z_zero_residual",
            eps_g_nm=V3_DEFAULT_EPS_G_NM,
        )
    if arm_name == "A7R_random_residual":
        return ArmTarget(
            arm_id="A7R_random_residual",
            label="A7R_random_residual",
            eps_g_nm=V3_DEFAULT_EPS_G_NM,
            random_seed=77,
        )
    if arm_name == "A4_unstructured_rl":
        return ArmTarget(
            arm_id="A4_unstructured_rl",
            label="A4_unstructured_rl",
            policy_path=p_str,
            eps_g_nm=V3_DEFAULT_EPS_G_NM,
        )
    if arm_name == "A4_unstructured_rl_eps0.06":
        return ArmTarget(
            arm_id="A4_unstructured_rl_eps0.06",
            label="A4_unstructured_rl_eps0.06",
            policy_path=p_str,
            eps_g_nm=0.06,
        )
    if arm_name == "A9_rl_rta":
        return ArmTarget(
            arm_id="A9_rl_rta",
            label="A9_rl_rta",
            policy_path=p_str,
            eps_g_nm=V3_DEFAULT_EPS_G_NM,
        )
    if arm_name == "A10_ccr_v3":
        return ArmTarget(
            arm_id="A10_ccr_v3",
            label="A10_ccr_v3",
            policy_path=p_str,
            eps_g_nm=V3_DEFAULT_EPS_G_NM,
        )
    if arm_name == "A10-eps0.025":
        return ArmTarget(
            arm_id="A10-eps0.025",
            label="A10-eps0.025",
            policy_path=p_str,
            eps_g_nm=0.025,
        )
    if arm_name == "v2_A7_ccr_v2_eso_eps0.06":
        return ArmTarget(
            arm_id="A10_ccr_v3",
            label="v2_A7_ccr_v2_eso_eps0.06",
            policy_path=p_str,
            eps_g_nm=0.06,
            legacy_v2_supervisor=True,
        )
    return ArmTarget(
        arm_id=arm_name,
        label=arm_name,
        policy_path=p_str,
        eps_g_nm=V3_DEFAULT_EPS_G_NM,
    )


def _searcher_summary_row(arm_label: str, region: str, res: Any) -> dict[str, Any]:
    cov = res.coverage_estimate
    rare = res.rare_event_estimate
    return {
        "controller_arm": arm_label,
        "region": region,
        "searcher_name": res.searcher_name,
        "n_total_evals": res.n_total_evals,
        "n_ctrl_evals": res.n_ctrl_evals,
        "n_boundary_evals": res.n_boundary_evals,
        "n_infeasible_evals": res.n_infeasible_evals,
        "loc_found": res.n_ctrl_failures,
        "loc_per_1000_ctrl": res.failures_per_1000_ctrl,
        "degraded_2deg_found": res.n_ctrl_degraded,
        "degraded_per_1000_ctrl": res.degraded_per_1000_ctrl,
        "max_severity_found": res.max_severity_ctrl,
        "coverage_safe_frac": cov.recovered_coverage_frac if cov is not None else float("nan"),
        "coverage_ci_low": cov.ci_low if cov is not None else float("nan"),
        "coverage_ci_high": cov.ci_high if cov is not None else float("nan"),
        "rare_event_p_fail_uncond": rare.p_fail_uncond if rare is not None else float("nan"),
        "rare_event_p_fail_cond": rare.p_fail_cond_ctrl if rare is not None else float("nan"),
        "rare_event_ci_low_cond": rare.ci_low_cond if rare is not None else float("nan"),
        "rare_event_ci_high_cond": rare.ci_high_cond if rare is not None else float("nan"),
        "rare_event_ub95_cond": rare.ub95_cond if rare is not None else float("nan"),
        "rare_event_reached": bool(rare.reached_failure_threshold) if rare is not None else False,
        "rare_event_levels": int(rare.levels_run) if rare is not None else 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run CCR v3 falsification engine (V3-P7 / P11).")
    parser.add_argument("--mode", choices=("dev", "final"), default="dev")
    parser.add_argument(
        "--region",
        choices=("train", "val", "test_ID", "test_OOD", "stress", "test_reserve"),
        default="val",
    )
    parser.add_argument("--cross-check-train", action="store_true")
    parser.add_argument("--arms", nargs="+", default=None)
    parser.add_argument("--policy-dir", type=Path, default=DEFAULT_POLICY_DIR)
    parser.add_argument("--sobol-n", type=int, default=128)
    parser.add_argument("--probe-n", type=int, default=64)
    parser.add_argument("--train-sobol-n", type=int, default=64)
    parser.add_argument("--cma-budget", type=int, default=144)
    parser.add_argument("--cma-pop", type=int, default=12)
    parser.add_argument("--subset-n", type=int, default=60)
    parser.add_argument("--subset-levels", type=int, default=3)
    parser.add_argument("--subset-p0", type=float, default=0.2)
    parser.add_argument("--duration-s", type=float, default=160.0)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPO_ROOT / "experiments" / "E035_p7_dev_falsification",
    )
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args(argv)

    t_wall0 = time.perf_counter()
    git_dirty = _check_clean_git_tree(allow_dirty=bool(args.allow_dirty))

    region: RegionName = args.region
    mode: Literal["dev", "final"] = args.mode
    validate_falsification_access(
        mode=mode,
        region=region,
        repo_root=WORKSPACE_ROOT,
        n_samples=args.sobol_n + args.probe_n + args.cma_budget,
        seed=SEED_RANGES[region][0],
    )

    out_dir = Path(args.output_dir)
    if not out_dir.is_absolute():
        out_dir = REPO_ROOT / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics_dir = out_dir / "metrics"
    analysis_dir = out_dir / "analysis"
    ckpt_dir = out_dir / "checkpoints"
    metrics_dir.mkdir(parents=True, exist_ok=True)
    analysis_dir.mkdir(parents=True, exist_ok=True)
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    protocol_path = REPO_ROOT / "RESEARCH_PROTOCOL_V3.md"
    sc_sha = hashlib.sha256(SPACECRAFT_YAML.read_bytes()).hexdigest()
    protocol_sha = hashlib.sha256(protocol_path.read_bytes()).hexdigest()
    config_hashes = {
        "spacecraft_config.yaml": sc_sha,
        "RESEARCH_PROTOCOL_V3.md": protocol_sha,
    }
    meta_run = capture_run_metadata(config_hash=sc_sha, cwd=WORKSPACE_ROOT)
    cache = FalsificationCache(out_dir / "cache" / "episode_cache.jsonl")

    selected_arms = (
        list(args.arms)
        if args.arms is not None
        else list(FINAL_TEST_FALSIFICATION_ARMS if mode == "final" else DEFAULT_ARMS)
    )
    targets = [_build_arm_target(a, args.policy_dir) for a in selected_arms]
    all_records: list[dict[str, Any]] = []
    searcher_rows: list[dict[str, Any]] = []
    worst_cases_all: list[dict[str, Any]] = []

    seed_lo, seed_hi = SEED_RANGES[region]
    sobol_seed = seed_lo
    probe_seed = min(seed_hi - args.probe_n, seed_lo + 1000)
    cma_seed = min(seed_hi - 500, seed_lo + 2000)
    subset_seed = min(seed_hi - 500, seed_lo + 3000)

    def _run_with_pool(pool: concurrent.futures.ProcessPoolExecutor | None) -> None:
        for target in targets:
            print(f"[Falsification] Running arm={target.label} (eps_g={target.eps_g_nm}) ...")
            arm_records: list[dict[str, Any]] = []

            # 1. Main region Sobol QMC (mixed stratum, simulates ctrl + boundary + infeasible)
            if args.sobol_n > 0:
                cfg_sobol = FalsificationRunConfig(
                    region=region,
                    stratum="mixed",
                    mode=mode,
                    duration_s=args.duration_s,
                    v3_window_mode=True,
                    max_workers=args.workers,
                )
                ev_sobol = ADCSFalsificationEvaluator(
                    sc_config_path=SPACECRAFT_YAML,
                    sc_config_sha256=sc_sha,
                    target=target,
                    run_config=cfg_sobol,
                    cache=cache,
                    executor=pool,
                )
                res_sobol = SobolRandomSearcher(
                    dim=UNIT_DIM,
                    n_samples=args.sobol_n,
                    seed=sobol_seed,
                    seed_range=(seed_lo, seed_hi),
                    method="sobol",
                    batch_size=32,
                    simulate_non_controllable=True,
                    checkpoint_path=ckpt_dir / f"{target.label}_{region}_sobol.json",
                    searcher_name="sobol",
                ).run(ev_sobol)
                searcher_rows.append(_searcher_summary_row(target.label, region, res_sobol))
                for r in res_sobol.records:
                    rec = {**r.payload, "cohort": "sobol"}
                    arm_records.append(rec)
                    all_records.append(rec)

            # 2. Boundary & Infeasible probe cohort (hard_infeas_probe stratum)
            if args.probe_n > 0:
                cfg_probe = FalsificationRunConfig(
                    region=region,
                    stratum="hard_infeas_probe",
                    mode=mode,
                    duration_s=args.duration_s,
                    v3_window_mode=True,
                    max_workers=args.workers,
                )
                ev_probe = ADCSFalsificationEvaluator(
                    sc_config_path=SPACECRAFT_YAML,
                    sc_config_sha256=sc_sha,
                    target=target,
                    run_config=cfg_probe,
                    cache=cache,
                    executor=pool,
                )
                res_probe = SobolRandomSearcher(
                    dim=UNIT_DIM,
                    n_samples=args.probe_n,
                    seed=probe_seed,
                    seed_range=(seed_lo, seed_hi),
                    method="sobol",
                    batch_size=32,
                    simulate_non_controllable=True,
                    checkpoint_path=ckpt_dir / f"{target.label}_{region}_probe.json",
                    searcher_name="hard_infeas_probe",
                ).run(ev_probe)
                for r in res_probe.records:
                    rec = {**r.payload, "cohort": "hard_infeas_probe"}
                    arm_records.append(rec)
                    all_records.append(rec)

            # 3. Adaptive CMA-ES failure severity maximizer (controllable-targeted)
            if args.cma_budget > 0:
                cfg_cma = FalsificationRunConfig(
                    region=region,
                    stratum="mixed",
                    mode=mode,
                    duration_s=args.duration_s,
                    v3_window_mode=True,
                    max_workers=args.workers,
                )
                ev_cma = ADCSFalsificationEvaluator(
                    sc_config_path=SPACECRAFT_YAML,
                    sc_config_sha256=sc_sha,
                    target=target,
                    run_config=cfg_cma,
                    cache=cache,
                    executor=pool,
                )
                res_cma = CMAESSearcher(
                    dim=UNIT_DIM,
                    budget=args.cma_budget,
                    seed=cma_seed,
                    seed_range=(seed_lo, seed_hi),
                    pop_size=args.cma_pop,
                    sigma0=0.25,
                    simulate_non_controllable=False,
                    checkpoint_path=ckpt_dir / f"{target.label}_{region}_cma_es.json",
                    searcher_name="cma_es",
                ).run(ev_cma)
                searcher_rows.append(_searcher_summary_row(target.label, region, res_cma))
                for r in res_cma.records:
                    if bool(r.payload.get("episode_simulated", False)):
                        rec = {**r.payload, "cohort": "cma_es"}
                        arm_records.append(rec)
                        all_records.append(rec)

            # 4. Subset Simulation rare-event P(LoC | controllable) estimator
            if args.subset_n > 0:
                cfg_sub = FalsificationRunConfig(
                    region=region,
                    stratum="mixed",
                    mode=mode,
                    duration_s=args.duration_s,
                    v3_window_mode=True,
                    max_workers=args.workers,
                )
                ev_sub = ADCSFalsificationEvaluator(
                    sc_config_path=SPACECRAFT_YAML,
                    sc_config_sha256=sc_sha,
                    target=target,
                    run_config=cfg_sub,
                    cache=cache,
                    executor=pool,
                )
                res_sub = SubsetSimulationSearcher(
                    dim=UNIT_DIM,
                    n_per_level=args.subset_n,
                    p0=args.subset_p0,
                    max_levels=args.subset_levels,
                    failure_threshold=1.0,
                    proposal_halfwidth=0.25,
                    seed_jump_prob=0.25,
                    seed=subset_seed,
                    seed_range=(seed_lo, seed_hi),
                    simulate_non_controllable=False,
                    checkpoint_path=ckpt_dir / f"{target.label}_{region}_subset.json",
                    searcher_name="subset_sim",
                ).run(ev_sub)
                searcher_rows.append(_searcher_summary_row(target.label, region, res_sub))
                for r in res_sub.records:
                    if bool(r.payload.get("episode_simulated", False)):
                        rec = {**r.payload, "cohort": "subset_sim"}
                        arm_records.append(rec)
                        all_records.append(rec)

            # 5. Optional dev cross-check on `train` region (strictly dev-only!)
            if args.cross_check_train and mode == "dev" and args.train_sobol_n > 0:
                tr_lo, tr_hi = SEED_RANGES["train"]
                cfg_tr = FalsificationRunConfig(
                    region="train",
                    stratum="mixed",
                    mode="dev",
                    duration_s=args.duration_s,
                    v3_window_mode=True,
                    max_workers=args.workers,
                )
                ev_tr = ADCSFalsificationEvaluator(
                    sc_config_path=SPACECRAFT_YAML,
                    sc_config_sha256=sc_sha,
                    target=target,
                    run_config=cfg_tr,
                    cache=cache,
                    executor=pool,
                )
                res_tr = SobolRandomSearcher(
                    dim=UNIT_DIM,
                    n_samples=args.train_sobol_n,
                    seed=tr_lo,
                    seed_range=(tr_lo, tr_hi),
                    method="sobol",
                    batch_size=32,
                    simulate_non_controllable=True,
                    checkpoint_path=ckpt_dir / f"{target.label}_train_sobol.json",
                    searcher_name="train_sobol",
                ).run(ev_tr)
                for r in res_tr.records:
                    rec = {**r.payload, "cohort": "sobol"}
                    arm_records.append(rec)
                    all_records.append(rec)

            # 6. Deep replay & 9-category taxonomy on worst controllable cases
            worst_arm = annotate_worst_cases(
                arm_target=target,
                records=arm_records,
                sc_config_path=SPACECRAFT_YAML,
                sc_config_sha256=sc_sha,
                cache=cache,
                duration_s=args.duration_s,
                v3_window_mode=True,
                max_loc_replay=20,
                top_k_overall=8,
            )
            worst_cases_all.extend(worst_arm)

    if args.workers > 1:
        with concurrent.futures.ProcessPoolExecutor(
            max_workers=args.workers,
            initializer=_worker_init,
            initargs=(str(SPACECRAFT_YAML),),
        ) as pool:
            _run_with_pool(pool)
    else:
        _worker_init(str(SPACECRAFT_YAML))
        _run_with_pool(None)

    episodes_df = pd.DataFrame(all_records)
    worst_df = pd.DataFrame(worst_cases_all)
    tables = build_falsification_tables(episodes_df, searcher_rows, worst_df)

    episodes_df.to_csv(metrics_dir / "raw_episodes.csv", index=False)
    worst_df.to_csv(analysis_dir / "worst_cases.csv", index=False)
    (analysis_dir / "worst_cases.json").write_text(
        json.dumps(worst_cases_all, indent=2, default=str), encoding="utf-8"
    )
    for name, tdf in tables.items():
        tdf.to_csv(analysis_dir / f"{name}.csv", index=False)

    plot_failure_maps(episodes_df, out_dir / "failure_maps_2d.png")
    plot_searcher_and_coverage(
        tables["searcher_efficiency"],
        tables["arm_controllable_summary"],
        out_dir / "searcher_efficiency_and_coverage.png",
    )

    wall_s = time.perf_counter() - t_wall0
    manifest = {
        "experiment_id": "E-35" if mode == "dev" else "E-confirmatory-falsification",
        "mode": mode,
        "region": region,
        "cross_check_train": bool(args.cross_check_train and mode == "dev"),
        "git_commit": meta_run.git_commit,
        "git_dirty": bool(git_dirty),
        "timestamp_utc": meta_run.timestamp_utc,
        "wall_time_s": round(wall_s, 3),
        "workers": int(args.workers),
        "total_simulated_rows": int(len(episodes_df)),
        "cache_hits": int(cache.hits),
        "cache_misses": int(cache.misses),
        "cache_unique_keys": int(cache.size),
        "config_hashes": config_hashes,
        "run_metadata": meta_run.to_dict(),
        "seed_allocations": {
            "primary_region": region,
            "sobol_seed": sobol_seed,
            "probe_seed": probe_seed,
            "cma_seed": cma_seed,
            "subset_seed": subset_seed,
            "train_sobol_seed": SEED_RANGES["train"][0]
            if (args.cross_check_train and mode == "dev")
            else None,
            "locked_regions_accessed": False if mode == "dev" else True,
            "quarantined_100_109_touched": False,
        },
        "arms": [
            {
                "label": t.label,
                "arm_id": t.arm_id,
                "eps_g_nm": t.eps_g_nm,
                "legacy_v2_supervisor": t.legacy_v2_supervisor,
                "policy_sha256": t.policy_sha256(),
                "config_hash": t.config_hash(
                    sc_config_sha256=sc_sha,
                    duration_s=args.duration_s,
                    v3_window_mode=True,
                ),
            }
            for t in targets
        ],
        "budgets": {
            "sobol_n": int(args.sobol_n),
            "probe_n": int(args.probe_n),
            "train_sobol_n": int(args.train_sobol_n) if args.cross_check_train else 0,
            "cma_budget": int(args.cma_budget),
            "cma_pop": int(args.cma_pop),
            "subset_n": int(args.subset_n),
            "subset_levels": int(args.subset_levels),
            "subset_p0": float(args.subset_p0),
        },
        "status": "VALID (DEV)" if (mode == "dev" and not git_dirty) else "DEV",
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(
        f"[Falsification] Complete in {wall_s:.2f}s | rows={len(episodes_df)} | "
        f"cache hits/misses={cache.hits}/{cache.misses} | out={out_dir}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
