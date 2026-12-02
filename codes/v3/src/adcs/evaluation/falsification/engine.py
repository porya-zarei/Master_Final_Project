"""ADCS falsification coordinator, test-lock guard, multiprocessing, and replay annotator."""

from __future__ import annotations

import concurrent.futures
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

import numpy as np

from adcs.control import (
    V3_DEFAULT_EPS_G_NM,
    build_v3_arm,
    default_cap_alloc,
    default_v3_gate_config,
)
from adcs.control.residual_rl import CCRController, CCRControllerConfig, TorchMLPResidualPolicy
from adcs.control.supervisor import SupervisorConfig
from adcs.evaluation.falsification.cache import FalsificationCache, make_cache_key
from adcs.evaluation.falsification.searchers import (
    BatchEvaluatorProtocol,
    EvalPointResult,
)
from adcs.evaluation.falsification.severity import (
    classify_failure_taxonomy,
    compute_failure_severity,
)
from adcs.evaluation.feasibility import PhysicalFeasibilityOracle
from adcs.evaluation.metrics import EpisodeMetrics
from adcs.evaluation.runner import EpisodeLog, EpisodeRunner
from adcs.faults import (
    LOCKED_REGIONS,
    SEED_RANGES,
    UNIT_DIM,
    FaultSample,
    FaultSpace,
    RegionName,
    StratumName,
    TestLockError,
    decode_unit_vector,
)
from adcs.interfaces.types import FloatArray
from adcs.utils import load_spacecraft_config, sha256_canonical
from adcs.utils.config import SpacecraftConfig

# Module-level state cached inside each spawned ProcessPool worker
_WORKER_STATE: dict[str, Any] = {}


@dataclass(frozen=True)
class ArmTarget:
    """Identifies one controller configuration to falsify cleanly under a unique cache key."""

    arm_id: str
    label: str
    policy_path: str | None = None
    eps_g_nm: float = V3_DEFAULT_EPS_G_NM
    legacy_v2_supervisor: bool = False
    random_seed: int = 0

    def policy_sha256(self) -> str:
        if self.policy_path is None:
            return "no_policy"
        p = Path(self.policy_path)
        meta_file = p / "policy_meta.json"
        if meta_file.exists():
            import json

            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            if isinstance(meta.get("weights_sha256"), str):
                return str(meta["weights_sha256"])
        weights_file = p / "policy_weights.npz"
        if weights_file.exists():
            import hashlib

            return hashlib.sha256(weights_file.read_bytes()).hexdigest()
        return sha256_canonical({"policy_path": str(p)})

    def config_hash(
        self,
        *,
        sc_config_sha256: str,
        duration_s: float,
        v3_window_mode: bool,
    ) -> str:
        return sha256_canonical(
            {
                "sc_config_sha256": sc_config_sha256,
                "arm_id": self.arm_id,
                "label": self.label,
                "eps_g_nm": round(float(self.eps_g_nm), 9),
                "legacy_v2_supervisor": bool(self.legacy_v2_supervisor),
                "random_seed": int(self.random_seed),
                "duration_s": float(duration_s),
                "v3_window_mode": bool(v3_window_mode),
            }
        )

    def build_controller(
        self,
        sc_config: SpacecraftConfig,
        policy: TorchMLPResidualPolicy | None,
    ) -> tuple[Any, bool]:
        if self.legacy_v2_supervisor and self.arm_id == "A10_ccr_v3":
            cfg = CCRControllerConfig(
                name=self.label,
                action_scale_nm=float(self.eps_g_nm),
                use_eso_backbone=True,
                allocation=default_cap_alloc(),
                gate=default_v3_gate_config(eps_g_nm=float(self.eps_g_nm)),
                supervisor=SupervisorConfig(use_v3_physics_infeasibility=False),
                residual_mode="policy",
            )
            return CCRController(sc_config, policy, cfg), False

        ctrl, use_ora = build_v3_arm(
            self.arm_id,
            sc_config,
            policy,
            eps_g_nm=float(self.eps_g_nm),
            random_seed=self.random_seed,
        )
        return ctrl, use_ora


