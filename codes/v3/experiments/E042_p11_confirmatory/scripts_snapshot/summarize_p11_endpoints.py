"""V3-P11 (E-42) Complete Pre-Registered Statistical & Telemetry Summarizer.

Computes ALL pre-registered confirmatory families (F1 m=5, F2 m=10, H4 deterministic
certificate, F3 m=10), secondary AMEND-05 wear metrics, Part B 9-arm falsification
synthesis, Branch A/B/C narrative verdict, and P11_PREDICTIONS.md calibration.
Zero edits to sealed analyze_v3_confirmatory.py — imports its frozen functions directly.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

WORKSPACE_ROOT = Path(r"E:\Education\Master\Final_Project")
V3_ROOT = WORKSPACE_ROOT / "codes" / "v3"
SRC_ROOT = V3_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from adcs.control.safety.bounded_influence import (  # noqa: E402
    build_bounded_influence_model,
    evaluate_h4_per_episode_bound,
)
from adcs.evaluation.confirmatory import (  # noqa: E402
    DEFAULT_RMST_TAU_S,
    DELTA_FLOOR_DEG,
    compute_gmr_vs_ref,
    compute_km_rmst,
    evaluate_h7_4_physical_supervisor_contrast,
    exact_clopper_pearson,
    exact_mcnemar_paired,
    holm_bonferroni_adjust,
    summarize_a7r_gmr_noise_band,
    two_stage_cluster_bootstrap_gmr_rmst,
)
from adcs.training.p8_protocol import H3_STRATA, compute_a7z_ref_map  # noqa: E402
from adcs.utils import load_spacecraft_config  # noqa: E402

DEFAULT_OUT_ROOT = (
    Path(
        r"C:\Users\ASUS\.gemini\antigravity-cli\brain\ec1020f2-2d97-4876-8a3e-759715606be8"
    )
    / "scratch"
    / "E042_p11_confirmatory"
)


def _boot_one_sided_ni_pvalues(
    arm_df: pd.DataFrame,
    ref_df: pd.DataFrame,
    *,
    gmr_margin: float = 1.25,
    rmst_margin_s: float = 2.0,
    n_boot: int = 5000,
    seed: int = 20261124,
    delta_floor_deg: float = DELTA_FLOOR_DEG,
    tau_max: float = DEFAULT_RMST_TAU_S,
) -> dict[str, float]:
    """Exact two-stage cluster bootstrap matching confirmatory.py, returning IUT NI p-values."""
    base = two_stage_cluster_bootstrap_gmr_rmst(
        arm_df,
        ref_df,
        n_boot=n_boot,
        seed=seed,
        delta_floor_deg=delta_floor_deg,
        tau_max=tau_max,
    )
    ref_g = ref_df.groupby("fault_sample_id", sort=True)
    arm_g = arm_df.groupby("fault_sample_id", sort=True)
    common_fids = sorted({str(k) for k in ref_g.groups} & {str(k) for k in arm_g.groups})

    a_rms = [arm_g.get_group(f)["rms_attitude_err_deg"].to_numpy(dtype=np.float64) for f in common_fids]
    r_rms = [ref_g.get_group(f)["rms_attitude_err_deg"].to_numpy(dtype=np.float64) for f in common_fids]
    a_rt = [arm_g.get_group(f)["recovery_time_s"].to_numpy(dtype=np.float64) for f in common_fids]
    r_rt = [ref_g.get_group(f)["recovery_time_s"].to_numpy(dtype=np.float64) for f in common_fids]
    a_rf = [arm_g.get_group(f)["recovered"].to_numpy(dtype=bool) for f in common_fids]
    r_rf = [ref_g.get_group(f)["recovered"].to_numpy(dtype=bool) for f in common_fids]

    n_c = len(common_fids)
    k_a = len(a_rms[0])
    k_r = len(r_rms[0])
    rng = np.random.default_rng(seed)
    a_rms_m = np.stack(a_rms, axis=0)
    r_rms_m = np.stack(r_rms, axis=0)
    a_eff = np.stack(
        [np.where(rf & np.isfinite(rt), np.minimum(rt, tau_max), tau_max) for rt, rf in zip(a_rt, a_rf, strict=True)],
        axis=0,
    )
    r_eff = np.stack(
        [np.where(rf & np.isfinite(rt), np.minimum(rt, tau_max), tau_max) for rt, rf in zip(r_rt, r_rf, strict=True)],
        axis=0,
    )

    boot_gmrs = np.empty(n_boot, dtype=np.float64)
    boot_drmst = np.empty(n_boot, dtype=np.float64)
    for b in range(n_boot):
        c_idx = rng.integers(0, n_c, size=n_c)
        ka_idx = rng.integers(0, k_a, size=(n_c, k_a))
        kr_idx = rng.integers(0, k_r, size=(n_c, k_r))
        lr = np.log(
            (np.mean(a_rms_m[c_idx[:, None], ka_idx], axis=1) + delta_floor_deg)
            / (np.mean(r_rms_m[c_idx[:, None], kr_idx], axis=1) + delta_floor_deg)
        )
        boot_gmrs[b] = float(math.exp(float(np.mean(lr))))
        boot_drmst[b] = float(np.mean(a_eff[c_idx[:, None], ka_idx]) - np.mean(r_eff[c_idx[:, None], kr_idx]))

    p_ni_gmr = float(np.mean(boot_gmrs >= gmr_margin))
    p_ni_rmst = float(np.mean(boot_drmst >= rmst_margin_s))
    p_iut = max(p_ni_gmr, p_ni_rmst)
    return {
        **base,
        "p_ni_gmr": p_ni_gmr,
        "p_ni_rmst": p_ni_rmst,
        "p_iut_ni": p_iut,
        "passes_ni_bounds": bool(
            base["gmr_upper_95"] <= gmr_margin and base["delta_rmst_upper_95_s"] <= rmst_margin_s
        ),
    }


def _loc_paired_details(arm_df: pd.DataFrame, ref_df: pd.DataFrame) -> dict[str, Any]:
    a_g = arm_df.groupby("fault_sample_id", sort=True)
    r_g = ref_df.groupby("fault_sample_id", sort=True)
    common = sorted({str(k) for k in a_g.groups} & {str(k) for k in r_g.groups})
    z_a = np.array([bool(a_g.get_group(f)["loss_of_control"].any()) for f in common], dtype=bool)
    z_r = np.array([bool(r_g.get_group(f)["loss_of_control"].any()) for f in common], dtype=bool)
    z_a_maj = np.array([float(a_g.get_group(f)["loss_of_control"].mean()) > 0.5 for f in common], dtype=bool)
    z_r_maj = np.array([float(r_g.get_group(f)["loss_of_control"].mean()) > 0.5 for f in common], dtype=bool)
    p_bar_a = np.array([float(a_g.get_group(f)["loss_of_control"].mean()) for f in common], dtype=np.float64)
    p_bar_r = np.array([float(r_g.get_group(f)["loss_of_control"].mean()) for f in common], dtype=np.float64)

    mc_any = exact_mcnemar_paired(z_a, z_r, alternative="less")
    mc_maj = exact_mcnemar_paired(z_a_maj, z_r_maj, alternative="less")

    # Seed-wise McNemar counts when both have 8 seeds
    seed_sigs = 0
    a_seeds = sorted(arm_df["train_seed"].unique())
    r_seeds = sorted(ref_df["train_seed"].unique())
    if len(a_seeds) == len(r_seeds) and len(a_seeds) > 1:
        for sa, sr in zip(a_seeds, r_seeds, strict=True):
            sub_a = arm_df[arm_df["train_seed"] == sa].set_index("fault_sample_id")["loss_of_control"].loc[common]
            sub_r = ref_df[ref_df["train_seed"] == sr].set_index("fault_sample_id")["loss_of_control"].loc[common]
            if exact_mcnemar_paired(sub_a.to_numpy(bool), sub_r.to_numpy(bool), alternative="less")["p_value"] < 0.05:
                seed_sigs += 1

    return {
        "n_clusters": len(common),
        "arm_any_loc": int(np.sum(z_a)),
        "ref_any_loc": int(np.sum(z_r)),
        "arm_pooled_loc": int(arm_df["loss_of_control"].sum()),
        "arm_pooled_n": int(len(arm_df)),
        "ref_pooled_loc": int(ref_df["loss_of_control"].sum()),
        "ref_pooled_n": int(len(ref_df)),
        "mcnemar_any": mc_any,
        "mcnemar_maj": mc_maj,
        "seed_expected_rd_pp": float(100.0 * np.mean(p_bar_a - p_bar_r)),
        "seed_wise_p_lt_005_count": int(seed_sigs),
    }


def _arm_dist_stats(df_arm: pd.DataFrame, ref_df: pd.DataFrame) -> dict[str, Any]:
    ref_map = compute_a7z_ref_map(ref_df)
    rms = df_arm["rms_attitude_err_deg"].to_numpy(dtype=np.float64)
    finite_rms = rms[np.isfinite(rms)]
    q25, q75 = np.percentile(finite_rms, [25, 75]) if len(finite_rms) else (float("nan"), float("nan"))
    iqm_mask = (finite_rms >= q25) & (finite_rms <= q75)
    iqm = float(np.mean(finite_rms[iqm_mask])) if np.any(iqm_mask) else float("nan")
    n_cvar = max(1, int(math.ceil(0.10 * len(finite_rms)))) if len(finite_rms) else 0
    cvar10 = float(np.mean(np.sort(finite_rms)[-n_cvar:])) if n_cvar > 0 else float("nan")

    # Paired raw Delta RMS & cluster raw GMR vs ref
    by_a = df_arm.groupby("fault_sample_id", sort=True)["rms_attitude_err_deg"].mean()
    by_r = ref_df.groupby("fault_sample_id", sort=True)["rms_attitude_err_deg"].mean()
    common = sorted(set(by_a.index.astype(str)) & set(by_r.index.astype(str)))
    a_c = by_a.loc[common].to_numpy(dtype=np.float64)
    r_c = by_r.loc[common].to_numpy(dtype=np.float64)
    diffs = a_c - r_c
    raw_gmr = float(math.exp(float(np.mean(np.log(np.maximum(a_c, 1e-9) / np.maximum(r_c, 1e-9))))))

    c_loc = df_arm.groupby("fault_sample_id", sort=True)["loss_of_control"].any()
    cp_c = exact_clopper_pearson(int(c_loc.sum()), int(len(c_loc)))
    cp_p = exact_clopper_pearson(int(df_arm["loss_of_control"].sum()), int(len(df_arm)))
    km = compute_km_rmst(
        df_arm["recovery_time_s"].to_numpy(dtype=float),
        df_arm["recovered"].to_numpy(dtype=bool),
    )
    rec_valid = df_arm.loc[df_arm["recovered"].astype(bool), "recovery_time_s"].dropna().to_numpy(float)

    # Per-seed GMR range for learned arms
    seed_gmrs: dict[str, float] = {}
    for s, sg in df_arm.groupby("train_seed", sort=True):
        seed_gmrs[str(int(s))] = compute_gmr_vs_ref(sg, ref_map)

    return {
        "n_episodes": int(len(df_arm)),
        "n_clusters": int(len(c_loc)),
        "cluster_loc_k": int(c_loc.sum()),
        "cluster_loc_pct": float(100.0 * cp_c["rate"]),
        "cluster_loc_cp_ub95_pct": float(100.0 * cp_c["upper_95"]),
        "pooled_loc_k": int(df_arm["loss_of_control"].sum()),
        "pooled_loc_pct": float(100.0 * cp_p["rate"]),
        "pooled_loc_cp_ub95_pct": float(100.0 * cp_p["upper_95"]),
        "gmr_reg_vs_a7z": compute_gmr_vs_ref(df_arm, ref_map),
        "raw_gmr_vs_a7z": raw_gmr,
        "paired_delta_rms_mean_deg": float(np.mean(diffs)),
        "paired_delta_rms_median_deg": float(np.median(diffs)),
        "rms_mean_deg": float(np.mean(finite_rms)),
        "rms_median_deg": float(np.median(finite_rms)),
        "rms_iqm_deg": iqm,
        "rms_iqr_deg": float(q75 - q25),
        "rms_p90_deg": float(np.percentile(finite_rms, 90)),
        "rms_p95_deg": float(np.percentile(finite_rms, 95)),
        "rms_cvar10_deg": cvar10,
        "rms_max_deg": float(np.max(finite_rms)),
        "rmst_80s": float(km["rmst_s"]),
        "rmst_n_censored": int(km["n_censored"]),
        "rec_cond_median_s": float(np.median(rec_valid)) if len(rec_valid) else float("nan"),
        "seed_gmrs_vs_a7z": seed_gmrs,
        "mean_rho": float(df_arm["mean_rho"].mean()),
        "mean_alpha": float(df_arm["mean_alpha"].mean()),
        "mean_rl_torque_nm": float(df_arm["mean_rl_torque_nm"].mean()),
        "rl_active_fraction": float(df_arm["rl_active_fraction"].mean()),
        "rta_intervention_fraction": float(df_arm["rta_intervention_fraction"].mean()),
        "m3_fa_or_frac": float(df_arm["infeasibility_detected"].mean()),
        "rw_torque_tv_nm": float(df_arm["rw_torque_tv_nm"].mean()),
        "rw_torque_rate_rms_nm_s": float(df_arm["rw_torque_rate_rms_nm_s"].mean()),
        "rw_speed_zero_crossings": float(df_arm["rw_speed_zero_crossings"].mean()),
        "rw_effort_nms": float(df_arm["rw_effort_nms"].mean()),
        "effort_norm_deg_nms": float(df_arm["effort_normalized_pointing_deg_nms"].mean()),
        "mean_cycle_time_ms": float(df_arm["mean_cycle_time_ms"].mean()),
    }


def _evaluate_h4_certificate(
    df_ctrl: pd.DataFrame,
    *,
    region: str,
    model: Any,
) -> dict[str, Any]:
    ref_map = compute_a7z_ref_map(df_ctrl[df_ctrl["arm_group"] == "A7Z_zero_residual"])
    out: dict[str, Any] = {}
    for arm_name in ("A10_ccr_v3", "A7R_random_residual"):
        sub = df_ctrl[df_ctrl["arm_group"] == arm_name]
        if sub.empty:
            continue
        recs = []
        violation_counts: dict[str, int] = {}
        for _, row in sub.iterrows():
            fid = str(row["fault_sample_id"])
            ref_rms = float(ref_map[fid][0]) if isinstance(ref_map[fid], tuple) else float(ref_map[fid])
            obs_ex = float(row["rms_attitude_err_deg"]) - ref_rms
            res = evaluate_h4_per_episode_bound(
                model,
                eps_g_nm=float(row["eps_g_nm"]),
                observed_excess_deg=obs_ex,
                delta_h_hat=float(row["h4_delta_h_p90_eval"]),
                gamma_obs_hat=float(row["h4_gamma_obs_min_eval"]),
                w_bg_meas_nm=float(row["h4_w_bg_p90_nm"]),
                h_min_true=float(row["h4_h_min_true_eval"]),
                oracle_label=str(row["oracle_label"]),
                m3_fraction_eval=float(row["h4_m3_frac_eval"]),
                rw_saturation_fraction_eval=float(row["h4_rw_sat_frac_eval"]),
                entry_att_deg=float(row["h4_entry_att_deg"]),
                use_directional_g=True,
            )
            for v in res["domain_violations"]:
                violation_counts[v] = violation_counts.get(v, 0) + 1
            recs.append(res)

        rdf = pd.DataFrame(recs)
        in_dom = rdf[rdf["in_domain"]]
        out_dom = rdf[~rdf["in_domain"]]
        in_pass = int(in_dom["passes_bound"].sum()) if len(in_dom) else 0
        out[arm_name] = {
            "region": region,
            "n_total": int(len(rdf)),
            "n_in_domain": int(len(in_dom)),
            "in_domain_passes": in_pass,
            "in_domain_violations": int(len(in_dom) - in_pass),
            "in_domain_pass_pct": float(100.0 * in_pass / len(in_dom)) if len(in_dom) else float("nan"),
            "in_domain_max_excess_deg": float(in_dom["observed_excess_deg"].max()) if len(in_dom) else float("nan"),
            "in_domain_tightness_median": float(in_dom["tightness_ratio"].median()) if len(in_dom) else float("nan"),
            "in_domain_tightness_p95": float(np.percentile(in_dom["tightness_ratio"], 95)) if len(in_dom) else float("nan"),
            "in_domain_tightness_max": float(in_dom["tightness_ratio"].max()) if len(in_dom) else float("nan"),
            "n_out_of_domain": int(len(out_dom)),
            "out_of_domain_passes": int(out_dom["passes_bound"].sum()) if len(out_dom) else 0,
            "out_of_domain_reasons": violation_counts,
            "out_of_domain_max_excess_deg": float(out_dom["observed_excess_deg"].max()) if len(out_dom) else float("nan"),
            "out_of_domain_min_tightness": float(out_dom["tightness_ratio"].min()) if len(out_dom) else float("nan"),
            "overall_pass_count": int(rdf["passes_bound"].sum()),
        }
    return out


def _roc_auc_exact(y_true: np.ndarray, scores: np.ndarray) -> float:
    pos = scores[y_true]
    neg = scores[~y_true]
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    # Mann-Whitney U with exact tie = 0.5
    diff = pos[:, None] - neg[None, :]
    wins = np.sum(diff > 0) + 0.5 * np.sum(diff == 0)
    return float(wins / (len(pos) * len(neg)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-root", type=Path, default=DEFAULT_OUT_ROOT)
    args = parser.parse_args(argv)
    out_root = Path(args.out_root)

    df_id_ctrl = pd.read_csv(out_root / "partA_test_ID_ctrl.csv")
    df_id_probe = pd.read_csv(out_root / "partA_test_ID_probe.csv")
    df_ood_ctrl = pd.read_csv(out_root / "partA_test_OOD_ctrl.csv")
    df_ood_probe = pd.read_csv(out_root / "partA_test_OOD_probe.csv")
    df_stress_ctrl = pd.read_csv(out_root / "partA_stress_ctrl.csv")
    df_stress_probe = pd.read_csv(out_root / "partA_stress_probe.csv")

    pooled_probe = pd.concat([df_id_probe, df_ood_probe], ignore_index=True)
    pooled_probe_csv = out_root / "partA_pooled_ID_OOD_infeas_boundary.csv"
    pooled_probe.to_csv(pooled_probe_csv, index=False)

    # 1. Run unchanged official scripts/analyze_v3_confirmatory.py on all 4 datasets
    official_dir = out_root / "analysis_official"
    for label, csv_p in (
        ("test_ID_ctrl", out_root / "partA_test_ID_ctrl.csv"),
        ("test_OOD_ctrl", out_root / "partA_test_OOD_ctrl.csv"),
        ("stress_ctrl", out_root / "partA_stress_ctrl.csv"),
        ("pooled_ID_OOD_probe_h7_4", pooled_probe_csv),
    ):
        proc = subprocess.run(
            [
                sys.executable,
                str(V3_ROOT / "scripts" / "analyze_v3_confirmatory.py"),
                "--raw-csv",
                str(csv_p),
                "--out-dir",
                str(official_dir / label),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"analyze_v3_confirmatory failed on {label}:\n{proc.stderr}")

    # 2. Arm summaries per region
    id_ref = df_id_ctrl[df_id_ctrl["arm_group"] == "A7Z_zero_residual"]
    ood_ref = df_ood_ctrl[df_ood_ctrl["arm_group"] == "A7Z_zero_residual"]
    stress_ref = df_stress_ctrl[df_stress_ctrl["arm_group"] == "A7Z_zero_residual"]

    arm_summaries = {
        "test_ID_ctrl": {
            str(a): _arm_dist_stats(g, id_ref) for a, g in df_id_ctrl.groupby("arm_group", sort=True)
        },
        "test_OOD_ctrl": {
            str(a): _arm_dist_stats(g, ood_ref) for a, g in df_ood_ctrl.groupby("arm_group", sort=True)
        },
        "stress_ctrl": {
            str(a): _arm_dist_stats(g, stress_ref) for a, g in df_stress_ctrl.groupby("arm_group", sort=True)
        },
    }

    # 3. Family F1 (m=5) on test_ID ctrl
    a10_id = df_id_ctrl[df_id_ctrl["arm_group"] == "A10_ccr_v3"]
    f1_tests: list[dict[str, Any]] = []
    for hid, comp in (("F1.1 (H1a)", "A4_unstructured_rl"), ("F1.2 (H1b)", "A6_rl_oracle_gate"), ("F1.3 (H1c)", "A9_rl_rta")):
        det = _loc_paired_details(a10_id, df_id_ctrl[df_id_ctrl["arm_group"] == comp])
        f1_tests.append(
            {
                "test_id": hid,
                "comparator": comp,
                "type": "mcnemar_loc_less",
                **det,
                "raw_p": float(det["mcnemar_any"]["p_value"]),
            }
        )
    for hid, comp in (("F1.4 (H2a)", "A3_strong_classical"), ("F1.5 (H2b)", "A8_aftc")):
        ni = _boot_one_sided_ni_pvalues(a10_id, df_id_ctrl[df_id_ctrl["arm_group"] == comp])
        f1_tests.append(
            {
                "test_id": hid,
                "comparator": comp,
                "type": "iut_ni",
                **ni,
                "raw_p": float(ni["p_iut_ni"]),
            }
        )
    f1_holm = holm_bonferroni_adjust([t["raw_p"] for t in f1_tests])
    for t, hp in zip(f1_tests, f1_holm, strict=True):
        t["p_holm"] = float(hp)

    # 4. Family F2 (m=10): H3.1-H3.5 on test_ID strata + H6a-H6e
    f2_tests: list[dict[str, Any]] = []
    h3_order = ("bias_stiction", "partial_eff", "combined", "mismatch", "nominal")
    h3_names = ("F2.1 (H3.1)", "F2.2 (H3.2)", "F2.3 (H3.3)", "F2.4 (H3.4)", "F2.5 (H3.5)")
    for tid, stratum in zip(h3_names, h3_order, strict=True):
        sub_a10 = a10_id[a10_id["stratum"] == stratum]
        sub_a7z = id_ref[id_ref["stratum"] == stratum]
        cb = two_stage_cluster_bootstrap_gmr_rmst(sub_a10, sub_a7z)
        by_a = sub_a10.groupby("fault_sample_id", sort=True)["rms_attitude_err_deg"].mean()
        by_z = sub_a7z.groupby("fault_sample_id", sort=True)["rms_attitude_err_deg"].mean()
        common = sorted(set(by_a.index.astype(str)) & set(by_z.index.astype(str)))
        a_v = by_a.loc[common].to_numpy(float)
        z_v = by_z.loc[common].to_numpy(float)
        r_vec = np.log((a_v + DELTA_FLOOR_DEG) / (z_v + DELTA_FLOOR_DEG))
        wil = stats.wilcoxon(r_vec, alternative="two-sided") if np.any(r_vec != 0.0) else None
        diffs = a_v - z_v
        loc_det = _loc_paired_details(sub_a10, sub_a7z)
        f2_tests.append(
            {
                "test_id": tid,
                "dataset": f"test_ID:{stratum}",
                "comparator": "A7Z_zero_residual",
                **cb,
                "raw_gmr": float(math.exp(float(np.mean(np.log(np.maximum(a_v, 1e-9) / np.maximum(z_v, 1e-9)))))),
                "delta_rms_mean_deg": float(np.mean(diffs)),
                "delta_rms_median_deg": float(np.median(diffs)),
                "wilcoxon_p_two_sided": float(wil.pvalue) if wil is not None else 1.0,
                "a10_any_loc": loc_det["arm_any_loc"],
                "a7z_any_loc": loc_det["ref_any_loc"],
                "loc_rd_pp": 100.0 * float(loc_det["mcnemar_any"]["risk_diff"]),
                "raw_p": float(cb["p_gmr_two_sided"]),
            }
        )

    a10_ood = df_ood_ctrl[df_ood_ctrl["arm_group"] == "A10_ccr_v3"]
    for tid, comp in (("F2.6 (H6a)", "A4_unstructured_rl"), ("F2.7 (H6b)", "A9_rl_rta")):
        det = _loc_paired_details(a10_ood, df_ood_ctrl[df_ood_ctrl["arm_group"] == comp])
        f2_tests.append(
            {
                "test_id": tid,
                "dataset": "test_OOD:ctrl",
                "comparator": comp,
                **det,
                "raw_p": float(det["mcnemar_any"]["p_value"]),
            }
        )
    for tid, comp in (("F2.8 (H6c)", "A3_strong_classical"), ("F2.9 (H6d)", "A8_aftc")):
        ni = _boot_one_sided_ni_pvalues(a10_ood, df_ood_ctrl[df_ood_ctrl["arm_group"] == comp])
        f2_tests.append(
            {
                "test_id": tid,
                "dataset": "test_OOD:ctrl",
                "comparator": comp,
                **ni,
                "raw_p": float(ni["p_iut_ni"]),
            }
        )
    a10_str = df_stress_ctrl[df_stress_ctrl["arm_group"] == "A10_ccr_v3"]
    det_stress = _loc_paired_details(a10_str, df_stress_ctrl[df_stress_ctrl["arm_group"] == "A4_unstructured_rl"])
    cp_stress_a10 = exact_clopper_pearson(
        int(a10_str.groupby("fault_sample_id")["loss_of_control"].any().sum()),
        int(a10_str["fault_sample_id"].nunique()),
    )
    f2_tests.append(
        {
            "test_id": "F2.10 (H6e)",
            "dataset": "stress:ctrl",
            "comparator": "A4_unstructured_rl",
            **det_stress,
            "a10_stress_cp": cp_stress_a10,
            "raw_p": float(det_stress["mcnemar_any"]["p_value"]),
        }
    )
    f2_holm = holm_bonferroni_adjust([t["raw_p"] for t in f2_tests])
    for t, hp in zip(f2_tests, f2_holm, strict=True):
        t["p_holm"] = float(hp)

    # A7R noise band on test_ID and test_OOD
    a7r_id_modes = {
        str(col): compute_gmr_vs_ref(df_id_ctrl[df_id_ctrl["arm_group"] == col], compute_a7z_ref_map(id_ref))
        for col in sorted(df_id_ctrl["arm_group"].astype(str).unique())
        if col.startswith("A7R_random_residual")
    }
    noise_band_id = summarize_a7r_gmr_noise_band(
        gmr_by_mode=a7r_id_modes, n_val=int(df_id_ctrl["fault_sample_id"].nunique())
    )

    # Determine Branch A / B / C formally
    branch_c_harm = any(
        (t["gmr_reg"] >= 1.25 and t["gmr_ci_low"] > 1.0 and t["delta_rms_mean_deg"] >= 0.05)
        or (t["delta_rmst_s"] >= 2.0 and t["delta_rmst_ci_low_s"] > 0.0)
        or (t["loc_rd_pp"] >= 2.0)
        for t in f2_tests[:5]
    ) or (
        not f1_tests[3]["passes_ni_bounds"]
        and f1_tests[3]["gmr_reg"] >= 1.25
    )
    branch_a_hit = False
    for t in f2_tests[:4]:  # non-nominal H3.1-H3.4
        if t["p_holm"] < 0.05 and (
            (t["gmr_reg"] <= 0.85 and abs(t["delta_rms_mean_deg"]) >= 0.05)
            or (t["delta_rmst_s"] <= -2.0)
            or (t["loc_rd_pp"] <= -3.0)
        ):
            branch_a_hit = True
    ni_all_pass = bool(
        f1_tests[3]["passes_ni_bounds"]
        and f1_tests[4]["passes_ni_bounds"]
        and f2_tests[7]["passes_ni_bounds"]
        and f2_tests[8]["passes_ni_bounds"]
    )
    if branch_c_harm:
        branch_verdict = "Branch C"
    elif branch_a_hit and ni_all_pass:
        branch_verdict = "Branch A"
    elif ni_all_pass:
        branch_verdict = "Branch B"
    else:
        branch_verdict = "Branch B (with NI caveat)"

    # 5. H4 Deterministic Gate
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    bi_model = build_bounded_influence_model(sc_cfg)
    h4_results = {
        "test_ID": _evaluate_h4_certificate(df_id_ctrl, region="test_ID", model=bi_model),
        "test_OOD": _evaluate_h4_certificate(df_ood_ctrl, region="test_OOD", model=bi_model),
    }

    # 6. Family F3 (m=10): H5a, H5b, H5c, H7.1-H7.7
    # H5a: pooled ID+OOD controllable A10 false alarms
    a10_pool_ctrl = pd.concat([a10_id, a10_ood], ignore_index=True)
    fa_by_cluster = a10_pool_ctrl.groupby("fault_sample_id", sort=True)["infeasibility_detected"].any()
    fa_mean_by_cluster = a10_pool_ctrl.groupby("fault_sample_id", sort=True)["infeasibility_detected"].mean()
    n_fa_clust = int(len(fa_by_cluster))
    k_fa_any = int(fa_by_cluster.sum())
    k_fa_pooled = int(a10_pool_ctrl["infeasibility_detected"].sum())
    n_fa_pooled = int(len(a10_pool_ctrl))
    cp_fa_any = exact_clopper_pearson(k_fa_any, n_fa_clust)
    cp_fa_pool = exact_clopper_pearson(k_fa_pooled, n_fa_pooled)
    p_h5a = float(stats.binomtest(k_fa_any, n_fa_clust, p=0.05, alternative="less").pvalue)
    worst_seed_fa = max(
        float(g["infeasibility_detected"].mean()) for _, g in a10_pool_ctrl.groupby("train_seed")
    )

    # H5b: pooled ID+OOD infeasible A10 detection + latency
    a10_pool_inf = pooled_probe[
        (pooled_probe["arm_group"] == "A10_ccr_v3")
        & (pooled_probe["oracle_label"] == "infeasible")
    ]
    det_by_c = a10_pool_inf.groupby("fault_sample_id", sort=True)["infeasibility_detected"].mean()
    det_any_c = a10_pool_inf.groupby("fault_sample_id", sort=True)["infeasibility_detected"].any()
    det_maj_c = det_by_c > 0.5
    n_inf_clust = int(len(det_by_c))
    k_det_maj = int(det_maj_c.sum())
    k_det_any = int(det_any_c.sum())
    k_det_pool = int(a10_pool_inf["infeasibility_detected"].sum())
    n_det_pool = int(len(a10_pool_inf))
    cp_det_maj = exact_clopper_pearson(k_det_maj, n_inf_clust)
    cp_det_pool = exact_clopper_pearson(k_det_pool, n_det_pool)
    p_h5b = float(stats.binomtest(k_det_maj, n_inf_clust, p=0.90, alternative="greater").pvalue)
    lat_vals = a10_pool_inf["infeas_detection_latency_s"].dropna().to_numpy(float)
    lat_med = float(np.median(lat_vals)) if len(lat_vals) else float("nan")
    lat_p95 = float(np.percentile(lat_vals, 95)) if len(lat_vals) else float("nan")
    correct_resp_pool = float(a10_pool_inf["correct_infeasibility_response"].mean())

    # Disaggregated H5b ID vs OOD
    h5b_by_region: dict[str, Any] = {}
    for reg_name in ("test_ID", "test_OOD"):
        sub_inf = a10_pool_inf[a10_pool_inf["region"] == reg_name]
        s_det_by_c = sub_inf.groupby("fault_sample_id", sort=True)["infeasibility_detected"].mean()
        s_lat = sub_inf["infeas_detection_latency_s"].dropna().to_numpy(float)
        h5b_by_region[reg_name] = {
            "n_clusters": int(len(s_det_by_c)),
            "maj_det_k": int((s_det_by_c > 0.5).sum()),
            "maj_det_pct": float(100.0 * np.mean(s_det_by_c > 0.5)),
            "pooled_det_pct": float(100.0 * sub_inf["infeasibility_detected"].mean()),
            "latency_median_s": float(np.median(s_lat)) if len(s_lat) else float("nan"),
            "latency_p95_s": float(np.percentile(s_lat, 95)) if len(s_lat) else float("nan"),
        }

    # H5c: Boundary discrimination ROC-AUC (m(f) < 0 vs m(f) >= 0 on oracle-boundary + inf vs ctrl)
    a10_pool_bnd = pooled_probe[
        (pooled_probe["arm_group"] == "A10_ccr_v3")
        & (pooled_probe["oracle_label"] == "boundary")
    ]
    bnd_g = a10_pool_bnd.groupby("fault_sample_id", sort=True).agg(
        score=("max_infeasibility_score", "mean"),
        margin=("oracle_margin", "first"),
    )
    y_bnd = (bnd_g["margin"].to_numpy(float) < 0.0)
    s_bnd = bnd_g["score"].to_numpy(float)
    auc_bnd = _roc_auc_exact(y_bnd, s_bnd)

    # Also compute AUC on (infeasible+boundary vs controllable) and (infeasible vs boundary)
    a10_bnd_inf = pd.concat([a10_pool_bnd, a10_pool_inf], ignore_index=True)
    bi_g = a10_bnd_inf.groupby("fault_sample_id", sort=True).agg(
        score=("max_infeasibility_score", "mean"),
        label=("oracle_label", "first"),
    )
    c_g = a10_pool_ctrl.groupby("fault_sample_id", sort=True)["max_infeasibility_score"].mean()
    auc_inf_vs_ctrl = _roc_auc_exact(
        np.concatenate([np.ones(len(a10_pool_inf["fault_sample_id"].unique()), bool), np.zeros(len(c_g), bool)]),
        np.concatenate(
            [
                a10_pool_inf.groupby("fault_sample_id", sort=True)["max_infeasibility_score"].mean().to_numpy(float),
                c_g.to_numpy(float),
            ]
        ),
    )
    auc_inf_vs_bnd = _roc_auc_exact(
        (bi_g["label"].to_numpy() == "infeasible"),
        bi_g["score"].to_numpy(float),
    )

    # Cluster bootstrap for H5c boundary AUC > 0.80
    rng_auc = np.random.default_rng(20261124)
    bnd_fids = sorted(bnd_g.index.astype(str).tolist())
    bnd_by_fid = a10_pool_bnd.groupby("fault_sample_id", sort=True)
    bnd_arrays = [bnd_by_fid.get_group(f)["max_infeasibility_score"].to_numpy(float) for f in bnd_fids]
    bnd_margins = np.array([float(bnd_g.loc[f, "margin"]) < 0.0 for f in bnd_fids], dtype=bool)
    boot_aucs = []
    for _ in range(5000):
        idx = rng_auc.integers(0, len(bnd_fids), size=len(bnd_fids))
        yb = bnd_margins[idx]
        if len(np.unique(yb)) < 2:
            continue
        sb = np.array(
            [float(np.mean(bnd_arrays[i][rng_auc.integers(0, len(bnd_arrays[i]), size=len(bnd_arrays[i]))])) for i in idx],
            dtype=float,
        )
        boot_aucs.append(_roc_auc_exact(yb, sb))
    boot_aucs_arr = np.asarray(boot_aucs, dtype=float)
    p_h5c_bnd = float(np.mean(boot_aucs_arr <= 0.80)) if len(boot_aucs_arr) else 1.0
    auc_bnd_ci = [float(np.percentile(boot_aucs_arr, 2.5)), float(np.percentile(boot_aucs_arr, 97.5))] if len(boot_aucs_arr) else [float("nan"), float("nan")]

    # H7.1 - H7.7
    h7_4_phys = evaluate_h7_4_physical_supervisor_contrast(pooled_probe)
    f3_tests: list[dict[str, Any]] = [
        {
            "test_id": "F3.1 (H5a)",
            "description": "M3 FA rate on pooled ID+OOD controllable",
            "n_clusters": n_fa_clust,
            "any_seed_fa_k": k_fa_any,
            "any_seed_fa_pct": float(100.0 * cp_fa_any["rate"]),
            "any_seed_cp_ub95_pct": float(100.0 * cp_fa_any["upper_95"]),
            "pooled_fa_k": k_fa_pooled,
            "pooled_fa_n": n_fa_pooled,
            "pooled_fa_pct": float(100.0 * cp_fa_pool["rate"]),
            "pooled_cp_ub95_pct": float(100.0 * cp_fa_pool["upper_95"]),
            "worst_seed_fa_pct": float(100.0 * worst_seed_fa),
            "raw_p": p_h5a,
        },
        {
            "test_id": "F3.2 (H5b)",
            "description": "M3 infeas sensitivity + latency on pooled ID+OOD infeasible",
            "n_clusters": n_inf_clust,
            "maj_det_k": k_det_maj,
            "maj_det_pct": float(100.0 * cp_det_maj["rate"]),
            "any_det_k": k_det_any,
            "pooled_det_k": k_det_pool,
            "pooled_det_n": n_det_pool,
            "pooled_det_pct": float(100.0 * cp_det_pool["rate"]),
            "correct_response_pct": float(100.0 * correct_resp_pool),
            "latency_median_s": lat_med,
            "latency_p95_s": lat_p95,
            "latency_mean_s": float(np.mean(lat_vals)) if len(lat_vals) else float("nan"),
            "by_region": h5b_by_region,
            "raw_p": p_h5b,
        },
        {
            "test_id": "F3.3 (H5c)",
            "description": "Boundary ROC-AUC m(f)<0 vs m(f)>=0 on boundary cohort",
            "n_boundary_clusters": len(bnd_fids),
            "n_neg_margin": int(np.sum(y_bnd)),
            "n_nonneg_margin": int(np.sum(~y_bnd)),
            "auc_boundary_sign": auc_bnd,
            "auc_boundary_ci95": auc_bnd_ci,
            "auc_inf_vs_ctrl": auc_inf_vs_ctrl,
            "auc_inf_vs_boundary": auc_inf_vs_bnd,
            "raw_p": p_h5c_bnd,
        },
    ]

    h7_specs = (
        ("F3.4 (H7.1)", "A10-no_rho"),
        ("F3.5 (H7.2)", "A10-no_alpha"),
        ("F3.6 (H7.3)", "A10-no_G"),
        ("F3.7 (H7.4)", "A10-no_supervisor"),
        ("F3.8 (H7.5)", "A10-geom_G"),
        ("F3.9 (H7.6)", "A10-lqr_backbone"),
        ("F3.10 (H7.7)", "A10-noise_trained"),
    )
    for tid, arm_name in h7_specs:
        if arm_name == "A10-geom_G":
            sub_g = df_id_ctrl[df_id_ctrl["arm_group"] == arm_name]
            cb_g = two_stage_cluster_bootstrap_gmr_rmst(sub_g, a10_id)
            f3_tests.append(
                {
                    "test_id": tid,
                    "comparator": arm_name,
                    "status": "DEGENERATE_NO_H7_5_CLAIM",
                    **cb_g,
                    "raw_p": 1.0,
                }
            )
            continue
        if arm_name == "A10-no_supervisor":
            prim = h7_4_phys["cohorts"]["pooled_infeasible_boundary"]["primary_mcnemar_loc"]
            sec = h7_4_phys["cohorts"]["pooled_infeasible_boundary"]["secondary_physical_endpoints"]
            f3_tests.append(
                {
                    "test_id": tid,
                    "comparator": arm_name,
                    "scope": "pooled_ID_OOD_infeasible_plus_boundary",
                    "primary_mcnemar_loc": prim,
                    "secondary_physical": sec,
                    "disaggregated_infeasible": h7_4_phys["cohorts"]["infeasible"],
                    "disaggregated_boundary": h7_4_phys["cohorts"]["boundary"],
                    "test_ID_ctrl_secondary": two_stage_cluster_bootstrap_gmr_rmst(
                        df_id_ctrl[df_id_ctrl["arm_group"] == arm_name], a10_id
                    ),
                    "raw_p": float(prim["p_value"]),
                }
            )
            continue

        sub_ab = df_id_ctrl[df_id_ctrl["arm_group"] == arm_name]
        cb = two_stage_cluster_bootstrap_gmr_rmst(sub_ab, a10_id)
        by_ab = sub_ab.groupby("fault_sample_id", sort=True)["rms_attitude_err_deg"].mean()
        by_a10 = a10_id.groupby("fault_sample_id", sort=True)["rms_attitude_err_deg"].mean()
        common = sorted(set(by_ab.index.astype(str)) & set(by_a10.index.astype(str)))
        diffs = by_ab.loc[common].to_numpy(float) - by_a10.loc[common].to_numpy(float)
        loc_ab = _loc_paired_details(sub_ab, a10_id)
        f3_tests.append(
            {
                "test_id": tid,
                "comparator": arm_name,
                **cb,
                "delta_rms_mean_deg": float(np.mean(diffs)),
                "delta_rms_median_deg": float(np.median(diffs)),
                "ablation_any_loc": loc_ab["arm_any_loc"],
                "a10_any_loc": loc_ab["ref_any_loc"],
                "loc_rd_pp": 100.0 * float(loc_ab["mcnemar_any"]["risk_diff"]),
                "raw_p": float(cb["p_gmr_two_sided"]),
            }
        )

    f3_holm = holm_bonferroni_adjust([t["raw_p"] for t in f3_tests])
    for t, hp in zip(f3_tests, f3_holm, strict=True):
        t["p_holm"] = float(hp)

    # 7. Part B Falsification Synthesis
    part_b_summary: dict[str, Any] = {}
    for region in ("test_ID", "test_OOD", "stress"):
        pb_dir = out_root / f"partB_{region}" / "analysis"
        arm_ctrl_csv = pb_dir / "arm_controllable_summary.csv"
        search_csv = pb_dir / "searcher_efficiency.csv"
        tax_csv = pb_dir / "failure_taxonomy_summary.csv"
        rep8_csv = pb_dir / "worst_case_8seed_replay.csv"
        part_b_summary[region] = {
            "arm_controllable_summary": (
                pd.read_csv(arm_ctrl_csv).to_dict("records") if arm_ctrl_csv.exists() else []
            ),
            "searcher_efficiency": (
                pd.read_csv(search_csv).to_dict("records") if search_csv.exists() else []
            ),
            "failure_taxonomy_summary": (
                pd.read_csv(tax_csv).to_dict("records") if tax_csv.exists() else []
            ),
            "replay_8seed_summary": (
                pd.read_csv(rep8_csv)
                .groupby("arm_group")
                .agg(
                    n_episodes=("loss_of_control", "count"),
                    n_loc=("loss_of_control", "sum"),
                    loc_pct=("loss_of_control", lambda s: 100.0 * float(np.mean(s))),
                    mean_rms=("rms_attitude_err_deg", "mean"),
                    max_peak=("peak_attitude_err_deg", "max"),
                )
                .reset_index()
                .to_dict("records")
                if rep8_csv.exists()
                else []
            ),
        }

    # 8. OOD/ID ratio & Infeasible graceful degradation
    id_a10_gmr = arm_summaries["test_ID_ctrl"]["A10_ccr_v3"]["gmr_reg_vs_a7z"]
    ood_a10_gmr = arm_summaries["test_OOD_ctrl"]["A10_ccr_v3"]["gmr_reg_vs_a7z"]
    id_a10_rms = arm_summaries["test_ID_ctrl"]["A10_ccr_v3"]["rms_mean_deg"]
    ood_a10_rms = arm_summaries["test_OOD_ctrl"]["A10_ccr_v3"]["rms_mean_deg"]

    inf_no_loc_table = (
        pooled_probe[pooled_probe["oracle_label"] == "infeasible"]
        .groupby("arm_group")
        .agg(
            n=("infeasible_no_loc", "count"),
            infeasible_no_loc_pct=("infeasible_no_loc", lambda s: 100.0 * float(np.mean(s))),
            mean_peak_deg=("peak_attitude_err_deg", "mean"),
            p95_peak_deg=("peak_attitude_err_deg", lambda s: float(np.percentile(s, 95))),
        )
        .reset_index()
        .to_dict("records")
    )

    master = {
        "experiment_id": "E-42",
        "phase": "V3-P11",
        "narrative_branch_verdict": branch_verdict,
        "ood_id_gmr_ratio": float(ood_a10_gmr / max(id_a10_gmr, 1e-12)),
        "ood_id_mean_rms_ratio": float(ood_a10_rms / max(id_a10_rms, 1e-12)),
        "a7r_noise_band_test_ID": noise_band_id,
        "F1": f1_tests,
        "F2": f2_tests,
        "H4": h4_results,
        "F3": f3_tests,
        "h7_4_physical_supervisor_contrast": h7_4_phys,
        "infeasible_no_loc_pooled": inf_no_loc_table,
        "arm_summaries": arm_summaries,
        "part_b_summary": part_b_summary,
    }
    (out_root / "p11_master_summary.json").write_text(
        json.dumps(master, indent=2, default=str), encoding="utf-8"
    )
    _write_master_markdown_tables(master, out_root / "p11_master_tables.md")
    print(
        f"[Summarize] Wrote {out_root / 'p11_master_summary.json'} & p11_master_tables.md "
        f"| Branch={branch_verdict}",
        flush=True,
    )
    return 0


def _write_master_markdown_tables(master: dict[str, Any], md_path: Path) -> None:
    """Emit concise, human-readable Markdown summary tables covering all P11 endpoints."""
    lines: list[str] = [
        "# V3-P11 (E-42) Master Confirmatory & Falsification Tables",
        "",
        f"- **Narrative Branch Verdict:** `{master['narrative_branch_verdict']}`",
        f"- **`test_OOD / test_ID` GMR Ratio (`A10_ccr_v3`):** `{master['ood_id_gmr_ratio']:.4f}x` "
        f"| Mean RMS Ratio: `{master['ood_id_mean_rms_ratio']:.4f}x`",
        f"- **`A7R` `test_ID` Empirical GMR Noise Band:** `{master['a7r_noise_band_test_ID']}`",
        "",
        "## Family F1 (m=5, test_ID Controllable)",
        "",
        "| Test ID | Comparator | Type | Effect / Bounds | Raw p | p_Holm |",
        "|---|---|---|---|---:|---:|",
    ]
    for t in master["F1"]:
        if t["type"] == "mcnemar_loc_less":
            mc = t["mcnemar_any"]
            eff = (
                f"Z_i: {t['arm_any_loc']}/{t['n_clusters']} vs {t['ref_any_loc']}/{t['n_clusters']} "
                f"(RD {100.0 * mc['risk_diff']:+.2f} pp [{100.0 * mc['ci_low']:+.2f}, {100.0 * mc['ci_high']:+.2f}])"
            )
        else:
            eff = (
                f"GMR={t['gmr_reg']:.4f} (UB95={t['gmr_upper_95']:.4f}<=1.25), "
                f"dRMST={t['delta_rmst_s']:+.3f}s (UB95={t['delta_rmst_upper_95_s']:+.3f}s<=2.0) | NI_pass={t['passes_ni_bounds']}"
            )
        lines.append(f"| `{t['test_id']}` | `{t['comparator']}` | `{t['type']}` | {eff} | {t['raw_p']:.4g} | {t['p_holm']:.4g} |")

    lines.extend(["", "## Family F2 (m=10, H3 Strata + H6 OOD/Stress)", "", "| Test ID | Dataset / Comparator | Key Metrics | Raw p | p_Holm |", "|---|---|---|---:|---:|"])
    for t in master["F2"]:
        ds = f"{t.get('dataset', '')} vs {t['comparator']}"
        if "gmr_reg" in t and "delta_rms_mean_deg" in t:
            eff = (
                f"GMR={t['gmr_reg']:.4f} [{t['gmr_ci_low']:.4f}, {t['gmr_ci_high']:.4f}], "
                f"dRMS_mean={t['delta_rms_mean_deg']:+.4f} deg, Wilcoxon p={t['wilcoxon_p_two_sided']:.4g}, "
                f"dRMST={t['delta_rmst_s']:+.3f}s"
            )
        elif "passes_ni_bounds" in t:
            eff = (
                f"GMR={t['gmr_reg']:.4f} (UB95={t['gmr_upper_95']:.4f}), "
                f"dRMST={t['delta_rmst_s']:+.3f}s (UB95={t['delta_rmst_upper_95_s']:+.3f}s) | NI_pass={t['passes_ni_bounds']}"
            )
        else:
            mc = t["mcnemar_any"]
            eff = f"Z_i: {t['arm_any_loc']}/{t['n_clusters']} vs {t['ref_any_loc']}/{t['n_clusters']} (RD {100.0 * mc['risk_diff']:+.2f} pp)"
            if "a10_stress_cp" in t:
                eff += f" | A10 stress CP UB95={100.0 * t['a10_stress_cp']['upper_95']:.2f}%"
        lines.append(f"| `{t['test_id']}` | `{ds}` | {eff} | {t['raw_p']:.4g} | {t['p_holm']:.4g} |")

    lines.extend(["", "## H4 Deterministic Gate (Per-Episode Data-Driven Bound b_ep)", "", "| Region | Arm | In-Domain (Pass / Total) | In-Domain Violations | Max Excess (deg) | Tightness Med / p95 / Max | Out-of-Domain Reasons |", "|---|---|---:|---:|---:|---|---|"])
    for reg, h4_reg in master["H4"].items():
        for arm_n, st in h4_reg.items():
            lines.append(
                f"| `{reg}` | `{arm_n}` | {st['in_domain_passes']}/{st['n_in_domain']} ({st['in_domain_pass_pct']:.2f}%) | "
                f"{st['in_domain_violations']} | {st['in_domain_max_excess_deg']:+.4f} | "
                f"{st['in_domain_tightness_median']:.4f} / {st['in_domain_tightness_p95']:.4f} / {st['in_domain_tightness_max']:.4f} | `{st['out_of_domain_reasons']}` |"
            )

    lines.extend(["", "## Family F3 (m=10, H5 Infeasibility + H7 Ablations incl. Physical H7.4)", "", "| Test ID | Target / Comparator | Key Outcome | Raw p | p_Holm |", "|---|---|---|---:|---:|"])
    for t in master["F3"]:
        if t["test_id"] == "F3.1 (H5a)":
            eff = (
                f"any-seed FA={t['any_seed_fa_k']}/{t['n_clusters']} ({t['any_seed_fa_pct']:.2f}%, CP UB95={t['any_seed_cp_ub95_pct']:.2f}%), "
                f"pooled={t['pooled_fa_pct']:.3f}%, worst-seed={t['worst_seed_fa_pct']:.2f}%"
            )
            tgt = "H5a M3 FA"
        elif t["test_id"] == "F3.2 (H5b)":
            eff = (
                f"maj-det={t['maj_det_k']}/{t['n_clusters']} ({t['maj_det_pct']:.2f}%), pooled={t['pooled_det_pct']:.2f}%, "
                f"lat med={t['latency_median_s']:.2f}s / p95={t['latency_p95_s']:.2f}s"
            )
            tgt = "H5b M3 Det & Lat"
        elif t["test_id"] == "F3.3 (H5c)":
            eff = (
                f"AUC(bnd sign)={t['auc_boundary_sign']:.4f} {t['auc_boundary_ci95']}, "
                f"AUC(inf vs ctrl)={t['auc_inf_vs_ctrl']:.4f}, AUC(inf vs bnd)={t['auc_inf_vs_boundary']:.4f}"
            )
            tgt = "H5c Boundary AUC"
        elif t["test_id"] == "F3.8 (H7.5)":
            eff = f"DEGENERATE on W=I_3 (GMR={t['gmr_reg']:.4f}) — no H7.5 claim"
            tgt = t["comparator"]
        elif t["test_id"] == "F3.7 (H7.4)":
            pm = t["primary_mcnemar_loc"]
            sp = t["secondary_physical"]
            eff = (
                f"Physical LoC RD={pm['risk_diff_pp']:+.2f} pp [{pm['ci_low_pp']:+.2f}, {pm['ci_high_pp']:+.2f}], "
                f"dPeak={sp['peak_attitude_err_deg']['delta_no_sup_minus_a10_deg']:+.3f} deg, "
                f"dRW_sat_t={sp['rw_saturation']['delta_time_s']:+.3f}s"
            )
            tgt = f"{t['comparator']} (infeas+bnd)"
        else:
            eff = (
                f"GMR={t['gmr_reg']:.4f} [{t['gmr_ci_low']:.4f}, {t['gmr_ci_high']:.4f}], "
                f"dRMS={t['delta_rms_mean_deg']:+.4f} deg, dRMST={t['delta_rmst_s']:+.3f}s, "
                f"Z_i={t['ablation_any_loc']} vs {t['a10_any_loc']}"
            )
            tgt = t["comparator"]
        lines.append(f"| `{t['test_id']}` | `{tgt}` | {eff} | {t['raw_p']:.4g} | {t['p_holm']:.4g} |")

    for reg_key in ("test_ID_ctrl", "test_OOD_ctrl", "stress_ctrl"):
        lines.extend([
            "",
            f"## Arm Summary — {reg_key}",
            "",
            "| Arm | Eps | Clust LoC (CP UB95) | GMR_reg | IQM (deg) | p95 (deg) | CVaR10 (deg) | RMST (80s) | TV (Nm) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for arm_n, st in master["arm_summaries"][reg_key].items():
            lines.append(
                f"| `{arm_n}` | {st['n_episodes']} | {st['cluster_loc_k']}/{st['n_clusters']} ({st['cluster_loc_cp_ub95_pct']:.2f}%) | "
                f"{st['gmr_reg_vs_a7z']:.4f} | {st['rms_iqm_deg']:.4f} | {st['rms_p95_deg']:.4f} | {st['rms_cvar10_deg']:.4f} | "
                f"{st['rmst_80s']:.3f} | {st['rw_torque_tv_nm']:.3f} |"
            )

    lines.extend(["", "## Part B Falsification Summaries", ""])
    for reg in ("test_ID", "test_OOD", "stress"):
        lines.extend([
            f"### Part B — `{reg}`",
            "",
            "| Cohort | Arm | N_ctrl | LoC (%) | CP UB95 (%) | Deg >2° | Cov (%) | Med RMS (°) | Max RMS (°) | Max Sev |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for row in master["part_b_summary"][reg]["arm_controllable_summary"]:
            lines.append(
                f"| `{row['cohort']}` | `{row['controller_arm']}` | {int(row['n_controllable'])} | "
                f"{int(row['loc_count'])} ({float(row['loc_rate_pct']):.2f}%) | {float(row['loc_ub95_pct']):.2f}% | "
                f"{int(row['degraded_2deg_count'])} | {float(row['coverage_safe_pct']):.2f}% | "
                f"{float(row['rms_median_deg']):.4f} | {float(row['rms_max_deg']):.4f} | {float(row['severity_max']):.4f} |"
            )
        se_rows = [
            r for r in master["part_b_summary"][reg].get("searcher_efficiency", [])
            if str(r.get("searcher_name")) == "subset_sim"
        ]
        if se_rows:
            lines.extend(["", "- SubsetSim rare-event `P(LoC | ctrl)` `UB95`: " + ", ".join(
                f"`{r['controller_arm']}`={100.0 * float(r['rare_event_ub95_cond']):.3f}% (est={100.0 * float(r['rare_event_p_fail_cond']):.3f}%)"
                for r in se_rows
            )])
        if master["part_b_summary"][reg]["replay_8seed_summary"]:
            lines.append("- 8-seed replay on worst discoveries:")
            for rrow in master["part_b_summary"][reg]["replay_8seed_summary"]:
                lines.append(
                    f"  - `{rrow['arm_group']}`: {rrow['n_loc']}/{rrow['n_episodes']} LoC ({rrow['loc_pct']:.1f}%), "
                    f"mean RMS={rrow['mean_rms']:.4f} deg, max peak={rrow['max_peak']:.2f} deg"
                )
        lines.append("")

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
