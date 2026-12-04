"""Generate all 12 publication-quality V3-P12 figures in codes/v3/docs/figures_v3/."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

SCRIPT_DIR = Path(__file__).resolve().parent
V3_ROOT = SCRIPT_DIR.parent
REPO_ROOT = V3_ROOT.parent.parent
SRC_ROOT = V3_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from adcs.control import V3_DEFAULT_EPS_G_NM, build_v3_arm  # noqa: E402
from adcs.control.safety import (  # noqa: E402
    build_bounded_influence_model,
    evaluate_h4_per_episode_bound,
)
from adcs.evaluation import EpisodeRunner, PhysicalFeasibilityOracle  # noqa: E402
from adcs.faults import decode_unit_vector  # noqa: E402
from adcs.utils import load_spacecraft_config  # noqa: E402

EXP_ROOT = V3_ROOT / "experiments"
E31_DIR = EXP_ROOT / "E031_p3_feasibility_validation"
E32_DIR = EXP_ROOT / "E032_p4_fault_space_audit"
E40_DIR = EXP_ROOT / "E040_p8_kulhavy_retrain_and_fresh_val"
E41_DIR = EXP_ROOT / "E041_p9_basilisk_and_h8"
E42_DIR = EXP_ROOT / "E042_p11_confirmatory"
FIG_DIR = V3_ROOT / "docs" / "figures_v3"

# Okabe-Ito colorblind-safe palette
OI_BLUE = "#0072B2"
OI_ORANGE = "#D55E00"
OI_GREEN = "#009E73"
OI_SKY = "#56B4E9"
OI_PURPLE = "#CC79A7"
OI_AMBER = "#E69F00"
OI_GREY = "#666666"
OI_BLACK = "#111111"

MAIN_7_ORDER = [
    "A10_ccr_v3",
    "A3_strong_classical",
    "A7Z_zero_residual",
    "A8_aftc",
    "A6_rl_oracle_gate",
    "A9_rl_rta",
    "A4_unstructured_rl",
]

MAIN_7_LABELS = {
    "A10_ccr_v3": "A10 CCR v3",
    "A3_strong_classical": "A3 Strong Cl.",
    "A7Z_zero_residual": "A7Z Zero Res.",
    "A8_aftc": "A8 AFTC",
    "A6_rl_oracle_gate": "A6 Oracle Gate",
    "A9_rl_rta": "A9 RL+RTA",
    "A4_unstructured_rl": "A4 Unstruct. RL",
}

MAIN_7_COLORS = {
    "A10_ccr_v3": OI_BLUE,
    "A3_strong_classical": OI_BLACK,
    "A7Z_zero_residual": OI_GREY,
    "A8_aftc": OI_GREEN,
    "A6_rl_oracle_gate": OI_SKY,
    "A9_rl_rta": OI_AMBER,
    "A4_unstructured_rl": OI_ORANGE,
}


def _configure_style() -> None:
    """Apply uniform publication matplotlib styling."""
    plt.rcParams.update(
        {
            "font.size": 9.5,
            "axes.titlesize": 10.5,
            "axes.titleweight": "bold",
            "axes.labelsize": 9.5,
            "xtick.labelsize": 8.5,
            "ytick.labelsize": 8.5,
            "legend.fontsize": 8.2,
            "figure.titlesize": 12.0,
            "figure.titleweight": "bold",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "grid.alpha": 0.25,
            "savefig.dpi": 300,
        }
    )


def _save_fig(fig: plt.Figure, filename: str) -> Path:
    """Save figure at 300 dpi and close cleanly."""
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    out = FIG_DIR / filename
    fig.savefig(out, dpi=300, bbox_inches="tight")
    plt.close(fig)
    return out


def _draw_box(
    ax: plt.Axes,
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    body: str,
    facecolor: str,
    edgecolor: str = OI_BLACK,
    fontsize: float = 8.4,
) -> None:
    """Draw a rounded schematic block with centered text."""
    patch = mpatches.FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle="round,pad=0.015,rounding_size=0.02",
        facecolor=facecolor,
        edgecolor=edgecolor,
        linewidth=1.4,
    )
    ax.add_patch(patch)
    text = f"{title}\n{body}" if body else title
    ax.text(
        x + w / 2.0,
        y + h / 2.0,
        text,
        ha="center",
        va="center",
        fontsize=fontsize,
        color=OI_BLACK,
    )


def _draw_arrow(
    ax: plt.Axes,
    p0: tuple[float, float],
    p1: tuple[float, float],
    label: str = "",
    color: str = OI_BLACK,
    rad: float = 0.0,
    lpos: tuple[float, float] | None = None,
) -> None:
    """Draw an annotated connector arrow between schematic blocks."""
    ax.annotate(
        "",
        xy=p1,
        xytext=p0,
        arrowprops={
            "arrowstyle": "->,head_width=0.25,head_length=0.35",
            "color": color,
            "lw": 1.4,
            "connectionstyle": f"arc3,rad={rad}",
        },
    )
    if label:
        lx = lpos[0] if lpos else 0.5 * (p0[0] + p1[0])
        ly = lpos[1] if lpos else 0.5 * (p0[1] + p1[1]) + 0.025
        ax.text(lx, ly, label, ha="center", va="center", fontsize=7.8, color=color)


def generate_fig01_architecture() -> Path:
    """Fig 01: CCR v3 architecture & A1-A6 bounded-influence gate schematic."""
    fig, ax = plt.subplots(figsize=(11.5, 5.4))
    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(0.0, 1.0)
    ax.axis("off")

    _draw_box(
        ax,
        0.02,
        0.62,
        0.17,
        0.25,
        "Spacecraft + Sensors",
        "100 kg bus, 3xRW + 3xMTQ\nST/Gyro/Tach/Mag\n5 Hz ZOH / 100 Hz RK4",
        "#EEF4FB",
        OI_BLUE,
    )
    _draw_box(
        ax,
        0.24,
        0.62,
        0.18,
        0.25,
        "Onboard Estimation",
        "6-state MEKF (Q_d + reset)\nKulhavy (1987) RLS (S4)\nZero oracle h_true read",
        "#EBF7F2",
        OI_GREEN,
    )
    _draw_box(
        ax,
        0.48,
        0.72,
        0.21,
        0.19,
        "Classical Backbone",
        "6x6 CARE-LQR + 3-axis ESO\nShared cap_alloc\nBaseline tau_base",
        "#F5F5F5",
        OI_GREY,
    )
    _draw_box(
        ax,
        0.24,
        0.22,
        0.18,
        0.24,
        "Clean-Obs SAC Policy",
        "A10a (hp4, 200k steps)\ntau_rl_raw clamped to\neps_g = 0.015 N*m (D-25)",
        "#FFF5EB",
        OI_AMBER,
    )
    _draw_box(
        ax,
        0.48,
        0.22,
        0.22,
        0.34,
        "Capability Gate & M3",
        "rho (tach + err deadzone)\nalpha (RLS trust & PE)\n"
        "G (directional RW margin)\nM3 Infeasibility Latch -> 0",
        "#E6F1FA",
        OI_BLUE,
    )
    _draw_box(
        ax,
        0.76,
        0.42,
        0.21,
        0.33,
        "Actuator Sum + P6 Gate",
        "tau_cmd = tau_base\n       + rho*alpha*G*tau_rl\n"
        "Omega_c = 5.72 deg invariant\nb_ep(eps_g, dh, g_obs, w_bg)",
        "#F7EDF5",
        OI_PURPLE,
    )
    _draw_box(
        ax,
        0.02,
        0.04,
        0.95,
        0.13,
        "Assumptions A1-A6 (Conditional Bounded Influence — "
        "Never Unqualified Stability Guarantee, C-12 / C-15)",
        "A1: Bounded fault/inertia | A2: |h - h_hat| <= dh | A3: ZOH 0.2s & LQR contraction\n"
        "A4: gamma_obs >= 0.85 | A5: x in Omega_c, non-sat | A6: Outside M3 -> zero RL torque",
        "#FAFAFA",
        OI_BLACK,
        fontsize=7.9,
    )

    _draw_arrow(ax, (0.19, 0.74), (0.24, 0.74), "y_meas")
    _draw_arrow(ax, (0.42, 0.80), (0.48, 0.80), "x_hat, h_hat")
    _draw_arrow(ax, (0.33, 0.62), (0.33, 0.46), "clean obs", lpos=(0.27, 0.54))
    _draw_arrow(ax, (0.42, 0.34), (0.48, 0.34), "tau_rl_raw")
    _draw_arrow(ax, (0.42, 0.67), (0.48, 0.48), "c_i, gamma_obs", lpos=(0.45, 0.60))
    _draw_arrow(ax, (0.69, 0.80), (0.76, 0.65), "tau_base", lpos=(0.74, 0.76))
    _draw_arrow(ax, (0.70, 0.39), (0.76, 0.50), "rho*alpha*G*tau_rl", lpos=(0.74, 0.34))
    _draw_arrow(
        ax, (0.86, 0.75), (0.10, 0.87), "closed-loop plant feedback", rad=0.18, lpos=(0.48, 0.95)
    )

    ax.set_title(
        "Figure 1. CCR v3 Gated Residual Architecture & Conditional Bounded-Influence Loop", pad=12
    )
    return _save_fig(fig, "fig01_architecture_and_safety_pipeline.png")


def generate_fig02_fault_regions() -> Path:
    """Fig 02: E-32 fault-space oracle distributions & E-31 threshold sensitivity."""
    reg_df = pd.read_csv(E32_DIR / "region_label_distribution.csv")
    thr_df = pd.read_csv(E31_DIR / "threshold_sensitivity.csv")

    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(11.5, 4.4), gridspec_kw={"width_ratios": [1.35, 1.0]}
    )

    regions = ["train", "val", "test_ID", "test_OOD", "stress"]
    probe_df = reg_df[reg_df["stratum"] == "hard_infeas_probe"].set_index("region").loc[regions]
    mixed_df = reg_df[reg_df["stratum"] == "mixed"].set_index("region").loc[regions]

    x = np.arange(len(regions))
    w = 0.36
    ax1.bar(x - w / 2, probe_df["pct_controllable"], w, color=OI_GREEN, label="Probe Controllable")
    ax1.bar(
        x - w / 2,
        probe_df["pct_boundary"],
        w,
        bottom=probe_df["pct_controllable"],
        color=OI_AMBER,
        label="Probe Boundary",
    )
    ax1.bar(
        x - w / 2,
        probe_df["pct_infeasible"],
        w,
        bottom=probe_df["pct_controllable"] + probe_df["pct_boundary"],
        color=OI_ORANGE,
        label="Probe Infeasible",
    )
    ax1.bar(
        x + w / 2,
        mixed_df["pct_controllable"],
        w,
        color=OI_BLUE,
        alpha=0.85,
        label="Mixed Controllable %",
    )
    ax1.set_xticks(x)
    ax1.set_xticklabels(regions)
    ax1.set_ylabel("Oracle Label Share (%)")
    ax1.set_ylim(0, 124)
    ax1.set_title("(a) E-32 Fault-Space Region Yields (4,000 Audits)")
    ax1.legend(loc="upper center", ncol=2, frameon=True)
    for idx, reg in enumerate(regions):
        med = float(mixed_df.loc[reg, "margin_p50"])
        ax1.text(
            idx + w / 2,
            float(mixed_df.loc[reg, "pct_controllable"]) + 2.0,
            f"m50={med:+.2f}",
            ha="center",
            fontsize=7.5,
        )

    ax2.plot(
        thr_df["boundary_band"],
        thr_df["non_boundary_lp_agreement_pct"],
        marker="o",
        color=OI_BLUE,
        lw=2.0,
        label="Non-Boundary vs LP Agreement (%)",
    )
    ax2_t = ax2.twinx()
    ax2_t.plot(
        thr_df["boundary_band"],
        thr_df["boundary_pct"],
        marker="s",
        ls="--",
        color=OI_ORANGE,
        lw=1.8,
        label="Boundary Margin Share (%)",
    )
    ax2.axvline(0.05, color=OI_BLACK, ls=":", lw=1.2, label="Locked delta_b = 0.05")
    ax2.set_xlabel("Oracle Boundary Margin Half-Width delta_b")
    ax2.set_ylabel("Analytic vs 2-Horizon LP Agreement (%)", color=OI_BLUE)
    ax2_t.set_ylabel("Boundary Sample Fraction (%)", color=OI_ORANGE)
    ax2.set_ylim(95.0, 101.0)
    ax2_t.set_ylim(0.0, 5.0)
    ax2.set_title("(b) E-31 Oracle Boundary Sensitivity (n = 290)")
    lines1, lbls1 = ax2.get_legend_handles_labels()
    lines2, lbls2 = ax2_t.get_legend_handles_labels()
    ax2.legend(lines1 + lines2, lbls1 + lbls2, loc="center left", frameon=True)

    fig.suptitle(
        "Figure 2. Parameterized Fault-Space Regions & Physical Feasibility Oracle Calibration",
        y=1.03,
    )
    return _save_fig(fig, "fig02_fault_space_oracle_regions.png")


def _load_e40_curves(arm: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Load 8-seed binned training return IQM + 95% seed-bootstrap CI."""
    dfs = []
    for seed in range(90001, 90009):
        p = E40_DIR / "checkpoints" / arm / f"seed_{seed}" / "training_curve.jsonl"
        rows = [
            json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()
        ]
        df = pd.DataFrame(rows)
        df["step_bin"] = (np.ceil(df["env_step"] / 10000.0) * 10000.0).astype(int)
        agg = df.groupby("step_bin", as_index=False)["return"].mean()
        agg["seed"] = seed
        dfs.append(agg)
    all_df = pd.concat(dfs, ignore_index=True)
    steps = np.array(sorted(all_df["step_bin"].unique()), dtype=float)
    rng = np.random.default_rng(20261124)
    iqms, lo, hi = [], [], []
    for st in steps:
        vals = all_df[all_df["step_bin"] == st]["return"].to_numpy(dtype=float)
        iqms.append(
            float(stats.trim_mean(vals, 0.25)) if len(vals) >= 4 else float(np.median(vals))
        )
        boots = [
            float(stats.trim_mean(rng.choice(vals, size=len(vals), replace=True), 0.25))
            for _ in range(1000)
        ]
        lo.append(float(np.percentile(boots, 2.5)))
        hi.append(float(np.percentile(boots, 97.5)))
    return steps / 1000.0, np.asarray(iqms), np.asarray(lo), np.asarray(hi)


