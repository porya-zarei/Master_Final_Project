"""Summary tables, separate boundary/infeasible reporting, and 2D failure-map plots."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from adcs.evaluation.falsification.searchers import (
    CoverageEstimate,
    compute_controllable_coverage,
)
from adcs.evaluation.falsification.severity import (
    FAILURE_TAXONOMY_CATEGORIES,
    clopper_pearson_ci,
    clopper_pearson_upper,
)


def _safe_median(series: pd.Series) -> float:
    vals = series.dropna().to_numpy(dtype=np.float64)
    return float(np.median(vals)) if len(vals) > 0 else float("nan")


def _safe_percentile(series: pd.Series, q: float) -> float:
    vals = series.dropna().to_numpy(dtype=np.float64)
    return float(np.percentile(vals, q)) if len(vals) > 0 else float("nan")


def _safe_max(series: pd.Series) -> float:
    vals = series.dropna().to_numpy(dtype=np.float64)
    return float(np.max(vals)) if len(vals) > 0 else float("nan")


def build_falsification_tables(
    episodes_df: pd.DataFrame,
    searcher_summaries: list[dict[str, Any]],
    worst_cases_df: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """Build all confirmatory/dev falsification CSV summary tables.

    Strictly separates `controllable`, `boundary`, and `infeasible` (with `infeasible_no_loc`).
    """
    sim_df = (
        episodes_df[episodes_df["episode_simulated"].astype(bool)].copy()
        if ("episode_simulated" in episodes_df.columns and len(episodes_df) > 0)
        else episodes_df.copy()
    )

    ctrl_rows: list[dict[str, Any]] = []
    if len(sim_df) > 0:
        ctrl_df = sim_df[sim_df["oracle_label"] == "controllable"].copy()
        for (region, cohort, arm), gdf in ctrl_df.groupby(
            ["region", "cohort", "controller_arm"], sort=True
        ):
            n = len(gdf)
            k_loc = int(gdf["loss_of_control"].astype(bool).sum())
            ci_lo, ci_hi = clopper_pearson_ci(k_loc, n)
            ub95 = clopper_pearson_upper(k_loc, n)
            rms = gdf["rms_attitude_err_deg"].to_numpy(dtype=np.float64)
            loc_arr = gdf["loss_of_control"].to_numpy(dtype=bool)
            degraded = loc_arr | (np.isfinite(rms) & (rms > 2.0))
            k_deg = int(np.sum(degraded))
            cov: CoverageEstimate = compute_controllable_coverage(
                np.ones(n, dtype=bool), ~loc_arr, weights=None
            )
            m3_fa = float(gdf["infeasibility_detected"].astype(bool).mean()) * 100.0
            ctrl_rows.append(
                {
                    "region": str(region),
                    "cohort": str(cohort),
                    "controller_arm": str(arm),
                    "n_controllable": n,
                    "loc_count": k_loc,
                    "loc_rate_pct": 100.0 * k_loc / max(n, 1),
                    "loc_cp_ci_low_pct": 100.0 * ci_lo,
                    "loc_cp_ci_high_pct": 100.0 * ci_hi,
                    "loc_ub95_pct": 100.0 * ub95,
                    "degraded_2deg_count": k_deg,
                    "degraded_2deg_rate_pct": 100.0 * k_deg / max(n, 1),
                    "coverage_safe_pct": 100.0 * cov.recovered_coverage_frac,
                    "coverage_ci_low_pct": 100.0 * cov.ci_low,
                    "coverage_ci_high_pct": 100.0 * cov.ci_high,
                    "rms_median_deg": _safe_median(gdf["rms_attitude_err_deg"]),
                    "rms_p95_deg": _safe_percentile(gdf["rms_attitude_err_deg"], 95.0),
                    "rms_max_deg": _safe_max(gdf["rms_attitude_err_deg"]),
                    "severity_max": _safe_max(gdf["severity"]),
                    "m3_false_alarm_pct": m3_fa,
                    "rw_torque_rate_rms_med_nm_s": _safe_median(gdf["rw_torque_rate_rms_nm_s"]),
                    "rw_torque_tv_med_nm": _safe_median(gdf["rw_torque_tv_nm"]),
                    "rw_zero_crossings_med": _safe_median(gdf["rw_speed_zero_crossings"]),
                    "effort_norm_pointing_med_deg_nms": _safe_median(
                        gdf["effort_normalized_pointing_deg_nms"]
                    ),
                }
            )

    bnd_rows: list[dict[str, Any]] = []
    if len(sim_df) > 0:
        bnd_df = sim_df[sim_df["oracle_label"] == "boundary"].copy()
        for (region, cohort, arm), gdf in bnd_df.groupby(
            ["region", "cohort", "controller_arm"], sort=True
        ):
            n = len(gdf)
            k_loc = int(gdf["loss_of_control"].astype(bool).sum())
            ci_lo, ci_hi = clopper_pearson_ci(k_loc, n)
            bnd_rows.append(
                {
                    "region": str(region),
                    "cohort": str(cohort),
                    "controller_arm": str(arm),
                    "n_boundary": n,
                    "loc_count": k_loc,
                    "loc_rate_pct": 100.0 * k_loc / max(n, 1),
                    "loc_cp_ci_low_pct": 100.0 * ci_lo,
                    "loc_cp_ci_high_pct": 100.0 * ci_hi,
                    "no_loc_count": n - k_loc,
                    "rms_median_deg": _safe_median(gdf["rms_attitude_err_deg"]),
                    "rms_max_deg": _safe_max(gdf["rms_attitude_err_deg"]),
                    "m3_latch_rate_pct": 100.0
                    * float(gdf["infeasibility_detected"].astype(bool).mean()),
                    "max_infeas_score_median": _safe_median(gdf["max_infeasibility_score"]),
                    "oracle_margin_median": _safe_median(gdf["oracle_margin"]),
                }
            )

    inf_rows: list[dict[str, Any]] = []
    if len(sim_df) > 0:
        inf_df = sim_df[sim_df["oracle_label"] == "infeasible"].copy()
        for (region, cohort, arm), gdf in inf_df.groupby(
            ["region", "cohort", "controller_arm"], sort=True
        ):
            n = len(gdf)
            no_loc_col = (
                gdf["infeasible_no_loc"].astype(bool)
                if "infeasible_no_loc" in gdf.columns
                else (~gdf["loss_of_control"].astype(bool))
            )
            k_no_loc = int(no_loc_col.sum())
            k_loc = n - k_no_loc
            inf_rows.append(
                {
                    "region": str(region),
                    "cohort": str(cohort),
                    "controller_arm": str(arm),
                    "n_infeasible": n,
                    "infeasible_no_loc_count": k_no_loc,
                    "infeasible_no_loc_pct": 100.0 * k_no_loc / max(n, 1),
                    "loc_on_infeasible_count": k_loc,
                    "loc_on_infeasible_pct": 100.0 * k_loc / max(n, 1),
                    "rms_median_deg": _safe_median(gdf["rms_attitude_err_deg"]),
                    "m3_detection_pct": 100.0
                    * float(gdf["infeasibility_detected"].astype(bool).mean()),
                    "m3_latency_median_s": _safe_median(gdf["infeas_detection_latency_s"]),
                    "correct_infeas_resp_pct": 100.0
                    * float(gdf["correct_infeasibility_response"].astype(bool).mean()),
                    "oracle_margin_median": _safe_median(gdf["oracle_margin"]),
                }
            )

    tax_rows: list[dict[str, Any]] = []
    if len(worst_cases_df) > 0:
        for arm, gdf in worst_cases_df.groupby("arm", sort=True):
            row: dict[str, Any] = {
                "controller_arm": str(arm),
                "n_worst_replayed": len(gdf),
                "n_loc_replayed": int(gdf["loss_of_control"].astype(bool).sum()),
            }
            for cat in FAILURE_TAXONOMY_CATEGORIES:
                row[cat] = int((gdf["primary_failure_mode"] == cat).sum())
            row["none"] = int((gdf["primary_failure_mode"] == "none").sum())
            tax_rows.append(row)

    searcher_df = pd.DataFrame(searcher_summaries) if searcher_summaries else pd.DataFrame()
    return {
        "arm_controllable_summary": pd.DataFrame(ctrl_rows),
        "boundary_samples_summary": pd.DataFrame(bnd_rows),
        "infeasible_samples_summary": pd.DataFrame(inf_rows),
        "searcher_efficiency": searcher_df,
        "failure_taxonomy_summary": pd.DataFrame(tax_rows),
    }


def plot_failure_maps(
    episodes_df: pd.DataFrame,
    out_path: str | Path,
    *,
    arms_to_plot: list[str] | None = None,
) -> Path:
    """Plot 2D falsification failure maps and margin-vs-RMS regime separation."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    sim_df = (
        episodes_df[episodes_df["episode_simulated"].astype(bool)].copy()
        if ("episode_simulated" in episodes_df.columns and len(episodes_df) > 0)
        else episodes_df.copy()
    )
    if len(sim_df) == 0:
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.text(0.5, 0.5, "No simulated episodes to plot", ha="center", va="center")
        fig.savefig(out, dpi=180)
        plt.close(fig)
        return out

    avail_arms = sorted(sim_df["controller_arm"].unique().tolist())
    if arms_to_plot is None:
        preferred = [
            "A3_strong_classical",
            "A8_aftc",
            "A7Z_zero_residual",
            "A4_unstructured_rl",
            "A4_unstructured_rl_eps0.06",
            "A9_rl_rta",
            "A10_ccr_v3",
            "v2_A7_ccr_v2_eso_eps0.06",
        ]
        chosen = [a for a in preferred if a in avail_arms][:8]
        if not chosen:
            chosen = avail_arms[:8]
    else:
        chosen = [a for a in arms_to_plot if a in avail_arms]

    n_arms = len(chosen)
    fig, axes = plt.subplots(n_arms, 3, figsize=(15.5, 3.3 * max(1, n_arms)), squeeze=False)

    for row_idx, arm in enumerate(chosen):
        adf = sim_df[sim_df["controller_arm"] == arm]
        ctrl = adf[adf["oracle_label"] == "controllable"]
        bnd = adf[adf["oracle_label"] == "boundary"]
        inf = adf[adf["oracle_label"] == "infeasible"]

        # Col 0: Effectiveness x Torque Bias (controllable)
        ax0 = axes[row_idx, 0]
        if len(ctrl) > 0:
            sc0 = ax0.scatter(
                ctrl["rw_eff"],
                ctrl["rw_bias_nm"],
                c=np.clip(ctrl["severity"], 0.0, 2.5),
                cmap="viridis",
                vmin=0.0,
                vmax=2.0,
                s=22,
                alpha=0.75,
            )
            loc_mask = ctrl["loss_of_control"].astype(bool)
            if loc_mask.any():
                ax0.scatter(
                    ctrl.loc[loc_mask, "rw_eff"],
                    ctrl.loc[loc_mask, "rw_bias_nm"],
                    marker="x",
                    color="#d62728",
                    s=46,
                    linewidths=1.4,
                    label="Ctrl LoC",
                )
            if row_idx == 0:
                fig.colorbar(sc0, ax=ax0, fraction=0.045, pad=0.02, label="Severity")
        ax0.set_xlim(0.10, 1.05)
        ax0.set_ylim(-0.002, 0.055)
        ax0.set_ylabel(f"{arm}\n|RW Bias| (N·m)", fontsize=8.5)
        if row_idx == 0:
            ax0.set_title("RW Effectiveness × Torque Bias (Controllable)", fontsize=9.5)
        if row_idx == n_arms - 1:
            ax0.set_xlabel("RW Effectiveness h_min")
        ax0.grid(True, alpha=0.25)

        # Col 1: Fault Onset x Initial Attitude Error (controllable)
        ax1 = axes[row_idx, 1]
        if len(ctrl) > 0:
            ax1.scatter(
                ctrl["onset_s"],
                ctrl["init_att_deg"],
                c=np.clip(ctrl["severity"], 0.0, 2.5),
                cmap="viridis",
                vmin=0.0,
                vmax=2.0,
                s=22,
                alpha=0.75,
            )
            loc_mask = ctrl["loss_of_control"].astype(bool)
            if loc_mask.any():
                ax1.scatter(
                    ctrl.loc[loc_mask, "onset_s"],
                    ctrl.loc[loc_mask, "init_att_deg"],
                    marker="x",
                    color="#d62728",
                    s=46,
                    linewidths=1.4,
                )
        ax1.set_xlim(0.0, 62.0)
        ax1.set_ylim(8.0, 62.0)
        if row_idx == 0:
            ax1.set_title("Onset Time × Initial Attitude (Controllable)", fontsize=9.5)
        if row_idx == n_arms - 1:
            ax1.set_xlabel("Fault Onset Time (s)")
        ax1.set_ylabel("Initial Attitude Error (deg)", fontsize=8.5)
        ax1.grid(True, alpha=0.25)

        # Col 2: Signed Oracle Margin vs Steady RMS (all oracle strata separated clearly)
        ax2 = axes[row_idx, 2]
        ax2.axvspan(-0.05, 0.05, color="#f0ad4e", alpha=0.18, label="Boundary |m|<=0.05")
        ax2.axhline(8.0, color="#d62728", linestyle="--", linewidth=0.9, label="8° LoC thresh")
        ax2.axhline(2.0, color="#2ca02c", linestyle=":", linewidth=0.9, label="2° Env")
        if len(ctrl) > 0:
            ax2.scatter(
                ctrl["oracle_margin"],
                np.clip(ctrl["rms_attitude_err_deg"].fillna(30.0), 1e-2, 40.0),
                color="#1f77b4",
                s=16,
                alpha=0.65,
                label="Ctrl",
            )
        if len(bnd) > 0:
            ax2.scatter(
                bnd["oracle_margin"],
                np.clip(bnd["rms_attitude_err_deg"].fillna(30.0), 1e-2, 40.0),
                color="#ff7f0e",
                marker="^",
                s=26,
                alpha=0.85,
                label="Boundary",
            )
        if len(inf) > 0:
            no_loc_inf = (
                inf["infeasible_no_loc"].astype(bool)
                if "infeasible_no_loc" in inf.columns
                else (~inf["loss_of_control"].astype(bool))
            )
            if (~no_loc_inf).any():
                ax2.scatter(
                    inf.loc[~no_loc_inf, "oracle_margin"],
                    np.clip(inf.loc[~no_loc_inf, "rms_attitude_err_deg"].fillna(30.0), 1e-2, 40.0),
                    color="#7f7f7f",
                    marker="s",
                    s=18,
                    alpha=0.6,
                    label="Infeas (LoC)",
                )
            if no_loc_inf.any():
                ax2.scatter(
                    inf.loc[no_loc_inf, "oracle_margin"],
                    np.clip(inf.loc[no_loc_inf, "rms_attitude_err_deg"].fillna(30.0), 1e-2, 40.0),
                    color="#17becf",
                    marker="D",
                    s=30,
                    alpha=0.9,
                    label="Infeasible_no_LoC",
                )
        ax2.set_yscale("log")
        ax2.set_xlim(-1.05, 1.05)
        ax2.set_ylim(0.015, 45.0)
        if row_idx == 0:
            ax2.set_title("Oracle Margin vs RMS (Ctrl / Boundary / Infeas)", fontsize=9.5)
            ax2.legend(loc="upper right", fontsize=6.5, ncol=2)
        if row_idx == n_arms - 1:
            ax2.set_xlabel("Signed Oracle Margin m(f)")
        ax2.set_ylabel("Steady RMS (deg)", fontsize=8.5)
        ax2.grid(True, alpha=0.25)

    fig.suptitle("V3-P7 Dev Falsification Failure Maps & Oracle Regime Separation", fontsize=12)
    fig.tight_layout(rect=(0.0, 0.0, 1.0, 0.975))
    fig.savefig(out, dpi=220)
    plt.close(fig)
    return out