@dataclass(frozen=True)
class FalsificationRunConfig:
    """Global settings controlling one falsification campaign."""

    region: RegionName
    stratum: StratumName = "mixed"
    mode: Literal["dev", "final"] = "dev"
    duration_s: float = 160.0
    v3_window_mode: bool = True
    max_workers: int = 8


def validate_falsification_access(
    *,
    mode: Literal["dev", "final"],
    region: RegionName,
    repo_root: Path | None = None,
    n_samples: int = 1,
    seed: int | None = None,
    session_id: str | None = None,
    resume: bool = False,
) -> dict[str, Any]:
    """Enforce strict `dev` vs `final` separation per AGENT_MISSION.md §6.1 & P7."""
    if mode not in ("dev", "final"):
        raise ValueError(f"Unsupported falsification mode {mode!r}; expected 'dev' or 'final'.")

    if mode == "dev" and region in LOCKED_REGIONS:
        raise TestLockError(
            f"Dev falsification is strictly forbidden on locked region {region!r}; "
            f"only 'train' and 'val' are permitted."
        )

    check_seed = SEED_RANGES[region][0] if seed is None else int(seed)
    FaultSpace.validate_region_seed(region, check_seed, 1)

    if region in LOCKED_REGIONS:
        guard = FaultSpace(repo_root=repo_root).lock_guard
        return guard.verify_and_log(
            region,
            n_samples=n_samples,
            seed=check_seed,
            session_id=session_id,
            resume=resume,
        )
    return {}


def _load_worker_policy(policy_path: str | None) -> TorchMLPResidualPolicy | None:
    if policy_path is None:
        return None
    cache: dict[str, TorchMLPResidualPolicy] = _WORKER_STATE.setdefault("policies", {})
    if policy_path not in cache:
        cache[policy_path] = TorchMLPResidualPolicy.load(policy_path)
    return cache[policy_path]


def _worker_init(sc_config_path_str: str) -> None:
    sc_cfg = load_spacecraft_config(sc_config_path_str)
    _WORKER_STATE.clear()
    _WORKER_STATE["sc_cfg"] = sc_cfg
    _WORKER_STATE["runner"] = EpisodeRunner(sc_cfg)
    _WORKER_STATE["oracle"] = PhysicalFeasibilityOracle(sc_cfg)
    _WORKER_STATE["policies"] = {}


def _extract_sample_features(fs: FaultSample) -> dict[str, Any]:
    has_st_dropout = any(ev.fault_type == "star_tracker_dropout" for ev in fs.events)
    onset_s = float(min((ev.start_s for ev in fs.events), default=0.0))
    ramp_s = float(max((ev.ramp_s for ev in fs.events), default=0.0))
    init_h_max = float(np.max(np.abs(fs.initial_wheel_momentum_nms)))
    return {
        "fault_sample_id": fs.fault_sample_id,
        "region": fs.region,
        "stratum": fs.stratum,
        "sample_seed": int(fs.sample_seed),
        "unit_vector": [float(v) for v in fs.unit_vector],
        "duration_mode": fs.duration_mode,
        "fault_count": int(fs.fault_count),
        "has_st_dropout": bool(has_st_dropout),
        "rw_eff": float(fs.metadata.get("rw_eff", 1.0)),
        "rw_bias_nm": float(fs.metadata.get("rw_bias_nm", 0.0)),
        "rw_coulomb_nm": float(fs.metadata.get("rw_coulomb_nm", 0.0)),
        "inertia_dev": float(fs.metadata.get("inertia_dev", 0.0)),
        "mtq_eff": float(fs.metadata.get("mtq_eff", 1.0)),
        "rw_lag_scale": float(fs.rw_time_constant_scale),
        "init_att_deg": float(fs.initial_attitude_err_deg),
        "init_rate_rad_s": float(fs.initial_rate_err_rad_s),
        "init_h_max_nms": init_h_max,
        "onset_s": onset_s,
        "ramp_s": ramp_s,
        "probe_family": fs.metadata.get("probe_family"),
    }


