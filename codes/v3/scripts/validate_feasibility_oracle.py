"""V3-P3 (E-31) Validation Campaign for Trajectory-Independent Physical Feasibility Oracle.

Runs strictly on dev scenarios & fresh dev seeds (never 100..109; never test_reserve/locked splits):
1. All 15 default catalog scenarios x 10 dev seeds (210..219) = 150 samples (analytic + LP).
2. 120 stratified synthetic fault samples (dev seeds 300..419) spanning effectiveness, stuck
   torque, bias/friction, wheel lock, and momentum+disturbance (analytic + LP).
3. Paired closed-loop A3 & A7Z_eso runs on S0..S8 test anchors x dev seeds (210..214) = 90 episodes
   comparing the P3 trajectory-independent oracle against the legacy v2 trajectory heuristic.
4. Boundary-band sensitivity sweep delta_b in {0.02, 0.04, 0.05, 0.08, 0.10}.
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

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from adcs.control.allocation import AllocationConfig  # noqa: E402
from adcs.control.classical import StrongClassicalController  # noqa: E402
from adcs.control.residual_rl import (  # noqa: E402
    CCRController,
    CCRControllerConfig,
    ZeroResidualPolicy,
)
from adcs.control.safety import GateConfig  # noqa: E402
from adcs.evaluation import EpisodeRunner, PhysicalFeasibilityOracle  # noqa: E402
from adcs.evaluation.feasibility import FeasibilityOracleConfig, _label_from_margin  # noqa: E402
from adcs.faults import FaultEvent, ScenarioSpec, build_default_scenario_catalog  # noqa: E402
from adcs.utils import capture_run_metadata, load_spacecraft_config  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"
FORBIDDEN_SEEDS = frozenset(range(100, 110)) | frozenset(range(10_000, 50_000))


def _build_stratified_dev_scenarios() -> list[tuple[ScenarioSpec, int, str]]:
    """Build 120 stratified synthetic fault samples across dev seeds 300..419."""
    rng = np.random.default_rng(2026112403)
    samples: list[tuple[ScenarioSpec, int, str]] = []
    seed_cursor = 300

    # 1. RW effectiveness sweep (25)
    for eff in np.linspace(0.0, 1.0, 25):
        idx = int(rng.integers(0, 3))
        onset = float(rng.uniform(10.0, 55.0))
        sc = ScenarioSpec(
            scenario_id=f"strat_eff_{seed_cursor}",
            category="S1",
            split="dev",
            description=f"Stratified eff={eff:.4f} on rw{idx}",
            duration_s=160.0,
            initial_attitude_err_deg=float(rng.uniform(15.0, 40.0)),
            events=(
                FaultEvent(
                    "rw_effectiveness_loss",
                    start_s=onset,
                    target_index=idx,
                    severity=float(eff),
                ),
            ),
        )
        samples.append((sc, seed_cursor, "eff_loss"))
        seed_cursor += 1

    # 2. RW stuck torque sweep (20)
    for stq in np.linspace(0.0, 0.05, 20):
        idx = int(rng.integers(0, 3))
        sign = 1.0 if rng.random() >= 0.5 else -1.0
        onset = float(rng.uniform(12.0, 50.0))
        sc = ScenarioSpec(
            scenario_id=f"strat_stuck_{seed_cursor}",
            category="S2",
            split="dev",
            description=f"Stratified stuck={sign * stq:+.4f} Nm on rw{idx}",
            duration_s=160.0,
            events=(
                FaultEvent(
                    "rw_stuck_torque",
                    start_s=onset,
                    target_index=idx,
                    severity=float(sign * stq),
                ),
            ),
        )
        samples.append((sc, seed_cursor, "stuck_torque"))
        seed_cursor += 1

    # 3. RW lock persistent & windowed (15)
    for k in range(15):
        idx = int(rng.integers(0, 3))
        onset = float(rng.uniform(15.0, 45.0))
        end_s = float(onset + rng.uniform(5.0, 12.0)) if k < 5 else None
        sc = ScenarioSpec(
            scenario_id=f"strat_lock_{seed_cursor}",
            category="S2",
            split="dev",
            description=f"Stratified rw_lock on rw{idx}, end_s={end_s}",
            duration_s=160.0,
            events=(
                FaultEvent(
                    "rw_lock", start_s=onset, end_s=end_s, target_index=idx, severity=0.0
                ),
            ),
        )
        samples.append((sc, seed_cursor, "lock"))
        seed_cursor += 1

    # 4. Bias + partial effectiveness + Coulomb friction combos (30)
    for _ in range(30):
        idx = int(rng.integers(0, 3))
        eff = float(rng.uniform(0.08, 0.90))
        bias = float(rng.uniform(-0.06, 0.06))
        coulomb = float(rng.uniform(0.0, 0.025))
        onset = float(rng.uniform(15.0, 50.0))
        sc = ScenarioSpec(
            scenario_id=f"strat_bias_eff_{seed_cursor}",
            category="S4",
            split="dev",
            description=f"Stratified eff={eff:.3f} bias={bias:+.4f} coulomb={coulomb:.4f}",
            duration_s=160.0,
            events=(
                FaultEvent("rw_effectiveness_loss", start_s=onset, target_index=idx, severity=eff),
                FaultEvent("rw_torque_bias", start_s=onset, target_index=idx, severity=bias),
                FaultEvent("rw_friction", start_s=onset, target_index=idx, severity=coulomb),
            ),
        )
        samples.append((sc, seed_cursor, "bias_eff_combo"))
        seed_cursor += 1

    # 5. Initial momentum + persistent disturbance combos (30)
    for k in range(30):
        ax = int(rng.integers(0, 3))
        h_mag = float(rng.uniform(2.5, 5.9))
        d_mag = float(rng.uniform(0.002, 0.025))
        d_sign = 1.0 if k % 3 != 0 else -1.0  # include both same-sign & unloading disturbances
        h_vec = [0.0, 0.0, 0.0]
        d_vec = [0.0, 0.0, 0.0]
        h_vec[ax] = h_mag
        d_vec[ax] = d_sign * d_mag
        onset = float(rng.uniform(10.0, 40.0))
        sc = ScenarioSpec(
            scenario_id=f"strat_mom_{seed_cursor}",
            category="S3",
            split="dev",
            description=f"Stratified h0={h_mag:.2f}, d={d_sign * d_mag:+.4f} Nm",
            duration_s=160.0,
            initial_wheel_momentum_nms=(h_vec[0], h_vec[1], h_vec[2]),
            events=(
                FaultEvent(
                    "disturbance_torque",
                    start_s=onset,
                    severity=float(d_mag),
                    extra={"torque_nm": d_vec},
                ),
            ),
        )
        samples.append((sc, seed_cursor, "momentum_dist"))
        seed_cursor += 1

    return samples


def _run_closed_loop_job(job: tuple[str, str, int, str]) -> dict[str, Any]:
    arm_name, scenario_id, seed, sc_yaml_str = job
    sc_cfg = load_spacecraft_config(sc_yaml_str)
    cat = build_default_scenario_catalog()
    scenario = cat[scenario_id]
    cap_alloc = AllocationConfig(
        capability_aware=True,
        compensate_bias=True,
        mtq_assist_enabled=True,
        mtq_unload_gain=0.004,
    )
    if arm_name == "A3_strong_classical":
        ctrl: Any = StrongClassicalController(sc_cfg)
    elif arm_name == "A7Z_eso":
        ctrl = CCRController(
            sc_cfg,
            ZeroResidualPolicy(),
            CCRControllerConfig(
                name="A7Z_eso",
                use_eso_backbone=True,
                allocation=cap_alloc,
                gate=GateConfig(),
            ),
        )
    else:
        raise ValueError(f"Unknown arm: {arm_name}")

    runner = EpisodeRunner(sc_cfg)
    # Run with v3_window_mode=False for v2 comparison AND fetch standalone oracle label
    log_v2 = runner.run_episode(
        ctrl, scenario, seed=seed, log_level="summary", v3_window_mode=False
    )
    m = log_v2.metrics
    return {
        "arm": arm_name,
        "scenario_id": scenario_id,
        "category": scenario.category,
        "seed": seed,
        "v2_physically_infeasible": bool(m.physically_infeasible),
        "v3_oracle_label": m.oracle_label,
        "v3_oracle_margin": m.oracle_margin,
        "v3_infeas_flag": bool(m.oracle_label == "infeasible"),
        "loss_of_control": bool(m.loss_of_control),
        "rms_attitude_err_deg": m.rms_attitude_err_deg,
        "infeasibility_detected": bool(m.infeasibility_detected),
        "infeas_detection_latency_s": m.infeas_detection_latency_s,
    }


def _confusion_summary(df: pd.DataFrame) -> pd.DataFrame:
    sub_all = df[df["oracle_label"].isin(["controllable", "boundary", "infeasible"])].copy()
    sub_non_b = sub_all[sub_all["oracle_label"] != "boundary"].copy()

    def _stats(frame: pd.DataFrame, scope: str) -> dict[str, Any]:
        # Treat boundary as non-controllable when included in all-samples check
        oracle_feas = frame["oracle_label"] == "controllable"
        lp_feas = frame["lp_combined_feasible"].astype(bool)
        tp = int((oracle_feas & lp_feas).sum())
        tn = int(((~oracle_feas) & (~lp_feas)).sum())
        fp = int((oracle_feas & (~lp_feas)).sum())  # oracle says controllable, LP fails
        fn = int(((~oracle_feas) & lp_feas).sum())  # oracle says infeasible/boundary, LP succeeds
        n = len(frame)
        return {
            "scope": scope,
            "n": n,
            "oracle_controllable_and_lp_feasible": tp,
            "oracle_not_controllable_and_lp_infeasible": tn,
            "oracle_controllable_lp_infeasible": fp,
            "oracle_not_controllable_lp_feasible": fn,
            "agreement_pct": 100.0 * (tp + tn) / max(1, n),
        }

    return pd.DataFrame(
        [
            _stats(sub_non_b, "non_boundary_only"),
            _stats(sub_all, "all_samples_boundary_treated_as_non_controllable"),
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate V3-P3 physical feasibility oracle (E-31)"
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=REPO_ROOT / "experiments" / "E031_p3_feasibility_validation",
    )
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args()

    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    # Capture repo clean status BEFORE creating output directory!
    run_meta = capture_run_metadata(sc_cfg.raw_hash, cwd=REPO_ROOT)
    if run_meta.git_dirty and not args.allow_dirty:
        raise RuntimeError(
            "Clean working tree required before E-31 validation run "
            "(pass --allow-dirty for dev override)."
        )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()

    oracle = PhysicalFeasibilityOracle(sc_cfg, FeasibilityOracleConfig())
    catalog = build_default_scenario_catalog()
    cat_seeds = list(range(210, 220))
    for s in cat_seeds:
        if s in FORBIDDEN_SEEDS:
            raise ValueError(f"Seed {s} is in forbidden range.")

    # 1. Catalog validation (15 scenarios x 10 dev seeds = 150)
    cat_rows: list[dict[str, Any]] = []
    for scenario_id, scenario in catalog.items():
        for seed in cat_seeds:
            rep = oracle.evaluate(scenario, seed=seed, run_trajectory_opt=True)
            assert rep.traj_opt is not None
            cat_rows.append(
                {
                    "suite": "catalog",
                    "stratum": scenario.category,
                    "scenario_id": scenario_id,
                    "seed": seed,
                    "oracle_label": rep.label,
                    "oracle_margin": rep.margin,
                    "oracle_torque_margin": rep.torque_margin,
                    "oracle_momentum_margin": rep.momentum_margin,
                    "time_avg_rw_rank": rep.time_avg_rw_rank,
                    "min_rw_rank": rep.min_rw_rank,
                    "oracle_infeas_onset_s": rep.oracle_infeas_onset_s,
                    "lp_success": rep.traj_opt.lp_success,
                    "lp_initial_feasible": rep.traj_opt.feasible_initial_recovery,
                    "lp_post_fault_feasible": rep.traj_opt.feasible_post_fault_hold,
                    "lp_combined_feasible": rep.traj_opt.combined_feasible,
                    "lp_slack_initial": rep.traj_opt.min_slack_initial,
                    "lp_slack_post_fault": rep.traj_opt.min_slack_post_fault,
                    "lp_solve_ms": rep.traj_opt.solve_time_ms,
                }
            )
    df_cat = pd.DataFrame(cat_rows)
    df_cat.to_csv(args.out_dir / "catalog_validation.csv", index=False)

    # 2. Stratified synthetic fault validation (120 samples, dev seeds 300..419)
    strat_rows: list[dict[str, Any]] = []
    for scenario, seed, family in _build_stratified_dev_scenarios():
        if seed in FORBIDDEN_SEEDS:
            raise ValueError(f"Forbidden seed {seed}")
        rep = oracle.evaluate(scenario, seed=seed, run_trajectory_opt=True)
        assert rep.traj_opt is not None
        strat_rows.append(
            {
                "suite": "stratified",
                "stratum": family,
                "scenario_id": scenario.scenario_id,
                "seed": seed,
                "oracle_label": rep.label,
                "oracle_margin": rep.margin,
                "oracle_torque_margin": rep.torque_margin,
                "oracle_momentum_margin": rep.momentum_margin,
                "time_avg_rw_rank": rep.time_avg_rw_rank,
                "min_rw_rank": rep.min_rw_rank,
                "oracle_infeas_onset_s": rep.oracle_infeas_onset_s,
                "lp_success": rep.traj_opt.lp_success,
                "lp_initial_feasible": rep.traj_opt.feasible_initial_recovery,
                "lp_post_fault_feasible": rep.traj_opt.feasible_post_fault_hold,
                "lp_combined_feasible": rep.traj_opt.combined_feasible,
                "lp_slack_initial": rep.traj_opt.min_slack_initial,
                "lp_slack_post_fault": rep.traj_opt.min_slack_post_fault,
                "lp_solve_ms": rep.traj_opt.solve_time_ms,
            }
        )
    df_strat = pd.DataFrame(strat_rows)
    df_strat.to_csv(args.out_dir / "stratified_sweep_validation.csv", index=False)

    df_all = pd.concat([df_cat, df_strat], ignore_index=True)
    df_conf = _confusion_summary(df_all)
    df_conf.to_csv(args.out_dir / "confusion_analytic_vs_lp.csv", index=False)

    # 3. Threshold sensitivity sweep over delta_b
    sens_rows: list[dict[str, Any]] = []
    for db in (0.02, 0.04, 0.05, 0.08, 0.10):
        labels_db = df_all["oracle_margin"].apply(
            lambda m, _db=db: _label_from_margin(float(m), _db)
        )
        n_ctrl = int((labels_db == "controllable").sum())
        n_bnd = int((labels_db == "boundary").sum())
        n_inf = int((labels_db == "infeasible").sum())
        non_b_mask = labels_db != "boundary"
        sub_m = df_all[non_b_mask]
        sub_l = labels_db[non_b_mask]
        agree = ((sub_l == "controllable") == sub_m["lp_combined_feasible"].astype(bool)).mean()
        sens_rows.append(
            {
                "boundary_band": db,
                "n_total": len(df_all),
                "n_controllable": n_ctrl,
                "n_boundary": n_bnd,
                "n_infeasible": n_inf,
                "boundary_pct": 100.0 * n_bnd / len(df_all),
                "non_boundary_lp_agreement_pct": 100.0 * float(agree),
            }
        )
    df_sens = pd.DataFrame(sens_rows)
    df_sens.to_csv(args.out_dir / "threshold_sensitivity.csv", index=False)

    # 4. Closed-loop comparison vs legacy v2 heuristic (9 test anchors x 5 dev seeds x 2 arms = 90)
    test_anchors = [sid for sid, spec in catalog.items() if spec.split == "test"]
    cl_seeds = list(range(210, 215))
    jobs = [
        (arm, sid, seed, str(SPACECRAFT_YAML))
        for arm in ("A3_strong_classical", "A7Z_eso")
        for sid in test_anchors
        for seed in cl_seeds
    ]
    cl_rows: list[dict[str, Any]] = []
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as pool:
        for res in pool.map(_run_closed_loop_job, jobs):
            cl_rows.append(res)
    df_cl = pd.DataFrame(cl_rows)
    df_cl.to_csv(args.out_dir / "confusion_v3_oracle_vs_v2_heuristic.csv", index=False)

    total_s = time.perf_counter() - t_all
    manifest = {
        "experiment_id": "E031_p3_feasibility_validation",
        "registry_id": "E-31",
        "run_classification": "DEV",
        "oracle_config": {
            "dt_oracle_s": oracle.cfg.dt_oracle_s,
            "boundary_band": oracle.cfg.boundary_band,
            "torque_norm_floor_nm": oracle.cfg.torque_norm_floor_nm,
            "slew_demand_factor": oracle.cfg.slew_demand_factor,
            "rw_rank_sv_thresh": oracle.cfg.rw_rank_sv_thresh,
            "infeas_persist_s": oracle.cfg.infeas_persist_s,
            "lp_dt_s": oracle.cfg.lp_dt_s,
            "lp_slack_tol": oracle.cfg.lp_slack_tol,
        },
        "counts": {
            "catalog_samples": len(df_cat),
            "stratified_samples": len(df_strat),
            "total_oracle_lp_samples": len(df_all),
            "closed_loop_episodes": len(df_cl),
        },
        "analytic_vs_lp_confusion": df_conf.to_dict(orient="records"),
        "threshold_sensitivity": df_sens.to_dict(orient="records"),
        "v3_vs_v2_agreement_pct": float(
            100.0 * (df_cl["v3_infeas_flag"] == df_cl["v2_physically_infeasible"]).mean()
        ),
        "total_wall_time_s": total_s,
        "run_metadata": run_meta.to_dict(),
    }
    (args.out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    print(f"E-31 complete in {total_s:.2f}s. git_dirty={run_meta.git_dirty}")
    print(df_conf.to_string(index=False))
    print(df_sens.to_string(index=False))


if __name__ == "__main__":
    main()
