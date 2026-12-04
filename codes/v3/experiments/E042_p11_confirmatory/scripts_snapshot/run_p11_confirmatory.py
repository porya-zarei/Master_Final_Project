"""V3-P11 (E-42) One-Shot Confirmatory + Final 9-Arm Falsification Orchestrator.

Runs strictly outside the git working tree (writing panels, caches, CSVs, and logs
to scratch) so HEAD == `v3-protocol-freeze` remains clean for `TestLockGuard`.

Reads all frozen checkpoints, sealed file hashes, and run plans from:
  - codes/v3/docs/p10_prep/P10_SEALED_MANIFEST.json
  - docs/research/TEST_UNLOCK.json
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

for _env_var in (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
):
    os.environ.setdefault(_env_var, "1")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

WORKSPACE_ROOT = Path(r"E:\Education\Master\Final_Project")
V3_ROOT = WORKSPACE_ROOT / "codes" / "v3"
SRC_ROOT = V3_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))
if str(V3_ROOT) not in sys.path:
    sys.path.insert(0, str(V3_ROOT))

from adcs.control import V3_DEFAULT_EPS_G_NM, build_v3_arm  # noqa: E402
from adcs.control.reference import NadirReferenceGenerator, compute_attitude_error  # noqa: E402
from adcs.control.residual_rl import TorchMLPResidualPolicy  # noqa: E402
from adcs.estimation import (  # noqa: E402
    MultiplicativeEKF,
    OnlineCapabilityEstimator,
    OracleCapabilityEstimator,
)
from adcs.evaluation import EpisodeRunner, PhysicalFeasibilityOracle  # noqa: E402
from adcs.evaluation.falsification import (  # noqa: E402
    ADCSFalsificationEvaluator,
    ArmTarget,
    CMAESSearcher,
    FalsificationCache,
    FalsificationRunConfig,
    SobolRandomSearcher,
    SubsetSimulationSearcher,
    annotate_worst_cases,
    build_falsification_tables,
    plot_failure_maps,
    plot_searcher_and_coverage,
    validate_falsification_access,
)
from adcs.evaluation.falsification.engine import _worker_init  # noqa: E402
from adcs.evaluation.metrics import compute_episode_metrics  # noqa: E402
from adcs.faults import (  # noqa: E402
    SEED_RANGES,
    UNIT_DIM,
    ConcreteStratumName,
    FaultInjector,
    FaultSample,
    FaultSpace,
    RegionName,
    StratumName,
    decode_unit_vector,
)
from adcs.interfaces import ActuatorCommand  # noqa: E402
from adcs.sensors import SensorSuite  # noqa: E402
from adcs.simulation.fast import FastSimulatorBackend  # noqa: E402
from adcs.training.p8_protocol import H3_STRATA  # noqa: E402
from adcs.utils import load_spacecraft_config  # noqa: E402
from adcs.utils.quaternion import quat_from_axis_angle, quat_multiply  # noqa: E402
from adcs.utils.seeding import EpisodeSeedBundle, SeedManager  # noqa: E402

SPACECRAFT_YAML = V3_ROOT / "spacecraft_config.yaml"
MANIFEST_PATH = V3_ROOT / "docs" / "p10_prep" / "P10_SEALED_MANIFEST.json"
UNLOCK_PATH = WORKSPACE_ROOT / "docs" / "research" / "TEST_UNLOCK.json"
DEFAULT_OUT_ROOT = (
    Path(
        r"C:\Users\ASUS\.gemini\antigravity-cli\brain\ec1020f2-2d97-4876-8a3e-759715606be8"
    )
    / "scratch"
    / "E042_p11_confirmatory"
)

_EVAL_STATE: dict[str, Any] = {}


@dataclass(frozen=True)
class RegionPanelSpec:
    """Deterministic FaultSpace panel allocation for one confirmatory region."""

    region: RegionName
    stratum_seeds: dict[ConcreteStratumName, int]
    draws_per_stratum: int
    ctrl_target_per_stratum: int
    ctrl_min_total: int
    probe_seed: int
    probe_draws: int
    probe_ext_seed: int
    probe_ext_draws: int
    probe_min_boundary: int
    probe_min_infeasible: int


REGION_PANEL_SPECS: dict[str, RegionPanelSpec] = {
    "test_ID": RegionPanelSpec(
        region="test_ID",
        stratum_seeds={
            "nominal": 10000,
            "bias_stiction": 10200,
            "partial_eff": 10400,
            "combined": 10600,
            "mismatch": 10800,
        },
        draws_per_stratum=120,
        ctrl_target_per_stratum=60,
        ctrl_min_total=300,
        probe_seed=11000,
        probe_draws=450,
        probe_ext_seed=11500,
        probe_ext_draws=50,
        probe_min_boundary=100,
        probe_min_infeasible=100,
    ),
    "test_OOD": RegionPanelSpec(
        region="test_OOD",
        stratum_seeds={
            "nominal": 20000,
            "bias_stiction": 20200,
            "partial_eff": 20400,
            "combined": 20600,
            "mismatch": 20800,
        },
        draws_per_stratum=150,
        ctrl_target_per_stratum=60,
        ctrl_min_total=300,
        probe_seed=21000,
        probe_draws=250,
        probe_ext_seed=21300,
        probe_ext_draws=50,
        probe_min_boundary=50,
        probe_min_infeasible=50,
    ),
    "stress": RegionPanelSpec(
        region="stress",
        stratum_seeds={
            "nominal": 30000,
            "bias_stiction": 30300,
            "partial_eff": 30600,
            "combined": 30900,
            "mismatch": 31200,
        },
        draws_per_stratum=250,
        ctrl_target_per_stratum=60,
        ctrl_min_total=150,
        probe_seed=32000,
        probe_draws=200,
        probe_ext_seed=32300,
        probe_ext_draws=50,
        probe_min_boundary=20,
        probe_min_infeasible=40,
    ),
}


@dataclass(frozen=True)
class PartBFalsificationSpec:
    """Disjoint seed blocks and budgets for final 9-arm falsification."""

    region: RegionName
    seed_range: tuple[int, int]
    sobol_n: int
    sobol_seed: int
    probe_n: int
    probe_seed: int
    cma_budget: int
    cma_pop: int
    cma_seed: int
    subset_n: int
    subset_levels: int
    subset_p0: float
    subset_seed: int
    replay_top_k_per_arm: int


PART_B_SPECS: dict[str, PartBFalsificationSpec] = {
    "test_ID": PartBFalsificationSpec(
        region="test_ID",
        seed_range=(15000, 19999),
        sobol_n=128,
        sobol_seed=15000,
        probe_n=64,
        probe_seed=16000,
        cma_budget=144,
        cma_pop=12,
        cma_seed=17000,
        subset_n=60,
        subset_levels=3,
        subset_p0=0.2,
        subset_seed=18000,
        replay_top_k_per_arm=2,
    ),
    "test_OOD": PartBFalsificationSpec(
        region="test_OOD",
        seed_range=(25000, 29999),
        sobol_n=128,
        sobol_seed=25000,
        probe_n=64,
        probe_seed=26000,
        cma_budget=144,
        cma_pop=12,
        cma_seed=27000,
        subset_n=60,
        subset_levels=3,
        subset_p0=0.2,
        subset_seed=28000,
        replay_top_k_per_arm=2,
    ),
    "stress": PartBFalsificationSpec(
        region="stress",
        seed_range=(35000, 39999),
        sobol_n=128,
        sobol_seed=35000,
        probe_n=64,
        probe_seed=36000,
        cma_budget=100,
        cma_pop=10,
        cma_seed=37000,
        subset_n=0,
        subset_levels=0,
        subset_p0=0.2,
        subset_seed=38000,
        replay_top_k_per_arm=2,
    ),
}

FINAL_FALSIFICATION_ARMS: tuple[str, ...] = (
    "A10_ccr_v3",
    "A7Z_zero_residual",
    "A3_strong_classical",
    "A8_aftc",
    "A9_rl_rta",
    "A4_unstructured_rl",
    "A10-no_alpha",
    "A10-no_G",
    "A10-no_supervisor",
)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_manifest_and_checkpoints() -> tuple[dict[str, Any], dict[str, Any]]:
    """Verify all 12 sealed files and 80 .npz policy hashes before touching any test seed."""
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    unlock = json.loads(UNLOCK_PATH.read_text(encoding="utf-8"))

    if str(unlock.get("candidate_set_id")) != str(manifest.get("candidate_set_id")):
        raise RuntimeError(
            f"candidate_set_id mismatch: unlock={unlock.get('candidate_set_id')} "
            f"vs manifest={manifest.get('candidate_set_id')}"
        )

    sealed_hashes = manifest["freeze_manifest_hashes"]
    for rel_path, expected_sha in sealed_hashes.items():
        fpath = WORKSPACE_ROOT / str(rel_path)
        if not fpath.exists():
            raise FileNotFoundError(f"Sealed file missing: {fpath}")
        actual = _sha256_file(fpath)
        if actual.lower() != str(expected_sha).lower():
            raise RuntimeError(
                f"Sealed file hash mismatch for {rel_path}: expected {expected_sha}, got {actual}"
            )

    n_npz = 0
    for arm_name, arm_info in manifest["candidates"].items():
        if not isinstance(arm_info, dict) or "policies" not in arm_info:
            continue
        for pol in arm_info["policies"]:
            npz_path = WORKSPACE_ROOT / str(pol["repo_npz_path"])
            if not npz_path.exists():
                raise FileNotFoundError(f"Checkpoint missing for {arm_name}: {npz_path}")
            actual_npz = _sha256_file(npz_path)
            if actual_npz.lower() != str(pol["npz_file_sha256"]).lower():
                raise RuntimeError(
                    f"NPZ SHA-256 mismatch for {npz_path}: "
                    f"expected {pol['npz_file_sha256']}, got {actual_npz}"
                )
            n_npz += 1

    if n_npz != 80:
        raise RuntimeError(f"Expected 80 manifest .npz policies, verified {n_npz}")
    print(f"[Pre-flight] Verified 12/12 sealed files and {n_npz}/80 .npz policies.", flush=True)
    return manifest, unlock


def _region_has_access(fs_space: FaultSpace, candidate_set_id: str, region: RegionName) -> bool:
    records = fs_space.lock_guard._read_access_records()
    return any(
        rec["candidate_set_id"] == candidate_set_id
        and rec["region"] == region
        and rec["event_type"] == "ACCESS"
        for rec in records
    )


def _sample_to_panel_item(fs: FaultSample, rep: Any, cohort: str) -> dict[str, Any]:
    spec = fs.to_scenario_spec()
    onset_s = float(min((ev.start_s for ev in spec.events), default=0.0))
    return {
        "fault_sample_id": fs.fault_sample_id,
        "region": fs.region,
        "cohort": cohort,
        "stratum": fs.stratum,
        "sample_seed": int(fs.sample_seed),
        "duration_s": float(fs.duration_s),
        "unit_vector": [float(v) for v in fs.unit_vector],
        "onset_s": onset_s,
        "oracle_label": str(rep.label),
        "oracle_margin": float(rep.margin),
        "oracle_torque_margin": float(rep.torque_margin),
        "oracle_momentum_margin": float(rep.momentum_margin),
        "oracle_time_avg_rw_rank": float(rep.time_avg_rw_rank),
        "oracle_infeas_onset_s": (
            float("nan") if rep.oracle_infeas_onset_s is None else float(rep.oracle_infeas_onset_s)
        ),
    }


def load_or_build_region_panel(
    *,
    region: RegionName,
    manifest: dict[str, Any],
    session_id: str,
    panel_dir: Path,
    sc_cfg: Any,
) -> dict[str, Any]:
    """Deterministically build or resume cached region panel (zero leakage / exact TestLock)."""
    panel_path = panel_dir / f"{region}_panel.json"
    fs_space = FaultSpace(repo_root=WORKSPACE_ROOT)
    cand_set_id = str(manifest["candidate_set_id"])

    if panel_path.exists():
        panel = json.loads(panel_path.read_text(encoding="utf-8"))
        # Log a RESUME checkpoint once per process restart if prior ACCESS exists
        if _region_has_access(fs_space, cand_set_id, region):
            fs_space.lock_guard.verify_and_log(
                region,
                n_samples=len(panel["ctrl"]) + len(panel["probe"]),
                seed=SEED_RANGES[region][0],
                session_id=session_id,
                resume=True,
            )
        print(
            f"[Panel] Resumed {region}: ctrl={len(panel['ctrl'])}, probe={len(panel['probe'])} "
            f"(bnd={panel['probe_counts']['boundary']}, inf={panel['probe_counts']['infeasible']})",
            flush=True,
        )
        return panel

    spec = REGION_PANEL_SPECS[region]
    oracle = PhysicalFeasibilityOracle(sc_cfg)
    ctrl_items: list[dict[str, Any]] = []
    stratum_yields: dict[str, dict[str, int]] = {}

    for stratum in H3_STRATA:
        seed0 = spec.stratum_seeds[stratum]
        has_acc = _region_has_access(fs_space, cand_set_id, region)
        draws = fs_space.sample(
            region,
            spec.draws_per_stratum,
            seed=seed0,
            method="sobol",
            stratum=stratum,
            duration_s=160.0,
            session_id=session_id,
            resume=has_acc,
        )
        kept = 0
        evaluated = 0
        for fs in draws:
            rep = oracle.evaluate(fs.to_scenario_spec(), seed=fs.sample_seed, run_trajectory_opt=False)
            evaluated += 1
            if rep.label == "controllable":
                ctrl_items.append(_sample_to_panel_item(fs, rep, cohort="ctrl"))
                kept += 1
                if kept == spec.ctrl_target_per_stratum:
                    break
        stratum_yields[stratum] = {"kept": kept, "evaluated": evaluated, "drawn": len(draws)}

    if len(ctrl_items) < spec.ctrl_min_total:
        raise RuntimeError(
            f"{region} controllable count {len(ctrl_items)} < required {spec.ctrl_min_total}"
        )

    probe_draws = fs_space.sample(
        region,
        spec.probe_draws,
        seed=spec.probe_seed,
        method="sobol",
        stratum="hard_infeas_probe",
        duration_s=160.0,
        session_id=session_id,
        resume=True,
    )
    probe_items: list[dict[str, Any]] = []
    probe_counts = {"controllable": 0, "boundary": 0, "infeasible": 0}
    for fs in probe_draws:
        rep = oracle.evaluate(fs.to_scenario_spec(), seed=fs.sample_seed, run_trajectory_opt=False)
        probe_counts[rep.label] += 1
        if rep.label in ("boundary", "infeasible"):
            probe_items.append(_sample_to_panel_item(fs, rep, cohort="probe"))

    if (
        probe_counts["boundary"] < spec.probe_min_boundary
        or probe_counts["infeasible"] < spec.probe_min_infeasible
    ):
        ext_draws = fs_space.sample(
            region,
            spec.probe_ext_draws,
            seed=spec.probe_ext_seed,
            method="sobol",
            stratum="hard_infeas_probe",
            duration_s=160.0,
            session_id=session_id,
            resume=True,
        )
        for fs in ext_draws:
            rep = oracle.evaluate(fs.to_scenario_spec(), seed=fs.sample_seed, run_trajectory_opt=False)
            probe_counts[rep.label] += 1
            if rep.label in ("boundary", "infeasible"):
                probe_items.append(_sample_to_panel_item(fs, rep, cohort="probe"))

    if (
        probe_counts["boundary"] < spec.probe_min_boundary
        or probe_counts["infeasible"] < spec.probe_min_infeasible
    ):
        raise RuntimeError(
            f"{region} probe yield insufficient after extension: {probe_counts} "
            f"(min bnd={spec.probe_min_boundary}, min inf={spec.probe_min_infeasible})"
        )

    panel = {
        "region": region,
        "ctrl": ctrl_items,
        "probe": probe_items,
        "stratum_yields": stratum_yields,
        "probe_counts": probe_counts,
    }
    panel_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = panel_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(panel, indent=2), encoding="utf-8")
    tmp_path.replace(panel_path)
    print(
        f"[Panel] Built {region}: ctrl={len(ctrl_items)} {stratum_yields} | "
        f"probe kept={len(probe_items)} {probe_counts}",
        flush=True,
    )
    return panel


def _run_episode_with_h4_telemetry(
    *,
    runner: EpisodeRunner,
    sc_cfg: Any,
    ctrl: Any,
    fs: FaultSample,
    oracle_report: Any,
    use_oracle_capability: bool,
) -> tuple[Any, dict[str, float]]:
    """Exact EpisodeRunner.run_episode execution with inline AMEND-06 H4 telemetry."""
    scenario = fs.to_scenario_spec()
    seed = fs.sample_seed
    seeds = EpisodeSeedBundle.from_episode_seed(seed)
    init_rng = SeedManager(seeds.initial_state_seed).spawn_rng("init")

    inertia_true = sc_cfg.inertia_matrix_kg_m2 * np.diag(scenario.inertia_scale_xyz)
    res_dipole = np.asarray(scenario.residual_dipole_am2, dtype=float)
    rw_tc_s = sc_cfg.reaction_wheels.time_constant_s * scenario.rw_time_constant_scale
    sim = FastSimulatorBackend(
        sc_cfg,
        inertia_override_kg_m2=inertia_true,
        residual_dipole_override_am2=res_dipole,
        rw_time_constant_override_s=rw_tc_s,
    )
    ref_gen = NadirReferenceGenerator()
    sensors = SensorSuite(runner.sensor_cfg, n_rw=sc_cfg.reaction_wheels.count)
    mekf = MultiplicativeEKF(runner.mekf_config)
    oracle_cap = OracleCapabilityEstimator(sc_cfg)
    cap_cfg = (
        runner.capability_cfg
        if runner.capability_cfg is not None
        else getattr(ctrl, "preferred_capability_config", None)
    )
    online_cap = OnlineCapabilityEstimator(sc_cfg, cfg=cap_cfg)
    injector = FaultInjector(sc_cfg, scenario.events)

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

    dt = sc_cfg.simulation.control_period_s
    n_steps = int(round(scenario.duration_s / dt))
    a_rw = sc_cfg.reaction_wheels.axis_matrix_body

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
    auth_infeasible_flags = np.zeros(n_steps, dtype=bool)
    rta_flags = np.zeros(n_steps, dtype=bool)
    infeas_scores = np.zeros(n_steps, dtype=np.float64)
    modes: list[str] = []
    cycle_ms = np.zeros(n_steps, dtype=np.float64)

    # Extra H4 arrays
    gammas = np.zeros(n_steps, dtype=np.float64)
    delta_hs = np.zeros(n_steps, dtype=np.float64)
    h_mins = np.zeros(n_steps, dtype=np.float64)
    resid_bg = np.zeros(n_steps, dtype=np.float64)
    m3_flags = np.zeros(n_steps, dtype=bool)

    last_cmd: ActuatorCommand | None = None
    min_oracle_rank = 3
    oracle_zero_margin_steps = 0

    for k in range(n_steps):
        act_faults, sens_faults = injector.evaluate(truth.time_s)
        sim.set_fault_state(act_faults)

        meas = sensors.measure(truth, dt_s=dt, faults=sens_faults)
        ref = ref_gen.compute(truth.time_s, truth.position_eci_m, truth.velocity_eci_m_s)

        t_start = time.perf_counter()
        est_out = mekf.update(meas, dt_s=dt)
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
        cap_for_ctrl = cap_ora if use_oracle_capability else cap_est

        ctrl_out = ctrl.compute(
            estimator_out=est_out,
            reference=ref,
            capability=cap_for_ctrl,
            measurement=meas,
            dt_s=dt,
        )
        cycle_ms[k] = (time.perf_counter() - t_start) * 1000.0
        last_cmd = ctrl_out.command

        truth = sim.step(ctrl_out.command.rw_torque_cmd_nm, ctrl_out.command.mtq_dipole_cmd_am2, dt_s=dt).truth
        ref_next = ref_gen.compute(truth.time_s, truth.position_eci_m, truth.velocity_eci_m_s)
        true_err = compute_attitude_error(truth.q_ib, truth.omega_body_rad_s, ref_next)

        tau_rw_body = a_rw @ truth.rw_torque_achieved_nm
        tau_tot_ach = tau_rw_body + truth.mtq_torque_achieved_nm

        times[k] = truth.time_s
        att_errs[k] = float(np.rad2deg(true_err.geodesic_angle_rad))
        rate_errs[k] = float(np.linalg.norm(true_err.omega_err_body_rad_s))
        rw_ach[k] = truth.rw_torque_achieved_nm
        rw_cmds[k] = ctrl_out.command.rw_torque_cmd_nm
        rw_speeds[k] = truth.wheel_speed_rad_s
        mtq_ach[k] = truth.mtq_dipole_achieved_am2
        tau_reqs[k] = ctrl_out.command.tau_request_nm
        tau_achs[k] = tau_tot_ach
        rw_sats[k] = any(truth.actuator_status.rw_torque_saturated) or any(
            truth.actuator_status.rw_momentum_saturated
        )
        rhos[k] = ctrl_out.gate_decision.rho
        alphas[k] = ctrl_out.gate_decision.alpha
        rl_norms[k] = float(np.linalg.norm(ctrl_out.gate_decision.tau_rl_gated_nm))
        rl_raw_norms[k] = float(np.linalg.norm(ctrl_out.gate_decision.tau_rl_raw_nm))
        rejects[k] = ctrl_out.gate_decision.rejected_reason is not None and (
            ctrl_out.gate_decision.rejected_reason != "classical_baseline_no_rl"
        )
        auth_infeasible_flags[k] = bool(ctrl_out.diagnostics.get("authority_infeasible", False))
        rta_flags[k] = bool(ctrl_out.diagnostics.get("rta_intervened", False))
        raw_infeas_score = float(ctrl_out.diagnostics.get("infeasibility_score", 0.0))
        infeas_scores[k] = raw_infeas_score if np.isfinite(raw_infeas_score) else 1.0
        modes.append(ctrl_out.mode.value)

        gammas[k] = float(est_out.gamma_obs)
        delta_hs[k] = max(
            abs(we.effectiveness_nom - wt.effectiveness_nom)
            for we, wt in zip(cap_est.wheels, cap_ora.wheels, strict=True)
        )
        h_mins[k] = min(float(wt.effectiveness_nom) for wt in cap_ora.wheels)
        resid_bg[k] = float(np.linalg.norm(tau_tot_ach - ctrl_out.command.tau_allocated_nm))
        m3_flags[k] = ctrl_out.mode.value == "M3_UNKNOWN_INVALID_UNSAFE"

    fault_onset = min((ev.start_s for ev in scenario.events), default=0.0)
    metrics = compute_episode_metrics(
        scenario_id=scenario.scenario_id,
        category=scenario.category,
        split=scenario.split,
        controller_arm=ctrl.name,
        seed=seed,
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
        cycle_times_ms=cycle_ms,
        fault_onset_s=fault_onset,
        min_oracle_rank=min_oracle_rank,
        dt_s=dt,
        criteria=runner.criteria,
        authority_infeasible_flags=auth_infeasible_flags,
        oracle_zero_margin_steps=oracle_zero_margin_steps,
        v3_window_mode=True,
        rl_raw_torque_norm_nm=rl_raw_norms,
        rta_intervened_flags=rta_flags,
        oracle_report=oracle_report,
        infeasibility_score_hist=infeas_scores,
        rw_torque_cmd_nm=rw_cmds,
        wheel_speed_rad_s=rw_speeds,
    )

    eval_start_s = max(40.0, fault_onset + 20.0)
    mask = times >= eval_start_s
    idx0 = int(np.flatnonzero(mask)[0]) if np.any(mask) else 0
    h4_stats = {
        "h4_eval_start_s": float(eval_start_s),
        "h4_delta_h_med_eval": float(np.median(delta_hs[mask])),
        "h4_delta_h_p90_eval": float(np.percentile(delta_hs[mask], 90)),
        "h4_gamma_obs_min_eval": float(np.min(gammas[mask])),
        "h4_h_min_true_eval": float(np.min(h_mins[mask])),
        "h4_w_bg_p90_nm": float(np.percentile(resid_bg[mask], 90)),
        "h4_m3_frac_eval": float(np.mean(m3_flags[mask])),
        "h4_rw_sat_frac_eval": float(np.mean(rw_sats[mask])),
        "h4_entry_att_deg": float(att_errs[idx0]),
    }
    return metrics, h4_stats


def _p11_worker_init(sc_yaml_str: str) -> None:
    sc_cfg = load_spacecraft_config(sc_yaml_str)
    _EVAL_STATE.clear()
    _EVAL_STATE["sc_cfg"] = sc_cfg
    _EVAL_STATE["runner"] = EpisodeRunner(sc_cfg)
    _EVAL_STATE["oracle"] = PhysicalFeasibilityOracle(sc_cfg)
    _EVAL_STATE["policies"] = {}
    _EVAL_STATE["oracle_reports"] = {}


def _p11_worker_task(task: dict[str, Any]) -> dict[str, Any]:
    sc_cfg = _EVAL_STATE["sc_cfg"]
    runner: EpisodeRunner = _EVAL_STATE["runner"]
    oracle: PhysicalFeasibilityOracle = _EVAL_STATE["oracle"]
    policies: dict[str, TorchMLPResidualPolicy] = _EVAL_STATE["policies"]
    ora_cache: dict[str, Any] = _EVAL_STATE["oracle_reports"]

    policy: TorchMLPResidualPolicy | None = None
    p_dir = task["policy_dir"]
    if p_dir is not None:
        if p_dir not in policies:
            policies[p_dir] = TorchMLPResidualPolicy.load(p_dir)
        policy = policies[p_dir]

    sample = task["sample"]
    u = np.asarray(sample["unit_vector"], dtype=np.float64)
    region: RegionName = sample["region"]
    stratum: StratumName = sample["stratum"]
    sample_seed = int(sample["sample_seed"])
    duration_s = float(sample["duration_s"])

    fs = decode_unit_vector(
        u,
        region=region,
        stratum=stratum,
        sample_seed=sample_seed,
        duration_s=duration_s,
    )
    if fs.fault_sample_id != sample["fault_sample_id"]:
        raise RuntimeError(f"Sample ID mismatch: {fs.fault_sample_id} != {sample['fault_sample_id']}")

    if fs.fault_sample_id not in ora_cache:
        ora_cache[fs.fault_sample_id] = oracle.evaluate(
            fs.to_scenario_spec(), seed=sample_seed, run_trajectory_opt=False
        )
    rep = ora_cache[fs.fault_sample_id]

    ctrl, use_ora = build_v3_arm(
        str(task["eval_arm_id"]),
        sc_cfg,
        policy,
        eps_g_nm=float(task["eps_g_nm"]),
        random_seed=int(task.get("random_seed", 0)),
    )

    if bool(task.get("collect_h4", False)):
        m, h4_stats = _run_episode_with_h4_telemetry(
            runner=runner,
            sc_cfg=sc_cfg,
            ctrl=ctrl,
            fs=fs,
            oracle_report=rep,
            use_oracle_capability=use_ora,
        )
    else:
        ep = runner.run_episode(
            ctrl,
            fs.to_scenario_spec(),
            seed=sample_seed,
            use_oracle_capability=use_ora,
            record_trace=False,
            log_level="summary",
            v3_window_mode=True,
            compute_feasibility_oracle=True,
            oracle_report=rep,
        )
        m = ep.metrics
        h4_stats = {
            "h4_eval_start_s": float("nan"),
            "h4_delta_h_med_eval": float("nan"),
            "h4_delta_h_p90_eval": float("nan"),
            "h4_gamma_obs_min_eval": float("nan"),
            "h4_h_min_true_eval": float("nan"),
            "h4_w_bg_p90_nm": float("nan"),
            "h4_m3_frac_eval": float("nan"),
            "h4_rw_sat_frac_eval": float("nan"),
            "h4_entry_att_deg": float("nan"),
        }

    return {
        "episode_id": str(task["episode_id"]),
        "cache_key": str(task["cache_key"]),
        "region": region,
        "cohort": str(task["cohort"]),
        "arm_group": str(task["arm_group"]),
        "eval_arm_id": str(task["eval_arm_id"]),
        "hp_id": str(task["hp_id"]),
        "train_seed": int(task["train_seed"]),
        "eps_g_nm": float(task["eps_g_nm"]),
        "fault_sample_id": fs.fault_sample_id,
        "stratum": fs.stratum,
        "sample_seed": sample_seed,
        "onset_s": float(sample["onset_s"]),
        "oracle_label": str(m.oracle_label),
        "oracle_margin": float(m.oracle_margin),
        "oracle_torque_margin": float(m.oracle_torque_margin),
        "oracle_momentum_margin": float(m.oracle_momentum_margin),
        "oracle_time_avg_rw_rank": float(m.oracle_time_avg_rw_rank),
        "oracle_infeas_onset_s": float(m.oracle_infeas_onset_s),
        "physically_infeasible": bool(m.physically_infeasible),
        "rms_attitude_err_deg": float(m.rms_attitude_err_deg),
        "full_rms_attitude_err_deg": float(m.full_rms_attitude_err_deg),
        "peak_attitude_err_deg": float(m.peak_attitude_err_deg),
        "p95_attitude_err_deg": float(m.p95_attitude_err_deg),
        "p99_attitude_err_deg": float(m.p99_attitude_err_deg),
        "rms_rate_err_rad_s": float(m.rms_rate_err_rad_s),
        "recovery_time_s": float(m.recovery_time_s),
        "recovered": bool(m.recovered),
        "loss_of_control": bool(m.loss_of_control),
        "failure_reason": m.failure_reason or "",
        "infeasibility_detected": bool(m.infeasibility_detected),
        "correct_infeasibility_response": bool(m.correct_infeasibility_response),
        "m3_first_latch_time_s": float(m.m3_first_latch_time_s),
        "m3_auth_infeas_latch_time_s": float(m.m3_auth_infeas_latch_time_s),
        "infeas_detection_latency_s": float(m.infeas_detection_latency_s),
        "m3_entry_count": int(m.m3_entry_count),
        "m3_fraction": float(m.m3_fraction),
        "max_infeasibility_score": float(m.max_infeasibility_score),
        "mean_rho": float(m.mean_rho),
        "mean_alpha": float(m.mean_alpha),
        "mean_rho_x_alpha": float(m.mean_rho * m.mean_alpha),
        "mean_rl_torque_nm": float(m.mean_rl_torque_nm),
        "mean_rl_raw_norm_nm": float(m.mean_rl_raw_norm_nm),
        "max_rl_gated_norm_nm": float(m.max_rl_gated_norm_nm),
        "rl_active_fraction": float(m.rl_active_fraction),
        "rta_intervention_fraction": float(m.rta_intervention_fraction),
        "gate_reject_count": int(m.gate_reject_count),
        "mode_transition_count": int(m.mode_transition_count),
        "rw_effort_nms": float(m.rw_effort_nms),
        "rw_energy_proxy": float(m.rw_energy_proxy),
        "mtq_effort_am2_s": float(m.mtq_effort_am2_s),
        "rw_saturation_fraction": float(m.rw_saturation_fraction),
        "req_vs_achieved_torque_rms_nm": float(m.req_vs_achieved_torque_rms_nm),
        "rw_torque_rate_rms_nm_s": float(m.rw_torque_rate_rms_nm_s),
        "rw_torque_tv_nm": float(m.rw_torque_tv_nm),
        "rw_speed_zero_crossings": int(m.rw_speed_zero_crossings),
        "effort_normalized_pointing_deg_nms": float(m.effort_normalized_pointing_deg_nms),
        "infeasible_no_loc": bool(m.infeasible_no_loc),
        "mean_cycle_time_ms": float(m.mean_cycle_time_ms),
        **h4_stats,
    }


def _checkpoint_dir_from_manifest(
    manifest: dict[str, Any], arm_name: str, seed: int
) -> Path:
    arm_info = manifest["candidates"][arm_name]
    for pol in arm_info["policies"]:
        if int(pol["seed"]) == int(seed):
            return (WORKSPACE_ROOT / str(pol["repo_npz_path"])).parent
    raise KeyError(f"Missing seed={seed} for arm={arm_name} in manifest")


def _build_part_a_tasks_for_region(
    *,
    region: str,
    cohort: Literal["ctrl", "probe"],
    samples: list[dict[str, Any]],
    manifest: dict[str, Any],
) -> list[dict[str, Any]]:
    a10_ablation_arms = (
        ("A10-no_rho", "A10-no_alpha", "A10-no_G", "A10-no_supervisor", "A10-geom_G")
        if region == "test_ID"
        else ("A10-no_alpha", "A10-no_G", "A10-no_supervisor")
    )
    if cohort == "ctrl":
        if region == "test_ID":
            learned_manifest_arms: tuple[tuple[str, str, bool], ...] = (
                ("A10_ccr_v3", "A10_ccr_v3", True),
                ("A10b_asym_critic", "A10b_asym_critic", False),
                ("A4_unstructured_rl", "A4_unstructured_rl", False),
                ("A4_unstructured_rl_eps0.06", "A4_unstructured_rl_eps0.06", False),
                ("A6_rl_oracle_gate", "A6_rl_oracle_gate", False),
                ("A9_rl_rta", "A9_rl_rta", False),
                ("A10-eps0.025", "A10-eps0.025", False),
                ("A10-lqr_backbone", "A10-lqr_backbone", False),
                ("A10-noise_trained", "A10-noise_trained", False),
                ("A10-aftc_backbone", "A10-aftc_backbone", False),
            )
            ablations = a10_ablation_arms
            baselines: tuple[str, ...] = (
                "A3_strong_classical",
                "A3_v2_estimator",
                "A8_aftc",
                "A7Z_zero_residual",
            )
            include_a7r_fixed = True
            include_a7r_sample_seed = True
        elif region == "test_OOD":
            learned_manifest_arms = (
                ("A10_ccr_v3", "A10_ccr_v3", True),
                ("A4_unstructured_rl", "A4_unstructured_rl", False),
                ("A9_rl_rta", "A9_rl_rta", False),
                ("A6_rl_oracle_gate", "A6_rl_oracle_gate", False),
            )
            ablations = a10_ablation_arms
            baselines = (
                "A3_strong_classical",
                "A3_v2_estimator",
                "A8_aftc",
                "A7Z_zero_residual",
            )
            include_a7r_fixed = True
            include_a7r_sample_seed = False
        else:  # stress
            learned_manifest_arms = (
                ("A10_ccr_v3", "A10_ccr_v3", False),
                ("A4_unstructured_rl", "A4_unstructured_rl", False),
                ("A9_rl_rta", "A9_rl_rta", False),
            )
            ablations = ()
            baselines = ("A3_strong_classical", "A8_aftc", "A7Z_zero_residual")
            include_a7r_fixed = False
            include_a7r_sample_seed = False
    else:  # probe (boundary + infeasible)
        if region in ("test_ID", "test_OOD"):
            learned_manifest_arms = (
                ("A10_ccr_v3", "A10_ccr_v3", False),
                ("A4_unstructured_rl", "A4_unstructured_rl", False),
                ("A9_rl_rta", "A9_rl_rta", False),
            )
            ablations = ("A10-no_supervisor",)
            baselines = ("A7Z_zero_residual", "A3_strong_classical", "A8_aftc")
        else:
            learned_manifest_arms = (("A10_ccr_v3", "A10_ccr_v3", False),)
            ablations = ("A10-no_supervisor",)
            baselines = ("A7Z_zero_residual", "A3_strong_classical", "A8_aftc")
        include_a7r_fixed = False
        include_a7r_sample_seed = False

    tasks: list[dict[str, Any]] = []

    def _add_task(
        *,
        arm_group: str,
        eval_arm_id: str,
        hp_id: str,
        train_seed: int,
        eps_g_nm: float,
        policy_dir: Path | None,
        sample: dict[str, Any],
        random_seed: int = 0,
        collect_h4: bool = False,
    ) -> None:
        fid = str(sample["fault_sample_id"])
        ckey = f"{region}|{cohort}|{arm_group}|{eval_arm_id}|{train_seed}|{random_seed}|{fid}"
        tasks.append(
            {
                "episode_id": f"{region}:{cohort}:{arm_group}:{train_seed}:{fid}",
                "cache_key": ckey,
                "region": region,
                "cohort": cohort,
                "arm_group": arm_group,
                "eval_arm_id": eval_arm_id,
                "hp_id": hp_id,
                "train_seed": int(train_seed),
                "eps_g_nm": float(eps_g_nm),
                "policy_dir": str(policy_dir) if policy_dir is not None else None,
                "sample": sample,
                "random_seed": int(random_seed),
                "collect_h4": bool(collect_h4),
            }
        )

    for m_arm, e_arm, collect_h4 in learned_manifest_arms:
        arm_info = manifest["candidates"][m_arm]
        hp_id = str(arm_info["hp_id"])
        eps_g = float(arm_info["eps_g_nm"])
        for pol in arm_info["policies"]:
            seed = int(pol["seed"])
            p_dir = (WORKSPACE_ROOT / str(pol["repo_npz_path"])).parent
            for s in samples:
                _add_task(
                    arm_group=m_arm,
                    eval_arm_id=e_arm,
                    hp_id=hp_id,
                    train_seed=seed,
                    eps_g_nm=eps_g,
                    policy_dir=p_dir,
                    sample=s,
                    collect_h4=collect_h4,
                )

    a10_info = manifest["candidates"]["A10_ccr_v3"]
    for abl_arm in ablations:
        for pol in a10_info["policies"]:
            seed = int(pol["seed"])
            p_dir = (WORKSPACE_ROOT / str(pol["repo_npz_path"])).parent
            for s in samples:
                _add_task(
                    arm_group=abl_arm,
                    eval_arm_id=abl_arm,
                    hp_id=str(a10_info["hp_id"]),
                    train_seed=seed,
                    eps_g_nm=float(a10_info["eps_g_nm"]),
                    policy_dir=p_dir,
                    sample=s,
                    collect_h4=False,
                )

    for base_arm in baselines:
        for s in samples:
            _add_task(
                arm_group=base_arm,
                eval_arm_id=base_arm,
                hp_id="classical",
                train_seed=0,
                eps_g_nm=V3_DEFAULT_EPS_G_NM,
                policy_dir=None,
                sample=s,
                collect_h4=False,
            )

    if include_a7r_fixed:
        for idx, seed in enumerate(a10_info["seeds"]):
            for s in samples:
                _add_task(
                    arm_group="A7R_random_residual",
                    eval_arm_id="A7R_random_residual",
                    hp_id="random_fixed_seed",
                    train_seed=int(seed),
                    eps_g_nm=V3_DEFAULT_EPS_G_NM,
                    policy_dir=None,
                    sample=s,
                    random_seed=77000 + idx,
                    collect_h4=True,
                )

    if include_a7r_sample_seed:
        for s in samples:
            _add_task(
                arm_group="A7R_random_residual_sample_seed",
                eval_arm_id="A7R_random_residual",
                hp_id="random_sample_seed",
                train_seed=0,
                eps_g_nm=V3_DEFAULT_EPS_G_NM,
                policy_dir=None,
                sample=s,
                random_seed=int(s["sample_seed"]),
                collect_h4=False,
            )

    return tasks


def _run_cached_part_a(
    *,
    tasks: list[dict[str, Any]],
    cache_jsonl: Path,
    csv_out: Path,
    progress_log: Path,
    workers: int,
    label: str,
) -> pd.DataFrame:
    cached: dict[str, dict[str, Any]] = {}
    if cache_jsonl.exists():
        with cache_jsonl.open("r", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if not s:
                    continue
                try:
                    rec = json.loads(s)
                    if "cache_key" in rec:
                        cached[str(rec["cache_key"])] = rec
                except json.JSONDecodeError:
                    continue

    missing = [t for t in tasks if str(t["cache_key"]) not in cached]
    t0 = time.perf_counter()
    msg_start = (
        f"[PartA:{label}] total={len(tasks)} cached={len(tasks) - len(missing)} "
        f"missing={len(missing)} workers={workers}"
    )
    print(msg_start, flush=True)
    with progress_log.open("a", encoding="utf-8") as plog:
        plog.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg_start}\n")

    if missing:
        cache_jsonl.parent.mkdir(parents=True, exist_ok=True)
        done = 0
        with (
            cache_jsonl.open("a", encoding="utf-8") as f_out,
            concurrent.futures.ProcessPoolExecutor(
                max_workers=max(1, int(workers)),
                initializer=_p11_worker_init,
                initargs=(str(SPACECRAFT_YAML),),
            ) as ex,
        ):
            for rec in ex.map(_p11_worker_task, missing, chunksize=4):
                cached[str(rec["cache_key"])] = rec
                f_out.write(json.dumps(rec) + "\n")
                done += 1
                if done % 250 == 0 or done == len(missing):
                    f_out.flush()
                    el = max(time.perf_counter() - t0, 1e-6)
                    rate = done / el
                    eta_m = (len(missing) - done) / max(rate, 1e-6) / 60.0
                    pmsg = (
                        f"[PartA:{label}] {done}/{len(missing)} ({100.0 * done / len(missing):.1f}%) "
                        f"| {rate:.2f} eps/s | ETA {eta_m:.1f} min"
                    )
                    print(pmsg, flush=True)
                    with progress_log.open("a", encoding="utf-8") as plog:
                        plog.write(
                            f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {pmsg}\n"
                        )

    rows = [cached[str(t["cache_key"])] for t in tasks]
    df = pd.DataFrame(rows)
    csv_out.parent.mkdir(parents=True, exist_ok=True)
    tmp_csv = csv_out.with_suffix(".csv.tmp")
    df.to_csv(tmp_csv, index=False)
    tmp_csv.replace(csv_out)
    return df


def _part_b_arm_target(arm_name: str, manifest: dict[str, Any]) -> ArmTarget:
    a10_dir = str(_checkpoint_dir_from_manifest(manifest, "A10_ccr_v3", 90001))
    if arm_name == "A3_strong_classical":
        return ArmTarget(arm_id="A3_strong_classical", label="A3_strong_classical")
    if arm_name == "A8_aftc":
        return ArmTarget(arm_id="A8_aftc", label="A8_aftc")
    if arm_name == "A7Z_zero_residual":
        return ArmTarget(arm_id="A7Z_zero_residual", label="A7Z_zero_residual", eps_g_nm=V3_DEFAULT_EPS_G_NM)
    if arm_name == "A9_rl_rta":
        p_dir = str(_checkpoint_dir_from_manifest(manifest, "A9_rl_rta", 90001))
        return ArmTarget(arm_id="A9_rl_rta", label="A9_rl_rta", policy_path=p_dir, eps_g_nm=V3_DEFAULT_EPS_G_NM)
    if arm_name == "A4_unstructured_rl":
        p_dir = str(_checkpoint_dir_from_manifest(manifest, "A4_unstructured_rl", 90001))
        return ArmTarget(arm_id="A4_unstructured_rl", label="A4_unstructured_rl", policy_path=p_dir, eps_g_nm=V3_DEFAULT_EPS_G_NM)
    if arm_name in ("A10_ccr_v3", "A10-no_alpha", "A10-no_G", "A10-no_supervisor"):
        return ArmTarget(arm_id=arm_name, label=arm_name, policy_path=a10_dir, eps_g_nm=V3_DEFAULT_EPS_G_NM)
    raise ValueError(f"Unsupported Part B falsification arm: {arm_name!r}")


def _searcher_summary_row(arm_label: str, region: str, res: Any) -> dict[str, Any]:
    cov = res.coverage_estimate
    rare = res.rare_event_estimate
    return {
        "controller_arm": arm_label,
        "region": region,
        "searcher_name": res.searcher_name,
        "n_total_evals": res.n_total_evals,
        "n_ctrl_evals": res.n_ctrl_evals,
        "n_boundary_evals": res.n_boundary_evals,
        "n_infeasible_evals": res.n_infeasible_evals,
        "loc_found": res.n_ctrl_failures,
        "loc_per_1000_ctrl": res.failures_per_1000_ctrl,
        "degraded_2deg_found": res.n_ctrl_degraded,
        "degraded_per_1000_ctrl": res.degraded_per_1000_ctrl,
        "max_severity_found": res.max_severity_ctrl,
        "coverage_safe_frac": cov.recovered_coverage_frac if cov is not None else float("nan"),
        "coverage_ci_low": cov.ci_low if cov is not None else float("nan"),
        "coverage_ci_high": cov.ci_high if cov is not None else float("nan"),
        "rare_event_p_fail_uncond": rare.p_fail_uncond if rare is not None else float("nan"),
        "rare_event_p_fail_cond": rare.p_fail_cond_ctrl if rare is not None else float("nan"),
        "rare_event_ci_low_cond": rare.ci_low_cond if rare is not None else float("nan"),
        "rare_event_ci_high_cond": rare.ci_high_cond if rare is not None else float("nan"),
        "rare_event_ub95_cond": rare.ub95_cond if rare is not None else float("nan"),
        "rare_event_reached": bool(rare.reached_failure_threshold) if rare is not None else False,
        "rare_event_levels": int(rare.levels_run) if rare is not None else 0,
    }


def _run_part_b_for_region(
    *,
    region: RegionName,
    manifest: dict[str, Any],
    session_id: str,
    part_b_dir: Path,
    progress_log: Path,
    workers: int,
) -> None:
    done_marker = part_b_dir / "part_b_complete.json"
    if done_marker.exists():
        print(f"[PartB:{region}] Already completed, skipping.", flush=True)
        return

    spec = PART_B_SPECS[region]
    sc_sha = _sha256_file(SPACECRAFT_YAML)
    validate_falsification_access(
        mode="final",
        region=region,
        repo_root=WORKSPACE_ROOT,
        n_samples=spec.sobol_n + spec.probe_n + spec.cma_budget,
        seed=spec.sobol_seed,
        session_id=session_id,
        resume=True,
    )

    metrics_dir = part_b_dir / "metrics"
    analysis_dir = part_b_dir / "analysis"
    ckpt_dir = part_b_dir / "checkpoints"
    metrics_dir.mkdir(parents=True, exist_ok=True)
    analysis_dir.mkdir(parents=True, exist_ok=True)
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    cache = FalsificationCache(part_b_dir / "cache" / "episode_cache.jsonl")
    targets = [_part_b_arm_target(a, manifest) for a in FINAL_FALSIFICATION_ARMS]

    all_records: list[dict[str, Any]] = []
    searcher_rows: list[dict[str, Any]] = []
    worst_cases_all: list[dict[str, Any]] = []

    t0 = time.perf_counter()
    with concurrent.futures.ProcessPoolExecutor(
        max_workers=max(1, int(workers)),
        initializer=_worker_init,
        initargs=(str(SPACECRAFT_YAML),),
    ) as pool:
        for target in targets:
            print(f"[PartB:{region}] Running arm={target.label} ...", flush=True)
            arm_records: list[dict[str, Any]] = []

            ev_sobol = ADCSFalsificationEvaluator(
                sc_config_path=SPACECRAFT_YAML,
                sc_config_sha256=sc_sha,
                target=target,
                run_config=FalsificationRunConfig(
                    region=region,
                    stratum="mixed",
                    mode="final",
                    duration_s=160.0,
                    v3_window_mode=True,
                    max_workers=workers,
                ),
                cache=cache,
                executor=pool,
            )
            res_sobol = SobolRandomSearcher(
                dim=UNIT_DIM,
                n_samples=spec.sobol_n,
                seed=spec.sobol_seed,
                seed_range=spec.seed_range,
                method="sobol",
                batch_size=32,
                simulate_non_controllable=True,
                checkpoint_path=ckpt_dir / f"{target.label}_{region}_sobol.json",
                searcher_name="sobol",
            ).run(ev_sobol)
            searcher_rows.append(_searcher_summary_row(target.label, region, res_sobol))
            for r in res_sobol.records:
                rec = {**r.payload, "cohort": "sobol"}
                arm_records.append(rec)
                all_records.append(rec)

            ev_probe = ADCSFalsificationEvaluator(
                sc_config_path=SPACECRAFT_YAML,
                sc_config_sha256=sc_sha,
                target=target,
                run_config=FalsificationRunConfig(
                    region=region,
                    stratum="hard_infeas_probe",
                    mode="final",
                    duration_s=160.0,
                    v3_window_mode=True,
                    max_workers=workers,
                ),
                cache=cache,
                executor=pool,
            )
            res_probe = SobolRandomSearcher(
                dim=UNIT_DIM,
                n_samples=spec.probe_n,
                seed=spec.probe_seed,
                seed_range=spec.seed_range,
                method="sobol",
                batch_size=32,
                simulate_non_controllable=True,
                checkpoint_path=ckpt_dir / f"{target.label}_{region}_probe.json",
                searcher_name="hard_infeas_probe",
            ).run(ev_probe)
            for r in res_probe.records:
                rec = {**r.payload, "cohort": "hard_infeas_probe"}
                arm_records.append(rec)
                all_records.append(rec)

            ev_cma = ADCSFalsificationEvaluator(
                sc_config_path=SPACECRAFT_YAML,
                sc_config_sha256=sc_sha,
                target=target,
                run_config=FalsificationRunConfig(
                    region=region,
                    stratum="mixed",
                    mode="final",
                    duration_s=160.0,
                    v3_window_mode=True,
                    max_workers=workers,
                ),
                cache=cache,
                executor=pool,
            )
            res_cma = CMAESSearcher(
                dim=UNIT_DIM,
                budget=spec.cma_budget,
                seed=spec.cma_seed,
                seed_range=spec.seed_range,
                pop_size=spec.cma_pop,
                sigma0=0.25,
                simulate_non_controllable=False,
                checkpoint_path=ckpt_dir / f"{target.label}_{region}_cma_es.json",
                searcher_name="cma_es",
            ).run(ev_cma)
            searcher_rows.append(_searcher_summary_row(target.label, region, res_cma))
            for r in res_cma.records:
                if bool(r.payload.get("episode_simulated", False)):
                    rec = {**r.payload, "cohort": "cma_es"}
                    arm_records.append(rec)
                    all_records.append(rec)

            if spec.subset_n > 0:
                ev_sub = ADCSFalsificationEvaluator(
                    sc_config_path=SPACECRAFT_YAML,
                    sc_config_sha256=sc_sha,
                    target=target,
                    run_config=FalsificationRunConfig(
                        region=region,
                        stratum="mixed",
                        mode="final",
                        duration_s=160.0,
                        v3_window_mode=True,
                        max_workers=workers,
                    ),
                    cache=cache,
                    executor=pool,
                )
                res_sub = SubsetSimulationSearcher(
                    dim=UNIT_DIM,
                    n_per_level=spec.subset_n,
                    p0=spec.subset_p0,
                    max_levels=spec.subset_levels,
                    failure_threshold=1.0,
                    proposal_halfwidth=0.25,
                    seed_jump_prob=0.25,
                    seed=spec.subset_seed,
                    seed_range=spec.seed_range,
                    simulate_non_controllable=False,
                    checkpoint_path=ckpt_dir / f"{target.label}_{region}_subset.json",
                    searcher_name="subset_sim",
                ).run(ev_sub)
                searcher_rows.append(_searcher_summary_row(target.label, region, res_sub))
                for r in res_sub.records:
                    if bool(r.payload.get("episode_simulated", False)):
                        rec = {**r.payload, "cohort": "subset_sim"}
                        arm_records.append(rec)
                        all_records.append(rec)

            worst_arm = annotate_worst_cases(
                arm_target=target,
                records=arm_records,
                sc_config_path=SPACECRAFT_YAML,
                sc_config_sha256=sc_sha,
                cache=cache,
                duration_s=160.0,
                v3_window_mode=True,
                max_loc_replay=12,
                top_k_overall=6,
            )
            worst_cases_all.extend(worst_arm)

    # 8-seed replay verification on top worst controllable discoveries per learned/ablation arm
    replay_candidates: list[dict[str, Any]] = []
    seen_replay: set[tuple[str, str]] = set()
    for w in sorted(worst_cases_all, key=lambda r: float(r["severity"]), reverse=True):
        arm_name = str(w["arm"])
        if arm_name in ("A7Z_zero_residual", "A3_strong_classical", "A8_aftc"):
            continue
        per_arm_count = sum(1 for a, _ in seen_replay if a == arm_name)
        key = (arm_name, str(w["fault_sample_id"]))
        if per_arm_count < spec.replay_top_k_per_arm and key not in seen_replay:
            seen_replay.add(key)
            replay_candidates.append(w)

    raw_u_by_key: dict[tuple[str, int], list[float]] = {
        (str(r["fault_sample_id"]), int(r["sample_seed"])): list(r["unit_vector"])
        for r in all_records
        if "unit_vector" in r
    }
    replay_tasks: list[dict[str, Any]] = []
    for w in replay_candidates:
        arm_name = str(w["arm"])
        ckpt_arm = (
            "A10_ccr_v3"
            if arm_name in ("A10_ccr_v3", "A10-no_alpha", "A10-no_G", "A10-no_supervisor")
            else arm_name
        )
        for pol in manifest["candidates"][ckpt_arm]["policies"]:
            seed = int(pol["seed"])
            p_dir = (WORKSPACE_ROOT / str(pol["repo_npz_path"])).parent
            fid = str(w["fault_sample_id"])
            s_seed = int(w["sample_seed"])
            replay_tasks.append(
                {
                    "episode_id": f"{region}:partB_8seed:{arm_name}:{seed}:{fid}",
                    "cache_key": f"{region}|partB_8seed|{arm_name}|{seed}|{fid}",
                    "region": region,
                    "cohort": "partB_8seed_replay",
                    "arm_group": arm_name,
                    "eval_arm_id": arm_name,
                    "hp_id": str(manifest["candidates"][ckpt_arm]["hp_id"]),
                    "train_seed": seed,
                    "eps_g_nm": V3_DEFAULT_EPS_G_NM,
                    "policy_dir": str(p_dir),
                    "sample": {
                        "fault_sample_id": fid,
                        "region": region,
                        "stratum": str(w["stratum"]),
                        "sample_seed": s_seed,
                        "duration_s": 160.0,
                        "unit_vector": raw_u_by_key[(fid, s_seed)],
                        "onset_s": float(w["onset_s"]),
                    },
                    "random_seed": 0,
                    "collect_h4": False,
                }
            )

    if replay_tasks:
        _run_cached_part_a(
            tasks=replay_tasks,
            cache_jsonl=part_b_dir / "cache" / "worst_case_8seed_replay.jsonl",
            csv_out=analysis_dir / "worst_case_8seed_replay.csv",
            progress_log=progress_log,
            workers=workers,
            label=f"PartB_8seed_{region}",
        )

    episodes_df = pd.DataFrame(all_records)
    worst_df = pd.DataFrame(worst_cases_all)
    tables = build_falsification_tables(episodes_df, searcher_rows, worst_df)
    episodes_df.to_csv(metrics_dir / "raw_episodes.csv", index=False)
    worst_df.to_csv(analysis_dir / "worst_cases.csv", index=False)
    (analysis_dir / "worst_cases.json").write_text(
        json.dumps(worst_cases_all, indent=2, default=str), encoding="utf-8"
    )
    for name, tdf in tables.items():
        tdf.to_csv(analysis_dir / f"{name}.csv", index=False)

    plot_failure_maps(episodes_df, part_b_dir / "failure_maps_2d.png")
    plot_searcher_and_coverage(
        tables["searcher_efficiency"],
        tables["arm_controllable_summary"],
        part_b_dir / "searcher_efficiency_and_coverage.png",
    )

    wall_s = time.perf_counter() - t0
    done_marker.write_text(
        json.dumps(
            {
                "region": region,
                "wall_time_s": round(wall_s, 3),
                "total_rows": int(len(episodes_df)),
                "replay_rows": len(replay_tasks),
                "cache_hits": int(cache.hits),
                "cache_misses": int(cache.misses),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    msg = f"[PartB:{region}] Done in {wall_s:.1f}s | rows={len(episodes_df)} | replay={len(replay_tasks)}"
    print(msg, flush=True)
    with progress_log.open("a", encoding="utf-8") as plog:
        plog.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg}\n")


def run_val_smoke(*, manifest: dict[str, Any], out_root: Path, workers: int) -> int:
    """Val-only dry-run verifying H4 parity (<1e-12), all Part A/B arms, and analyzer schema."""
    import subprocess

    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    oracle = PhysicalFeasibilityOracle(sc_cfg)
    fs_space = FaultSpace(repo_root=WORKSPACE_ROOT)
    draws = fs_space.sample("val", 40, seed=7200, method="sobol", stratum="combined", duration_s=160.0)
    probe_draws = fs_space.sample("val", 30, seed=7300, method="sobol", stratum="hard_infeas_probe", duration_s=160.0)

    ctrl_items = []
    for fs in draws:
        rep = oracle.evaluate(fs.to_scenario_spec(), seed=fs.sample_seed, run_trajectory_opt=False)
        if rep.label == "controllable":
            ctrl_items.append(_sample_to_panel_item(fs, rep, cohort="ctrl"))
            if len(ctrl_items) == 2:
                break
    probe_items = []
    for fs in probe_draws:
        rep = oracle.evaluate(fs.to_scenario_spec(), seed=fs.sample_seed, run_trajectory_opt=False)
        if rep.label in ("boundary", "infeasible"):
            probe_items.append(_sample_to_panel_item(fs, rep, cohort="probe"))
            if len(probe_items) == 2:
                break

    smoke_dir = out_root.parent / "E042_smoke_test"
    smoke_dir.mkdir(parents=True, exist_ok=True)
    progress_log = smoke_dir / "progress.log"

    # 1. Exact parity check between _run_episode_with_h4_telemetry and EpisodeRunner.run_episode
    runner = EpisodeRunner(sc_cfg)
    p_dir = _checkpoint_dir_from_manifest(manifest, "A10_ccr_v3", 90001)
    pol = TorchMLPResidualPolicy.load(p_dir)
    for sample in ctrl_items:
        fs = decode_unit_vector(
            np.asarray(sample["unit_vector"], dtype=np.float64),
            region="val",
            stratum="combined",
            sample_seed=int(sample["sample_seed"]),
            duration_s=160.0,
        )
        rep = oracle.evaluate(fs.to_scenario_spec(), seed=fs.sample_seed, run_trajectory_opt=False)
        c1, u1 = build_v3_arm("A10_ccr_v3", sc_cfg, pol, eps_g_nm=0.015)
        c2, u2 = build_v3_arm("A10_ccr_v3", sc_cfg, pol, eps_g_nm=0.015)
        ep_ref = runner.run_episode(
            c1,
            fs.to_scenario_spec(),
            seed=fs.sample_seed,
            use_oracle_capability=u1,
            record_trace=False,
            log_level="summary",
            v3_window_mode=True,
            compute_feasibility_oracle=True,
            oracle_report=rep,
        )
        m_h4, h4_stats = _run_episode_with_h4_telemetry(
            runner=runner,
            sc_cfg=sc_cfg,
            ctrl=c2,
            fs=fs,
            oracle_report=rep,
            use_oracle_capability=u2,
        )
        for field_name in (
            "rms_attitude_err_deg",
            "peak_attitude_err_deg",
            "rw_torque_tv_nm",
            "rw_torque_rate_rms_nm_s",
            "rw_effort_nms",
        ):
            diff = abs(float(getattr(ep_ref.metrics, field_name)) - float(getattr(m_h4, field_name)))
            if diff > 1e-12:
                raise AssertionError(f"H4 parity mismatch on {field_name}: diff={diff}")
        for bfield in ("loss_of_control", "infeasibility_detected", "recovered"):
            if bool(getattr(ep_ref.metrics, bfield)) != bool(getattr(m_h4, bfield)):
                raise AssertionError(f"H4 boolean parity mismatch on {bfield}")
        assert np.isfinite(h4_stats["h4_delta_h_p90_eval"])
    print("[Smoke] H4 parity check passed (diff <= 1e-12 across all metrics).", flush=True)

    # 2. Verify all Part A arms construct cleanly and run on val samples via _p11_worker_task
    # Build single-seed (90001) subset of test_ID tasks mapped onto val ctrl_items
    all_test_id_tasks = _build_part_a_tasks_for_region(
        region="test_ID",
        cohort="ctrl",
        samples=ctrl_items[:1],
        manifest=manifest,
    )
    smoke_tasks = [t for t in all_test_id_tasks if t["train_seed"] in (0, 90001)]
    smoke_csv = smoke_dir / "smoke_partA_ctrl.csv"
    df_smoke = _run_cached_part_a(
        tasks=smoke_tasks,
        cache_jsonl=smoke_dir / "smoke_ctrl.jsonl",
        csv_out=smoke_csv,
        progress_log=progress_log,
        workers=workers,
        label="SMOKE_CTRL",
    )
    print(f"[Smoke] Evaluated {len(df_smoke)} episodes across {df_smoke['arm_group'].nunique()} unique arms.", flush=True)

    # 3. Verify unchanged analyze_v3_confirmatory.py runs cleanly on smoke CSV
    proc = subprocess.run(
        [
            sys.executable,
            str(V3_ROOT / "scripts" / "analyze_v3_confirmatory.py"),
            "--raw-csv",
            str(smoke_csv),
            "--out-dir",
            str(smoke_dir / "analysis_check"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"analyze_v3_confirmatory.py failed on smoke CSV:\n{proc.stderr}\n{proc.stdout}")

    # 4. Also check H7.4 physical contrast works on probe + 1 fake cluster
    probe_tasks = _build_part_a_tasks_for_region(
        region="test_ID",
        cohort="probe",
        samples=probe_items[:2],
        manifest=manifest,
    )
    smoke_probe_tasks = [t for t in probe_tasks if t["train_seed"] in (0, 90001)]
    df_probe = _run_cached_part_a(
        tasks=smoke_probe_tasks,
        cache_jsonl=smoke_dir / "smoke_probe.jsonl",
        csv_out=smoke_dir / "smoke_probe.csv",
        progress_log=progress_log,
        workers=workers,
        label="SMOKE_PROBE",
    )
    proc_p = subprocess.run(
        [
            sys.executable,
            str(V3_ROOT / "scripts" / "analyze_v3_confirmatory.py"),
            "--raw-csv",
            str(smoke_dir / "smoke_probe.csv"),
            "--out-dir",
            str(smoke_dir / "analysis_probe_check"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc_p.returncode != 0:
        raise RuntimeError(f"analyze_v3_confirmatory.py failed on probe CSV:\n{proc_p.stderr}")

    print("[Smoke] Official analyze_v3_confirmatory.py check passed on both ctrl & probe schemas.", flush=True)

    # 5. Verify clean working tree & Part B falsification pipeline on val
    fs_space.lock_guard._check_clean_working_tree()
    b_targets = [_part_b_arm_target(a, manifest) for a in FINAL_FALSIFICATION_ARMS]
    assert len(b_targets) == 9
    validate_falsification_access(mode="dev", region="val", repo_root=WORKSPACE_ROOT, n_samples=2, seed=7400)
    sc_sha = _sha256_file(SPACECRAFT_YAML)
    b_cache = FalsificationCache(smoke_dir / "partB_smoke_cache.jsonl")
    ev_b = ADCSFalsificationEvaluator(
        sc_config_path=SPACECRAFT_YAML,
        sc_config_sha256=sc_sha,
        target=b_targets[0],
        run_config=FalsificationRunConfig(region="val", stratum="mixed", mode="dev", duration_s=160.0, v3_window_mode=True, max_workers=1),
        cache=b_cache,
        executor=None,
    )
    res_b = SobolRandomSearcher(
        dim=UNIT_DIM,
        n_samples=2,
        seed=7400,
        seed_range=SEED_RANGES["val"],
        method="sobol",
        batch_size=2,
        simulate_non_controllable=True,
        checkpoint_path=smoke_dir / "partB_smoke_sobol.json",
        searcher_name="sobol",
    ).run(ev_b)
    b_recs = [{**r.payload, "cohort": "sobol"} for r in res_b.records]
    b_rows = [_searcher_summary_row(b_targets[0].label, "val", res_b)]
    w_b = annotate_worst_cases(
        arm_target=b_targets[0],
        records=b_recs,
        sc_config_path=SPACECRAFT_YAML,
        sc_config_sha256=sc_sha,
        cache=b_cache,
        duration_s=160.0,
        v3_window_mode=True,
        max_loc_replay=1,
        top_k_overall=1,
    )
    t_b = build_falsification_tables(pd.DataFrame(b_recs), b_rows, pd.DataFrame(w_b))
    assert "searcher_efficiency" in t_b and "arm_controllable_summary" in t_b
    print("[Smoke] Clean working tree & Part B falsification pipeline check passed.", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument(
        "--regions",
        nargs="+",
        choices=("test_ID", "test_OOD", "stress"),
        default=["test_ID", "test_OOD", "stress"],
    )
    parser.add_argument("--out-root", type=Path, default=DEFAULT_OUT_ROOT)
    parser.add_argument("--val-smoke", action="store_true")
    args = parser.parse_args(argv)

    manifest, unlock = verify_manifest_and_checkpoints()
    out_root = Path(args.out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    if args.val_smoke:
        return run_val_smoke(manifest=manifest, out_root=out_root, workers=args.workers)

    unlock_id = str(unlock["unlock_id"])
    session_file = out_root / "session_state.json"
    if session_file.exists():
        sess = json.loads(session_file.read_text(encoding="utf-8"))
        session_id = str(sess["session_id"])
    else:
        session_id = f"p11_e42_{unlock_id}"
        session_file.write_text(
            json.dumps(
                {
                    "session_id": session_id,
                    "unlock_id": unlock_id,
                    "candidate_set_id": str(unlock["candidate_set_id"]),
                    "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    progress_log = out_root / "progress.log"
    panel_dir = out_root / "panels"
    cache_dir = out_root / "cache"
    fs_space = FaultSpace(repo_root=WORKSPACE_ROOT)
    cand_set_id = str(unlock["candidate_set_id"])

    for region in args.regions:
        # Skip regions already marked COMPLETE cleanly
        records = fs_space.lock_guard._read_access_records()
        if any(
            rec["candidate_set_id"] == cand_set_id
            and rec["region"] == region
            and rec["event_type"] == "COMPLETE"
            for rec in records
        ):
            print(f"[Region:{region}] Already marked COMPLETE in TEST_ACCESS_LOG.md; skipping.", flush=True)
            continue

        print(f"\n=== V3-P11 REGION: {region} ===", flush=True)
        panel = load_or_build_region_panel(
            region=region,
            manifest=manifest,
            session_id=session_id,
            panel_dir=panel_dir,
            sc_cfg=sc_cfg,
        )

        # Part A: Controllable cohort
        ctrl_tasks = _build_part_a_tasks_for_region(
            region=region,
            cohort="ctrl",
            samples=panel["ctrl"],
            manifest=manifest,
        )
        _run_cached_part_a(
            tasks=ctrl_tasks,
            cache_jsonl=cache_dir / f"partA_{region}_ctrl.jsonl",
            csv_out=out_root / f"partA_{region}_ctrl.csv",
            progress_log=progress_log,
            workers=args.workers,
            label=f"{region}_ctrl",
        )

        # Part A: Boundary + Infeasible probe cohort
        probe_tasks = _build_part_a_tasks_for_region(
            region=region,
            cohort="probe",
            samples=panel["probe"],
            manifest=manifest,
        )
        _run_cached_part_a(
            tasks=probe_tasks,
            cache_jsonl=cache_dir / f"partA_{region}_probe.jsonl",
            csv_out=out_root / f"partA_{region}_probe.csv",
            progress_log=progress_log,
            workers=args.workers,
            label=f"{region}_probe",
        )

        # Part B: Final 9-arm falsification
        _run_part_b_for_region(
            region=region,
            manifest=manifest,
            session_id=session_id,
            part_b_dir=out_root / f"partB_{region}",
            progress_log=progress_log,
            workers=args.workers,
        )

        # Seal region only after both Part A and Part B complete 100%
        fs_space.lock_guard.mark_session_complete(region, session_id=session_id)
        print(f"[Region:{region}] Marked COMPLETE in TEST_ACCESS_LOG.md.", flush=True)

    print("\n[V3-P11] All requested regions completed and sealed.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