def _evaluate_one_task(task: dict[str, Any]) -> dict[str, Any]:
    sc_cfg: SpacecraftConfig = _WORKER_STATE["sc_cfg"]
    runner: EpisodeRunner = _WORKER_STATE["runner"]
    oracle: PhysicalFeasibilityOracle = _WORKER_STATE["oracle"]

    u = np.asarray(task["u"], dtype=np.float64)
    sample_seed = int(task["sample_seed"])
    region: RegionName = task["region"]
    stratum: StratumName = task["stratum"]
    duration_s = float(task["duration_s"])
    v3_window_mode = bool(task["v3_window_mode"])
    simulate_non_ctrl = bool(task["simulate_non_controllable"])

    fs = decode_unit_vector(
        u,
        region=region,
        stratum=stratum,
        sample_seed=sample_seed,
        duration_s=duration_s,
    )
    scenario = fs.to_scenario_spec()
    oracle_report = oracle.evaluate(scenario, seed=sample_seed, run_trajectory_opt=False)
    sample_feat = _extract_sample_features(fs)

    if (not simulate_non_ctrl) and (oracle_report.label != "controllable"):
        search_score = float(min(-0.05, oracle_report.margin - 1.0))
        return {
            **sample_feat,
            "controller_arm": str(task["arm_label"]),
            "base_arm_id": str(task["arm_id"]),
            "eps_g_nm": float(task["eps_g_nm"]),
            "oracle_label": oracle_report.label,
            "oracle_margin": float(oracle_report.margin),
            "oracle_torque_margin": float(oracle_report.torque_margin),
            "oracle_momentum_margin": float(oracle_report.momentum_margin),
            "oracle_time_avg_rw_rank": float(oracle_report.time_avg_rw_rank),
            "episode_simulated": False,
            "severity": 0.0,
            "search_score": search_score,
            "loss_of_control": False,
            "rms_attitude_err_deg": float("nan"),
        }

    target = ArmTarget(
        arm_id=str(task["arm_id"]),
        label=str(task["arm_label"]),
        policy_path=task["policy_path"],
        eps_g_nm=float(task["eps_g_nm"]),
        legacy_v2_supervisor=bool(task["legacy_v2_supervisor"]),
        random_seed=int(task["random_seed"]),
    )
    policy = _load_worker_policy(target.policy_path)
    controller, use_ora = target.build_controller(sc_cfg, policy)
    ep_log = runner.run_episode(
        controller,
        scenario,
        seed=sample_seed,
        use_oracle_capability=use_ora,
        record_trace=False,
        log_level="summary",
        v3_window_mode=v3_window_mode,
        compute_feasibility_oracle=True,
        oracle_report=oracle_report,
    )
    metrics_dict = ep_log.metrics.to_dict()
    metrics_dict["controller_arm"] = target.label
    severity, search_score = compute_failure_severity(ep_log.metrics, criteria=runner.criteria)
    return {
        **metrics_dict,
        **sample_feat,
        "base_arm_id": target.arm_id,
        "eps_g_nm": float(target.eps_g_nm),
        "episode_simulated": True,
        "severity": float(severity),
        "search_score": float(search_score),
    }


def _record_to_eval_point(rec: dict[str, Any]) -> EvalPointResult:
    label = str(rec["oracle_label"])
    sev = float(rec["severity"])
    rms_val = rec.get("rms_attitude_err_deg", float("nan"))
    loc = bool(rec.get("loss_of_control", False))
    degraded = bool(
        loc or (isinstance(rms_val, (int, float)) and np.isfinite(rms_val) and float(rms_val) > 2.0)
    )
    return EvalPointResult(
        u=tuple(float(v) for v in rec["unit_vector"]),
        sample_seed=int(rec["sample_seed"]),
        search_score=float(rec["search_score"]),
        severity=sev,
        is_controllable=(label == "controllable"),
        is_boundary=(label == "boundary"),
        is_infeasible=(label == "infeasible"),
        is_failure=loc,
        is_degraded=degraded,
        oracle_label=label,
        oracle_margin=float(rec["oracle_margin"]),
        payload=rec,
    )


