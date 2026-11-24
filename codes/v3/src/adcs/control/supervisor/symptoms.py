"""B2 — Fault-symptom extractor built strictly from measurable onboard signals.

Produces a normalized 12-dim fault-symptom vector `s` without leaking ground-truth fault labels
(CONTROL_ARCHITECTURE.md §6).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

from adcs.interfaces.types import (
    ActuatorCapabilityState,
    ActuatorCommand,
    EstimatorOutput,
    FloatArray,
    SensorMeasurement,
)
from adcs.utils.config import SpacecraftConfig
from adcs.utils.quaternion import quat_rotate_vec, quat_rotate_vec_inv


@dataclass(frozen=True)
class SymptomSummary:
    """Normalized fault symptom vector and named scalar diagnostics."""

    vector: FloatArray  # shape (12,)
    torque_residual_xyz_norm: FloatArray  # shape (3,)
    max_torque_residual_norm: float
    momentum_utilization_xyz: FloatArray  # shape (3,)
    degradation_indicator: float
    authority_deficit_norm: float = 0.0
    wall_blocked_deficit_norm: float = 0.0
    min_signed_torque_margin_norm: float = 1.0
    min_signed_mom_margin_norm: float = 1.0
    min_nominal_rw_sv: float = 1.0
    infeasibility_score: float = 0.0


class FaultSymptomExtractor:
    """Computes temporally smoothed onboard fault symptoms (B2)."""

    def __init__(self, sc_config: SpacecraftConfig, ema_alpha: float = 0.25) -> None:
        self.tau_lim = sc_config.reaction_wheels.torque_limit_nominal_nm
        self.h_lim = sc_config.reaction_wheels.effective_momentum_limit_nms
        self.rotor_j = sc_config.reaction_wheels.rotor_inertia_kg_m2
        self.tau_c = float(sc_config.reaction_wheels.time_constant_s)
        self.n_rw = sc_config.reaction_wheels.count
        self.a_rw = sc_config.reaction_wheels.axis_matrix_body.copy()
        self.inertia = sc_config.inertia_matrix_kg_m2.copy()
        self._a_rw_pinv = np.linalg.pinv(self.a_rw)
        self.ema_alpha = float(ema_alpha)
        self.reset()

    def reset(self) -> None:
        self._prev_rw_speed: FloatArray | None = None
        self._resid_ema = np.zeros(3, dtype=np.float64)
        self._expected_tau_rw = np.zeros(self.n_rw, dtype=np.float64)
        self._deficit_ema = 0.0
        self._wall_deficit_ema = 0.0
        self._dist_ema = np.zeros(3, dtype=np.float64)
        self._h_tot_hist: deque[tuple[float, FloatArray]] = deque(maxlen=65)
        self._h_dot_ext_ema = np.zeros(self.n_rw, dtype=np.float64)
        self._infeas_score_ema = 0.0

    def update(
        self,
        *,
        att_err_rad: float,
        rate_err_norm_rad_s: float,
        estimator_out: EstimatorOutput,
        capability: ActuatorCapabilityState,
        measurement: SensorMeasurement,
        last_command: ActuatorCommand | None,
        dt_s: float,
        disturbance_est_nm: FloatArray | None = None,
    ) -> SymptomSummary:
        dt = max(float(dt_s), 1e-4)
        # 1. Lagged, bias/effectiveness-compensated RW torque vs. tachometer-inferred body torque
        rw_speeds = np.asarray(measurement.rw_speed_rad_s, dtype=np.float64)
        if (
            last_command is not None
            and self._prev_rw_speed is not None
            and all(measurement.rw_speed_valid)
            and np.all(np.isfinite(rw_speeds))
        ):
            u_cmd = np.clip(last_command.rw_torque_cmd_nm, -self.tau_lim, self.tau_lim)
            if capability.valid and len(capability.wheels) == self.n_rw:
                u_exp_target = np.array(
                    [
                        wcap.effectiveness_nom * float(u_cmd[i]) + wcap.bias_est_nm
                        for i, wcap in enumerate(capability.wheels)
                    ],
                    dtype=np.float64,
                )
            else:
                u_exp_target = u_cmd.astype(np.float64, copy=False)

            if self.tau_c > 1e-6:
                decay = float(np.exp(-dt / self.tau_c))
                u_exp_avg = u_exp_target + (self._expected_tau_rw - u_exp_target) * (
                    self.tau_c / dt
                ) * (1.0 - decay)
                self._expected_tau_rw = (
                    u_exp_target + (self._expected_tau_rw - u_exp_target) * decay
                )
            else:
                u_exp_avg = u_exp_target
                self._expected_tau_rw = u_exp_target.copy()

            tau_expected_body = self.a_rw @ u_exp_avg
            tau_meas_rw = -self.rotor_j * (rw_speeds - self._prev_rw_speed) / dt
            tau_meas_body = self.a_rw @ tau_meas_rw
            resid_norm = np.abs(tau_expected_body - tau_meas_body) / max(self.tau_lim, 1e-6)
            self._resid_ema = (1.0 - self.ema_alpha) * self._resid_ema + self.ema_alpha * np.clip(
                resid_norm, 0.0, 2.0
            )
        if all(measurement.rw_speed_valid) and np.all(np.isfinite(rw_speeds)):
            self._prev_rw_speed = rw_speeds.copy()

        if last_command is not None:
            def_inst = float(
                np.linalg.norm(last_command.tau_request_nm - last_command.tau_allocated_nm)
            ) / max(self.tau_lim, 1e-6)
            if np.isfinite(def_inst):
                self._deficit_ema = (
                    1.0 - self.ema_alpha
                ) * self._deficit_ema + self.ema_alpha * min(def_inst, 3.0)

        # 2. Wheel momentum utilization projected onto 3 body axes (N-wheel general)
        h_est = self.rotor_j * rw_speeds
        h_axis_max = np.maximum(np.sum(np.abs(self.a_rw), axis=1) * self.h_lim, 1e-6)
        h_util = np.clip(np.abs(self.a_rw @ h_est) / h_axis_max, 0.0, 1.0)

        # 3. Attitude, rate, innovation, observability, and capability deficits
        att_s = float(np.clip(att_err_rad / 0.35, 0.0, 2.0))
        rate_s = float(np.clip(rate_err_norm_rad_s / 0.05, 0.0, 2.0))
        innov_s = float(np.clip(estimator_out.diagnostics.get("innov_ema", 0.0) / 10.0, 0.0, 2.0))
        obs_def = float(np.clip(1.0 - estimator_out.gamma_obs, 0.0, 1.0))
        cap_unc = float(np.clip(1.0 - capability.confidence, 0.0, 1.0))
        min_margin = float(np.min(capability.directional_margin_xyz)) if capability.valid else 0.0
        dir_def = float(np.clip(1.0 - min_margin, 0.0, 1.0))

        vec = np.array(
            [
                self._resid_ema[0],
                self._resid_ema[1],
                self._resid_ema[2],
                h_util[0],
                h_util[1],
                h_util[2],
                att_s,
                rate_s,
                innov_s,
                obs_def,
                cap_unc,
                dir_def,
            ],
            dtype=np.float64,
        )
        # Sanitize any non-finite input into conservative worst-case symptom values
        vec = np.where(np.isfinite(vec), vec, 2.0)

        if (
            disturbance_est_nm is not None
            and estimator_out.valid
            and estimator_out.gamma_obs >= 0.5
            and np.all(np.isfinite(disturbance_est_nm))
        ):
            self._dist_ema = 0.94 * self._dist_ema + 0.06 * np.asarray(
                disturbance_est_nm, dtype=np.float64
            )

        tau_lim_safe = max(self.tau_lim, 1e-9)
        if capability.valid and len(capability.wheels) >= self.n_rw:
            eff_nom = np.array(
                [
                    float(np.clip(w.effectiveness_nom, 0.0, 1.0)) if w.valid else 0.0
                    for w in capability.wheels[: self.n_rw]
                ],
                dtype=np.float64,
            )
            b_nom = self.a_rw * eff_nom[np.newaxis, :]
            svals = np.linalg.svd(b_nom, compute_uv=False)
            min_nominal_rw_sv = float(svals[-1]) if (self.n_rw >= 3 and len(svals) >= 3) else 0.0
        else:
            min_nominal_rw_sv = 0.0

        include_dist = bool(0.025 < att_err_rad < 0.35 and rate_err_norm_rad_s < 0.06)
        mtq_caps: list[float] = []
        if capability.valid and len(capability.wheels) > 0:
            axis_margins: list[float] = []
            for wcap in capability.wheels:
                if not wcap.valid:
                    axis_margins.append(-1.0)
                    mtq_caps.append(0.0)
                    continue
                a_i = np.asarray(wcap.axis_body, dtype=np.float64)
                mtq_i = sum(
                    abs(float(np.dot(mcap.instantaneous_torque_vector_nm, a_i)))
                    for mcap in capability.mtqs
                    if mcap.valid
                )
                mtq_caps.append(mtq_i)
                tau_nom_i = self.tau_lim * float(np.clip(wcap.effectiveness_nom, 0.0, 1.0))
                d_i = float(np.dot(self._dist_ema, a_i)) if include_dist else 0.0
                load_i = float(wcap.bias_est_nm) + d_i
                margin_i = tau_nom_i - abs(load_i) + mtq_i
                axis_margins.append(margin_i / tau_lim_safe)
            min_signed_torque_margin_norm = float(np.clip(min(axis_margins), -1.0, 1.0))
        else:
            mtq_caps = [0.0] * self.n_rw
            min_signed_torque_margin_norm = -1.0

        h_lim_safe = max(self.h_lim, 1e-9)
        h_now = self.rotor_j * rw_speeds
        rw_all_valid = bool(all(measurement.rw_speed_valid) and np.all(np.isfinite(h_now)))
        est_ok = bool(
            rw_all_valid
            and estimator_out.valid
            and estimator_out.gamma_obs >= 0.70
            and np.all(np.isfinite(estimator_out.q_ib_est))
            and np.all(np.isfinite(estimator_out.omega_body_est_rad_s))
        )
        if est_ok:
            h_tot_b = self.inertia @ estimator_out.omega_body_est_rad_s + self.a_rw @ h_now
            h_tot_i = quat_rotate_vec(estimator_out.q_ib_est, h_tot_b)
            t_now = float(estimator_out.time_s)
            if self._h_tot_hist and (t_now - self._h_tot_hist[-1][0]) > 2.0:
                self._h_tot_hist.clear()
            self._h_tot_hist.append((t_now, h_tot_i))
            while len(self._h_tot_hist) > 2 and (t_now - self._h_tot_hist[1][0]) >= 10.0:
                self._h_tot_hist.popleft()
            span_s = t_now - self._h_tot_hist[0][0]
            if span_s >= 8.0 and att_err_rad < 0.35 and rate_err_norm_rad_s < 0.04:
                tau_ext_i = (h_tot_i - self._h_tot_hist[0][1]) / span_s
                tau_ext_b = quat_rotate_vec_inv(estimator_out.q_ib_est, tau_ext_i)
                h_dot_ext_rw = self._a_rw_pinv @ tau_ext_b
                self._h_dot_ext_ema = 0.85 * self._h_dot_ext_ema + 0.15 * h_dot_ext_rw
            else:
                self._h_dot_ext_ema = 0.95 * self._h_dot_ext_ema
        else:
            self._h_tot_hist.clear()
            self._h_dot_ext_ema = 0.95 * self._h_dot_ext_ema

        if rw_all_valid:
            m_moms: list[float] = []
            for i in range(self.n_rw):
                h_i = float(h_now[i])
                sign_h = 1.0 if h_i >= 0.0 else -1.0
                mtq_i = mtq_caps[i] if i < len(mtq_caps) else 0.0
                drift_out = max(
                    0.0, sign_h * float(self._h_dot_ext_ema[i]) - max(mtq_i, 0.002)
                )
                h_proj = abs(h_i) + drift_out * 35.0
                m_moms.append((self.h_lim - h_proj) / h_lim_safe)
            min_signed_mom_margin_norm = float(np.clip(min(m_moms), -1.0, 1.0))
        else:
            min_signed_mom_margin_norm = -1.0

        wall_def_inst = 0.0
        if last_command is not None and capability.valid and len(capability.wheels) > 0:
            for wcap in capability.wheels:
                h_i = float(wcap.current_momentum_nms)
                if abs(h_i) >= 0.96 * self.h_lim:
                    a_i = np.asarray(wcap.axis_body, dtype=np.float64)
                    req_i = float(np.dot(last_command.tau_request_nm, a_i))
                    alloc_i = float(np.dot(last_command.tau_allocated_nm, a_i))
                    if h_i > 0.0 and req_i < -0.004:
                        wall_def_inst = max(
                            wall_def_inst, max(0.0, alloc_i - req_i) / tau_lim_safe
                        )
                    elif h_i < 0.0 and req_i > 0.004:
                        wall_def_inst = max(
                            wall_def_inst, max(0.0, req_i - alloc_i) / tau_lim_safe
                        )
        if np.isfinite(wall_def_inst):
            self._wall_deficit_ema = (1.0 - self.ema_alpha) * self._wall_deficit_ema + (
                self.ema_alpha * min(wall_def_inst, 3.0)
            )

        m_comb = min(min_signed_torque_margin_norm, min_signed_mom_margin_norm)
        s_comb = float(np.clip((0.20 - m_comb) / 0.35, 0.0, 1.0))
        s_sv = float(np.clip((0.12 - min_nominal_rw_sv) / 0.08, 0.0, 1.0))
        s_wall = float(np.clip(self._wall_deficit_ema / 0.25, 0.0, 1.0))
        raw_infeas = float(np.clip(max(s_comb, s_sv, 0.65 * s_wall), 0.0, 1.0))
        self._infeas_score_ema = 0.96 * self._infeas_score_ema + 0.04 * raw_infeas
        infeas_score = float(np.clip(self._infeas_score_ema, 0.0, 1.0))

        max_res = float(np.max(self._resid_ema))
        deg_ind = max(dir_def, max_res)
        return SymptomSummary(
            vector=vec,
            torque_residual_xyz_norm=self._resid_ema.copy(),
            max_torque_residual_norm=max_res,
            momentum_utilization_xyz=h_util,
            degradation_indicator=deg_ind,
            authority_deficit_norm=self._deficit_ema,
            wall_blocked_deficit_norm=self._wall_deficit_ema,
            min_signed_torque_margin_norm=min_signed_torque_margin_norm,
            min_signed_mom_margin_norm=min_signed_mom_margin_norm,
            min_nominal_rw_sv=min_nominal_rw_sv,
            infeasibility_score=infeas_score,
        )