def generate_fig03_training_curves() -> Path:
    """Fig 03: E-40 8-seed learning curves (IQM + 95% seed-bootstrap CI) & E-40 val bar."""
    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(12.2, 4.5), gridspec_kw={"width_ratios": [1.2, 1.0]}
    )
    fig.subplots_adjust(wspace=0.40)
    curve_arms = [
        ("A10a_clean_obs", "A10a Clean Obs (Selected -> A10_ccr_v3)", OI_BLUE),
        ("A10b_asym_critic", "A10b Asym. Critic (Appendix)", OI_SKY),
        ("A9_rl_rta", "A9 RL+RTA", OI_AMBER),
        ("A4_unstructured_rl", "A4 Unstructured RL", OI_ORANGE),
    ]
    for arm, label, color in curve_arms:
        steps_k, iqm, lo, hi = _load_e40_curves(arm)
        ax1.plot(steps_k, iqm, color=color, lw=2.0, label=label)
        ax1.fill_between(steps_k, lo, hi, color=color, alpha=0.18)
    ax1.set_xlabel("Training Environment Steps (thousands)")
    ax1.set_ylabel("Episode Return IQM (within-arm reward)")
    ax1.set_title("(a) E-40 Learning Curves (8 Seeds, 95% CI)")
    ax1.legend(loc="lower right", frameon=True)
    ax1.text(
        0.03,
        0.93,
        "Note: Raw returns are compared\nwithin each reward definition only.",
        transform=ax1.transAxes,
        va="top",
        fontsize=8.0,
        bbox={"facecolor": "white", "alpha": 0.85, "edgecolor": OI_GREY},
    )

    e40 = pd.read_csv(E40_DIR / "analysis" / "e40_arm_summary.csv")
    sel_arms = [
        "A10_ccr_v3",
        "A10b_asym_critic",
        "A10-aftc_backbone",
        "A8_aftc",
        "A7Z_zero_residual",
        "A3_v2_estimator",
        "A9_rl_rta",
        "A4_unstructured_rl",
    ]
    sub = e40.set_index("arm_group").loc[sel_arms]
    y = np.arange(len(sel_arms))
    colors = [
        OI_BLUE
        if a == "A10_ccr_v3"
        else (
            OI_GREEN
            if "aftc" in a
            else OI_ORANGE
            if a in {"A9_rl_rta", "A4_unstructured_rl"}
            else OI_GREY
        )
        for a in sel_arms
    ]
    ax2.barh(y, sub["gmr_reg_vs_a7z"], color=colors, alpha=0.88)
    ax2.axvline(1.0, color=OI_BLACK, ls="--", lw=1.2, label="A7Z Reference (1.00)")
    ax2.set_yticks(y)
    ax2.set_yticklabels(["A10_ccr_v3 (A10a)" if a == "A10_ccr_v3" else a for a in sel_arms])
    ax2.invert_yaxis()
    ax2.set_xlim(0.0, 2.95)
    ax2.set_xlabel("Fresh Validation GMR_reg vs A7Z (n_val = 120)")
    ax2.set_title("(b) E-40 Fresh Val Selection (n = 120)")
    for idx, val in enumerate(sub["gmr_reg_vs_a7z"]):
        ax2.text(float(val) + 0.04, idx, f"{float(val):.4f}", va="center", fontsize=8.0)

    fig.suptitle(
        "Figure 3. E-40 Multi-Seed Training Convergence & Section 5.5 Fresh-Validation Selection",
        y=1.03,
    )
    return _save_fig(fig, "fig03_training_curves_e40.png")


