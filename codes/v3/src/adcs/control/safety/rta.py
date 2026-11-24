"""A9_rl_rta — Minimum-Norm CBF-QP / Simplex Run-Time Assurance Safety Filter.

Formulation grounded directly in:
- Ames, A. D., Xu, X., Grizzle, J. W., & Tabuada, P. (2017), "Control Barrier Function Based
  Quadratic Programs for Safety Critical Systems," IEEE Transactions on Automatic Control,
  62(8), 3861-3876. DOI: 10.1109/TAC.2016.2638961
- Hobbs, K. L., Mote, M. L., Abate, M. C. L., Coogan, S. D., & Feron, E. M. (2023), "Runtime
  Assurance for Safety-Critical Systems: An Introduction to Safety Filtering Approaches for
  Complex Control Systems," IEEE Control Systems, 43(2), 28-65. DOI: 10.1109/MCS.2023.3234380
- McQuinn, C.-K., Dunlap, K., Hamilton, N. P., Wilson, J., & Hobbs, K. L. (2024), "Run Time
  Assurance for Simultaneous Constraint Satisfaction During Spacecraft Attitude Maneuvering,"
  IEEE Aerospace Conference, DOI: 10.1109/AERO58975.2024.10521346
- Sha, L. (2001), "Using Simplicity to Control Complexity," IEEE Software, 18(4), 20-28.
  DOI: 10.1109/MS.2001.936213
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.linalg import solve_continuous_lyapunov

from adcs.control.allocation import ActuatorAllocator, AllocationConfig
from adcs.control.allocation.allocator import (
    detect_underactuated_axis,
    step_underactuated_latch,
)
from adcs.control.classical.baselines import (
    ESOConfig,
    ExtendedStateObserver,
    zoh_first_order_lag,
)
from adcs.control.classical.lqr import (
    ClassicalLQRConfig,
    ClassicalLQRController,
    apply_underactuated_magnetic_axis_law,
    compute_lqr_gains,
)
from adcs.control.reference import compute_attitude_error
from adcs.control.residual_rl.policy import (
    ObservationBuilder,
    ResidualPolicyProtocol,
)
from adcs.control.supervisor import FaultSymptomExtractor
from adcs.interfaces.types import (
    ActuatorCapabilityState,
    ActuatorCommand,
    ControlStepOutput,
    EstimatorOutput,
    FloatArray,
    GateDecision,
    ReferenceState,
    SensorMeasurement,
    SupervisorMode,
)
from adcs.utils.config import SpacecraftConfig


def compute_closed_loop_lyapunov_matrix(
    sc_config: SpacecraftConfig,
    lqr_config: ClassicalLQRConfig | None = None,
    *,
    ref_angle_deg: float = 6.0,
) -> tuple[FloatArray, FloatArray, FloatArray, float]:
    """Solve A_cl^T P + P A_cl = -Q_v offline for the CARE-LQR closed-loop system."""
    lqr_cfg = (
        ClassicalLQRConfig.from_spacecraft(sc_config) if lqr_config is None else lqr_config
    )
    inertia = sc_config.inertia_matrix_kg_m2.copy()
    j_inv = np.linalg.inv(inertia)
    kp, kd = compute_lqr_gains(
        inertia, lqr_cfg.q_attitude, lqr_cfg.q_rate, lqr_cfg.r_torque
    )

    a_cl = np.zeros((6, 6), dtype=np.float64)
    a_cl[:3, 3:] = np.eye(3, dtype=np.float64)
    a_cl[3:, :3] = -(j_inv @ kp)
    a_cl[3:, 3:] = -(j_inv @ kd)

    q_v = np.diag([1.0, 1.0, 1.0, 10.0, 10.0, 10.0]).astype(np.float64)
    p_mat = solve_continuous_lyapunov(a_cl.T, -q_v)
    p_mat = 0.5 * (p_mat + p_mat.T)
    min_eig = float(np.linalg.eigvalsh(p_mat)[0])
    if min_eig <= 0.0:
        raise ValueError(f"Lyapunov matrix P is not positive definite (min eig={min_eig})")

    x_ref = np.array([np.deg2rad(ref_angle_deg), 0.0, 0.0, 0.0, 0.0, 0.0], dtype=np.float64)
    c_max = float(x_ref @ p_mat @ x_ref)
    return kp, kd, p_mat, c_max


@dataclass(frozen=True)
class RTAConfig:
    """Configuration for minimum-norm CBF-QP + Simplex Run-Time Assurance (`A9_rl_rta`)."""

    name: str = "A9_rl_rta"
    action_scale_nm: float | None = None  # Default: 0.4 * nominal RW torque limit (0.06 Nm)
    use_eso_backbone: bool = True
    lqr: ClassicalLQRConfig | None = None
    eso: ESOConfig = field(default_factory=ESOConfig)
    allocation: AllocationConfig = field(
        default_factory=lambda: AllocationConfig(
            capability_aware=True,
            use_conservative_effectiveness=False,
            compensate_bias=True,
            mtq_assist_enabled=True,
            mtq_unload_gain=0.004,
        )
    )
    lyapunov_p: tuple[tuple[float, ...], ...] | None = None
    lyapunov_c_max: float | None = None
    gamma_lyap: float = 0.4
    max_rate_err_rad_s: float = 0.095
    gamma_rate: float = 1.0
    momentum_safe_fraction: float = 0.92
    gamma_momentum: float = 0.5
    min_gamma_obs_simplex: float = 0.25
    dykstra_max_iters: int = 60
    dykstra_tol: float = 1e-11


@dataclass(frozen=True)
class RTAFilterResult:
    """Typed result returned by `CBFQPFilter.filter` with exact barrier audit fields."""

    tau_safe: FloatArray
    tau_backup: FloatArray
    intervened: bool
    intervention_norm_nm: float
    reason: str
    active_barriers: tuple[str, ...]
    h_lyap: float
    h_rate: float
    h_mom_min: float
    constraint_a: FloatArray
    constraint_b_eff: FloatArray


class CBFQPFilter:
    """Deterministic minimum-norm CBF-QP + Simplex safety filter over RW torque box."""

    def __init__(self, sc_config: SpacecraftConfig, cfg: RTAConfig | None = None) -> None:
        self.sc_cfg = sc_config
        self.cfg = RTAConfig() if cfg is None else cfg
        self.inertia = sc_config.inertia_matrix_kg_m2.copy()
        self.inertia_inv = np.linalg.inv(self.inertia)
        self.a_rw = sc_config.reaction_wheels.axis_matrix_body.copy()
        self.a_rw_pinv = np.linalg.pinv(self.a_rw)
        self.tau_lim = float(sc_config.reaction_wheels.torque_limit_nominal_nm)
        self.h_lim = float(sc_config.reaction_wheels.effective_momentum_limit_nms)
        self.n_rw = sc_config.reaction_wheels.count

        if self.cfg.lyapunov_p is not None and self.cfg.lyapunov_c_max is not None:
            self.p_lyap = np.asarray(self.cfg.lyapunov_p, dtype=np.float64)
            self.p_lyap = 0.5 * (self.p_lyap + self.p_lyap.T)
            self.c_max = float(self.cfg.lyapunov_c_max)
        else:
            _, _, p_mat, c_default = compute_closed_loop_lyapunov_matrix(
                sc_config, self.cfg.lqr
            )
            self.p_lyap = p_mat
            self.c_max = float(
                c_default if self.cfg.lyapunov_c_max is None else self.cfg.lyapunov_c_max
            )

        self._b_ctrl = np.zeros((6, 3), dtype=np.float64)
        self._b_ctrl[3:, :] = self.inertia_inv

    def _achievable_box(self, capability: ActuatorCapabilityState) -> tuple[FloatArray, FloatArray]:
        if not capability.valid or len(capability.wheels) == 0:
            lo = np.full(3, -self.tau_lim, dtype=np.float64)
            hi = np.full(3, self.tau_lim, dtype=np.float64)
            return lo, hi
        pos_body = np.zeros(3, dtype=np.float64)
        neg_body = np.zeros(3, dtype=np.float64)
        for wcap in capability.wheels:
            a_abs = np.abs(np.asarray(wcap.axis_body, dtype=np.float64))
            if wcap.valid:
                pos_body += a_abs * max(0.0, float(wcap.available_pos_torque_nm))
                neg_body += a_abs * max(0.0, float(wcap.available_neg_torque_nm))
        for mcap in capability.mtqs:
            if mcap.valid:
                t_abs = np.abs(np.asarray(mcap.instantaneous_torque_vector_nm, dtype=np.float64))
                pos_body += t_abs
                neg_body += t_abs
        # Keep non-degenerate symmetric slack so LQR/RTA box stays well-defined on dead wheels
        lo = -np.maximum(neg_body, 1e-4)
        hi = np.maximum(pos_body, 1e-4)
        return lo, hi

    def filter(
        self,
        *,
        tau_des: FloatArray | None,
        tau_backup: FloatArray,
        x_err: FloatArray,
        omega_body: FloatArray,
        wheel_h_est: FloatArray,
        d_hat_eso: FloatArray,
        capability: ActuatorCapabilityState,
        estimator_out: EstimatorOutput,
        policy_valid: bool = True,
    ) -> RTAFilterResult:
        """Project `tau_des` onto safety barriers intersected with the torque box."""
        tau_lo, tau_hi = self._achievable_box(capability)
        tau_bak = np.clip(np.asarray(tau_backup, dtype=np.float64), tau_lo, tau_hi)

        h_tot = self.inertia @ omega_body + self.a_rw @ wheel_h_est
        f_omega = self.inertia_inv @ (-np.cross(omega_body, h_tot) + d_hat_eso)
        f_x = np.concatenate([x_err[3:], f_omega])

        h_lyap = float(self.c_max - float(x_err @ self.p_lyap @ x_err))
        omega_err = x_err[3:]
        h_rate = float(self.cfg.max_rate_err_rad_s**2 - float(np.dot(omega_err, omega_err)))
        h_safe = self.cfg.momentum_safe_fraction * self.h_lim
        h_moms = [float(h_safe**2 - float(wheel_h_est[i]) ** 2) for i in range(self.n_rw)]
        h_mom_min = float(min(h_moms)) if h_moms else 0.0

        # Construct linear CBF inequalities a_j @ tau <= b_eff_j (with backup feasibility guarantee)
        rows_a: list[FloatArray] = []
        rows_b: list[float] = []
        names: list[str] = []

        # 1. Lyapunov barrier h_V = c_max - x^T P x
        px = self.p_lyap @ x_err
        a_v = 2.0 * (self._b_ctrl.T @ px)
        b_v = self.cfg.gamma_lyap * h_lyap - 2.0 * float(np.dot(px, f_x))
        rows_a.append(a_v)
        rows_b.append(max(b_v, float(np.dot(a_v, tau_bak))))
        names.append("lyapunov")

        # 2. Angular rate barrier h_omega = w_max^2 - ||w_err||^2
        a_w = 2.0 * (self.inertia_inv @ omega_err)
        b_w = self.cfg.gamma_rate * h_rate - 2.0 * float(np.dot(omega_err, f_omega))
        rows_a.append(a_w)
        rows_b.append(max(b_w, float(np.dot(a_w, tau_bak))))
        names.append("rate")

        # 3. Wheel momentum barriers h_m,i = h_safe^2 - h_w,i^2 (since dh_i/dt = -(A_rw^+ tau)_i)
        for i in range(self.n_rw):
            a_mi = -2.0 * float(wheel_h_est[i]) * self.a_rw_pinv[i, :]
            b_mi = self.cfg.gamma_momentum * h_moms[i]
            rows_a.append(a_mi)
            rows_b.append(max(b_mi, float(np.dot(a_mi, tau_bak))))
            names.append(f"momentum_rw{i}")

        a_mat = np.vstack(rows_a)
        b_eff = np.asarray(rows_b, dtype=np.float64)

        # Simplex hard fallback on invalid estimator/capability, low obs, or non-finite proposal
        des_arr = (
            np.asarray(tau_des, dtype=np.float64)
            if tau_des is not None
            else tau_bak.copy()
        )
        simplex_cond = (
            (tau_des is None)
            or (not policy_valid)
            or (des_arr.shape != (3,))
            or (not np.all(np.isfinite(des_arr)))
            or (not estimator_out.valid)
            or (estimator_out.gamma_obs < self.cfg.min_gamma_obs_simplex)
            or (not capability.valid)
            or capability.stale
        )
        if simplex_cond:
            valid_des = des_arr.shape == (3,) and np.all(np.isfinite(des_arr))
            diff = tau_bak - (des_arr if valid_des else tau_bak)
            return RTAFilterResult(
                tau_safe=tau_bak.copy(),
                tau_backup=tau_bak.copy(),
                intervened=True,
                intervention_norm_nm=float(np.linalg.norm(diff)),
                reason="simplex_backup_switch",
                active_barriers=tuple(names),
                h_lyap=h_lyap,
                h_rate=h_rate,
                h_mom_min=h_mom_min,
                constraint_a=a_mat,
                constraint_b_eff=b_eff,
            )

        # Fast check: box-clipped proposal already obeys all CBF inequalities
        tau_clip = np.clip(des_arr, tau_lo, tau_hi)
        if np.all(a_mat @ tau_clip <= b_eff + 1e-12):
            diff = tau_clip - des_arr
            norm_diff = float(np.linalg.norm(diff))
            intervened = norm_diff > 1e-9
            return RTAFilterResult(
                tau_safe=tau_clip,
                tau_backup=tau_bak,
                intervened=intervened,
                intervention_norm_nm=norm_diff,
                reason="box_clip_only" if intervened else "unmodified",
                active_barriers=("torque_box",) if intervened else (),
                h_lyap=h_lyap,
                h_rate=h_rate,
                h_mom_min=h_mom_min,
                constraint_a=a_mat,
                constraint_b_eff=b_eff,
            )

        # Boyle-Dykstra cyclic projection onto box intersection + linear CBF halfspaces
        active_idx = [j for j in range(len(names)) if float(np.dot(a_mat[j], a_mat[j])) > 1e-24]
        x = des_arr.copy()
        p_box = np.zeros(3, dtype=np.float64)
        p_hs = [np.zeros(3, dtype=np.float64) for _ in active_idx]

        for _ in range(self.cfg.dykstra_max_iters):
            x_prev = x.copy()
            # 1) Project onto box [tau_lo, tau_hi]
            u = x + p_box
            y = np.clip(u, tau_lo, tau_hi)
            p_box = u - y
            x = y

            # 2) Project onto each active linear halfspace a_j^T tau <= b_eff_j
            for k_idx, j in enumerate(active_idx):
                aj = a_mat[j]
                aj2 = float(np.dot(aj, aj))
                u_j = x + p_hs[k_idx]
                viol = float(np.dot(aj, u_j) - b_eff[j])
                y_j = u_j - (viol / aj2) * aj if viol > 0.0 else u_j
                p_hs[k_idx] = u_j - y_j
                x = y_j

            if float(np.linalg.norm(x - x_prev)) < self.cfg.dykstra_tol and np.all(
                a_mat @ np.clip(x, tau_lo, tau_hi) <= b_eff + 1e-12
            ):
                break

        tau_cand = np.clip(x, tau_lo, tau_hi)
        # Exact backup-segment primal feasibility clamp guarantees 0 constraint violation vs backup
        theta = 1.0
        for j in range(len(names)):
            val_cand = float(np.dot(a_mat[j], tau_cand) - b_eff[j])
            if val_cand > 1e-13:
                val_bak = float(np.dot(a_mat[j], tau_bak) - b_eff[j])
                denom = val_cand - min(val_bak, 0.0)
                if denom > 1e-15:
                    theta_j = max(0.0, (-min(val_bak, 0.0)) / denom)
                    theta = min(theta, theta_j)
                else:
                    theta = 0.0
        tau_safe = np.clip(tau_bak + theta * (tau_cand - tau_bak), tau_lo, tau_hi)

        # Final numerical hygiene fallback if rounding exceeds tolerance
        if float(np.max(a_mat @ tau_safe - b_eff)) > 1e-11:
            tau_safe = tau_bak.copy()

        diff = tau_safe - des_arr
        norm_diff = float(np.linalg.norm(diff))
        intervened = norm_diff > 1e-9
        tight = [
            names[j]
            for j in range(len(names))
            if float(np.dot(a_mat[j], des_arr) - b_eff[j]) > 1e-11
        ]
        if np.any(tau_safe <= tau_lo + 1e-9) or np.any(tau_safe >= tau_hi - 1e-9):
            if "torque_box" not in tight and intervened:
                tight.append("torque_box")

        return RTAFilterResult(
            tau_safe=tau_safe,
            tau_backup=tau_bak,
            intervened=intervened,
            intervention_norm_nm=norm_diff,
            reason="cbf_qp_filtered" if intervened else "unmodified",
            active_barriers=tuple(tight),
            h_lyap=h_lyap,
            h_rate=h_rate,
            h_mom_min=h_mom_min,
            constraint_a=a_mat,
            constraint_b_eff=b_eff,
        )


class RTAController:
    """Arm A9_rl_rta: Same SAC residual policy class + backup filtered by CBF-QP/Simplex."""

    def __init__(
        self,
        sc_config: SpacecraftConfig,
        policy: ResidualPolicyProtocol | None,
        config: RTAConfig | None = None,
    ) -> None:
        self.sc_cfg = sc_config
        self.cfg = RTAConfig() if config is None else config
        self.policy = policy
        self.rw_rotor_j = float(sc_config.reaction_wheels.rotor_inertia_kg_m2)
        self._tau_lim = float(sc_config.reaction_wheels.torque_limit_nominal_nm)
        self._action_scale_nm = (
            0.4 * self._tau_lim
            if self.cfg.action_scale_nm is None
            else float(self.cfg.action_scale_nm)
        )
        lqr_cfg = (
            ClassicalLQRConfig.from_spacecraft(sc_config)
            if self.cfg.lqr is None
            else self.cfg.lqr
        )
        self._max_tau_req = (
            3.0 * self._tau_lim
            if lqr_cfg.max_torque_request_nm is None
            else float(lqr_cfg.max_torque_request_nm)
        )
        self.backbone = ClassicalLQRController(sc_config, lqr_cfg, self.cfg.allocation)
        self.eso = ExtendedStateObserver(sc_config, self.cfg.eso)
        self.allocator = ActuatorAllocator(sc_config, self.cfg.allocation)
        self.symptoms = FaultSymptomExtractor(sc_config)
        self.rta_filter = CBFQPFilter(sc_config, self.cfg)
        self.obs_builder = ObservationBuilder(sc_config, action_scale_nm=self._action_scale_nm)

        self._rw_tau_c = float(sc_config.reaction_wheels.time_constant_s)
        self._last_command: ActuatorCommand | None = None
        self._last_allocated_tau = np.zeros(3, dtype=np.float64)
        self._eso_expected_tau_lag = np.zeros(3, dtype=np.float64)
        self._prev_tau_rl_eff = np.zeros(3, dtype=np.float64)
        self._underactuated_count = 0
        self._underactuated_clear_count = 0
        self._underactuated_axis_latched: FloatArray | None = None
        self.reset()

    @property
    def name(self) -> str:
        return self.cfg.name

    def reset(self) -> None:
        self.backbone.reset()
        self.eso.reset()
        self.symptoms.reset()
        reset_fn = getattr(self.policy, "reset", None)
        if callable(reset_fn):
            reset_fn()
        self._last_command = None
        self._last_allocated_tau = np.zeros(3, dtype=np.float64)
        self._eso_expected_tau_lag = np.zeros(3, dtype=np.float64)
        self._prev_tau_rl_eff = np.zeros(3, dtype=np.float64)
        self._underactuated_count = 0
        self._underactuated_clear_count = 0
        self._underactuated_axis_latched = None

    def build_observation_and_context(
        self,
        *,
        estimator_out: EstimatorOutput,
        reference: ReferenceState,
        capability: ActuatorCapabilityState,
        measurement: SensorMeasurement,
        dt_s: float,
    ) -> tuple[FloatArray, dict[str, object]]:
        wheel_h_est = self.rw_rotor_j * np.asarray(measurement.rw_speed_rad_s, dtype=np.float64)
        att_err = compute_attitude_error(
            estimator_out.q_ib_est,
            estimator_out.omega_body_est_rad_s,
            reference,
        )

        d_hat = np.zeros(3, dtype=np.float64)
        if self.cfg.use_eso_backbone:
            tau_avg, self._eso_expected_tau_lag = zoh_first_order_lag(
                self._last_allocated_tau,
                self._eso_expected_tau_lag,
                self._rw_tau_c,
                dt_s,
            )
            d_hat = self.eso.update(
                omega_est=estimator_out.omega_body_est_rad_s,
                tau_expected_nm=tau_avg,
                wheel_momentum_nms=wheel_h_est,
                dt_s=dt_s,
                gamma_obs=estimator_out.gamma_obs,
                valid=estimator_out.valid,
            )

        kp_scale = float(np.clip(0.45 + 0.55 * estimator_out.gamma_obs, 0.45, 1.0))
        kd_scale = float(np.clip(0.85 + 0.15 * estimator_out.gamma_obs, 0.85, 1.0))
        tau_lqr, base_diag = self.backbone.compute_base_torque(
            estimator_out,
            reference,
            wheel_h_est,
            dt_s,
            kp_scale=kp_scale,
            kd_scale=kd_scale,
        )
        allow_fallback = (
            self.allocator.cfg.capability_aware and self.allocator.cfg.underactuated_mtq_fallback
        )
        detected_axis = (
            detect_underactuated_axis(
                self.sc_cfg.reaction_wheels.axis_matrix_body,
                capability,
                dead_eff_threshold=self.allocator.cfg.dead_wheel_eff_threshold,
            )
            if allow_fallback
            else None
        )
        (
            self._underactuated_count,
            self._underactuated_clear_count,
            self._underactuated_axis_latched,
        ) = step_underactuated_latch(
            detected_axis,
            self._underactuated_count,
            self._underactuated_clear_count,
            self._underactuated_axis_latched,
        )
        dead_axis = self._underactuated_axis_latched
        if dead_axis is not None:
            d_hat_eff = d_hat - float(np.dot(d_hat, dead_axis)) * dead_axis
            tau_base = apply_underactuated_magnetic_axis_law(
                self.sc_cfg,
                att_err.rotvec_rad,
                att_err.omega_err_body_rad_s,
                estimator_out.omega_body_est_rad_s,
                wheel_h_est,
                tau_lqr - d_hat_eff,
                dead_axis,
            )
        else:
            tau_base = tau_lqr - d_hat
        tau_norm = float(np.linalg.norm(tau_base))
        if tau_norm > self._max_tau_req:
            tau_base = tau_base * (self._max_tau_req / tau_norm)

        sym = self.symptoms.update(
            att_err_rad=att_err.geodesic_angle_rad,
            rate_err_norm_rad_s=float(np.linalg.norm(att_err.omega_err_body_rad_s)),
            estimator_out=estimator_out,
            capability=capability,
            measurement=measurement,
            last_command=self._last_command,
            dt_s=dt_s,
            disturbance_est_nm=d_hat if self.cfg.use_eso_backbone else None,
        )
        obs = self.obs_builder.build(
            att_err=att_err,
            tau_base_nm=tau_base,
            prev_tau_rl_gated_nm=self._prev_tau_rl_eff,
            estimator_out=estimator_out,
            capability=capability,
            symptoms=sym,
            measurement=measurement,
        )
        ctx: dict[str, object] = {
            "wheel_h_est": wheel_h_est,
            "att_err": att_err,
            "tau_base": tau_base,
            "d_hat": d_hat,
            "base_diag": base_diag,
            "dead_axis": dead_axis,
        }
        return obs, ctx

    def apply_raw_action(
        self,
        *,
        raw_action_norm: FloatArray | None,
        ctx: dict[str, object],
        estimator_out: EstimatorOutput,
        capability: ActuatorCapabilityState,
        measurement: SensorMeasurement,
        dt_s: float,
    ) -> ControlStepOutput:
        wheel_h_est: FloatArray = ctx["wheel_h_est"]  # type: ignore[assignment]
        att_err = ctx["att_err"]
        tau_base: FloatArray = ctx["tau_base"]  # type: ignore[assignment]
        d_hat: FloatArray = ctx["d_hat"]  # type: ignore[assignment]
        base_diag: dict[str, float] = ctx["base_diag"]  # type: ignore[assignment]

        policy_valid = raw_action_norm is not None and bool(
            np.asarray(raw_action_norm).shape == (3,) and np.all(np.isfinite(raw_action_norm))
        )
        if policy_valid and raw_action_norm is not None:
            raw_clip = np.clip(np.asarray(raw_action_norm, dtype=np.float64), -1.0, 1.0)
            tau_rl_raw = raw_clip * self._action_scale_nm
            tau_des: FloatArray | None = tau_base + tau_rl_raw
        else:
            tau_rl_raw = np.zeros(3, dtype=np.float64)
            tau_des = None

        x_err = np.concatenate(
            [att_err.rotvec_rad, att_err.omega_err_body_rad_s]  # type: ignore[attr-defined]
        )
        dead_axis = ctx.get("dead_axis", self._underactuated_axis_latched)
        if dead_axis is not None:
            # During full-loss underactuated MTQ fallback, Simplex hands full control to backup
            tau_des_eff: FloatArray | None = None
        else:
            tau_des_eff = tau_des

        rta_res = self.rta_filter.filter(
            tau_des=tau_des_eff,
            tau_backup=tau_base,
            x_err=x_err,
            omega_body=estimator_out.omega_body_est_rad_s,
            wheel_h_est=wheel_h_est,
            d_hat_eso=d_hat,
            capability=capability,
            estimator_out=estimator_out,
            policy_valid=policy_valid and (dead_axis is None),
        )

        tau_request = rta_res.tau_safe.copy()
        req_norm = float(np.linalg.norm(tau_request))
        if req_norm > self._max_tau_req:
            tau_request = tau_request * (self._max_tau_req / req_norm)

        b_meas = measurement.mag_body_t if measurement.mag_valid else np.zeros(3, dtype=np.float64)
        alloc = self.allocator.allocate(
            tau_request,
            wheel_momentum_nms=wheel_h_est,
            b_field_body_t=b_meas,
            capability=capability,
            dead_axis_override=dead_axis,  # type: ignore[arg-type]
            use_underactuated=(dead_axis is not None),
        )
        self.backbone.apply_anti_windup(tau_request, alloc.tau_total_allocated_nm, dt_s)

        cmd = ActuatorCommand(
            rw_torque_cmd_nm=alloc.rw_torque_cmd_nm,
            mtq_dipole_cmd_am2=alloc.mtq_dipole_cmd_am2,
            tau_request_nm=alloc.tau_request_nm,
            tau_allocated_nm=alloc.tau_total_allocated_nm,
        )
        tau_rl_eff = tau_request - rta_res.tau_backup
        self._last_command = cmd
        self._last_allocated_tau = alloc.tau_total_allocated_nm.copy()
        self._prev_tau_rl_eff = tau_rl_eff.copy()

        simplex_active = rta_res.reason == "simplex_backup_switch"
        mode = (
            SupervisorMode.M3_UNKNOWN_INVALID_UNSAFE
            if simplex_active
            else SupervisorMode.M0_NOMINAL
        )
        gate_rec = GateDecision(
            rho=1.0 if not simplex_active else 0.0,
            alpha=1.0 if not simplex_active else 0.0,
            directional_gain_xyz=(
                np.zeros(3, dtype=np.float64) if simplex_active else np.ones(3, dtype=np.float64)
            ),
            tau_rl_raw_nm=tau_rl_raw.copy(),
            tau_rl_gated_nm=tau_rl_eff.copy(),
            rl_enabled=bool(np.linalg.norm(tau_rl_eff) > 1e-9),
            rejected_reason=rta_res.reason if rta_res.intervened else None,
            mode=mode,
            diagnostics={"rta_active_barriers": rta_res.active_barriers},
        )
        return ControlStepOutput(
            command=cmd,
            tau_base_nm=tau_base,
            gate_decision=gate_rec,
            mode=mode,
            diagnostics={
                **base_diag,
                "authority_infeasible": False,
                "infeasibility_score": 0.0,
                "rta_intervened": bool(rta_res.intervened),
                "rta_intervention_norm_nm": float(rta_res.intervention_norm_nm),
                "rta_reason": rta_res.reason,
                "rta_active_barriers": rta_res.active_barriers,
                "rta_h_lyap": float(rta_res.h_lyap),
                "rta_h_rate": float(rta_res.h_rate),
                "rta_h_mom_min": float(rta_res.h_mom_min),
                "infeasible_torque_norm_nm": float(np.linalg.norm(alloc.infeasible_residual_nm)),
                "rw_saturated": alloc.rw_saturated,
                "mtq_saturated": alloc.mtq_saturated,
            },
        )

    def compute(
        self,
        *,
        estimator_out: EstimatorOutput,
        reference: ReferenceState,
        capability: ActuatorCapabilityState,
        measurement: SensorMeasurement,
        dt_s: float,
    ) -> ControlStepOutput:
        obs, ctx = self.build_observation_and_context(
            estimator_out=estimator_out,
            reference=reference,
            capability=capability,
            measurement=measurement,
            dt_s=dt_s,
        )
        raw_action: FloatArray | None = None
        if self.policy is not None:
            try:
                raw_action = self.policy.predict(obs, deterministic=True)
            except Exception:
                raw_action = None
        return self.apply_raw_action(
            raw_action_norm=raw_action,
            ctx=ctx,
            estimator_out=estimator_out,
            capability=capability,
            measurement=measurement,
            dt_s=dt_s,
        )