class ADCSFalsificationEvaluator(BatchEvaluatorProtocol):
    """Parallel, deterministically cached batch evaluator for `FaultSpace` falsification."""

    def __init__(
        self,
        *,
        sc_config_path: str | Path,
        sc_config_sha256: str,
        target: ArmTarget,
        run_config: FalsificationRunConfig,
        cache: FalsificationCache,
        executor: concurrent.futures.ProcessPoolExecutor | None = None,
    ) -> None:
        self.sc_config_path = Path(sc_config_path)
        self.sc_config_sha256 = str(sc_config_sha256)
        self.target = target
        self.run_config = run_config
        self.cache = cache
        self.policy_hash = target.policy_sha256()
        self.config_hash = target.config_hash(
            sc_config_sha256=self.sc_config_sha256,
            duration_s=run_config.duration_s,
            v3_window_mode=run_config.v3_window_mode,
        )
        self._own_executor: concurrent.futures.ProcessPoolExecutor | None = None
        if executor is not None:
            self._executor: concurrent.futures.ProcessPoolExecutor | None = executor
        elif run_config.max_workers > 1:
            self._own_executor = concurrent.futures.ProcessPoolExecutor(
                max_workers=run_config.max_workers,
                initializer=_worker_init,
                initargs=(str(self.sc_config_path),),
            )
            self._executor = self._own_executor
        else:
            _worker_init(str(self.sc_config_path))
            self._executor = None

    def close(self) -> None:
        if self._own_executor is not None:
            self._own_executor.shutdown(wait=True)
            self._own_executor = None

    def evaluate_batch(
        self,
        u_batch: FloatArray,
        seed_batch: np.ndarray,
        *,
        simulate_non_controllable: bool,
    ) -> list[EvalPointResult]:
        u_arr = np.asarray(u_batch, dtype=np.float64)
        s_arr = np.asarray(seed_batch, dtype=np.int64)
        n = len(u_arr)
        results: list[EvalPointResult | None] = [None] * n
        miss_indices: list[int] = []
        miss_keys: list[str] = []
        miss_tasks: list[dict[str, Any]] = []

        for idx in range(n):
            sample_seed = int(s_arr[idx])
            FaultSpace.validate_region_seed(self.run_config.region, sample_seed, 1)
            fs = decode_unit_vector(
                u_arr[idx],
                region=self.run_config.region,
                stratum=self.run_config.stratum,
                sample_seed=sample_seed,
                duration_s=self.run_config.duration_s,
            )
            ckey = make_cache_key(
                fault_sample_id=fs.fault_sample_id,
                arm_id=self.target.label,
                policy_hash=self.policy_hash,
                config_hash=self.config_hash,
            )
            cached = self.cache.get(ckey, count_stat=True)
            if cached is not None and bool(cached.get("episode_simulated", False)):
                cached["cache_key"] = ckey
                results[idx] = _record_to_eval_point(cached)
            else:
                miss_indices.append(idx)
                miss_keys.append(ckey)
                miss_tasks.append(
                    {
                        "u": u_arr[idx].tolist(),
                        "sample_seed": sample_seed,
                        "region": self.run_config.region,
                        "stratum": self.run_config.stratum,
                        "duration_s": float(self.run_config.duration_s),
                        "v3_window_mode": bool(self.run_config.v3_window_mode),
                        "simulate_non_controllable": bool(simulate_non_controllable),
                        "arm_id": self.target.arm_id,
                        "arm_label": self.target.label,
                        "policy_path": self.target.policy_path,
                        "eps_g_nm": float(self.target.eps_g_nm),
                        "legacy_v2_supervisor": bool(self.target.legacy_v2_supervisor),
                        "random_seed": int(self.target.random_seed),
                    }
                )

        if miss_tasks:
            if self._executor is not None:
                outputs = list(self._executor.map(_evaluate_one_task, miss_tasks))
            else:
                if "sc_cfg" not in _WORKER_STATE:
                    _worker_init(str(self.sc_config_path))
                outputs = [_evaluate_one_task(t) for t in miss_tasks]

            to_cache: list[tuple[str, dict[str, Any]]] = []
            for idx, ckey, rec in zip(miss_indices, miss_keys, outputs, strict=True):
                rec["cache_key"] = ckey
                if bool(rec.get("episode_simulated", False)):
                    to_cache.append((ckey, rec))
                results[idx] = _record_to_eval_point(rec)
            if to_cache:
                self.cache.put_many(to_cache)

        final_list: list[EvalPointResult] = []
        for item in results:
            assert item is not None
            final_list.append(item)
        return final_list