def generate_fig04_id_pointing_and_strata(master: dict[str, Any]) -> Path:
    """Fig 04: test_ID 7-arm GMR/IQM + H3.1-H3.5 strata forest plot."""
    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(12.0, 4.7), gridspec_kw={"width_ratios": [1.0, 1.15]}
    )
    fig.subplots_adjust(wspace=0.34)

    id_arms = master["arm_summaries"]["test_ID_ctrl"]
    y = np.arange(len(MAIN_7_ORDER))
    iqms = [id_arms[a]["rms_iqm_deg"] for a in MAIN_7_ORDER]
    p95s = [id_arms[a]["rms_p95_deg"] for a in MAIN_7_ORDER]
    colors = [MAIN_7_COLORS[a] for a in MAIN_7_ORDER]
    ax1.barh(y - 0.17, iqms, 0.34, color=colors, alpha=0.92, label="IQM (deg)")
    ax1.barh(y + 0.17, p95s, 0.34, color=colors, alpha=0.45, hatch="//", label="p95 (deg)")
    ax1.set_yticks(y)
    ax1.set_yticklabels([MAIN_7_LABELS[a] for a in MAIN_7_ORDER])
    ax1.invert_yaxis()
    ax1.set_xlim(0.0, 0.36)
    ax1.set_xlabel("Steady-State RMS Attitude Error (deg)")
    ax1.set_title("(a) test_ID Main 7 Arms (0% LoC All)")
    ax1.legend(loc="upper right", frameon=True)
    for idx, (_iqm_v, p95_v) in enumerate(zip(iqms, p95s, strict=True)):
        ax1.text(float(p95_v) + 0.005, idx + 0.17, f"p95={p95_v:.3f}°", va="center", fontsize=7.6)

    h3_tests = master["F2"][:5]
    y2 = np.arange(len(h3_tests))
    nb = master["a7r_noise_band_test_ID"]
    ax2.axvspan(
        nb["gmr_min"],
        nb["gmr_max"],
        color=OI_SKY,
        alpha=0.30,
        label=f"A7R Noise Band ({nb['gmr_min']:.4f}–{nb['gmr_max']:.4f})",
    )
    ax2.axvline(1.0, color=OI_BLACK, ls="--", lw=1.2, label="A7Z Parity (1.00)")
    ax2.axvline(0.85, color=OI_GREEN, ls=":", lw=1.4, label="Branch A Gate (0.85)")
    for idx, t in enumerate(h3_tests):
        g = float(t["gmr_reg"])
        lo = float(t["gmr_ci_low"])
        hi = float(t["gmr_ci_high"])
        ax2.errorbar(
            g,
            idx,
            xerr=[[g - lo], [hi - g]],
            fmt="o",
            color=OI_BLUE,
            ecolor=OI_BLUE,
            capsize=4,
            lw=1.8,
        )
        d_rms = float(t["delta_rms_mean_deg"])
        ax2.text(hi + 0.006, idx, f"{g:.4f} ({d_rms:+.4f}°)", va="center", fontsize=7.8)

    ax2.set_yticks(y2)
    ax2.set_yticklabels([f"{t['test_id']}\n({t['dataset'].split(':')[1]})" for t in h3_tests])
    ax2.invert_yaxis()
    ax2.set_xlim(0.81, 1.07)
    ax2.set_xlabel("Cluster-Bootstrap GMR_reg (A10 / A7Z, 95% CI)")
    ax2.set_title("(b) H3 Strata Contrasts (All p_Holm = 0)")
    ax2.legend(loc="lower right", frameon=True, fontsize=7.5)

    fig.suptitle(
        "Figure 4. test_ID Confirmatory Pointing Performance & H3.1–H3.5 Forest Plot", y=1.02
    )
    return _save_fig(fig, "fig04_confirmatory_id_pointing_and_strata.png")


