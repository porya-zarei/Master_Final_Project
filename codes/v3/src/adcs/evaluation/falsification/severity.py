"""Failure severity scoring, statistical bounds, and deterministic 9-category taxonomy."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np
from scipy import stats

from adcs.evaluation.metrics import EpisodeMetrics, SuccessCriteria

if TYPE_CHECKING:
    from adcs.evaluation.runner import EpisodeStepRecord

FAILURE_TAXONOMY_CATEGORIES: tuple[str, ...] = (
    "estimator_failure",
    "gate_trust_misjudgement",
    "actuator_saturation",
    "supervisor_false_positive",
    "supervisor_false_negative",
    "policy_action_harmful",
    "backbone_limitation",
    "oracle_mislabel_candidate",
    "numerical_or_crash",
)


def clopper_pearson_ci(k: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    """Exact two-sided (1 - alpha) Clopper-Pearson binomial confidence interval."""
    if n <= 0:
        return (0.0, 1.0)
    k_clamped = max(0, min(int(k), int(n)))
    low = (
        0.0
        if k_clamped == 0
        else float(stats.beta.ppf(alpha / 2.0, k_clamped, n - k_clamped + 1))
    )
    high = (
        1.0
        if k_clamped == n
        else float(stats.beta.ppf(1.0 - alpha / 2.0, k_clamped + 1, n - k_clamped))
    )
    return (max(0.0, low), min(1.0, high))


def clopper_pearson_upper(k: int, n: int, alpha: float = 0.05) -> float:
    """Exact one-sided (1 - alpha) Clopper-Pearson upper confidence bound."""
    if n <= 0:
        return 1.0
    k_clamped = max(0, min(int(k), int(n)))
    if k_clamped >= n:
        return 1.0
    if k_clamped == 0:
        return float(min(1.0, 1.0 - (alpha ** (1.0 / n))))
    return float(min(1.0, stats.beta.ppf(1.0 - alpha, k_clamped + 1, n - k_clamped)))


def compute_failure_severity(
    metrics: EpisodeMetrics,
    *,
    criteria: SuccessCriteria | None = None,
) -> tuple[float, float]:
    """Compute `(severity, search_score)` for falsification optimization.

    Returns:
        severity: Non-negative failure severity (>= 1.0 iff loss_of_control or non-finite).
        search_score: Equals `severity` on `oracle_label == "controllable"`, and is strictly
            negative (smoothly graded toward +0.05) on `boundary` / `infeasible` samples so
            optimizers target failure severity strictly inside oracle-controllable faults.
    """
    crit = SuccessCriteria() if criteria is None else criteria
    non_finite = (
        metrics.failure_reason == "non_finite_state"
        or (not np.isfinite(metrics.rms_attitude_err_deg))
        or (not np.isfinite(metrics.peak_attitude_err_deg))
    )
    if non_finite:
        severity = 10.0
    elif metrics.loss_of_control:
        rms_term = float(metrics.rms_attitude_err_deg) / max(crit.loc_steady_rms_deg, 1e-6)
        if (not metrics.recovered) or (not np.isfinite(metrics.recovery_time_s)):
            rec_term = 1.0
        else:
            rec_term = (
                max(0.0, float(metrics.recovery_time_s) - crit.recovery_deadline_s)
                / max(crit.recovery_deadline_s, 1e-6)
            )
        peak_term = float(metrics.peak_attitude_err_deg) / max(
            crit.loc_peak_post_recovery_deg, 1e-6
        )
        severity = float(1.0 + max(rms_term, rec_term, peak_term))
    else:
        rms_term = float(metrics.rms_attitude_err_deg) / max(crit.loc_steady_rms_deg, 1e-6)
        if metrics.recovered and np.isfinite(metrics.recovery_time_s):
            rec_term = float(metrics.recovery_time_s) / max(crit.recovery_deadline_s, 1e-6)
        else:
            rec_term = 0.99
        p99_term = (
            float(metrics.p99_attitude_err_deg) / max(crit.loc_peak_post_recovery_deg, 1e-6)
            if np.isfinite(metrics.p99_attitude_err_deg)
            else 0.0
        )
        raw = 0.55 * rms_term + 0.25 * rec_term + 0.20 * p99_term
        severity = float(min(0.995, max(0.0, max(raw, 0.95 * rms_term))))

    if metrics.oracle_label == "controllable":
        search_score = severity
    else:
        margin = float(metrics.oracle_margin) if np.isfinite(metrics.oracle_margin) else -0.5
        search_score = float(min(-0.05, margin - 1.0))

    return severity, search_score


@dataclass(frozen=True)
class FailureTaxonomyResult:
    """Deterministic classification of a degraded or failed episode (§3.4)."""

    primary_mode: str
    secondary_flags: tuple[str, ...]
    details: dict[str, Any]


def classify_failure_taxonomy(
    metrics: EpisodeMetrics,
    *,
    steps: list[EpisodeStepRecord] | None = None,
    lp_feasible: bool | None = None,
    matched_a7z_metrics: EpisodeMetrics | None = None,
    has_st_dropout: bool = False,
    h_max_nms: float = 6.0,
) -> FailureTaxonomyResult:
    """Tag an episode deterministically into the 9-category V3 taxonomy."""
    flags: list[str] = []

    non_finite = (
        metrics.failure_reason == "non_finite_state"
        or not np.isfinite(metrics.rms_attitude_err_deg)
    )
    if non_finite:
        flags.append("numerical_or_crash")

    oracle_mislabel = bool(metrics.oracle_label == "controllable" and (lp_feasible is False))
    if oracle_mislabel:
        flags.append("oracle_mislabel_candidate")

    sup_fn = bool(
        metrics.oracle_label == "infeasible"
        and (
            (not metrics.infeasibility_detected)
            or (
                np.isfinite(metrics.infeas_detection_latency_s)
                and metrics.infeas_detection_latency_s > 20.0
            )
        )
    )
    if sup_fn:
        flags.append("supervisor_false_negative")

    sup_fp = bool(
        metrics.oracle_label == "controllable"
        and metrics.infeasibility_detected
        and (not has_st_dropout)
    )
    if sup_fp:
        flags.append("supervisor_false_positive")

    max_est_err_deg = float("nan")
    max_cap_err = float("nan")
    min_gamma_obs = float("nan")
    max_abs_h_nms = float("nan")
    est_fail = False
    act_sat = bool(metrics.rw_saturation_fraction > 0.50)
    gate_misjudge = False

    if steps:
        att_errs = np.array([s.att_err_deg for s in steps], dtype=np.float64)
        est_errs = np.array([s.est_att_err_deg for s in steps], dtype=np.float64)
        gammas = np.array([s.gamma_obs for s in steps], dtype=np.float64)
        cap_errs = np.array(
            [
                float(np.max(np.abs(s.cap_margin_est_xyz - s.cap_margin_oracle_xyz)))
                for s in steps
            ],
            dtype=np.float64,
        )
        h_mags = np.array(
            [float(np.max(np.abs(s.wheel_momentum_nms))) for s in steps],
            dtype=np.float64,
        )
        est_diffs = np.abs(att_errs - est_errs)
        finite_diffs = est_diffs[np.isfinite(est_diffs)]
        max_est_err_deg = float(np.max(finite_diffs)) if len(finite_diffs) else float("nan")
        max_cap_err = float(np.max(cap_errs)) if len(cap_errs) else float("nan")
        min_gamma_obs = float(np.min(gammas)) if len(gammas) else float("nan")
        max_abs_h_nms = float(np.max(h_mags)) if len(h_mags) else float("nan")

        if (
            (np.isfinite(max_est_err_deg) and max_est_err_deg > 2.0)
            or (np.isfinite(max_cap_err) and max_cap_err > 0.35)
        ):
            est_fail = True
        if np.isfinite(max_abs_h_nms) and max_abs_h_nms >= 0.98 * h_max_nms:
            act_sat = True

        degraded_gate_steps = [
            s
            for s in steps
            if (
                s.gamma_obs < 0.5
                or np.max(np.abs(s.cap_margin_est_xyz - s.cap_margin_oracle_xyz)) > 0.35
            )
            and (s.rho * s.alpha * float(np.max(np.abs(s.directional_gain_xyz)))) > 0.3
        ]
        if len(degraded_gate_steps) > 0:
            gate_misjudge = True

    if est_fail:
        flags.append("estimator_failure")
    if act_sat:
        flags.append("actuator_saturation")

    policy_harmful = False
    degraded_or_failed = bool(
        metrics.loss_of_control
        or (np.isfinite(metrics.rms_attitude_err_deg) and metrics.rms_attitude_err_deg > 2.0)
    )
    if matched_a7z_metrics is not None:
        a7z_ok = bool(
            (not matched_a7z_metrics.loss_of_control)
            and np.isfinite(matched_a7z_metrics.rms_attitude_err_deg)
            and matched_a7z_metrics.rms_attitude_err_deg <= 2.0
        )
        rms_excess = (
            float(metrics.rms_attitude_err_deg - matched_a7z_metrics.rms_attitude_err_deg)
            if (
                np.isfinite(metrics.rms_attitude_err_deg)
                and np.isfinite(matched_a7z_metrics.rms_attitude_err_deg)
            )
            else 0.0
        )
        if a7z_ok and (metrics.loss_of_control or (degraded_or_failed and rms_excess > 0.5)):
            policy_harmful = True
    if policy_harmful:
        flags.append("policy_action_harmful")

    if gate_misjudge or (
        degraded_or_failed
        and (metrics.mean_rho * metrics.mean_alpha > 0.3)
        and np.isfinite(min_gamma_obs)
        and min_gamma_obs < 0.5
    ):
        flags.append("gate_trust_misjudgement")

    backbone_lim = False
    if metrics.oracle_label == "controllable" and degraded_or_failed:
        if matched_a7z_metrics is None:
            backbone_lim = True
        elif (
            matched_a7z_metrics.loss_of_control
            or (
                np.isfinite(matched_a7z_metrics.rms_attitude_err_deg)
                and matched_a7z_metrics.rms_attitude_err_deg > 2.0
            )
        ):
            backbone_lim = True
    if backbone_lim:
        flags.append("backbone_limitation")

    if not degraded_or_failed and not sup_fp and not sup_fn:
        primary = "none"
    else:
        primary = "backbone_limitation"
        for cat in (
            "numerical_or_crash",
            "oracle_mislabel_candidate",
            "supervisor_false_negative",
            "supervisor_false_positive",
            "estimator_failure",
            "actuator_saturation",
            "policy_action_harmful",
            "gate_trust_misjudgement",
            "backbone_limitation",
        ):
            if cat in flags:
                primary = cat
                break

    return FailureTaxonomyResult(
        primary_mode=primary,
        secondary_flags=tuple(flags),
        details={
            "max_est_err_deg": max_est_err_deg,
            "max_cap_err": max_cap_err,
            "min_gamma_obs": min_gamma_obs,
            "max_abs_h_nms": max_abs_h_nms,
            "lp_feasible": lp_feasible,
            "matched_a7z_rms_deg": (
                float(matched_a7z_metrics.rms_attitude_err_deg)
                if matched_a7z_metrics is not None
                else float("nan")
            ),
            "matched_a7z_loc": (
                bool(matched_a7z_metrics.loss_of_control)
                if matched_a7z_metrics is not None
                else None
            ),
        },
    )