def _metrics_from_payload(payload: dict[str, Any]) -> EpisodeMetrics:
    return EpisodeMetrics(
        schema_version=str(payload.get("schema_version", "1.0.0")),
        scenario_id=str(payload["fault_sample_id"]),
        category=str(payload["stratum"]),
        split=str(payload["region"]),
        controller_arm=str(payload["controller_arm"]),
        seed=int(payload["sample_seed"]),
        rms_attitude_err_deg=float(payload["rms_attitude_err_deg"]),
        recovery_time_s=float(payload.get("recovery_time_s", float("nan"))),
        recovered=bool(payload.get("recovered", False)),
        loss_of_control=bool(payload.get("loss_of_control", False)),
        failure_reason=payload.get("failure_reason"),
        physically_infeasible=bool(payload.get("physically_infeasible", False)),
        full_rms_attitude_err_deg=float(payload.get("full_rms_attitude_err_deg", float("nan"))),
        peak_attitude_err_deg=float(payload.get("peak_attitude_err_deg", float("nan"))),
        p95_attitude_err_deg=float(payload.get("p95_attitude_err_deg", float("nan"))),
        p99_attitude_err_deg=float(payload.get("p99_attitude_err_deg", float("nan"))),
        rms_rate_err_rad_s=float(payload.get("rms_rate_err_rad_s", float("nan"))),
        peak_rate_err_rad_s=float(payload.get("peak_rate_err_rad_s", float("nan"))),
        rw_effort_nms=float(payload.get("rw_effort_nms", float("nan"))),
        rw_energy_proxy=float(payload.get("rw_energy_proxy", float("nan"))),
        mtq_effort_am2_s=float(payload.get("mtq_effort_am2_s", float("nan"))),
        rw_saturation_fraction=float(payload.get("rw_saturation_fraction", 0.0)),
        req_vs_achieved_torque_rms_nm=float(
            payload.get("req_vs_achieved_torque_rms_nm", float("nan"))
        ),
        mean_rho=float(payload.get("mean_rho", 0.0)),
        mean_alpha=float(payload.get("mean_alpha", 0.0)),
        mean_rl_torque_nm=float(payload.get("mean_rl_torque_nm", 0.0)),
        gate_reject_count=int(payload.get("gate_reject_count", 0)),
        mode_transition_count=int(payload.get("mode_transition_count", 0)),
        mean_cycle_time_ms=float(payload.get("mean_cycle_time_ms", 0.0)),
        infeasibility_detected=bool(payload.get("infeasibility_detected", False)),
        correct_infeasibility_response=bool(payload.get("correct_infeasibility_response", False)),
        oracle_label=str(payload["oracle_label"]),
        oracle_margin=float(payload["oracle_margin"]),
        oracle_torque_margin=float(payload.get("oracle_torque_margin", float("nan"))),
        oracle_momentum_margin=float(payload.get("oracle_momentum_margin", float("nan"))),
        oracle_time_avg_rw_rank=float(payload.get("oracle_time_avg_rw_rank", float("nan"))),
        oracle_infeas_onset_s=float(payload.get("oracle_infeas_onset_s", float("nan"))),
        m3_first_latch_time_s=float(payload.get("m3_first_latch_time_s", float("nan"))),
        m3_auth_infeas_latch_time_s=float(payload.get("m3_auth_infeas_latch_time_s", float("nan"))),
        infeas_detection_latency_s=float(payload.get("infeas_detection_latency_s", float("nan"))),
        m3_entry_count=int(payload.get("m3_entry_count", 0)),
        m3_fraction=float(payload.get("m3_fraction", 0.0)),
        rl_active_fraction=float(payload.get("rl_active_fraction", 0.0)),
        mean_rl_raw_norm_nm=float(payload.get("mean_rl_raw_norm_nm", 0.0)),
        max_rl_gated_norm_nm=float(payload.get("max_rl_gated_norm_nm", 0.0)),
        rta_intervention_fraction=float(payload.get("rta_intervention_fraction", 0.0)),
        max_infeasibility_score=float(payload.get("max_infeasibility_score", 0.0)),
        rw_torque_rate_rms_nm_s=float(payload.get("rw_torque_rate_rms_nm_s", 0.0)),
        rw_torque_tv_nm=float(payload.get("rw_torque_tv_nm", 0.0)),
        rw_speed_zero_crossings=int(payload.get("rw_speed_zero_crossings", 0)),
        effort_normalized_pointing_deg_nms=float(
            payload.get("effort_normalized_pointing_deg_nms", float("nan"))
        ),
        infeasible_no_loc=bool(payload.get("infeasible_no_loc", False)),
    )