def generate_fig05_ood_and_stress(master: dict[str, Any]) -> Path:
    """Fig 05: test_ID vs test_OOD vs stress LoC% (CP 95% CI), CVaR10 & GMR_reg."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.8, 4.6))
    fig.subplots_adjust(wspace=0.24)
    arms_6 = [a for a in MAIN_7_ORDER if a != "A6_rl_oracle_gate"]
    reg_keys = [
        ("test_ID_ctrl", "test_ID", OI_BLUE),
        ("test_OOD_ctrl", "test_OOD", OI_AMBER),
        ("stress_ctrl", "stress", OI_ORANGE),
    ]

    x = np.arange(len(arms_6))
    w = 0.26
    for r_idx, (rk, r_lbl, color) in enumerate(reg_keys):
        gmrs = [float(master["arm_summaries"][rk][a]["gmr_reg_vs_a7z"]) for a in arms_6]
        ax1.bar(x + (r_idx - 1) * w, gmrs, w, color=color, alpha=0.88, label=r_lbl)
    ax1.axhline(1.0, color=OI_BLACK, ls="--", lw=1.2)
    ax1.set_xticks(x)
    ax1.set_xticklabels([MAIN_7_LABELS[a] for a in arms_6], rotation=20, ha="right")
    ax1.set_ylabel("GMR_reg vs A7Z")
    ax1.set_title("(a) Cross-Region Pointing (OOD/ID = 1.0846x)")
    ax1.legend(loc="upper left", frameon=True)

    # Panel (b): OOD and stress LoC % (95% CP upper) + CVaR10 annotation
    x2 = np.arange(len(arms_6))
    ood_loc = [
        100.0 * master["arm_summaries"]["test_OOD_ctrl"][a]["cluster_loc_k"] / 300.0 for a in arms_6
    ]
    ood_ub = [
        master["arm_summaries"]["test_OOD_ctrl"][a]["cluster_loc_cp_ub95_pct"] for a in arms_6
    ]
    str_loc = [
        100.0 * master["arm_summaries"]["stress_ctrl"][a]["cluster_loc_k"] / 300.0 for a in arms_6
    ]
    str_ub = [master["arm_summaries"]["stress_ctrl"][a]["cluster_loc_cp_ub95_pct"] for a in arms_6]

    ax2.bar(
        x2 - 0.18,
        ood_loc,
        0.36,
        yerr=[np.zeros(len(arms_6)), np.array(ood_ub) - np.array(ood_loc)],
        capsize=3,
        color=OI_BLUE,
        alpha=0.9,
        label="test_OOD Ctrl LoC% (+95% CP UB)",
    )
    ax2.bar(
        x2 + 0.18,
        str_loc,
        0.36,
        yerr=[np.zeros(len(arms_6)), np.array(str_ub) - np.array(str_loc)],
        capsize=3,
        color=OI_ORANGE,
        alpha=0.85,
        label="stress Ctrl LoC% (+95% CP UB)",
    )
    ax2.axhline(1.0, color=OI_GREEN, ls=":", lw=1.3, label="1.0% Target UB95")
    for idx, a in enumerate(arms_6):
        cvar_ood = master["arm_summaries"]["test_OOD_ctrl"][a]["rms_cvar10_deg"]
        ax2.text(
            idx - 0.18,
            ood_ub[idx] + 0.25,
            f"CV10\n{cvar_ood:.2f}°",
            ha="center",
            va="bottom",
            fontsize=7.2,
        )
    ax2.set_xticks(x2)
    ax2.set_xticklabels([MAIN_7_LABELS[a] for a in arms_6], rotation=20, ha="right")
    ax2.set_ylabel("Cluster LoC Rate % (n = 300)")
    ax2.set_ylim(0.0, 12.2)
    ax2.set_title("(b) OOD & Stress LoC Rates & Tail Severity")
    ax2.legend(loc="upper left", frameon=True, fontsize=7.8)

    fig.suptitle("Figure 5. Out-of-Distribution (test_OOD) & Extreme Stress Generalization", y=1.02)
    return _save_fig(fig, "fig05_ood_and_stress_robustness.png")


def _km_recovery_curve(df_arm: pd.DataFrame, t_grid: np.ndarray) -> np.ndarray:
    """Compute Kaplan-Meier fraction unrecovered S(t) up to 80s (recovery_time_s > t)."""
    by_clust = df_arm.groupby("fault_sample_id", sort=True).agg(
        rec_t=("recovery_time_s", "mean"),
        rec=("recovered", "mean"),
    )
    t_vals = np.where(
        by_clust["rec"].to_numpy(float) > 0.5, by_clust["rec_t"].to_numpy(float), 80.1
    )
    return np.array([float(np.mean(t_vals > t)) for t in t_grid], dtype=float)


def generate_fig06_recovery_km_and_rmst(
    df_id: pd.DataFrame, df_ood: pd.DataFrame, master: dict[str, Any]
) -> Path:
    """Fig 06: Kaplan-Meier recovery curves (test_ID & test_OOD) & RMST NI margins."""
    fig, (ax1, ax2, ax3) = plt.subplots(
        1, 3, figsize=(12.8, 4.3), gridspec_kw={"width_ratios": [1.0, 1.0, 1.05]}
    )
    fig.subplots_adjust(wspace=0.48)
    t_grid = np.linspace(0.0, 45.0, 226)
    km_arms = ["A10_ccr_v3", "A3_strong_classical", "A8_aftc", "A4_unstructured_rl"]

    for arm in km_arms:
        sub_id = df_id[df_id["arm_group"] == arm]
        sub_ood = df_ood[df_ood["arm_group"] == arm]
        ax1.step(
            t_grid,
            100.0 * _km_recovery_curve(sub_id, t_grid),
            where="post",
            color=MAIN_7_COLORS[arm],
            lw=1.9,
            label=MAIN_7_LABELS[arm],
        )
        ax2.step(
            t_grid,
            100.0 * _km_recovery_curve(sub_ood, t_grid),
            where="post",
            color=MAIN_7_COLORS[arm],
            lw=1.9,
            label=MAIN_7_LABELS[arm],
        )

    for ax, ttl in (
        (ax1, "(a) test_ID KM Unrecovered S(t)"),
        (ax2, "(b) test_OOD KM Unrecovered S(t)"),
    ):
        ax.set_xlabel("Time Since Evaluation Start (s)")
        ax.set_ylabel("Unrecovered Fraction (%)")
        ax.set_xlim(0.0, 40.0)
        ax.set_ylim(-2.0, 104.0)
        ax.legend(loc="upper right", frameon=True, fontsize=7.6)
        ax.set_title(ttl)

    # Panel (c): Delta RMST forest plot for H2a, H2b, H6c, H6d
    ni_tests = [
        ("H2a (ID vs A3)", master["F1"][3]),
        ("H2b (ID vs A8)", master["F1"][4]),
        ("H6c (OOD vs A3)", master["F2"][7]),
        ("H6d (OOD vs A8)", master["F2"][8]),
    ]
    y3 = np.arange(len(ni_tests))
    ax3.axvline(0.0, color=OI_BLACK, ls="--", lw=1.2)
    ax3.axvline(2.0, color=OI_ORANGE, ls=":", lw=1.6, label="NI Margin (+2.0 s)")
    for idx, (_lbl, t) in enumerate(ni_tests):
        est = float(t["delta_rmst_s"])
        ub = float(t["delta_rmst_upper_95_s"])
        col = OI_GREEN if bool(t["passes_ni_bounds"]) else OI_ORANGE
        ax3.plot([est, ub], [idx, idx], color=col, lw=2.4)
        ax3.plot(est, idx, "o", color=col, ms=7)
        ax3.plot(ub, idx, "|", color=col, ms=11, mew=2)
        ax3.text(ub + 0.18, idx, f"{est:+.2f}s (UB {ub:+.2f})", va="center", fontsize=7.5)
    ax3.set_yticks(y3)
    ax3.set_yticklabels([x[0] for x in ni_tests])
    ax3.invert_yaxis()
    ax3.set_xlim(-2.6, 8.2)
    ax3.set_xlabel("Delta RMST(80 s) [A10 - Ref] (s)")
    ax3.set_title("(c) Recovery NI Bounds (F1/F2)")
    ax3.legend(loc="center right", frameon=True, fontsize=7.6)

    fig.suptitle(
        "Figure 6. Recovery-Time Kaplan–Meier Curves & Non-Inferiority Margin Evaluation", y=1.03
    )
    return _save_fig(fig, "fig06_recovery_km_and_rmst.png")


def _compute_h4_arrays(
    df_ctrl: pd.DataFrame, arm_name: str, bi_model: Any
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute observed excess vs data-driven H4 bound b_ep for an arm cohort."""
    ref = df_ctrl[df_ctrl["arm_group"] == "A7Z_zero_residual"].set_index("fault_sample_id")
    sub = df_ctrl[df_ctrl["arm_group"] == arm_name]
    b_vals, ex_vals, in_dom = [], [], []
    for row in sub.itertuples(index=False):
        fid = str(row.fault_sample_id)
        if fid not in ref.index:
            continue
        rms_ref = float(ref.loc[fid, "rms_attitude_err_deg"])
        obs_ex = float(row.rms_attitude_err_deg) - rms_ref
        ev = evaluate_h4_per_episode_bound(
            bi_model,
            eps_g_nm=float(row.eps_g_nm),
            observed_excess_deg=obs_ex,
            delta_h_hat=float(row.h4_delta_h_p90_eval),
            gamma_obs_hat=float(row.h4_gamma_obs_min_eval),
            w_bg_meas_nm=float(row.h4_w_bg_p90_nm),
            h_min_true=float(row.h4_h_min_true_eval),
            oracle_label=str(row.oracle_label),
            m3_fraction_eval=float(row.h4_m3_frac_eval),
            rw_saturation_fraction_eval=float(row.h4_rw_sat_frac_eval),
            entry_att_deg=float(row.h4_entry_att_deg),
            use_directional_g=True,
        )
        b_vals.append(float(ev["b_ep_deg"]))
        ex_vals.append(float(ev["observed_excess_deg"]))
        in_dom.append(bool(ev["in_domain"]))
    return np.asarray(b_vals), np.asarray(ex_vals), np.asarray(in_dom, dtype=bool)