def plot_searcher_and_coverage(
    searcher_df: pd.DataFrame,
    controllable_df: pd.DataFrame,
    out_path: str | Path,
) -> Path:
    """Plot searcher efficiency (failures/1000 ctrl) and controllable coverage/rare-event bounds."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if len(searcher_df) == 0 or len(controllable_df) == 0:
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.text(0.5, 0.5, "Insufficient summary rows", ha="center", va="center")
        fig.savefig(out, dpi=180)
        plt.close(fig)
        return out

    fig, axes = plt.subplots(1, 3, figsize=(16.5, 5.2))

    # Panel 0: Searcher efficiency (degraded >2deg & LoC per 1000 ctrl across searchers)
    ax0 = axes[0]
    pivot_loc = searcher_df.pivot(
        index="controller_arm", columns="searcher_name", values="loc_per_1000_ctrl"
    ).fillna(0.0)
    x = np.arange(len(pivot_loc.index))
    cols = list(pivot_loc.columns)
    width = 0.78 / max(1, len(cols))
    for i, col in enumerate(cols):
        ax0.bar(
            x + (i - 0.5 * (len(cols) - 1)) * width,
            pivot_loc[col].to_numpy(),
            width,
            label=col,
        )
    ax0.set_xticks(x)
    ax0.set_xticklabels(pivot_loc.index, rotation=32, ha="right", fontsize=8)
    ax0.set_ylabel("Controllable LoC Found per 1,000 Ctrl Evals")
    ax0.set_title("Searcher Efficiency (LoC Yield / 1k Ctrl)")
    ax0.legend(fontsize=8)
    ax0.grid(True, axis="y", alpha=0.25)

    # Panel 1: Controllable-space safe coverage (from val Sobol baseline)
    ax1 = axes[1]
    sub_cov = controllable_df[
        (controllable_df["cohort"] == "sobol") & (controllable_df["region"] == "val")
    ]
    if len(sub_cov) == 0:
        sub_cov = controllable_df.groupby("controller_arm", as_index=False).first()
    sub_cov = sub_cov.sort_values("controller_arm")
    y_pos = np.arange(len(sub_cov))
    cov_pct = sub_cov["coverage_safe_pct"].to_numpy(dtype=np.float64)
    err_lo = np.maximum(0.0, cov_pct - sub_cov["coverage_ci_low_pct"].to_numpy(dtype=np.float64))
    err_hi = np.maximum(0.0, sub_cov["coverage_ci_high_pct"].to_numpy(dtype=np.float64) - cov_pct)
    ax1.errorbar(
        cov_pct,
        y_pos,
        xerr=np.vstack([err_lo, err_hi]),
        fmt="o",
        color="#1f77b4",
        capsize=4,
    )
    ax1.set_yticks(y_pos)
    ax1.set_yticklabels(sub_cov["controller_arm"], fontsize=8)
    ax1.set_xlim(0.0, 102.0)
    ax1.set_xlabel("Recovered Controllable Coverage (%) ± 95% CP CI")
    ax1.set_title("Controllable Safe Volume Fraction (`val` Sobol)")
    ax1.grid(True, axis="x", alpha=0.25)

    # Panel 2: Rare-event Subset Simulation P(LoC | controllable) + UB95
    ax2 = axes[2]
    sub_rare = searcher_df[searcher_df["searcher_name"] == "subset_sim"].sort_values(
        "controller_arm"
    )
    if len(sub_rare) > 0:
        y2 = np.arange(len(sub_rare))
        p_pct = 100.0 * sub_rare["rare_event_p_fail_cond"].fillna(0.0).to_numpy(dtype=np.float64)
        ub_pct = 100.0 * sub_rare["rare_event_ub95_cond"].fillna(0.0).to_numpy(dtype=np.float64)
        ax2.scatter(p_pct, y2, color="#d62728", s=45, label="SubsetSim P(LoC|ctrl)")
        ax2.scatter(ub_pct, y2, marker="|", color="#111111", s=120, label="95% UB")
        for idx in range(len(y2)):
            ax2.plot([0.0, ub_pct[idx]], [y2[idx], y2[idx]], color="#888888", linewidth=1.1)
        ax2.set_yticks(y2)
        ax2.set_yticklabels(sub_rare["controller_arm"], fontsize=8)
        ax2.legend(fontsize=8)
    ax2.set_xlabel("Conditional Failure Prob (%) & 95% UB")
    ax2.set_title("Subset Simulation Rare-Event Failure Estimate")
    ax2.grid(True, axis="x", alpha=0.25)

    fig.suptitle(
        "V3-P7 Searcher Efficiency, Controllable Coverage & Rare-Event Bounds",
        fontsize=12,
    )
    fig.tight_layout(rect=(0.0, 0.0, 1.0, 0.94))
    fig.savefig(out, dpi=220)
    plt.close(fig)
    return out
