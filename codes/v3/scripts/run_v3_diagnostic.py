"""V3-P1 (E-30) RL-contribution diagnostic runner and deep-trace analyzer.

Evaluates whether SAC residual policies contribute positively, neutrally, or negatively over
zero-residual (A7Z) and classical (A3) baselines on dev-only scenarios before expensive v3 work.
Never touches held-out E003 seeds (100..109) and enforces §6.2 clean-tree discipline by default.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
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

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from adcs.control.allocation import AllocationConfig  # noqa: E402
from adcs.control.classical import StrongClassicalController  # noqa: E402
from adcs.control.residual_rl import (  # noqa: E402
    CCRController,
    CCRControllerConfig,
    TorchMLPResidualPolicy,
)
from adcs.control.safety import GateConfig  # noqa: E402
from adcs.evaluation import EpisodeRunner  # noqa: E402
from adcs.evaluation.metrics import METRIC_SCHEMA_VERSION  # noqa: E402
from adcs.evaluation.runner import EpisodeStepRecord  # noqa: E402
from adcs.evaluation.statistics import (  # noqa: E402
    paired_bootstrap_comparison,
    summarize_arms,
)
from adcs.faults import ScenarioSpec, build_default_scenario_catalog  # noqa: E402
from adcs.utils import (  # noqa: E402
    capture_run_metadata,
    load_spacecraft_config,
    sha256_canonical,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"
DEFAULT_E003_MANIFEST = (
    REPO_ROOT.parent / "v2" / "experiments" / "E003_ccr_v2_confirmatory" / "manifest.json"
)
CONTROLLABLE7_CATEGORIES = frozenset({"S0", "S1", "S4", "S5", "S6", "S7", "S8"})
FORBIDDEN_E003_SEEDS = frozenset(range(100, 110))
DETERMINISTIC_ARMS = frozenset({"A3_strong_classical", "A7Z_eso", "A7Z_lqr"})


def _default_cap_alloc() -> AllocationConfig:
    return AllocationConfig(
        capability_aware=True,
        compensate_bias=True,
        mtq_assist_enabled=True,
        mtq_unload_gain=0.004,
    )


def _make_p1_train_arm_configs() -> dict[str, dict[str, Any]]:
    """Define the 3 E003 policy families needed for V3-P1 with exact E003 sac_seed offsets."""
    cap_alloc = _default_cap_alloc()
    return {
        "A7_ccr_v2_full": {
            "sac_seed_offset": 3000,
            "ccr_config": CCRControllerConfig(
                name="A7_ccr_v2_full",
                use_eso_backbone=False,
                allocation=cap_alloc,
                gate=GateConfig(
                    enable_rho=True,
                    enable_alpha=True,
                    enable_directional_g=True,
                    use_supervisor=True,
                ),
            ),
            "use_oracle": False,
            "clean_train": False,
        },
        "A7_ccr_v2_eso": {
            "sac_seed_offset": 4000,
            "ccr_config": CCRControllerConfig(
                name="A7_ccr_v2_eso",
                use_eso_backbone=True,
                allocation=cap_alloc,
                gate=GateConfig(
                    enable_rho=True,
                    enable_alpha=True,
                    enable_directional_g=True,
                    use_supervisor=True,
                ),
            ),
            "use_oracle": False,
            "clean_train": False,
        },
        "A7_clean_trained": {
            "sac_seed_offset": 5000,
            "ccr_config": CCRControllerConfig(
                name="A7_clean_trained",
                use_eso_backbone=False,
                allocation=cap_alloc,
                gate=GateConfig(
                    enable_rho=False,
                    enable_alpha=False,
                    enable_directional_g=False,
                    use_supervisor=False,
                ),
            ),
            "use_oracle": False,
            "clean_train": True,
        },
    }


def _train_one_policy(
    args: tuple[str, int, int, int, str, str],
) -> tuple[str, int, str, float, list[float]]:
    from adcs.training import ADCSResidualEnv, EnvTrainConfig, SACConfig, train_sac

    arm_name, total_steps, train_seed, sac_seed, ckpt_dir_str, sc_yaml_str = args
    sc_cfg = load_spacecraft_config(sc_yaml_str)
    spec = _make_p1_train_arm_configs()[arm_name]
    env_cfg = EnvTrainConfig(
        episode_duration_s=80.0,
        use_oracle_capability=spec["use_oracle"],
        clean_state_training=spec["clean_train"],
        ccr_config=spec["ccr_config"],
    )
    env = ADCSResidualEnv(sc_cfg, env_cfg)
    sac_cfg = SACConfig(
        total_steps=total_steps,
        warmup_steps=min(1000, max(200, total_steps // 10)),
        batch_size=128,
        buffer_size=max(20_000, total_steps + 2000),
        seed=sac_seed,
    )
    res = train_sac(env, sac_cfg, checkpoint_dir=Path(ckpt_dir_str), arm_label=arm_name)
    return arm_name, train_seed, res.weights_sha256, res.wall_time_s, res.episode_returns


def _build_p1_eval_controller(
    arm_name: str,
    sc_cfg: Any,
    policies: dict[str, TorchMLPResidualPolicy],
    *,
    train_seed: int,
    eval_seed: int,
) -> Any:
    cap_alloc = _default_cap_alloc()
    if arm_name == "A3_strong_classical":
        return StrongClassicalController(sc_cfg)
    if arm_name == "A7Z_eso":
        return CCRController(
            sc_cfg,
            None,
            CCRControllerConfig(
                name="A7Z_eso",
                use_eso_backbone=True,
                residual_mode="zero",
                allocation=cap_alloc,
                gate=GateConfig(),
            ),
        )
    if arm_name == "A7Z_lqr":
        return CCRController(
            sc_cfg,
            None,
            CCRControllerConfig(
                name="A7Z_lqr",
                use_eso_backbone=False,
                residual_mode="zero",
                allocation=cap_alloc,
                gate=GateConfig(),
            ),
        )
    if arm_name == "A7_ccr_v2_eso":
        return CCRController(
            sc_cfg,
            policies["A7_ccr_v2_eso"],
            CCRControllerConfig(
                name="A7_ccr_v2_eso",
                use_eso_backbone=True,
                allocation=cap_alloc,
                gate=GateConfig(),
            ),
        )
    if arm_name == "A7_ccr_v2_full":
        return CCRController(
            sc_cfg,
            policies["A7_ccr_v2_full"],
            CCRControllerConfig(
                name="A7_ccr_v2_full",
                use_eso_backbone=False,
                allocation=cap_alloc,
                gate=GateConfig(),
            ),
        )
    if arm_name == "Abl_A7_clean_trained":
        return CCRController(
            sc_cfg,
            policies["A7_clean_trained"],
            CCRControllerConfig(
                name="Abl_A7_clean_trained",
                use_eso_backbone=False,
                allocation=cap_alloc,
                gate=GateConfig(),
            ),
        )
    if arm_name == "A7R_random_eso":
        return CCRController(
            sc_cfg,
            None,
            CCRControllerConfig(
                name="A7R_random_eso",
                use_eso_backbone=True,
                residual_mode="random",
                random_residual_seed=70_000 + train_seed * 100 + eval_seed,
                random_residual_scale=1.0,
                allocation=cap_alloc,
                gate=GateConfig(),
            ),
        )
    if arm_name == "A7R_random_lqr":
        return CCRController(
            sc_cfg,
            None,
            CCRControllerConfig(
                name="A7R_random_lqr",
                use_eso_backbone=False,
                residual_mode="random",
                random_residual_seed=80_000 + train_seed * 100 + eval_seed,
                random_residual_scale=1.0,
                allocation=cap_alloc,
                gate=GateConfig(),
            ),
        )
    raise ValueError(f"Unknown P1 arm: {arm_name}")


def _extract_step_diagnostics(steps: list[EpisodeStepRecord]) -> dict[str, Any]:
    """Compute scalar per-episode gate/residual/supervisor diagnostics from trace records."""
    if not steps:
        raise ValueError("Cannot extract diagnostics from empty episode trace.")
    times = np.array([s.time_s for s in steps], dtype=np.float64)
    raw_vecs = np.array([s.tau_rl_raw_nm for s in steps], dtype=np.float64)
    gated_vecs = np.array([s.tau_rl_gated_nm for s in steps], dtype=np.float64)
    base_vecs = np.array([s.tau_base_nm for s in steps], dtype=np.float64)
    g_vecs = np.array([s.directional_gain_xyz for s in steps], dtype=np.float64)
    rhos = np.array([s.rho for s in steps], dtype=np.float64)
    alphas = np.array([s.alpha for s in steps], dtype=np.float64)
    modes = np.array([s.mode for s in steps], dtype=object)
    reasons = [s.rejected_reason for s in steps]

    raw_norms = np.linalg.norm(raw_vecs, axis=1)
    gated_norms = np.linalg.norm(gated_vecs, axis=1)
    base_norms = np.linalg.norm(base_vecs, axis=1)
    rho_alpha = rhos * alphas
    eff_gain = rho_alpha * np.mean(g_vecs, axis=1)

    steady_mask = times >= 40.0
    steady_mean_gated = (
        float(np.mean(gated_norms[steady_mask]))
        if np.any(steady_mask)
        else float(np.mean(gated_norms))
    )

    m_active = gated_norms > 1e-6
    mean_ratio_rl_to_base = (
        float(np.mean(gated_norms[m_active] / np.maximum(base_norms[m_active], 1e-6)))
        if np.any(m_active)
        else 0.0
    )

    m_raw_cos = (raw_norms > 1e-6) & (base_norms > 1e-6)
    if np.any(m_raw_cos):
        cos_raw = np.sum(raw_vecs[m_raw_cos] * base_vecs[m_raw_cos], axis=1) / (
            raw_norms[m_raw_cos] * base_norms[m_raw_cos]
        )
        cos_raw = np.clip(cos_raw, -1.0, 1.0)
        mean_cos_raw = float(np.mean(cos_raw))
        frac_raw_opp = float(np.mean(cos_raw < 0.0))
    else:
        mean_cos_raw = float("nan")
        frac_raw_opp = float("nan")

    m_gated_cos = (gated_norms > 1e-6) & (base_norms > 1e-6)
    if np.any(m_gated_cos):
        cos_gated = np.sum(gated_vecs[m_gated_cos] * base_vecs[m_gated_cos], axis=1) / (
            gated_norms[m_gated_cos] * base_norms[m_gated_cos]
        )
        cos_gated = np.clip(cos_gated, -1.0, 1.0)
        mean_cos_gated = float(np.mean(cos_gated))
        frac_gated_opp = float(np.mean(cos_gated < 0.0))
    else:
        mean_cos_gated = float("nan")
        frac_gated_opp = float("nan")

    m3_mask = modes == "M3_UNKNOWN_INVALID_UNSAFE"
    m3_idx = np.flatnonzero(m3_mask)
    entered_m3 = bool(len(m3_idx) > 0)
    m3_first_time_s = float(times[m3_idx[0]]) if entered_m3 else float("nan")

    infeas_times = [
        t
        for t, reason in zip(times, reasons, strict=True)
        if reason == "physical_authority_infeasible"
    ]
    m3_infeas_first_time_s = float(infeas_times[0]) if infeas_times else float("nan")

    return {
        "mean_tau_rl_raw_nm": float(np.mean(raw_norms)),
        "p95_tau_rl_raw_nm": float(np.percentile(raw_norms, 95)),
        "max_tau_rl_raw_nm": float(np.max(raw_norms)),
        "mean_tau_rl_gated_nm": float(np.mean(gated_norms)),
        "p95_tau_rl_gated_nm": float(np.percentile(gated_norms, 95)),
        "max_tau_rl_gated_nm": float(np.max(gated_norms)),
        "steady_mean_tau_rl_gated_nm": steady_mean_gated,
        "mean_tau_base_nm": float(np.mean(base_norms)),
        "mean_ratio_rl_to_base": mean_ratio_rl_to_base,
        "mean_cos_rl_raw_vs_base": mean_cos_raw,
        "frac_rl_raw_opposing_base": frac_raw_opp,
        "mean_cos_rl_gated_vs_base": mean_cos_gated,
        "frac_rl_gated_opposing_base": frac_gated_opp,
        "mean_rho_alpha": float(np.mean(rho_alpha)),
        "p95_rho_alpha": float(np.percentile(rho_alpha, 95)),
        "mean_eff_gain": float(np.mean(eff_gain)),
        "frac_rho_gt_005": float(np.mean(rhos > 0.05)),
        "frac_rho_alpha_gt_001": float(np.mean(rho_alpha > 0.01)),
        "frac_rho_alpha_gt_005": float(np.mean(rho_alpha > 0.05)),
        "frac_rho_alpha_gt_010": float(np.mean(rho_alpha > 0.10)),
        "frac_rl_active_1e4": float(np.mean(gated_norms > 1e-4)),
        "frac_rl_active_1e3": float(np.mean(gated_norms > 1e-3)),
        "frac_M0": float(np.mean(modes == "M0_NOMINAL")),
        "frac_M1": float(np.mean(modes == "M1_SUSPECTED_DEGRADATION")),
        "frac_M2": float(np.mean(modes == "M2_CONFIRMED_DEGRADATION")),
        "frac_M3": float(np.mean(m3_mask)),
        "frac_M4": float(np.mean(modes == "M4_RECOVERY")),
        "frac_reject_m3": float(np.mean(m3_mask)),
        "frac_reject_zero_rho": float(np.mean([r == "zero_need_rho" for r in reasons])),
        "frac_reject_zero_alpha": float(np.mean([r == "zero_trust_alpha" for r in reasons])),
        "entered_m3": entered_m3,
        "m3_first_time_s": m3_first_time_s,
        "m3_infeasible_first_time_s": m3_infeas_first_time_s,
    }


def _eval_worker(
    job: tuple[str, str, int, int, dict[str, str], str],
) -> dict[str, Any]:
    arm_name, scenario_id, eval_seed, train_seed, ckpt_paths, sc_yaml_str = job
    sc_cfg = load_spacecraft_config(sc_yaml_str)
    scenario = build_default_scenario_catalog()[scenario_id]
    policies = {k: TorchMLPResidualPolicy.load(v) for k, v in ckpt_paths.items()}
    ctrl = _build_p1_eval_controller(
        arm_name,
        sc_cfg,
        policies,
        train_seed=train_seed,
        eval_seed=eval_seed,
    )
    runner = EpisodeRunner(sc_cfg)
    log = runner.run_episode(
        ctrl, scenario, seed=eval_seed, use_oracle_capability=False, record_trace=True
    )
    rec = log.metrics.to_dict()
    rec["train_seed"] = train_seed
    rec["eval_role"] = "dev_anchor"
    rec.update(_extract_step_diagnostics(log.steps))
    return rec


def _compute_a7z_vs_a3_equivalence(df: pd.DataFrame) -> dict[str, Any]:
    a7z = df[df["controller_arm"] == "A7Z_eso"].sort_values(["scenario_id", "seed"])
    a3 = df[df["controller_arm"] == "A3_strong_classical"].sort_values(["scenario_id", "seed"])
    merged = pd.merge(a7z, a3, on=["scenario_id", "seed"], suffixes=("_a7z", "_a3"))
    metrics = [
        "rms_attitude_err_deg",
        "peak_attitude_err_deg",
        "recovery_time_s",
        "rw_effort_nms",
        "mtq_effort_am2_s",
    ]
    max_abs_diff: dict[str, float] = {}
    for col in metrics:
        diff = np.abs(
            merged[f"{col}_a7z"].to_numpy(dtype=np.float64)
            - merged[f"{col}_a3"].to_numpy(dtype=np.float64)
        )
        finite_diff = diff[np.isfinite(diff)]
        max_abs_diff[col] = float(np.max(finite_diff)) if len(finite_diff) else float("nan")
    return {
        "n_paired_episodes": int(len(merged)),
        "max_abs_diff": max_abs_diff,
        "overall_max_abs_diff": float(max(max_abs_diff.values())),
    }


def _compute_paired_diagnostic_table(
    df: pd.DataFrame,
    train_seeds: list[int],
) -> pd.DataFrame:
    pairs = [
        ("A7_ccr_v2_eso", "A7Z_eso"),
        ("A7R_random_eso", "A7Z_eso"),
        ("A7_ccr_v2_full", "A7Z_lqr"),
        ("Abl_A7_clean_trained", "A7Z_lqr"),
        ("A7R_random_lqr", "A7Z_lqr"),
        ("A7_ccr_v2_eso", "A3_strong_classical"),
        ("A7Z_eso", "A3_strong_classical"),
        ("A7Z_lqr", "A3_strong_classical"),
    ]
    scopes: list[tuple[str, pd.DataFrame]] = [
        ("Controllable-7", df[df["category"].isin(CONTROLLABLE7_CATEGORIES)]),
    ]
    for cat in sorted(df["category"].unique()):
        scopes.append((str(cat), df[df["category"] == cat]))

    rows: list[dict[str, Any]] = []
    for scope_name, sdf in scopes:
        for arm, ref in pairs:
            cmp_row = paired_bootstrap_comparison(sdf, arm=arm, reference_arm=ref)
            sub_a = (
                sdf[sdf["controller_arm"] == arm]
                .groupby(["scenario_id", "seed"], as_index=False)["rms_attitude_err_deg"]
                .mean()
            )
            sub_r = (
                sdf[sdf["controller_arm"] == ref]
                .groupby(["scenario_id", "seed"], as_index=False)["rms_attitude_err_deg"]
                .mean()
            )
            merged = pd.merge(
                sub_a, sub_r, on=["scenario_id", "seed"], suffixes=("_a", "_r")
            ).dropna()
            a_vals = merged["rms_attitude_err_deg_a"].to_numpy(dtype=np.float64)
            r_vals = merged["rms_attitude_err_deg_r"].to_numpy(dtype=np.float64)
            arm_p95 = float(np.percentile(a_vals, 95)) if len(a_vals) else float("nan")
            ref_p95 = float(np.percentile(r_vals, 95)) if len(r_vals) else float("nan")
            arm_loc_pct = 100.0 * float(sdf[sdf["controller_arm"] == arm]["loss_of_control"].mean())
            ref_loc_pct = 100.0 * float(sdf[sdf["controller_arm"] == ref]["loss_of_control"].mean())

            row_dict: dict[str, Any] = {
                "scope": scope_name,
                "arm": arm,
                "reference_arm": ref,
                "n_pairs": cmp_row.n_pairs,
                "arm_mean": float(np.mean(a_vals)) if len(a_vals) else float("nan"),
                "ref_mean": float(np.mean(r_vals)) if len(r_vals) else float("nan"),
                "mean_diff": cmp_row.mean_diff,
                "ci95_low": cmp_row.ci_low,
                "ci95_high": cmp_row.ci_high,
                "arm_median": float(np.median(a_vals)) if len(a_vals) else float("nan"),
                "ref_median": float(np.median(r_vals)) if len(r_vals) else float("nan"),
                "median_diff": cmp_row.median_diff,
                "arm_p95": arm_p95,
                "ref_p95": ref_p95,
                "p95_diff": arm_p95 - ref_p95,
                "arm_loc_pct": arm_loc_pct,
                "ref_loc_pct": ref_loc_pct,
                "win_rate_pct": cmp_row.win_rate_pct,
                "wilcoxon_p": cmp_row.wilcoxon_p,
            }
            is_det_arm = arm in DETERMINISTIC_ARMS
            for ts in train_seeds:
                if is_det_arm:
                    row_dict[f"seed_{ts}_mean_diff"] = cmp_row.mean_diff
                else:
                    s_a = sdf[(sdf["controller_arm"] == arm) & (sdf["train_seed"] == ts)][
                        ["scenario_id", "seed", "rms_attitude_err_deg"]
                    ]
                    s_m = pd.merge(
                        s_a, sub_r, on=["scenario_id", "seed"], suffixes=("_a", "_r")
                    ).dropna()
                    row_dict[f"seed_{ts}_mean_diff"] = (
                        float(
                            (s_m["rms_attitude_err_deg_a"] - s_m["rms_attitude_err_deg_r"]).mean()
                        )
                        if len(s_m)
                        else float("nan")
                    )
            rows.append(row_dict)
    return pd.DataFrame(rows)


def _compute_category_summary(df: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for (cat, arm), adf in df.groupby(["category", "controller_arm"], sort=True):
        rms = adf["rms_attitude_err_deg"].dropna().to_numpy(dtype=np.float64)
        rec = adf.loc[adf["recovered"], "recovery_time_s"].dropna().to_numpy(dtype=np.float64)
        rows.append(
            {
                "category": str(cat),
                "controller_arm": str(arm),
                "n_episodes": int(len(adf)),
                "rms_mean_deg": float(np.mean(rms)) if len(rms) else float("nan"),
                "rms_median_deg": float(np.median(rms)) if len(rms) else float("nan"),
                "rms_p95_deg": float(np.percentile(rms, 95)) if len(rms) else float("nan"),
                "rms_iqr_deg": (
                    float(np.percentile(rms, 75) - np.percentile(rms, 25))
                    if len(rms)
                    else float("nan")
                ),
                "loc_rate_pct": 100.0 * float(adf["loss_of_control"].mean()),
                "recovery_time_median_s": float(np.median(rec)) if len(rec) else float("nan"),
                "effort_mean_nms": float(adf["rw_effort_nms"].mean()),
                "mean_tau_rl_raw_nm": float(adf["mean_tau_rl_raw_nm"].mean()),
                "mean_tau_rl_gated_nm": float(adf["mean_tau_rl_gated_nm"].mean()),
                "mean_rho_alpha": float(adf["mean_rho_alpha"].mean()),
                "frac_rho_alpha_gt_005": float(adf["frac_rho_alpha_gt_005"].mean()),
                "entered_m3_pct": 100.0 * float(adf["entered_m3"].mean()),
                "mean_frac_M3": float(adf["frac_M3"].mean()),
            }
        )
    return pd.DataFrame(rows)


def _sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _check_e003_hash_parity(
    policy_hashes: dict[str, str],
    e003_manifest_path: Path,
) -> dict[str, Any]:
    if not e003_manifest_path.exists():
        return {"available": False, "reason": "manifest_not_found", "path": str(e003_manifest_path)}
    try:
        data = json.loads(e003_manifest_path.read_text(encoding="utf-8"))
        e003_hashes = data.get("policy_hashes", {})
        per_key: dict[str, Any] = {}
        matches = 0
        for key, v3_hash in policy_hashes.items():
            v2_hash = e003_hashes.get(key)
            is_match = v2_hash == v3_hash
            if is_match:
                matches += 1
            per_key[key] = {"v3": v3_hash, "e003": v2_hash, "match": is_match}
        return {
            "available": True,
            "path": str(e003_manifest_path),
            "matched": matches,
            "total": len(policy_hashes),
            "per_policy": per_key,
        }
    except Exception as exc:
        return {"available": False, "reason": repr(exc), "path": str(e003_manifest_path)}


def _write_analysis_and_manifest(
    *,
    out_dir: Path,
    df: pd.DataFrame,
    raw_csv_path: Path,
    train_seeds: list[int],
    exp_cfg_snapshot: dict[str, Any],
    policy_hashes: dict[str, str],
    e003_manifest_path: Path,
    train_times: dict[str, float],
    eval_wall: float,
    total_wall: float,
    run_classification: str,
    run_metadata: dict[str, Any],
    analyze_only: bool,
    source_sim_commit: str | None = None,
    source_sim_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    analysis_dir = out_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    raw_sha256 = _sha256_file(raw_csv_path)

    df_ctrl7 = df[df["category"].isin(CONTROLLABLE7_CATEGORIES)]
    pd.DataFrame([r.to_dict() for r in summarize_arms(df_ctrl7)]).to_csv(
        analysis_dir / "summary_overall_controllable7.csv", index=False
    )
    _compute_category_summary(df).to_csv(analysis_dir / "summary_by_category.csv", index=False)
    pd.DataFrame([r.to_dict() for r in summarize_arms(df_ctrl7, group_col="train_seed")]).to_csv(
        analysis_dir / "summary_by_train_seed.csv", index=False
    )
    _compute_paired_diagnostic_table(df, train_seeds).to_csv(
        analysis_dir / "paired_diagnostic_vs_zero.csv", index=False
    )
    eq_stats = _compute_a7z_vs_a3_equivalence(df)
    (analysis_dir / "a7z_eso_vs_a3_equivalence.json").write_text(
        json.dumps(eq_stats, indent=2), encoding="utf-8"
    )

    m3_audit = (
        df.groupby(["controller_arm", "category"], as_index=False)
        .agg(
            n_episodes=("seed", "count"),
            phys_infeasible_pct=("physically_infeasible", lambda s: 100.0 * float(np.mean(s))),
            infeasibility_detected_pct=(
                "infeasibility_detected",
                lambda s: 100.0 * float(np.mean(s)),
            ),
            entered_m3_pct=("entered_m3", lambda s: 100.0 * float(np.mean(s))),
            mean_frac_M3=("frac_M3", "mean"),
            mean_gate_reject_count=("gate_reject_count", "mean"),
        )
    )
    m3_audit.to_csv(analysis_dir / "m3_false_alarm_audit.csv", index=False)

    res_diag = (
        df.groupby(["controller_arm", "category"], as_index=False)
        .agg(
            n_episodes=("seed", "count"),
            mean_tau_rl_raw_nm=("mean_tau_rl_raw_nm", "mean"),
            p95_tau_rl_raw_nm=("p95_tau_rl_raw_nm", "mean"),
            max_tau_rl_raw_nm=("max_tau_rl_raw_nm", "mean"),
            mean_tau_rl_gated_nm=("mean_tau_rl_gated_nm", "mean"),
            p95_tau_rl_gated_nm=("p95_tau_rl_gated_nm", "mean"),
            max_tau_rl_gated_nm=("max_tau_rl_gated_nm", "mean"),
            steady_mean_tau_rl_gated_nm=("steady_mean_tau_rl_gated_nm", "mean"),
            mean_tau_base_nm=("mean_tau_base_nm", "mean"),
            mean_ratio_rl_to_base=("mean_ratio_rl_to_base", "mean"),
            mean_cos_rl_raw_vs_base=("mean_cos_rl_raw_vs_base", "mean"),
            frac_rl_raw_opposing_base=("frac_rl_raw_opposing_base", "mean"),
            mean_cos_rl_gated_vs_base=("mean_cos_rl_gated_vs_base", "mean"),
            frac_rl_gated_opposing_base=("frac_rl_gated_opposing_base", "mean"),
            mean_rho=("mean_rho", "mean"),
            mean_alpha=("mean_alpha", "mean"),
            mean_rho_alpha=("mean_rho_alpha", "mean"),
            p95_rho_alpha=("p95_rho_alpha", "mean"),
            mean_eff_gain=("mean_eff_gain", "mean"),
            frac_rho_gt_005=("frac_rho_gt_005", "mean"),
            frac_rho_alpha_gt_001=("frac_rho_alpha_gt_001", "mean"),
            frac_rho_alpha_gt_005=("frac_rho_alpha_gt_005", "mean"),
            frac_rho_alpha_gt_010=("frac_rho_alpha_gt_010", "mean"),
            frac_rl_active_1e4=("frac_rl_active_1e4", "mean"),
            frac_rl_active_1e3=("frac_rl_active_1e3", "mean"),
            frac_reject_m3=("frac_reject_m3", "mean"),
            frac_reject_zero_rho=("frac_reject_zero_rho", "mean"),
            frac_reject_zero_alpha=("frac_reject_zero_alpha", "mean"),
        )
    )
    res_diag.to_csv(analysis_dir / "residual_and_gate_diagnostics.csv", index=False)

    e003_parity = _check_e003_hash_parity(policy_hashes, e003_manifest_path)
    manifest: dict[str, Any] = {
        "experiment_id": out_dir.name,
        "registry_id": "E-30",
        "run_classification": run_classification,
        "metric_schema_version": METRIC_SCHEMA_VERSION,
        "backend": "fast_rk4",
        "analyze_only": analyze_only,
        "config": exp_cfg_snapshot,
        "policy_hashes": policy_hashes,
        "e003_hash_parity": e003_parity,
        "raw_episodes_sha256": raw_sha256,
        "train_times_s": train_times,
        "eval_wall_time_s": eval_wall,
        "total_wall_time_s": total_wall,
        "run_metadata": run_metadata,
    }
    if source_sim_commit is not None:
        manifest["source_simulation_git_commit"] = source_sim_commit
    if source_sim_metadata is not None:
        manifest["source_simulation_run_metadata"] = source_sim_metadata
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Run V3-P1 (E-30) RL-contribution diagnostic.")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--spacecraft-config", type=Path, default=SPACECRAFT_YAML)
    parser.add_argument("--train-steps", type=int, default=30_000)
    parser.add_argument("--train-seeds", type=str, default="42,107,211")
    parser.add_argument("--dev-seed-start", type=int, default=200)
    parser.add_argument("--n-dev-seeds", type=int, default=10)
    parser.add_argument("--train-workers", type=int, default=3)
    parser.add_argument("--eval-workers", type=int, default=4)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--analyze-only", action="store_true")
    parser.add_argument("--recorded-eval-wall-s", type=float, default=None)
    parser.add_argument("--source-sim-commit", type=str, default=None)
    parser.add_argument("--allow-dirty", action="store_true")
    parser.add_argument("--e003-manifest", type=Path, default=DEFAULT_E003_MANIFEST)
    args = parser.parse_args()

    train_seeds = [int(s.strip()) for s in args.train_seeds.split(",") if s.strip()]
    if not train_seeds:
        raise ValueError("--train-seeds must contain at least one integer seed.")
    eval_seeds = [args.dev_seed_start + i for i in range(args.n_dev_seeds)]
    if not set(eval_seeds).isdisjoint(FORBIDDEN_E003_SEEDS):
        raise ValueError(
            f"Dev eval seeds {eval_seeds} overlap forbidden E003 seeds "
            f"{sorted(FORBIDDEN_E003_SEEDS)}!"
        )

    sc_cfg = load_spacecraft_config(args.spacecraft_config)
    catalog = build_default_scenario_catalog()
    eval_scenarios: list[ScenarioSpec] = [s for s in catalog.values() if s.split == "test"]
    eval_arms = [
        "A3_strong_classical",
        "A7Z_eso",
        "A7Z_lqr",
        "A7_ccr_v2_eso",
        "A7_ccr_v2_full",
        "Abl_A7_clean_trained",
        "A7R_random_eso",
        "A7R_random_lqr",
    ]
    exp_cfg_snapshot = {
        "experiment_id": args.out_dir.name,
        "train_steps": args.train_steps,
        "train_seeds": train_seeds,
        "dev_eval_seeds": eval_seeds,
        "eval_role": "dev_anchor",
        "eval_arms": eval_arms,
        "eval_scenarios": [s.scenario_id for s in eval_scenarios],
        "spacecraft_config_hash": sc_cfg.raw_hash,
    }
    start_meta = capture_run_metadata(sha256_canonical(exp_cfg_snapshot), cwd=REPO_ROOT)
    if start_meta.git_dirty and not args.allow_dirty:
        print(
            "ERROR: git working tree is dirty and --allow-dirty was not passed (§6.2).",
            file=sys.stderr,
        )
        sys.exit(2)

    out_dir: Path = args.out_dir
    ckpt_root = out_dir / "checkpoints"
    metrics_dir = out_dir / "metrics"
    raw_csv_path = metrics_dir / "raw_episodes.csv"
    train_specs = _make_p1_train_arm_configs()
    t_all = time.perf_counter()

    if args.analyze_only:
        if not raw_csv_path.exists():
            raise FileNotFoundError(f"--analyze-only requires existing {raw_csv_path}")
        policy_hashes: dict[str, str] = {}
        train_times: dict[str, float] = {}
        src_sim_meta: dict[str, Any] | None = None
        for ts in train_seeds:
            for arm_name in train_specs:
                meta_file = ckpt_root / arm_name / f"seed_{ts}" / "policy_meta.json"
                if not meta_file.exists():
                    raise FileNotFoundError(f"Missing checkpoint metadata: {meta_file}")
                meta_json = json.loads(meta_file.read_text(encoding="utf-8"))
                key = f"{arm_name}_seed_{ts}"
                policy_hashes[key] = str(meta_json["weights_sha256"])
                train_times[key] = float(meta_json.get("wall_time_s", 0.0))
                if src_sim_meta is None and isinstance(meta_json.get("run_metadata"), dict):
                    src_sim_meta = meta_json["run_metadata"]

        src_commit = args.source_sim_commit
        if src_commit is None and src_sim_meta is not None:
            raw_commit = src_sim_meta.get("git_commit")
            src_commit = str(raw_commit) if raw_commit is not None else None
        source_clean = bool(args.source_sim_commit) or (
            src_sim_meta is not None and not bool(src_sim_meta.get("git_dirty", True))
        )
        run_classification = "DEV" if source_clean else "DEV_DIRTY"
        eval_wall = (
            float(args.recorded_eval_wall_s) if args.recorded_eval_wall_s is not None else 0.0
        )
        df = pd.read_csv(raw_csv_path)
        manifest = _write_analysis_and_manifest(
            out_dir=out_dir,
            df=df,
            raw_csv_path=raw_csv_path,
            train_seeds=train_seeds,
            exp_cfg_snapshot=exp_cfg_snapshot,
            policy_hashes=policy_hashes,
            e003_manifest_path=args.e003_manifest,
            train_times=train_times,
            eval_wall=eval_wall,
            total_wall=time.perf_counter() - t_all,
            run_classification=run_classification,
            run_metadata=start_meta.to_dict(),
            analyze_only=True,
            source_sim_commit=src_commit,
            source_sim_metadata=src_sim_meta,
        )
        print(
            f"[V3-P1] Analyze-only complete in {manifest['total_wall_time_s']:.2f}s -> {out_dir}",
            flush=True,
        )
        return

    run_classification = "DEV_DIRTY" if start_meta.git_dirty else "DEV"
    out_dir.mkdir(parents=True, exist_ok=True)
    ckpt_root.mkdir(parents=True, exist_ok=True)

    pending_train: list[tuple[str, int, int, int, str, str]] = []
    ckpt_by_tseed: dict[int, dict[str, str]] = {ts: {} for ts in train_seeds}
    policy_hashes = {}
    train_times = {}
    sc_yaml_str = str(args.spacecraft_config)

    for ts in train_seeds:
        for arm_name, spec in train_specs.items():
            cdir = ckpt_root / arm_name / f"seed_{ts}"
            ckpt_by_tseed[ts][arm_name] = str(cdir)
            key = f"{arm_name}_seed_{ts}"
            weights_file = cdir / "policy_weights.npz"
            meta_file = cdir / "policy_meta.json"
            if args.resume and weights_file.exists() and meta_file.exists():
                meta_json = json.loads(meta_file.read_text(encoding="utf-8"))
                policy_hashes[key] = str(meta_json["weights_sha256"])
                train_times[key] = float(meta_json.get("wall_time_s", 0.0))
                print(f"  Reused {key}: hash={policy_hashes[key][:12]}", flush=True)
            else:
                sac_seed = ts + int(spec["sac_seed_offset"])
                pending_train.append(
                    (arm_name, args.train_steps, ts, sac_seed, str(cdir), sc_yaml_str)
                )

    if pending_train:
        n_tw = min(len(pending_train), max(1, args.train_workers))
        print(
            f"[V3-P1] Training {len(pending_train)} policies "
            f"({args.train_steps} steps) with {n_tw} workers...",
            flush=True,
        )
        with concurrent.futures.ProcessPoolExecutor(max_workers=n_tw) as ex:
            for arm_name, ts, w_hash, wt, ep_rets in ex.map(_train_one_policy, pending_train):
                key = f"{arm_name}_seed_{ts}"
                policy_hashes[key] = w_hash
                train_times[key] = wt
                last5 = float(np.mean(ep_rets[-5:])) if ep_rets else float("nan")
                print(
                    f"  Trained {key}: {wt:.1f}s | eps={len(ep_rets)} "
                    f"| last5={last5:.1f} | hash={w_hash[:12]}",
                    flush=True,
                )

    eval_jobs: list[tuple[str, str, int, int, dict[str, str], str]] = []
    for sc in eval_scenarios:
        for arm in eval_arms:
            arm_tseeds = [train_seeds[0]] if arm in DETERMINISTIC_ARMS else train_seeds
            for ts in arm_tseeds:
                ckpts = {} if arm in DETERMINISTIC_ARMS else ckpt_by_tseed[ts]
                for eseed in eval_seeds:
                    eval_jobs.append((arm, sc.scenario_id, eseed, ts, ckpts, sc_yaml_str))

    n_ew = min(len(eval_jobs), max(1, args.eval_workers))
    print(
        f"[V3-P1] Running {len(eval_jobs)} diagnostic episodes with {n_ew} workers...",
        flush=True,
    )
    t_eval = time.perf_counter()
    records: list[dict[str, Any]] = []
    with concurrent.futures.ProcessPoolExecutor(max_workers=n_ew) as ex:
        for rec in ex.map(_eval_worker, eval_jobs):
            records.append(rec)
    eval_wall = time.perf_counter() - t_eval
    print(f"  Evaluated {len(records)} episodes in {eval_wall:.1f}s.", flush=True)

    df = pd.DataFrame(records)
    metrics_dir.mkdir(parents=True, exist_ok=True)
    df.to_csv(raw_csv_path, index=False)

    manifest = _write_analysis_and_manifest(
        out_dir=out_dir,
        df=df,
        raw_csv_path=raw_csv_path,
        train_seeds=train_seeds,
        exp_cfg_snapshot=exp_cfg_snapshot,
        policy_hashes=policy_hashes,
        e003_manifest_path=args.e003_manifest,
        train_times=train_times,
        eval_wall=eval_wall,
        total_wall=time.perf_counter() - t_all,
        run_classification=run_classification,
        run_metadata=start_meta.to_dict(),
        analyze_only=False,
    )
    print(f"[V3-P1] Complete in {manifest['total_wall_time_s']:.1f}s -> {out_dir}", flush=True)


if __name__ == "__main__":
    main()