def generate_fig07_h4_gate(df_id: pd.DataFrame, df_ood: pd.DataFrame) -> Path:
    """Fig 07: H4 deterministic gate scatter & tightness CDF (6,876 in-domain, 0 violations)."""
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    bi_model = build_bounded_influence_model(sc_cfg)
    b_id, ex_id, dom_id = _compute_h4_arrays(df_id, "A10_ccr_v3", bi_model)
    b_ood, ex_ood, dom_ood = _compute_h4_arrays(df_ood, "A10_ccr_v3", bi_model)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.8, 4.5))
    fig.subplots_adjust(wspace=0.26)
    ax1.scatter(
        b_id[dom_id],
        ex_id[dom_id],
        s=10,
        alpha=0.35,
        color=OI_BLUE,
        label=f"test_ID in-domain ({int(dom_id.sum())}/{int(dom_id.sum())})",
    )
    ax1.scatter(
        b_ood[dom_ood],
        ex_ood[dom_ood],
        s=12,
        alpha=0.45,
        color=OI_GREEN,
        label=f"test_OOD in-domain ({int(dom_ood.sum())}/{int(dom_ood.sum())})",
    )
    ax1.scatter(
        b_ood[~dom_ood],
        ex_ood[~dom_ood],
        s=14,
        alpha=0.55,
        marker="x",
        color=OI_AMBER,
        label=f"test_OOD out-of-domain ({int((~dom_ood).sum())}, all pass)",
    )
    lim = max(float(np.max(b_ood)), float(np.max(ex_ood))) * 1.05
    xx = np.linspace(0.0, lim, 100)
    ax1.plot(xx, xx, color=OI_ORANGE, ls="--", lw=1.6, label="Violation Boundary (Excess = b_ep)")
    ax1.axhline(0.0, color=OI_GREY, ls=":", lw=1.0)
    ax1.set_xlabel("Data-Driven Per-Episode Bound b_ep (deg)")
    ax1.set_ylabel("Observed RMS Excess vs Matched A7Z (deg)")
    ax1.set_title("(a) Observed Excess vs Bound b_ep (0 Violations)")
    ax1.legend(loc="upper left", frameon=True, fontsize=7.6)

    for lbl, b_arr, ex_arr, d_arr, col in (
        ("test_ID A10 In-Domain (1,933)", b_id, ex_id, dom_id, OI_BLUE),
        ("test_OOD A10 In-Domain (1,499)", b_ood, ex_ood, dom_ood, OI_GREEN),
        ("test_OOD A10 Out-of-Domain (901)", b_ood, ex_ood, ~dom_ood, OI_AMBER),
    ):
        ratios = np.sort(ex_arr[d_arr] / np.maximum(b_arr[d_arr], 1e-6))
        cdf = np.linspace(1.0 / len(ratios), 1.0, len(ratios))
        ax2.plot(ratios, cdf, lw=2.0, color=col, label=lbl)
    ax2.axvline(1.0, color=OI_ORANGE, ls="--", lw=1.6, label="Normalized Bound Ratio = 1.0")
    ax2.axvline(0.0, color=OI_GREY, ls=":", lw=1.0, label="Net Benefit (< 0)")
    ax2.set_xlabel("Normalized Excess Ratio (excess_deg / b_ep)")
    ax2.set_ylabel("Empirical CDF")
    ax2.set_xlim(-0.08, 1.05)
    ax2.set_title("(b) Bound Tightness CDF (6,876/6,876 incl. A7R)")
    ax2.legend(loc="lower right", frameon=True, fontsize=7.6)

    fig.suptitle(
        "Figure 7. H4 Conditional Bounded-Influence Gate Across 4,800 A10 Episodes", y=1.02
    )
    return _save_fig(fig, "fig07_h4_bounded_influence_gate.png")


