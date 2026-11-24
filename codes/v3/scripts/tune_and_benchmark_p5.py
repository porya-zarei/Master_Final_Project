"""V3-P5 (E-33): A8_aftc val tuning (<= 12 configs), v3 M3 audit, and dev benchmark runner.

Strictly uses only val FaultSpace seeds (5000..9999) and S0..S8 dev seeds (200..209).
Never accesses test_ID / test_OOD / stress / test_reserve or quarantined 100..109 seeds.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import sys
import time
from dataclasses import asdict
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
from scipy import stats  # noqa: E402

from adcs.control import build_v3_arm  # noqa: E402
from adcs.control.classical import AFTCConfig  # noqa: E402
from adcs.control.residual_rl import TorchMLPResidualPolicy  # noqa: E402
from adcs.evaluation import EpisodeRunner, PhysicalFeasibilityOracle  # noqa: E402
from adcs.evaluation.metrics import METRIC_SCHEMA_VERSION  # noqa: E402
from adcs.faults import FaultSpace, ScenarioSpec, build_default_scenario_catalog  # noqa: E402
from adcs.utils import (  # noqa: E402
    capture_run_metadata,
    load_spacecraft_config,
    sha256_canonical,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"
DEFAULT_SMOKE_POLICY_DIR = (
    REPO_ROOT
    / "experiments"
    / "E030_p1_diagnostic"
    / "checkpoints"
    / "A7_ccr_v2_eso"
    / "seed_42"
)
CONTROLLABLE_STRATA = (
    "nominal",
    "bias_stiction",
    "partial_eff",
    "combined",
    "mismatch",
)
S0_S8_DEV_IDS = (
    "S0_nominal_test",
    "S1_rw2_severe25_test",
    "S2_rw0_lock_val",
    "S2_rw1_stuck_torque_test",
    "S3_momentum_sat_test",
    "S4_rw_bias_stiction_test",
    "S5_mtq_degraded_test",
    "S6_sensor_fault_test",
    "S7_inertia_mismatch_test",
    "S8_combined_rw_sensor_test",
)
DELTA_FLOOR_DEG = 0.05
RMST_HORIZON_S = 80.0


def _make_aftc_tuning_candidates() -> list[tuple[str, AFTCConfig]]:
    """Exactly 12 pre-declared AFTC configurations per RESEARCH_PROTOCOL_V3.md §5.4."""
    return [
        (
            "c01_default",
            AFTCConfig(lambda_smc=0.18, gamma_d=1.6, gamma_kappa=0.25, boundary_layer_rad_s=0.008),
        ),
        (
            "c02_tight_bl",
            AFTCConfig(lambda_smc=0.18, gamma_d=1.6, gamma_kappa=0.25, boundary_layer_rad_s=0.005),
        ),
        (
            "c03_wide_bl",
            AFTCConfig(lambda_smc=0.18, gamma_d=1.6, gamma_kappa=0.25, boundary_layer_rad_s=0.015),
        ),
        (
            "c04_slow_adapt",
            AFTCConfig(lambda_smc=0.18, gamma_d=0.8, gamma_kappa=0.15, boundary_layer_rad_s=0.008),
        ),
        (
            "c05_fast_adapt",
            AFTCConfig(lambda_smc=0.18, gamma_d=2.5, gamma_kappa=0.30, boundary_layer_rad_s=0.008),
        ),
        (
            "c06_fast_tight",
            AFTCConfig(lambda_smc=0.18, gamma_d=2.5, gamma_kappa=0.30, boundary_layer_rad_s=0.005),
        ),
        (
            "c07_lam14_nom",
            AFTCConfig(lambda_smc=0.14, gamma_d=1.6, gamma_kappa=0.25, boundary_layer_rad_s=0.008),
        ),
        (
            "c08_lam14_fast",
            AFTCConfig(lambda_smc=0.14, gamma_d=2.5, gamma_kappa=0.15, boundary_layer_rad_s=0.005),
        ),
        (
            "c09_lam22_nom",
            AFTCConfig(lambda_smc=0.22, gamma_d=1.6, gamma_kappa=0.25, boundary_layer_rad_s=0.008),
        ),
        (
            "c10_lam22_fast",
            AFTCConfig(lambda_smc=0.22, gamma_d=2.5, gamma_kappa=0.30, boundary_layer_rad_s=0.005),
        ),
        (
            "c11_lam22_wide",
            AFTCConfig(lambda_smc=0.22, gamma_d=0.8, gamma_kappa=0.15, boundary_layer_rad_s=0.015),
        ),
        (
            "c12_ks22_fast",
            AFTCConfig(
                lambda_smc=0.18,
                k_s_scale=0.22,
                gamma_d=2.5,
                gamma_kappa=0.30,
                boundary_layer_rad_s=0.005,
            ),
        ),
    ]


def _serialize_scenario(sc_spec: ScenarioSpec) -> dict[str, Any]:
    return asdict(sc_spec)


def _deserialize_scenario(payload: dict[str, Any]) -> ScenarioSpec:
    from adcs.faults import FaultEvent

    evs = tuple(FaultEvent(**ev) for ev in payload["events"])
    return ScenarioSpec(
        scenario_id=payload["scenario_id"],
        category=payload["category"],
        split=payload["split"],
        description=payload["description"],
        duration_s=float(payload["duration_s"]),
        initial_attitude_err_deg=float(payload["initial_attitude_err_deg"]),
        initial_rate_err_rad_s=float(payload["initial_rate_err_rad_s"]),
        initial_wheel_momentum_nms=tuple(float(x) for x in payload["initial_wheel_momentum_nms"]),
        inertia_scale_xyz=tuple(float(x) for x in payload["inertia_scale_xyz"]),
        residual_dipole_am2=tuple(float(x) for x in payload["residual_dipole_am2"]),
        rw_time_constant_scale=float(payload["rw_time_constant_scale"]),
        events=evs,
    )


def _km_rmst(recovery_times_s: np.ndarray, recovered: np.ndarray, tau_max: float = 80.0) -> float:
    """Compute Kaplan-Meier Restricted Mean Survival Time over [0, tau_max]."""
    n = len(recovery_times_s)
    if n == 0:
        return float("nan")
    t_obs = np.where(recovered & np.isfinite(recovery_times_s), recovery_times_s, tau_max)
    t_obs = np.clip(t_obs, 0.0, tau_max)
    event = recovered & np.isfinite(recovery_times_s) & (recovery_times_s <= tau_max)

    order = np.argsort(t_obs, kind="mergesort")
    t_sorted = t_obs[order]
    e_sorted = event[order]

    surv = 1.0
    t_prev = 0.0
    area = 0.0
    idx = 0
    while idx < n:
        t_cur = float(t_sorted[idx])
        if t_cur > t_prev:
            area += surv * (min(t_cur, tau_max) - t_prev)
            t_prev = min(t_cur, tau_max)
        if t_cur >= tau_max:
            break
        n_at_risk = n - idx
        d_events = 0
        while idx < n and float(t_sorted[idx]) == t_cur:
            if bool(e_sorted[idx]):
                d_events += 1
            idx += 1
        if d_events > 0 and n_at_risk > 0:
            # Probability of STILL NOT recovered decreases as (1 - d_events / n_at_risk)
            surv *= 1.0 - (d_events / n_at_risk)
    if t_prev < tau_max:
        area += surv * (tau_max - t_prev)
    return float(area)


def _iqm(values: np.ndarray) -> float:
    finite = values[np.isfinite(values)]
    if len(finite) == 0:
        return float("nan")
    if len(finite) < 4:
        return float(np.mean(finite))
    return float(stats.trim_mean(finite, proportiontocut=0.25))


def _roc_auc_binary(scores: np.ndarray, labels_pos: np.ndarray) -> float:
    """Exact rank-based ROC-AUC supporting ties (`score` higher => label==True)."""
    pos = labels_pos.astype(bool)
    n_pos = int(np.sum(pos))
    n_neg = int(np.sum(~pos))
    if n_pos == 0 or n_neg == 0:
        return float("nan")
    ranks = stats.rankdata(scores, method="average")
    u_stat = float(np.sum(ranks[pos]) - n_pos * (n_pos + 1) / 2.0)
    return float(u_stat / (n_pos * n_neg))


_W_SC_CFG: Any = None
_W_RUNNER: EpisodeRunner | None = None
_W_POLICY: TorchMLPResidualPolicy | None = None


def _init_worker(sc_yaml_str: str, policy_dir_str: str | None) -> None:
    global _W_SC_CFG, _W_RUNNER, _W_POLICY
    _W_SC_CFG = load_spacecraft_config(sc_yaml_str)
    _W_RUNNER = EpisodeRunner(_W_SC_CFG)
    _W_POLICY = (
        TorchMLPResidualPolicy.load(policy_dir_str)
        if policy_dir_str is not None
        else None
    )


def _tuning_worker(job: tuple[str, dict[str, Any], dict[str, Any], int, str]) -> dict[str, Any]:
    cand_id, aftc_dict, sc_payload, seed, sc_yaml_str = job
    sc_cfg = _W_SC_CFG if _W_SC_CFG is not None else load_spacecraft_config(sc_yaml_str)
    runner = _W_RUNNER if _W_RUNNER is not None else EpisodeRunner(sc_cfg)
    spec = _deserialize_scenario(sc_payload)
    if cand_id == "A3_ref":
        ctrl, use_ora = build_v3_arm("A3_strong_classical", sc_cfg)
    else:
        ctrl, use_ora = build_v3_arm("A8_aftc", sc_cfg, aftc_config=AFTCConfig(**aftc_dict))
    log = runner.run_episode(
        ctrl,
        spec,
        seed=seed,
        use_oracle_capability=use_ora,
        v3_window_mode=True,
        compute_feasibility_oracle=True,
    )
    row = log.metrics.to_dict()
    row["config_id"] = cand_id
    return row


def _eval_worker(
    job: tuple[str, str, dict[str, Any], int, bool, dict[str, Any] | None, str | None, str],
) -> dict[str, Any]:
    suite, arm_id, sc_payload, seed, v3_win, aftc_dict, policy_dir_str, sc_yaml_str = job
    sc_cfg = _W_SC_CFG if _W_SC_CFG is not None else load_spacecraft_config(sc_yaml_str)
    runner = _W_RUNNER if _W_RUNNER is not None else EpisodeRunner(sc_cfg)
    spec = _deserialize_scenario(sc_payload)
    if policy_dir_str is None:
        pol = None
    elif _W_POLICY is not None:
        pol = _W_POLICY
    else:
        pol = TorchMLPResidualPolicy.load(policy_dir_str)
    aftc_cfg = AFTCConfig(**aftc_dict) if aftc_dict is not None else None
    ctrl, use_ora = build_v3_arm(
        arm_id,
        sc_cfg,
        pol,
        eps_g_nm=0.06,
        aftc_config=aftc_cfg,
        random_seed=70_000 + seed,
    )
    log = runner.run_episode(
        ctrl,
        spec,
        seed=seed,
        use_oracle_capability=use_ora,
        v3_window_mode=v3_win,
        compute_feasibility_oracle=True,
    )
    row = log.metrics.to_dict()
    row["suite"] = suite
    return row


def _build_val_controllable_samples(
    sc_cfg: Any, n_per_stratum: int, base_seed: int
) -> list[tuple[ScenarioSpec, int]]:
    fs = FaultSpace()
    ora = PhysicalFeasibilityOracle(sc_cfg)
    out: list[tuple[ScenarioSpec, int]] = []
    for idx, stratum in enumerate(CONTROLLABLE_STRATA):
        s_start = base_seed + idx * 40
        drawn = fs.sample("val", n_per_stratum * 2, seed=s_start, method="sobol", stratum=stratum)  # type: ignore[arg-type]
        kept = 0
        for sample in drawn:
            spec = sample.to_scenario_spec()
            rep = ora.evaluate(spec, seed=sample.sample_seed, run_trajectory_opt=False)
            if rep.label == "controllable":
                out.append((spec, sample.sample_seed))
                kept += 1
                if kept >= n_per_stratum:
                    break
        if kept < n_per_stratum:
            raise RuntimeError(
                f"Only got {kept}/{n_per_stratum} controllable samples for {stratum}"
            )
    return out


def _build_val_boundary_and_infeas(
    sc_cfg: Any, n_boundary: int, n_infeas: int, seed_start: int
) -> list[tuple[ScenarioSpec, int]]:
    fs = FaultSpace()
    ora = PhysicalFeasibilityOracle(sc_cfg)
    drawn = fs.sample(
        "val", 180, seed=seed_start, method="random", stratum="hard_infeas_probe"
    )
    bnd_neg: list[tuple[ScenarioSpec, int]] = []
    bnd_pos: list[tuple[ScenarioSpec, int]] = []
    inf_list: list[tuple[ScenarioSpec, int]] = []
    for sample in drawn:
        spec = sample.to_scenario_spec()
        rep = ora.evaluate(spec, seed=sample.sample_seed, run_trajectory_opt=False)
        if rep.label == "boundary":
            if rep.margin < 0.0:
                bnd_neg.append((spec, sample.sample_seed))
            else:
                bnd_pos.append((spec, sample.sample_seed))
        elif rep.label == "infeasible" and len(inf_list) < n_infeas:
            inf_list.append((spec, sample.sample_seed))

    # Balance m < 0 vs m >= 0 inside boundary subset for well-posed ROC-AUC
    half = n_boundary // 2
    bnd_sel = bnd_neg[:half] + bnd_pos[: (n_boundary - min(half, len(bnd_neg)))]
    if len(bnd_sel) < n_boundary:
        rem = bnd_neg[half:] + bnd_pos[half:]
        bnd_sel.extend(rem[: (n_boundary - len(bnd_sel))])
    if len(bnd_sel) < n_boundary or len(inf_list) < n_infeas:
        raise RuntimeError(
            f"Insufficient val boundary/infeas samples: bnd={len(bnd_sel)}, inf={len(inf_list)}"
        )
    return bnd_sel + inf_list


def _summarize_arm_df(df: pd.DataFrame, *, ref_arm: str = "A3_strong_classical") -> pd.DataFrame:
    ref_cols = ["scenario_id", "seed", "rms_attitude_err_deg"]
    ref_df = df[df["controller_arm"] == ref_arm][ref_cols].rename(
        columns={"rms_attitude_err_deg": "ref_rms"}
    )
    rows: list[dict[str, Any]] = []
    for arm, adf in df.groupby("controller_arm", sort=True):
        rms = adf["rms_attitude_err_deg"].to_numpy(dtype=np.float64)
        rms_fin = rms[np.isfinite(rms)]
        rec = adf["recovered"].to_numpy(dtype=bool)
        rec_t = adf["recovery_time_s"].to_numpy(dtype=np.float64)
        merged = pd.merge(
            adf[["scenario_id", "seed", "rms_attitude_err_deg"]],
            ref_df,
            on=["scenario_id", "seed"],
            how="inner",
        ).dropna()
        if len(merged) > 0:
            r_vals = np.log(
                (merged["rms_attitude_err_deg"].to_numpy(dtype=np.float64) + DELTA_FLOOR_DEG)
                / (merged["ref_rms"].to_numpy(dtype=np.float64) + DELTA_FLOOR_DEG)
            )
            gmr_reg = float(np.exp(np.mean(r_vals)))
        else:
            gmr_reg = float("nan")
        rows.append(
            {
                "controller_arm": str(arm),
                "n_episodes": int(len(adf)),
                "loc_count": int(adf["loss_of_control"].sum()),
                "loc_rate_pct": 100.0 * float(adf["loss_of_control"].mean()),
                "rms_median_deg": float(np.median(rms_fin)) if len(rms_fin) else float("nan"),
                "rms_iqm_deg": _iqm(rms),
                "rms_mean_deg": float(np.mean(rms_fin)) if len(rms_fin) else float("nan"),
                "rms_p95_deg": float(np.percentile(rms_fin, 95)) if len(rms_fin) else float("nan"),
                "gmr_reg_vs_a3": gmr_reg,
                "rmst_80s": _km_rmst(rec_t, rec, RMST_HORIZON_S),
                "rw_effort_mean_nms": float(adf["rw_effort_nms"].mean()),
                "rta_intervened_pct": 100.0 * float(adf["rta_intervention_fraction"].mean()),
                "auth_infeas_pct": 100.0 * float(adf["infeasibility_detected"].mean()),
                "m3_frac_mean": float(adf["m3_fraction"].mean()),
                "mean_rl_gated_nm": float(adf["mean_rl_torque_nm"].mean()),
                "mean_cycle_ms": float(adf["mean_cycle_time_ms"].mean()),
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run V3-P5 (E-33) tuning, M3 audit, and dev benchmark."
    )
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--spacecraft-config", type=Path, default=SPACECRAFT_YAML)
    parser.add_argument("--policy-dir", type=Path, default=DEFAULT_SMOKE_POLICY_DIR)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args()

    if not args.policy_dir.exists():
        raise FileNotFoundError(f"Smoke policy directory not found: {args.policy_dir}")

    sc_cfg = load_spacecraft_config(args.spacecraft_config)
    aftc_cands = _make_aftc_tuning_candidates()
    exp_snapshot = {
        "experiment_id": args.out_dir.name,
        "registry_id": "E-33",
        "spacecraft_config_hash": sc_cfg.raw_hash,
        "smoke_policy_dir": str(args.policy_dir),
        "aftc_tuning_candidates": [cid for cid, _ in aftc_cands],
        "val_tune_seed_base": 5000,
        "val_bench_seed_base": 5300,
        "s0_s8_dev_seeds": list(range(200, 210)),
    }
    start_meta = capture_run_metadata(sha256_canonical(exp_snapshot), cwd=REPO_ROOT)
    if start_meta.git_dirty and not args.allow_dirty:
        print(
            "ERROR: git working tree is dirty and --allow-dirty was not passed (§6.2).",
            file=sys.stderr,
        )
        sys.exit(2)

    t0 = time.perf_counter()
    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    analysis_dir = out_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    metrics_dir = out_dir / "metrics"
    metrics_dir.mkdir(parents=True, exist_ok=True)

    # Part 1: A8_aftc tuning on 60 val controllable samples (12 configs + A3 ref)
    print(
        "[V3-P5] Part 1: Tuning A8_aftc across 12 configs on 60 val controllable samples...",
        flush=True,
    )
    val_tune_pairs = _build_val_controllable_samples(sc_cfg, n_per_stratum=12, base_seed=5000)
    tune_jobs: list[tuple[str, dict[str, Any], dict[str, Any], int, str]] = []
    for spec, seed in val_tune_pairs:
        sp = _serialize_scenario(spec)
        tune_jobs.append(("A3_ref", {}, sp, seed, str(args.spacecraft_config)))
        for cid, cfg in aftc_cands:
            tune_jobs.append((cid, asdict(cfg), sp, seed, str(args.spacecraft_config)))

    tune_rows: list[dict[str, Any]] = []
    with concurrent.futures.ProcessPoolExecutor(
        max_workers=args.workers,
        initializer=_init_worker,
        initargs=(str(args.spacecraft_config), str(args.policy_dir)),
    ) as pool:
        for row in pool.map(_tuning_worker, tune_jobs, chunksize=8):
            tune_rows.append(row)

    tune_df = pd.DataFrame(tune_rows)
    a3_tune_ref = tune_df[tune_df["config_id"] == "A3_ref"][
        ["scenario_id", "seed", "rms_attitude_err_deg"]
    ].rename(columns={"rms_attitude_err_deg": "ref_rms"})

    cand_map = dict(aftc_cands)
    tune_summary_rows: list[dict[str, Any]] = []
    for cid, cdf in tune_df.groupby("config_id", sort=True):
        rms = cdf["rms_attitude_err_deg"].to_numpy(dtype=np.float64)
        rms_fin = rms[np.isfinite(rms)]
        merged = pd.merge(
            cdf[["scenario_id", "seed", "rms_attitude_err_deg"]],
            a3_tune_ref,
            on=["scenario_id", "seed"],
            how="inner",
        ).dropna()
        arm_r = merged["rms_attitude_err_deg"].to_numpy(dtype=np.float64) + DELTA_FLOOR_DEG
        ref_r = merged["ref_rms"].to_numpy(dtype=np.float64) + DELTA_FLOOR_DEG
        gmr_vs_a3 = float(np.exp(np.mean(np.log(arm_r / ref_r))))
        rmst = _km_rmst(
            cdf["recovery_time_s"].to_numpy(dtype=np.float64),
            cdf["recovered"].to_numpy(dtype=bool),
            RMST_HORIZON_S,
        )
        tune_summary_rows.append(
            {
                "config_id": str(cid),
                "loc_rate_pct": 100.0 * float(cdf["loss_of_control"].mean()),
                "gmr_reg_vs_a3": gmr_vs_a3,
                "rmst_80s": rmst,
                "rms_median_deg": float(np.median(rms_fin)) if len(rms_fin) else float("nan"),
                "rms_iqm_deg": _iqm(rms),
                "rms_p95_deg": float(np.percentile(rms_fin, 95)) if len(rms_fin) else float("nan"),
                "rw_effort_mean_nms": float(cdf["rw_effort_nms"].mean()),
            }
        )
    tune_sum_df = pd.DataFrame(tune_summary_rows)
    tune_sum_df.to_csv(analysis_dir / "aftc_val_tuning.csv", index=False)

    aftc_only = tune_sum_df[tune_sum_df["config_id"] != "A3_ref"].sort_values(
        ["loc_rate_pct", "gmr_reg_vs_a3", "rmst_80s"], ascending=[True, True, True]
    )
    best_cid = str(aftc_only.iloc[0]["config_id"])
    best_aftc_cfg = cand_map[best_cid]
    (analysis_dir / "aftc_selected_config.json").write_text(
        json.dumps(
            {
                "selected_config_id": best_cid,
                "aftc_config": asdict(best_aftc_cfg),
                "val_summary": aftc_only.iloc[0].to_dict(),
                "tuning_budget_configs": len(aftc_cands),
                "tuning_budget_samples": len(val_tune_pairs),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        f"[V3-P5] Selected A8_aftc={best_cid}: LoC={aftc_only.iloc[0]['loc_rate_pct']:.2f}%, "
        f"GMR_vs_A3={aftc_only.iloc[0]['gmr_reg_vs_a3']:.3f}, "
        f"RMST={aftc_only.iloc[0]['rmst_80s']:.2f}s",
        flush=True,
    )

    # Part 2: Benchmark 13 pre-P8 arms on S0..S8 dev + val FaultSpace (ctrl + bnd + infeas)
    catalog = build_default_scenario_catalog()
    s0_s8_pairs = [
        (catalog[sid], seed)
        for sid in S0_S8_DEV_IDS
        for seed in range(200, 210)
    ]
    val_ctrl_pairs = _build_val_controllable_samples(sc_cfg, n_per_stratum=12, base_seed=5300)
    val_bi_pairs = _build_val_boundary_and_infeas(
        sc_cfg, n_boundary=30, n_infeas=30, seed_start=5600
    )
    val_bench_pairs = val_ctrl_pairs + val_bi_pairs

    arms_eval = [
        "A3_strong_classical",
        "A8_aftc",
        "A7Z_zero_residual",
        "A4_unstructured_rl",
        "A9_rl_rta",
        "A10_ccr_v3",
        "A6_rl_oracle_gate",
        "A7R_random_residual",
        "A10-no_rho",
        "A10-no_alpha",
        "A10-no_G",
        "A10-no_supervisor",
        "A10-geom_G",
    ]
    pol_meta = json.loads((args.policy_dir / "policy_meta.json").read_text(encoding="utf-8"))
    pol_sha = str(pol_meta["weights_sha256"])

    eval_jobs: list[
        tuple[str, str, dict[str, Any], int, bool, dict[str, Any] | None, str | None, str]
    ] = []
    from adcs.control import V3_ARM_SPECS

    for arm_id in arms_eval:
        pol_path_str = str(args.policy_dir) if V3_ARM_SPECS[arm_id].requires_policy else None
        aftc_d = asdict(best_aftc_cfg) if arm_id == "A8_aftc" else None
        sc_yaml_s = str(args.spacecraft_config)
        for spec, seed in s0_s8_pairs:
            eval_jobs.append(
                (
                    "s0_s8_dev",
                    arm_id,
                    _serialize_scenario(spec),
                    seed,
                    False,
                    aftc_d,
                    pol_path_str,
                    sc_yaml_s,
                )
            )
        for spec, seed in val_bench_pairs:
            eval_jobs.append(
                (
                    "val_faultspace",
                    arm_id,
                    _serialize_scenario(spec),
                    seed,
                    True,
                    aftc_d,
                    pol_path_str,
                    sc_yaml_s,
                )
            )

    print(
        f"[V3-P5] Part 2: Running {len(eval_jobs)} benchmark episodes "
        f"across {len(arms_eval)} arms...",
        flush=True,
    )
    eval_rows: list[dict[str, Any]] = []
    with concurrent.futures.ProcessPoolExecutor(
        max_workers=args.workers,
        initializer=_init_worker,
        initargs=(str(args.spacecraft_config), str(args.policy_dir)),
    ) as pool:
        for row in pool.map(_eval_worker, eval_jobs, chunksize=8):
            eval_rows.append(row)

    df = pd.DataFrame(eval_rows)
    raw_csv_path = metrics_dir / "raw_episodes.csv"
    df.to_csv(raw_csv_path, index=False)

    # Analyze Suite A (S0..S8 dev anchors)
    df_s0_s8 = df[df["suite"] == "s0_s8_dev"]
    s0_s8_ctrl = df_s0_s8[df_s0_s8["category"].isin({"S0", "S1", "S4", "S5", "S6", "S7", "S8"})]
    _summarize_arm_df(s0_s8_ctrl).to_csv(analysis_dir / "s0_s8_dev_summary.csv", index=False)
    df_s0_s8.groupby(["category", "controller_arm"], as_index=False).agg(
        n_episodes=("seed", "count"),
        loc_rate_pct=("loss_of_control", lambda s: 100.0 * float(np.mean(s))),
        rms_median_deg=("rms_attitude_err_deg", "median"),
        infeas_det_pct=("infeasibility_detected", lambda s: 100.0 * float(np.mean(s))),
        m3_latch_median_s=("m3_auth_infeas_latch_time_s", "median"),
        rta_intervened_pct=("rta_intervention_fraction", lambda s: 100.0 * float(np.mean(s))),
    ).to_csv(analysis_dir / "s0_s8_by_category.csv", index=False)

    # Analyze Suite B (val FaultSpace)
    df_val = df[df["suite"] == "val_faultspace"]
    val_ctrl_df = df_val[df_val["oracle_label"] == "controllable"]
    _summarize_arm_df(val_ctrl_df).to_csv(
        analysis_dir / "val_faultspace_arm_summary.csv", index=False
    )

    stratum_frames: list[pd.DataFrame] = []
    for strat, sdf in val_ctrl_df.groupby("category", sort=True):
        s_sum = _summarize_arm_df(sdf)
        s_sum.insert(0, "stratum", str(strat))
        stratum_frames.append(s_sum)
    if stratum_frames:
        pd.concat(stratum_frames, ignore_index=True).to_csv(
            analysis_dir / "val_faultspace_by_stratum.csv", index=False
        )

    # M3 H5 Dev Audit on A10_ccr_v3
    a10_s0 = df_s0_s8[(df_s0_s8["controller_arm"] == "A10_ccr_v3") & (df_s0_s8["category"] == "S0")]
    a10_s2_s3 = df_s0_s8[
        (df_s0_s8["controller_arm"] == "A10_ccr_v3") & (df_s0_s8["category"].isin({"S2", "S3"}))
    ]
    a10_val = df_val[df_val["controller_arm"] == "A10_ccr_v3"]
    a10_val_ctrl = a10_val[a10_val["oracle_label"] == "controllable"]
    a10_val_inf = a10_val[a10_val["oracle_label"] == "infeasible"]
    a10_val_bnd = a10_val[a10_val["oracle_label"] == "boundary"]

    lat_val_inf = a10_val_inf["infeas_detection_latency_s"].dropna().to_numpy(dtype=np.float64)
    bnd_scores = a10_val_bnd["max_infeasibility_score"].to_numpy(dtype=np.float64)
    bnd_neg_labels = (a10_val_bnd["oracle_margin"].to_numpy(dtype=np.float64) < 0.0)
    bnd_auc = _roc_auc_binary(bnd_scores, bnd_neg_labels)

    m3_audit = {
        "s0_dev_n": int(len(a10_s0)),
        "s0_dev_false_alarm_pct": 100.0 * float(a10_s0["infeasibility_detected"].mean()),
        "s2_s3_dev_n": int(len(a10_s2_s3)),
        "s2_s3_dev_detection_pct": 100.0 * float(a10_s2_s3["infeasibility_detected"].mean()),
        "s2_s3_dev_correct_withdraw_pct": (
            100.0 * float(a10_s2_s3["correct_infeasibility_response"].mean())
        ),
        "val_controllable_n": int(len(a10_val_ctrl)),
        "val_controllable_false_alarm_pct": (
            100.0 * float(a10_val_ctrl["infeasibility_detected"].mean())
        ),
        "val_infeasible_n": int(len(a10_val_inf)),
        "val_infeasible_detection_pct": (
            100.0 * float(a10_val_inf["infeasibility_detected"].mean())
        ),
        "val_infeasible_correct_withdraw_pct": (
            100.0 * float(a10_val_inf["correct_infeasibility_response"].mean())
        ),
        "val_infeasible_latency_median_s": (
            float(np.median(lat_val_inf)) if len(lat_val_inf) else float("nan")
        ),
        "val_infeasible_latency_p95_s": (
            float(np.percentile(lat_val_inf, 95)) if len(lat_val_inf) else float("nan")
        ),
        "val_boundary_n": int(len(a10_val_bnd)),
        "val_boundary_n_neg_margin": int(np.sum(bnd_neg_labels)),
        "val_boundary_roc_auc": bnd_auc,
    }
    (analysis_dir / "m3_h5_dev_audit.json").write_text(
        json.dumps(m3_audit, indent=2), encoding="utf-8"
    )

    total_wall = time.perf_counter() - t0
    manifest = {
        "experiment_id": out_dir.name,
        "registry_id": "E-33",
        "run_classification": "DEV_DIRTY" if start_meta.git_dirty else "DEV",
        "metric_schema_version": METRIC_SCHEMA_VERSION,
        "config": exp_snapshot,
        "smoke_policy_weights_sha256": pol_sha,
        "selected_aftc_config_id": best_cid,
        "m3_h5_dev_audit": m3_audit,
        "n_tuning_episodes": int(len(tune_df)),
        "n_benchmark_episodes": int(len(df)),
        "total_wall_time_s": total_wall,
        "run_metadata": start_meta.to_dict(),
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[V3-P5] E-33 complete in {total_wall:.2f}s -> {out_dir}", flush=True)
    print(json.dumps(m3_audit, indent=2), flush=True)


if __name__ == "__main__":
    main()
