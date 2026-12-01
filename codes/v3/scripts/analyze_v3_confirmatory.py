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
    deduplicate_arm_aliases,
    summarize_a7r_gmr_noise_band,
    validate_no_duplicate_episodes,
)
from adcs.training.p8_protocol import (  # noqa: E402
    compute_a7z_ref_map,
    summarize_val_monitoring,
)


def run_confirmatory_analysis(
    *,
    raw_csv: Path,
    out_dir: Path,
    selection_json: Path | None = None,
    ref_arm: str = "A7Z_zero_residual",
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
        arm_rows.append({"arm_group": str(arm_grp), **summarize_val_monitoring(gdf, ref_map)})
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