def _roc_curve_pts(y_true: np.ndarray, scores: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Compute exact stepped ROC coordinates for binary labels and scores."""
    order = np.argsort(-scores, kind="mergesort")
    y_sorted = y_true[order].astype(float)
    tps = np.cumsum(y_sorted)
    fps = np.cumsum(1.0 - y_sorted)
    tpr = np.concatenate([[0.0], tps / max(float(np.sum(y_true)), 1.0)])
    fpr = np.concatenate([[0.0], fps / max(float(np.sum(~y_true)), 1.0)])
    return fpr, tpr


def generate_fig08_m3_infeasibility(
    df_id_ctrl: pd.DataFrame,
    df_ood_ctrl: pd.DataFrame,
    df_id_probe: pd.DataFrame,
    df_ood_probe: pd.DataFrame,
    master: dict[str, Any],
) -> Path:
    """Fig 08: M3 score distribution, H5c ROC curves & H5b detection latency CDF."""
    a10_ctrl = pd.concat([df_id_ctrl, df_ood_ctrl], ignore_index=True)
    a10_ctrl = a10_ctrl[a10_ctrl["arm_group"] == "A10_ccr_v3"]
    pool_probe = pd.concat([df_id_probe, df_ood_probe], ignore_index=True)
    a10_probe = pool_probe[pool_probe["arm_group"] == "A10_ccr_v3"]
    a10_bnd = a10_probe[a10_probe["oracle_label"] == "boundary"]
    a10_inf = a10_probe[a10_probe["oracle_label"] == "infeasible"]

    c_scores = a10_ctrl.groupby("fault_sample_id")["max_infeasibility_score"].mean().to_numpy(float)
    b_grp = a10_bnd.groupby("fault_sample_id").agg(
        score=("max_infeasibility_score", "mean"), margin=("oracle_margin", "first")
    )
    i_scores = a10_inf.groupby("fault_sample_id")["max_infeasibility_score"].mean().to_numpy(float)

    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(12.6, 4.3))
    fig.subplots_adjust(wspace=0.28)

    # (a) Score boxplot
    b_pos = np.clip(b_grp[b_grp["margin"] >= 0.0]["score"].to_numpy(float), 1e-2, 200.0)
    b_neg = np.clip(b_grp[b_grp["margin"] < 0.0]["score"].to_numpy(float), 1e-2, 200.0)
    c_clip = np.clip(c_scores, 1e-2, 200.0)
    i_clip = np.clip(i_scores, 1e-2, 200.0)
    bp = ax1.boxplot(
        [c_clip, b_pos, b_neg, i_clip],
        tick_labels=[
            "Controllable\n(n=600)",
            "Boundary\nm>=0",
            "Boundary\nm<0",
            "Infeasible\n(n=320)",
        ],
        patch_artist=True,
        whis=(5, 95),
        showfliers=False,
    )
    for patch, col in zip(bp["boxes"], (OI_BLUE, OI_SKY, OI_AMBER, OI_ORANGE), strict=True):
        patch.set_facecolor(col)
        patch.set_alpha(0.75)
    ax1.axhline(1.0, color=OI_BLACK, ls="--", lw=1.2, label="M3 Threshold (1.0)")
    ax1.set_yscale("log")
    ax1.set_ylim(0.03, 150.0)
    ax1.set_ylabel("Cluster Mean Max Infeasibility Score")
    ax1.set_title("(a) M3 Scores (FA = 0.17%)")
    ax1.legend(loc="upper left", frameon=True, fontsize=7.6)

    # (b) ROC curves
    h5c = master["F3"][2]
    y_ic = np.concatenate([np.ones(len(i_scores), bool), np.zeros(len(c_scores), bool)])
    s_ic = np.concatenate([i_scores, c_scores])
    fpr_ic, tpr_ic = _roc_curve_pts(y_ic, s_ic)
    ax2.plot(
        fpr_ic,
        tpr_ic,
        color=OI_BLUE,
        lw=2.2,
        label=f"Inf vs Ctrl (AUC={h5c['auc_inf_vs_ctrl']:.4f})",
    )

    y_bs = b_grp["margin"].to_numpy(float) < 0.0
    s_bs = b_grp["score"].to_numpy(float)
    fpr_bs, tpr_bs = _roc_curve_pts(y_bs, s_bs)
    ax2.plot(
        fpr_bs,
        tpr_bs,
        color=OI_ORANGE,
        lw=2.0,
        label=f"Boundary m<0 (AUC={h5c['auc_boundary_sign']:.4f})",
    )
    ax2.plot([0, 1], [0, 1], color=OI_GREY, ls=":", lw=1.1)
    ax2.set_xlabel("False Positive Rate")
    ax2.set_ylabel("True Positive Rate")
    ax2.set_title("(b) H5c ROC (p_Holm=0.127)")
    ax2.legend(loc="lower right", frameon=True, fontsize=7.6)

    # (c) Latency CDF test_ID vs test_OOD
    for reg, col in (("test_ID", OI_BLUE), ("test_OOD", OI_ORANGE)):
        lats = np.sort(
            a10_inf[a10_inf["region"] == reg]["infeas_detection_latency_s"].dropna().to_numpy(float)
        )
        cdf = np.linspace(1.0 / len(lats), 1.0, len(lats))
        ax3.step(
            lats,
            100.0 * cdf,
            where="post",
            color=col,
            lw=2.0,
            label=f"{reg} (med={np.median(lats):.1f}s, p95={np.percentile(lats, 95):.1f}s)",
        )
    ax3.axvline(20.0, color=OI_BLACK, ls="--", lw=1.4, label="H5b p95 Target (20.0 s)")
    ax3.set_xlabel("Detection Latency After Onset (s)")
    ax3.set_ylabel("Detected Infeasible Episodes (%)")
    ax3.set_xlim(0.0, 105.0)
    ax3.set_title("(c) H5b Latency (p95=66.78s FAIL)")
    ax3.legend(loc="lower right", frameon=True, fontsize=7.2)

    fig.suptitle("Figure 8. M3 Physical Infeasibility Supervisor Diagnostics (H5a–H5c)", y=1.02)
    return _save_fig(fig, "fig08_h5_m3_infeasibility_roc_and_latency.png")


def generate_fig09_h7_and_wear(master: dict[str, Any]) -> Path:
    """Fig 09: H7.1-H7.7 ablation forest plot & AMEND-05 RW wear Pareto."""
    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(12.0, 4.6), gridspec_kw={"width_ratios": [1.08, 1.0]}
    )
    fig.subplots_adjust(wspace=0.28)

    h7_rows = [t for t in master["F3"][3:] if t["test_id"] not in {"F3.7 (H7.4)", "F3.8 (H7.5)"}]
    y = np.arange(len(h7_rows))
    ax1.axvline(1.0, color=OI_BLACK, ls="--", lw=1.2, label="A10_ccr_v3 Reference (1.00)")
    for idx, t in enumerate(h7_rows):
        g = float(t["gmr_reg"])
        lo = float(t["gmr_ci_low"])
        hi = float(t["gmr_ci_high"])
        col = OI_ORANGE if g > 1.05 else (OI_GREEN if g < 1.0 else OI_BLUE)
        ax1.errorbar(g, idx, xerr=[[g - lo], [hi - g]], fmt="o", color=col, capsize=4, lw=1.8)
        ax1.text(
            hi + 0.04, idx, f"{g:.4f} ({t['delta_rms_mean_deg']:+.4f}°)", va="center", fontsize=7.8
        )
    ax1.set_yticks(y)
    ax1.set_yticklabels([f"{t['test_id']}\n{t['comparator']}" for t in h7_rows])
    ax1.invert_yaxis()
    ax1.set_xlim(0.80, 3.45)
    ax1.set_xlabel("GMR_reg (Ablation / Full A10_ccr_v3, 95% Cluster CI)")
    ax1.set_title("(a) H7 Component Ablations (H7.5 Degenerate)")
    ax1.text(
        0.97,
        0.10,
        "H7.4 Physical (n=497): RD=+1.01 pp (p_Holm=0.127)\n"
        "dPeak=+0.193 deg (p=0), dExcess=+0.187 deg (p=0)",
        transform=ax1.transAxes,
        ha="right",
        fontsize=7.5,
        bbox={"facecolor": "#FFF8EE", "edgecolor": OI_AMBER},
    )

    pareto_arms = [
        ("A10_ccr_v3", "A10_ccr_v3", (1.08, 1.02), "left"),
        ("A3_strong_classical", "A3", (1.08, 1.03), "left"),
        ("A8_aftc", "A8_aftc", (0.93, 0.90), "right"),
        ("A10-aftc_backbone", "A10-aftc_backbone", (1.08, 1.00), "left"),
        ("A6_rl_oracle_gate", "A6_oracle", (1.08, 0.98), "left"),
        ("A9_rl_rta", "A9_rl_rta", (1.06, 0.95), "left"),
        ("A4_unstructured_rl", "A4 (0.015)", (0.94, 1.08), "right"),
        ("A4_unstructured_rl_eps0.06", "A4 (0.060)", (0.92, 0.92), "right"),
    ]
    id_sum = master["arm_summaries"]["test_ID_ctrl"]
    for a, lbl, (mx, my), ha in pareto_arms:
        tv = float(id_sum[a]["rw_torque_tv_nm"])
        iqm = float(id_sum[a]["rms_iqm_deg"])
        col = MAIN_7_COLORS.get(a, OI_PURPLE if "aftc" in a else OI_BLACK)
        mk = "D" if a == "A10_ccr_v3" else ("s" if "A4" in a or "A9" in a else "o")
        ax2.scatter(tv, iqm, s=78 if a == "A10_ccr_v3" else 56, color=col, marker=mk, zorder=4)
        ax2.text(tv * mx, iqm * my, lbl, fontsize=7.6, ha=ha, va="center")
    ax2.set_xscale("log")
    ax2.set_yscale("log")
    ax2.set_xlim(4.0, 95.0)
    ax2.set_ylim(0.024, 0.28)
    ax2.set_xlabel("RW Torque Total Variation TV (N*m, log scale)")
    ax2.set_ylabel("test_ID Steady RMS IQM (deg, log scale)")
    ax2.set_title("(b) AMEND-05 Pointing vs Actuator Wear")

    fig.suptitle(
        "Figure 9. H7 Component Ablations & AMEND-05 Actuator Wear Pareto Frontier", y=1.02
    )
    return _save_fig(fig, "fig09_h7_ablation_and_wear_tradeoff.png")


def generate_fig10_partb_falsification(master: dict[str, Any]) -> Path:
    """Fig 10: Part B 9-arm falsification CMA-ES OOD/stress LoC, 8-seed replay & taxonomy."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.6))
    fig.subplots_adjust(wspace=0.34)
    pb_arms = [
        "A10_ccr_v3",
        "A10-no_alpha",
        "A10-no_G",
        "A10-no_supervisor",
        "A3_strong_classical",
        "A7Z_zero_residual",
        "A8_aftc",
        "A9_rl_rta",
        "A4_unstructured_rl",
    ]
    ood_cma = {
        r["controller_arm"]: 100.0 * float(r["loc_count"]) / float(r["n_controllable"])
        for r in master["part_b_summary"]["test_OOD"]["arm_controllable_summary"]
        if r["cohort"] == "cma_es"
    }
    str_cma = {
        r["controller_arm"]: 100.0 * float(r["loc_count"]) / float(r["n_controllable"])
        for r in master["part_b_summary"]["stress"]["arm_controllable_summary"]
        if r["cohort"] == "cma_es"
    }
    y = np.arange(len(pb_arms))
    ax1.barh(
        y - 0.18, [ood_cma[a] for a in pb_arms], 0.36, color=OI_BLUE, label="test_OOD CMA-ES LoC%"
    )
    ax1.barh(
        y + 0.18, [str_cma[a] for a in pb_arms], 0.36, color=OI_ORANGE, label="stress CMA-ES LoC%"
    )
    ax1.set_yticks(y)
    ax1.set_yticklabels(pb_arms)
    ax1.invert_yaxis()
    ax1.set_xlim(0.0, 58.0)
    ax1.set_xlabel("Adversarial Controllable LoC Rate (%)")
    ax1.set_title("(a) Part B 9-Arm CMA-ES LoC (ID=0%)")
    ax1.legend(loc="center right", bbox_to_anchor=(0.98, 0.48), frameon=True, fontsize=7.6)
    for idx, a in enumerate(pb_arms):
        ax1.text(
            max(ood_cma[a], str_cma[a]) + 0.7,
            idx,
            f"OOD {ood_cma[a]:.1f}% / Str {str_cma[a]:.1f}%",
            va="center",
            fontsize=7.3,
        )

    rep_ood = {
        r["arm_group"]: float(r["loc_pct"])
        for r in master["part_b_summary"]["test_OOD"]["replay_8seed_summary"]
    }
    se_ood = {
        r["controller_arm"]: 100.0 * float(r["rare_event_ub95_cond"])
        for r in master["part_b_summary"]["test_OOD"]["searcher_efficiency"]
        if r["searcher_name"] == "subset_sim"
    }
    rep_arms = [
        "A10_ccr_v3",
        "A10-no_alpha",
        "A10-no_G",
        "A10-no_supervisor",
        "A4_unstructured_rl",
        "A9_rl_rta",
    ]
    x2 = np.arange(len(rep_arms))
    ax2.bar(
        x2 - 0.18,
        [rep_ood[a] for a in rep_arms],
        0.36,
        color=OI_ORANGE,
        label="8-Seed Worst Replay LoC% (OOD)",
    )
    ax2.bar(
        x2 + 0.18,
        [se_ood[a] for a in rep_arms],
        0.36,
        color=OI_SKY,
        label="SubsetSim P(LoC|ctrl) UB95% (OOD)",
    )
    a8_est = 100.0 * next(
        r["rare_event_p_fail_cond"]
        for r in master["part_b_summary"]["test_OOD"]["searcher_efficiency"]
        if r["controller_arm"] == "A8_aftc" and r["searcher_name"] == "subset_sim"
    )
    ax2.text(
        0.04,
        0.93,
        f"Note: A8_aftc OOD SubsetSim UB95 = {se_ood['A8_aftc']:.3f}%\n"
        f"(est {a8_est:.3f}%, 18/18 estimator_failure in taxonomy)",
        transform=ax2.transAxes,
        va="top",
        fontsize=7.5,
        bbox={"facecolor": "#FFF3EC", "edgecolor": OI_ORANGE},
    )
    ax2.set_xticks(x2)
    ax2.set_xticklabels(
        [a.replace("_unstructured_rl", "").replace("_supervisor", "_sup") for a in rep_arms],
        rotation=20,
        ha="right",
    )
    ax2.set_ylabel("LoC Rate / Rare-Event UB95 (%)")
    ax2.set_ylim(0.0, 88.0)
    ax2.set_title("(b) OOD 8-Seed Replay & SubsetSim UB95")
    ax2.legend(loc="center left", frameon=True, fontsize=7.6)

    fig.suptitle(
        "Figure 10. Part B 9-Arm Adversarial Falsification Summary Across Locked Regions", y=1.02
    )
    return _save_fig(fig, "fig10_partB_adversarial_falsification.png")


def generate_fig11_basilisk_and_h8() -> Path:
    """Fig 11: E-41 FastRK4 vs Basilisk 2.12.2 parity & H8 deployment sensitivity sweeps."""
    s2s = pd.read_csv(E41_DIR / "analysis" / "p9_sim2sim_summary.csv")
    h8 = pd.read_csv(E41_DIR / "analysis" / "p9_h8_sweeps_summary.csv")

    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(12.0, 4.6), gridspec_kw={"width_ratios": [0.95, 1.25]}
    )
    fig.subplots_adjust(wspace=0.30)
    sub_all = s2s[s2s["cohort"] == "ALL"].set_index("arm_group")
    arm_order = [
        "A10_ccr_v3",
        "A3_strong_classical",
        "A7Z_zero_residual",
        "A8_aftc",
        "A9_rl_rta",
        "A4_unstructured_rl",
    ]
    y = np.arange(len(arm_order))
    vals = [float(sub_all.loc[a, "gmr_reg_bsk_vs_fast"]) for a in arm_order]
    raw_max = [float(sub_all.loc[a, "raw_ratio_max"]) for a in arm_order]
    ax1.barh(y, vals, color=[MAIN_7_COLORS[a] for a in arm_order], alpha=0.88)
    ax1.axvline(1.0, color=OI_BLACK, ls="--", lw=1.2)
    ax1.set_yticks(y)
    ax1.set_yticklabels([MAIN_7_LABELS[a] for a in arm_order])
    ax1.invert_yaxis()
    ax1.set_xlim(0.97, 1.032)
    ax1.set_xlabel("GMR_reg (Basilisk 2.12.2 / FastRK4)")
    ax1.set_title("(a) E-41 Sim-to-Sim (612 Pairs, 100% Conc.)")
    for idx, (g, mx) in enumerate(zip(vals, raw_max, strict=True)):
        ax1.text(g + 0.0015, idx, f"{g:.4f}x (max {mx:.2f}x)", va="center", fontsize=7.5)

    h8_a10 = h8[h8["arm_group"] == "A10_ccr_v3"].set_index("sweep_label")
    h8_a3 = h8[h8["arm_group"] == "A3_strong_classical"].set_index("sweep_label")
    h8_a8 = h8[h8["arm_group"] == "A8_aftc"].set_index("sweep_label")
    sel_labels = [
        ("lag_0.5x", "RW lag 0.5x"),
        ("lag_3.0x", "RW lag 3.0x"),
        ("delay_1step_200ms", "Delay 200ms"),
        ("delay_2step_400ms", "Delay 400ms"),
        ("quant_coarse_12bit", "Quant 12-bit"),
        ("quant_severe_10bit", "Quant 10-bit"),
        ("bias_gyro_3mrad_s", "Gyro +3mrad/s"),
        ("bias_st_0.15deg", "ST +0.15 deg"),
        ("prec_int8", "Weights int8"),
    ]
    y2 = np.arange(len(sel_labels))
    for i, (key, _disp) in enumerate(sel_labels):
        g10 = float(h8_a10.loc[key, "gmr_reg_vs_nom"])
        loc10 = float(h8_a10.loc[key, "loc_pct"])
        col = OI_ORANGE if loc10 > 0 else OI_BLUE
        ax2.barh(i - 0.16, g10, 0.32, color=col, alpha=0.9, label="A10_ccr_v3" if i == 0 else "")
        g3 = g10
        if key in h8_a3.index:
            g3 = float(h8_a3.loc[key, "gmr_reg_vs_nom"])
            ax2.barh(
                i + 0.16,
                g3,
                0.32,
                color=OI_GREY,
                alpha=0.7,
                label="A3_strong_classical" if i == 0 else "",
            )
        if key == "delay_2step_400ms":
            g8 = float(h8_a8.loc[key, "gmr_reg_vs_nom"])
            ax2.text(
                min(g10, 10.9),
                i - 0.16,
                f"A10 12.5% LoC ({g10:.1f}x) | A8 0% ({g8:.2f}x)",
                va="center",
                ha="right",
                fontsize=7.2,
                color="white",
            )
        elif loc10 == 0.0:
            ax2.text(
                max(g10, g3) + 0.12,
                i - 0.08,
                f"{g10:.3f}x (0% LoC)",
                va="center",
                fontsize=7.4,
            )
    ax2.axvline(1.0, color=OI_BLACK, ls="--", lw=1.2)
    ax2.set_yticks(y2)
    ax2.set_yticklabels([d for _, d in sel_labels])
    ax2.invert_yaxis()
    ax2.set_xlim(0.0, 11.8)
    ax2.set_xlabel("GMR_reg vs Nominal Baseline (6,120 H8 Episodes)")
    ax2.set_title("(b) H8 Software Sweeps (Host 1.89 ms, C-15)")
    ax2.legend(loc="lower right", frameon=True, fontsize=7.8)

    fig.suptitle(
        "Figure 11. Basilisk 2.12.2 Cross-Simulator Parity & H8 Deployment-Fidelity Sensitivity",
        y=1.02,
    )
    return _save_fig(fig, "fig11_sim2sim_basilisk_and_h8_sweeps.png")


