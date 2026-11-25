"""V3-P6 Bounded-Influence Practical Stability & Sublevel Analysis for CCR v3.

Derives exact continuous-time, 5 Hz ZOH discrete-time, and 0.1 s RW-lag L_1/Lyapunov bounds
directly from the actual code gains in `ClassicalLQRController`, `ExtendedStateObserver`,
`ActuatorAllocator`, and `DeterministicAuthorityGate`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.linalg import expm, solve_continuous_lyapunov

from adcs.control.classical.baselines import ESOConfig
from adcs.control.classical.lqr import ClassicalLQRConfig, compute_lqr_gains
from adcs.control.safety.gate import GateConfig
from adcs.interfaces.types import FloatArray
from adcs.utils.config import SpacecraftConfig


@dataclass(frozen=True)
class BoundedInfluenceModel:
    """Analytical LQR + ESO + ZOH + Gate bounded-influence parameters for a spacecraft."""

    inertia_kg_m2: FloatArray
    kp_nm_per_rad: FloatArray
    kd_nm_s_per_rad: FloatArray
    wn_rad_s: float
    zeta: float
    dt_control_s: float
    rw_tau_c_s: float
    tau_lim_nm: float
    alpha_lyap_per_s: float
    cond_p6: float
    p_lyap_6x6: FloatArray
    p_lyap_6x6_inv: FloatArray
    ad_zoh_6x6: FloatArray
    bd_zoh_6x3: FloatArray
    ad_cl_6x6: FloatArray
    rho_d_zoh: float
    b_p_zoh: float
    lyap_att_deg_per_nm: float
    lyap_rate_per_nm: float
    l1_att_deg_per_nm: float
    l1_rate_per_nm: float
    dc_att_deg_per_nm: float
    low_obs_dc_att_deg_per_nm: float
    slew_cap_linear_deg: float
    c_envelope_2deg: float
    envelope_max_rate_rad_s: float
    eso_eig_mag: float
    eso_dc_residual_fraction: float
    rho_slope_per_rad: float
    rho_deadzone_deg: float
    gate_cfg: GateConfig


def _solve_optimal_2d_lyapunov(
    kp: float,
    kd: float,
    j_axis: float,
) -> tuple[FloatArray, float]:
    """Solve optimal alpha-shifted continuous Lyapunov matrix for one axis minimizing ISS gain."""
    a2 = np.array([[0.0, 1.0], [-kp / j_axis, -kd / j_axis]], dtype=np.float64)
    b2 = np.array([[0.0], [1.0 / j_axis]], dtype=np.float64)
    eig_re_min = float(np.min(-np.real(np.linalg.eigvals(a2))))
    wn = float(np.sqrt(kp / j_axis))

    best_score = float("inf")
    best_p2 = np.eye(2, dtype=np.float64)
    best_alpha = 0.5 * eig_re_min

    al_lo = min(0.03, 0.2 * eig_re_min)
    al_hi = max(al_lo + 1e-3, eig_re_min - 0.002)
    for alpha in np.linspace(al_lo, al_hi, 50):
        a_sh = a2 + float(alpha) * np.eye(2, dtype=np.float64)
        for q_rat in np.logspace(-2, 2, 41):
            q_s = np.diag([wn * wn, float(q_rat)]).astype(np.float64)
            p2 = solve_continuous_lyapunov(a_sh.T, -q_s)
            p2 = 0.5 * (p2 + p2.T)
            if float(np.linalg.eigvalsh(p2)[0]) <= 1e-12:
                continue
            b_p = float(np.sqrt((b2.T @ p2 @ b2)[0, 0]))
            p2_inv = np.linalg.inv(p2)
            g_th = float(np.sqrt(p2_inv[0, 0]))
            score = (b_p / float(alpha)) * g_th
            if score < best_score:
                best_score = score
                best_p2 = p2.copy()
                best_alpha = float(alpha)

    return best_p2, best_alpha


def _compute_l1_impulse_norm(
    inertia_kg_m2: FloatArray,
    kp: FloatArray,
    kd: FloatArray,
    dt: float,
    tau_c: float,
    *,
    horizon_steps: int = 400,
) -> tuple[float, float]:
    """Compute discrete ZOH (+ optional RW lag) L1 impulse norms (att_deg_per_nm, rate_per_nm)."""
    j_inv = np.linalg.inv(inertia_kg_m2)
    if tau_c > 1e-6:
        a_lag = np.zeros((9, 9), dtype=np.float64)
        a_lag[:3, 3:6] = np.eye(3, dtype=np.float64)
        a_lag[3:6, 6:9] = j_inv
        a_lag[6:9, 6:9] = -(1.0 / tau_c) * np.eye(3, dtype=np.float64)
        b_lag = np.zeros((9, 3), dtype=np.float64)
        b_lag[6:9, :] = (1.0 / tau_c) * np.eye(3, dtype=np.float64)
        m_lag = np.zeros((12, 12), dtype=np.float64)
        m_lag[:9, :9] = a_lag
        m_lag[:9, 9:12] = b_lag
        exp_lag = expm(m_lag * dt)
        ad_lag = exp_lag[:9, :9]
        bd_lag = exp_lag[:9, 9:12]
        k_lag = np.hstack([kp, kd, np.zeros((3, 3), dtype=np.float64)])
        ad_lag_cl = ad_lag - bd_lag @ k_lag

        xk = bd_lag.copy()
        l1_th = 0.0
        l1_om = 0.0
        for _ in range(horizon_steps):
            l1_th += float(np.linalg.norm(xk[:3, :], ord=2))
            l1_om += float(np.linalg.norm(xk[3:6, :], ord=2))
            xk = ad_lag_cl @ xk
    else:
        b_u = np.zeros((6, 3), dtype=np.float64)
        b_u[3:, :] = j_inv
        m_aug = np.zeros((9, 9), dtype=np.float64)
        m_aug[:3, 3:6] = np.eye(3, dtype=np.float64)
        m_aug[:6, 6:9] = b_u
        exp_m = expm(m_aug * dt)
        ad = exp_m[:6, :6].copy()
        bd = exp_m[:6, 6:9].copy()
        k_fb = np.hstack([kp, kd])
        ad_cl = ad - bd @ k_fb
        xk6 = bd.copy()
        l1_th = 0.0
        l1_om = 0.0
        for _ in range(horizon_steps):
            l1_th += float(np.linalg.norm(xk6[:3, :], ord=2))
            l1_om += float(np.linalg.norm(xk6[3:6, :], ord=2))
            xk6 = ad_cl @ xk6
    return float(np.rad2deg(l1_th)), float(l1_om)


def build_bounded_influence_model(
    sc_config: SpacecraftConfig,
    lqr_config: ClassicalLQRConfig | None = None,
    eso_config: ESOConfig | None = None,
    gate_config: GateConfig | None = None,
) -> BoundedInfluenceModel:
    """Build exact V3-P6 bounded-influence mathematical model from actual code parameters."""
    lqr_cfg = ClassicalLQRConfig.from_spacecraft(sc_config) if lqr_config is None else lqr_config
    eso_cfg = ESOConfig() if eso_config is None else eso_config
    gate_cfg = GateConfig() if gate_config is None else gate_config

    j_mat = sc_config.inertia_matrix_kg_m2.copy()
    j_inv = np.linalg.inv(j_mat)
    kp, kd = compute_lqr_gains(j_mat, lqr_cfg.q_attitude, lqr_cfg.q_rate, lqr_cfg.r_torque)

    dt = float(sc_config.simulation.control_period_s)
    tau_c = float(sc_config.reaction_wheels.time_constant_s)
    tau_lim = float(sc_config.reaction_wheels.torque_limit_nominal_nm)

    p_6 = np.zeros((6, 6), dtype=np.float64)
    alphas: list[float] = []
    for ax in range(3):
        p2, al = _solve_optimal_2d_lyapunov(
            float(kp[ax, ax]), float(kd[ax, ax]), float(j_mat[ax, ax])
        )
        p_6[ax, ax] = float(p2[0, 0])
        p_6[ax, ax + 3] = float(p2[0, 1])
        p_6[ax + 3, ax] = float(p2[1, 0])
        p_6[ax + 3, ax + 3] = float(p2[1, 1])
        alphas.append(al)

    p_6 = 0.5 * (p_6 + p_6.T)
    p_6_inv = np.linalg.inv(p_6)
    eigs_p6 = np.linalg.eigvalsh(p_6)
    cond_p6 = float(eigs_p6[-1] / max(float(eigs_p6[0]), 1e-15))

    # 6-state 5 Hz ZOH discretization (attitude, rate)
    b_u = np.zeros((6, 3), dtype=np.float64)
    b_u[3:, :] = j_inv
    m_aug = np.zeros((9, 9), dtype=np.float64)
    m_aug[:3, 3:6] = np.eye(3, dtype=np.float64)
    m_aug[:6, 6:9] = b_u
    exp_m = expm(m_aug * dt)
    ad = exp_m[:6, :6].copy()
    bd = exp_m[:6, 6:9].copy()
    k_fb = np.hstack([kp, kd])
    ad_cl = ad - bd @ k_fb

    # Exact discrete P-norm contraction rho_d and input gain b_Pd
    l_chol = np.linalg.cholesky(p_6)
    l_inv = np.linalg.inv(l_chol)
    sym_norm = l_inv @ (ad_cl.T @ p_6 @ ad_cl) @ l_inv.T
    sym_norm = 0.5 * (sym_norm + sym_norm.T)
    rho_d = float(np.sqrt(max(0.0, float(np.max(np.linalg.eigvalsh(sym_norm))))))
    b_p = float(np.sqrt(max(0.0, float(np.max(np.linalg.eigvalsh(bd.T @ p_6 @ bd))))))

    r_p_per_nm = b_p / max(1.0 - rho_d, 1e-12)
    g_th_6 = float(np.sqrt(np.max(np.diag(p_6_inv[:3, :3]))))
    g_om_6 = float(np.sqrt(np.max(np.diag(p_6_inv[3:, 3:]))))
    lyap_att_deg_per_nm = float(np.rad2deg(r_p_per_nm * g_th_6))
    lyap_rate_per_nm = float(r_p_per_nm * g_om_6)

    # Exact ZOH (+ optional RW lag) L1 impulse norm
    l1_att_deg_per_nm, l1_rate_per_nm = _compute_l1_impulse_norm(j_mat, kp, kd, dt, tau_c)

    kp_min = float(np.min(np.diag(kp)))
    kd_min = float(np.min(np.diag(kd)))
    j_mean = float(np.mean(np.diag(j_mat)))
    wn = float(np.sqrt(kp_min / j_mean))
    zeta = float(kd_min / (2.0 * j_mean * max(wn, 1e-9)))
    dc_att_deg_per_nm = float(np.rad2deg(1.0 / max(kp_min, 1e-9)))
    low_obs_dc_att_deg_per_nm = float(np.rad2deg(1.0 / max(0.45 * kp_min, 1e-9)))
    slew_cap_linear_deg = float(np.rad2deg(lqr_cfg.max_slew_rate_rad_s * kd_min / kp_min))

    # Inscribed 2.0-deg ellipsoid sublevel c_env = theta_env^2 / max_diag(P_6^{-1}[0:3,0:3])
    c_envelope_2deg = float((np.deg2rad(2.0) ** 2) / np.max(np.diag(p_6_inv[:3, :3])))
    envelope_max_rate_rad_s = float(np.sqrt(c_envelope_2deg) * g_om_6)

    # ESO 5 Hz Euler stability & DC rejection residual
    wo = float(eso_cfg.observer_bandwidth_rad_s)
    leak = float(eso_cfg.disturbance_leak_rad_s)
    a_eso = np.array(
        [[1.0 - 2.0 * wo * dt, dt / j_mean], [-dt * (wo**2) * j_mean, 1.0 - dt * leak]],
        dtype=np.float64,
    )
    eso_eig_mag = float(np.max(np.abs(np.linalg.eigvals(a_eso))))
    eso_dc_residual_fraction = float(leak / max(0.5 * wo + leak, 1e-9))

    span = max(gate_cfg.rho_full_score - gate_cfg.rho_deadband, 1e-9)
    rho_slope_per_rad = float(1.0 / (max(gate_cfg.rho_att_scale_rad, 1e-9) * span))
    rho_dz_rad = gate_cfg.rho_att_deadzone_rad + gate_cfg.rho_deadband * gate_cfg.rho_att_scale_rad
    rho_deadzone_deg = float(np.rad2deg(rho_dz_rad))

    return BoundedInfluenceModel(
        inertia_kg_m2=j_mat,
        kp_nm_per_rad=kp,
        kd_nm_s_per_rad=kd,
        wn_rad_s=wn,
        zeta=zeta,
        dt_control_s=dt,
        rw_tau_c_s=tau_c,
        tau_lim_nm=tau_lim,
        alpha_lyap_per_s=float(min(alphas)),
        cond_p6=cond_p6,
        p_lyap_6x6=p_6,
        p_lyap_6x6_inv=p_6_inv,
        ad_zoh_6x6=ad,
        bd_zoh_6x3=bd,
        ad_cl_6x6=ad_cl,
        rho_d_zoh=rho_d,
        b_p_zoh=b_p,
        lyap_att_deg_per_nm=lyap_att_deg_per_nm,
        lyap_rate_per_nm=lyap_rate_per_nm,
        l1_att_deg_per_nm=l1_att_deg_per_nm,
        l1_rate_per_nm=l1_rate_per_nm,
        dc_att_deg_per_nm=dc_att_deg_per_nm,
        low_obs_dc_att_deg_per_nm=low_obs_dc_att_deg_per_nm,
        slew_cap_linear_deg=slew_cap_linear_deg,
        c_envelope_2deg=c_envelope_2deg,
        envelope_max_rate_rad_s=envelope_max_rate_rad_s,
        eso_eig_mag=eso_eig_mag,
        eso_dc_residual_fraction=eso_dc_residual_fraction,
        rho_slope_per_rad=rho_slope_per_rad,
        rho_deadzone_deg=rho_deadzone_deg,
        gate_cfg=gate_cfg,
    )


def evaluate_eps_g_budget(
    model: BoundedInfluenceModel,
    *,
    eps_g_nm: float,
    h_min: float = 1.0,
    delta_h: float = 0.15,
    w_bg_nm: float = 0.003,
    d_comp_nm: float = 0.010,
    use_directional_g: bool = True,
) -> dict[str, Any]:
    """Compute exact excursion, ultimate error bound, Omega_c size & rho-contraction for eps_g."""
    eps_eff_nm = float(h_min * eps_g_nm if use_directional_g else eps_g_nm)
    w_rl_nm = float((1.0 + delta_h) * eps_eff_nm)
    w_tot_nm = float(w_rl_nm + w_bg_nm)

    gamma_l1_deg = float(model.l1_att_deg_per_nm * w_rl_nm)
    gamma_lyap_deg = float(model.lyap_att_deg_per_nm * w_rl_nm)
    b_l1_deg = float(model.l1_att_deg_per_nm * w_tot_nm)
    b_lyap_deg = float(model.lyap_att_deg_per_nm * w_tot_nm)

    # Non-saturating invariant ellipsoid Omega_c: max_{x^T P6 x <= c} |k_ax^T x| <= headroom
    tau_avail = float(h_min * model.tau_lim_nm)
    headroom = float(tau_avail - eps_eff_nm - d_comp_nm)
    kp0 = float(model.kp_nm_per_rad[0, 0])
    kd0 = float(model.kd_nm_s_per_rad[0, 0])
    k_axis = np.array([kp0, 0.0, 0.0, kd0, 0.0, 0.0], dtype=np.float64)
    k_pnorm = float(np.sqrt(float(k_axis @ model.p_lyap_6x6_inv @ k_axis)))
    g_th = float(np.sqrt(model.p_lyap_6x6_inv[0, 0]))

    if headroom > 0.0 and k_pnorm > 1e-12:
        r_sat = headroom / k_pnorm
        omega_c_att_deg = float(np.rad2deg(r_sat * g_th))
        r_ult = (model.b_p_zoh / max(1.0 - model.rho_d_zoh, 1e-12)) * w_tot_nm
        lyap_invariant = bool(r_ult <= r_sat)
    else:
        r_sat = 0.0
        omega_c_att_deg = 0.0
        lyap_invariant = False

    rho_stiffness_nm_per_rad = float(w_rl_nm * model.rho_slope_per_rad)
    rho_contractive = bool(rho_stiffness_nm_per_rad < float(np.min(np.diag(model.kp_nm_per_rad))))
    keeps_2deg_unconditional = bool(gamma_l1_deg <= 2.0 and omega_c_att_deg >= 2.0)
    keeps_loc_8deg = bool(b_l1_deg < 8.0 and omega_c_att_deg > 0.0)

    return {
        "eps_g_nm": float(eps_g_nm),
        "h_min": float(h_min),
        "use_directional_g": bool(use_directional_g),
        "eps_eff_nm": eps_eff_nm,
        "w_rl_nm": w_rl_nm,
        "w_tot_nm": w_tot_nm,
        "gamma_l1_deg": gamma_l1_deg,
        "gamma_lyap_deg": gamma_lyap_deg,
        "b_l1_deg": b_l1_deg,
        "b_lyap_deg": b_lyap_deg,
        "tau_avail_nm": tau_avail,
        "headroom_nm": headroom,
        "omega_c_att_deg": omega_c_att_deg,
        "lyap_invariant": lyap_invariant,
        "rho_stiffness_nm_per_rad": rho_stiffness_nm_per_rad,
        "kp_nm_per_rad": float(np.min(np.diag(model.kp_nm_per_rad))),
        "rho_contractive": rho_contractive,
        "keeps_2deg_unconditional": keeps_2deg_unconditional,
        "keeps_loc_8deg": keeps_loc_8deg,
    }


@dataclass(frozen=True)
class H4DomainConfig:
    """Locked AMEND-06 P6 bounded-influence validity domain rules for H4 evaluation."""

    require_controllable: bool = True
    max_m3_fraction_eval: float = 0.0
    max_rw_saturation_fraction_eval: float = 0.0
    min_gamma_obs_eval: float = 0.85
    max_delta_h_eval: float = 0.55
    min_h_min_true: float = 0.15
    max_w_bg_eval_nm: float = 0.025
    w_bg_floor_nm: float = 0.003
    d_comp_nm: float = 0.010
    require_entry_in_omega_c: bool = True


def compute_l1_gain_at_gamma_obs(
    model: BoundedInfluenceModel,
    gamma_obs: float,
    *,
    horizon_steps: int = 400,
) -> float:
    """Compute closed-loop L1 torque-to-attitude gain g_L1(gamma_obs) in deg / (N*m)."""
    g_obs = float(np.clip(gamma_obs, 0.0, 1.0)) if np.isfinite(gamma_obs) else 0.0
    kp_scale = float(np.clip(0.45 + 0.55 * g_obs, 0.45, 1.0))
    kd_scale = float(np.clip(0.85 + 0.15 * g_obs, 0.85, 1.0))
    l1_deg, _ = _compute_l1_impulse_norm(
        model.inertia_kg_m2,
        kp_scale * model.kp_nm_per_rad,
        kd_scale * model.kd_nm_s_per_rad,
        model.dt_control_s,
        model.rw_tau_c_s,
        horizon_steps=horizon_steps,
    )
    return l1_deg


def evaluate_h4_per_episode_bound(
    model: BoundedInfluenceModel,
    *,
    eps_g_nm: float,
    observed_excess_deg: float,
    delta_h_hat: float,
    gamma_obs_hat: float,
    w_bg_meas_nm: float = 0.003,
    h_min_true: float = 1.0,
    oracle_label: str = "controllable",
    m3_fraction_eval: float = 0.0,
    rw_saturation_fraction_eval: float = 0.0,
    entry_att_deg: float = 0.0,
    use_directional_g: bool = True,
    domain_cfg: H4DomainConfig | None = None,
) -> dict[str, Any]:
    """Evaluate AMEND-06 data-driven H4 bound b(eps_g, delta_h, gamma_obs, w_bg) and P6 domain."""
    cfg = H4DomainConfig() if domain_cfg is None else domain_cfg
    finite_inputs = all(
        np.isfinite(v)
        for v in (
            eps_g_nm,
            observed_excess_deg,
            delta_h_hat,
            gamma_obs_hat,
            w_bg_meas_nm,
            h_min_true,
            m3_fraction_eval,
            rw_saturation_fraction_eval,
            entry_att_deg,
        )
    )
    if not finite_inputs:
        return {
            "in_domain": False,
            "domain_violations": ["non_finite_telemetry"],
            "passes_bound": False,
            "observed_excess_deg": float(observed_excess_deg),
            "b_ep_deg": float("nan"),
            "gamma_l1_ep_deg": float("nan"),
            "g_l1_deg_per_nm": float("nan"),
            "w_bg_eff_nm": float("nan"),
            "omega_c_att_deg": float("nan"),
            "tightness_ratio": float("nan"),
        }

    w_bg_eff_nm = float(max(cfg.w_bg_floor_nm, float(w_bg_meas_nm)))
    budget = evaluate_eps_g_budget(
        model,
        eps_g_nm=float(eps_g_nm),
        h_min=max(float(h_min_true), 0.0),
        delta_h=max(float(delta_h_hat), 0.0),
        w_bg_nm=w_bg_eff_nm,
        d_comp_nm=cfg.d_comp_nm,
        use_directional_g=use_directional_g,
    )
    g_l1_deg_per_nm = compute_l1_gain_at_gamma_obs(model, float(gamma_obs_hat))
    w_rl_nm = float(budget["w_rl_nm"])
    w_tot_nm = float(w_rl_nm + w_bg_eff_nm)
    gamma_l1_ep_deg = float(g_l1_deg_per_nm * w_rl_nm)
    b_ep_deg = float(g_l1_deg_per_nm * w_tot_nm)
    omega_c = float(budget["omega_c_att_deg"])

    violations: list[str] = []
    if cfg.require_controllable and oracle_label != "controllable":
        violations.append("oracle_not_controllable")
    if float(m3_fraction_eval) > cfg.max_m3_fraction_eval:
        violations.append("outside_m3")
    if float(rw_saturation_fraction_eval) > cfg.max_rw_saturation_fraction_eval:
        violations.append("zero_rw_saturation_A3")
    if float(gamma_obs_hat) < cfg.min_gamma_obs_eval:
        violations.append("observability_A4")
    if float(delta_h_hat) > cfg.max_delta_h_eval or float(h_min_true) < cfg.min_h_min_true:
        violations.append("rls_fidelity_A2")
    if omega_c <= 0.0 or (cfg.require_entry_in_omega_c and float(entry_att_deg) > omega_c):
        violations.append("entry_omega_c")
    if float(w_bg_meas_nm) > cfg.max_w_bg_eval_nm:
        violations.append("disturbance_A1_A6")

    in_domain = len(violations) == 0
    passes_bound = bool(float(observed_excess_deg) <= b_ep_deg)
    tightness_ratio = float(float(observed_excess_deg) / max(b_ep_deg, 1e-12))

    return {
        "in_domain": in_domain,
        "domain_violations": violations,
        "passes_bound": passes_bound,
        "observed_excess_deg": float(observed_excess_deg),
        "b_ep_deg": b_ep_deg,
        "gamma_l1_ep_deg": gamma_l1_ep_deg,
        "g_l1_deg_per_nm": g_l1_deg_per_nm,
        "eps_eff_nm": float(budget["eps_eff_nm"]),
        "w_rl_nm": w_rl_nm,
        "w_bg_eff_nm": w_bg_eff_nm,
        "omega_c_att_deg": omega_c,
        "tightness_ratio": tightness_ratio,
    }
