"""Confirmatory analysis hygiene, alias deduplication, and H3 A7R noise-band helpers."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd

DELTA_FLOOR_DEG: float = 0.05


def deduplicate_arm_aliases(
    df: pd.DataFrame,
    *,
    selected_a10_variant: str | None = None,
    canonical_alias: str = "A10_ccr_v3",
    drop_raw_selected_duplicate: bool = True,
) -> pd.DataFrame:
    """Remove duplicate aliased rows between `A10_ccr_v3` and `A10a`/`A10b` by arm identity.

    In E-38, `A10_ccr_v3` was emitted as a full copy of `selected_a10_arm` alongside
    the screening arm name (`A10a_clean_obs` or `A10b_asym_critic`). Confirmatory
    aggregation must count each unique `(canonical_arm_id, train_seed, fault_sample_id)`
    exactly once.
    """
    out = df.copy()
    if out.empty or "arm_group" not in out.columns:
        return out

    arms = set(out["arm_group"].astype(str).unique())
    if selected_a10_variant is None and canonical_alias in arms:
        # Infer which screening arm (A10b or A10a) is an exact copy of canonical_alias
        alias_sub = out[out["arm_group"] == canonical_alias]
        for cand in ("A10b_asym_critic", "A10a_clean_obs"):
            if cand not in arms:
                continue
            cand_sub = out[out["arm_group"] == cand]
            if len(cand_sub) == len(alias_sub):
                m = alias_sub.merge(
                    cand_sub,
                    on=["train_seed", "fault_sample_id"],
                    suffixes=("_alias", "_cand"),
                )
                if len(m) == len(alias_sub) and np.allclose(
                    m["rms_attitude_err_deg_alias"].to_numpy(dtype=float),
                    m["rms_attitude_err_deg_cand"].to_numpy(dtype=float),
                    atol=1e-12,
                    rtol=0.0,
                ):
                    selected_a10_variant = cand
                    break

    if (
        selected_a10_variant is not None
        and canonical_alias in arms
        and selected_a10_variant in arms
    ):
        if drop_raw_selected_duplicate:
            out = out[out["arm_group"] != selected_a10_variant].copy()
        else:
            out = out[out["arm_group"] != canonical_alias].copy()
            out.loc[out["arm_group"] == selected_a10_variant, "arm_group"] = canonical_alias
    elif (
        selected_a10_variant is not None
        and selected_a10_variant in arms
        and canonical_alias not in arms
    ):
        out.loc[out["arm_group"] == selected_a10_variant, "arm_group"] = canonical_alias

    out["canonical_arm_id"] = out["arm_group"].astype(str)
    return out.reset_index(drop=True)


def validate_no_duplicate_episodes(
    df: pd.DataFrame,
    *,
    key_cols: Sequence[str] = ("arm_group", "train_seed", "fault_sample_id"),
    selected_a10_variant: str | None = None,
) -> None:
    """Raise `ValueError` if duplicate episode IDs or un-deduplicated A10 aliases exist."""
    if df.empty:
        return

    if "episode_id" in df.columns:
        dup_ep = df[df["episode_id"].duplicated(keep=False)]
        if not dup_ep.empty:
            examples = dup_ep["episode_id"].astype(str).head(5).tolist()
            raise ValueError(
                f"Duplicate episode_id detected ({len(dup_ep)} rows), examples={examples}"
            )

    present_keys = [c for c in key_cols if c in df.columns]
    if len(present_keys) == len(key_cols):
        dup_keys = df[df.duplicated(subset=list(present_keys), keep=False)]
        if not dup_keys.empty:
            ex_rows = dup_keys[list(present_keys)].head(5).to_dict("records")
            raise ValueError(
                f"Duplicate episode keys on {tuple(present_keys)} ({len(dup_keys)} rows), "
                f"examples={ex_rows}"
            )

    if {"arm_group", "train_seed", "fault_sample_id", "rms_attitude_err_deg"}.issubset(df.columns):
        arms = set(df["arm_group"].astype(str).unique())
        cands = (
            [selected_a10_variant]
            if selected_a10_variant is not None
            else ["A10b_asym_critic", "A10a_clean_obs"]
        )
        if "A10_ccr_v3" in arms:
            alias_sub = df[df["arm_group"] == "A10_ccr_v3"]
            for cand in cands:
                if cand not in arms:
                    continue
                cand_sub = df[df["arm_group"] == cand]
                merged = alias_sub.merge(
                    cand_sub,
                    on=["train_seed", "fault_sample_id"],
                    suffixes=("_alias", "_cand"),
                )
                if not merged.empty and np.allclose(
                    merged["rms_attitude_err_deg_alias"].to_numpy(dtype=float),
                    merged["rms_attitude_err_deg_cand"].to_numpy(dtype=float),
                    atol=1e-12,
                    rtol=0.0,
                ):
                    raise ValueError(
                        f"Un-deduplicated A10 alias collision: both 'A10_ccr_v3' and '{cand}' "
                        f"exist with identical episode outputs ({len(merged)} rows)."
                    )


def compute_gmr_vs_ref(
    arm_df: pd.DataFrame,
    ref_map: dict[str, Any],
    *,
    delta_floor_deg: float = DELTA_FLOOR_DEG,
) -> float:
    """Compute cluster-averaged noise-floor-regularized GMR (`RESEARCH_PROTOCOL_V3.md` §4.2)."""
    by_s = arm_df.groupby("fault_sample_id", sort=False)["rms_attitude_err_deg"].mean()
    lrs: list[float] = []
    for fid, mv in by_s.items():
        if str(fid) not in ref_map:
            continue
        raw_ref = ref_map[str(fid)]
        ref_rms = float(raw_ref[0]) if isinstance(raw_ref, tuple) else float(raw_ref)
        lrs.append(math.log((float(mv) + delta_floor_deg) / (ref_rms + delta_floor_deg)))
    if not lrs:
        return float("nan")
    return float(math.exp(float(np.mean(lrs))))


def summarize_a7r_gmr_noise_band(
    *,
    gmr_by_mode: dict[str, float],
    n_val: int,
) -> dict[str, Any]:
    """Summarize the empirical `A7R_random_residual` GMR spread for `H3` noise-band framing."""
    vals = [float(v) for v in gmr_by_mode.values() if np.isfinite(v)]
    if not vals:
        return {"n_val": int(n_val), "modes": {}, "gmr_min": float("nan"), "gmr_max": float("nan")}
    g_min = min(vals)
    g_max = max(vals)
    return {
        "n_val": int(n_val),
        "modes": {str(k): float(v) for k, v in gmr_by_mode.items()},
        "gmr_min": float(g_min),
        "gmr_max": float(g_max),
        "band_width": float(g_max - g_min),
        "half_width": float(0.5 * (g_max - g_min)),
    }
