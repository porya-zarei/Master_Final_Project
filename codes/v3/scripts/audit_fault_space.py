"""V3-P4 (E-32) Fault-Space Region Geometry & Oracle Label Distribution Audit.

Audits every region (`train`, `val`, `test_ID`, `test_OOD`, `stress`) across all strata using
strictly `dev` audit seeds (500..899; zero confirmatory test seed access), generates
`region_label_distribution.csv`, `region_bounds.json`, `region_map.png`, and clean `manifest.json`.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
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

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from adcs.evaluation import PhysicalFeasibilityOracle  # noqa: E402
from adcs.faults.space import (  # noqa: E402
    CONCRETE_STRATA,
    REGION_SPECS,
    SEED_RANGES,
    FaultSpace,
    RegionName,
)
from adcs.utils import capture_run_metadata, load_spacecraft_config  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"


def _plot_region_map(geom_df: pd.DataFrame, out_png: Path) -> None:
    colors = {
        "train": "#1f77b4",
        "val": "#2ca02c",
        "test_OOD": "#ff7f0e",
        "stress": "#d62728",
    }
    fig, axes = plt.subplots(2, 2, figsize=(12, 9), dpi=150)

    # Panel 1: Effectiveness vs Bias across single-fault strata
    ax = axes[0, 0]
    for reg, col in colors.items():
        sub = geom_df[
            (geom_df["region"] == reg) & (geom_df["stratum"].isin(["partial_eff", "bias_stiction"]))
        ]
        ax.scatter(
            sub["rw_eff"],
            sub["rw_bias_nm"],
            c=col,
            alpha=0.65,
            s=18,
            label=reg,
            edgecolors="none",
        )
    ax.set_xlabel("RW Effectiveness Scale")
    ax.set_ylabel("|RW Torque Bias| (N·m)")
    ax.set_title("Disjoint Severity Partition (Single-Fault Strata)")
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=8)

    # Panel 2: Fault onset vs Initial attitude error
    ax = axes[0, 1]
    for reg, col in colors.items():
        sub = geom_df[(geom_df["region"] == reg) & (geom_df["stratum"] != "nominal")]
        ax.scatter(
            sub["onset_s"],
            sub["init_att_deg"],
            c=col,
            alpha=0.55,
            s=16,
            label=reg,
            edgecolors="none",
        )
    ax.set_xlabel("Primary Fault Onset (s)")
    ax.set_ylabel("Initial Attitude Error (deg)")
    ax.set_title("Disjoint Timing & Initial State Regions")
    ax.grid(True, alpha=0.3)

    # Panel 3: Inertia mismatch vs RW lag scale (mismatch stratum)
    ax = axes[1, 0]
    for reg, col in colors.items():
        sub = geom_df[(geom_df["region"] == reg) & (geom_df["stratum"] == "mismatch")]
        ax.scatter(
            sub["inertia_dev"],
            sub["rw_lag_scale"],
            c=col,
            alpha=0.70,
            s=20,
            label=reg,
            edgecolors="none",
        )
    ax.set_xlabel("Principal Inertia Deviation Fraction")
    ax.set_ylabel("RW Time-Constant Scale")
    ax.set_title("Model-Mismatch Region Geometry")
    ax.grid(True, alpha=0.3)

    # Panel 4: Mixed oracle margin distributions by region
    ax = axes[1, 1]
    reg_order = ["train", "val", "test_ID", "test_OOD", "stress"]
    box_data = [
        geom_df[(geom_df["region"] == reg)]["oracle_margin"].to_numpy() for reg in reg_order
    ]
    ax.boxplot(box_data, tick_labels=reg_order, showfliers=False)
    ax.axhline(0.05, color="#2ca02c", linestyle="--", linewidth=1.0, label="+delta_b (+0.05)")
    ax.axhline(-0.05, color="#d62728", linestyle="--", linewidth=1.0, label="-delta_b (-0.05)")
    ax.set_ylabel("Signed Physical Feasibility Margin m(f)")
    ax.set_title("Oracle Margin Distribution Across Regions")
    ax.grid(True, axis="y", alpha=0.3)
    ax.legend(fontsize=8)

    fig.suptitle("CCR v3 Parameterized FaultSpace Region Partition & Feasibility Audit (E-32)")
    fig.tight_layout()
    fig.savefig(out_png)
    plt.close(fig)


def _run_audit_cell(
    job: tuple[str, str, int, int, bool, str],
) -> tuple[dict[str, Any], list[dict[str, Any]] | None]:
    reg, strat, n_samp, seed_cursor, need_geom, sc_yaml_str = job
    sc_cfg = load_spacecraft_config(sc_yaml_str)
    oracle = PhysicalFeasibilityOracle(sc_cfg)
    res = FaultSpace.audit_region_label_distribution(
        reg,  # type: ignore[arg-type]
        oracle,
        n_samples=n_samp,
        audit_seed=seed_cursor,
        method="sobol",
        stratum=strat,  # type: ignore[arg-type]
        include_geometry=need_geom,
    )
    geom = res.pop("geometry", None)
    return res, geom


def main() -> None:
    parser = argparse.ArgumentParser(description="Run V3-P4 (E-32) FaultSpace region & label audit")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=REPO_ROOT / "experiments" / "E032_p4_fault_space_audit",
    )
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args()

    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    run_meta = capture_run_metadata(sc_cfg.raw_hash, cwd=REPO_ROOT)
    if run_meta.git_dirty and not args.allow_dirty:
        raise RuntimeError(
            "Clean working tree required before E-32 audit (pass --allow-dirty for dev)."
        )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    audit_regions: tuple[RegionName, ...] = ("train", "val", "test_ID", "test_OOD", "stress")
    jobs: list[tuple[str, str, int, int, bool, str]] = []
    seed_cursor = 500
    for reg in audit_regions:
        for strat in (*CONCRETE_STRATA, "mixed"):
            n_samp = 200 if strat == "mixed" else 100
            need_geom = strat != "mixed"
            if seed_cursor + n_samp > 999:
                seed_cursor = 500
            jobs.append((reg, strat, n_samp, seed_cursor, need_geom, str(SPACECRAFT_YAML)))
            seed_cursor += n_samp

    dist_rows: list[dict[str, Any]] = []
    geom_frames: list[pd.DataFrame] = []
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as pool:
        for res, geom in pool.map(_run_audit_cell, jobs):
            dist_rows.append(res)
            if geom is not None:
                geom_frames.append(pd.DataFrame(geom))

    df_dist = pd.DataFrame(dist_rows)
    df_dist.to_csv(args.out_dir / "region_label_distribution.csv", index=False)

    bounds_payload = {
        "seed_ranges": {k: list(v) for k, v in SEED_RANGES.items()},
        "regions": {k: asdict(v) for k, v in REGION_SPECS.items()},
    }
    (args.out_dir / "region_bounds.json").write_text(
        json.dumps(bounds_payload, indent=2), encoding="utf-8"
    )

    geom_all = pd.concat(geom_frames, ignore_index=True)
    _plot_region_map(geom_all, args.out_dir / "region_map.png")

    wall_s = time.perf_counter() - t0
    manifest = {
        "experiment_id": "E032_p4_fault_space_audit",
        "registry_id": "E-32",
        "run_classification": "DEV",
        "total_wall_time_s": wall_s,
        "summary_mixed": df_dist[df_dist["stratum"] == "mixed"].to_dict(orient="records"),
        "summary_hard_probe": df_dist[df_dist["stratum"] == "hard_infeas_probe"].to_dict(
            orient="records"
        ),
        "run_metadata": run_meta.to_dict(),
    }
    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"E-32 audit complete in {wall_s:.2f}s. git_dirty={run_meta.git_dirty}")
    print(df_dist.to_string(index=False))


if __name__ == "__main__":
    main()