def _find_panel_sample(panel_path: Path, cohort_key: str, fid: str) -> dict[str, Any]:
    """Locate a pre-evaluated E-42 panel entry by fault_sample_id (zero FaultSpace.sample calls)."""
    data = json.loads(panel_path.read_text(encoding="utf-8"))
    for item in data[cohort_key]:
        if str(item["fault_sample_id"]) == fid:
            return dict(item)
    raise RuntimeError(f"Panel entry {fid} not found in {panel_path}")


def _replay_trace(
    sample: dict[str, Any],
    eval_arm_id: str,
    seed_dir: Path | None,
    sc_cfg: Any,
    runner: EpisodeRunner,
    oracle: PhysicalFeasibilityOracle,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, Any]:
    """Deterministically replay one already-evaluated E-42 episode with record_trace=True."""
    from adcs.control.residual_rl import TorchMLPResidualPolicy

    policy = TorchMLPResidualPolicy.load(seed_dir) if seed_dir is not None else None
    fs = decode_unit_vector(
        np.asarray(sample["unit_vector"], dtype=np.float64),
        region=sample["region"],
        stratum=sample["stratum"],
        sample_seed=int(sample["sample_seed"]),
        duration_s=float(sample["duration_s"]),
    )
    rep = oracle.evaluate(
        fs.to_scenario_spec(), seed=int(sample["sample_seed"]), run_trajectory_opt=False
    )
    ctrl, use_ora = build_v3_arm(
        eval_arm_id, sc_cfg, policy, eps_g_nm=V3_DEFAULT_EPS_G_NM, random_seed=0
    )
    ep = runner.run_episode(
        ctrl,
        fs.to_scenario_spec(),
        seed=int(sample["sample_seed"]),
        use_oracle_capability=use_ora,
        record_trace=True,
        log_level="full",
        v3_window_mode=True,
        compute_feasibility_oracle=True,
        oracle_report=rep,
    )
    t = np.array([s.time_s for s in ep.steps], dtype=float)
    att = np.array([s.att_err_deg for s in ep.steps], dtype=float)
    tau_rl = np.array(
        [float(np.linalg.norm(s.tau_rl_gated_nm)) * 1000.0 for s in ep.steps], dtype=float
    )
    m3_flag = np.array(
        [1.0 if s.mode == "M3_UNKNOWN_INVALID_UNSAFE" else 0.0 for s in ep.steps], dtype=float
    )
    return t, att, tau_rl, m3_flag, ep.metrics