def annotate_worst_cases(
    *,
    arm_target: ArmTarget,
    records: list[dict[str, Any]],
    sc_config_path: str | Path,
    sc_config_sha256: str,
    cache: FalsificationCache,
    duration_s: float = 160.0,
    v3_window_mode: bool = True,
    max_loc_replay: int = 20,
    top_k_overall: int = 10,
) -> list[dict[str, Any]]:
    """Deep-replay unique controllable worst cases (full trace + LP check + A7Z comparison)."""
    ctrl_recs = [
        r for r in records if r.get("oracle_label") == "controllable" and r.get("episode_simulated")
    ]
    if not ctrl_recs:
        return []

    seen_ids: set[str] = set()
    selected: list[dict[str, Any]] = []
    # Deduplicate by (fault_sample_id, sample_seed) sorted by descending severity
    sorted_ctrl = sorted(ctrl_recs, key=lambda r: float(r.get("severity", 0.0)), reverse=True)
    for r in sorted_ctrl:
        key = f"{r['fault_sample_id']}_{r['sample_seed']}"
        if key in seen_ids:
            continue
        if bool(r.get("loss_of_control", False)) and len(selected) < max_loc_replay:
            seen_ids.add(key)
            selected.append(r)

    non_loc_added = 0
    for r in sorted_ctrl:
        key = f"{r['fault_sample_id']}_{r['sample_seed']}"
        if key in seen_ids:
            continue
        if non_loc_added < top_k_overall:
            seen_ids.add(key)
            selected.append(r)
            non_loc_added += 1

    sc_cfg = load_spacecraft_config(sc_config_path)
    runner = EpisodeRunner(sc_cfg)
    oracle = PhysicalFeasibilityOracle(sc_cfg)
    policy = TorchMLPResidualPolicy.load(arm_target.policy_path) if arm_target.policy_path else None
    a7z_target = ArmTarget(
        arm_id="A7Z_zero_residual",
        label="A7Z_zero_residual",
        policy_path=None,
        eps_g_nm=arm_target.eps_g_nm,
    )
    a7z_cfg_hash = a7z_target.config_hash(
        sc_config_sha256=sc_config_sha256,
        duration_s=duration_s,
        v3_window_mode=v3_window_mode,
    )

    out: list[dict[str, Any]] = []
    for r in selected:
        region: RegionName = r["region"]
        stratum: StratumName = r["stratum"]
        sample_seed = int(r["sample_seed"])
        u_arr = np.asarray(r["unit_vector"], dtype=np.float64)
        if u_arr.shape != (UNIT_DIM,):
            continue
        fs = decode_unit_vector(
            u_arr,
            region=region,
            stratum=stratum,
            sample_seed=sample_seed,
            duration_s=duration_s,
        )
        scenario = fs.to_scenario_spec()
        ora_lp = oracle.evaluate(scenario, seed=sample_seed, run_trajectory_opt=True)
        lp_feasible = None if ora_lp.traj_opt is None else bool(ora_lp.traj_opt.combined_feasible)

        ctrl, use_ora = arm_target.build_controller(sc_cfg, policy)
        ep_log: EpisodeLog = runner.run_episode(
            ctrl,
            scenario,
            seed=sample_seed,
            use_oracle_capability=use_ora,
            record_trace=True,
            log_level="full",
            v3_window_mode=v3_window_mode,
            compute_feasibility_oracle=True,
            oracle_report=ora_lp,
        )
        metrics_fixed = replace(ep_log.metrics, controller_arm=arm_target.label)

        # Retrieve or compute matched A7Z baseline on exact same sample
        if arm_target.arm_id in ("A7Z_zero_residual", "A3_strong_classical"):
            a7z_metrics: EpisodeMetrics | None = None
        else:
            a7z_key = make_cache_key(
                fault_sample_id=fs.fault_sample_id,
                arm_id="A7Z_zero_residual",
                policy_hash="no_policy",
                config_hash=a7z_cfg_hash,
            )
            a7z_rec = cache.get(a7z_key, count_stat=False)
            if a7z_rec is not None and bool(a7z_rec.get("episode_simulated", False)):
                a7z_metrics = _metrics_from_payload(a7z_rec)
            else:
                ctrl_a7z, _ = a7z_target.build_controller(sc_cfg, None)
                a7z_log = runner.run_episode(
                    ctrl_a7z,
                    scenario,
                    seed=sample_seed,
                    record_trace=False,
                    v3_window_mode=v3_window_mode,
                    compute_feasibility_oracle=True,
                    oracle_report=ora_lp,
                )
                a7z_metrics = a7z_log.metrics

        has_st = any(ev.fault_type == "star_tracker_dropout" for ev in fs.events)
        tax = classify_failure_taxonomy(
            metrics_fixed,
            steps=ep_log.steps,
            lp_feasible=lp_feasible,
            matched_a7z_metrics=a7z_metrics,
            has_st_dropout=has_st,
            h_max_nms=sc_cfg.reaction_wheels.effective_momentum_limit_nms,
        )
        out.append(
            {
                "arm": arm_target.label,
                "base_arm_id": arm_target.arm_id,
                "eps_g_nm": float(arm_target.eps_g_nm),
                "region": region,
                "stratum": stratum,
                "fault_sample_id": fs.fault_sample_id,
                "sample_seed": sample_seed,
                "unit_vector": [round(float(x), 8) for x in fs.unit_vector],
                "severity": float(r["severity"]),
                "loss_of_control": bool(metrics_fixed.loss_of_control),
                "failure_reason": metrics_fixed.failure_reason,
                "rms_attitude_err_deg": float(metrics_fixed.rms_attitude_err_deg),
                "peak_attitude_err_deg": float(metrics_fixed.peak_attitude_err_deg),
                "recovery_time_s": float(metrics_fixed.recovery_time_s),
                "oracle_margin": float(ora_lp.margin),
                "lp_feasible": lp_feasible,
                "matched_a7z_rms_deg": (
                    float(a7z_metrics.rms_attitude_err_deg)
                    if a7z_metrics is not None
                    else float("nan")
                ),
                "matched_a7z_loc": (
                    bool(a7z_metrics.loss_of_control) if a7z_metrics is not None else None
                ),
                "primary_failure_mode": tax.primary_mode,
                "secondary_flags": ";".join(tax.secondary_flags),
                "rw_eff": float(r["rw_eff"]),
                "rw_bias_nm": float(r["rw_bias_nm"]),
                "onset_s": float(r["onset_s"]),
                "init_att_deg": float(r["init_att_deg"]),
                "rw_saturation_fraction": float(metrics_fixed.rw_saturation_fraction),
                "m3_fraction": float(metrics_fixed.m3_fraction),
            }
        )
    return out
