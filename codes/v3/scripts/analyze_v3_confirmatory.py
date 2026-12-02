"""Pre-registered V3 confirmatory & post-fix validation analysis CLI (`AMEND-08`, §7)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from adcs.evaluation.confirmatory import (  # noqa: E402
    compute_gmr_vs_ref,
    compute_km_rmst,
    deduplicate_arm_aliases,
    evaluate_h7_4_physical_supervisor_contrast,
    exact_clopper_pearson,
    exact_mcnemar_paired,
    holm_bonferroni_adjust,
    summarize_a7r_gmr_noise_band,
    two_stage_cluster_bootstrap_gmr_rmst,
    validate_no_duplicate_episodes,
)
from adcs.training.p8_protocol import (  # noqa: E402
    compute_a7z_ref_map,
    summarize_val_monitoring,
)


def _cluster_any_loc(df_arm: pd.DataFrame) -> pd.Series:
    return df_arm.groupby("fault_sample_id", sort=True)["loss_of_control"].any()


def run_confirmatory_analysis(
    *,
    raw_csv: Path,
    out_dir: Path,
    selection_json: Path | None = None,
    ref_arm: str = "A7Z_zero_residual",
    n_boot: int = 5000,
) -> dict[str, Any]:
    """Deduplicate aliases, validate unique episode keys, and write summary tables."""
    df_raw = pd.read_csv(raw_csv)
    selected_variant: str | None = None
    if selection_json is not None and selection_json.exists():
        sel_data = json.loads(selection_json.read_text(encoding="utf-8"))
        if isinstance(sel_data, dict) and "selected_arm" in sel_data:
            selected_variant = str(sel_data["selected_arm"])

    df = deduplicate_arm_aliases(df_raw, selected_a10_variant=selected_variant)
    validate_no_duplicate_episodes(df, selected_a10_variant=selected_variant)

    ref_df = df[df["arm_group"] == ref_arm]
    if ref_df.empty:
        raise ValueError(f"Reference arm {ref_arm!r} missing from {raw_csv}")
    ref_map = compute_a7z_ref_map(ref_df)

    arm_rows: list[dict[str, Any]] = []
    for arm_grp, gdf in df.groupby("arm_group", sort=True):
        row_dict: dict[str, Any] = {
            "arm_group": str(arm_grp),
            **summarize_val_monitoring(gdf, ref_map),
        }
        if {"fault_sample_id", "loss_of_control"}.issubset(gdf.columns):
            c_loc = _cluster_any_loc(gdf)
            cp_c = exact_clopper_pearson(int(c_loc.sum()), int(len(c_loc)))
            cp_p = exact_clopper_pearson(int(gdf["loss_of_control"].sum()), int(len(gdf)))
            row_dict["cluster_loc_cp_upper_95"] = cp_c["upper_95"]
            row_dict["pooled_loc_cp_upper_95"] = cp_p["upper_95"]
        if {"recovery_time_s", "recovered"}.issubset(gdf.columns):
            km = compute_km_rmst(
                gdf["recovery_time_s"].to_numpy(dtype=float),
                gdf["recovered"].to_numpy(dtype=bool),
            )
            row_dict["km_rmst_80s"] = km["rmst_s"]
            row_dict["km_n_censored"] = int(km["n_censored"])
        arm_rows.append(row_dict)
    arm_df = pd.DataFrame(arm_rows)

    regime_rows: list[dict[str, Any]] = []
    if "stratum" in df.columns:
        for (arm_grp, stratum), gdf in df.groupby(["arm_group", "stratum"], sort=True):
            regime_rows.append(
                {
                    "arm_group": str(arm_grp),
                    "stratum": str(stratum),
                    **summarize_val_monitoring(gdf, ref_map),
                }
            )
    regime_df = pd.DataFrame(regime_rows)

    pairwise_rows: list[dict[str, Any]] = []
    req_pw_cols = {
        "fault_sample_id",
        "loss_of_control",
        "rms_attitude_err_deg",
        "recovery_time_s",
        "recovered",
    }
    if "A10_ccr_v3" in set(df["arm_group"].astype(str)) and req_pw_cols.issubset(df.columns):
        a10_df = df[df["arm_group"] == "A10_ccr_v3"]
        a10_loc_s = _cluster_any_loc(a10_df)
        comparators = (
            "A4_unstructured_rl",
            "A6_rl_oracle_gate",
            "A9_rl_rta",
            "A3_strong_classical",
            "A8_aftc",
            "A7Z_zero_residual",
            "A10-no_alpha",
            "A10-no_G",
            "A10-no_supervisor",
        )
        raw_p_list: list[float] = []
        for comp in comparators:
            comp_df = df[df["arm_group"] == comp]
            if comp_df.empty:
                continue
            comp_loc_s = _cluster_any_loc(comp_df)
            common_ids = sorted(
                set(a10_loc_s.index.astype(str)) & set(comp_loc_s.index.astype(str))
            )
            if not common_ids:
                continue
            mc = exact_mcnemar_paired(
                a10_loc_s.loc[common_ids].to_numpy(dtype=bool),
                comp_loc_s.loc[common_ids].to_numpy(dtype=bool),
                alternative="less",
            )
            cb = two_stage_cluster_bootstrap_gmr_rmst(a10_df, comp_df, n_boot=n_boot)
            pairwise_rows.append(
                {
                    "arm": "A10_ccr_v3",
                    "comparator": comp,
                    "n_clusters": int(cb["n_clusters"]),
                    "mcnemar_n10": int(mc["n10"]),
                    "mcnemar_n01": int(mc["n01"]),
                    "mcnemar_n_discordant": int(mc["n_discordant"]),
                    "mcnemar_risk_diff": float(mc["risk_diff"]),
                    "mcnemar_ci_low": float(mc["ci_low"]),
                    "mcnemar_ci_high": float(mc["ci_high"]),
                    "mcnemar_p_value": float(mc["p_value"]),
                    "gmr_reg": float(cb["gmr_reg"]),
                    "gmr_ci_low": float(cb["gmr_ci_low"]),
                    "gmr_ci_high": float(cb["gmr_ci_high"]),
                    "gmr_upper_95": float(cb["gmr_upper_95"]),
                    "delta_rmst_s": float(cb["delta_rmst_s"]),
                    "delta_rmst_ci_low_s": float(cb["delta_rmst_ci_low_s"]),
                    "delta_rmst_ci_high_s": float(cb["delta_rmst_ci_high_s"]),
                    "p_gmr_two_sided": float(cb["p_gmr_two_sided"]),
                }
            )
            raw_p_list.append(float(mc["p_value"]))
        holm_p = holm_bonferroni_adjust(raw_p_list)
        for row, hp in zip(pairwise_rows, holm_p, strict=True):
            row["mcnemar_p_holm"] = float(hp)

    a7r_modes: dict[str, float] = {}
    for col_arm in sorted(df["arm_group"].astype(str).unique()):
        if col_arm.startswith("A7R_random_residual"):
            a7r_modes[col_arm] = compute_gmr_vs_ref(df[df["arm_group"] == col_arm], ref_map)
    n_val = int(df["fault_sample_id"].nunique()) if "fault_sample_id" in df.columns else 0
    noise_band = summarize_a7r_gmr_noise_band(gmr_by_mode=a7r_modes, n_val=n_val)

    out_dir.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_dir / "deduplicated_raw_episodes.csv", index=False)
    arm_df.to_csv(out_dir / "arm_summary.csv", index=False)
    if not regime_df.empty:
        regime_df.to_csv(out_dir / "per_regime_summary.csv", index=False)
    if pairwise_rows:
        pd.DataFrame(pairwise_rows).to_csv(out_dir / "confirmatory_pairwise_stats.csv", index=False)
    (out_dir / "confirmatory_pairwise_stats.json").write_text(
        json.dumps(pairwise_rows, indent=2), encoding="utf-8"
    )
    h7_4_physical: dict[str, Any] | None = None
    if (
        "oracle_label" in df.columns
        and "A10-no_supervisor" in set(df["arm_group"].astype(str))
        and "A10_ccr_v3" in set(df["arm_group"].astype(str))
    ):
        h7_4_physical = evaluate_h7_4_physical_supervisor_contrast(
            df,
            ref_arm=ref_arm,
            n_boot=n_boot,
        )
        (out_dir / "h7_4_supervisor_physical_contrast.json").write_text(
            json.dumps(h7_4_physical, indent=2), encoding="utf-8"
        )
    summary = {
        "input_rows": int(len(df_raw)),
        "deduplicated_rows": int(len(df)),
        "n_unique_arms": int(df["arm_group"].nunique()),
        "n_unique_fault_samples": n_val,
        "selected_a10_variant": selected_variant,
        "a7r_gmr_noise_band": noise_band,
        "total_unique_ccr_loc": int(
            df[
                df["arm_group"].astype(str).str.startswith("A10")
                | df["arm_group"].astype(str).str.startswith("A7R")
            ]["loss_of_control"].sum()
        )
        if "loss_of_control" in df.columns
        else 0,
        "n_pairwise_comparisons": len(pairwise_rows),
        "h7_4_physical_supervisor_contrast": h7_4_physical,
    }
    (out_dir / "analysis_hygiene_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-csv", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--selection-json", type=Path, default=None)
    parser.add_argument("--ref-arm", type=str, default="A7Z_zero_residual")
    args = parser.parse_args()

    res = run_confirmatory_analysis(
        raw_csv=args.raw_csv,
        out_dir=args.out_dir,
        selection_json=args.selection_json,
        ref_arm=args.ref_arm,
    )
    print(json.dumps(res, indent=2), flush=True)


if __name__ == "__main__":
    main()