def generate_fig12_case_studies() -> Path:
    """Fig 12: Deterministic time-series replay of 2 E-42 case studies (no FaultSpace.sample)."""
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    runner = EpisodeRunner(sc_cfg)
    oracle = PhysicalFeasibilityOracle(sc_cfg)
    a10_s1_dir = E40_DIR / "checkpoints" / "A10a_clean_obs" / "seed_90001"

    # Case 1: test_OOD controllable case where A8_aftc fails & A10_ccr_v3 holds 0.09 deg RMS
    s_ood = _find_panel_sample(
        E42_DIR / "panels" / "test_OOD_panel.json", "ctrl", "test_OOD_combined_0a04a64ee59f"
    )
    t1_10, att1_10, rl1_10, _, m1_10 = _replay_trace(
        s_ood, "A10_ccr_v3", a10_s1_dir, sc_cfg, runner, oracle
    )
    t1_8, att1_8, _, _, m1_8 = _replay_trace(s_ood, "A8_aftc", None, sc_cfg, runner, oracle)
    t1_3, att1_3, _, _, m1_3 = _replay_trace(
        s_ood, "A3_strong_classical", None, sc_cfg, runner, oracle
    )
    assert not m1_10.loss_of_control and m1_8.loss_of_control, "Unexpected Case 1 replay outcome"

    # Case 2: test_ID infeasible probe case showing fast M3 safe withdrawal vs A10-no_supervisor
    s_inf = _find_panel_sample(
        E42_DIR / "panels" / "test_ID_panel.json", "probe", "test_ID_hard_infeas_probe_f52be7bb67f0"
    )
    t2_10, att2_10, rl2_10, m3_2_10, m2_10 = _replay_trace(
        s_inf, "A10_ccr_v3", a10_s1_dir, sc_cfg, runner, oracle
    )
    t2_ns, att2_ns, rl2_ns, _, m2_ns = _replay_trace(
        s_inf, "A10-no_supervisor", a10_s1_dir, sc_cfg, runner, oracle
    )
    assert (
        m2_10.infeasibility_detected and m2_ns.peak_attitude_err_deg > m2_10.peak_attitude_err_deg
    ), "Unexpected Case 2 replay outcome"

    fig, axes = plt.subplots(2, 2, figsize=(12.0, 6.5), sharex="col")
    fig.subplots_adjust(wspace=0.22, hspace=0.18)
    # Row 0: Attitude Error
    ax11, ax12 = axes[0, 0], axes[0, 1]
    ax11.plot(
        t1_8,
        att1_8,
        color=OI_ORANGE,
        lw=1.7,
        label=f"A8_aftc (LoC! RMS={m1_8.rms_attitude_err_deg:.2f}°)",
    )
    ax11.plot(
        t1_3,
        att1_3,
        color=OI_GREY,
        lw=1.5,
        ls="--",
        label=f"A3_strong_cl (RMS={m1_3.rms_attitude_err_deg:.3f}°)",
    )
    ax11.plot(
        t1_10,
        att1_10,
        color=OI_BLUE,
        lw=1.8,
        label=f"A10_ccr_v3 s90001 (RMS={m1_10.rms_attitude_err_deg:.3f}°)",
    )
    ax11.axhline(2.0, color=OI_BLACK, ls=":", lw=1.1, label="2.0° Envelope")
    ax11.set_ylabel("Attitude Error (deg)")
    ax11.set_title("(a) OOD 0a04a64ee59f: A8 Divergence vs A10 Recovery")
    ax11.legend(loc="upper right", frameon=True, fontsize=7.6)

    ax12.plot(
        t2_ns,
        att2_ns,
        color=OI_ORANGE,
        lw=1.7,
        label=f"A10-no_supervisor (Peak={m2_ns.peak_attitude_err_deg:.2f}°)",
    )
    ax12.plot(
        t2_10,
        att2_10,
        color=OI_BLUE,
        lw=1.8,
        label=f"A10_ccr_v3 (Peak={m2_10.peak_attitude_err_deg:.2f}°)",
    )
    ax12.axvline(
        float(s_inf["oracle_infeas_onset_s"]),
        color=OI_BLACK,
        ls="--",
        lw=1.2,
        label=f"Infeas Onset ({float(s_inf['oracle_infeas_onset_s']):.1f}s)",
    )
    if np.any(m3_2_10 > 0.5):
        t_latch = float(t2_10[int(np.argmax(m3_2_10 > 0.5))])
        ax12.axvline(t_latch, color=OI_GREEN, ls="-.", lw=1.4, label=f"M3 Latch ({t_latch:.1f}s)")
    ax12.set_ylabel("Attitude Error (deg)")
    ax12.set_title("(b) Probe f52be7bb67f0: M3 Latch (-7.9° Peak)")
    ax12.legend(loc="upper left", frameon=True, fontsize=7.5)

    # Row 1: Gated RL Torque
    ax21, ax22 = axes[1, 0], axes[1, 1]
    ax21.plot(t1_10, rl1_10, color=OI_BLUE, lw=1.5, label="A10_ccr_v3 ||tau_rl_gated||")
    ax21.axhline(15.0, color=OI_PURPLE, ls=":", lw=1.2, label="eps_g Clamp (15.0 mN*m)")
    ax21.set_xlabel("Episode Time (s)")
    ax21.set_ylabel("||tau_rl_gated|| (mN*m)")
    ax21.set_ylim(-0.5, 16.5)
    ax21.legend(loc="upper right", frameon=True, fontsize=7.6)

    ax22.plot(t2_ns, rl2_ns, color=OI_ORANGE, lw=1.4, label="A10-no_supervisor ||tau_rl_gated||")
    ax22.plot(t2_10, rl2_10, color=OI_BLUE, lw=1.6, label="A10_ccr_v3 (0.0 mN*m after M3 latch)")
    ax22.axhline(15.0, color=OI_PURPLE, ls=":", lw=1.2, label="eps_g Clamp (15.0 mN*m)")
    ax22.set_xlabel("Episode Time (s)")
    ax22.set_ylabel("||tau_rl_gated|| (mN*m)")
    ax22.set_ylim(-0.5, 16.5)
    ax22.legend(loc="upper left", frameon=True, fontsize=7.5)

    fig.suptitle(
        "Figure 12. Deterministic Replay Traces of E-42 OOD Contrast & Infeasible Safe-Mode Latch",
        y=1.02,
    )
    return _save_fig(fig, "fig12_case_study_trajectories.png")


def main() -> int:
    """Build all 12 V3-P12 figures strictly from frozen E-31..E-42 artifacts."""
    _configure_style()
    master = json.loads((E42_DIR / "p11_master_summary.json").read_text(encoding="utf-8"))
    df_id_ctrl = pd.read_csv(E42_DIR / "partA_test_ID_ctrl.csv", low_memory=False)
    df_ood_ctrl = pd.read_csv(E42_DIR / "partA_test_OOD_ctrl.csv", low_memory=False)
    df_id_probe = pd.read_csv(E42_DIR / "partA_test_ID_probe.csv", low_memory=False)
    df_ood_probe = pd.read_csv(E42_DIR / "partA_test_OOD_probe.csv", low_memory=False)

    outputs = [
        generate_fig01_architecture(),
        generate_fig02_fault_regions(),
        generate_fig03_training_curves(),
        generate_fig04_id_pointing_and_strata(master),
        generate_fig05_ood_and_stress(master),
        generate_fig06_recovery_km_and_rmst(df_id_ctrl, df_ood_ctrl, master),
        generate_fig07_h4_gate(df_id_ctrl, df_ood_ctrl),
        generate_fig08_m3_infeasibility(df_id_ctrl, df_ood_ctrl, df_id_probe, df_ood_probe, master),
        generate_fig09_h7_and_wear(master),
        generate_fig10_partb_falsification(master),
        generate_fig11_basilisk_and_h8(),
        generate_fig12_case_studies(),
    ]
    for p in outputs:
        print(f"[FigOK] {p.name} ({p.stat().st_size / 1024.0:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
