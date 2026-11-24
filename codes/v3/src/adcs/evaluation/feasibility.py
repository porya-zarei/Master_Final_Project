"""Trajectory-independent physical feasibility oracle for fault-tolerant ADCS evaluation (V3-P3).

Separates physical mission impossibility (authority loss, uncompensable stuck torque / bias,
or unavoidable wheel momentum wall saturation) from closed-loop controller failures without
ever running any feedback controller or depending on a closed-loop state trajectory.

Implements:
1. Analytic physical torque-polytope + MTQ (perp B) support margin along the Keplerian/IGRF-14
   reference orbit, plus signed wheel momentum impulse budget vs MTQ unloading capacity and
   time-averaged effective reaction-wheel rank.
2. Finite-horizon best-case trajectory-optimization check (sparse linear program via HiGHS)
   verifying existence of admissible control inputs obeying box limits and momentum bounds.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray
from scipy import sparse
from scipy.optimize import linprog

from adcs.dynamics.disturbances import (
    gravity_gradient_torque_body,
    residual_magnetic_dipole_torque_body,
)
from adcs.dynamics.magnetic_field import GeomagneticFieldModel, load_shc_coefficients
from adcs.dynamics.orbit import KeplerianOrbit, compute_lvlh_reference
from adcs.evaluation.metrics import SuccessCriteria
from adcs.faults.catalog import FaultInjector, ScenarioSpec
from adcs.interfaces.types import FloatArray
from adcs.utils.config import SpacecraftConfig
from adcs.utils.quaternion import (
    quat_from_axis_angle,
    quat_from_rotvec,
    quat_multiply,
    quat_rotate_vec,
)
from adcs.utils.seeding import EpisodeSeedBundle, SeedManager

IntArray = NDArray[np.int64]
FeasibilityLabel = Literal["controllable", "boundary", "infeasible"]


def _build_unit_sphere_directions() -> FloatArray:
    """Deterministic 26 unit vectors (cardinal, face diagonals, octant diagonals) in R^3."""
    dirs: list[list[float]] = []
    for ix in (-1, 0, 1):
        for iy in (-1, 0, 1):
            for iz in (-1, 0, 1):
                if ix == 0 and iy == 0 and iz == 0:
                    continue
                v = np.array([float(ix), float(iy), float(iz)], dtype=np.float64)
                dirs.append((v / float(np.linalg.norm(v))).tolist())
    return np.asarray(dirs, dtype=np.float64)


_UNIT_DIRS_26 = _build_unit_sphere_directions()


@dataclass(frozen=True)
class FeasibilityOracleConfig:
    """Hyperparameters governing the trajectory-independent physical feasibility oracle."""

    dt_oracle_s: float = 1.0
    boundary_band: float = 0.05
    torque_norm_floor_nm: float = 0.015  # 10% of nominal 0.15 N*m RW box limit
    slew_demand_factor: float = 4.0  # Bang-bang 4*J*theta/T^2 acceleration term
    rw_rank_sv_thresh: float = 0.05
    infeas_persist_s: float = 3.0
    lp_dt_s: float = 1.0
    lp_slack_tol: float = 1e-4


@dataclass(frozen=True)
class TrajectoryOptResult:
    """Best-case finite-horizon linear-program feasibility validation summary."""

    lp_status: int
    lp_success: bool
    feasible_initial_recovery: bool
    feasible_post_fault_hold: bool
    min_slack_initial: float
    min_slack_post_fault: float
    combined_feasible: bool
    solve_time_ms: float


@dataclass(frozen=True)
class FeasibilityReport:
    """Immutable trajectory-independent feasibility assessment for a (scenario, seed) pair."""

    scenario_id: str
    seed: int
    label: FeasibilityLabel
    margin: float
    torque_margin: float
    momentum_margin: float
    time_avg_rw_rank: float
    min_rw_rank: int
    oracle_infeas_onset_s: float | None
    times_s: FloatArray
    torque_margin_trace: FloatArray
    momentum_margin_trace: FloatArray
    combined_margin_trace: FloatArray
    rw_rank_trace: IntArray
    boundary_band: float
    traj_opt: TrajectoryOptResult | None = None

    def margin_at(self, time_s: float) -> float:
        """Interpolate signed oracle margin at arbitrary simulation time `time_s`."""
        return float(np.interp(float(time_s), self.times_s, self.combined_margin_trace))


def _label_from_margin(margin: float, boundary_band: float) -> FeasibilityLabel:
    if margin > boundary_band:
        return "controllable"
    if margin < -boundary_band:
        return "infeasible"
    return "boundary"


class PhysicalFeasibilityOracle:
    """Computes physical controllability margins and best-case LP checks off-trajectory."""

    def __init__(
        self,
        sc_config: SpacecraftConfig,
        config: FeasibilityOracleConfig | None = None,
        criteria: SuccessCriteria | None = None,
    ) -> None:
        self.sc_cfg = sc_config
        self.cfg = FeasibilityOracleConfig() if config is None else config
        self.criteria = SuccessCriteria() if criteria is None else criteria
        self.orbit = KeplerianOrbit(sc_config.orbit)
        coeffs = (
            load_shc_coefficients(sc_config.magnetic_field.coefficient_file)
            if sc_config.magnetic_field.coefficient_file
            else None
        )
        self.mag_model = GeomagneticFieldModel(coefficients=coeffs, gmst_initial_rad=0.0)
        self._a_rw = sc_config.reaction_wheels.axis_matrix_body.copy()
        self._a_rw_pinv = np.linalg.pinv(self._a_rw)
        self._a_mtq = sc_config.magnetorquers.axis_matrix_body.copy()

    def _reconstruct_initial_conditions(
        self,
        scenario: ScenarioSpec,
        seed: int,
    ) -> tuple[float, FloatArray, FloatArray, FloatArray, FloatArray]:
        """Reconstruct paired (nu0, theta0_rad, omega_err0, h0) identically to EpisodeRunner."""
        seeds = EpisodeSeedBundle.from_episode_seed(seed)
        init_rng = SeedManager(seeds.initial_state_seed).spawn_rng("init")
        nu0 = float(init_rng.uniform(0.0, 360.0))

        orb0 = self.orbit.state_at(0.0, true_anomaly_deg_init=nu0)
        ref0, _ = compute_lvlh_reference(0.0, orb0.position_eci_m, orb0.velocity_eci_m_s)

        axis = init_rng.normal(size=3)
        axis = axis / max(float(np.linalg.norm(axis)), 1e-9)
        theta_init_rad = float(np.deg2rad(scenario.initial_attitude_err_deg))
        theta_vec0 = axis * theta_init_rad
        q_pert = quat_from_axis_angle(axis, theta_init_rad)
        q_init = quat_multiply(ref0.q_ir, q_pert)

        w_dir = init_rng.normal(size=3)
        w_dir = w_dir / max(float(np.linalg.norm(w_dir)), 1e-9)
        omega_err0 = w_dir * float(scenario.initial_rate_err_rad_s)
        n_rw = self.sc_cfg.reaction_wheels.count
        h_raw_init = np.asarray(scenario.initial_wheel_momentum_nms, dtype=np.float64)
        if h_raw_init.shape != (n_rw,):
            if np.all(h_raw_init == 0.0):
                h_init = np.zeros(n_rw, dtype=np.float64)
            else:
                raise ValueError(
                    f"initial_wheel_momentum_nms length {len(h_raw_init)} != n_rw {n_rw}"
                )
        else:
            h_init = h_raw_init
        h_lim = self.sc_cfg.reaction_wheels.effective_momentum_limit_nms
        h_init = np.clip(h_init, -h_lim, h_lim)
        return nu0, q_init, theta_vec0, omega_err0, h_init

    def _step_actuator_intervals(
        self,
        scenario: ScenarioSpec,
        injector: FaultInjector,
        inertia_true: FloatArray,
        nu0: float,
        t_s: float,
    ) -> dict[str, Any]:
        """Compute trajectory-independent torque intervals, MTQ vectors, and disturbances at t_s."""
        orb = self.orbit.state_at(t_s, true_anomaly_deg_init=nu0)
        ref, _ = compute_lvlh_reference(t_s, orb.position_eci_m, orb.velocity_eci_m_s)
        b_ref = self.mag_model.field_body_t(orb.position_eci_m, ref.q_ir, t_s)
        act_faults, _ = injector.evaluate(t_s)

        tau_ext = np.zeros(3, dtype=np.float64)
        if self.sc_cfg.disturbances.gravity_gradient_enabled:
            tau_ext = tau_ext + gravity_gradient_torque_body(
                orb.position_eci_m, ref.q_ir, inertia_true, self.orbit.mu
            )
        m_res = np.asarray(scenario.residual_dipole_am2, dtype=np.float64)
        if self.sc_cfg.disturbances.residual_magnetic_dipole_enabled and np.any(m_res != 0.0):
            tau_ext = tau_ext + residual_magnetic_dipole_torque_body(m_res, b_ref)
        if np.any(act_faults.extra_disturbance_body_nm != 0.0):
            tau_ext = tau_ext + act_faults.extra_disturbance_body_nm

        r_mag = float(np.linalg.norm(orb.position_eci_m))
        eigvals = np.linalg.eigvalsh(inertia_true)
        theta_env_rad = float(np.deg2rad(self.criteria.theta_success_deg))
        gg_env_bound = 0.0
        if self.sc_cfg.disturbances.gravity_gradient_enabled and r_mag > 1e5:
            gg_env_bound = (
                3.0
                * self.orbit.mu
                / (r_mag**3)
                * float(eigvals[-1] - eigvals[0])
                * float(np.sin(2.0 * theta_env_rad))
            )

        n_rw = self.sc_cfg.reaction_wheels.count
        tau_lim = self.sc_cfg.reaction_wheels.torque_limit_nominal_nm
        rw_f = act_faults.rw
        c_rw = np.zeros(n_rw, dtype=np.float64)
        r_rw = np.zeros(n_rw, dtype=np.float64)
        fric_rw = np.zeros(n_rw, dtype=np.float64)
        active_eff = np.zeros(n_rw, dtype=np.float64)
        forced_dh_dot_rw = np.zeros(n_rw, dtype=np.float64)

        for i in range(n_rw):
            if rw_f.locked[i]:
                c_rw[i] = 0.0
                r_rw[i] = 0.0
                fric_rw[i] = 0.0
                active_eff[i] = 0.0
                forced_dh_dot_rw[i] = 0.0
            elif (stuck_val := rw_f.stuck_torque_nm[i]) is not None:
                u_s = float(np.clip(stuck_val, -tau_lim, tau_lim))
                val = float(
                    np.clip(
                        rw_f.effectiveness[i] * u_s + rw_f.torque_bias_nm[i],
                        -tau_lim,
                        tau_lim,
                    )
                )
                c_rw[i] = val
                r_rw[i] = 0.0
                fric_rw[i] = 0.0
                active_eff[i] = 0.0
                # Reaction torque on body is +val, so dh_i/dt = -val directly on stuck wheel i
                forced_dh_dot_rw[i] = -val
            else:
                eff_i = float(rw_f.effectiveness[i])
                bias_i = float(rw_f.torque_bias_nm[i])
                lo_i = float(np.clip(-eff_i * tau_lim + bias_i, -tau_lim, tau_lim))
                hi_i = float(np.clip(eff_i * tau_lim + bias_i, -tau_lim, tau_lim))
                if lo_i > hi_i:
                    lo_i, hi_i = hi_i, lo_i
                c_rw[i] = 0.5 * (lo_i + hi_i)
                r_rw[i] = 0.5 * (hi_i - lo_i)
                fric_rw[i] = float(rw_f.coulomb_nm[i]) + float(rw_f.stiction_band_nm[i])
                active_eff[i] = eff_i
                forced_dh_dot_rw[i] = 0.0

        m_mtq = self.sc_cfg.magnetorquers.count
        mtq_f = act_faults.mtq
        mtq_lims = self.sc_cfg.magnetorquers.dipole_command_limits_am2
        c_mtq = np.zeros(m_mtq, dtype=np.float64)
        r_mtq = np.zeros(m_mtq, dtype=np.float64)
        g_mtq = np.zeros((3, m_mtq), dtype=np.float64)

        for j in range(m_mtq):
            g_mtq[:, j] = np.cross(self._a_mtq[:, j], b_ref)
            if mtq_f.dropout[j]:
                c_mtq[j] = 0.0
                r_mtq[j] = 0.0
            else:
                lo_m, hi_m = float(mtq_lims[j, 0]), float(mtq_lims[j, 1])
                scale_j = float(mtq_f.effectiveness[j]) * float(mtq_f.polarity[j])
                bias_j = float(mtq_f.dipole_bias_am2[j])
                v1 = float(np.clip(scale_j * lo_m + bias_j, lo_m, hi_m))
                v2 = float(np.clip(scale_j * hi_m + bias_j, lo_m, hi_m))
                lo_eff, hi_eff = min(v1, v2), max(v1, v2)
                c_mtq[j] = 0.5 * (lo_eff + hi_eff)
                r_mtq[j] = 0.5 * (hi_eff - lo_eff)

        return {
            "tau_ext": tau_ext,
            "gg_env_bound": gg_env_bound,
            "c_rw": c_rw,
            "r_rw": r_rw,
            "fric_rw": fric_rw,
            "active_eff": active_eff,
            "forced_dh_dot_rw": forced_dh_dot_rw,
            "c_mtq": c_mtq,
            "r_mtq": r_mtq,
            "g_mtq": g_mtq,
        }

    def evaluate(
        self,
        scenario: ScenarioSpec,
        *,
        seed: int = 0,
        run_trajectory_opt: bool = False,
    ) -> FeasibilityReport:
        """Compute trajectory-independent physical feasibility report for (scenario, seed)."""
        inertia_true = self.sc_cfg.inertia_matrix_kg_m2 * np.diag(scenario.inertia_scale_xyz)
        nu0, _, theta_vec0, omega_err0, h_init = self._reconstruct_initial_conditions(
            scenario, seed
        )
        injector = FaultInjector(self.sc_cfg, scenario.events)

        dt = float(self.cfg.dt_oracle_s)
        n_grid = max(2, int(round(scenario.duration_s / dt)) + 1)
        times_s = np.linspace(0.0, float(scenario.duration_s), n_grid, dtype=np.float64)

        m_torque_trace = np.zeros(n_grid, dtype=np.float64)
        rw_rank_trace = np.zeros(n_grid, dtype=np.int64)
        tau_ext_trace = np.zeros((n_grid, 3), dtype=np.float64)
        forced_dh_dot_trace = np.zeros(
            (n_grid, self.sc_cfg.reaction_wheels.count), dtype=np.float64
        )
        mtq_unload_rate_trace = np.zeros(
            (n_grid, self.sc_cfg.reaction_wheels.count), dtype=np.float64
        )

        theta_env_rad = float(np.deg2rad(self.criteria.theta_success_deg))
        omega_env = float(self.criteria.omega_success_rad_s)
        t_rec = float(self.criteria.recovery_deadline_s)
        j_dirs = np.einsum("ki,ij,kj->k", _UNIT_DIRS_26, inertia_true, _UNIT_DIRS_26)
        tau_req_dirs = np.maximum(
            self.cfg.slew_demand_factor * j_dirs * theta_env_rad / (t_rec**2),
            j_dirs * omega_env / t_rec,
        )

        abs_v_a_rw = np.abs(_UNIT_DIRS_26 @ self._a_rw)  # (26, n_rw)
        a_rw_t_abs_g_base = np.abs(self._a_rw.T)  # (n_rw, 3)

        for k in range(n_grid):
            info = self._step_actuator_intervals(scenario, injector, inertia_true, nu0, times_s[k])
            tau_ext = info["tau_ext"]
            c_rw = info["c_rw"]
            r_rw = info["r_rw"]
            fric_rw = info["fric_rw"]
            active_eff = info["active_eff"]
            c_mtq = info["c_mtq"]
            r_mtq = info["r_mtq"]
            g_mtq = info["g_mtq"]

            tau_forced = tau_ext + self._a_rw @ c_rw + g_mtq @ c_mtq
            v_dot_forced = _UNIT_DIRS_26 @ tau_forced
            r_act = abs_v_a_rw @ r_rw + np.abs(_UNIT_DIRS_26 @ g_mtq) @ r_mtq
            tau_fric = abs_v_a_rw @ fric_rw
            tau_req = tau_req_dirs + float(info["gg_env_bound"])

            raw = r_act + v_dot_forced - tau_fric - tau_req
            denom = r_act + np.maximum(
                tau_req + tau_fric + np.abs(v_dot_forced),
                self.cfg.torque_norm_floor_nm,
            )
            mu_dirs = np.clip(raw / denom, -1.0, 1.0)
            m_torque_trace[k] = float(np.min(mu_dirs))

            b_eff = self._a_rw * active_eff[None, :]
            svals = np.linalg.svd(b_eff, compute_uv=False)
            rw_rank_trace[k] = int(np.sum(svals > self.cfg.rw_rank_sv_thresh))

            tau_ext_trace[k] = tau_ext + g_mtq @ c_mtq
            forced_dh_dot_trace[k] = info["forced_dh_dot_rw"]
            # Max MTQ momentum unloading rate along wheel i axis
            mtq_cap_body = np.abs(g_mtq) @ r_mtq
            mtq_unload_rate_trace[k] = a_rw_t_abs_g_base @ mtq_cap_body

        # Cumulative wheel momentum budget via trapezoidal integration
        h_max = float(self.sc_cfg.reaction_wheels.effective_momentum_limit_nms)
        m_momentum_trace = np.zeros(n_grid, dtype=np.float64)
        delta_h_ext = np.zeros(self.sc_cfg.reaction_wheels.count, dtype=np.float64)
        delta_h_stuck = np.zeros(self.sc_cfg.reaction_wheels.count, dtype=np.float64)
        delta_h_mtq = np.zeros(self.sc_cfg.reaction_wheels.count, dtype=np.float64)

        # Unavoidable minimum controller-independent rate + initial slew momentum reserve.
        # Project initial body-frame wheel & rate momentum through q_pert into the nadir frame.
        q_pert = quat_from_rotvec(theta_vec0)
        h_nadir_init = self._a_rw_pinv @ quat_rotate_vec(q_pert, self._a_rw @ h_init)
        j_omega_rw = self._a_rw_pinv @ quat_rotate_vec(q_pert, inertia_true @ omega_err0)
        h_slew_min = np.abs(
            self._a_rw_pinv @ (inertia_true @ (theta_vec0 / max(t_rec, 1.0)))
        )
        h_trans_reserve = 0.5 * np.abs(j_omega_rw) + h_slew_min

        for k in range(n_grid):
            if k > 0:
                dt_k = float(times_s[k] - times_s[k - 1])
                dh_ext_rate_prev = self._a_rw_pinv @ tau_ext_trace[k - 1]
                dh_ext_rate_curr = self._a_rw_pinv @ tau_ext_trace[k]
                # Only active/stuck wheels absorb external momentum unless MTQ alone fails
                delta_h_ext += 0.5 * dt_k * (dh_ext_rate_prev + dh_ext_rate_curr)
                delta_h_stuck += 0.5 * dt_k * (
                    forced_dh_dot_trace[k - 1] + forced_dh_dot_trace[k]
                )
                delta_h_mtq += 0.5 * dt_k * (
                    mtq_unload_rate_trace[k - 1] + mtq_unload_rate_trace[k]
                )

            h_raw = h_nadir_init + delta_h_ext + delta_h_stuck
            h_best_abs = np.maximum(0.0, np.abs(h_raw) - delta_h_mtq)
            headroom = h_max - h_best_abs - h_trans_reserve
            m_mom = headroom / (h_max + np.maximum(0.0, -headroom))
            m_momentum_trace[k] = float(np.min(np.clip(m_mom, -1.0, 1.0)))

        combined_trace = np.minimum(m_torque_trace, m_momentum_trace)

        t_onset = min((ev.start_s for ev in scenario.events), default=0.0)
        eval_start = min(
            max(float(self.criteria.eval_window_start_s), t_onset + 20.0),
            max(0.0, float(scenario.duration_s) - 5.0),
        )
        steady_mask = times_s >= eval_start
        if not np.any(steady_mask):
            steady_mask = np.ones(n_grid, dtype=bool)
        post_onset_mask = times_s >= t_onset
        if not np.any(post_onset_mask):
            post_onset_mask = np.ones(n_grid, dtype=bool)

        torque_margin = float(np.min(m_torque_trace[steady_mask]))
        momentum_margin = float(np.min(m_momentum_trace))
        margin = float(min(torque_margin, momentum_margin))
        label = _label_from_margin(margin, self.cfg.boundary_band)

        min_rw_rank = int(np.min(rw_rank_trace[post_onset_mask]))
        time_avg_rw_rank = float(np.mean(rw_rank_trace[post_onset_mask]))

        infeas_onset: float | None = None
        if label == "infeasible":
            persist_steps = max(1, int(np.ceil(self.cfg.infeas_persist_s / dt)))
            neg = combined_trace < -self.cfg.boundary_band
            for idx in range(n_grid):
                end_idx = min(n_grid, idx + persist_steps)
                if np.all(neg[idx:end_idx]):
                    infeas_onset = float(times_s[idx])
                    break
            if infeas_onset is None and np.any(neg):
                infeas_onset = float(times_s[int(np.flatnonzero(neg)[0])])

        traj_opt: TrajectoryOptResult | None = None
        if run_trajectory_opt:
            traj_opt = self._solve_best_case_trajectory_lp(
                scenario=scenario,
                injector=injector,
                inertia_true=inertia_true,
                nu0=nu0,
                theta_vec0=theta_vec0,
                omega_err0=omega_err0,
                h_init=h_nadir_init,
                eval_start=eval_start,
            )

        return FeasibilityReport(
            scenario_id=scenario.scenario_id,
            seed=seed,
            label=label,
            margin=margin,
            torque_margin=torque_margin,
            momentum_margin=momentum_margin,
            time_avg_rw_rank=time_avg_rw_rank,
            min_rw_rank=min_rw_rank,
            oracle_infeas_onset_s=infeas_onset,
            times_s=times_s,
            torque_margin_trace=m_torque_trace,
            momentum_margin_trace=m_momentum_trace,
            combined_margin_trace=combined_trace,
            rw_rank_trace=rw_rank_trace,
            boundary_band=self.cfg.boundary_band,
            traj_opt=traj_opt,
        )

    def _solve_horizon_lp(
        self,
        *,
        scenario: ScenarioSpec,
        injector: FaultInjector,
        inertia_true: FloatArray,
        nu0: float,
        t_start: float,
        t_end: float,
        theta0: FloatArray,
        omega0: FloatArray,
        h0: FloatArray,
        theta_target_rad: float,
        omega_target_rad_s: float,
        hold_steps: int,
    ) -> tuple[bool, float, int]:
        """Solve sparse minimax envelope LP over [t_start, t_end] under true actuator bounds."""
        dt = float(self.cfg.lp_dt_s)
        n_steps = max(2, int(round((t_end - t_start) / dt)))
        dt = (t_end - t_start) / n_steps
        n_nodes = n_steps + 1
        n_rw = self.sc_cfg.reaction_wheels.count
        m_mtq = self.sc_cfg.magnetorquers.count
        j_inv = np.linalg.inv(inertia_true)
        h_max = float(self.sc_cfg.reaction_wheels.effective_momentum_limit_nms)
        theta_peak_lim = float(np.deg2rad(self.criteria.loc_peak_post_recovery_deg))

        off_theta = 0
        off_omega = off_theta + 3 * n_nodes
        off_h = off_omega + 3 * n_nodes
        off_urw = off_h + n_rw * n_nodes
        off_umtq = off_urw + n_rw * n_steps
        idx_slack = off_umtq + m_mtq * n_steps
        n_vars = idx_slack + 1

        lb = np.full(n_vars, -np.inf, dtype=np.float64)
        ub = np.full(n_vars, np.inf, dtype=np.float64)
        lb[idx_slack] = 0.0
        lb[off_theta : off_theta + 3] = theta0
        ub[off_theta : off_theta + 3] = theta0
        lb[off_omega : off_omega + 3] = omega0
        ub[off_omega : off_omega + 3] = omega0
        lb[off_h : off_h + n_rw] = h0
        ub[off_h : off_h + n_rw] = h0
        lb[off_h + n_rw : off_h + n_rw * n_nodes] = -h_max
        ub[off_h + n_rw : off_h + n_rw * n_nodes] = h_max

        eq_rows: list[int] = []
        eq_cols: list[int] = []
        eq_vals: list[float] = []
        b_eq_list: list[float] = []
        r_eq = 0

        ub_rows: list[int] = []
        ub_cols: list[int] = []
        ub_vals: list[float] = []
        b_ub_list: list[float] = []
        r_ub = 0

        for k in range(n_steps):
            t_k = t_start + k * dt
            info = self._step_actuator_intervals(scenario, injector, inertia_true, nu0, t_k)
            c_rw = info["c_rw"]
            r_rw = info["r_rw"]
            fric_rw = info["fric_rw"]
            c_mtq = info["c_mtq"]
            r_mtq = info["r_mtq"]
            g_mtq = info["g_mtq"]
            tau_ext = info["tau_ext"]

            for i in range(n_rw):
                net_r = max(0.0, float(r_rw[i]) - float(fric_rw[i]))
                col = off_urw + k * n_rw + i
                lb[col] = float(c_rw[i]) - net_r
                ub[col] = float(c_rw[i]) + net_r
            for j in range(m_mtq):
                col = off_umtq + k * m_mtq + j
                lb[col] = float(c_mtq[j]) - float(r_mtq[j])
                ub[col] = float(c_mtq[j]) + float(r_mtq[j])

            for ax in range(3):
                c_tk = off_theta + k * 3 + ax
                c_tk1 = off_theta + (k + 1) * 3 + ax
                c_wk = off_omega + k * 3 + ax
                c_wk1 = off_omega + (k + 1) * 3 + ax
                eq_rows.extend([r_eq, r_eq, r_eq, r_eq])
                eq_cols.extend([c_tk1, c_tk, c_wk, c_wk1])
                eq_vals.extend([1.0, -1.0, -0.5 * dt, -0.5 * dt])
                b_eq_list.append(0.0)
                r_eq += 1

            rhs_w = dt * (j_inv @ tau_ext)
            b_rw = dt * (j_inv @ self._a_rw)
            b_mtq = dt * (j_inv @ g_mtq)
            for ax in range(3):
                c_wk = off_omega + k * 3 + ax
                c_wk1 = off_omega + (k + 1) * 3 + ax
                eq_rows.extend([r_eq, r_eq])
                eq_cols.extend([c_wk1, c_wk])
                eq_vals.extend([1.0, -1.0])
                for i in range(n_rw):
                    eq_rows.append(r_eq)
                    eq_cols.append(off_urw + k * n_rw + i)
                    eq_vals.append(-float(b_rw[ax, i]))
                for j in range(m_mtq):
                    eq_rows.append(r_eq)
                    eq_cols.append(off_umtq + k * m_mtq + j)
                    eq_vals.append(-float(b_mtq[ax, j]))
                b_eq_list.append(float(rhs_w[ax]))
                r_eq += 1

            for i in range(n_rw):
                eq_rows.extend([r_eq, r_eq, r_eq])
                eq_cols.extend(
                    [off_h + (k + 1) * n_rw + i, off_h + k * n_rw + i, off_urw + k * n_rw + i]
                )
                eq_vals.extend([1.0, -1.0, dt])
                b_eq_list.append(0.0)
                r_eq += 1

        hold_start = max(1, n_nodes - hold_steps)
        for k in range(hold_start, n_nodes):
            for ax in range(3):
                c_t = off_theta + k * 3 + ax
                c_w = off_omega + k * 3 + ax
                for sign in (1.0, -1.0):
                    ub_rows.extend([r_ub, r_ub])
                    ub_cols.extend([c_t, idx_slack])
                    ub_vals.extend([sign, -theta_target_rad])
                    b_ub_list.append(theta_target_rad)
                    r_ub += 1
                    ub_rows.extend([r_ub, r_ub])
                    ub_cols.extend([c_w, idx_slack])
                    ub_vals.extend([sign, -omega_target_rad_s])
                    b_ub_list.append(omega_target_rad_s)
                    r_ub += 1

        for k in range(hold_start, n_nodes):
            for ax in range(3):
                c_t = off_theta + k * 3 + ax
                for sign in (1.0, -1.0):
                    ub_rows.extend([r_ub, r_ub])
                    ub_cols.extend([c_t, idx_slack])
                    ub_vals.extend([sign, -theta_peak_lim])
                    b_ub_list.append(theta_peak_lim)
                    r_ub += 1

        c_obj = np.zeros(n_vars, dtype=np.float64)
        c_obj[idx_slack] = 1.0

        a_eq = sparse.csc_matrix((eq_vals, (eq_rows, eq_cols)), shape=(r_eq, n_vars))
        a_ub = sparse.csc_matrix((ub_vals, (ub_rows, ub_cols)), shape=(r_ub, n_vars))
        b_eq = np.asarray(b_eq_list, dtype=np.float64)
        b_ub = np.asarray(b_ub_list, dtype=np.float64)

        res = linprog(
            c=c_obj,
            A_ub=a_ub,
            b_ub=b_ub,
            A_eq=a_eq,
            b_eq=b_eq,
            bounds=list(zip(lb, ub, strict=True)),
            method="highs",
        )
        if not res.success:
            return False, float("inf"), int(res.status)
        slack = float(res.x[idx_slack])
        return slack <= self.cfg.lp_slack_tol, slack, int(res.status)

    def _solve_best_case_trajectory_lp(
        self,
        *,
        scenario: ScenarioSpec,
        injector: FaultInjector,
        inertia_true: FloatArray,
        nu0: float,
        theta_vec0: FloatArray,
        omega_err0: FloatArray,
        h_init: FloatArray,
        eval_start: float,
    ) -> TrajectoryOptResult:
        """Validate feasibility with (1) initial-to-deadline LP and (2) post-fault hold LP."""
        t0 = time.perf_counter()
        theta_env_rad = float(np.deg2rad(self.criteria.theta_success_deg)) / np.sqrt(3.0)
        omega_env = float(self.criteria.omega_success_rad_s) / np.sqrt(3.0)
        t_onset = min((ev.start_s for ev in scenario.events), default=0.0)
        t1_end = max(
            float(self.criteria.sustained_duration_s) + 10.0,
            min(float(scenario.duration_s), t_onset + float(self.criteria.recovery_deadline_s)),
        )
        hold_steps = max(2, int(round(self.criteria.sustained_duration_s / self.cfg.lp_dt_s)))

        feas1, slack1, st1 = self._solve_horizon_lp(
            scenario=scenario,
            injector=injector,
            inertia_true=inertia_true,
            nu0=nu0,
            t_start=0.0,
            t_end=t1_end,
            theta0=theta_vec0,
            omega0=omega_err0,
            h0=h_init,
            theta_target_rad=theta_env_rad,
            omega_target_rad_s=omega_env,
            hold_steps=hold_steps,
        )

        # LP #2 checks whether post-fault envelope-edge perturbation on all 3 axes can be damped
        t2_start = float(eval_start)
        t2_end = max(t2_start + 10.0, float(scenario.duration_s))
        theta_pert = np.full(3, float(np.deg2rad(self.criteria.theta_success_deg)) / np.sqrt(3.0))
        omega_pert = np.full(3, float(self.criteria.omega_success_rad_s) / np.sqrt(3.0))
        feas2, slack2, st2 = self._solve_horizon_lp(
            scenario=scenario,
            injector=injector,
            inertia_true=inertia_true,
            nu0=nu0,
            t_start=t2_start,
            t_end=t2_end,
            theta0=theta_pert,
            omega0=omega_pert,
            h0=h_init,
            theta_target_rad=0.5 * theta_env_rad,
            omega_target_rad_s=0.5 * omega_env,
            hold_steps=hold_steps,
        )
        ms = (time.perf_counter() - t0) * 1000.0
        lp_ok = (st1 == 0) and (st2 == 0)
        return TrajectoryOptResult(
            lp_status=int(st1 if st1 != 0 else st2),
            lp_success=lp_ok,
            feasible_initial_recovery=feas1,
            feasible_post_fault_hold=feas2,
            min_slack_initial=slack1,
            min_slack_post_fault=slack2,
            combined_feasible=(feas1 and feas2),
            solve_time_ms=ms,
        )
