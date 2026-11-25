"""Pre-P8 audit script: A10 SubsetSim H4 bound/domain audit and M3 FA vs residual diagnosis.

Runs strictly on val/dev data (zero test/stress/reserve or quarantined seeds):
1. Summarizes E-35 controllable M3 false alarms across A7Z_zero_residual, A10_ccr_v3, and
   v2_A7_ccr_v2_eso_eps0.06, binned by residual magnitude and pre-onset status.
2. Evaluates A10-eps0.025 (with E030/A7_ccr_v2_eso/seed_42) on all 139 paired val
   controllable samples (121 sobol + 18 hard_infeas_probe) for exact FA comparison.
3. Replays A10_ccr_v3 (0.015 N*m) vs matched A7Z_zero_residual on all 139 paired val
   controllable samples (plus SubsetSim 2.496 deg & 2.235 deg cases), measuring exact
   delta_h, gamma_obs, w_bg, h_min_true, entry Omega_c status, and b(eps_g, ...).
4. Diagnoses last_command coupling in symptoms.py across val controllable FA episodes
   (comparing tau_request = tau_base + tau_rl_gated vs tau_base demand alone).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import json
import os
from pathlib import Path
from typing import Any

for _env_var in (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
):
    os.environ.setdefault(_env_var, "1")

import numpy as np  # noqa: E402
from scipy.linalg import expm  # noqa: E402

from adcs.control import (  # noqa: E402
    V3_DEFAULT_EPS_G_NM,
    build_v3_arm,
    default_cap_alloc,
    default_v3_gate_config,
)
from adcs.control.reference import (  # noqa: E402
    NadirReferenceGenerator,
    compute_attitude_error,
)
from adcs.control.residual_rl import (  # noqa: E402
    CCRController,
    CCRControllerConfig,
    TorchMLPResidualPolicy,
)
from adcs.control.safety import (  # noqa: E402
    build_bounded_influence_model,
    evaluate_eps_g_budget,
)
from adcs.control.supervisor import SupervisorConfig  # noqa: E402
from adcs.estimation import (  # noqa: E402
    MultiplicativeEKF,
    OnlineCapabilityEstimator,
    OracleCapabilityEstimator,
)
from adcs.evaluation import EpisodeRunner, PhysicalFeasibilityOracle  # noqa: E402
from adcs.faults import FaultInjector, decode_unit_vector  # noqa: E402
from adcs.interfaces import ActuatorCommand  # noqa: E402
from adcs.sensors import SensorSuite  # noqa: E402
from adcs.simulation.fast import FastSimulatorBackend  # noqa: E402
from adcs.utils import load_spacecraft_config  # noqa: E402
from adcs.utils.quaternion import quat_from_axis_angle, quat_multiply  # noqa: E402
from adcs.utils.seeding import EpisodeSeedBundle, SeedManager  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"
E035_CSV = REPO_ROOT / "experiments" / "E035_p7_dev_falsification" / "metrics" / "raw_episodes.csv"
SMOKE_POLICY = (
    REPO_ROOT / "experiments" / "E030_p1_diagnostic" / "checkpoints" / "A7_ccr_v2_eso" / "seed_42"
)

SUBSETSIM_CASES = ("val_combined_80261d534b19", "val_combined_c2a348e0e430")

_WORKER: dict[str, Any] = {}


def _init_worker(sc_yaml_str: str, policy_dir_str: str) -> None:
    sc_cfg = load_spacecraft_config(sc_yaml_str)
    _WORKER["sc_cfg"] = sc_cfg
    _WORKER["runner"] = EpisodeRunner(sc_cfg)
    _WORKER["oracle"] = PhysicalFeasibilityOracle(sc_cfg)
    _WORKER["model"] = build_bounded_influence_model(sc_cfg)
    _WORKER["policy"] = TorchMLPResidualPolicy.load(policy_dir_str)


def _compute_l1_gain_at_gamma(model: Any, gamma_obs: float) -> float:
    g_obs = float(np.clip(gamma_obs, 0.0, 1.0))
    kp_scale = float(np.clip(0.45 + 0.55 * g_obs, 0.45, 1.0))
    kd_scale = float(np.clip(0.85 + 0.15 * g_obs, 0.85, 1.0))
    kp = kp_scale * model.kp_nm_per_rad
    kd = kd_scale * model.kd_nm_s_per_rad
    j_inv = np.linalg.inv(model.inertia_kg_m2)
    dt = float(model.dt_control_s)
    tau_c = float(model.rw_tau_c_s)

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
        ad_cl = ad_lag - bd_lag @ k_lag
        xk = bd_lag.copy()
        l1_th = 0.0
        for _ in range(400):
            l1_th += float(np.linalg.norm(xk[:3, :], ord=2))
            xk = ad_cl @ xk
    else:
        b_u = np.zeros((6, 3), dtype=np.float64)
        b_u[3:, :] = j_inv
        m_aug = np.zeros((9, 9), dtype=np.float64)
        m_aug[:3, 3:6] = np.eye(3, dtype=np.float64)
        m_aug[:6, 6:9] = b_u
        exp_m = expm(m_aug * dt)
        ad = exp_m[:6, :6]
        bd = exp_m[:6, 6:9]
        k_fb = np.hstack([kp, kd])
        ad_cl = ad - bd @ k_fb
        xk6 = bd.copy()
        l1_th = 0.0
        for _ in range(400):
            l1_th += float(np.linalg.norm(xk6[:3, :], ord=2))
            xk6 = ad_cl @ xk6
    return float(np.rad2deg(l1_th))


def _eval_eps025_worker(item: dict[str, Any]) -> dict[str, Any]:
    sc_cfg = _WORKER["sc_cfg"]
    runner: EpisodeRunner = _WORKER["runner"]
    oracle: PhysicalFeasibilityOracle = _WORKER["oracle"]
    policy: TorchMLPResidualPolicy = _WORKER["policy"]

    u = np.asarray(item["unit_vector"], dtype=np.float64)
    sample_seed = int(item["sample_seed"])
    fs = decode_unit_vector(
        u,
        region=item["region"],
        stratum=item["stratum"],
        sample_seed=sample_seed,
        duration_s=160.0,
    )
    assert fs.fault_sample_id == item["fault_sample_id"], (
        f"ID mismatch: {fs.fault_sample_id} != {item['fault_sample_id']}"
    )
    spec = fs.to_scenario_spec()
    oracle_report = oracle.evaluate(spec, seed=sample_seed, run_trajectory_opt=False)
    ctrl, use_ora = build_v3_arm("A10-eps0.025", sc_cfg, policy, eps_g_nm=0.025)
    ep = runner.run_episode(
        ctrl,
        spec,
        seed=sample_seed,
        use_oracle_capability=use_ora,
        record_trace=False,
        log_level="summary",
        v3_window_mode=True,
        compute_feasibility_oracle=True,
        oracle_report=oracle_report,
    )
    m = ep.metrics
    return {
        "fault_sample_id": item["fault_sample_id"],
        "stratum": item["stratum"],
        "cohort": item["cohort"],
        "sample_seed": sample_seed,
        "onset_s": float(min((ev.start_s for ev in spec.events), default=0.0)),
        "rms_attitude_err_deg": float(m.rms_attitude_err_deg),
        "loss_of_control": bool(m.loss_of_control),
        "infeasibility_detected": bool(m.infeasibility_detected),
        "m3_auth_infeas_latch_time_s": float(m.m3_auth_infeas_latch_time_s),
        "m3_fraction": float(m.m3_fraction),
        "mean_rl_torque_nm": float(m.mean_rl_torque_nm),
        "max_rl_gated_norm_nm": float(m.max_rl_gated_norm_nm),
        "rl_active_fraction": float(m.rl_active_fraction),
        "mean_rho": float(m.mean_rho),
        "mean_alpha": float(m.mean_alpha),
    }


def _eval_v2_a7z_item(item: dict[str, Any]) -> dict[str, Any]:
    sc_cfg = _WORKER["sc_cfg"]
    runner: EpisodeRunner = _WORKER["runner"]
    oracle: PhysicalFeasibilityOracle = _WORKER["oracle"]

    u = np.asarray(item["unit_vector"], dtype=np.float64)
    sample_seed = int(item["sample_seed"])
    fs = decode_unit_vector(
        u,
        region=item["region"],
        stratum=item["stratum"],
        sample_seed=sample_seed,
        duration_s=160.0,
    )
    spec = fs.to_scenario_spec()
    oracle_report = oracle.evaluate(spec, seed=sample_seed, run_trajectory_opt=False)
    cfg = CCRControllerConfig(
        name="v2_A7Z_legacy_m3",
        action_scale_nm=0.06,
        use_eso_backbone=True,
        allocation=default_cap_alloc(),
        gate=default_v3_gate_config(eps_g_nm=0.06),
        supervisor=SupervisorConfig(use_v3_physics_infeasibility=False),
        residual_mode="zero",
    )
    ctrl = CCRController(sc_cfg, None, cfg)
    ep = runner.run_episode(
        ctrl,
        spec,
        seed=sample_seed,
        use_oracle_capability=False,
        record_trace=False,
        log_level="summary",
        v3_window_mode=True,
        compute_feasibility_oracle=True,
        oracle_report=oracle_report,
    )
    m = ep.metrics
    return {
        "fault_sample_id": item["fault_sample_id"],
        "stratum": item["stratum"],
        "onset_s": float(min((ev.start_s for ev in spec.events), default=0.0)),
        "infeasibility_detected": bool(m.infeasibility_detected),
        "m3_auth_infeas_latch_time_s": float(m.m3_auth_infeas_latch_time_s),
        "m3_fraction": float(m.m3_fraction),
    }


def _run_detailed_episode(
    *,
    sc_cfg: Any,
    model: Any,
    spec: Any,
    sample_seed: int,
    arm_id: str,
    eps_g_nm: float,
    policy: TorchMLPResidualPolicy | None,
    legacy_v2_supervisor: bool = False,
) -> dict[str, Any]:
    if legacy_v2_supervisor:
        res_mode = "zero" if (arm_id == "A7Z_zero_residual" or policy is None) else "policy"
        cfg = CCRControllerConfig(
            name="v2_A7Z_legacy_m3" if res_mode == "zero" else "v2_A7_ccr_v2_eso_eps0.06",
            action_scale_nm=eps_g_nm,
            use_eso_backbone=True,
            allocation=default_cap_alloc(),
            gate=default_v3_gate_config(eps_g_nm=eps_g_nm),
            supervisor=SupervisorConfig(use_v3_physics_infeasibility=False),
            residual_mode=res_mode,
        )
        ctrl: Any = CCRController(sc_cfg, None if res_mode == "zero" else policy, cfg)
    else:
        ctrl, _ = build_v3_arm(arm_id, sc_cfg, policy, eps_g_nm=eps_g_nm)

    seeds = EpisodeSeedBundle.from_episode_seed(sample_seed)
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

    nu0 = float(init_rng.uniform(0.0, 360.0))
    st0 = sim.reset(true_anomaly_deg_init=nu0)
    ref0 = ref_gen.compute(st0.time_s, st0.position_eci_m, st0.velocity_eci_m_s)
    ax = init_rng.normal(size=3)
    ax /= max(float(np.linalg.norm(ax)), 1e-9)
    q_pert = quat_from_axis_angle(ax, np.deg2rad(spec.initial_attitude_err_deg))
    q_init = quat_multiply(ref0.q_ir, q_pert)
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

    dt = float(sc_cfg.simulation.control_period_s)
    n_steps = int(round(spec.duration_s / dt))
    a_rw = sc_cfg.reaction_wheels.axis_matrix_body
    tau_lim = float(sc_cfg.reaction_wheels.torque_limit_nominal_nm)
    p_lyap = model.p_lyap_6x6

    times = np.zeros(n_steps, dtype=np.float64)
    att_errs = np.zeros(n_steps, dtype=np.float64)
    gammas = np.zeros(n_steps, dtype=np.float64)
    delta_hs = np.zeros(n_steps, dtype=np.float64)
    h_mins = np.zeros(n_steps, dtype=np.float64)
    resid_bg = np.zeros(n_steps, dtype=np.float64)
    v_lyap = np.zeros(n_steps, dtype=np.float64)
    rl_norms = np.zeros(n_steps, dtype=np.float64)
    rw_sats = np.zeros(n_steps, dtype=bool)
    m3_flags = np.zeros(n_steps, dtype=bool)
    auth_inf = np.zeros(n_steps, dtype=bool)
    svs = np.zeros(n_steps, dtype=np.float64)
    cap_confs = np.zeros(n_steps, dtype=np.float64)
    def_tot_req = np.zeros(n_steps, dtype=np.float64)
    def_base_req = np.zeros(n_steps, dtype=np.float64)
    def_ema_hist = np.zeros(n_steps, dtype=np.float64)
    wall_ema_hist = np.zeros(n_steps, dtype=np.float64)
    min_tq_margin_hist = np.zeros(n_steps, dtype=np.float64)

    last_cmd: ActuatorCommand | None = None
    last_tau_base = np.zeros(3, dtype=np.float64)

    for k in range(n_steps):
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
        if last_cmd is not None:
            def_tot_req[k] = float(
                np.linalg.norm(last_cmd.tau_request_nm - last_cmd.tau_allocated_nm) / tau_lim
            )
            def_base_req[k] = float(
                np.linalg.norm(last_tau_base - last_cmd.tau_allocated_nm) / tau_lim
            )

        out = ctrl.compute(
            estimator_out=est_out,
            reference=ref,
            capability=cap_est,
            measurement=meas,
            dt_s=dt,
        )
        last_cmd = out.command
        last_tau_base = out.tau_base_nm.copy()
        truth = sim.step(
            out.command.rw_torque_cmd_nm, out.command.mtq_dipole_cmd_am2, dt_s=dt
        ).truth
        ref_next = ref_gen.compute(truth.time_s, truth.position_eci_m, truth.velocity_eci_m_s)
        true_err = compute_attitude_error(truth.q_ib, truth.omega_body_rad_s, ref_next)
        x_vec = np.concatenate([true_err.rotvec_rad, true_err.omega_err_body_rad_s])
        v_lyap[k] = float(x_vec @ p_lyap @ x_vec)
        times[k] = float(truth.time_s)
        att_errs[k] = float(np.rad2deg(true_err.geodesic_angle_rad))
        gammas[k] = float(est_out.gamma_obs)
        delta_hs[k] = max(
            abs(we.effectiveness_nom - wt.effectiveness_nom)
            for we, wt in zip(cap_est.wheels, cap_ora.wheels, strict=True)
        )
        h_mins[k] = min(float(wt.effectiveness_nom) for wt in cap_ora.wheels)
        tau_ach_tot = a_rw @ truth.rw_torque_achieved_nm + truth.mtq_torque_achieved_nm
        resid_bg[k] = float(np.linalg.norm(tau_ach_tot - out.command.tau_allocated_nm))
        rl_norms[k] = float(np.linalg.norm(out.gate_decision.tau_rl_gated_nm))
        rw_sats[k] = bool(
            any(truth.actuator_status.rw_torque_saturated)
            or any(truth.actuator_status.rw_momentum_saturated)
        )
        m3_flags[k] = out.mode.value == "M3_UNKNOWN_INVALID_UNSAFE"
        auth_inf[k] = bool(out.diagnostics.get("authority_infeasible", False))
        eff_nom = np.array([float(np.clip(w.effectiveness_nom, 0.0, 1.0)) for w in cap_est.wheels])
        svals = np.linalg.svd(a_rw * eff_nom[np.newaxis, :], compute_uv=False)
        svs[k] = float(svals[-1])
        cap_confs[k] = float(cap_est.confidence)
        if hasattr(ctrl, "symptoms"):
            def_ema_hist[k] = float(ctrl.symptoms._deficit_ema)
            wall_ema_hist[k] = float(ctrl.symptoms._wall_deficit_ema)
        min_tq_margin_hist[k] = float(out.diagnostics.get("min_signed_torque_margin_norm", 0.0))

    return {
        "times": times,
        "att_errs": att_errs,
        "gammas": gammas,
        "delta_hs": delta_hs,
        "h_mins": h_mins,
        "resid_bg": resid_bg,
        "v_lyap": v_lyap,
        "rl_norms": rl_norms,
        "rw_sats": rw_sats,
        "m3_flags": m3_flags,
        "auth_inf": auth_inf,
        "svs": svs,
        "cap_confs": cap_confs,
        "def_tot_req": def_tot_req,
        "def_base_req": def_base_req,
        "def_ema_hist": def_ema_hist,
        "wall_ema_hist": wall_ema_hist,
    }


def _h4_pair_worker(item: dict[str, Any]) -> dict[str, Any]:
    sc_cfg = _WORKER["sc_cfg"]
    model = _WORKER["model"]
    policy: TorchMLPResidualPolicy = _WORKER["policy"]

    u = np.asarray(item["unit_vector"], dtype=np.float64)
    sample_seed = int(item["sample_seed"])
    fs = decode_unit_vector(
        u,
        region=item["region"],
        stratum=item["stratum"],
        sample_seed=sample_seed,
        duration_s=160.0,
    )
    spec = fs.to_scenario_spec()
    onset_s = float(min((ev.start_s for ev in spec.events), default=0.0))
    eval_start_s = max(40.0, onset_s + 20.0)

    r10 = _run_detailed_episode(
        sc_cfg=sc_cfg,
        model=model,
        spec=spec,
        sample_seed=sample_seed,
        arm_id="A10_ccr_v3",
        eps_g_nm=V3_DEFAULT_EPS_G_NM,
        policy=policy,
    )
    r7z = _run_detailed_episode(
        sc_cfg=sc_cfg,
        model=model,
        spec=spec,
        sample_seed=sample_seed,
        arm_id="A7Z_zero_residual",
        eps_g_nm=V3_DEFAULT_EPS_G_NM,
        policy=None,
    )

    times = r10["times"]
    mask = times >= eval_start_s
    idx0 = int(np.flatnonzero(mask)[0]) if np.any(mask) else 0

    att10_rms = float(np.sqrt(np.mean(r10["att_errs"][mask] ** 2)))
    att7z_rms = float(np.sqrt(np.mean(r7z["att_errs"][mask] ** 2)))
    excess_deg = float(att10_rms - att7z_rms)
    max_pt_diff = float(np.max(np.abs(r10["att_errs"][mask] - r7z["att_errs"][mask])))

    delta_h_med = float(np.median(r10["delta_hs"][mask]))
    delta_h_p90 = float(np.percentile(r10["delta_hs"][mask], 90))
    delta_h_max = float(np.max(r10["delta_hs"][mask]))
    gamma_min = float(np.min(r10["gammas"][mask]))
    gamma_med = float(np.median(r10["gammas"][mask]))
    gamma_frac_085 = float(np.mean(r10["gammas"][mask] >= 0.85))
    h_min_true = float(np.min(r10["h_mins"][mask]))
    w_bg_p90 = float(np.percentile(r10["resid_bg"][mask], 90))
    w_bg_max = float(np.max(r10["resid_bg"][mask]))
    m3_frac_eval = float(np.mean(r10["m3_flags"][mask]))
    rw_sat_frac_eval = float(np.mean(r10["rw_sats"][mask]))
    entry_att_deg = float(r10["att_errs"][idx0])
    max_att_eval = float(np.max(r10["att_errs"][mask]))
    v_lyap_entry = float(r10["v_lyap"][idx0])
    v_lyap_max_eval = float(np.max(r10["v_lyap"][mask]))

    g_l1_at_min = _compute_l1_gain_at_gamma(model, gamma_min)
    w_bg_eff = max(0.003, w_bg_p90)
    budget_base = evaluate_eps_g_budget(
        model, eps_g_nm=V3_DEFAULT_EPS_G_NM, h_min=1.0, delta_h=0.15, w_bg_nm=0.003
    )
    budget_ep = evaluate_eps_g_budget(
        model, eps_g_nm=V3_DEFAULT_EPS_G_NM, h_min=h_min_true, delta_h=delta_h_p90, w_bg_nm=0.003
    )
    omega_c_att = float(budget_ep["omega_c_att_deg"])
    w_rl_ep = (1.0 + delta_h_p90) * h_min_true * V3_DEFAULT_EPS_G_NM
    b_ep_wbg003 = g_l1_at_min * (w_rl_ep + 0.003)
    b_ep_meas = g_l1_at_min * (w_rl_ep + w_bg_eff)
    b_ep_hmin1 = g_l1_at_min * ((1.0 + delta_h_p90) * V3_DEFAULT_EPS_G_NM + 0.003)

    violations: list[str] = []
    if m3_frac_eval > 0.0:
        violations.append("outside_m3")
    if rw_sat_frac_eval > 0.0:
        violations.append("zero_rw_saturation_A3")
    if gamma_min < 0.85:
        violations.append("observability_A4")
    if delta_h_p90 > 0.55 or h_min_true < 0.15:
        violations.append("rls_fidelity_A2")
    if omega_c_att <= 0.0 or entry_att_deg > omega_c_att:
        violations.append("entry_omega_c")
    if w_bg_p90 > 0.025:
        violations.append("disturbance_A1_A6")

    return {
        "fault_sample_id": item["fault_sample_id"],
        "cohort": item["cohort"],
        "stratum": item["stratum"],
        "sample_seed": sample_seed,
        "onset_s": onset_s,
        "eval_start_s": eval_start_s,
        "att10_rms_deg": att10_rms,
        "att7z_rms_deg": att7z_rms,
        "excess_deg": excess_deg,
        "max_pointwise_diff_deg": max_pt_diff,
        "entry_att_deg": entry_att_deg,
        "max_att_eval_deg": max_att_eval,
        "v_lyap_entry": v_lyap_entry,
        "v_lyap_max_eval": v_lyap_max_eval,
        "c_2deg": float(model.c_envelope_2deg),
        "gamma_obs_min_eval": gamma_min,
        "gamma_obs_med_eval": gamma_med,
        "gamma_obs_ge_085_frac_eval": gamma_frac_085,
        "delta_h_med_eval": delta_h_med,
        "delta_h_p90_eval": delta_h_p90,
        "delta_h_max_eval": delta_h_max,
        "h_min_true_eval": h_min_true,
        "w_bg_p90_nm": w_bg_p90,
        "w_bg_max_nm": w_bg_max,
        "m3_frac_eval": m3_frac_eval,
        "rw_sat_frac_eval": rw_sat_frac_eval,
        "omega_c_att_deg": omega_c_att,
        "g_l1_at_gamma_min_deg_per_nm": g_l1_at_min,
        "b_baseline_deg": float(budget_base["b_l1_deg"]),
        "b_ep_wbg003_deg": float(b_ep_wbg003),
        "b_ep_meas_deg": float(b_ep_meas),
        "b_ep_hmin1_deg": float(b_ep_hmin1),
        "in_p6_domain": len(violations) == 0,
        "domain_violations": violations,
        "passes_b_baseline": excess_deg <= float(budget_base["b_l1_deg"]),
        "passes_b_ep_wbg003": excess_deg <= b_ep_wbg003,
        "passes_b_ep_meas": excess_deg <= b_ep_meas,
    }


def _summarize_e35_m3(rows: list[dict[str, str]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    arms = ("A7Z_zero_residual", "A10_ccr_v3", "v2_A7_ccr_v2_eso_eps0.06")
    for arm in arms:
        for subset_name, filt in (
            ("val_pooled", lambda r: r["region"] == "val" and r["oracle_label"] == "controllable"),
            (
                "val_paired_139",
                lambda r: (
                    r["region"] == "val"
                    and r["cohort"] in ("sobol", "hard_infeas_probe")
                    and r["oracle_label"] == "controllable"
                ),
            ),
            (
                "train_sobol",
                lambda r: r["region"] == "train" and r["oracle_label"] == "controllable",
            ),
        ):
            sub = [r for r in rows if r["controller_arm"] == arm and filt(r)]
            fa_rows = [r for r in sub if r["infeasibility_detected"] == "True"]
            nom_fa = [r for r in fa_rows if r["stratum"] == "nominal"]
            fault_fa = [r for r in fa_rows if r["stratum"] != "nominal"]
            pre_onset = [
                r
                for r in fault_fa
                if np.isfinite(float(r["m3_auth_infeas_latch_time_s"] or "nan"))
                and float(r["m3_auth_infeas_latch_time_s"]) < float(r["onset_s"])
            ]
            latch_times = sorted(
                float(r["m3_auth_infeas_latch_time_s"])
                for r in fa_rows
                if r["m3_auth_infeas_latch_time_s"]
                and np.isfinite(float(r["m3_auth_infeas_latch_time_s"]))
            )
            rl_active_sub = [r for r in sub if float(r["mean_rl_torque_nm"]) > 1e-6]
            rl_zero_sub = [r for r in sub if float(r["mean_rl_torque_nm"]) <= 1e-6]
            out[f"{arm}__{subset_name}"] = {
                "n": len(sub),
                "fa_count": len(fa_rows),
                "fa_pct": round(100.0 * len(fa_rows) / max(1, len(sub)), 4),
                "nominal_fa_count": len(nom_fa),
                "pre_onset_faulted_fa_count": len(pre_onset),
                "post_onset_faulted_fa_count": len(fault_fa) - len(pre_onset),
                "median_latch_time_s": (
                    round(float(np.median(latch_times)), 4) if latch_times else None
                ),
                "m3_any_entry_count": sum(1 for r in sub if float(r["m3_fraction"]) > 0.0),
                "fa_among_rl_gt_0": sum(
                    1 for r in rl_active_sub if r["infeasibility_detected"] == "True"
                ),
                "n_rl_gt_0": len(rl_active_sub),
                "fa_among_rl_eq_0": sum(
                    1 for r in rl_zero_sub if r["infeasibility_detected"] == "True"
                ),
                "n_rl_eq_0": len(rl_zero_sub),
                "fa_sample_ids": [r["fault_sample_id"] for r in fa_rows[:15]],
            }
    return out


def _audit_subsetsim_and_fa_traces(
    sc_cfg: Any, model: Any, policy: TorchMLPResidualPolicy
) -> dict[str, Any]:
    rows = list(csv.DictReader(E035_CSV.open(encoding="utf-8")))
    by_id: dict[str, dict[str, str]] = {}
    for r in rows:
        if r["controller_arm"] == "A10_ccr_v3":
            by_id[r["fault_sample_id"]] = r

    subset_details: dict[str, Any] = {}
    for fid in SUBSETSIM_CASES:
        r = by_id[fid]
        u = np.asarray(json.loads(r["unit_vector"]), dtype=np.float64)
        sseed = int(r["sample_seed"])
        fs = decode_unit_vector(
            u, region=r["region"], stratum=r["stratum"], sample_seed=sseed, duration_s=160.0
        )
        spec = fs.to_scenario_spec()
        events_desc = [
            {
                "fault_type": ev.fault_type,
                "target_index": ev.target_index,
                "start_s": ev.start_s,
                "end_s": ev.end_s,
                "ramp_s": ev.ramp_s,
                "severity": ev.severity,
            }
            for ev in spec.events
        ]
        st_end = max(
            (spec.duration_s if ev.end_s is None else float(ev.end_s))
            for ev in spec.events
            if ev.fault_type == "star_tracker_dropout"
        )
        onset_s = float(min((ev.start_s for ev in spec.events), default=0.0))
        eval_start_s = max(40.0, onset_s + 20.0)
        d10 = _run_detailed_episode(
            sc_cfg=sc_cfg,
            model=model,
            spec=spec,
            sample_seed=sseed,
            arm_id="A10_ccr_v3",
            eps_g_nm=0.015,
            policy=policy,
        )
        d7z = _run_detailed_episode(
            sc_cfg=sc_cfg,
            model=model,
            spec=spec,
            sample_seed=sseed,
            arm_id="A7Z_zero_residual",
            eps_g_nm=0.015,
            policy=None,
        )
        t = d10["times"]
        m_eval = t >= eval_start_s
        m_post_st = t >= (st_end + 10.0)
        att10_rms = float(np.sqrt(np.mean(d10["att_errs"][m_eval] ** 2)))
        att7z_rms = float(np.sqrt(np.mean(d7z["att_errs"][m_eval] ** 2)))
        post_st_10 = float(np.sqrt(np.mean(d10["att_errs"][m_post_st] ** 2)))
        post_st_7z = float(np.sqrt(np.mean(d7z["att_errs"][m_post_st] ** 2)))
        gamma_min = float(np.min(d10["gammas"][m_eval]))
        delta_h_p90 = float(np.percentile(d10["delta_hs"][m_eval], 90))
        delta_h_max = float(np.max(d10["delta_hs"][m_eval]))
        h_min_true = float(np.min(d10["h_mins"][m_eval]))
        w_bg_p90 = float(np.percentile(d10["resid_bg"][m_eval], 90))
        g_l1 = _compute_l1_gain_at_gamma(model, gamma_min)
        b_base = float(
            evaluate_eps_g_budget(model, eps_g_nm=0.015, h_min=1.0, delta_h=0.15, w_bg_nm=0.003)[
                "b_l1_deg"
            ]
        )
        b_ep_hmin = g_l1 * ((1.0 + delta_h_p90) * h_min_true * 0.015 + max(0.003, w_bg_p90))
        b_ep_hmin_w003 = g_l1 * ((1.0 + delta_h_p90) * h_min_true * 0.015 + 0.003)
        b_ep_h1_w003 = g_l1 * ((1.0 + delta_h_p90) * 1.0 * 0.015 + 0.003)
        k_peak = int(np.argmax(d10["att_errs"] * m_eval))
        subset_details[fid] = {
            "sample_seed": sseed,
            "events": events_desc,
            "eval_start_s": eval_start_s,
            "st_dropout_end_s": st_end,
            "a10_rms_deg": att10_rms,
            "a7z_rms_deg": att7z_rms,
            "excess_deg": att10_rms - att7z_rms,
            "post_st_a10_rms_deg": post_st_10,
            "post_st_a7z_rms_deg": post_st_7z,
            "post_st_excess_deg": post_st_10 - post_st_7z,
            "max_pointwise_diff_eval_deg": float(
                np.max(np.abs(d10["att_errs"][m_eval] - d7z["att_errs"][m_eval]))
            ),
            "a10_peak_eval_deg": float(np.max(d10["att_errs"][m_eval])),
            "a10_peak_eval_time_s": float(t[k_peak]),
            "a10_peak_rl_norm_nm": float(d10["rl_norms"][k_peak]),
            "a10_peak_m3": bool(d10["m3_flags"][k_peak]),
            "a7z_peak_eval_deg": float(np.max(d7z["att_errs"][m_eval])),
            "v_lyap_max_eval": float(np.max(d10["v_lyap"][m_eval])),
            "c_2deg": float(model.c_envelope_2deg),
            "gamma_obs_min_eval": gamma_min,
            "gamma_obs_med_eval": float(np.median(d10["gammas"][m_eval])),
            "gamma_obs_ge_085_frac_eval": float(np.mean(d10["gammas"][m_eval] >= 0.85)),
            "delta_h_med_eval": float(np.median(d10["delta_hs"][m_eval])),
            "delta_h_p90_eval": delta_h_p90,
            "delta_h_max_eval": delta_h_max,
            "h_min_true_eval": h_min_true,
            "w_bg_p90_nm": w_bg_p90,
            "m3_fraction_eval": float(np.mean(d10["m3_flags"][m_eval])),
            "rw_sat_fraction_eval": float(np.mean(d10["rw_sats"][m_eval])),
            "in_p6_validity_domain": False,
            "domain_violations": [
                "observability_A4 (gamma_obs_min < 0.85 during ST dropout)",
                "outside_m3 (M3 active during eval; tau_rl = 0)",
                "rls_fidelity_A2 (false unexcited dead-wheel h_hat=0 -> delta_h_max=1.0)",
                "omega_c_exceeded (peak > 5.72 deg during ST dropout)",
            ],
            "g_l1_at_gamma_min": g_l1,
            "b_baseline_015_1_deg": b_base,
            "b_ep_hmin_w003_deg": b_ep_hmin_w003,
            "b_ep_hmin_meas_wbg_deg": b_ep_hmin,
            "b_ep_h1_w003_deg": b_ep_h1_w003,
            "excess_le_b_baseline": (att10_rms - att7z_rms) <= b_base,
            "excess_le_b_ep_hmin_w003": (att10_rms - att7z_rms) <= b_ep_hmin_w003,
            "excess_le_b_ep_h1_w003": (att10_rms - att7z_rms) <= b_ep_h1_w003,
        }

    # Replay sample M3 false alarms for A10_ccr_v3 (pooled val = 4) and top-5 v2_A7 pre-onset cases
    a10_fa_rows = [
        r
        for r in rows
        if r["controller_arm"] == "A10_ccr_v3"
        and r["region"] == "val"
        and r["oracle_label"] == "controllable"
        and r["infeasibility_detected"] == "True"
    ]
    a10_fa_diag: list[dict[str, Any]] = []
    for r in a10_fa_rows:
        u = np.asarray(json.loads(r["unit_vector"]), dtype=np.float64)
        sseed = int(r["sample_seed"])
        fs = decode_unit_vector(
            u, region=r["region"], stratum=r["stratum"], sample_seed=sseed, duration_s=160.0
        )
        d = _run_detailed_episode(
            sc_cfg=sc_cfg,
            model=model,
            spec=fs.to_scenario_spec(),
            sample_seed=sseed,
            arm_id="A10_ccr_v3",
            eps_g_nm=0.015,
            policy=policy,
        )
        inf_idx = np.flatnonzero(d["auth_inf"])
        k0 = int(inf_idx[0]) if len(inf_idx) > 0 else 0
        a10_fa_diag.append(
            {
                "fault_sample_id": r["fault_sample_id"],
                "stratum": r["stratum"],
                "cohort": r["cohort"],
                "sample_seed": sseed,
                "has_st_dropout": r["has_st_dropout"] == "True",
                "onset_s": float(r["onset_s"]),
                "latch_time_s": float(d["times"][k0]) if len(inf_idx) > 0 else None,
                "min_sv_at_latch": float(d["svs"][k0]) if len(inf_idx) > 0 else None,
                "h_min_true_at_latch": float(d["h_mins"][k0]) if len(inf_idx) > 0 else None,
                "cap_conf_at_latch": float(d["cap_confs"][k0]) if len(inf_idx) > 0 else None,
                "max_def_tot_req": float(np.max(d["def_tot_req"])),
                "max_def_base_req": float(np.max(d["def_base_req"])),
                "max_wall_ema": float(np.max(d["wall_ema_hist"])),
            }
        )

    v2_pre_rows = [
        r
        for r in rows
        if r["controller_arm"] == "v2_A7_ccr_v2_eso_eps0.06"
        and r["region"] == "val"
        and r["cohort"] in ("sobol", "hard_infeas_probe")
        and r["oracle_label"] == "controllable"
        and r["infeasibility_detected"] == "True"
        and r["stratum"] != "nominal"
        and float(r["m3_auth_infeas_latch_time_s"]) < float(r["onset_s"])
    ][:6]
    v2_coupling: list[dict[str, Any]] = []
    for r in v2_pre_rows:
        u = np.asarray(json.loads(r["unit_vector"]), dtype=np.float64)
        sseed = int(r["sample_seed"])
        spec = decode_unit_vector(
            u, region=r["region"], stratum=r["stratum"], sample_seed=sseed, duration_s=160.0
        ).to_scenario_spec()
        dv2 = _run_detailed_episode(
            sc_cfg=sc_cfg,
            model=model,
            spec=spec,
            sample_seed=sseed,
            arm_id="A10_ccr_v3",
            eps_g_nm=0.06,
            policy=policy,
            legacy_v2_supervisor=True,
        )
        dv2_zero = _run_detailed_episode(
            sc_cfg=sc_cfg,
            model=model,
            spec=spec,
            sample_seed=sseed,
            arm_id="A7Z_zero_residual",
            eps_g_nm=0.06,
            policy=None,
            legacy_v2_supervisor=True,
        )
        pre_mask = dv2["times"] < float(r["onset_s"])
        v2_coupling.append(
            {
                "fault_sample_id": r["fault_sample_id"],
                "stratum": r["stratum"],
                "onset_s": float(r["onset_s"]),
                "v2_with_rl_latched_pre": bool(np.any(dv2["auth_inf"][pre_mask])),
                "v2_zero_rl_latched_pre": bool(np.any(dv2_zero["auth_inf"][pre_mask])),
                "max_def_ema_with_rl": float(np.max(dv2["def_ema_hist"][pre_mask])),
                "max_def_ema_zero_rl": float(np.max(dv2_zero["def_ema_hist"][pre_mask])),
                "max_def_inst_tot_req": float(np.max(dv2["def_tot_req"][pre_mask])),
                "max_def_inst_backbone_only": float(np.max(dv2["def_base_req"][pre_mask])),
            }
        )

    return {
        "subsetsim_worst_cases": subset_details,
        "a10_val_pooled_fa_traces": a10_fa_diag,
        "v2_pre_onset_last_command_coupling": v2_coupling,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=10)
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    model = build_bounded_influence_model(sc_cfg)
    policy = TorchMLPResidualPolicy.load(SMOKE_POLICY)

    rows = list(csv.DictReader(E035_CSV.open(encoding="utf-8")))
    m3_summary = _summarize_e35_m3(rows)

    # Extract exact 139 paired val controllable samples (sobol + hard_infeas_probe)
    seen: dict[str, dict[str, Any]] = {}
    for r in rows:
        if (
            r["region"] == "val"
            and r["cohort"] in ("sobol", "hard_infeas_probe")
            and r["oracle_label"] == "controllable"
            and r["controller_arm"] == "A7Z_zero_residual"
        ):
            seen[r["fault_sample_id"]] = {
                "fault_sample_id": r["fault_sample_id"],
                "region": r["region"],
                "stratum": r["stratum"],
                "cohort": r["cohort"],
                "sample_seed": int(r["sample_seed"]),
                "unit_vector": json.loads(r["unit_vector"]),
            }
    paired_139 = sorted(
        seen.values(), key=lambda x: (x["cohort"], x["sample_seed"], x["fault_sample_id"])
    )
    assert len(paired_139) == 139, f"Expected 139 paired samples, got {len(paired_139)}"

    print("[1/4] Running SubsetSim + FA detailed trace audit...", flush=True)
    detailed_traces = _audit_subsetsim_and_fa_traces(sc_cfg, model, policy)
    print(
        "[1/4] Done SubsetSim + FA traces:",
        {k: round(v["excess_deg"], 4) for k, v in detailed_traces["subsetsim_worst_cases"].items()},
        flush=True,
    )

    # All val_paired_139 rows where v2_A7 triggered FA (plus compare v2_A7Z tau_rl=0 on all 139)
    v2_fa_ids = {
        r["fault_sample_id"]
        for r in rows
        if r["controller_arm"] == "v2_A7_ccr_v2_eso_eps0.06"
        and r["region"] == "val"
        and r["cohort"] in ("sobol", "hard_infeas_probe")
        and r["oracle_label"] == "controllable"
        and r["infeasibility_detected"] == "True"
    }

    cache_eps025 = args.out_dir / "_cache_eps025.json"
    cache_h4 = args.out_dir / "_cache_h4.json"
    cache_v2z = args.out_dir / "_cache_v2_a7z.json"

    with concurrent.futures.ProcessPoolExecutor(
        max_workers=args.workers,
        initializer=_init_worker,
        initargs=(str(SPACECRAFT_YAML), str(SMOKE_POLICY)),
    ) as ex:
        if cache_eps025.exists():
            eps025_results = json.loads(cache_eps025.read_text(encoding="utf-8"))
        else:
            print(
                f"[2/4] Running A10-eps0.025 on {len(paired_139)} val paired samples...",
                flush=True,
            )
            eps025_results = list(ex.map(_eval_eps025_worker, paired_139))
            cache_eps025.write_text(json.dumps(eps025_results), encoding="utf-8")

        if cache_h4.exists():
            h4_pair_results = json.loads(cache_h4.read_text(encoding="utf-8"))
        else:
            print(
                f"[3/4] Running H4 A10 vs A7Z replay on {len(paired_139)} val paired samples...",
                flush=True,
            )
            h4_pair_results = list(ex.map(_h4_pair_worker, paired_139))
            cache_h4.write_text(json.dumps(h4_pair_results), encoding="utf-8")

        if cache_v2z.exists():
            v2_a7z_results = json.loads(cache_v2z.read_text(encoding="utf-8"))
        else:
            v2_fa_items = [x for x in paired_139 if x["fault_sample_id"] in v2_fa_ids]
            print(
                f"[4/4] Running v2_A7Z (tau_rl=0) on {len(v2_fa_items)} v2_A7 FA samples...",
                flush=True,
            )
            v2_a7z_results = list(ex.map(_eval_v2_a7z_item, v2_fa_items))
            cache_v2z.write_text(json.dumps(v2_a7z_results), encoding="utf-8")

    # Summarize A10-eps0.025 FA stats
    eps025_fa = [r for r in eps025_results if r["infeasibility_detected"]]
    eps025_nom_fa = [r for r in eps025_fa if r["stratum"] == "nominal"]
    eps025_pre_fa = [
        r
        for r in eps025_fa
        if r["stratum"] != "nominal"
        and np.isfinite(r["m3_auth_infeas_latch_time_s"])
        and r["m3_auth_infeas_latch_time_s"] < r["onset_s"]
    ]
    eps025_summary = {
        "n": len(eps025_results),
        "loc_count": sum(1 for r in eps025_results if r["loss_of_control"]),
        "rms_median_deg": float(np.median([r["rms_attitude_err_deg"] for r in eps025_results])),
        "rms_max_deg": float(np.max([r["rms_attitude_err_deg"] for r in eps025_results])),
        "fa_count": len(eps025_fa),
        "fa_pct": round(100.0 * len(eps025_fa) / len(eps025_results), 4),
        "nominal_fa_count": len(eps025_nom_fa),
        "pre_onset_faulted_fa_count": len(eps025_pre_fa),
        "m3_any_entry_count": sum(1 for r in eps025_results if r["m3_fraction"] > 0.0),
        "mean_rl_torque_median_nm": float(
            np.median([r["mean_rl_torque_nm"] for r in eps025_results])
        ),
        "fa_sample_ids": [r["fault_sample_id"] for r in eps025_fa],
    }
    v2_a7z_summary = {
        "n_v2_a7_fa_replayed": len(v2_a7z_results),
        "v2_a7z_still_fa_count": sum(1 for r in v2_a7z_results if r["infeasibility_detected"]),
        "v2_a7z_eliminated_fa_count": sum(
            1 for r in v2_a7z_results if not r["infeasibility_detected"]
        ),
        "v2_a7z_still_pre_onset": sum(
            1
            for r in v2_a7z_results
            if r["infeasibility_detected"]
            and r["stratum"] != "nominal"
            and np.isfinite(r["m3_auth_infeas_latch_time_s"])
            and r["m3_auth_infeas_latch_time_s"] < r["onset_s"]
        ),
    }

    # Summarize H4 139 paired val controllable check
    in_dom = [r for r in h4_pair_results if r["in_p6_domain"]]
    out_dom = [r for r in h4_pair_results if not r["in_p6_domain"]]
    excess_all = [r["excess_deg"] for r in h4_pair_results]
    excess_in_dom = [r["excess_deg"] for r in in_dom]
    violation_counts: dict[str, int] = {}
    for r in out_dom:
        for v in r["domain_violations"]:
            violation_counts[v] = violation_counts.get(v, 0) + 1

    m3_out = {
        "e35_m3_summary": m3_summary,
        "a10_eps0025_val_paired_139": eps025_summary,
        "v2_a7z_tau_rl_zero_on_v2_a7_fa": v2_a7z_summary,
        "a10_val_pooled_fa_traces": detailed_traces["a10_val_pooled_fa_traces"],
        "v2_pre_onset_last_command_coupling": detailed_traces["v2_pre_onset_last_command_coupling"],
        "a10_eps0025_per_sample": eps025_results,
    }
    h4_out = {
        "subsetsim_worst_cases": detailed_traces["subsetsim_worst_cases"],
        "val_paired_139_h4_summary": {
            "n_total": len(h4_pair_results),
            "n_in_p6_domain": len(in_dom),
            "n_out_p6_domain": len(out_dom),
            "domain_violation_counts": violation_counts,
            "in_domain_passes_b_ep_wbg003": sum(1 for r in in_dom if r["passes_b_ep_wbg003"]),
            "in_domain_passes_b_ep_meas": sum(1 for r in in_dom if r["passes_b_ep_meas"]),
            "in_domain_passes_b_baseline": sum(1 for r in in_dom if r["passes_b_baseline"]),
            "all_passes_b_ep_meas": sum(1 for r in h4_pair_results if r["passes_b_ep_meas"]),
            "max_excess_all_deg": float(np.max(excess_all)),
            "p95_excess_all_deg": float(np.percentile(excess_all, 95)),
            "median_excess_all_deg": float(np.median(excess_all)),
            "max_excess_in_domain_deg": float(np.max(excess_in_dom)) if in_dom else None,
            "p95_excess_in_domain_deg": float(np.percentile(excess_in_dom, 95)) if in_dom else None,
            "delta_h_p90_quantiles_all": {
                "p50": float(np.percentile([r["delta_h_p90_eval"] for r in h4_pair_results], 50)),
                "p75": float(np.percentile([r["delta_h_p90_eval"] for r in h4_pair_results], 75)),
                "p90": float(np.percentile([r["delta_h_p90_eval"] for r in h4_pair_results], 90)),
                "max": float(np.max([r["delta_h_p90_eval"] for r in h4_pair_results])),
            },
            "w_bg_p90_quantiles_nm": {
                "p50": float(np.percentile([r["w_bg_p90_nm"] for r in h4_pair_results], 50)),
                "p75": float(np.percentile([r["w_bg_p90_nm"] for r in h4_pair_results], 75)),
                "p90": float(np.percentile([r["w_bg_p90_nm"] for r in h4_pair_results], 90)),
                "max": float(np.max([r["w_bg_p90_nm"] for r in h4_pair_results])),
            },
            "top_5_excess": sorted(
                h4_pair_results, key=lambda x: x["excess_deg"], reverse=True
            )[:5],
        },
        "val_paired_139_rows": h4_pair_results,
    }

    (args.out_dir / "m3_false_alarm_vs_residual.json").write_text(
        json.dumps(m3_out, indent=2), encoding="utf-8"
    )
    (args.out_dir / "h4_a10_subsetsim_audit.json").write_text(
        json.dumps(h4_out, indent=2), encoding="utf-8"
    )
    for tmp_p in (cache_eps025, cache_h4, cache_v2z):
        if tmp_p.exists():
            tmp_p.unlink()
    print(
        json.dumps(
            {
                "m3_summary": m3_summary,
                "a10_eps0025": eps025_summary,
                "v2_a7z_tau_rl_zero_on_v2_a7_fa": v2_a7z_summary,
                "h4_139": {
                    k: v
                    for k, v in h4_out["val_paired_139_h4_summary"].items()
                    if k != "top_5_excess"
                },
                "subsetsim_keys": list(h4_out["subsetsim_worst_cases"].keys()),
            },
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
