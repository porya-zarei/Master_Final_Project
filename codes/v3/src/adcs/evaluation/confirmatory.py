"""Confirmatory analysis hygiene, alias deduplication, and H3 A7R noise-band helpers."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any, Literal

import numpy as np
import pandas as pd
from scipy import stats

DELTA_FLOOR_DEG: float = 0.05
DEFAULT_RMST_TAU_S: float = 80.0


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


def exact_clopper_pearson(k: int, n: int, alpha: float = 0.05) -> dict[str, float]:
    """Exact two-sided Clopper-Pearson CI and one-sided upper bound (handles k=0 and k=n)."""
    if n <= 0:
        raise ValueError(f"n must be positive, got {n}")
    if k < 0 or k > n:
        raise ValueError(f"k must satisfy 0 <= k <= n, got k={k}, n={n}")
    rate = float(k) / float(n)
    ci_low = 0.0 if k == 0 else float(stats.beta.ppf(alpha / 2.0, k, n - k + 1))
    ci_high = 1.0 if k == n else float(stats.beta.ppf(1.0 - alpha / 2.0, k + 1, n - k))
    if k == n:
        upper_one_sided = 1.0
    elif k == 0:
        upper_one_sided = float(1.0 - alpha ** (1.0 / n))
    else:
        upper_one_sided = float(stats.beta.ppf(1.0 - alpha, k + 1, n - k))
    return {
        "k": float(k),
        "n": float(n),
        "rate": rate,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "upper_95": upper_one_sided,
    }


def _wilson_score_bounds(k: int, n: int, z: float) -> tuple[float, float]:
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = (z * math.sqrt(max(0.0, (p * (1.0 - p) + z2 / (4.0 * n)) / n))) / denom
    return max(0.0, center - half), min(1.0, center + half)


def exact_mcnemar_paired(
    z_arm: Sequence[bool] | np.ndarray,
    z_ref: Sequence[bool] | np.ndarray,
    *,
    alternative: Literal["less", "two-sided"] = "less",
    alpha: float = 0.05,
) -> dict[str, float]:
    """Exact paired McNemar test + Newcombe score CI (handles zero discordant pairs)."""
    a = np.asarray(z_arm, dtype=bool)
    r = np.asarray(z_ref, dtype=bool)
    if a.shape != r.shape or a.ndim != 1 or len(a) == 0:
        raise ValueError(
            f"Paired arrays must be non-empty 1D of equal shape, got {a.shape}, {r.shape}"
        )
    n = int(len(a))
    n11 = int(np.sum(a & r))
    n10 = int(np.sum(a & (~r)))  # arm=1, ref=0 (arm worse)
    n01 = int(np.sum((~a) & r))  # arm=0, ref=1 (arm better)
    n00 = int(np.sum((~a) & (~r)))
    n_disc = n10 + n01
    if n_disc == 0:
        p_val = 1.0
    else:
        p_val = float(stats.binomtest(n10, n_disc, p=0.5, alternative=alternative).pvalue)

    p1 = (n11 + n10) / n
    p2 = (n11 + n01) / n
    rd = float(p1 - p2)
    z = float(stats.norm.ppf(1.0 - alpha / 2.0))
    l1, u1 = _wilson_score_bounds(n11 + n10, n, z)
    l2, u2 = _wilson_score_bounds(n11 + n01, n, z)

    # Newcombe (1998) Method 10 paired correlation correction with zero-variance guard
    denom = math.sqrt(max((n11 + n10) * (n00 + n01) * (n11 + n01) * (n00 + n10), 0.0))
    if denom <= 0.0:
        phi = 0.0
    else:
        theta = max(abs(n11 * n00 - n10 * n01) - n / 2.0, 0.0)
        sign = 1.0 if (n11 * n00 - n10 * n01) >= 0.0 else -1.0
        phi = float(np.clip(sign * theta / denom, -1.0, 1.0))

    d_lo = math.sqrt(max((p1 - l1) ** 2 - 2.0 * phi * (p1 - l1) * (u2 - p2) + (u2 - p2) ** 2, 0.0))
    d_hi = math.sqrt(max((p2 - l2) ** 2 - 2.0 * phi * (p2 - l2) * (u1 - p1) + (u1 - p1) ** 2, 0.0))
    return {
        "n": float(n),
        "n11": float(n11),
        "n10": float(n10),
        "n01": float(n01),
        "n00": float(n00),
        "n_discordant": float(n_disc),
        "risk_arm": float(p1),
        "risk_ref": float(p2),
        "risk_diff": rd,
        "ci_low": float(max(-1.0, rd - d_lo)),
        "ci_high": float(min(1.0, rd + d_hi)),
        "p_value": p_val,
    }


def compute_km_rmst(
    recovery_time_s: Sequence[float] | np.ndarray,
    recovered: Sequence[bool] | np.ndarray,
    *,
    tau_max: float = DEFAULT_RMST_TAU_S,
) -> dict[str, float]:
    """Compute Kaplan-Meier RMST(tau_max) right-censoring unrecovered or >tau_max episodes."""
    if tau_max <= 0.0:
        raise ValueError(f"tau_max must be positive, got {tau_max}")
    t_raw = np.asarray(recovery_time_s, dtype=np.float64)
    rec = np.asarray(recovered, dtype=bool)
    if t_raw.shape != rec.shape or t_raw.ndim != 1 or len(t_raw) == 0:
        raise ValueError(
            f"Inputs must be non-empty 1D arrays of equal shape, got {t_raw.shape}, {rec.shape}"
        )

    n = int(len(t_raw))
    events = rec & np.isfinite(t_raw) & (t_raw >= 0.0) & (t_raw <= tau_max)
    obs_t = np.where(events, np.clip(t_raw, 0.0, tau_max), float(tau_max))
    n_events = int(np.sum(events))
    n_censored = n - n_events

    if n_events == 0:
        return {
            "rmst_s": float(tau_max),
            "n_total": float(n),
            "n_events": 0.0,
            "n_censored": float(n_censored),
            "event_rate": 0.0,
        }

    unique_event_times = np.unique(obs_t[events])
    surv = 1.0
    t_prev = 0.0
    rmst = 0.0
    for t_u in unique_event_times:
        t_val = float(t_u)
        n_at_risk = int(np.sum(obs_t >= t_val))
        d_events = int(np.sum(events & (obs_t == t_val)))
        rmst += surv * (t_val - t_prev)
        if n_at_risk > 0:
            surv *= 1.0 - d_events / n_at_risk
        t_prev = t_val
    rmst += surv * (float(tau_max) - t_prev)
    return {
        "rmst_s": float(rmst),
        "n_total": float(n),
        "n_events": float(n_events),
        "n_censored": float(n_censored),
        "event_rate": float(n_events) / float(n),
    }


def holm_bonferroni_adjust(p_values: Sequence[float]) -> list[float]:
    """Step-down Holm-Bonferroni adjustment preserving NaNs."""
    out = [float("nan")] * len(p_values)
    valid = [(i, float(p)) for i, p in enumerate(p_values) if np.isfinite(p)]
    if not valid:
        return out
    valid.sort(key=lambda pair: pair[1])
    m = len(valid)
    prev = 0.0
    for k, (idx, raw_p) in enumerate(valid):
        adj = min(1.0, max(prev, (m - k) * raw_p))
        out[idx] = float(adj)
        prev = adj
    return out


def two_stage_cluster_bootstrap_gmr_rmst(
    arm_df: pd.DataFrame,
    ref_df: pd.DataFrame,
    *,
    n_boot: int = 5000,
    seed: int = 20261124,
    delta_floor_deg: float = DELTA_FLOOR_DEG,
    tau_max: float = DEFAULT_RMST_TAU_S,
) -> dict[str, float]:
    """Two-stage cluster bootstrap over fault_sample_id clusters and training seeds."""
    ref_grouped = ref_df.groupby("fault_sample_id", sort=True)
    ref_rms: dict[str, np.ndarray] = {}
    ref_rec_t: dict[str, np.ndarray] = {}
    ref_rec_f: dict[str, np.ndarray] = {}
    for fid, g in ref_grouped:
        ref_rms[str(fid)] = g["rms_attitude_err_deg"].to_numpy(dtype=np.float64)
        ref_rec_t[str(fid)] = g["recovery_time_s"].to_numpy(dtype=np.float64)
        ref_rec_f[str(fid)] = g["recovered"].to_numpy(dtype=bool)

    arm_grouped = arm_df.groupby("fault_sample_id", sort=True)
    common_fids = sorted(set(ref_rms.keys()) & {str(k) for k in arm_grouped.groups})
    if not common_fids:
        return {
            "n_clusters": 0.0,
            "gmr_reg": float("nan"),
            "gmr_ci_low": float("nan"),
            "gmr_ci_high": float("nan"),
            "gmr_upper_95": float("nan"),
            "delta_rmst_s": float("nan"),
            "delta_rmst_ci_low_s": float("nan"),
            "delta_rmst_ci_high_s": float("nan"),
            "delta_rmst_upper_95_s": float("nan"),
            "p_gmr_two_sided": float("nan"),
            "p_rmst_two_sided": float("nan"),
        }

    arm_rms_list: list[np.ndarray] = []
    arm_rt_list: list[np.ndarray] = []
    arm_rf_list: list[np.ndarray] = []
    ref_rms_list: list[np.ndarray] = []
    ref_rt_list: list[np.ndarray] = []
    ref_rf_list: list[np.ndarray] = []

    for fid in common_fids:
        g = arm_grouped.get_group(fid)
        arm_rms_list.append(g["rms_attitude_err_deg"].to_numpy(dtype=np.float64))
        arm_rt_list.append(g["recovery_time_s"].to_numpy(dtype=np.float64))
        arm_rf_list.append(g["recovered"].to_numpy(dtype=bool))
        ref_rms_list.append(ref_rms[fid])
        ref_rt_list.append(ref_rec_t[fid])
        ref_rf_list.append(ref_rec_f[fid])

    n_c = len(common_fids)
    # Point estimates using cluster means
    obs_log_r = np.array(
        [
            math.log(
                (float(np.mean(arm_rms_list[i])) + delta_floor_deg)
                / (float(np.mean(ref_rms_list[i])) + delta_floor_deg)
            )
            for i in range(n_c)
        ],
        dtype=np.float64,
    )
    obs_gmr = float(math.exp(float(np.mean(obs_log_r))))
    arm_rmst_pt = compute_km_rmst(
        np.concatenate(arm_rt_list), np.concatenate(arm_rf_list), tau_max=tau_max
    )["rmst_s"]
    ref_rmst_pt = compute_km_rmst(
        np.concatenate(ref_rt_list), np.concatenate(ref_rf_list), tau_max=tau_max
    )["rmst_s"]
    obs_d_rmst = float(arm_rmst_pt - ref_rmst_pt)

    rng = np.random.default_rng(seed)
    k_arm_max = max(len(x) for x in arm_rms_list)
    k_ref_max = max(len(x) for x in ref_rms_list)
    uniform_arm_k = all(len(x) == k_arm_max for x in arm_rms_list)
    uniform_ref_k = all(len(x) == k_ref_max for x in ref_rms_list)

    boot_gmrs = np.empty(n_boot, dtype=np.float64)
    boot_drmst = np.empty(n_boot, dtype=np.float64)

    if uniform_arm_k and uniform_ref_k:
        a_rms_mat = np.stack(arm_rms_list, axis=0)  # (n_c, k_arm)
        a_rt_mat = np.stack(arm_rt_list, axis=0)
        a_rf_mat = np.stack(arm_rf_list, axis=0)
        a_eff_rt = np.where(
            a_rf_mat & np.isfinite(a_rt_mat), np.minimum(a_rt_mat, tau_max), tau_max
        )
        r_rms_mat = np.stack(ref_rms_list, axis=0)  # (n_c, k_ref)
        r_rt_mat = np.stack(ref_rt_list, axis=0)
        r_rf_mat = np.stack(ref_rf_list, axis=0)
        r_eff_rt = np.where(
            r_rf_mat & np.isfinite(r_rt_mat), np.minimum(r_rt_mat, tau_max), tau_max
        )

        for b in range(n_boot):
            c_idx = rng.integers(0, n_c, size=n_c)
            ka_idx = rng.integers(0, k_arm_max, size=(n_c, k_arm_max))
            kr_idx = rng.integers(0, k_ref_max, size=(n_c, k_ref_max))
            a_sample = a_rms_mat[c_idx[:, None], ka_idx]
            r_sample = r_rms_mat[c_idx[:, None], kr_idx]
            lr = np.log(
                (np.mean(a_sample, axis=1) + delta_floor_deg)
                / (np.mean(r_sample, axis=1) + delta_floor_deg)
            )
            boot_gmrs[b] = float(math.exp(float(np.mean(lr))))
            # Fast RMST: with censoring strictly at tau_max, RMST(tau_max) == mean(min(T, tau_max))
            a_mean_rt = float(np.mean(a_eff_rt[c_idx[:, None], ka_idx]))
            r_mean_rt = float(np.mean(r_eff_rt[c_idx[:, None], kr_idx]))
            boot_drmst[b] = a_mean_rt - r_mean_rt
    else:
        for b in range(n_boot):
            c_idx = rng.integers(0, n_c, size=n_c)
            lrs = []
            a_ts = []
            r_ts = []
            for idx in c_idx:
                ka = len(arm_rms_list[idx])
                kr = len(ref_rms_list[idx])
                ka_idx = rng.integers(0, ka, size=ka)
                kr_idx = rng.integers(0, kr, size=kr)
                a_s = arm_rms_list[idx][ka_idx]
                r_s = ref_rms_list[idx][kr_idx]
                num = float(np.mean(a_s)) + delta_floor_deg
                den = float(np.mean(r_s)) + delta_floor_deg
                lrs.append(math.log(num / den))
                at = np.where(
                    arm_rf_list[idx][ka_idx] & np.isfinite(arm_rt_list[idx][ka_idx]),
                    np.minimum(arm_rt_list[idx][ka_idx], tau_max),
                    tau_max,
                )
                rt = np.where(
                    ref_rf_list[idx][kr_idx] & np.isfinite(ref_rt_list[idx][kr_idx]),
                    np.minimum(ref_rt_list[idx][kr_idx], tau_max),
                    tau_max,
                )
                a_ts.append(float(np.mean(at)))
                r_ts.append(float(np.mean(rt)))
            boot_gmrs[b] = float(math.exp(float(np.mean(lrs))))
            boot_drmst[b] = float(np.mean(a_ts) - np.mean(r_ts))

    g_lo, g_hi = np.percentile(boot_gmrs, [2.5, 97.5])
    g_u95 = float(np.percentile(boot_gmrs, 95.0))
    d_lo, d_hi = np.percentile(boot_drmst, [2.5, 97.5])
    d_u95 = float(np.percentile(boot_drmst, 95.0))
    p_gmr = float(2.0 * min(np.mean(boot_gmrs <= 1.0), np.mean(boot_gmrs >= 1.0)))
    p_rmst = float(2.0 * min(np.mean(boot_drmst <= 0.0), np.mean(boot_drmst >= 0.0)))
    return {
        "n_clusters": float(n_c),
        "gmr_reg": obs_gmr,
        "gmr_ci_low": float(g_lo),
        "gmr_ci_high": float(g_hi),
        "gmr_upper_95": g_u95,
        "delta_rmst_s": obs_d_rmst,
        "delta_rmst_ci_low_s": float(d_lo),
        "delta_rmst_ci_high_s": float(d_hi),
        "delta_rmst_upper_95_s": d_u95,
        "p_gmr_two_sided": float(min(1.0, p_gmr)),
        "p_rmst_two_sided": float(min(1.0, p_rmst)),
    }
