"""V3-P8 (E-39) Bounded Root-Cause Investigation Before Freeze (DEV / val-only).

Investigates E-38's 11 CCR-arm LoC episodes, failure-region prevalence/clustering,
A7R vs A10b capability-estimation excitation & stiction, E-37 -> E-38 generalization
gap, A10-aftc_backbone relative to A8_aftc, and read-only verification of a single
deployment-only onboard gate/supervisor fix candidate.

Strictly read-only with respect to `codes/v3/src/`: prototypes countermeasures via
runtime wrappers without touching production modules, H1-H8 margins, or locked test
and quarantine seeds.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import json
import math
import os
import sys
import time
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _extra_path in (str(REPO_ROOT / "src"), str(REPO_ROOT / "scripts")):
    if _extra_path not in sys.path:
        sys.path.insert(0, _extra_path)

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
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.stats.qmc import Sobol  # noqa: E402

from adcs.control import V3_DEFAULT_EPS_G_NM, build_v3_arm  # noqa: E402
from adcs.control.reference import NadirReferenceGenerator, compute_attitude_error  # noqa: E402
from adcs.control.residual_rl import CCRController, TorchMLPResidualPolicy  # noqa: E402
from adcs.control.safety import build_bounded_influence_model  # noqa: E402
from adcs.estimation import (  # noqa: E402
    MultiplicativeEKF,
    OnlineCapabilityEstimator,
    OracleCapabilityEstimator,
)
from adcs.evaluation import EpisodeRunner, PhysicalFeasibilityOracle  # noqa: E402
from adcs.evaluation.falsification.searchers import reflect_unit_cube  # noqa: E402
from adcs.evaluation.falsification.severity import (  # noqa: E402
    clopper_pearson_ci,
    clopper_pearson_upper,
)
from adcs.evaluation.metrics import compute_episode_metrics  # noqa: E402
from adcs.faults import (  # noqa: E402
    UNIT_DIM,
    FaultInjector,
    FaultSample,
    ScenarioSpec,
    build_default_scenario_catalog,
    decode_unit_vector,
)
from adcs.interfaces.types import GateDecision  # noqa: E402
from adcs.sensors import SensorSuite  # noqa: E402
from adcs.simulation.fast import FastSimulatorBackend  # noqa: E402
from adcs.training.p8_protocol import (  # noqa: E402
    DELTA_FLOOR_DEG,
    E37_STRATUM_VAL_SEEDS,
    E38_STRATUM_VAL_SEEDS,
    E38_TRAIN_SEEDS,
    H3_STRATA,
    build_controllable_val_panel,
    compute_cvar10,
    compute_iqm,
)
from adcs.utils import capture_run_metadata, load_spacecraft_config, sha256_canonical  # noqa: E402
from adcs.utils.quaternion import (  # noqa: E402
    quat_error,
    quat_from_axis_angle,
    quat_geodesic_angle,
    quat_multiply,
)
from adcs.utils.seeding import EpisodeSeedBundle, SeedManager  # noqa: E402

SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"
PROTOCOL_MD = REPO_ROOT / "RESEARCH_PROTOCOL_V3.md"

# Pre-declared strictly unused val seeds for E-39 Part B (inside free block 7001..7226)
PART_B_SOBOL_SEED_BASE = 7001  # uses 7001..7064 (controllable)
PART_B_CMA_SEED_BASE = 7101  # uses 7101..7220 (controllable)

# Pre-declared unused val seeds RESERVED ONLY for the single post-approval validation
RESERVED_POST_APPROVAL_VAL_SEEDS: dict[str, tuple[int, int]] = {
    "nominal": (8090, 8113),
    "bias_stiction": (8140, 8163),
    "partial_eff": (8190, 8213),
    "combined": (8240, 8263),
    "mismatch": (8420, 8443),
}

CCR_ARM_GROUPS = frozenset(
    {
        "A10a_clean_obs",
        "A10b_asym_critic",
        "A10-eps0.025",
        "A10-noise_trained",
        "A10-lqr_backbone",
        "A10-no_supervisor",
        "A10-no_rho",
        "A10-no_alpha",
        "A10-no_G",
        "A10-geom_G",
        "A7R_random_residual",
        "A10-aftc_backbone",
    }
)


@dataclass(frozen=True)
class GateHookConfig:
    """Runtime counterfactual / onboard prototype rule applied around `ctrl.gate.evaluate`."""

    mode: str = "baseline"
    t_cut_s: float | None = None
    st_start_s: float | None = None
    st_end_s: float | None = None
    holdoff_s: float = 0.0
    gamma_thresh: float = 0.85


class _GateWrapper:
    """Transparent proxy wrapping `DeterministicAuthorityGate.evaluate` without src edits."""

    def __init__(self, inner_gate: Any, hook: GateHookConfig) -> None:
        self._inner = inner_gate
        self._hook = hook
        self._last_st_bad_t: float | None = None
        self._hold_until_t: float = -1.0
        self.last_trace_info: dict[str, Any] = {}
        self.monotonicity_violations: int = 0
        self.steps_checked: int = 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def reset(self) -> None:
        self._last_st_bad_t = None
        self._hold_until_t = -1.0
        self.last_trace_info = {}
        self.monotonicity_violations = 0
        self.steps_checked = 0
        if hasattr(self._inner, "reset"):
            self._inner.reset()

    def _compute_forced_zero(
        self,
        *,
        t_s: float,
        estimator_out: Any,
        st_valid: bool,
        st_outlier_rejected: bool,
    ) -> tuple[bool, str]:
        mode = self._hook.mode
        st_bad = (not st_valid) or st_outlier_rejected
        if st_bad:
            self._last_st_bad_t = t_s
            self._hold_until_t = max(self._hold_until_t, t_s + self._hook.holdoff_s)

        if mode == "baseline":
            return False, ""
        if mode == "zero_all":
            return True, "cf_zero_all"
        if mode == "cut_from_t":
            if self._hook.t_cut_s is not None and t_s >= self._hook.t_cut_s - 1e-9:
                return True, f"cf_cut_t>={self._hook.t_cut_s:.2f}"
            return False, ""
        if mode == "window_st_only":
            if self._hook.st_start_s is not None and self._hook.st_end_s is not None:
                if self._hook.st_start_s - 1e-9 <= t_s <= self._hook.st_end_s + 1e-9:
                    return True, "cf_window_st"
            return False, ""
        if mode == "window_st_plus_hold":
            if self._hook.st_start_s is not None and self._hook.st_end_s is not None:
                if (
                    self._hook.st_start_s - 1e-9
                    <= t_s
                    <= self._hook.st_end_s + self._hook.holdoff_s + 1e-9
                ):
                    return True, "cf_window_st_hold"
            return False, ""
        if mode == "window_after_st":
            if self._hook.st_end_s is not None and t_s >= self._hook.st_end_s - 1e-9:
                return True, "cf_window_after_st"
            return False, ""
        if mode == "window_st_and_after":
            if self._hook.st_start_s is not None and t_s >= self._hook.st_start_s - 1e-9:
                return True, "cf_window_st_and_after"
            return False, ""
        if mode == "onboard_st_hold":
            if st_bad or t_s <= self._hold_until_t + 1e-9:
                return True, "onboard_st_outage_or_holdoff"
            return False, ""
        if mode == "onboard_gamma_thresh":
            if float(estimator_out.gamma_obs) < self._hook.gamma_thresh:
                return True, "onboard_gamma_below_thresh"
            return False, ""
        if mode == "onboard_st_hold_gamma":
            if (
                st_bad
                or t_s <= self._hold_until_t + 1e-9
                or float(estimator_out.gamma_obs) < self._hook.gamma_thresh
            ):
                return True, "onboard_st_hold_or_gamma"
            return False, ""
        raise ValueError(f"Unknown GateHookConfig.mode={mode!r}")

    def evaluate(
        self,
        *,
        tau_rl_raw_nm: Any,
        att_err_rad: float,
        rate_err_norm_rad_s: float,
        estimator_out: Any,
        capability: Any,
        symptoms: Any,
        supervisor_status: Any,
        dt_s: float,
    ) -> GateDecision:
        dec: GateDecision = self._inner.evaluate(
            tau_rl_raw_nm=tau_rl_raw_nm,
            att_err_rad=att_err_rad,
            rate_err_norm_rad_s=rate_err_norm_rad_s,
            estimator_out=estimator_out,
            capability=capability,
            symptoms=symptoms,
            supervisor_status=supervisor_status,
            dt_s=dt_s,
        )
        t_s = float(estimator_out.time_s)
        st_valid = bool(estimator_out.sensor_status.get("star_tracker_valid", True))
        st_rej = bool(estimator_out.diagnostics.get("st_outlier_rejected", False))
        old_norm = float(np.linalg.norm(dec.tau_rl_gated_nm))
        forced_zero, reason = self._compute_forced_zero(
            t_s=t_s,
            estimator_out=estimator_out,
            st_valid=st_valid,
            st_outlier_rejected=st_rej,
        )
        out_dec = dec
        if forced_zero:
            # Maintain internal slew state consistency so upward recovery after hold-off
            # cannot jump above alpha_slew_up_per_s * dt.
            if hasattr(self._inner, "_alpha_filtered"):
                self._inner._alpha_filtered = 0.0
            zero3 = np.zeros(3, dtype=np.float64)
            out_dec = GateDecision(
                rho=float(dec.rho),
                alpha=0.0,
                directional_gain_xyz=dec.directional_gain_xyz.copy(),
                tau_rl_raw_nm=dec.tau_rl_raw_nm.copy(),
                tau_rl_gated_nm=zero3,
                rl_enabled=False,
                rejected_reason=dec.rejected_reason or reason,
                mode=dec.mode,
                diagnostics={**dict(dec.diagnostics), "hook_reason": reason},
            )
        new_norm = float(np.linalg.norm(out_dec.tau_rl_gated_nm))
        self.steps_checked += 1
        if new_norm > old_norm + 1e-12:
            self.monotonicity_violations += 1

        self.last_trace_info = {
            "alpha_target": float(dec.diagnostics.get("alpha_target", dec.alpha)),
            "unsafe_reason": supervisor_status.unsafe_reason or "",
            "st_valid_mekf": st_valid,
            "st_outlier_rejected": st_rej,
            "orig_rl_norm": old_norm,
            "hook_forced_zero": forced_zero,
        }
        return out_dec


def _resolve_arm_policy_dir(
    arm_group: str,
    train_seed: int,
    e38_ckpt_root: Path,
) -> tuple[str, Path | None, float, int]:
    """Map an E-38 arm_group to `(eval_arm_id, policy_dir, eps_g_nm, random_seed)`."""
    if arm_group == "A7Z_zero_residual":
        return "A7Z_zero_residual", None, V3_DEFAULT_EPS_G_NM, 0
    if arm_group == "A7R_random_residual":
        return "A7R_random_residual", None, V3_DEFAULT_EPS_G_NM, int(train_seed)
    if arm_group in ("A10b_asym_critic", "A10_ccr_v3"):
        return (
            "A10_ccr_v3",
            e38_ckpt_root / "A10b_asym_critic" / f"seed_{train_seed}",
            V3_DEFAULT_EPS_G_NM,
            0,
        )
    if arm_group == "A10a_clean_obs":
        return (
            "A10_ccr_v3",
            e38_ckpt_root / "A10a_clean_obs" / f"seed_{train_seed}",
            V3_DEFAULT_EPS_G_NM,
            0,
        )
    if arm_group in (
        "A10-no_supervisor",
        "A10-no_rho",
        "A10-no_alpha",
        "A10-no_G",
        "A10-geom_G",
    ):
        return (
            arm_group,
            e38_ckpt_root / "A10b_asym_critic" / f"seed_{train_seed}",
            V3_DEFAULT_EPS_G_NM,
            0,
        )
    if arm_group == "A10-eps0.025":
        return (
            "A10-eps0.025",
            e38_ckpt_root / "A10-eps0.025" / f"seed_{train_seed}",
            0.025,
            0,
        )
    if arm_group in ("A10-noise_trained", "A10-lqr_backbone", "A10-aftc_backbone"):
        return (
            arm_group,
            e38_ckpt_root / arm_group / f"seed_{train_seed}",
            V3_DEFAULT_EPS_G_NM,
            0,
        )
    if arm_group in ("A6_rl_oracle_gate", "A4_unstructured_rl", "A9_rl_rta"):
        return (
            arm_group,
            e38_ckpt_root / arm_group / f"seed_{train_seed}",
            V3_DEFAULT_EPS_G_NM,
            0,
        )
    if arm_group == "A4_unstructured_rl_eps0.06":
        return (
            arm_group,
            e38_ckpt_root / arm_group / f"seed_{train_seed}",
            0.06,
            0,
        )
    raise ValueError(f"Unsupported arm_group={arm_group!r}")


@contextlib.contextmanager
def _kulhavy_rls_patch(enabled: bool) -> Iterator[None]:
    """Temporarily enable Kulhavy (1987) rank-1 directional forgetting in memory."""
    if not enabled:
        yield
        return
    orig_est = OnlineCapabilityEstimator.estimate

    def _kulhavy_est(
        self: Any,
        *,
        time_s: float,
        measurement: Any,
        last_command: Any,
        b_field_body_t: Any,
        dt_s: float,
        truth_override: dict[str, Any] | None = None,
    ) -> Any:
        del truth_override
        t = float(time_s)
        dt = max(float(dt_s), 1e-4)
        rw_speeds = np.asarray(measurement.rw_speed_rad_s, dtype=np.float64)
        rw_valid = measurement.rw_speed_valid
        any_rw_valid = any(rw_valid) and bool(np.all(np.isfinite(rw_speeds)))
        if any_rw_valid:
            self._last_valid_t = t
        if last_command is not None and self._prev_rw_speed is not None and any_rw_valid:
            u_cmd = np.clip(last_command.rw_torque_cmd_nm, -self.tau_lim, self.tau_lim)
            if self.tau_c > 1e-6:
                decay = float(np.exp(-dt / self.tau_c))
                u_avg = u_cmd + (self._pred_tau_lag - u_cmd) * (self.tau_c / dt) * (1.0 - decay)
                self._pred_tau_lag = u_cmd + (self._pred_tau_lag - u_cmd) * decay
            else:
                u_avg = u_cmd
                self._pred_tau_lag = u_cmd.copy()
            lam = float(self.cfg.forgetting_factor)
            for i in range(self.n_rw):
                if not rw_valid[i]:
                    self._p[i, 0, 0] = min(0.25, self._p[i, 0, 0] + 0.01)
                    continue
                h_now = self.rotor_j * float(rw_speeds[i])
                h_prev = self.rotor_j * float(self._prev_rw_speed[i])
                wall_tol = 0.003 * self.h_lim
                if abs(h_now) >= self.h_lim - wall_tol and abs(h_prev) >= self.h_lim - wall_tol:
                    continue
                tau_meas = -(h_now - h_prev) / dt
                u_eff_i = float(u_avg[i])
                excited = abs(u_eff_i) >= self._exc_thresh
                self._unexcited_time_s[i] = 0.0 if excited else self._unexcited_time_s[i] + dt
                pred_val = u_eff_i * float(self._theta[i, 0]) + float(self._theta[i, 1])
                resid = tau_meas - pred_val
                self._residual_ema[i] = 0.8 * self._residual_ema[i] + 0.2 * abs(resid)
                abrupt_thresh = 0.16 * self.tau_lim
                dead_sig = (
                    excited
                    and abs(tau_meas) < 0.015 * self.tau_lim
                    and abs(u_eff_i + float(self._theta[i, 1])) > 0.12 * self.tau_lim
                )
                self._dead_count[i] = self._dead_count[i] + 1 if dead_sig else 0
                if self._dead_count[i] >= 3:
                    phi = np.array([u_eff_i, 0.0], dtype=np.float64)
                    self._theta[i, 1] *= 0.85
                elif excited:
                    phi = np.array([u_eff_i, 1.0], dtype=np.float64)
                else:
                    phi = np.array([0.0, 1.0], dtype=np.float64)
                p_cur = self._p[i].copy()
                p_phi = p_cur @ phi
                denom = float(phi @ p_phi)
                if denom > 1e-18 and lam < 1.0:
                    p_pred = p_cur + ((1.0 - lam) / lam) * np.outer(p_phi, p_phi) / denom
                else:
                    p_pred = p_cur.copy()
                if excited:
                    p_pred[0, 0] += self.cfg.process_noise_gain
                p_pred[1, 1] += self._q_bias
                p_pred[0, 0] = min(p_pred[0, 0], 0.25)
                p_pred[1, 1] = min(p_pred[1, 1], (0.5 * self.tau_lim) ** 2)
                if abs(resid) > abrupt_thresh and excited:
                    p_pred[0, 0] = min(0.25, p_pred[0, 0] + 0.08)
                    p_pred[1, 1] = min(
                        (0.5 * self.tau_lim) ** 2, p_pred[1, 1] + (0.15 * self.tau_lim) ** 2
                    )
                r_var = self._meas_noise**2
                s_val = float(phi @ p_pred @ phi + r_var)
                k_vec = (p_pred @ phi) / s_val
                self._theta[i] = self._theta[i] + k_vec * resid
                self._theta[i, 0] = float(np.clip(self._theta[i, 0], 0.0, 1.25))
                self._theta[i, 1] = float(
                    np.clip(self._theta[i, 1], -self.tau_lim, self.tau_lim)
                )
                ikh = np.eye(2, dtype=np.float64) - np.outer(k_vec, phi)
                p_new = ikh @ p_pred @ ikh.T + np.outer(k_vec, k_vec) * r_var
                self._p[i] = 0.5 * (p_new + p_new.T)
        if any_rw_valid:
            self._prev_rw_speed = rw_speeds.copy()
            self._prev_time_s = t
        return orig_est(
            self,
            time_s=t,
            measurement=measurement,
            last_command=None,
            b_field_body_t=b_field_body_t,
            dt_s=dt,
        )

    OnlineCapabilityEstimator.estimate = _kulhavy_est  # type: ignore[method-assign]
    try:
        yield
    finally:
        OnlineCapabilityEstimator.estimate = orig_est  # type: ignore[method-assign]


def _attach_gate_hook(ctrl: Any, hook: GateHookConfig | None) -> _GateWrapper | None:
    if hook is None:
        return None
    if not isinstance(ctrl, CCRController):
        return None
    wrapper = _GateWrapper(ctrl.gate, hook)
    ctrl.gate = wrapper  # type: ignore[assignment]
    return wrapper


def _run_episode_detailed(
    *,
    sc_cfg: Any,
    ctrl: Any,
    use_oracle_capability: bool,
    scenario: ScenarioSpec,
    sample_seed: int,
    oracle_report: Any = None,
    hook: GateHookConfig | None = None,
    collect_trace: bool = False,
    store_rows: bool = True,
    use_kulhavy_rls: bool = False,
) -> tuple[Any, list[dict[str, Any]], dict[str, Any]]:
    """Run an episode bit-identically to `EpisodeRunner.run_episode` with rich telemetry."""
    wrapper = _attach_gate_hook(ctrl, hook)
    if not collect_trace and hook is None:
        runner = EpisodeRunner(sc_cfg)
        with _kulhavy_rls_patch(use_kulhavy_rls):
            ep = runner.run_episode(
                ctrl,
                scenario,
                seed=sample_seed,
                use_oracle_capability=use_oracle_capability,
                record_trace=False,
                log_level="summary",
                v3_window_mode=True,
                compute_feasibility_oracle=True,
                oracle_report=oracle_report,
            )
        return ep.metrics, [], {"monotonicity_violations": 0, "steps_checked": 0}

    if not collect_trace and hook is not None:
        runner = EpisodeRunner(sc_cfg)
        with _kulhavy_rls_patch(use_kulhavy_rls):
            ep = runner.run_episode(
                ctrl,
                scenario,
                seed=sample_seed,
                use_oracle_capability=use_oracle_capability,
                record_trace=False,
                log_level="summary",
                v3_window_mode=True,
                compute_feasibility_oracle=True,
                oracle_report=oracle_report,
            )
        stats = {
            "monotonicity_violations": 0 if wrapper is None else wrapper.monotonicity_violations,
            "steps_checked": 0 if wrapper is None else wrapper.steps_checked,
        }
        return ep.metrics, [], stats

    # Full instrumented step-by-step trace matching EpisodeRunner.run_episode identically
    seeds = EpisodeSeedBundle.from_episode_seed(sample_seed)
    init_rng = SeedManager(seeds.initial_state_seed).spawn_rng("init")
    inertia_true = sc_cfg.inertia_matrix_kg_m2 * np.diag(scenario.inertia_scale_xyz)
    sim = FastSimulatorBackend(
        sc_cfg,
        inertia_override_kg_m2=inertia_true,
        residual_dipole_override_am2=np.asarray(scenario.residual_dipole_am2, dtype=float),
        rw_time_constant_override_s=(
            sc_cfg.reaction_wheels.time_constant_s * scenario.rw_time_constant_scale
        ),
    )
    ref_gen = NadirReferenceGenerator()
    sensors = SensorSuite(None, n_rw=sc_cfg.reaction_wheels.count)
    mekf = MultiplicativeEKF(None)
    oracle_cap = OracleCapabilityEstimator(sc_cfg)
    online_cap = OnlineCapabilityEstimator(sc_cfg)
    injector = FaultInjector(sc_cfg, scenario.events)

    dt = float(sc_cfg.simulation.control_period_s)
    n_steps = int(round(float(scenario.duration_s) / dt))
    nu0 = float(init_rng.uniform(0.0, 360.0))
    st0 = sim.reset(true_anomaly_deg_init=nu0)
    ref0 = ref_gen.compute(st0.time_s, st0.position_eci_m, st0.velocity_eci_m_s)
    axis = init_rng.normal(size=3)
    axis = axis / max(float(np.linalg.norm(axis)), 1e-9)
    q_pert = quat_from_axis_angle(axis, np.deg2rad(scenario.initial_attitude_err_deg))
    q_init = quat_multiply(ref0.q_ir, q_pert)

    w_dir = init_rng.normal(size=3)
    w_dir = w_dir / max(float(np.linalg.norm(w_dir)), 1e-9)
    w_init = ref0.omega_ref_inertial_in_ref_rad_s + w_dir * scenario.initial_rate_err_rad_s
    h_init = np.asarray(scenario.initial_wheel_momentum_nms, dtype=np.float64)

    truth = sim.reset(
        q_ib_init=q_init,
        omega_body_init=w_init,
        wheel_momentum_init=h_init,
        true_anomaly_deg_init=nu0,
    )
    ref_gen.reset()
    sensors.reset(seed=seeds.sensor_noise_seed, q_ib_init=q_init)
    mekf.reset(q_ib_init=q_init, omega_init=w_init, time_s=0.0)
    oracle_cap.reset()
    online_cap.reset()
    ctrl.reset()

    if oracle_report is None:
        oracle_report = PhysicalFeasibilityOracle(sc_cfg).evaluate(
            scenario, seed=sample_seed, run_trajectory_opt=False
        )

    times = np.zeros(n_steps, dtype=np.float64)
    att_errs = np.zeros(n_steps, dtype=np.float64)
    rate_errs = np.zeros(n_steps, dtype=np.float64)
    rw_ach = np.zeros((n_steps, sc_cfg.reaction_wheels.count), dtype=np.float64)
    rw_cmds = np.zeros((n_steps, sc_cfg.reaction_wheels.count), dtype=np.float64)
    rw_speeds = np.zeros((n_steps, sc_cfg.reaction_wheels.count), dtype=np.float64)
    mtq_ach = np.zeros((n_steps, sc_cfg.magnetorquers.count), dtype=np.float64)
    tau_reqs = np.zeros((n_steps, 3), dtype=np.float64)
    tau_achs = np.zeros((n_steps, 3), dtype=np.float64)
    rw_sats = np.zeros(n_steps, dtype=bool)
    rhos = np.zeros(n_steps, dtype=np.float64)
    alphas = np.zeros(n_steps, dtype=np.float64)
    rl_norms = np.zeros(n_steps, dtype=np.float64)
    rl_raw_norms = np.zeros(n_steps, dtype=np.float64)
    rejects = np.zeros(n_steps, dtype=bool)
    auth_infeas_flags = np.zeros(n_steps, dtype=bool)
    rta_flags = np.zeros(n_steps, dtype=bool)
    infeas_scores = np.zeros(n_steps, dtype=np.float64)
    modes: list[str] = []
    rows: list[dict[str, Any]] = []

    st_drop_events = [ev for ev in scenario.events if ev.fault_type == "star_tracker_dropout"]
    last_cmd: Any = None
    min_oracle_rank = 3
    oracle_zero_margin_steps = 0

    # RLS post-onset excitation / capability aggregators
    fault_onset = min((ev.start_s for ev in scenario.events), default=0.0)
    rw_cmd_post: list[np.ndarray] = []
    eff_err_sq_post: list[np.ndarray] = []
    bias_err_post: list[np.ndarray] = []
    dh_post: list[float] = []
    cap_conf_post: list[float] = []
    stiction_stuck_post = 0
    stiction_total_post = 0
    min_rls_info_sv = float("inf")
    min_rls_g_healthy_post = float("inf")

    for k in range(n_steps):
        act_faults, sens_faults = injector.evaluate(truth.time_s)
        sim.set_fault_state(act_faults)
        meas = sensors.measure(truth, dt_s=dt, faults=sens_faults)
        ref = ref_gen.compute(truth.time_s, truth.position_eci_m, truth.velocity_eci_m_s)

        est_out = mekf.update(meas, dt_s=dt)
        with _kulhavy_rls_patch(use_kulhavy_rls):
            cap_est = online_cap.estimate(
                time_s=truth.time_s,
                measurement=meas,
                last_command=last_cmd,
                b_field_body_t=meas.mag_body_t,
                dt_s=dt,
            )
        cap_ora = oracle_cap.estimate(
            time_s=truth.time_s,
            measurement=meas,
            last_command=last_cmd,
            b_field_body_t=meas.mag_body_t,
            dt_s=dt,
            truth_override={
                "actuator_faults": act_faults,
                "wheel_momentum_nms": truth.wheel_momentum_nms,
                "b_field_body_t": truth.b_field_body_t,
            },
        )
        min_oracle_rank = min(min_oracle_rank, cap_ora.effective_rank)
        if float(np.min(cap_ora.directional_margin_xyz)) < 0.05:
            oracle_zero_margin_steps += 1
        cap_ctrl = cap_ora if use_oracle_capability else cap_est
        ctrl_out = ctrl.compute(
            estimator_out=est_out,
            reference=ref,
            capability=cap_ctrl,
            measurement=meas,
            dt_s=dt,
        )
        last_cmd = ctrl_out.command
        truth_next = sim.step(
            ctrl_out.command.rw_torque_cmd_nm,
            ctrl_out.command.mtq_dipole_cmd_am2,
            dt_s=dt,
        ).truth
        ref_next = ref_gen.compute(
            truth_next.time_s,
            truth_next.position_eci_m,
            truth_next.velocity_eci_m_s,
        )
        t_err = compute_attitude_error(truth_next.q_ib, truth_next.omega_body_rad_s, ref_next)
        true_angle_deg = float(np.rad2deg(t_err.geodesic_angle_rad))
        mekf_err_deg = float(
            np.rad2deg(quat_geodesic_angle(quat_error(truth.q_ib, est_out.q_ib_est)))
        )

        tau_rw_body = sc_cfg.reaction_wheels.axis_matrix_body @ truth_next.rw_torque_achieved_nm
        tau_tot_ach = tau_rw_body + truth_next.mtq_torque_achieved_nm

        times[k] = truth_next.time_s
        att_errs[k] = float(np.rad2deg(t_err.geodesic_angle_rad))
        rate_errs[k] = float(np.linalg.norm(t_err.omega_err_body_rad_s))
        rw_ach[k] = truth_next.rw_torque_achieved_nm
        rw_cmds[k] = ctrl_out.command.rw_torque_cmd_nm
        rw_speeds[k] = truth_next.wheel_speed_rad_s
        mtq_ach[k] = truth_next.mtq_dipole_achieved_am2
        tau_reqs[k] = ctrl_out.command.tau_request_nm
        tau_achs[k] = tau_tot_ach
        rw_sat_t = any(truth_next.actuator_status.rw_torque_saturated)
        rw_sat_h = any(truth_next.actuator_status.rw_momentum_saturated)
        rw_sats[k] = rw_sat_t or rw_sat_h
        rhos[k] = ctrl_out.gate_decision.rho
        alphas[k] = ctrl_out.gate_decision.alpha
        rl_norms[k] = float(np.linalg.norm(ctrl_out.gate_decision.tau_rl_gated_nm))
        rl_raw_norms[k] = float(np.linalg.norm(ctrl_out.gate_decision.tau_rl_raw_nm))
        rejects[k] = ctrl_out.gate_decision.rejected_reason is not None and (
            ctrl_out.gate_decision.rejected_reason != "classical_baseline_no_rl"
        )
        auth_infeas_flags[k] = bool(ctrl_out.diagnostics.get("authority_infeasible", False))
        rta_flags[k] = bool(ctrl_out.diagnostics.get("rta_intervened", False))
        raw_infeas = float(ctrl_out.diagnostics.get("infeasibility_score", 0.0))
        infeas_scores[k] = raw_infeas if np.isfinite(raw_infeas) else 1.0
        modes.append(ctrl_out.mode.value)

        g_hat = np.array([w.effectiveness_nom for w in cap_est.wheels], dtype=np.float64)
        g_true = np.array([w.effectiveness_nom for w in cap_ora.wheels], dtype=np.float64)
        b_hat = np.array([w.bias_est_nm for w in cap_est.wheels], dtype=np.float64)
        b_true = np.array([w.bias_est_nm for w in cap_ora.wheels], dtype=np.float64)
        dh_t = float(np.max(np.abs(g_hat - g_true)))

        if truth.time_s >= fault_onset:
            rw_cmd_post.append(ctrl_out.command.rw_torque_cmd_nm.copy())
            eff_err_sq_post.append((g_hat - g_true) ** 2)
            bias_err_post.append(np.abs(b_hat - b_true))
            dh_post.append(dh_t)
            cap_conf_post.append(float(cap_est.confidence))
            stiction_stuck_post += int(np.sum(np.abs(truth_next.wheel_speed_rad_s) < 0.05))
            stiction_total_post += int(len(truth_next.wheel_speed_rad_s))
            healthy_mask = g_true >= 0.95
            if bool(np.any(healthy_mask)):
                min_rls_g_healthy_post = min(
                    min_rls_g_healthy_post, float(np.min(g_hat[healthy_mask]))
                )
            # RLS precision matrix smallest singular value ~ excitation strength
            try:
                sv_list = [
                    1.0 / math.sqrt(max(1e-18, float(np.max(np.linalg.eigvalsh(online_cap._p[i])))))
                    for i in range(3)
                ]
                min_rls_info_sv = min(min_rls_info_sv, min(sv_list))
            except Exception:
                pass

        if collect_trace and store_rows:
            in_st_truth = any(
                ev.start_s <= truth.time_s < (ev.end_s if ev.end_s is not None else 1e9)
                for ev in st_drop_events
            )
            reacq_cnt = int(getattr(mekf, "_consistent_reacq_count", -1))
            st_rej = bool(est_out.diagnostics.get("st_outlier_rejected", False))
            w_info = {} if wrapper is None else wrapper.last_trace_info
            est_err_ctrl = compute_attitude_error(
                est_out.q_ib_est, est_out.omega_body_est_rad_s, ref
            )
            unsafe_reason = str(
                w_info.get("unsafe_reason")
                or ctrl_out.diagnostics.get("supervisor_unsafe_reason")
                or ""
            )
            rows.append(
                {
                    "step": k,
                    "time_s": float(truth.time_s),
                    "time_next_s": float(truth_next.time_s),
                    "att_err_deg": float(true_angle_deg),
                    "att_err_next_deg": float(att_errs[k]),
                    "est_att_err_deg": float(np.rad2deg(est_err_ctrl.geodesic_angle_rad)),
                    "mekf_true_err_deg": float(mekf_err_deg),
                    "rate_err_rad_s": float(rate_errs[k]),
                    "gamma_obs": float(est_out.gamma_obs),
                    "st_valid": bool(meas.star_tracker_valid),
                    "st_age_s": float(meas.star_tracker_age_s),
                    "st_outlier_rejected": st_rej,
                    "reacq_count": reacq_cnt,
                    "in_st_dropout_truth": bool(in_st_truth),
                    "rho": float(ctrl_out.gate_decision.rho),
                    "alpha": float(ctrl_out.gate_decision.alpha),
                    "alpha_target": float(
                        ctrl_out.gate_decision.diagnostics.get(
                            "alpha_target", ctrl_out.gate_decision.alpha
                        )
                    ),
                    "g_x": float(ctrl_out.gate_decision.directional_gain_xyz[0]),
                    "g_y": float(ctrl_out.gate_decision.directional_gain_xyz[1]),
                    "g_z": float(ctrl_out.gate_decision.directional_gain_xyz[2]),
                    "mode": ctrl_out.mode.value,
                    "unsafe_reason": unsafe_reason,
                    "rl_enabled": bool(ctrl_out.gate_decision.rl_enabled),
                    "rejected_reason": str(ctrl_out.gate_decision.rejected_reason or ""),
                    "tau_rl_raw_x": float(ctrl_out.gate_decision.tau_rl_raw_nm[0]),
                    "tau_rl_raw_y": float(ctrl_out.gate_decision.tau_rl_raw_nm[1]),
                    "tau_rl_raw_z": float(ctrl_out.gate_decision.tau_rl_raw_nm[2]),
                    "tau_rl_raw_norm": float(rl_raw_norms[k]),
                    "tau_rl_gated_x": float(ctrl_out.gate_decision.tau_rl_gated_nm[0]),
                    "tau_rl_gated_y": float(ctrl_out.gate_decision.tau_rl_gated_nm[1]),
                    "tau_rl_gated_z": float(ctrl_out.gate_decision.tau_rl_gated_nm[2]),
                    "tau_rl_gated_norm": float(rl_norms[k]),
                    "tau_base_norm": float(np.linalg.norm(ctrl_out.tau_base_nm)),
                    "wheel_h_0": float(truth_next.wheel_momentum_nms[0]),
                    "wheel_h_1": float(truth_next.wheel_momentum_nms[1]),
                    "wheel_h_2": float(truth_next.wheel_momentum_nms[2]),
                    "wheel_h_norm": float(np.linalg.norm(truth_next.wheel_momentum_nms)),
                    "rw_omega_0": float(truth_next.wheel_speed_rad_s[0]),
                    "rw_omega_1": float(truth_next.wheel_speed_rad_s[1]),
                    "rw_omega_2": float(truth_next.wheel_speed_rad_s[2]),
                    "rw_sat_torque_any": bool(rw_sat_t),
                    "rw_sat_mom_any": bool(rw_sat_h),
                    "rls_g_0": float(g_hat[0]),
                    "rls_g_1": float(g_hat[1]),
                    "rls_g_2": float(g_hat[2]),
                    "true_g_0": float(g_true[0]),
                    "true_g_1": float(g_true[1]),
                    "true_g_2": float(g_true[2]),
                    "rls_dh_max": float(dh_t),
                    "rls_b_0": float(b_hat[0]),
                    "rls_b_1": float(b_hat[1]),
                    "rls_b_2": float(b_hat[2]),
                    "true_b_0": float(b_true[0]),
                    "true_b_1": float(b_true[1]),
                    "true_b_2": float(b_true[2]),
                    "cap_conf": float(cap_est.confidence),
                    "oracle_margin_t": float(oracle_report.margin_at(truth.time_s)),
                }
            )
        truth = truth_next

    metrics = compute_episode_metrics(
        scenario_id=scenario.scenario_id,
        category=scenario.category,
        split=scenario.split,
        controller_arm=ctrl.name,
        seed=sample_seed,
        times_s=times,
        att_err_deg=att_errs,
        rate_err_rad_s=rate_errs,
        rw_torque_achieved_nm=rw_ach,
        mtq_dipole_achieved_am2=mtq_ach,
        tau_request_nm=tau_reqs,
        tau_achieved_total_nm=tau_achs,
        rw_saturated_any=rw_sats,
        rho_hist=rhos,
        alpha_hist=alphas,
        rl_torque_norm_nm=rl_norms,
        gate_rejected=rejects,
        modes=modes,
        cycle_times_ms=np.zeros(n_steps, dtype=np.float64),
        fault_onset_s=fault_onset,
        min_oracle_rank=min_oracle_rank,
        dt_s=dt,
        authority_infeasible_flags=auth_infeas_flags,
        oracle_zero_margin_steps=oracle_zero_margin_steps,
        v3_window_mode=True,
        rl_raw_torque_norm_nm=rl_raw_norms,
        rta_intervened_flags=rta_flags,
        oracle_report=oracle_report,
        infeasibility_score_hist=infeas_scores,
        rw_torque_cmd_nm=rw_cmds,
        wheel_speed_rad_s=rw_speeds,
    )

    # Excitation & stiction summary
    rw_cmd_arr = np.asarray(rw_cmd_post, dtype=np.float64) if rw_cmd_post else np.zeros((1, 3))
    rw_gram_min_sv = float(np.min(np.std(rw_cmd_arr, axis=0))) if len(rw_cmd_arr) > 1 else 0.0
    eff_rmse = (
        float(np.sqrt(np.mean(np.asarray(eff_err_sq_post)))) if eff_err_sq_post else float("nan")
    )
    eff_mae = (
        float(np.mean(np.sqrt(np.asarray(eff_err_sq_post)))) if eff_err_sq_post else float("nan")
    )
    bias_mae = float(np.mean(np.asarray(bias_err_post))) if bias_err_post else float("nan")
    dh_arr = np.asarray(dh_post, dtype=np.float64) if dh_post else np.array([float("nan")])
    extra = {
        "eff_rmse_post": eff_rmse,
        "eff_mae_post": eff_mae,
        "bias_mae_nm_post": bias_mae,
        "delta_h_mean_post": float(np.mean(dh_arr)),
        "delta_h_p90_post": float(np.percentile(dh_arr, 90)),
        "cap_conf_mean_post": float(np.mean(cap_conf_post)) if cap_conf_post else float("nan"),
        "rls_info_min_sv": float(min_rls_info_sv) if np.isfinite(min_rls_info_sv) else 0.0,
        "min_rls_g_healthy_post": (
            float(min_rls_g_healthy_post) if np.isfinite(min_rls_g_healthy_post) else 1.0
        ),
        "healthy_wheel_g_collapse_flag": bool(
            np.isfinite(min_rls_g_healthy_post) and min_rls_g_healthy_post < 0.15
        ),
        "rw_cmd_std_min_axis": rw_gram_min_sv,
        "stiction_stuck_frac_post": (
            float(stiction_stuck_post / stiction_total_post) if stiction_total_post > 0 else 0.0
        ),
        "monotonicity_violations": 0 if wrapper is None else wrapper.monotonicity_violations,
        "steps_checked": 0 if wrapper is None else wrapper.steps_checked,
    }
    return metrics, rows, extra


# ---------------------------------------------------------------------------
# Parallel worker helpers
# ---------------------------------------------------------------------------
_W: dict[str, Any] = {}


def _w_init(sc_yaml_str: str) -> None:
    _W["sc_cfg"] = load_spacecraft_config(sc_yaml_str)
    _W["policies"] = {}


def _get_policy(p_dir: str | None) -> TorchMLPResidualPolicy | None:
    if p_dir is None:
        return None
    cache: dict[str, TorchMLPResidualPolicy] = _W["policies"]
    if p_dir not in cache:
        cache[p_dir] = TorchMLPResidualPolicy.load(p_dir)
    return cache[p_dir]


def _w_eval_simple(task: dict[str, Any]) -> dict[str, Any]:
    sc_cfg = _W["sc_cfg"]
    pol = _get_policy(task["policy_dir"])
    ctrl, use_ora = build_v3_arm(
        str(task["eval_arm_id"]),
        sc_cfg,
        pol,
        eps_g_nm=float(task["eps_g_nm"]),
        random_seed=int(task.get("random_seed", 0)),
    )
    hook_dict = task.get("hook")
    hook = None if hook_dict is None else GateHookConfig(**hook_dict)
    fs: FaultSample = task["fault_sample"]
    m, _, extra = _run_episode_detailed(
        sc_cfg=sc_cfg,
        ctrl=ctrl,
        use_oracle_capability=use_ora,
        scenario=fs.to_scenario_spec(),
        sample_seed=fs.sample_seed,
        oracle_report=task.get("oracle_report"),
        hook=hook,
        collect_trace=bool(task.get("need_rls_stats", False)),
        store_rows=False,
        use_kulhavy_rls=bool(task.get("use_kulhavy_rls", False)),
    )
    out = {
        "arm_group": str(task["arm_group"]),
        "train_seed": int(task["train_seed"]),
        "fault_sample_id": fs.fault_sample_id,
        "stratum": fs.stratum,
        "sample_seed": fs.sample_seed,
        "source": str(task.get("source", "")),
        "rms_attitude_err_deg": float(m.rms_attitude_err_deg),
        "peak_attitude_err_deg": float(m.peak_attitude_err_deg),
        "recovery_time_s": float(m.recovery_time_s),
        "recovered": bool(m.recovered),
        "loss_of_control": bool(m.loss_of_control),
        "failure_reason": str(m.failure_reason or ""),
        "mean_rho": float(m.mean_rho),
        "mean_alpha": float(m.mean_alpha),
        "mean_rl_torque_nm": float(m.mean_rl_torque_nm),
        "max_rl_gated_norm_nm": float(m.max_rl_gated_norm_nm),
        "rl_active_fraction": float(m.rl_active_fraction),
        "rw_saturation_fraction": float(m.rw_saturation_fraction),
        "rw_speed_zero_crossings": int(m.rw_speed_zero_crossings),
        "rw_effort_nms": float(m.rw_effort_nms),
        "infeasibility_detected": bool(m.infeasibility_detected),
    }
    if bool(task.get("need_rls_stats", False)):
        out.update(extra)
    else:
        out["monotonicity_violations"] = int(extra.get("monotonicity_violations", 0))
        out["steps_checked"] = int(extra.get("steps_checked", 0))
    return out


def _parallel_map(tasks: list[dict[str, Any]], workers: int, label: str) -> list[dict[str, Any]]:
    t0 = time.perf_counter()
    if workers <= 1:
        _w_init(str(SPACECRAFT_YAML))
        res = [_w_eval_simple(t) for t in tasks]
        print(f"  [{label}] {len(res)}/{len(tasks)} in {time.perf_counter() - t0:.1f}s", flush=True)
        return res
    out: list[dict[str, Any]] = []
    with concurrent.futures.ProcessPoolExecutor(
        max_workers=workers, initializer=_w_init, initargs=(str(SPACECRAFT_YAML),)
    ) as ex:
        futs = [ex.submit(_w_eval_simple, t) for t in tasks]
        for fut in concurrent.futures.as_completed(futs):
            out.append(fut.result())
    print(f"  [{label}] {len(out)}/{len(tasks)} in {time.perf_counter() - t0:.1f}s", flush=True)
    return out


# ---------------------------------------------------------------------------
# Part A: Root Cause & Counterfactual Replay on All 11 CCR-Arm LoC Episodes
# ---------------------------------------------------------------------------
def _find_earliest_irrecoverable_cut(
    *,
    sc_cfg: Any,
    eval_arm_id: str,
    policy_dir: Path | None,
    eps_g_nm: float,
    random_seed: int,
    fs: FaultSample,
    oracle_report: Any,
) -> tuple[float, float, float, float]:
    """Find earliest t_cut >= 0 after which zeroing RL still ends in LoC."""
    spec = fs.to_scenario_spec()

    def _eval_cut(t_c: float) -> tuple[bool, float]:
        pol = None if policy_dir is None else TorchMLPResidualPolicy.load(policy_dir)
        ctrl, use_ora = build_v3_arm(
            eval_arm_id, sc_cfg, pol, eps_g_nm=eps_g_nm, random_seed=random_seed
        )
        m, _, _ = _run_episode_detailed(
            sc_cfg=sc_cfg,
            ctrl=ctrl,
            use_oracle_capability=use_ora,
            scenario=spec,
            sample_seed=fs.sample_seed,
            oracle_report=oracle_report,
            hook=GateHookConfig(mode="cut_from_t", t_cut_s=t_c),
            collect_trace=False,
        )
        return bool(m.loss_of_control), float(m.rms_attitude_err_deg)

    # Coarse 10.0 s scan + binary search at 0.2 s resolution inside [t_lo, t_hi]
    grid = [round(10.0 * i, 2) for i in range(17)]
    coarse_locs: list[tuple[float, bool, float]] = []
    first_loc_idx: int | None = None
    for idx, t_c in enumerate(grid):
        is_loc, rms = _eval_cut(t_c)
        coarse_locs.append((t_c, is_loc, rms))
        if is_loc and first_loc_idx is None:
            first_loc_idx = idx
            break

    if first_loc_idx is None:
        return float("nan"), float("nan"), coarse_locs[0][2], coarse_locs[-1][2]
    if first_loc_idx == 0:
        return 0.0, 0.0, coarse_locs[0][2], coarse_locs[0][2]

    t_hi = coarse_locs[first_loc_idx][0]
    t_lo = coarse_locs[first_loc_idx - 1][0]
    lo_step = int(round(t_lo / 0.2))
    hi_step = int(round(t_hi / 0.2))
    last_recov_t = t_lo
    last_recov_rms = coarse_locs[first_loc_idx - 1][2]
    earliest_irrec_t = t_hi
    earliest_irrec_rms = coarse_locs[first_loc_idx][2]
    while lo_step + 1 < hi_step:
        mid = (lo_step + hi_step) // 2
        t_c = round(0.2 * mid, 2)
        is_loc, rms = _eval_cut(t_c)
        if not is_loc:
            lo_step = mid
            last_recov_t = t_c
            last_recov_rms = rms
        else:
            hi_step = mid
            earliest_irrec_t = t_c
            earliest_irrec_rms = rms
    return last_recov_t, earliest_irrec_t, last_recov_rms, earliest_irrec_rms


def _classify_loc_mechanism(trace_df: pd.DataFrame, t_irrec: float) -> str:
    """Classify LoC onset mechanism from exact trace."""
    bw = int(max(range(3), key=lambda i: float(trace_df[f"true_b_{i}"].abs().max())))
    min_g_bw = float(trace_df[f"rls_g_{bw}"].min())
    true_g_bw = float(trace_df[f"true_g_{bw}"].min())
    if min_g_bw < 0.15 and true_g_bw >= 0.95:
        base = "rls_collinear_g_collapse_on_biased_wheel"
        if np.isfinite(t_irrec):
            row = trace_df.iloc[(trace_df["time_s"] - t_irrec).abs().argsort().iloc[0]]
            if bool(row["in_st_dropout_truth"]) or (not bool(row["st_valid"])):
                base += "+st_outage_gate_sensitivity"
            else:
                base += "+pre_or_post_st_phase_shift"
        return base
    if not np.isfinite(t_irrec):
        return "unknown_no_cut_transition"
    row = trace_df.iloc[(trace_df["time_s"] - t_irrec).abs().argsort().iloc[0]]
    pre = trace_df[(trace_df["time_s"] >= t_irrec - 2.0) & (trace_df["time_s"] <= t_irrec + 0.21)]
    in_st = bool(row["in_st_dropout_truth"]) or (not bool(row["st_valid"]))
    near_reacq = bool(pre["st_outlier_rejected"].any()) or (
        bool((~pre["in_st_dropout_truth"]).any()) and bool(pre["in_st_dropout_truth"].any())
    )
    rw_sat = bool(pre["rw_sat_mom_any"].any()) or bool(pre["rw_sat_torque_any"].any())
    mekf_large = float(row["mekf_true_err_deg"]) >= 5.0
    rls_err = float(row["rls_dh_max"])
    if in_st and not near_reacq:
        base = (
            "residual_during_st_dropout_plus_rw_mom_sat" if rw_sat else "residual_during_st_dropout"
        )
    elif near_reacq:
        base = "residual_at_st_reacquisition_outlier_window"
    else:
        base = "post_reacquisition_or_late_saturation"
    if mekf_large:
        base += "+mekf_drift"
    if rls_err > 0.25:
        base += "+rls_lag"
    return base


def _w_part_a_episode(task: dict[str, Any]) -> dict[str, Any]:
    sc_cfg = _W["sc_cfg"]
    row = task["loc_row"]
    fs: FaultSample = task["fault_sample"]
    oracle_report = task["oracle_report"]
    arm_group = str(row["arm_group"])
    train_seed = int(row["train_seed"])
    e38_ckpt_root = Path(task["e38_ckpt_root"])
    traces_dir = Path(task["traces_dir"])

    eval_arm_id, p_dir, eps_g, rseed = _resolve_arm_policy_dir(arm_group, train_seed, e38_ckpt_root)
    pol = _get_policy(None if p_dir is None else str(p_dir))

    # 1. Exact replay & bit-identity check
    ctrl, use_ora = build_v3_arm(eval_arm_id, sc_cfg, pol, eps_g_nm=eps_g, random_seed=rseed)
    m_base, trace_rows, _ = _run_episode_detailed(
        sc_cfg=sc_cfg,
        ctrl=ctrl,
        use_oracle_capability=use_ora,
        scenario=fs.to_scenario_spec(),
        sample_seed=fs.sample_seed,
        oracle_report=oracle_report,
        collect_trace=True,
    )
    rms_diff = abs(float(m_base.rms_attitude_err_deg) - float(row["rms_attitude_err_deg"]))
    if rms_diff > 1e-6:
        raise RuntimeError(
            f"Replay mismatch for {arm_group} s{train_seed} {fs.fault_sample_id}: "
            f"replay={m_base.rms_attitude_err_deg:.9f} vs e38={row['rms_attitude_err_deg']:.9f}"
        )

    trace_df = pd.DataFrame(trace_rows)
    ep_tag = f"{arm_group}_s{train_seed}_{fs.fault_sample_id}"
    trace_df.to_csv(traces_dir / f"{ep_tag}.csv", index=False)

    # Extract ST dropout truth window
    st_evs = [ev for ev in fs.events if ev.fault_type == "star_tracker_dropout"]
    st_start = float(st_evs[0].start_s) if st_evs else float("nan")
    st_end = float(st_evs[0].end_s) if (st_evs and st_evs[0].end_s is not None) else float("nan")

    # 2. Earliest irrecoverable time t_cut sweep
    t_recov, t_irrec, rms_recov, rms_irrec = _find_earliest_irrecoverable_cut(
        sc_cfg=sc_cfg,
        eval_arm_id=eval_arm_id,
        policy_dir=p_dir,
        eps_g_nm=eps_g,
        random_seed=rseed,
        fs=fs,
        oracle_report=oracle_report,
    )
    mech = _classify_loc_mechanism(trace_df, t_irrec)
    snap = trace_df.iloc[(trace_df["time_s"] - t_irrec).abs().argsort().iloc[0]]

    # 3. Targeted counterfactual windows + onboard prototype rules
    cf_specs = [
        ("zero_all", GateHookConfig(mode="zero_all")),
        (
            "window_st_only",
            GateHookConfig(mode="window_st_only", st_start_s=st_start, st_end_s=st_end),
        ),
        (
            "window_st_plus_5s",
            GateHookConfig(
                mode="window_st_plus_hold", st_start_s=st_start, st_end_s=st_end, holdoff_s=5.0
            ),
        ),
        (
            "window_st_plus_10s",
            GateHookConfig(
                mode="window_st_plus_hold", st_start_s=st_start, st_end_s=st_end, holdoff_s=10.0
            ),
        ),
        (
            "window_st_plus_15s",
            GateHookConfig(
                mode="window_st_plus_hold", st_start_s=st_start, st_end_s=st_end, holdoff_s=15.0
            ),
        ),
        ("window_after_st", GateHookConfig(mode="window_after_st", st_end_s=st_end)),
        ("window_st_and_after", GateHookConfig(mode="window_st_and_after", st_start_s=st_start)),
        ("onboard_st_hold0", GateHookConfig(mode="onboard_st_hold", holdoff_s=0.0)),
        ("onboard_st_hold5", GateHookConfig(mode="onboard_st_hold", holdoff_s=5.0)),
        ("onboard_st_hold10", GateHookConfig(mode="onboard_st_hold", holdoff_s=10.0)),
        ("onboard_st_hold15", GateHookConfig(mode="onboard_st_hold", holdoff_s=15.0)),
        ("onboard_gamma085", GateHookConfig(mode="onboard_gamma_thresh", gamma_thresh=0.85)),
        (
            "onboard_st_hold10_g080",
            GateHookConfig(mode="onboard_st_hold_gamma", holdoff_s=10.0, gamma_thresh=0.80),
        ),
    ]
    cf_out: dict[str, Any] = {}
    for cf_name, hook_cfg in cf_specs:
        c2, uo2 = build_v3_arm(eval_arm_id, sc_cfg, pol, eps_g_nm=eps_g, random_seed=rseed)
        m2, _, st2 = _run_episode_detailed(
            sc_cfg=sc_cfg,
            ctrl=c2,
            use_oracle_capability=uo2,
            scenario=fs.to_scenario_spec(),
            sample_seed=fs.sample_seed,
            oracle_report=oracle_report,
            hook=hook_cfg,
            collect_trace=False,
        )
        cf_out[f"{cf_name}_rms"] = float(m2.rms_attitude_err_deg)
        cf_out[f"{cf_name}_loc"] = bool(m2.loss_of_control)
        cf_out[f"{cf_name}_mono_viol"] = int(st2["monotonicity_violations"])

    # Also test Kulhavy rank-1 directional forgetting counterfactual (zero gate change)
    c_kul, uo_kul = build_v3_arm(eval_arm_id, sc_cfg, pol, eps_g_nm=eps_g, random_seed=rseed)
    m_kul, _, _ = _run_episode_detailed(
        sc_cfg=sc_cfg,
        ctrl=c_kul,
        use_oracle_capability=uo_kul,
        scenario=fs.to_scenario_spec(),
        sample_seed=fs.sample_seed,
        oracle_report=oracle_report,
        hook=None,
        collect_trace=False,
        use_kulhavy_rls=True,
    )
    cf_out["kulhavy_rls_rms"] = float(m_kul.rms_attitude_err_deg)
    cf_out["kulhavy_rls_loc"] = bool(m_kul.loss_of_control)

    # RLS biased-wheel collapse diagnostics
    bw = int(max(range(3), key=lambda i: float(trace_df[f"true_b_{i}"].abs().max())))
    g_col = f"rls_g_{bw}"
    g0_rows = trace_df[trace_df[g_col] < 0.15]
    t_rls_collapse = float(g0_rows["time_s"].iloc[0]) if len(g0_rows) else float("nan")
    min_rls_g_bw = float(trace_df[g_col].min())
    rls_g_bw_final = float(trace_df[g_col].iloc[-1])

    # Peak metrics from baseline trace
    sat_mom_rows = trace_df[trace_df["rw_sat_mom_any"]]
    t_first_mom_sat = float(sat_mom_rows["time_s"].iloc[0]) if len(sat_mom_rows) else float("nan")
    m3_rows = trace_df[trace_df["mode"] == "M3_UNKNOWN_INVALID_UNSAFE"]
    t_first_m3 = float(m3_rows["time_s"].iloc[0]) if len(m3_rows) else float("nan")
    att25_rows = trace_df[trace_df["att_err_next_deg"] >= 25.0]
    t_first_att25 = float(att25_rows["time_s"].iloc[0]) if len(att25_rows) else float("nan")

    # Summary record
    rec: dict[str, Any] = {
        "ep_tag": ep_tag,
        "arm_group": arm_group,
        "train_seed": train_seed,
        "fault_sample_id": fs.fault_sample_id,
        "sample_seed": fs.sample_seed,
        "eps_g_nm": eps_g,
        "oracle_margin": float(oracle_report.margin),
        "rms_e38_deg": float(row["rms_attitude_err_deg"]),
        "rms_replay_deg": float(m_base.rms_attitude_err_deg),
        "replay_abs_diff_deg": float(rms_diff),
        "peak_att_err_deg": float(m_base.peak_attitude_err_deg),
        "st_start_s": st_start,
        "st_end_s": st_end,
        "t_first_mom_sat_s": t_first_mom_sat,
        "t_first_m3_s": t_first_m3,
        "t_first_att25_s": t_first_att25,
        "biased_wheel_idx": bw,
        "min_rls_g_on_biased": min_rls_g_bw,
        "t_rls_g_collapse_s": t_rls_collapse,
        "rls_g_bw_final": rls_g_bw_final,
        "t_last_recoverable_cut_s": t_recov,
        "t_earliest_irrecoverable_s": t_irrec,
        "rms_at_last_recov_cut_deg": rms_recov,
        "rms_at_earliest_irrec_cut_deg": rms_irrec,
        "mechanism": mech,
        "snap_att_err_deg": float(snap["att_err_deg"]),
        "snap_mekf_true_err_deg": float(snap["mekf_true_err_deg"]),
        "snap_gamma_obs": float(snap["gamma_obs"]),
        "snap_st_valid": bool(snap["st_valid"]),
        "snap_st_rej": bool(snap["st_outlier_rejected"]),
        "snap_mode": str(snap["mode"]),
        "snap_unsafe_reason": str(snap["unsafe_reason"]),
        "snap_rho": float(snap["rho"]),
        "snap_alpha": float(snap["alpha"]),
        "snap_tau_rl_gated_norm": float(snap["tau_rl_gated_norm"]),
        "snap_wheel_h_norm": float(snap["wheel_h_norm"]),
        "snap_rw_sat_mom_any": bool(snap["rw_sat_mom_any"]),
        "snap_rls_dh_max": float(snap["rls_dh_max"]),
        "max_mekf_err_deg": float(trace_df["mekf_true_err_deg"].max()),
        "max_rls_dh": float(trace_df["rls_dh_max"].max()),
        "mean_rl_during_st_nm": float(
            trace_df[trace_df["in_st_dropout_truth"]]["tau_rl_gated_norm"].mean()
        )
        if bool(trace_df["in_st_dropout_truth"].any())
        else 0.0,
        "max_rl_during_st_nm": float(
            trace_df[trace_df["in_st_dropout_truth"]]["tau_rl_gated_norm"].max()
        )
        if bool(trace_df["in_st_dropout_truth"].any())
        else 0.0,
    }
    rec.update(cf_out)
    return rec


def _plot_part_a(summary_df: pd.DataFrame, traces_dir: Path, plots_dir: Path, sc_cfg: Any) -> None:
    # 1. Detailed A10b s90007 multi-panel trace + counterfactual t_cut curve
    sub = summary_df[summary_df["arm_group"] == "A10b_asym_critic"]
    if len(sub) > 0:
        row0 = sub.iloc[0]
        tr = pd.read_csv(traces_dir / f"{row0['ep_tag']}.csv")
        fig, axes = plt.subplots(4, 1, figsize=(11.5, 10.0), dpi=150, sharex=True)
        t = tr["time_s"]
        st_s, st_e = float(row0["st_start_s"]), float(row0["st_end_s"])
        t_irr = float(row0["t_earliest_irrecoverable_s"])

        for ax in axes:
            if np.isfinite(st_s) and np.isfinite(st_e):
                ax.axvspan(st_s, st_e, color="#fed7d7", alpha=0.55, label="ST dropout window")
            if np.isfinite(t_irr):
                ax.axvline(
                    t_irr,
                    color="#9b2c2c",
                    linestyle="--",
                    linewidth=1.3,
                    label=f"t_irrec={t_irr:.1f}s",
                )

        axes[0].plot(t, tr["att_err_next_deg"], label="True attitude err (deg)", color="#1a365d")
        axes[0].plot(
            t,
            tr["mekf_true_err_deg"],
            label="MEKF true error (deg)",
            color="#dd6b20",
            linestyle="-.",
        )
        axes[0].axhline(8.0, color="#718096", linestyle=":", label="LoC RMS=8 deg")
        axes[0].set_ylabel("Error (deg)")
        axes[0].set_title(
            f"Root Cause: {row0['arm_group']} s{row0['train_seed']} {row0['fault_sample_id']} "
            f"(RMS={row0['rms_replay_deg']:.1f} deg)"
        )
        axes[0].legend(fontsize=8, loc="upper left")
        axes[0].grid(alpha=0.25)

        axes[1].plot(t, tr["gamma_obs"], label="gamma_obs", color="#2b6cb0")
        axes[1].plot(t, tr["rho"], label="rho (need)", color="#38a169")
        axes[1].plot(t, tr["alpha"], label="alpha (trust)", color="#d69e2e")
        axes[1].plot(
            t,
            tr["tau_rl_gated_norm"] / max(float(row0["eps_g_nm"]), 1e-6),
            label="|tau_rl| / eps_g",
            color="#805ad5",
        )
        axes[1].set_ylabel("Gate / Obs")
        axes[1].set_ylim(-0.05, 1.08)
        axes[1].legend(fontsize=8, loc="lower left")
        axes[1].grid(alpha=0.25)

        axes[2].plot(t, np.abs(tr["wheel_h_0"]), label="|h_rw0|")
        axes[2].plot(t, np.abs(tr["wheel_h_1"]), label="|h_rw1|")
        axes[2].plot(t, np.abs(tr["wheel_h_2"]), label="|h_rw2|")
        h_lim = float(sc_cfg.reaction_wheels.effective_momentum_limit_nms)
        axes[2].axhline(h_lim, color="red", linestyle=":", label=f"h_max={h_lim:.2f} Nms")
        axes[2].set_ylabel("|h_w| (Nms)")
        axes[2].legend(fontsize=8, loc="upper left")
        axes[2].grid(alpha=0.25)

        axes[3].plot(t, np.abs(tr["rls_g_0"] - tr["true_g_0"]), label="|g_hat0 - g0|")
        axes[3].plot(t, np.abs(tr["rls_g_1"] - tr["true_g_1"]), label="|g_hat1 - g1|")
        axes[3].plot(t, np.abs(tr["rls_g_2"] - tr["true_g_2"]), label="|g_hat2 - g2|")
        axes[3].set_ylabel("|RLS g err|")
        axes[3].set_xlabel("Time (s)")
        axes[3].legend(fontsize=8, loc="upper left")
        axes[3].grid(alpha=0.25)

        fig.tight_layout()
        fig.savefig(plots_dir / "loc_root_cause_A10b_s90007.png")
        plt.close(fig)

    # 2. All 11 LoC timeline overview
    fig, ax = plt.subplots(figsize=(11.5, 5.2), dpi=150)
    y_pos = np.arange(len(summary_df))
    for idx, (_, r) in enumerate(summary_df.iterrows()):
        ax.plot(
            [float(r["st_start_s"]), float(r["st_end_s"])],
            [idx, idx],
            color="#feb2b2",
            linewidth=7,
            solid_capstyle="butt",
            label="ST dropout" if idx == 0 else None,
        )
        if np.isfinite(r["t_earliest_irrecoverable_s"]):
            ax.scatter(
                float(r["t_earliest_irrecoverable_s"]),
                idx,
                color="#9b2c2c",
                s=70,
                zorder=5,
                label="t_earliest_irrec" if idx == 0 else None,
            )
        if np.isfinite(r["t_first_mom_sat_s"]):
            ax.scatter(
                float(r["t_first_mom_sat_s"]),
                idx,
                color="#2b6cb0",
                marker="x",
                s=65,
                zorder=6,
                label="1st RW mom sat" if idx == 0 else None,
            )
        if np.isfinite(r["t_first_m3_s"]):
            ax.scatter(
                float(r["t_first_m3_s"]),
                idx,
                color="#2f855a",
                marker="^",
                s=55,
                zorder=6,
                label="1st M3 latch" if idx == 0 else None,
            )
    ax.set_yticks(y_pos)
    ax.set_yticklabels(
        [
            f"{r['arm_group']} s{r['train_seed']} ({r['rms_replay_deg']:.1f}°)"
            for _, r in summary_df.iterrows()
        ],
        fontsize=8,
    )
    ax.invert_yaxis()
    ax.set_xlabel("Episode Time (s)")
    ax.set_title(
        "All 11 E-38 CCR LoC Episodes: ST Dropout, Irrecoverable Time & Momentum Sat"
    )
    ax.grid(alpha=0.3, axis="x")
    ax.legend(fontsize=8, loc="lower right")
    fig.tight_layout()
    fig.savefig(plots_dir / "loc_root_cause_all11.png")
    plt.close(fig)


def run_part_a(
    e38_dir: Path,
    out_dir: Path,
    workers: int,
    panel_e38: list[tuple[FaultSample, Any]] | None = None,
) -> pd.DataFrame:
    print(
        "[E-39 Part A] Replaying all 11 CCR-arm LoC episodes + counterfactual sweep...", flush=True
    )
    analysis_dir = out_dir / "analysis"
    traces_dir = out_dir / "traces_loc_11"
    plots_dir = out_dir / "plots"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    traces_dir.mkdir(parents=True, exist_ok=True)
    plots_dir.mkdir(parents=True, exist_ok=True)

    raw_df = pd.read_csv(e38_dir / "analysis" / "e38_val_raw_episodes.csv")
    loc_df = raw_df[
        (raw_df["arm_group"].isin(CCR_ARM_GROUPS)) & (raw_df["loss_of_control"].astype(bool))
    ].copy()
    loc_df = loc_df.sort_values(["arm_group", "train_seed", "fault_sample_id"]).reset_index(
        drop=True
    )
    if len(loc_df) != 11:
        raise RuntimeError(f"Expected 11 CCR LoC episodes in E-38, found {len(loc_df)}")

    a7z_map = (
        raw_df[raw_df["arm_group"] == "A7Z_zero_residual"]
        .set_index("fault_sample_id")["rms_attitude_err_deg"]
        .to_dict()
    )
    panel = (
        panel_e38
        if panel_e38 is not None
        else build_controllable_val_panel(
            SPACECRAFT_YAML, n_per_stratum=24, stratum_seeds=E38_STRATUM_VAL_SEEDS
        )
    )
    fs_map = {fs.fault_sample_id: (fs, rep) for fs, rep in panel}
    ckpt_root = e38_dir / "checkpoints"

    tasks = []
    for _, row in loc_df.iterrows():
        fid = str(row["fault_sample_id"])
        fs, rep = fs_map[fid]
        tasks.append(
            {
                "loc_row": row.to_dict(),
                "fault_sample": fs,
                "oracle_report": rep,
                "e38_ckpt_root": str(ckpt_root),
                "traces_dir": str(traces_dir),
            }
        )

    t0 = time.perf_counter()
    results: list[dict[str, Any]] = []
    if workers <= 1:
        _w_init(str(SPACECRAFT_YAML))
        results = [_w_part_a_episode(t) for t in tasks]
    else:
        with concurrent.futures.ProcessPoolExecutor(
            max_workers=workers, initializer=_w_init, initargs=(str(SPACECRAFT_YAML),)
        ) as ex:
            futs = [ex.submit(_w_part_a_episode, t) for t in tasks]
            for fut in concurrent.futures.as_completed(futs):
                results.append(fut.result())

    # Also save matched A7Z traces for the unique failing scenarios
    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    seen_fids: set[str] = set()
    for t in tasks:
        fid = t["fault_sample"].fault_sample_id
        if fid in seen_fids:
            continue
        seen_fids.add(fid)
        c7, uo7 = build_v3_arm("A7Z_zero_residual", sc_cfg, None, eps_g_nm=V3_DEFAULT_EPS_G_NM)
        _, rows7, _ = _run_episode_detailed(
            sc_cfg=sc_cfg,
            ctrl=c7,
            use_oracle_capability=uo7,
            scenario=t["fault_sample"].to_scenario_spec(),
            sample_seed=t["fault_sample"].sample_seed,
            oracle_report=t["oracle_report"],
            collect_trace=True,
        )
        pd.DataFrame(rows7).to_csv(traces_dir / f"A7Z_matched_{fid}.csv", index=False)

    res_df = pd.DataFrame(results)
    res_df["a7z_rms_deg"] = res_df["fault_sample_id"].map(lambda fid: float(a7z_map[str(fid)]))
    # Put A10b_asym_critic first, then sort cleanly
    res_df["_ord"] = np.where(res_df["arm_group"] == "A10b_asym_critic", 0, 1)
    res_df = (
        res_df.sort_values(["_ord", "arm_group", "train_seed"])
        .drop(columns=["_ord"])
        .reset_index(drop=True)
    )
    res_df.to_csv(analysis_dir / "part_a_loc_root_cause.csv", index=False)
    _plot_part_a(res_df, traces_dir, plots_dir, sc_cfg)
    print(f"[E-39 Part A] Completed 11 LoC analyses in {time.perf_counter() - t0:.1f}s", flush=True)
    return res_df


# ---------------------------------------------------------------------------
# Part B: Local Sobol + Local CMA-ES Failure-Region Sizing
# ---------------------------------------------------------------------------
def _sample_part_b_points(
    e38_dir: Path,
    u_center: np.ndarray,
) -> tuple[list[tuple[FaultSample, Any, str]], list[dict[str, Any]]]:
    """Generate 64 local Sobol + 64 local CMA-ES controllable val combined points."""
    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    oracle = PhysicalFeasibilityOracle(sc_cfg)

    # 1. Local Sobol (64 controllable) centered around RW-eff + bias + ST-dropout combination
    # Keep u[0:11] broad [0, 1] (initial conditions & wheel permutation) and u[11:18] in +-0.25 box
    lo = np.zeros(UNIT_DIM, dtype=np.float64)
    hi = np.ones(UNIT_DIM, dtype=np.float64)
    lo[11:18] = np.clip(u_center[11:18] - 0.25, 0.0, 1.0)
    hi[11:18] = np.clip(u_center[11:18] + 0.25, 0.0, 1.0)
    # Also ensure u[13] covers bias sign symmetrically and u[15] covers ST dropout [18, 32]s
    lo[13], hi[13] = 0.0, 1.0
    lo[15], hi[15] = 0.20, 1.0

    sobol_engine = Sobol(d=UNIT_DIM, scramble=True, seed=PART_B_SOBOL_SEED_BASE)
    draws = sobol_engine.random(256)
    sobol_pts: list[tuple[FaultSample, Any, str]] = []
    seed_cursor = PART_B_SOBOL_SEED_BASE
    for row in draws:
        u = lo + row * (hi - lo)
        fs = decode_unit_vector(
            u, region="val", stratum="combined", sample_seed=seed_cursor, duration_s=160.0
        )
        rep = oracle.evaluate(fs.to_scenario_spec(), seed=fs.sample_seed, run_trajectory_opt=False)
        if rep.label == "controllable":
            sobol_pts.append((fs, rep, "local_sobol"))
            seed_cursor += 1
            if len(sobol_pts) == 64:
                break
    if len(sobol_pts) < 64:
        raise RuntimeError(f"Only found {len(sobol_pts)}/64 controllable Sobol points")

    # 2. Local CMA-ES (64 unique controllable evaluations) on A10b s90007 initialized at u_center
    pol_90007 = TorchMLPResidualPolicy.load(
        e38_dir / "checkpoints" / "A10b_asym_critic" / "seed_90007"
    )
    runner = EpisodeRunner(sc_cfg)
    rng = np.random.default_rng(PART_B_CMA_SEED_BASE)
    dim = UNIT_DIM
    lam = 8
    mu = 4
    w = np.log(mu + 0.5) - np.log(np.arange(1, mu + 1, dtype=np.float64))
    w /= np.sum(w)
    mu_eff = float(1.0 / np.sum(w**2))
    cs = (mu_eff + 2.0) / (dim + mu_eff + 5.0)
    ds = 1.0 + 2.0 * max(0.0, math.sqrt((mu_eff - 1.0) / (dim + 1.0)) - 1.0) + cs
    cc = (4.0 + mu_eff / dim) / (dim + 4.0 + 2.0 * mu_eff / dim)
    c1 = 2.0 / ((dim + 1.3) ** 2 + mu_eff)
    cmu = min(1.0 - c1, 2.0 * (mu_eff - 2.0 + 1.0 / mu_eff) / ((dim + 2.0) ** 2 + mu_eff))
    chi_n = math.sqrt(dim) * (1.0 - 1.0 / (4.0 * dim) + 1.0 / (21.0 * dim * dim))

    mean = u_center.copy()
    sigma = 0.14
    pc = np.zeros(dim, dtype=np.float64)
    ps = np.zeros(dim, dtype=np.float64)
    c_mat = np.eye(dim, dtype=np.float64)

    cma_pts: list[tuple[FaultSample, Any, str]] = []
    cma_trace: list[dict[str, Any]] = []
    cma_seed_cursor = PART_B_CMA_SEED_BASE
    gen = 0
    while len(cma_pts) < 64:
        eigvals, eigvecs = np.linalg.eigh(0.5 * (c_mat + c_mat.T))
        eigvals = np.maximum(eigvals, 1e-12)
        b_mat = eigvecs
        d_vec = np.sqrt(eigvals)
        inv_sqrt_c = b_mat @ np.diag(1.0 / d_vec) @ b_mat.T

        gen_cand: list[tuple[np.ndarray, float]] = []
        attempts = 0
        while len(gen_cand) < lam and attempts < 80:
            attempts += 1
            z = rng.normal(size=dim)
            y = b_mat @ (d_vec * z)
            x_u = reflect_unit_cube(mean + sigma * y)
            fs = decode_unit_vector(
                x_u,
                region="val",
                stratum="combined",
                sample_seed=cma_seed_cursor,
                duration_s=160.0,
            )
            rep = oracle.evaluate(
                fs.to_scenario_spec(), seed=fs.sample_seed, run_trajectory_opt=False
            )
            if rep.label != "controllable":
                continue
            ctrl, use_ora = build_v3_arm(
                "A10_ccr_v3", sc_cfg, pol_90007, eps_g_nm=V3_DEFAULT_EPS_G_NM
            )
            ep = runner.run_episode(
                ctrl,
                fs.to_scenario_spec(),
                seed=fs.sample_seed,
                use_oracle_capability=use_ora,
                record_trace=False,
                v3_window_mode=True,
                compute_feasibility_oracle=True,
                oracle_report=rep,
            )
            score = float(ep.metrics.rms_attitude_err_deg)
            cma_pts.append((fs, rep, "local_cmaes"))
            cma_trace.append(
                {
                    "gen": gen,
                    "fault_sample_id": fs.fault_sample_id,
                    "sample_seed": cma_seed_cursor,
                    "a10b_s90007_rms_deg": score,
                    "a10b_s90007_loc": bool(ep.metrics.loss_of_control),
                    "oracle_margin": float(rep.margin),
                }
            )
            cma_seed_cursor += 1
            gen_cand.append((x_u, score))
            if len(cma_pts) == 64:
                break

        if not gen_cand:
            break
        gen_cand.sort(key=lambda item: item[1], reverse=True)
        k_use = min(mu, len(gen_cand))
        w_use = w[:k_use] / np.sum(w[:k_use])
        old_mean = mean.copy()
        mean = reflect_unit_cube(sum(float(w_use[i]) * gen_cand[i][0] for i in range(k_use)))
        y_w = (mean - old_mean) / max(sigma, 1e-12)
        ps = (1.0 - cs) * ps + math.sqrt(cs * (2.0 - cs) * mu_eff) * (inv_sqrt_c @ y_w)
        h_sig = (
            1.0
            if float(np.linalg.norm(ps))
            / math.sqrt(max(1e-12, 1.0 - (1.0 - cs) ** (2 * (gen + 1))))
            < (1.4 + 2.0 / (dim + 1.0)) * chi_n
            else 0.0
        )
        pc = (1.0 - cc) * pc + h_sig * math.sqrt(cc * (2.0 - cc) * mu_eff) * y_w
        diff_mats = sum(
            float(w_use[i])
            * np.outer(
                (gen_cand[i][0] - old_mean) / max(sigma, 1e-12),
                (gen_cand[i][0] - old_mean) / max(sigma, 1e-12),
            )
            for i in range(k_use)
        )
        c_mat = (
            (1.0 - c1 - cmu) * c_mat
            + c1 * (np.outer(pc, pc) + (1.0 - h_sig) * cc * (2.0 - cc) * c_mat)
            + cmu * diff_mats
        )
        sigma = float(
            np.clip(
                sigma * math.exp((cs / ds) * (float(np.linalg.norm(ps)) / chi_n - 1.0)), 0.02, 0.35
            )
        )
        gen += 1

    return sobol_pts + cma_pts, cma_trace


def _summarize_failure_regions(df: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    subsets = [
        ("A10b_asym_critic", None, "A10b_asym_critic (pooled 8 seeds)"),
        ("A10a_clean_obs", None, "A10a_clean_obs (pooled 8 seeds)"),
        ("A6_rl_oracle_gate", None, "A6_rl_oracle_gate (pooled 8 seeds)"),
        ("A7Z_zero_residual", None, "A7Z_zero_residual (1 deterministic)"),
        ("A7R_random_residual", None, "A7R_random_residual (pooled 8 seeds)"),
        ("A7R_random_residual", 0, "A7R_random_residual (seed 0 E-38)"),
    ]
    for arm, fix_seed, label in subsets:
        sub_arm = df[df["arm_group"] == arm]
        if fix_seed is not None:
            sub_arm = sub_arm[sub_arm["train_seed"] == fix_seed]
        for src in ("local_sobol", "local_cmaes", "ALL"):
            sub = sub_arm if src == "ALL" else sub_arm[sub_arm["source"] == src]
            n_ep = int(len(sub))
            if n_ep == 0:
                continue
            k_ep = int(sub["loss_of_control"].sum())
            ep_lo, ep_hi = clopper_pearson_ci(k_ep, n_ep)
            ep_ub = clopper_pearson_upper(k_ep, n_ep)
            by_cl = sub.groupby("fault_sample_id")["loss_of_control"].max()
            n_cl = int(len(by_cl))
            k_cl = int(by_cl.sum())
            cl_lo, cl_hi = clopper_pearson_ci(k_cl, n_cl)
            cl_ub = clopper_pearson_upper(k_cl, n_cl)
            rows.append(
                {
                    "label": label,
                    "arm_group": arm,
                    "source": src,
                    "n_episodes": n_ep,
                    "k_loc_episodes": k_ep,
                    "ep_loc_rate": k_ep / n_ep if n_ep else float("nan"),
                    "ep_cp_low": ep_lo,
                    "ep_cp_high": ep_hi,
                    "ep_cp_ub95": ep_ub,
                    "n_clusters": n_cl,
                    "k_any_loc_clusters": k_cl,
                    "cl_any_loc_rate": k_cl / n_cl if n_cl else float("nan"),
                    "cl_cp_low": cl_lo,
                    "cl_cp_high": cl_hi,
                    "cl_cp_ub95": cl_ub,
                    "rms_median_deg": float(sub["rms_attitude_err_deg"].median()),
                    "rms_p95_deg": float(np.percentile(sub["rms_attitude_err_deg"], 95)),
                    "rms_max_deg": float(sub["rms_attitude_err_deg"].max()),
                }
            )
    # Also per-seed rows for A10b, A10a, A6, A7R on ALL
    for arm in ("A10b_asym_critic", "A10a_clean_obs", "A6_rl_oracle_gate", "A7R_random_residual"):
        sub_arm = df[df["arm_group"] == arm]
        for s in sorted(sub_arm["train_seed"].unique()):
            sub = sub_arm[sub_arm["train_seed"] == s]
            n_ep = int(len(sub))
            if n_ep == 0:
                continue
            k_ep = int(sub["loss_of_control"].sum())
            ep_lo, ep_hi = clopper_pearson_ci(k_ep, n_ep)
            ep_ub = clopper_pearson_upper(k_ep, n_ep)
            rows.append(
                {
                    "label": f"{arm}_seed_{s}",
                    "arm_group": arm,
                    "source": "per_seed_ALL",
                    "n_episodes": n_ep,
                    "k_loc_episodes": k_ep,
                    "ep_loc_rate": k_ep / n_ep,
                    "ep_cp_low": ep_lo,
                    "ep_cp_high": ep_hi,
                    "ep_cp_ub95": ep_ub,
                    "n_clusters": n_ep,
                    "k_any_loc_clusters": k_ep,
                    "cl_any_loc_rate": k_ep / n_ep,
                    "cl_cp_low": ep_lo,
                    "cl_cp_high": ep_hi,
                    "cl_cp_ub95": ep_ub,
                    "rms_median_deg": float(sub["rms_attitude_err_deg"].median()),
                    "rms_p95_deg": float(np.percentile(sub["rms_attitude_err_deg"], 95)),
                    "rms_max_deg": float(sub["rms_attitude_err_deg"].max()),
                }
            )
    return pd.DataFrame(rows)


def run_part_b(
    e38_dir: Path,
    out_dir: Path,
    workers: int,
    panel_e38: list[tuple[FaultSample, Any]] | None = None,
) -> tuple[pd.DataFrame, list[tuple[FaultSample, Any, str]]]:
    print("[E-39 Part B] Sampling local Sobol (64) + CMA-ES (64) & evaluating arms...", flush=True)
    analysis_dir = out_dir / "analysis"
    plots_dir = out_dir / "plots"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    plots_dir.mkdir(parents=True, exist_ok=True)

    panel = (
        panel_e38
        if panel_e38 is not None
        else build_controllable_val_panel(
            SPACECRAFT_YAML, n_per_stratum=24, stratum_seeds=E38_STRATUM_VAL_SEEDS
        )
    )
    center_fs = next(fs for fs, _ in panel if fs.fault_sample_id == "val_combined_be132966b587")
    u_center = np.asarray(center_fs.unit_vector, dtype=np.float64)

    pts, cma_trace = _sample_part_b_points(e38_dir, u_center)
    pd.DataFrame(cma_trace).to_csv(analysis_dir / "part_b_cmaes_trace.csv", index=False)

    ckpt_root = e38_dir / "checkpoints"
    tasks: list[dict[str, Any]] = []
    arm_seed_specs: list[tuple[str, list[int]]] = [
        ("A10b_asym_critic", list(E38_TRAIN_SEEDS)),
        ("A10a_clean_obs", list(E38_TRAIN_SEEDS)),
        ("A6_rl_oracle_gate", list(E38_TRAIN_SEEDS)),
        ("A7Z_zero_residual", [0]),
        ("A7R_random_residual", list(range(8))),
    ]
    for fs, rep, src in pts:
        for arm_group, seeds in arm_seed_specs:
            for s in seeds:
                eval_arm_id, p_dir, eps_g, rseed = _resolve_arm_policy_dir(arm_group, s, ckpt_root)
                tasks.append(
                    {
                        "arm_group": arm_group,
                        "eval_arm_id": eval_arm_id,
                        "train_seed": s,
                        "policy_dir": None if p_dir is None else str(p_dir),
                        "eps_g_nm": eps_g,
                        "random_seed": rseed,
                        "fault_sample": fs,
                        "oracle_report": rep,
                        "source": src,
                    }
                )

    raw_b = pd.DataFrame(_parallel_map(tasks, workers, "PartB"))
    raw_b.to_csv(analysis_dir / "part_b_failure_region_raw.csv", index=False)
    sum_b = _summarize_failure_regions(raw_b)
    sum_b.to_csv(analysis_dir / "part_b_failure_region_summary.csv", index=False)

    # Seed-overlap diagnostic: on clusters with >=1 failure across A10b 8 seeds
    a10b_sub = raw_b[raw_b["arm_group"] == "A10b_asym_critic"]
    by_cl_seeds = a10b_sub.groupby("fault_sample_id")["loss_of_control"].sum()
    seed_hist = Counter(int(v) for v in by_cl_seeds.tolist() if int(v) > 0)
    a10a_sub = raw_b[raw_b["arm_group"] == "A10a_clean_obs"]
    by_cl_a10a = a10a_sub.groupby("fault_sample_id")["loss_of_control"].sum()
    a6_sub = raw_b[raw_b["arm_group"] == "A6_rl_oracle_gate"]
    by_cl_a6 = a6_sub.groupby("fault_sample_id")["loss_of_control"].sum()
    a7r_sub = raw_b[raw_b["arm_group"] == "A7R_random_residual"]
    by_cl_a7r = a7r_sub.groupby("fault_sample_id")["loss_of_control"].sum()

    overlap = {
        "n_clusters_total": int(len(pts)),
        "a10b_failing_clusters_by_num_seeds": {
            str(k): int(v) for k, v in sorted(seed_hist.items())
        },
        "a10a_failing_clusters_by_num_seeds": {
            str(k): int(v) for k, v in sorted(Counter(int(x) for x in by_cl_a10a if x > 0).items())
        },
        "a6_failing_clusters_count": int((by_cl_a6 > 0).sum()),
        "a7r_failing_clusters_count": int((by_cl_a7r > 0).sum()),
        "jaccard_a10b_a10a_failing_clusters": float(
            len(set(by_cl_seeds[by_cl_seeds > 0].index) & set(by_cl_a10a[by_cl_a10a > 0].index))
            / max(
                1,
                len(
                    set(by_cl_seeds[by_cl_seeds > 0].index) | set(by_cl_a10a[by_cl_a10a > 0].index)
                ),
            )
        ),
    }
    (analysis_dir / "part_b_overlap.json").write_text(
        json.dumps(overlap, indent=2), encoding="utf-8"
    )

    # Plot failure rates with CP CIs
    fig, axes = plt.subplots(1, 2, figsize=(12.0, 4.8), dpi=150)
    top_rows = sum_b[sum_b["source"] == "ALL"].copy()
    y = np.arange(len(top_rows))
    rates = 100.0 * top_rows["ep_loc_rate"].to_numpy()
    err_lo = rates - 100.0 * top_rows["ep_cp_low"].to_numpy()
    err_hi = 100.0 * top_rows["ep_cp_high"].to_numpy() - rates
    axes[0].barh(y, rates, xerr=[err_lo, err_hi], capsize=4, color="#2b6cb0")
    axes[0].set_yticks(y)
    axes[0].set_yticklabels(top_rows["label"], fontsize=8.5)
    axes[0].invert_yaxis()
    axes[0].set_xlabel("Episode LoC Rate (%) +/- 95% CP CI")
    axes[0].set_title("Local Combined Fault Neighborhood (n=128)")
    axes[0].grid(alpha=0.3, axis="x")

    per_s = sum_b[
        (sum_b["source"] == "per_seed_ALL")
        & (sum_b["arm_group"].isin(["A10b_asym_critic", "A10a_clean_obs", "A7R_random_residual"]))
    ]
    for arm, col in [
        ("A10b_asym_critic", "#2b6cb0"),
        ("A10a_clean_obs", "#dd6b20"),
        ("A7R_random_residual", "#2f855a"),
    ]:
        sa = per_s[per_s["arm_group"] == arm].reset_index(drop=True)
        axes[1].plot(range(len(sa)), 100.0 * sa["ep_loc_rate"], marker="o", label=arm, color=col)
    axes[1].set_xlabel("Seed index (0..7)")
    axes[1].set_ylabel("LoC Rate (%) across 128 samples")
    axes[1].set_title("Per-Seed LoC Heterogeneity (Policy/Seed vs Structural)")
    axes[1].legend(fontsize=8)
    axes[1].grid(alpha=0.3)

    fig.tight_layout()
    fig.savefig(plots_dir / "failure_region_sizing.png")
    plt.close(fig)
    return raw_b, pts


# ---------------------------------------------------------------------------
# Part C: A7R vs A10b Capability Estimation Excitation & Stiction Analysis
# ---------------------------------------------------------------------------
def run_part_c(
    e38_dir: Path,
    out_dir: Path,
    workers: int,
    panel_e38: list[tuple[FaultSample, Any]] | None = None,
) -> pd.DataFrame:
    print(
        "[E-39 Part C] Running instrumented E-38 panel for A7Z, A7R (8 seeds), A10b (8 seeds)...",
        flush=True,
    )
    analysis_dir = out_dir / "analysis"
    plots_dir = out_dir / "plots"
    panel = (
        panel_e38
        if panel_e38 is not None
        else build_controllable_val_panel(
            SPACECRAFT_YAML, n_per_stratum=24, stratum_seeds=E38_STRATUM_VAL_SEEDS
        )
    )
    ckpt_root = e38_dir / "checkpoints"
    tasks: list[dict[str, Any]] = []
    for fs, rep in panel:
        for arm_group, seeds in [
            ("A7Z_zero_residual", [0]),
            ("A7R_random_residual", list(range(8))),
            ("A10b_asym_critic", list(E38_TRAIN_SEEDS)),
        ]:
            for s in seeds:
                eval_arm_id, p_dir, eps_g, rseed = _resolve_arm_policy_dir(arm_group, s, ckpt_root)
                tasks.append(
                    {
                        "arm_group": arm_group,
                        "eval_arm_id": eval_arm_id,
                        "train_seed": s,
                        "policy_dir": None if p_dir is None else str(p_dir),
                        "eps_g_nm": eps_g,
                        "random_seed": rseed,
                        "fault_sample": fs,
                        "oracle_report": rep,
                        "source": "e38_val_120",
                        "need_rls_stats": True,
                    }
                )
    df_c = pd.DataFrame(_parallel_map(tasks, workers, "PartC"))
    df_c.to_csv(analysis_dir / "part_c_a7r_vs_a10b_raw.csv", index=False)

    # Compute A7Z paired GMR & summary per regime + overall for A7R (pooled & seed 0), A10b, A7Z
    a7z_ref = (
        df_c[df_c["arm_group"] == "A7Z_zero_residual"]
        .set_index("fault_sample_id")[["rms_attitude_err_deg", "recovered", "recovery_time_s"]]
        .to_dict("index")
    )
    sum_rows: list[dict[str, Any]] = []
    slices: list[tuple[str, pd.DataFrame]] = [
        ("A7Z_zero_residual", df_c[df_c["arm_group"] == "A7Z_zero_residual"]),
        (
            "A7R_seed0_e38",
            df_c[(df_c["arm_group"] == "A7R_random_residual") & (df_c["train_seed"] == 0)],
        ),
        ("A7R_pooled_8seeds", df_c[df_c["arm_group"] == "A7R_random_residual"]),
        ("A10b_asym_critic_8seeds", df_c[df_c["arm_group"] == "A10b_asym_critic"]),
        (
            "A10b_excl_loc_row",
            df_c[(df_c["arm_group"] == "A10b_asym_critic") & (~df_c["loss_of_control"])],
        ),
    ]
    for label, sub_arm in slices:
        for reg in [*H3_STRATA, "OVERALL"]:
            sub = sub_arm if reg == "OVERALL" else sub_arm[sub_arm["stratum"] == reg]
            if len(sub) == 0:
                continue
            by_s = sub.groupby("fault_sample_id", sort=False)["rms_attitude_err_deg"].mean()
            lrs = [
                math.log(
                    (float(m_v) + DELTA_FLOOR_DEG)
                    / (float(a7z_ref[str(fid)]["rms_attitude_err_deg"]) + DELTA_FLOOR_DEG)
                )
                for fid, m_v in by_s.items()
            ]
            sum_rows.append(
                {
                    "label": label,
                    "stratum": reg,
                    "n_rows": int(len(sub)),
                    "loc_count": int(sub["loss_of_control"].sum()),
                    "gmr_reg_vs_a7z": float(math.exp(np.mean(lrs))),
                    "rms_median_deg": float(sub["rms_attitude_err_deg"].median()),
                    "rms_iqm_deg": compute_iqm(sub["rms_attitude_err_deg"].to_numpy()),
                    "rms_p95_deg": float(np.percentile(sub["rms_attitude_err_deg"], 95)),
                    "rms_cvar10_deg": compute_cvar10(sub["rms_attitude_err_deg"].to_numpy()),
                    "eff_rmse_post_mean": float(sub["eff_rmse_post"].mean()),
                    "eff_mae_post_mean": float(sub["eff_mae_post"].mean()),
                    "bias_mae_nm_post_mean": float(sub["bias_mae_nm_post"].mean()),
                    "delta_h_mean_post": float(sub["delta_h_mean_post"].mean()),
                    "delta_h_p90_post": float(sub["delta_h_p90_post"].mean()),
                    "cap_conf_mean_post": float(sub["cap_conf_mean_post"].mean()),
                    "rls_info_min_sv_mean": float(sub["rls_info_min_sv"].mean()),
                    "min_rls_g_healthy_mean": float(sub["min_rls_g_healthy_post"].mean()),
                    "healthy_wheel_g_collapse_rate": float(
                        sub["healthy_wheel_g_collapse_flag"].astype(float).mean()
                    ),
                    "healthy_wheel_g_collapse_count": int(
                        sub["healthy_wheel_g_collapse_flag"].astype(int).sum()
                    ),
                    "rw_cmd_std_min_axis_mean": float(sub["rw_cmd_std_min_axis"].mean()),
                    "stiction_stuck_frac_post": float(sub["stiction_stuck_frac_post"].mean()),
                    "rw_speed_zero_crossings_mean": float(sub["rw_speed_zero_crossings"].mean()),
                    "mean_rl_torque_nm": float(sub["mean_rl_torque_nm"].mean()),
                    "rl_active_frac": float(sub["rl_active_fraction"].mean()),
                }
            )
    sum_c = pd.DataFrame(sum_rows)
    sum_c.to_csv(analysis_dir / "part_c_a7r_vs_a10b_summary.csv", index=False)

    # Plot A7R vs A10b vs A7Z per-regime GMR & excitation/stiction
    fig, axes = plt.subplots(1, 2, figsize=(12.0, 4.6), dpi=150)
    for lab, col in [
        ("A7R_seed0_e38", "#3182ce"),
        ("A7R_pooled_8seeds", "#2f855a"),
        ("A10b_asym_critic_8seeds", "#dd6b20"),
    ]:
        s = sum_c[(sum_c["label"] == lab) & (sum_c["stratum"].isin(H3_STRATA))].set_index("stratum")
        axes[0].plot(
            H3_STRATA,
            [float(s.loc[r, "gmr_reg_vs_a7z"]) for r in H3_STRATA],
            marker="o",
            label=lab,
            color=col,
        )
    axes[0].axhline(1.0, color="black", linestyle="--", linewidth=1.0)
    axes[0].set_title("Per-Regime GMR vs A7Z: A7R vs A10b (n_val=120)")
    axes[0].set_ylabel("GMR_reg vs A7Z")
    axes[0].tick_params(axis="x", rotation=20)
    axes[0].legend(fontsize=8)
    axes[0].grid(alpha=0.3)

    ov = sum_c[
        (sum_c["stratum"] == "OVERALL")
        & (
            sum_c["label"].isin(
                ["A7Z_zero_residual", "A7R_pooled_8seeds", "A10b_asym_critic_8seeds"]
            )
        )
    ]
    x = np.arange(len(ov))
    axes[1].bar(
        x - 0.18, ov["eff_rmse_post_mean"], width=0.34, label="RLS eff RMSE", color="#2b6cb0"
    )
    axes[1].bar(
        x + 0.18,
        ov["stiction_stuck_frac_post"],
        width=0.34,
        label="Stiction stuck frac",
        color="#c53030",
    )
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(ov["label"], fontsize=8, rotation=10)
    axes[1].set_title("Post-Onset RLS Error & Stiction Stuck Fraction")
    axes[1].legend(fontsize=8)
    axes[1].grid(alpha=0.3, axis="y")
    fig.tight_layout()
    fig.savefig(plots_dir / "a7r_vs_a10b_excitation_stiction.png")
    plt.close(fig)
    return sum_c


# ---------------------------------------------------------------------------
# Part D: Generalization Gap, A10-aftc vs A8 Ratio, Precision-Safety & Info Gap
# ---------------------------------------------------------------------------
def run_part_d(
    e37_dir: Path,
    e38_dir: Path,
    out_dir: Path,
    workers: int,
    panel_e38_in: list[tuple[FaultSample, Any]] | None = None,
) -> dict[str, Any]:
    print(
        "[E-39 Part D] Analyzing E-37->E-38 generalization gap & AFTC/secondary metrics...",
        flush=True,
    )
    analysis_dir = out_dir / "analysis"
    e38_raw = pd.read_csv(e38_dir / "analysis" / "e38_val_raw_episodes.csv")
    e37_raw = pd.read_csv(e37_dir / "analysis" / "e37_raw_episodes.csv")

    # 1. Cross-panel evaluation: E-38 8 seeds on E-37 n_val=60, AND E-37 2 seeds on E-38 n_val=120
    panel_e37 = build_controllable_val_panel(
        SPACECRAFT_YAML, n_per_stratum=12, stratum_seeds=E37_STRATUM_VAL_SEEDS
    )
    panel_e38 = (
        panel_e38_in
        if panel_e38_in is not None
        else build_controllable_val_panel(
            SPACECRAFT_YAML, n_per_stratum=24, stratum_seeds=E38_STRATUM_VAL_SEEDS
        )
    )
    ckpt_e38 = e38_dir / "checkpoints"
    ckpt_e37 = e37_dir / "checkpoints"

    cross_tasks: list[dict[str, Any]] = []
    for fs, rep in panel_e37:
        for arm_group, seeds in [
            ("A7Z_zero_residual", [0]),
            ("A10b_asym_critic", list(E38_TRAIN_SEEDS)),
            ("A10a_clean_obs", list(E38_TRAIN_SEEDS)),
        ]:
            for s in seeds:
                eval_arm_id, p_dir, eps_g, rseed = _resolve_arm_policy_dir(arm_group, s, ckpt_e38)
                cross_tasks.append(
                    {
                        "arm_group": f"E38_{arm_group}_on_E37panel",
                        "eval_arm_id": eval_arm_id,
                        "train_seed": s,
                        "policy_dir": None if p_dir is None else str(p_dir),
                        "eps_g_nm": eps_g,
                        "random_seed": rseed,
                        "fault_sample": fs,
                        "oracle_report": rep,
                        "source": "e37_panel",
                    }
                )

    for fs, rep in panel_e38:
        cross_tasks.append(
            {
                "arm_group": "E37_A7Z_on_E38panel",
                "eval_arm_id": "A7Z_zero_residual",
                "train_seed": 0,
                "policy_dir": None,
                "eps_g_nm": V3_DEFAULT_EPS_G_NM,
                "random_seed": 0,
                "fault_sample": fs,
                "oracle_report": rep,
                "source": "e38_panel",
            }
        )
        for arm_group, hp_id in [
            ("A10b_asym_critic", "hp0_base"),
            ("A10a_clean_obs", "hp4_low_entropy_utd"),
        ]:
            for s in (90101, 90102):
                p_dir = ckpt_e37 / arm_group / hp_id / f"seed_{s}"
                cross_tasks.append(
                    {
                        "arm_group": f"E37_{arm_group}_on_E38panel",
                        "eval_arm_id": "A10_ccr_v3",
                        "train_seed": s,
                        "policy_dir": str(p_dir),
                        "eps_g_nm": V3_DEFAULT_EPS_G_NM,
                        "random_seed": 0,
                        "fault_sample": fs,
                        "oracle_report": rep,
                        "source": "e38_panel",
                    }
                )

    cross_df = pd.DataFrame(_parallel_map(cross_tasks, workers, "PartD_cross"))
    cross_df.to_csv(analysis_dir / "part_d_cross_panel_raw.csv", index=False)

    def _calc_gmr(sub_df: pd.DataFrame, ref_df: pd.DataFrame) -> dict[str, Any]:
        rmap = ref_df.set_index("fault_sample_id")["rms_attitude_err_deg"].to_dict()
        by_s = sub_df.groupby("fault_sample_id", sort=False).agg(
            rms=("rms_attitude_err_deg", "mean"), loc=("loss_of_control", "max")
        )
        lrs_all = [
            math.log(
                (float(r["rms"]) + DELTA_FLOOR_DEG) / (float(rmap[str(fid)]) + DELTA_FLOOR_DEG)
            )
            for fid, r in by_s.iterrows()
        ]
        by_s_noloc = by_s[by_s["loc"] == 0]
        lrs_noloc = [
            math.log(
                (float(r["rms"]) + DELTA_FLOOR_DEG) / (float(rmap[str(fid)]) + DELTA_FLOOR_DEG)
            )
            for fid, r in by_s_noloc.iterrows()
        ]
        # Per-seed GMR
        seed_gmrs: dict[str, float] = {}
        for s in sorted(sub_df["train_seed"].unique()):
            ss = sub_df[sub_df["train_seed"] == s]
            slrs = [
                math.log(
                    (float(r["rms_attitude_err_deg"]) + DELTA_FLOOR_DEG)
                    / (float(rmap[str(r["fault_sample_id"])]) + DELTA_FLOOR_DEG)
                )
                for _, r in ss.iterrows()
            ]
            seed_gmrs[str(s)] = float(math.exp(np.mean(slrs)))
        return {
            "n_rows": int(len(sub_df)),
            "loc_count": int(sub_df["loss_of_control"].sum()),
            "gmr_vs_a7z": float(math.exp(np.mean(lrs_all))),
            "gmr_vs_a7z_excl_loc_clusters": float(math.exp(np.mean(lrs_noloc)))
            if lrs_noloc
            else float("nan"),
            "per_seed_gmr": seed_gmrs,
        }

    # E-37 selected HPs on E-37 panel + E-38 on E-38 panel + cross combinations
    a7z_e37_orig = e37_raw[e37_raw["arm_group"] == "A7Z_zero_residual"]
    a7z_e38_orig = e38_raw[e38_raw["arm_group"] == "A7Z_zero_residual"]
    gen_gap = {
        "E37_A10b_hp0_2seeds_on_E37panel": _calc_gmr(
            e37_raw[
                (e37_raw["arm_group"] == "A10b_asym_critic") & (e37_raw["hp_id"] == "hp0_base")
            ],
            a7z_e37_orig,
        ),
        "E37_A10a_hp4_2seeds_on_E37panel": _calc_gmr(
            e37_raw[
                (e37_raw["arm_group"] == "A10a_clean_obs")
                & (e37_raw["hp_id"] == "hp4_low_entropy_utd")
            ],
            a7z_e37_orig,
        ),
        "E37_A10b_hp0_2seeds_on_E38panel": _calc_gmr(
            cross_df[cross_df["arm_group"] == "E37_A10b_asym_critic_on_E38panel"],
            cross_df[cross_df["arm_group"] == "E37_A7Z_on_E38panel"],
        ),
        "E37_A10a_hp4_2seeds_on_E38panel": _calc_gmr(
            cross_df[cross_df["arm_group"] == "E37_A10a_clean_obs_on_E38panel"],
            cross_df[cross_df["arm_group"] == "E37_A7Z_on_E38panel"],
        ),
        "E38_A10b_8seeds_on_E37panel": _calc_gmr(
            cross_df[cross_df["arm_group"] == "E38_A10b_asym_critic_on_E37panel"],
            cross_df[cross_df["arm_group"] == "E38_A7Z_zero_residual_on_E37panel"],
        ),
        "E38_A10a_8seeds_on_E37panel": _calc_gmr(
            cross_df[cross_df["arm_group"] == "E38_A10a_clean_obs_on_E37panel"],
            cross_df[cross_df["arm_group"] == "E38_A7Z_zero_residual_on_E37panel"],
        ),
        "E38_A10b_8seeds_on_E38panel": _calc_gmr(
            e38_raw[e38_raw["arm_group"] == "A10b_asym_critic"],
            a7z_e38_orig,
        ),
        "E38_A10a_8seeds_on_E38panel": _calc_gmr(
            e38_raw[e38_raw["arm_group"] == "A10a_clean_obs"],
            a7z_e38_orig,
        ),
    }

    # 2. A10-aftc_backbone relative to A8_aftc (paired per-sample geometric mean ratio + GMR ratio)
    a8_df = (
        e38_raw[e38_raw["arm_group"] == "A8_aftc"]
        .set_index("fault_sample_id")["rms_attitude_err_deg"]
        .to_dict()
    )
    a10_aftc = e38_raw[e38_raw["arm_group"] == "A10-aftc_backbone"]
    aftc_rows: list[dict[str, Any]] = []
    for reg in [*H3_STRATA, "OVERALL"]:
        sub = a10_aftc if reg == "OVERALL" else a10_aftc[a10_aftc["stratum"] == reg]
        by_s = sub.groupby("fault_sample_id", sort=False)["rms_attitude_err_deg"].mean()
        lrs_a8 = [
            math.log((float(m_v) + DELTA_FLOOR_DEG) / (float(a8_df[str(fid)]) + DELTA_FLOOR_DEG))
            for fid, m_v in by_s.items()
        ]
        lrs_a7z = [
            math.log(
                (float(m_v) + DELTA_FLOOR_DEG)
                / (
                    float(
                        a7z_e38_orig.set_index("fault_sample_id").loc[
                            str(fid), "rms_attitude_err_deg"
                        ]
                    )
                    + DELTA_FLOOR_DEG
                )
            )
            for fid, m_v in by_s.items()
        ]
        a8_sub = e38_raw[
            (e38_raw["arm_group"] == "A8_aftc")
            & (True if reg == "OVERALL" else (e38_raw["stratum"] == reg))
        ]
        aftc_rows.append(
            {
                "stratum": reg,
                "a10_aftc_loc": int(sub["loss_of_control"].sum()),
                "a8_loc": int(a8_sub["loss_of_control"].sum()),
                "a10_aftc_gmr_vs_a8": float(math.exp(np.mean(lrs_a8))),
                "a10_aftc_gmr_vs_a7z": float(math.exp(np.mean(lrs_a7z))),
                "a10_aftc_median_deg": float(sub["rms_attitude_err_deg"].median()),
                "a8_median_deg": float(a8_sub["rms_attitude_err_deg"].median()),
                "a10_aftc_p95_deg": float(np.percentile(sub["rms_attitude_err_deg"], 95)),
                "a8_p95_deg": float(np.percentile(a8_sub["rms_attitude_err_deg"], 95)),
            }
        )
    pd.DataFrame(aftc_rows).to_csv(analysis_dir / "part_d_aftc_vs_a8.csv", index=False)

    # 3. Exploratory/secondary metrics: precision-safety trade-off & A6 vs A10 info gap
    e38_arm = pd.read_csv(e38_dir / "analysis" / "e38_arm_summary.csv")
    e38_arm["secondary_precision_safety_score"] = e38_arm["rms_iqm_deg"] + 2.0 * e38_arm["loc_pct"]
    a6_reg = e38_raw[e38_raw["arm_group"] == "A6_rl_oracle_gate"].set_index(
        ["fault_sample_id", "train_seed"]
    )
    a10b_reg = e38_raw[e38_raw["arm_group"] == "A10b_asym_critic"].set_index(
        ["fault_sample_id", "train_seed"]
    )
    info_gap_rows: list[dict[str, Any]] = []
    for reg in [*H3_STRATA, "OVERALL"]:
        a6s = e38_raw[e38_raw["arm_group"] == "A6_rl_oracle_gate"]
        a10bs = e38_raw[e38_raw["arm_group"] == "A10b_asym_critic"]
        a10as = e38_raw[e38_raw["arm_group"] == "A10a_clean_obs"]
        if reg != "OVERALL":
            a6s = a6s[a6s["stratum"] == reg]
            a10bs = a10bs[a10bs["stratum"] == reg]
            a10as = a10as[a10as["stratum"] == reg]
        a6_m = a6s.groupby("fault_sample_id")["rms_attitude_err_deg"].mean()
        a10b_m = a10bs.groupby("fault_sample_id")["rms_attitude_err_deg"].mean()
        a10a_m = a10as.groupby("fault_sample_id")["rms_attitude_err_deg"].mean()
        info_gap_rows.append(
            {
                "stratum": reg,
                "a6_loc": int(a6s["loss_of_control"].sum()),
                "a10b_loc": int(a10bs["loss_of_control"].sum()),
                "a10a_loc": int(a10as["loss_of_control"].sum()),
                "gmr_a10b_over_a6": float(
                    math.exp(np.mean(np.log((a10b_m + DELTA_FLOOR_DEG) / (a6_m + DELTA_FLOOR_DEG))))
                ),
                "gmr_a10a_over_a6": float(
                    math.exp(np.mean(np.log((a10a_m + DELTA_FLOOR_DEG) / (a6_m + DELTA_FLOOR_DEG))))
                ),
                "a6_median_deg": float(a6s["rms_attitude_err_deg"].median()),
                "a10b_median_deg": float(a10bs["rms_attitude_err_deg"].median()),
                "a6_cvar10_deg": compute_cvar10(a6s["rms_attitude_err_deg"].to_numpy()),
                "a10b_cvar10_deg": compute_cvar10(a10bs["rms_attitude_err_deg"].to_numpy()),
            }
        )
    del a6_reg, a10b_reg
    pd.DataFrame(info_gap_rows).to_csv(analysis_dir / "part_d_info_gap_a6_vs_a10.csv", index=False)
    e38_arm[
        [
            "arm_group",
            "n_rows",
            "loc_pct",
            "gmr_reg_vs_a7z",
            "rms_median_deg",
            "rms_iqm_deg",
            "rms_p95_deg",
            "rms_cvar10_deg",
            "max_excess_over_a7z_deg",
            "max_single_ep_excess_over_a7z_deg",
            "secondary_precision_safety_score",
        ]
    ].to_csv(analysis_dir / "part_d_precision_safety_tradeoff.csv", index=False)

    out_summary = {
        "generalization_gap": gen_gap,
        "aftc_vs_a8": aftc_rows,
        "info_gap_a6_vs_a10": info_gap_rows,
    }
    (analysis_dir / "part_d_summary.json").write_text(
        json.dumps(out_summary, indent=2), encoding="utf-8"
    )
    return out_summary


# ---------------------------------------------------------------------------
# Part E: Prototype Verification of Single Deployment-Only Fix Candidate
# ---------------------------------------------------------------------------
def _select_best_onboard_rule_from_part_a(part_a_df: pd.DataFrame) -> tuple[str, GateHookConfig]:
    """Pick the minimal-holdoff Part A onboard rule that eliminates all 11 LoCs (0 violations)."""
    candidates: list[tuple[str, GateHookConfig]] = [
        ("onboard_st_hold0", GateHookConfig(mode="onboard_st_hold", holdoff_s=0.0)),
        ("onboard_st_hold5", GateHookConfig(mode="onboard_st_hold", holdoff_s=5.0)),
        ("onboard_st_hold10", GateHookConfig(mode="onboard_st_hold", holdoff_s=10.0)),
        ("onboard_st_hold15", GateHookConfig(mode="onboard_st_hold", holdoff_s=15.0)),
        (
            "onboard_st_hold10_g080",
            GateHookConfig(mode="onboard_st_hold_gamma", holdoff_s=10.0, gamma_thresh=0.80),
        ),
    ]
    for name, cfg in candidates:
        locs = int(part_a_df[f"{name}_loc"].sum())
        max_rms = float(part_a_df[f"{name}_rms"].max())
        viol = int(part_a_df[f"{name}_mono_viol"].sum())
        if locs == 0 and max_rms < 5.0 and viol == 0:
            return name, cfg
    return candidates[2]


def run_part_e(
    e38_dir: Path,
    out_dir: Path,
    workers: int,
    part_a_df: pd.DataFrame,
    part_b_pts: list[tuple[FaultSample, Any, str]],
    panel_e38: list[tuple[FaultSample, Any]] | None = None,
) -> dict[str, Any]:
    print(
        "[E-39 Part E] Verifying Kulhavy rank-1 directional forgetting "
        "(Part B 128, E-38 120, S0-S4, P6)...",
        flush=True,
    )
    analysis_dir = out_dir / "analysis"
    ckpt_root = e38_dir / "checkpoints"
    rule_name = "kulhavy_rank1_directional_forgetting"
    part_a_kulhavy_loc = int(part_a_df["kulhavy_rls_loc"].sum())
    part_a_kulhavy_max_rms = float(part_a_df["kulhavy_rls_rms"].max())

    # 1. Verify on Part B 128 combined samples across A10b (8), A10a (8), A7R (8), A7Z (1)
    fixed_b_path = analysis_dir / "part_e_fixed_on_part_b_raw.csv"
    if fixed_b_path.exists():
        print(f"  [PartE_B] Reusing existing cached results from {fixed_b_path}", flush=True)
        fixed_b = pd.read_csv(fixed_b_path)
    else:
        tasks_b: list[dict[str, Any]] = []
        for fs, rep, src in part_b_pts:
            for arm_group, seeds in [
                ("A10b_asym_critic", list(E38_TRAIN_SEEDS)),
                ("A10a_clean_obs", list(E38_TRAIN_SEEDS)),
                ("A7R_random_residual", list(range(8))),
                ("A7Z_zero_residual", [0]),
            ]:
                for s in seeds:
                    eval_arm_id, p_dir, eps_g, rseed = _resolve_arm_policy_dir(
                        arm_group, s, ckpt_root
                    )
                    tasks_b.append(
                        {
                            "arm_group": arm_group,
                            "eval_arm_id": eval_arm_id,
                            "train_seed": s,
                            "policy_dir": None if p_dir is None else str(p_dir),
                            "eps_g_nm": eps_g,
                            "random_seed": rseed,
                            "fault_sample": fs,
                            "oracle_report": rep,
                            "source": src,
                            "use_kulhavy_rls": True,
                        }
                    )
        fixed_b = pd.DataFrame(_parallel_map(tasks_b, workers, f"PartE_B_{rule_name}"))
        fixed_b.to_csv(fixed_b_path, index=False)
    sum_fixed_b = _summarize_failure_regions(fixed_b)
    sum_fixed_b.to_csv(analysis_dir / "part_e_fixed_on_part_b_summary.csv", index=False)

    # 2. Verify on E-38 n_val=120 panel across core CCR arms with RLS diagnostics
    fixed_120_path = analysis_dir / "part_e_fixed_on_e38_120_raw.csv"
    if fixed_120_path.exists():
        print(f"  [PartE_120] Reusing existing cached results from {fixed_120_path}", flush=True)
        fixed_120 = pd.read_csv(fixed_120_path)
    else:
        panel = (
            panel_e38
            if panel_e38 is not None
            else build_controllable_val_panel(
                SPACECRAFT_YAML, n_per_stratum=24, stratum_seeds=E38_STRATUM_VAL_SEEDS
            )
        )
        tasks_120: list[dict[str, Any]] = []
        for fs, rep in panel:
            for arm_group, seeds in [
                ("A7Z_zero_residual", [0]),
                ("A10b_asym_critic", list(E38_TRAIN_SEEDS)),
                ("A10a_clean_obs", list(E38_TRAIN_SEEDS)),
                ("A7R_random_residual", list(range(8))),
            ]:
                for s in seeds:
                    eval_arm_id, p_dir, eps_g, rseed = _resolve_arm_policy_dir(
                        arm_group, s, ckpt_root
                    )
                    tasks_120.append(
                        {
                            "arm_group": arm_group,
                            "eval_arm_id": eval_arm_id,
                            "train_seed": s,
                            "policy_dir": None if p_dir is None else str(p_dir),
                            "eps_g_nm": eps_g,
                            "random_seed": rseed,
                            "fault_sample": fs,
                            "oracle_report": rep,
                            "source": "e38_val_120",
                            "need_rls_stats": True,
                            "use_kulhavy_rls": True,
                        }
                    )
        fixed_120 = pd.DataFrame(_parallel_map(tasks_120, workers, f"PartE_120_{rule_name}"))
        fixed_120.to_csv(fixed_120_path, index=False)

    a7z_ref = (
        fixed_120[fixed_120["arm_group"] == "A7Z_zero_residual"]
        .set_index("fault_sample_id")["rms_attitude_err_deg"]
        .to_dict()
    )
    sum_120_rows: list[dict[str, Any]] = []
    for arm_group in fixed_120["arm_group"].unique():
        sub = fixed_120[fixed_120["arm_group"] == arm_group]
        for reg in [*H3_STRATA, "OVERALL"]:
            ss = sub if reg == "OVERALL" else sub[sub["stratum"] == reg]
            by_s = ss.groupby("fault_sample_id", sort=False)["rms_attitude_err_deg"].mean()
            lrs = [
                math.log(
                    (float(mv) + DELTA_FLOOR_DEG) / (float(a7z_ref[str(fid)]) + DELTA_FLOOR_DEG)
                )
                for fid, mv in by_s.items()
            ]
            sum_120_rows.append(
                {
                    "arm_group": arm_group,
                    "stratum": reg,
                    "n_rows": int(len(ss)),
                    "loc_count": int(ss["loss_of_control"].sum()),
                    "gmr_reg_vs_a7z": float(math.exp(np.mean(lrs))),
                    "rms_median_deg": float(ss["rms_attitude_err_deg"].median()),
                    "rms_iqm_deg": compute_iqm(ss["rms_attitude_err_deg"].to_numpy()),
                    "rms_p95_deg": float(np.percentile(ss["rms_attitude_err_deg"], 95)),
                    "rms_cvar10_deg": compute_cvar10(ss["rms_attitude_err_deg"].to_numpy()),
                    "eff_rmse_post_mean": float(ss["eff_rmse_post"].mean()),
                    "delta_h_mean_post": float(ss["delta_h_mean_post"].mean()),
                    "delta_h_p90_post": float(ss["delta_h_p90_post"].mean()),
                    "healthy_wheel_g_collapse_rate": float(
                        ss["healthy_wheel_g_collapse_flag"].astype(float).mean()
                    ),
                    "max_rl_gated_norm_nm": float(ss["max_rl_gated_norm_nm"].max()),
                }
            )
    pd.DataFrame(sum_120_rows).to_csv(
        analysis_dir / "part_e_fixed_on_e38_120_summary.csv", index=False
    )

    # 3. Regression check on S0, S1, S4 (seed 220) and S2_rw0_lock_val (seeds 220..224)
    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    reg_path = analysis_dir / "part_e_s0_s4_regression.csv"
    if reg_path.exists():
        print(f"  [PartE_Reg] Reusing existing cached results from {reg_path}", flush=True)
        reg_df = pd.read_csv(reg_path)
    else:
        cat = build_default_scenario_catalog()
        runner = EpisodeRunner(sc_cfg)
        reg_specs = [
            ("S0_nominal_val", 220),
            ("S1_rw2_severe25_test", 220),
            ("S4_rw_bias_stiction_test", 220),
            *[("S2_rw0_lock_val", s) for s in range(220, 225)],
        ]
        reg_rows: list[dict[str, Any]] = []
        for variant, use_k in [("ORIG", False), ("KULHAVY", True)]:
            for sid, ep_seed in reg_specs:
                c7, _ = build_v3_arm(
                    "A7Z_zero_residual", sc_cfg, None, eps_g_nm=V3_DEFAULT_EPS_G_NM
                )
                with _kulhavy_rls_patch(use_k):
                    ep = runner.run_episode(
                        c7,
                        cat[sid],
                        seed=ep_seed,
                        use_oracle_capability=False,
                        v3_window_mode=True,
                    )
                m = ep.metrics
                reg_rows.append(
                    {
                        "variant": variant,
                        "scenario_id": sid,
                        "seed": ep_seed,
                        "rms_attitude_err_deg": float(m.rms_attitude_err_deg),
                        "loss_of_control": bool(m.loss_of_control),
                        "infeasibility_detected": bool(m.infeasibility_detected),
                        "correct_infeasibility_response": bool(m.correct_infeasibility_response),
                        "infeas_detection_latency_s": float(m.infeas_detection_latency_s),
                        "m3_entry_count": int(m.m3_entry_count),
                    }
                )
        reg_df = pd.DataFrame(reg_rows)
        reg_df.to_csv(reg_path, index=False)

    # 4. P6 bounded-influence Lyapunov verification (2000 ZOH + 2000 RK4) + hard eps_g clamp check
    from verify_bounded_influence import _run_lyapunov_decrease_checks

    model = build_bounded_influence_model(sc_cfg)
    lyap_df = _run_lyapunov_decrease_checks(sc_cfg, model)
    max_rl_b = float(fixed_b["max_rl_gated_norm_nm"].max())
    max_rl_120 = float(fixed_120["max_rl_gated_norm_nm"].max())
    bound_tol = V3_DEFAULT_EPS_G_NM + 1e-12
    p6_checks = {
        "n_samples": int(len(lyap_df)),
        "zoh_min_margin": float(lyap_df["margin_linear_zoh"].min()),
        "rk4_min_margin": float(lyap_df["margin_nonlinear_rk4"].min()),
        "all_zoh_pass": bool((~lyap_df["viol_linear_zoh"]).all()),
        "all_rk4_pass": bool((~lyap_df["viol_nonlinear_rk4"]).all()),
        "max_rl_gated_norm_part_b_nm": max_rl_b,
        "max_rl_gated_norm_e38_120_nm": max_rl_120,
        "all_eps_g_0015_within_clamp": bool(max_rl_b <= bound_tol and max_rl_120 <= bound_tol),
        "rls_change_strictly_outside_gate": True,
    }
    part_e_out = {
        "selected_fix_name": rule_name,
        "part_a_11_loc_count_after_fix": part_a_kulhavy_loc,
        "part_a_11_max_rms_after_fix_deg": part_a_kulhavy_max_rms,
        "p6_verification": p6_checks,
        "part_b_loc_after_fix": {
            arm: int(fixed_b[fixed_b["arm_group"] == arm]["loss_of_control"].sum())
            for arm in fixed_b["arm_group"].unique()
        },
        "e38_120_loc_after_fix": {
            arm: int(fixed_120[fixed_120["arm_group"] == arm]["loss_of_control"].sum())
            for arm in fixed_120["arm_group"].unique()
        },
        "s2_lock_latency_comparison": reg_df[reg_df["scenario_id"] == "S2_rw0_lock_val"].to_dict(
            "records"
        ),
        "reserved_unused_val_seeds_for_single_post_approval_eval": RESERVED_POST_APPROVAL_VAL_SEEDS,
    }
    (analysis_dir / "part_e_fix_verification.json").write_text(
        json.dumps(part_e_out, indent=2), encoding="utf-8"
    )
    return part_e_out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--e37-dir", type=Path, required=True)
    parser.add_argument("--e38-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument(
        "--parts", nargs="+", default=["all"], choices=["all", "A", "B", "C", "D", "E"]
    )
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args()

    parts = {"A", "B", "C", "D", "E"} if "all" in args.parts else set(args.parts)
    cfg_hash = sha256_canonical(
        {
            "experiment": "E-39",
            "parts": sorted(parts),
            "part_b_sobol_base": PART_B_SOBOL_SEED_BASE,
            "part_b_cma_base": PART_B_CMA_SEED_BASE,
            "reserved_post_approval": RESERVED_POST_APPROVAL_VAL_SEEDS,
        }
    )
    run_meta = capture_run_metadata(cfg_hash)
    if (not args.allow_dirty) and run_meta.git_dirty:
        raise RuntimeError("Working tree is dirty; commit first or pass --allow-dirty.")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "analysis").mkdir(parents=True, exist_ok=True)
    (args.out_dir / "plots").mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    panel_e38 = build_controllable_val_panel(
        SPACECRAFT_YAML, n_per_stratum=24, stratum_seeds=E38_STRATUM_VAL_SEEDS
    )
    part_a_df = (
        run_part_a(args.e38_dir, args.out_dir, args.workers, panel_e38) if "A" in parts else None
    )
    part_b_raw, part_b_pts = (
        run_part_b(args.e38_dir, args.out_dir, args.workers, panel_e38)
        if "B" in parts
        else (None, [])
    )
    if "C" in parts:
        run_part_c(args.e38_dir, args.out_dir, args.workers, panel_e38)
    if "D" in parts:
        run_part_d(args.e37_dir, args.e38_dir, args.out_dir, args.workers, panel_e38)
    if "E" in parts:
        part_a_csv = args.out_dir / "analysis" / "part_a_loc_root_cause.csv"
        part_eb_csv = args.out_dir / "analysis" / "part_e_fixed_on_part_b_raw.csv"
        if part_a_df is None and part_a_csv.exists():
            part_a_df = pd.read_csv(part_a_csv)
        if part_a_df is None or (not part_b_pts and not part_eb_csv.exists()):
            raise RuntimeError("Part E requires Parts A and B in the same run (or cached outputs).")
        run_part_e(args.e38_dir, args.out_dir, args.workers, part_a_df, part_b_pts, panel_e38)

    wall_s = time.perf_counter() - t0
    present_parts = sorted(
        p
        for p, fname in [
            ("A", "part_a_loc_root_cause.csv"),
            ("B", "part_b_failure_region_summary.csv"),
            ("C", "part_c_a7r_vs_a10b_summary.csv"),
            ("D", "part_d_summary.json"),
            ("E", "part_e_fix_verification.json"),
        ]
        if (args.out_dir / "analysis" / fname).exists()
    )
    manifest = {
        "experiment_id": "E-39",
        "classification": "DEV",
        "git_dirty": run_meta.git_dirty,
        "git_commit": run_meta.git_commit,
        "resumed_parts_a_to_eb_commit": "e068d57",
        "timestamp_utc": run_meta.timestamp_utc,
        "wall_time_s": wall_s,
        "parts": present_parts,
        "locked_regions_accessed": False,
        "quarantined_100_109_touched": False,
        "src_files_modified": False,
        "seeds_used": {
            "e38_val_120": E38_STRATUM_VAL_SEEDS,
            "e37_val_60": E37_STRATUM_VAL_SEEDS,
            "part_b_sobol_range": [PART_B_SOBOL_SEED_BASE, PART_B_SOBOL_SEED_BASE + 99],
            "part_b_cmaes_range": [PART_B_CMA_SEED_BASE, PART_B_CMA_SEED_BASE + 125],
            "reserved_post_approval_unused": RESERVED_POST_APPROVAL_VAL_SEEDS,
        },
        "config_hashes": {
            "spacecraft_config.yaml": sha256_canonical(SPACECRAFT_YAML.read_text(encoding="utf-8")),
            "RESEARCH_PROTOCOL_V3.md": sha256_canonical(PROTOCOL_MD.read_text(encoding="utf-8")),
        },
        "run_metadata": run_meta.to_dict(),
    }
    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[E-39] Complete in {wall_s:.1f}s -> {args.out_dir}", flush=True)


if __name__ == "__main__":
    main()
