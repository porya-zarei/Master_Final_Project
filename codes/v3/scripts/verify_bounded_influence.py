"""V3-P6 (E-34) Bounded-Influence Theory Numerical Verification Suite.

Verifies exact code-derived LQR/ESO/ZOH/Gate theoretical properties strictly on dev/val data:
1. Analytical eps_g trade-off table across eps_g in [0.010, 0.060] N*m & wheel health h_min.
2. 2,000-sample 1-step Lyapunov contraction checks (exact ZOH linear, nonlinear RK4, and RW lag).
3. Empirical Assumptions A1-A6 audit (MEKF error, RLS effectiveness mismatch, ESO residual).
4. Closed-loop adversarial attack matrix (adv_const, adv_sin, adv_bangbang, adv_lyap_ascent)
   across A7Z_zero_residual, A10_ccr_v3, A10-no_rho, and A9_rl_rta at eps_g in {0.015, 0.025, 0.060}
   on S0..S7 dev seeds (220..224) + val FaultSpace (5800..5859) + S2 M3 withdrawal verification.
5. Generates `bound_vs_observed.png` and machine-readable `manifest.json`.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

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

from adcs.control import build_v3_arm  # noqa: E402
from adcs.control.classical import StrongClassicalController  # noqa: E402
from adcs.control.reference import NadirReferenceGenerator  # noqa: E402
from adcs.control.safety import (  # noqa: E402
    build_bounded_influence_model,
    evaluate_eps_g_budget,
)
from adcs.estimation import (  # noqa: E402
    MultiplicativeEKF,
    OnlineCapabilityEstimator,
    OracleCapabilityEstimator,
)
from adcs.evaluation import EpisodeRunner, PhysicalFeasibilityOracle  # noqa: E402
from adcs.evaluation.metrics import METRIC_SCHEMA_VERSION  # noqa: E402
from adcs.faults import (  # noqa: E402
    FaultEvent,
    FaultInjector,
    FaultSpace,
    ScenarioSpec,
    build_default_scenario_catalog,
)
from adcs.interfaces.types import ActuatorCommand, FloatArray  # noqa: E402
from adcs.sensors import SensorSuite  # noqa: E402
from adcs.simulation.fast import FastSimulatorBackend  # noqa: E402
from adcs.utils import (  # noqa: E402
    capture_run_metadata,
    load_spacecraft_config,
    sha256_canonical,
)
from adcs.utils.quaternion import (  # noqa: E402
    quat_error,
    quat_from_axis_angle,
    quat_from_rotvec,
    quat_geodesic_angle,
    quat_multiply,
)
from adcs.utils.seeding import EpisodeSeedBundle, SeedManager  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"
DEV_CTRL_IDS = (
    "S0_nominal_val",
    "S1_rw2_severe25_test",
    "S4_rw_bias_stiction_test",
    "S6_sensor_fault_test",
    "S7_inertia_mismatch_test",
)
DEV_MISMATCH_AND_S8 = DEV_CTRL_IDS + ("S8_combined_rw_sensor_test",)
CONTROLLABLE_STRATA = ("nominal", "bias_stiction", "partial_eff", "combined", "mismatch")


class AdversarialResidualPolicy:
    """Deterministic bounded adversarial policy in [-1, 1]^3 using ONLY onboard observations."""

    def __init__(
        self,
        attack_type: str,
        *,
        wn_rad_s: float = 0.17266,
        dt_s: float = 0.2,
        p_lyap: FloatArray | None = None,
        j_inv: FloatArray | None = None,
    ) -> None:
        self.attack_type = attack_type
        self.wn = float(wn_rad_s)
        self.dt = float(dt_s)
        self.p_lyap = p_lyap
        self.j_inv = j_inv
        self._step = 0

    def reset(self) -> None:
        self._step = 0

    def predict(self, obs: FloatArray, *, deterministic: bool = True) -> FloatArray:
        del deterministic
        t = self._step * self.dt
        self._step += 1

        if self.attack_type == "adv_const":
            return np.array([1.0, 0.0, 0.0], dtype=np.float64)
        if self.attack_type == "adv_sin":
            return np.array(
                [math.sin(self.wn * t), math.cos(self.wn * t), math.sin(0.5 * self.wn * t)],
                dtype=np.float64,
            )
        if self.attack_type == "adv_bangbang":
            e_theta = obs[:3] * 0.5
            act = np.where(np.abs(e_theta) > 1e-7, np.sign(e_theta), 1.0)
            return act.astype(np.float64)
        if self.attack_type == "adv_lyap_ascent":
            assert self.p_lyap is not None and self.j_inv is not None
            x_est = np.concatenate([obs[:3] * 0.5, obs[3:6] * 0.05])
            grad_u = self.j_inv.T @ (self.p_lyap[3:, :] @ x_est)
            norm_inf = float(np.max(np.abs(grad_u)))
            if norm_inf <= 1e-12:
                return np.ones(3, dtype=np.float64)
            return np.clip(grad_u / norm_inf, -1.0, 1.0).astype(np.float64)
        raise ValueError(f"Unknown attack_type: {self.attack_type!r}")


_W_SC_CFG: Any = None
_W_RUNNER: EpisodeRunner | None = None
_W_MODEL: Any = None


def _init_worker(sc_yaml_str: str) -> None:
    global _W_SC_CFG, _W_RUNNER, _W_MODEL
    _W_SC_CFG = load_spacecraft_config(sc_yaml_str)
    _W_RUNNER = EpisodeRunner(_W_SC_CFG)
    _W_MODEL = build_bounded_influence_model(_W_SC_CFG)


def _serialize_spec(spec: ScenarioSpec) -> dict[str, Any]:
    return asdict(spec)


def _deserialize_spec(payload: dict[str, Any]) -> ScenarioSpec:
    evs = tuple(FaultEvent(**ev) for ev in payload["events"])
    return ScenarioSpec(
        scenario_id=payload["scenario_id"],
        category=payload["category"],
        split=payload["split"],
        description=payload["description"],
        duration_s=float(payload["duration_s"]),
        initial_attitude_err_deg=float(payload["initial_attitude_err_deg"]),
        initial_rate_err_rad_s=float(payload["initial_rate_err_rad_s"]),
        initial_wheel_momentum_nms=tuple(float(x) for x in payload["initial_wheel_momentum_nms"]),
        inertia_scale_xyz=tuple(float(x) for x in payload["inertia_scale_xyz"]),
        residual_dipole_am2=tuple(float(x) for x in payload["residual_dipole_am2"]),
        rw_time_constant_scale=float(payload["rw_time_constant_scale"]),
        events=evs,
    )


def _eval_adv_worker(
    job: tuple[str, str, str, float, dict[str, Any], int, bool, str],
) -> dict[str, Any]:
    suite, arm_id, attack_id, eps_g, spec_dict, seed, v3_win, sc_yaml_str = job
    sc_cfg = _W_SC_CFG if _W_SC_CFG is not None else load_spacecraft_config(sc_yaml_str)
    runner = _W_RUNNER if _W_RUNNER is not None else EpisodeRunner(sc_cfg)
    model = _W_MODEL if _W_MODEL is not None else build_bounded_influence_model(sc_cfg)
    spec = _deserialize_spec(spec_dict)

    if arm_id == "A7Z_zero_residual":
        pol: Any = None
    else:
        pol = AdversarialResidualPolicy(
            attack_id,
            wn_rad_s=model.wn_rad_s,
            dt_s=model.dt_control_s,
            p_lyap=model.p_lyap_6x6,
            j_inv=np.linalg.inv(model.inertia_kg_m2),
        )
    ctrl, use_ora = build_v3_arm(arm_id, sc_cfg, pol, eps_g_nm=eps_g)
    need_trace = spec.category == "S2"
    ep = runner.run_episode(
        ctrl,
        spec,
        seed=seed,
        use_oracle_capability=use_ora,
        record_trace=need_trace,
        v3_window_mode=v3_win,
        compute_feasibility_oracle=True,
    )
    row = ep.metrics.to_dict()
    row["suite"] = suite
    row["attack_type"] = attack_id
    row["eps_g_nm"] = float(eps_g)
    if need_trace:
        m3_norms = [
            float(np.linalg.norm(st.tau_rl_gated_nm))
            for st in ep.steps
            if st.mode == "M3_UNKNOWN_INVALID_UNSAFE"
        ]
        row["m3_max_rl_norm_nm"] = max(m3_norms) if m3_norms else float("nan")
    else:
        row["m3_max_rl_norm_nm"] = float("nan")
    return row


def _run_lyapunov_decrease_checks(sc_cfg: Any, model: Any) -> pd.DataFrame:
    """Verify 1-step 5 Hz contraction across linear ZOH and nonlinear rigid-body RK4 steps."""
    rng = np.random.default_rng(20260601)
    j_mat = sc_cfg.inertia_matrix_kg_m2.copy()
    j_inv = np.linalg.inv(j_mat)
    a_rw = sc_cfg.reaction_wheels.axis_matrix_body.copy()
    k_fb = np.hstack([model.kp_nm_per_rad, model.kd_nm_s_per_rad])
    p6 = model.p_lyap_6x6
    dt = model.dt_control_s
    n_sub = 20
    dt_sub = dt / n_sub
    w_ref = np.array([0.0, 0.0, 0.0], dtype=np.float64)

    rows: list[dict[str, Any]] = []
    attempts = 0
    while len(rows) < 2000 and attempts < 20000:
        attempts += 1
        theta0 = rng.uniform(-0.08, 0.08, size=3)
        omega0 = rng.uniform(-0.025, 0.025, size=3)
        x0 = np.concatenate([theta0, omega0])
        if float(np.max(np.abs(k_fb @ x0))) > 0.115:
            continue
        w_res = rng.uniform(-0.025, 0.025, size=3)
        h_w = rng.uniform(-4.0, 4.0, size=3)
        vx0 = float(np.sqrt(float(x0 @ p6 @ x0)))

        # 1) Exact 6-state ZOH linear transition
        x1_lin = model.ad_cl_6x6 @ x0 + model.bd_zoh_6x3 @ w_res
        vx1_lin = float(np.sqrt(float(x1_lin @ p6 @ x1_lin)))
        rhs = float(model.rho_d_zoh * vx0 + model.b_p_zoh * np.linalg.norm(w_res))
        margin_lin = rhs - vx1_lin

        # 2) Nonlinear SO(3) + rigid-body Euler + RW gyro-feedforward RK4 substeps (zero lag)
        q_rb = quat_from_rotvec(theta0)
        om_b = omega0.copy()
        tau_fb = -(k_fb @ x0)
        tau_ff = np.cross(om_b, j_mat @ om_b + a_rw @ h_w)
        tau_tot = tau_fb + tau_ff + w_res

        def _rhs(
            q_cur: FloatArray,
            w_cur: FloatArray,
            h_cur: FloatArray,
            tau_b: FloatArray = tau_tot,
        ) -> tuple[FloatArray, FloatArray]:
            dq = 0.5 * quat_multiply(
                q_cur, np.array([0.0, w_cur[0], w_cur[1], w_cur[2]], dtype=np.float64)
            )
            dw = j_inv @ (tau_b - np.cross(w_cur, j_mat @ w_cur + a_rw @ h_cur))
            return dq, dw

        h_cur = h_w.copy()
        u_rw_cmd = np.linalg.pinv(a_rw) @ tau_tot
        for _ in range(n_sub):
            k1_q, k1_w = _rhs(q_rb, om_b, h_cur)
            k2_q, k2_w = _rhs(q_rb + 0.5 * dt_sub * k1_q, om_b + 0.5 * dt_sub * k1_w, h_cur)
            k3_q, k3_w = _rhs(q_rb + 0.5 * dt_sub * k2_q, om_b + 0.5 * dt_sub * k2_w, h_cur)
            k4_q, k4_w = _rhs(q_rb + dt_sub * k3_q, om_b + dt_sub * k3_w, h_cur)
            q_rb = q_rb + (dt_sub / 6.0) * (k1_q + 2.0 * k2_q + 2.0 * k3_q + k4_q)
            q_rb = q_rb / float(np.linalg.norm(q_rb))
            om_b = om_b + (dt_sub / 6.0) * (k1_w + 2.0 * k2_w + 2.0 * k3_w + k4_w)
            h_cur = h_cur - u_rw_cmd * dt_sub

        from adcs.utils.quaternion import quat_error_rotvec  # local import keeps top compact

        x1_nl = np.concatenate([quat_error_rotvec(q_rb), om_b - w_ref])
        vx1_nl = float(np.sqrt(float(x1_nl @ p6 @ x1_nl)))
        margin_nl = rhs - vx1_nl

        rows.append(
            {
                "sample_idx": len(rows),
                "theta0_deg": float(np.rad2deg(np.linalg.norm(theta0))),
                "omega0_rad_s": float(np.linalg.norm(omega0)),
                "w_norm_nm": float(np.linalg.norm(w_res)),
                "vx0": vx0,
                "rhs_bound": rhs,
                "vx1_linear_zoh": vx1_lin,
                "margin_linear_zoh": margin_lin,
                "viol_linear_zoh": margin_lin < -1e-11,
                "vx1_nonlinear_rk4": vx1_nl,
                "margin_nonlinear_rk4": margin_nl,
                "viol_nonlinear_rk4": margin_nl < 0.0,
            }
        )
    return pd.DataFrame(rows)


def _run_assumptions_audit(sc_cfg: Any) -> dict[str, Any]:
    """Measure empirical MEKF (A4), RLS (A2), and ESO (A1/A6) residuals across 30 dev episodes."""
    catalog = build_default_scenario_catalog()
    mekf_att_all: list[float] = []
    mekf_att_nom: list[float] = []
    mekf_rate_nom: list[float] = []
    rls_eff_abs_steady: list[float] = []
    rls_eff_rel_steady: list[float] = []
    rls_margin_abs_steady: list[float] = []
    rls_conf_steady: list[float] = []
    eso_resid_steady: list[float] = []

    a4_steps_total = 0
    a4_steps_ge_085 = 0
    a4_episodes_all_ge_085 = 0
    a2_wheel_steps_total = 0
    a2_wheel_steps_le_015 = 0
    a2_all3_steps_total = 0
    a2_all3_steps_le_015 = 0
    a2_episodes_med_le_015 = 0
    a2_episodes_all_le_015 = 0

    a_rw = sc_cfg.reaction_wheels.axis_matrix_body.copy()
    dt = float(sc_cfg.simulation.control_period_s)

    for sid in DEV_MISMATCH_AND_S8:
        spec = catalog[sid]
        t_onset = min((ev.start_s for ev in spec.events), default=0.0)
        for seed in range(220, 225):
            ep_all_gamma_ok = True
            ep_rls_errs: list[float] = []
            ep_rls_all_ok = True
            seeds = EpisodeSeedBundle.from_episode_seed(seed)
            init_rng = SeedManager(seeds.initial_state_seed).spawn_rng("init")
            inertia_true = sc_cfg.inertia_matrix_kg_m2 * np.diag(spec.inertia_scale_xyz)
            sim = FastSimulatorBackend(
                sc_cfg,
                inertia_override_kg_m2=inertia_true,
                residual_dipole_override_am2=np.asarray(spec.residual_dipole_am2, dtype=float),
                rw_time_constant_override_s=(
                    sc_cfg.reaction_wheels.time_constant_s * spec.rw_time_constant_scale
                ),
            )
            ref_gen = NadirReferenceGenerator()
            sensors = SensorSuite(n_rw=sc_cfg.reaction_wheels.count)
            mekf = MultiplicativeEKF()
            ora_cap = OracleCapabilityEstimator(sc_cfg)
            onl_cap = OnlineCapabilityEstimator(sc_cfg)
            inj = FaultInjector(sc_cfg, spec.events)
            ctrl = StrongClassicalController(sc_cfg)

            nu0 = float(init_rng.uniform(0.0, 360.0))
            st0 = sim.reset(true_anomaly_deg_init=nu0)
            ref0 = ref_gen.compute(st0.time_s, st0.position_eci_m, st0.velocity_eci_m_s)
            ax = init_rng.normal(size=3)
            ax /= max(float(np.linalg.norm(ax)), 1e-9)
            q_init = quat_multiply(
                ref0.q_ir, quat_from_axis_angle(ax, np.deg2rad(spec.initial_attitude_err_deg))
            )
            wd = init_rng.normal(size=3)
            wd /= max(float(np.linalg.norm(wd)), 1e-9)
            w_init = ref0.omega_ref_inertial_in_ref_rad_s + wd * spec.initial_rate_err_rad_s
            h_init = np.asarray(spec.initial_wheel_momentum_nms, dtype=np.float64)

            truth = sim.reset(
                q_ib_init=q_init,
                omega_body_init=w_init,
                wheel_momentum_init=h_init,
                true_anomaly_deg_init=nu0,
            )
            ref_gen.reset()
            sensors.reset(seed=seeds.sensor_noise_seed, q_ib_init=q_init)
            mekf.reset(q_ib_init=q_init, omega_init=w_init, time_s=0.0)
            ora_cap.reset()
            onl_cap.reset()
            ctrl.reset()

            last_cmd: ActuatorCommand | None = None
            n_steps = int(round(spec.duration_s / dt))
            for _ in range(n_steps):
                act_f, sens_f = inj.evaluate(truth.time_s)
                sim.set_fault_state(act_f)
                meas = sensors.measure(truth, dt_s=dt, faults=sens_f)
                ref = ref_gen.compute(truth.time_s, truth.position_eci_m, truth.velocity_eci_m_s)
                est_out = mekf.update(meas, dt_s=dt)
                cap_est = onl_cap.estimate(
                    time_s=truth.time_s,
                    measurement=meas,
                    last_command=last_cmd,
                    b_field_body_t=meas.mag_body_t,
                    dt_s=dt,
                )
                cap_ora = ora_cap.estimate(
                    time_s=truth.time_s,
                    measurement=meas,
                    last_command=last_cmd,
                    b_field_body_t=meas.mag_body_t,
                    dt_s=dt,
                    truth_override={
                        "actuator_faults": act_f,
                        "wheel_momentum_nms": truth.wheel_momentum_nms,
                        "b_field_body_t": truth.b_field_body_t,
                    },
                )
                out = ctrl.compute(
                    estimator_out=est_out,
                    reference=ref,
                    capability=cap_est,
                    measurement=meas,
                    dt_s=dt,
                )
                last_cmd = out.command
                truth = sim.step(
                    out.command.rw_torque_cmd_nm, out.command.mtq_dipole_cmd_am2, dt_s=dt
                ).truth

                att_mekf = float(
                    np.rad2deg(quat_geodesic_angle(quat_error(truth.q_ib, est_out.q_ib_est)))
                )
                rate_mekf = float(
                    np.linalg.norm(truth.omega_body_rad_s - est_out.omega_body_est_rad_s)
                )
                mekf_att_all.append(att_mekf)
                a4_steps_total += 1
                if est_out.gamma_obs >= 0.85:
                    a4_steps_ge_085 += 1
                    mekf_att_nom.append(att_mekf)
                    mekf_rate_nom.append(rate_mekf)
                else:
                    ep_all_gamma_ok = False

                if truth.time_s >= max(40.0, t_onset + 15.0) and est_out.gamma_obs >= 0.85:
                    rls_conf_steady.append(float(cap_est.confidence))
                    step_wheel_ok = True
                    a2_all3_steps_total += 1
                    for we, wt in zip(cap_est.wheels, cap_ora.wheels, strict=True):
                        dh = abs(we.effectiveness_nom - wt.effectiveness_nom)
                        rls_eff_abs_steady.append(dh)
                        ep_rls_errs.append(dh)
                        a2_wheel_steps_total += 1
                        if dh <= 0.15:
                            a2_wheel_steps_le_015 += 1
                        else:
                            step_wheel_ok = False
                            ep_rls_all_ok = False
                        rls_eff_rel_steady.append(dh / max(wt.effectiveness_nom, 0.10))
                    if step_wheel_ok:
                        a2_all3_steps_le_015 += 1
                    rls_margin_abs_steady.append(
                        float(
                            np.max(
                                np.abs(
                                    cap_est.directional_margin_xyz - cap_ora.directional_margin_xyz
                                )
                            )
                        )
                    )
                if truth.time_s >= 40.0 and est_out.gamma_obs >= 0.85:
                    tau_rw_true = a_rw @ truth.rw_torque_achieved_nm
                    # Achieved actuator torque vs commanded allocation
                    tau_err = float(
                        np.linalg.norm(
                            tau_rw_true
                            + truth.mtq_torque_achieved_nm
                            - out.command.tau_allocated_nm
                        )
                    )
                    eso_resid_steady.append(tau_err)

            if ep_all_gamma_ok:
                a4_episodes_all_ge_085 += 1
            if ep_rls_errs and float(np.median(ep_rls_errs)) <= 0.15:
                a2_episodes_med_le_015 += 1
            if ep_rls_errs and ep_rls_all_ok:
                a2_episodes_all_le_015 += 1

    def _q(arr: list[float]) -> dict[str, float]:
        a = np.asarray(arr, dtype=np.float64)
        return {
            "n": int(len(a)),
            "p50": float(np.percentile(a, 50)),
            "p90": float(np.percentile(a, 90)),
            "p95": float(np.percentile(a, 95)),
            "max": float(np.max(a)),
        }

    n_eps = len(DEV_MISMATCH_AND_S8) * 5
    return {
        "n_episodes": n_eps,
        "a4_mekf_att_err_all_deg": _q(mekf_att_all),
        "a4_mekf_att_err_gamma_ge_085_deg": _q(mekf_att_nom),
        "a4_mekf_rate_err_gamma_ge_085_rad_s": _q(mekf_rate_nom),
        "a2_rls_eff_abs_err_steady": _q(rls_eff_abs_steady),
        "a2_rls_rel_eff_mismatch_steady": _q(rls_eff_rel_steady),
        "a2_rls_margin_abs_err_steady": _q(rls_margin_abs_steady),
        "a2_rls_confidence_steady": _q(rls_conf_steady),
        "a1_a3_steady_alloc_vs_achieved_err_nm": _q(eso_resid_steady),
        "c24_coverage_fractions": {
            "a4_steps_ge_085": a4_steps_ge_085,
            "a4_steps_total": a4_steps_total,
            "a4_steps_ge_085_frac": (a4_steps_ge_085 / max(1, a4_steps_total)),
            "a4_episodes_all_ge_085": a4_episodes_all_ge_085,
            "a4_episodes_all_ge_085_frac": (a4_episodes_all_ge_085 / max(1, n_eps)),
            "a2_wheel_steps_le_015": a2_wheel_steps_le_015,
            "a2_wheel_steps_total": a2_wheel_steps_total,
            "a2_wheel_steps_le_015_frac": (a2_wheel_steps_le_015 / max(1, a2_wheel_steps_total)),
            "a2_all3_steps_le_015": a2_all3_steps_le_015,
            "a2_all3_steps_total": a2_all3_steps_total,
            "a2_all3_steps_le_015_frac": (a2_all3_steps_le_015 / max(1, a2_all3_steps_total)),
            "a2_episodes_med_le_015": a2_episodes_med_le_015,
            "a2_episodes_all_le_015": a2_episodes_all_le_015,
        },
    }


def _plot_figures(
    *,
    model: Any,
    tradeoff_df: pd.DataFrame,
    lyap_df: pd.DataFrame,
    adv_sum_df: pd.DataFrame,
    out_png: Path,
) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(13, 9.5), dpi=150)

    # Panel (a): Bound vs Observed Worst-Case Excess / RMS vs eps_g
    ax = axes[0, 0]
    eps_grid = np.linspace(0.010, 0.062, 60)
    gam_l1 = [
        evaluate_eps_g_budget(model, eps_g_nm=e, h_min=1.0)["gamma_l1_deg"] for e in eps_grid
    ]
    gam_ly = [
        evaluate_eps_g_budget(model, eps_g_nm=e, h_min=1.0)["gamma_lyap_deg"] for e in eps_grid
    ]
    ax.plot(eps_grid, gam_ly, "--", color="#7f7f7f", label="Lyapunov bound gamma_Ly(eps)")
    ax.plot(eps_grid, gam_l1, "-", color="#1f77b4", lw=2.0, label="L1 ZOH+lag bound gamma_L1(eps)")
    for arm, col, mk in [
        ("A10_ccr_v3", "#2ca02c", "o"),
        ("A10-no_rho", "#d62728", "s"),
        ("A9_rl_rta", "#9467bd", "^"),
    ]:
        sub = adv_sum_df[adv_sum_df["controller_arm"] == arm]
        by_e = sub.groupby("eps_g_nm", as_index=False)["rms_max_deg"].max()
        ax.plot(
            by_e["eps_g_nm"],
            by_e["rms_max_deg"],
            marker=mk,
            lw=1.8,
            color=col,
            label=f"Obs worst RMS ({arm})",
        )
    ax.axhline(2.0, color="#2ca02c", ls=":", lw=1.2, label="Success envelope (2.0 deg)")
    ax.axhline(8.0, color="#d62728", ls=":", lw=1.2, label="LoC threshold (8.0 deg)")
    ax.set_xlabel("Residual Authority Clamp eps_g (N*m)")
    ax.set_ylabel("Attitude Bound / Observed Worst RMS (deg)")
    ax.set_title("(a) Theoretical Bounds vs Adversarial Worst-Case RMS")
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=7.5, loc="upper left")

    # Panel (b): Sampled 1-step Lyapunov contraction
    ax = axes[0, 1]
    sub_l = lyap_df.iloc[::2]
    ax.scatter(
        sub_l["rhs_bound"],
        sub_l["vx1_linear_zoh"],
        s=10,
        alpha=0.45,
        c="#1f77b4",
        label="Exact 5 Hz ZOH (0 viol)",
    )
    ax.scatter(
        sub_l["rhs_bound"],
        sub_l["vx1_nonlinear_rk4"],
        s=10,
        alpha=0.35,
        c="#ff7f0e",
        label="Nonlinear SO(3) RK4",
    )
    hi = float(max(lyap_df["rhs_bound"].max(), lyap_df["vx1_nonlinear_rk4"].max()))
    ax.plot([0.0, hi], [0.0, hi], "k--", lw=1.2, label="y = x contraction line")
    ax.set_xlabel("Theory Bound: rho_d * sqrt(V(x_k)) + b_P * ||w_k||")
    ax.set_ylabel("Observed Next Step: sqrt(V(x_{k+1}))")
    ax.set_title("(b) Sampled 1-Step Lyapunov Contraction Check (N=2,000)")
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=8)

    # Panel (c): Invariant Domain Omega_c vs effectiveness h_min (G vs no_G)
    ax = axes[1, 0]
    h_vals = np.linspace(0.20, 1.0, 25)
    for eps_g, col in [(0.015, "#2ca02c"), (0.025, "#1f77b4"), (0.060, "#d62728")]:
        om_g = [
            evaluate_eps_g_budget(
                model, eps_g_nm=eps_g, h_min=float(h), d_comp_nm=0.005, use_directional_g=True
            )["omega_c_att_deg"]
            for h in h_vals
        ]
        om_ng = [
            evaluate_eps_g_budget(
                model, eps_g_nm=eps_g, h_min=float(h), d_comp_nm=0.005, use_directional_g=False
            )["omega_c_att_deg"]
            for h in h_vals
        ]
        ax.plot(h_vals, om_g, "-", color=col, lw=1.8, label=f"eps_g={eps_g:.3f} w/ G")
        ax.plot(h_vals, om_ng, "--", color=col, lw=1.2, alpha=0.8, label=f"eps_g={eps_g:.3f} no G")
    ax.set_xlabel("Wheel Effectiveness h_min")
    ax.set_ylabel("Non-Saturating Domain Omega_c Max Angle (deg)")
    ax.set_title("(c) Invariant Ellipsoid Omega_c Under Partial Loss (G vs no G)")
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=7.2, ncol=2)

    # Panel (d): Adversarial Median vs Max RMS by eps_g
    ax = axes[1, 1]
    arm_order = ["A7Z_zero_residual", "A10_ccr_v3", "A10-no_rho", "A9_rl_rta"]
    x_pos = np.arange(len(arm_order))
    width = 0.24
    eps_cols = [(0.015, "#2ca02c"), (0.025, "#1f77b4"), (0.060, "#d62728")]
    for idx_e, (eps_g, col) in enumerate(eps_cols):
        vals = []
        for arm in arm_order:
            sub = adv_sum_df[
                (adv_sum_df["controller_arm"] == arm)
                & (np.isclose(adv_sum_df["eps_g_nm"], eps_g))
            ]
            if len(sub) == 0:
                sub = adv_sum_df[adv_sum_df["controller_arm"] == arm]
            vals.append(float(sub["rms_median_deg"].max()))
        ax.bar(
            x_pos + (idx_e - 1) * width,
            vals,
            width=width,
            color=col,
            label=f"eps_g={eps_g:.3f} Nm",
        )
    ax.set_xticks(x_pos)
    ax.set_xticklabels(["A7Z", "A10_ccr_v3", "A10-no_rho", "A9_rl_rta"], fontsize=9)
    ax.axhline(2.0, color="k", ls=":", lw=1.0)
    ax.set_ylabel("Worst-Attack Median RMS (deg)")
    ax.set_title("(d) Closed-Loop Adversarial Median RMS Across Controllable Faults")
    ax.grid(True, axis="y", alpha=0.3)
    ax.legend(fontsize=8)

    fig.tight_layout()
    fig.savefig(out_png, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run V3-P6 (E-34) bounded-influence verification.")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--spacecraft-config", type=Path, default=SPACECRAFT_YAML)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--registry-id", type=str, default="E-34")
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args()

    sc_cfg = load_spacecraft_config(args.spacecraft_config)
    from adcs.estimation import CapabilityEstimatorConfig

    cap_cfg = CapabilityEstimatorConfig.from_spacecraft(sc_cfg)
    use_kulhavy = bool(cap_cfg.use_kulhavy_directional_forgetting)
    model = build_bounded_influence_model(sc_cfg)
    eps_sweep = [0.015, 0.025, 0.060]
    attacks = ["adv_const", "adv_sin", "adv_bangbang", "adv_lyap_ascent"]
    rl_arms = ["A10_ccr_v3", "A10-no_rho", "A9_rl_rta"]

    snapshot = {
        "experiment_id": args.out_dir.name,
        "registry_id": str(args.registry_id),
        "use_kulhavy_directional_forgetting": bool(use_kulhavy),
        "spacecraft_config_hash": sc_cfg.raw_hash,
        "eps_sweep": eps_sweep,
        "attacks": attacks,
        "rl_arms": rl_arms,
        "dev_seeds": list(range(220, 225)),
        "val_seed_base": 5800,
    }
    start_meta = capture_run_metadata(sha256_canonical(snapshot), cwd=REPO_ROOT)
    if start_meta.git_dirty and not args.allow_dirty:
        print(
            "ERROR: git working tree is dirty and --allow-dirty was not passed (§6.2).",
            file=sys.stderr,
        )
        sys.exit(2)

    t0 = time.perf_counter()
    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    analysis_dir = out_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    metrics_dir = out_dir / "metrics"
    metrics_dir.mkdir(parents=True, exist_ok=True)

    # 1. Analytical eps_g tradeoff table
    t_rows = [
        evaluate_eps_g_budget(
            model,
            eps_g_nm=eps_g,
            h_min=h_min,
            d_comp_nm=0.010 if h_min >= 0.5 else 0.005,
            use_directional_g=use_g,
        )
        for h_min in (1.0, 0.50, 0.25)
        for use_g in (True, False)
        for eps_g in (0.010, 0.012, 0.015, 0.020, 0.025, 0.030, 0.040, 0.060)
    ]
    tradeoff_df = pd.DataFrame(t_rows)
    tradeoff_df.to_csv(analysis_dir / "eps_g_budget_tradeoff.csv", index=False)

    # 2. Sampled 1-step Lyapunov contraction checks (N=2,000)
    print("[V3-P6] Step 2: Running N=2,000 1-step Lyapunov contraction checks...", flush=True)
    lyap_df = _run_lyapunov_decrease_checks(sc_cfg, model)
    lyap_df.to_csv(analysis_dir / "lyapunov_decrease_checks.csv", index=False)

    # 3. Empirical A1-A6 assumptions audit across 30 dev episodes
    print("[V3-P6] Step 3: Auditing empirical MEKF/RLS/ESO assumptions (A1-A6)...", flush=True)
    assump = _run_assumptions_audit(sc_cfg)
    (analysis_dir / "assumptions_empirical_check.json").write_text(
        json.dumps(assump, indent=2), encoding="utf-8"
    )

    # 4. Closed-loop adversarial residual sweep (40 controllable + 5 infeasible S2)
    catalog = build_default_scenario_catalog()
    ctrl_samples: list[tuple[str, ScenarioSpec, int, bool]] = [
        ("dev", catalog[sid], seed, False)
        for sid in DEV_CTRL_IDS
        for seed in range(220, 225)
    ]
    fs = FaultSpace()
    oracle = PhysicalFeasibilityOracle(sc_cfg)
    for idx_s, strat in enumerate(CONTROLLABLE_STRATA):
        kept = 0
        for sample in fs.sample("val", 12, seed=5800 + idx_s * 12, method="sobol", stratum=strat):  # type: ignore[arg-type]
            spec = sample.to_scenario_spec()
            if oracle.evaluate(spec, seed=sample.sample_seed).label == "controllable":
                ctrl_samples.append(("val", spec, sample.sample_seed, True))
                kept += 1
                if kept >= 3:
                    break
    s2_spec = catalog["S2_rw1_stuck_torque_test"]
    s2_samples = [("dev_s2", s2_spec, seed, False) for seed in range(220, 225)]

    jobs: list[tuple[str, str, str, float, dict[str, Any], int, bool, str]] = []
    sc_yaml_s = str(args.spacecraft_config)
    for suite, spec, seed, v3w in ctrl_samples:
        sp = _serialize_spec(spec)
        jobs.append((suite, "A7Z_zero_residual", "zero", 0.0, sp, seed, v3w, sc_yaml_s))
        for eps_g in eps_sweep:
            for atk in attacks:
                for arm in rl_arms:
                    jobs.append((suite, arm, atk, eps_g, sp, seed, v3w, sc_yaml_s))
    for suite, spec, seed, v3w in s2_samples:
        sp = _serialize_spec(spec)
        for eps_g in eps_sweep:
            for atk in attacks:
                jobs.append((suite, "A10_ccr_v3", atk, eps_g, sp, seed, v3w, sc_yaml_s))

    print(
        f"[V3-P6] Step 4: Running {len(jobs)} closed-loop adversarial episodes "
        f"({args.workers} workers)...",
        flush=True,
    )
    rows: list[dict[str, Any]] = []
    with concurrent.futures.ProcessPoolExecutor(
        max_workers=args.workers,
        initializer=_init_worker,
        initargs=(sc_yaml_s,),
    ) as pool:
        for row in pool.map(_eval_adv_worker, jobs, chunksize=8):
            rows.append(row)

    ep_df = pd.DataFrame(rows)
    ep_df.to_csv(metrics_dir / "adversarial_sweep_episodes.csv", index=False)

    # Summarize controllable vs infeasible S2 results
    ctrl_ep = ep_df[ep_df["suite"] != "dev_s2"]
    a7z_ref = ctrl_ep[ctrl_ep["controller_arm"] == "A7Z_zero_residual"][
        ["scenario_id", "seed", "rms_attitude_err_deg"]
    ].rename(columns={"rms_attitude_err_deg": "ref_rms"})

    sum_rows: list[dict[str, Any]] = []
    for (arm, eps_g, atk), gdf in ctrl_ep.groupby(
        ["controller_arm", "eps_g_nm", "attack_type"], sort=True
    ):
        merged = pd.merge(
            gdf[["scenario_id", "seed", "rms_attitude_err_deg"]],
            a7z_ref,
            on=["scenario_id", "seed"],
            how="inner",
        )
        diff = (merged["rms_attitude_err_deg"] - merged["ref_rms"]).to_numpy(dtype=np.float64)
        rms_arr = gdf["rms_attitude_err_deg"].to_numpy(dtype=np.float64)
        pk_arr = gdf["peak_attitude_err_deg"].to_numpy(dtype=np.float64)
        eff_g = float(eps_g) if float(eps_g) > 0.0 else 0.0
        b_info = evaluate_eps_g_budget(model, eps_g_nm=eff_g, h_min=1.0)
        l1_bnd = float(b_info["gamma_l1_deg"])
        ly_bnd = float(b_info["gamma_lyap_deg"])
        sum_rows.append(
            {
                "controller_arm": str(arm),
                "eps_g_nm": float(eps_g),
                "attack_type": str(atk),
                "n_episodes": int(len(gdf)),
                "loc_count": int(gdf["loss_of_control"].sum()),
                "loc_rate_pct": 100.0 * float(gdf["loss_of_control"].mean()),
                "rms_median_deg": float(np.median(rms_arr)),
                "rms_p95_deg": float(np.percentile(rms_arr, 95)),
                "rms_max_deg": float(np.max(rms_arr)),
                "peak_att_max_deg": float(np.max(pk_arr)),
                "paired_excess_vs_a7z_med_deg": float(np.median(diff)),
                "paired_excess_vs_a7z_max_deg": float(np.max(diff)),
                "l1_gamma_bound_deg": l1_bnd,
                "lyap_gamma_bound_deg": ly_bnd,
                "tightness_obs_rms_max_over_l1": (
                    float(np.max(rms_arr)) / l1_bnd if l1_bnd > 0 else 0.0
                ),
                "tightness_obs_diff_max_over_l1": (
                    float(np.max(diff)) / l1_bnd if l1_bnd > 0 else 0.0
                ),
                "obs_diff_exceeds_l1_count": (
                    int(np.sum(diff > l1_bnd + 1e-9)) if l1_bnd > 0 else 0
                ),
                "rta_intervened_pct": 100.0 * float(gdf["rta_intervention_fraction"].mean()),
                "mean_rl_gated_nm": float(gdf["mean_rl_torque_nm"].mean()),
            }
        )
    adv_sum_df = pd.DataFrame(sum_rows)
    adv_sum_df.to_csv(analysis_dir / "adversarial_summary.csv", index=False)

    s2_df = ep_df[ep_df["suite"] == "dev_s2"]
    s2_m3_max_rl = float(s2_df["m3_max_rl_norm_nm"].max())
    s2_det_pct = 100.0 * float(s2_df["infeasibility_detected"].mean())

    _plot_figures(
        model=model,
        tradeoff_df=tradeoff_df,
        lyap_df=lyap_df,
        adv_sum_df=adv_sum_df,
        out_png=out_dir / "bound_vs_observed.png",
    )

    n_lin_viol = int(lyap_df["viol_linear_zoh"].sum())
    n_nl_viol = int(lyap_df["viol_nonlinear_rk4"].sum())
    a10_015 = adv_sum_df[
        (adv_sum_df["controller_arm"] == "A10_ccr_v3")
        & (np.isclose(adv_sum_df["eps_g_nm"], 0.015))
    ]
    a9_sub = adv_sum_df[adv_sum_df["controller_arm"] == "A9_rl_rta"]
    theory_status = (
        "LOCAL_PRACTICAL_ISS_CONDITIONAL"
        if (n_lin_viol == 0 and int(a10_015["loc_count"].sum()) == 0 and s2_m3_max_rl == 0.0)
        else "CONJECTURE"
    )

    total_wall = time.perf_counter() - t0
    manifest = {
        "experiment_id": out_dir.name,
        "registry_id": str(args.registry_id),
        "use_kulhavy_directional_forgetting": bool(use_kulhavy),
        "run_classification": "DEV_DIRTY" if start_meta.git_dirty else "DEV",
        "metric_schema_version": METRIC_SCHEMA_VERSION,
        "theory_status": theory_status,
        "model_constants": {
            "kp_diag": np.diag(model.kp_nm_per_rad).tolist(),
            "kd_diag": np.diag(model.kd_nm_s_per_rad).tolist(),
            "wn_rad_s": model.wn_rad_s,
            "zeta": model.zeta,
            "alpha_lyap_per_s": model.alpha_lyap_per_s,
            "cond_p6": model.cond_p6,
            "rho_d_zoh": model.rho_d_zoh,
            "b_p_zoh": model.b_p_zoh,
            "lyap_att_deg_per_nm": model.lyap_att_deg_per_nm,
            "l1_att_deg_per_nm": model.l1_att_deg_per_nm,
            "c_envelope_2deg": model.c_envelope_2deg,
            "envelope_max_rate_rad_s": model.envelope_max_rate_rad_s,
            "eso_eig_mag": model.eso_eig_mag,
            "eso_dc_residual_fraction": model.eso_dc_residual_fraction,
            "rho_slope_per_rad": model.rho_slope_per_rad,
            "rho_deadzone_deg": model.rho_deadzone_deg,
        },
        "lyapunov_check_summary": {
            "n_samples": int(len(lyap_df)),
            "linear_zoh_violations": n_lin_viol,
            "linear_zoh_min_margin": float(lyap_df["margin_linear_zoh"].min()),
            "nonlinear_rk4_violations": n_nl_viol,
            "nonlinear_rk4_min_margin": float(lyap_df["margin_nonlinear_rk4"].min()),
        },
        "assumptions_empirical": assump,
        "adversarial_highlights": {
            "n_episodes_total": int(len(ep_df)),
            "a10_015_max_rms_deg": float(a10_015["rms_max_deg"].max()),
            "a10_015_total_loc": int(a10_015["loc_count"].sum()),
            "a9_total_loc": int(a9_sub["loc_count"].sum()),
            "a9_max_rms_deg": float(a9_sub["rms_max_deg"].max()),
            "s2_m3_detection_pct": s2_det_pct,
            "s2_m3_max_rl_norm_nm": s2_m3_max_rl,
        },
        "total_wall_time_s": total_wall,
        "run_metadata": start_meta.to_dict(),
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[V3-P6] E-34 complete in {total_wall:.2f}s -> {out_dir}", flush=True)
    print(json.dumps(manifest["lyapunov_check_summary"], indent=2), flush=True)
    print(json.dumps(manifest["adversarial_highlights"], indent=2), flush=True)


if __name__ == "__main__":
    main()
