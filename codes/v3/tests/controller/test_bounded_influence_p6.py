"""V3-P6 Unit Tests: Bounded-Influence Theory, Discrete Lyapunov Contraction & A9 Sublevel Set."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np

from adcs.control import build_v3_arm
from adcs.control.safety import (
    CBFQPFilter,
    RTAConfig,
    build_bounded_influence_model,
    evaluate_eps_g_budget,
)
from adcs.evaluation import EpisodeRunner
from adcs.faults import build_default_scenario_catalog
from adcs.interfaces.types import FloatArray
from adcs.utils import load_spacecraft_config

REPO_ROOT = Path(__file__).resolve().parents[2]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"


class _AdversarialConstPolicy:
    def predict(self, obs: FloatArray, *, deterministic: bool = True) -> FloatArray:
        del obs, deterministic
        return np.ones(3, dtype=np.float64)


def test_bounded_influence_model_properties_and_inscribed_envelope() -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    m = build_bounded_influence_model(sc)
    eigs = np.linalg.eigvalsh(m.p_lyap_6x6)
    assert float(eigs[0]) > 0.0
    assert 0.90 < m.rho_d_zoh < 1.0
    assert abs(m.l1_att_deg_per_nm - 115.18) < 1.0
    assert m.eso_eig_mag < 1.0
    assert m.eso_dc_residual_fraction < 0.06

    # Inscribed 2.0-deg ellipsoid satisfies |theta_i| <= 2.0 deg and |omega_i| < 0.015 rad/s
    th_scale = float(np.max(np.diag(m.p_lyap_6x6_inv[:3, :3])))
    max_th_deg = float(np.rad2deg(np.sqrt(m.c_envelope_2deg * th_scale)))
    assert abs(max_th_deg - 2.0) < 1e-9
    assert m.envelope_max_rate_rad_s < 0.015


def test_exact_discrete_lyapunov_contraction_zero_violations() -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    m = build_bounded_influence_model(sc)
    rng = np.random.default_rng(202606)
    k_fb = np.hstack([m.kp_nm_per_rad, m.kd_nm_s_per_rad])
    tau_fb_lim = 0.12

    n_checked = 0
    for _ in range(1000):
        x = rng.normal(size=6)
        x[:3] *= 0.05
        x[3:] *= 0.015
        if float(np.max(np.abs(k_fb @ x))) > tau_fb_lim:
            continue
        w = rng.uniform(-0.025, 0.025, size=3)
        x_next = m.ad_cl_6x6 @ x + m.bd_zoh_6x3 @ w
        vx = float(np.sqrt(float(x @ m.p_lyap_6x6 @ x)))
        vx1 = float(np.sqrt(float(x_next @ m.p_lyap_6x6 @ x_next)))
        rhs = m.rho_d_zoh * vx + m.b_p_zoh * float(np.linalg.norm(w))
        assert vx1 <= rhs + 1e-12
        n_checked += 1
    assert n_checked >= 300


def test_eps_g_budget_monotonicity_and_directional_g() -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    m = build_bounded_influence_model(sc)
    b015 = evaluate_eps_g_budget(m, eps_g_nm=0.015, h_min=1.0)
    b025 = evaluate_eps_g_budget(m, eps_g_nm=0.025, h_min=1.0)
    b060 = evaluate_eps_g_budget(m, eps_g_nm=0.060, h_min=1.0)

    assert b015["gamma_l1_deg"] < b025["gamma_l1_deg"] < b060["gamma_l1_deg"]
    assert b015["omega_c_att_deg"] > b025["omega_c_att_deg"] > b060["omega_c_att_deg"]
    assert b015["keeps_2deg_unconditional"] is True
    assert b025["rho_contractive"] is True
    assert b060["keeps_2deg_unconditional"] is False
    assert b060["rho_contractive"] is False

    # Under 75% partial loss (h_min=0.25), G preserves positive Omega_c while no_G collapses
    b_low_g = evaluate_eps_g_budget(
        m, eps_g_nm=0.060, h_min=0.25, d_comp_nm=0.005, use_directional_g=True
    )
    b_low_nog = evaluate_eps_g_budget(
        m, eps_g_nm=0.060, h_min=0.25, d_comp_nm=0.005, use_directional_g=False
    )
    assert b_low_g["omega_c_att_deg"] > 0.5
    assert b_low_nog["omega_c_att_deg"] == 0.0


def test_a9_uses_p6_lyapunov_set_and_bounds_adversary() -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    m = build_bounded_influence_model(sc)
    rta_f = CBFQPFilter(sc, RTAConfig())
    np.testing.assert_allclose(rta_f.p_lyap, m.p_lyap_6x6, atol=1e-12)
    assert abs(rta_f.c_max - m.c_envelope_2deg) < 1e-12

    s0 = replace(build_default_scenario_catalog()["S0_nominal_val"], duration_s=120.0)
    ctrl, _ = build_v3_arm("A9_rl_rta", sc, _AdversarialConstPolicy(), eps_g_nm=0.06)
    log = EpisodeRunner(sc).run_episode(ctrl, s0, seed=220)
    assert log.metrics.rms_attitude_err_deg < 2.0
    assert log.metrics.loss_of_control is False
    assert log.metrics.rta_intervention_fraction > 0.0


def test_m3_withdraws_adversarial_residual_on_s2_infeasible() -> None:
    sc = load_spacecraft_config(SPACECRAFT_YAML)
    s2 = build_default_scenario_catalog()["S2_rw1_stuck_torque_test"]
    ctrl, _ = build_v3_arm("A10_ccr_v3", sc, _AdversarialConstPolicy(), eps_g_nm=0.06)
    log = EpisodeRunner(sc).run_episode(ctrl, s2, seed=220, record_trace=True)
    assert log.metrics.infeasibility_detected is True
    m3_steps = [st for st in log.steps if st.mode == "M3_UNKNOWN_INVALID_UNSAFE"]
    assert len(m3_steps) > 50
    assert max(float(np.linalg.norm(st.tau_rl_gated_nm)) for st in m3_steps) == 0.0
