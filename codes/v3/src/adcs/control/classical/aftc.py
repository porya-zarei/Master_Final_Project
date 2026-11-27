"""A8_aftc — Published Adaptive Sliding-Mode Fault-Tolerant Attitude Controller.

Formulation grounded directly in:
- Xiao, B., Hu, Q., & Zhang, Y. M. (2012), "Adaptive Sliding Mode Fault Tolerant Attitude
  Tracking Control for Flexible Spacecraft Under Actuator Saturation," IEEE Transactions on
  Control Systems Technology, 20(6), 1605-1612. DOI: 10.1109/TCST.2011.2169796
  (rigid-body specialization eta == 0, with boundary-layer tanh smoothing and shared
  capability allocation at 5 Hz discretization).
- Cai, W., Liao, X. H., & Song, Y. D. (2008), "Indirect Robust Adaptive Fault-Tolerant Control
  for Attitude Tracking of Spacecraft," Journal of Guidance, Control, and Dynamics, 31(5),
  1456-1463. DOI: 10.2514/1.31158.
- Xiao, B., Hu, Q., Wang, D., & Poh, E. K. (2013), "Attitude Tracking Control of Rigid
  Spacecraft With Actuator Misalignment and Fault," IEEE Transactions on Control Systems
  Technology, 21(6), 2360-2366. DOI: 10.1109/TCST.2012.2237403.

Explicit deviations from continuous-time literature documented for V3-P5:
1. Rigid-body model (`eta == 0`), matching `spacecraft_reference_001`.
2. Smooth saturated attitude term `phi_sat(e_theta)` caps eigenaxis slew rate at `0.08 rad/s`
   (shared with A3) so 35-60 deg initial errors do not cause severe actuator windup.
3. Discretized at 5 Hz (`dt = 0.2 s`) with anti-windup conditional adaptation (halts/leaks
   adaptive updates when the allocator saturates or star-tracker observability drops).
4. Allocates requested body torque through the identical shared `ActuatorAllocator` (`cap_alloc`)
   and underactuated magnetic axis fallback used by `A3` and `A10` for fair comparison.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from adcs.control.allocation import ActuatorAllocator, AllocationConfig
from adcs.control.allocation.allocator import (
    detect_underactuated_axis,
    step_underactuated_latch,
)
from adcs.control.classical.lqr import apply_underactuated_magnetic_axis_law
from adcs.control.reference import compute_attitude_error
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


@dataclass(frozen=True)
class AFTCConfig:
    """Hyperparameters and projection bounds for `AdaptiveSlidingModeFTC` (`A8_aftc`)."""

    lambda_smc: float = 0.18
    k_s_scale: float = 0.18
    max_slew_rate_rad_s: float = 0.08
    gamma_d: float = 1.6
    sigma_d: float = 0.015
    d_hat_limit_frac: float = 0.85
    gamma_kappa: float = 0.25
    sigma_kappa: float = 0.08
    kappa_init_nm: float = 0.004
    kappa_max_nm: float = 0.045
    boundary_layer_rad_s: float = 0.008
    min_gamma_obs_for_adapt: float = 0.35
    max_torque_request_nm: float | None = None


def _default_aftc_alloc_config() -> AllocationConfig:
    return AllocationConfig(
        capability_aware=True,
        use_conservative_effectiveness=False,
        compensate_bias=True,
        mtq_assist_enabled=True,
        mtq_unload_gain=0.004,
    )


def _saturated_attitude_and_rate(
    e_theta: FloatArray,
    omega_err: FloatArray,
    lambda_eff: float,
    max_slew_rate_rad_s: float,
) -> tuple[FloatArray, FloatArray]:
    """Compute smooth saturated attitude vector `phi(e_theta)` and `d(phi)/dt`."""
    r = float(np.linalg.norm(e_theta))
    if max_slew_rate_rad_s <= 0.0 or lambda_eff <= 1e-9 or r < 1e-9:
        return e_theta.copy(), omega_err.copy()

    alpha = lambda_eff / max_slew_rate_rad_s
    ar = alpha * r
    if ar < 1e-4:
        # Smooth Taylor limit near zero angle: tanh(x)/x ~ 1 - x^2/3
        return e_theta.copy(), omega_err.copy()

    u = e_theta / r
    t = math.tanh(ar)
    phi = (t / alpha) * u
    u_dot_w = float(np.dot(u, omega_err))
    sech2 = 1.0 - t * t
    perp_scale = t / ar
    phi_dot = sech2 * u_dot_w * u + perp_scale * (omega_err - u_dot_w * u)
    return phi, phi_dot


class AdaptiveSlidingModeFTC:
    """Arm A8_aftc: Adaptive Sliding-Mode Fault-Tolerant Controller."""

    def __init__(
        self,
        sc_config: SpacecraftConfig,
        cfg: AFTCConfig | None = None,
        alloc_config: AllocationConfig | None = None,
        *,
        name: str = "A8_aftc",
    ) -> None:
        self.sc_cfg = sc_config
        self.cfg = AFTCConfig() if cfg is None else cfg
        self._name = name
        self.inertia = sc_config.inertia_matrix_kg_m2.copy()
        self.a_rw = sc_config.reaction_wheels.axis_matrix_body.copy()
        self.rw_rotor_j = float(sc_config.reaction_wheels.rotor_inertia_kg_m2)
        self.rw_tau_lim = float(sc_config.reaction_wheels.torque_limit_nominal_nm)
        self._max_tau_req = (
            3.0 * self.rw_tau_lim
            if self.cfg.max_torque_request_nm is None
            else float(self.cfg.max_torque_request_nm)
        )
        self._k_s = self.cfg.k_s_scale * self.inertia
        self._d_lim = float(self.cfg.d_hat_limit_frac * self.rw_tau_lim)
        self.allocator = ActuatorAllocator(
            sc_config,
            _default_aftc_alloc_config() if alloc_config is None else alloc_config,
        )
        self._d_hat = np.zeros(3, dtype=np.float64)
        self._kappa = np.full(3, float(self.cfg.kappa_init_nm), dtype=np.float64)
        self._sat_mask = np.zeros(3, dtype=bool)
        self._underactuated_count = 0
        self._underactuated_clear_count = 0
        self._underactuated_axis_latched: FloatArray | None = None
        self.reset()

    @property
    def name(self) -> str:
        return self._name

    def reset(self) -> None:
        self._d_hat = np.zeros(3, dtype=np.float64)
        self._kappa = np.full(3, float(self.cfg.kappa_init_nm), dtype=np.float64)
        self._sat_mask = np.zeros(3, dtype=bool)
        self._underactuated_count = 0
        self._underactuated_clear_count = 0
        self._underactuated_axis_latched = None

    def compute_base_torque(
        self,
        *,
        estimator_out: EstimatorOutput,
        reference: ReferenceState,
        capability: ActuatorCapabilityState,
        measurement: SensorMeasurement,
        dt_s: float,
    ) -> tuple[FloatArray, dict[str, float], FloatArray | None, FloatArray]:
        """Compute bounded adaptive sliding-mode torque command `tau_base` before allocation."""
        dt = max(float(dt_s), 1e-4)
        wheel_h_est = self.rw_rotor_j * np.asarray(measurement.rw_speed_rad_s, dtype=np.float64)
        att_err = compute_attitude_error(
            estimator_out.q_ib_est,
            estimator_out.omega_body_est_rad_s,
            reference,
        )

        # Observability gain conditioning matching A3 under star-tracker dropouts
        gamma_obs = (
            float(np.clip(estimator_out.gamma_obs, 0.0, 1.0)) if estimator_out.valid else 0.0
        )
        lam_eff = self.cfg.lambda_smc * float(np.clip(0.45 + 0.55 * gamma_obs, 0.45, 1.0))
        ks_scale_eff = float(np.clip(0.85 + 0.15 * gamma_obs, 0.85, 1.0))

        phi, phi_dot = _saturated_attitude_and_rate(
            att_err.rotvec_rad,
            att_err.omega_err_body_rad_s,
            lam_eff,
            self.cfg.max_slew_rate_rad_s,
        )
        s = att_err.omega_err_body_rad_s + lam_eff * phi

        allow_fallback = (
            self.allocator.cfg.capability_aware and self.allocator.cfg.underactuated_mtq_fallback
        )
        detected_axis = (
            detect_underactuated_axis(
                self.a_rw,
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

        phi_s = max(float(self.cfg.boundary_layer_rad_s), 1e-5)
        tanh_s = np.tanh(s / phi_s)

        if estimator_out.valid and gamma_obs >= self.cfg.min_gamma_obs_for_adapt:
            s_eff = np.where(self._sat_mask, 0.0, s)
            if dead_axis is not None:
                s_eff = s_eff - float(np.dot(s_eff, dead_axis)) * dead_axis
            dd_hat = self.cfg.gamma_d * s_eff - self.cfg.sigma_d * self._d_hat
            self._d_hat = np.clip(self._d_hat + dd_hat * dt, -self._d_lim, self._d_lim)

            dkappa = self.cfg.gamma_kappa * (
                np.abs(s_eff) * np.tanh(np.abs(s_eff) / phi_s)
                - self.cfg.sigma_kappa * (self._kappa - self.cfg.kappa_init_nm)
            )
            self._kappa = np.clip(
                self._kappa + dkappa * dt,
                self.cfg.kappa_init_nm,
                self.cfg.kappa_max_nm,
            )
        else:
            leak = float(np.exp(-0.2 * dt))
            self._d_hat = self._d_hat * leak
            self._kappa = self.cfg.kappa_init_nm + (self._kappa - self.cfg.kappa_init_nm) * leak

        w_est = estimator_out.omega_body_est_rad_s
        h_tot_est = self.inertia @ w_est + self.a_rw @ wheel_h_est
        tau_ff = np.cross(w_est, h_tot_est)

        if dead_axis is not None:
            d_eff = self._d_hat - float(np.dot(self._d_hat, dead_axis)) * dead_axis
            sw_eff = self._kappa * tanh_s
            sw_eff = sw_eff - float(np.dot(sw_eff, dead_axis)) * dead_axis
        else:
            d_eff = self._d_hat
            sw_eff = self._kappa * tanh_s

        tau_base = (
            tau_ff
            - self.inertia @ (lam_eff * phi_dot)
            - (ks_scale_eff * (self._k_s @ s))
            - d_eff
            - sw_eff
        )

        if dead_axis is not None:
            tau_base = apply_underactuated_magnetic_axis_law(
                self.sc_cfg,
                att_err.rotvec_rad,
                att_err.omega_err_body_rad_s,
                w_est,
                wheel_h_est,
                tau_base,
                dead_axis,
            )

        tau_norm = float(np.linalg.norm(tau_base))
        if tau_norm > self._max_tau_req:
            tau_base = tau_base * (self._max_tau_req / tau_norm)

        base_diag: dict[str, float] = {
            "geodesic_err_rad": att_err.geodesic_angle_rad,
            "rate_err_norm_rad_s": float(np.linalg.norm(att_err.omega_err_body_rad_s)),
            "tau_base_norm_nm": float(np.linalg.norm(tau_base)),
            "smc_s_norm": float(np.linalg.norm(s)),
            "aftc_d_hat_norm_nm": float(np.linalg.norm(self._d_hat)),
            "aftc_kappa_mean_nm": float(np.mean(self._kappa)),
        }
        return tau_base, base_diag, dead_axis, self._d_hat.copy()

    def update_saturation_mask(self, tau_request: FloatArray, tau_allocated: FloatArray) -> None:
        """Update per-axis conditional-adaptation freeze mask from realized torque shortfall."""
        self._sat_mask = np.abs(tau_request - tau_allocated) > 0.01 * self.rw_tau_lim

    def compute(
        self,
        *,
        estimator_out: EstimatorOutput,
        reference: ReferenceState,
        capability: ActuatorCapabilityState,
        measurement: SensorMeasurement,
        dt_s: float,
    ) -> ControlStepOutput:
        wheel_h_est = self.rw_rotor_j * np.asarray(measurement.rw_speed_rad_s, dtype=np.float64)
        tau_base, base_diag, dead_axis, _ = self.compute_base_torque(
            estimator_out=estimator_out,
            reference=reference,
            capability=capability,
            measurement=measurement,
            dt_s=dt_s,
        )

        b_meas = measurement.mag_body_t if measurement.mag_valid else np.zeros(3, dtype=np.float64)
        alloc = self.allocator.allocate(
            tau_base,
            wheel_momentum_nms=wheel_h_est,
            b_field_body_t=b_meas,
            capability=capability,
            dead_axis_override=dead_axis,
            use_underactuated=(dead_axis is not None),
        )
        self.update_saturation_mask(tau_base, alloc.tau_total_allocated_nm)

        cmd = ActuatorCommand(
            rw_torque_cmd_nm=alloc.rw_torque_cmd_nm,
            mtq_dipole_cmd_am2=alloc.mtq_dipole_cmd_am2,
            tau_request_nm=alloc.tau_request_nm,
            tau_allocated_nm=alloc.tau_total_allocated_nm,
        )
        gate_disabled = GateDecision(
            rho=0.0,
            alpha=0.0,
            directional_gain_xyz=np.zeros(3, dtype=np.float64),
            tau_rl_raw_nm=np.zeros(3, dtype=np.float64),
            tau_rl_gated_nm=np.zeros(3, dtype=np.float64),
            rl_enabled=False,
            rejected_reason="classical_baseline_no_rl",
            mode=SupervisorMode.M0_NOMINAL,
        )
        return ControlStepOutput(
            command=cmd,
            tau_base_nm=tau_base,
            gate_decision=gate_disabled,
            mode=SupervisorMode.M0_NOMINAL,
            diagnostics={
                **base_diag,
                "infeasible_torque_norm_nm": float(np.linalg.norm(alloc.infeasible_residual_nm)),
                "rw_saturated": alloc.rw_saturated,
                "mtq_saturated": alloc.mtq_saturated,
            },
        )
