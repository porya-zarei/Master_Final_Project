"""V3-P9 (E-41): Separate Basilisk 2.12.2 sim-to-sim, H8 sweeps, and P10 oracle yield."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Literal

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

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
WORKSPACE_ROOT = REPO_ROOT.parents[1]
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from adcs.control import V3_DEFAULT_EPS_G_NM, build_v3_arm  # noqa: E402
from adcs.control.residual_rl import TorchMLPResidualPolicy, quantize_policy_weights  # noqa: E402
from adcs.evaluation import EpisodeRunner, PhysicalFeasibilityOracle  # noqa: E402
from adcs.evaluation.confirmatory import compute_km_rmst  # noqa: E402
from adcs.faults import CONCRETE_STRATA, FaultSample, FaultSpace, ScenarioSpec  # noqa: E402
from adcs.sensors import SensorSuiteConfig  # noqa: E402
from adcs.simulation.basilisk import is_basilisk_available  # noqa: E402
from adcs.utils import capture_run_metadata, load_spacecraft_config  # noqa: E402

E38_TRAIN_SEEDS: tuple[int, ...] = (
    90001,
    90002,
    90003,
    90004,
    90005,
    90006,
    90007,
    90008,
)
E40_FRESH_VAL_SEEDS: dict[str, int] = {
    "nominal": 8090,
    "bias_stiction": 8140,
    "partial_eff": 8190,
    "combined": 8240,
    "mismatch": 8420,
}

SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"
DEFAULT_FREEZE_PROPOSAL = (
    REPO_ROOT
    / "experiments"
    / "E040_p8_kulhavy_retrain_and_fresh_val"
    / "candidate_freeze_proposal.json"
)
DEFAULT_OUT_DIR = REPO_ROOT / "experiments" / "E041_p9_basilisk_and_h8"
P9_SIM2SIM_ARMS: tuple[str, ...] = (
    "A10_ccr_v3",
    "A7Z_zero_residual",
    "A3_strong_classical",
    "A8_aftc",
    "A9_rl_rta",
    "A4_unstructured_rl",
)
H8_ARMS: tuple[str, ...] = (
    "A10_ccr_v3",
    "A7Z_zero_residual",
    "A3_strong_classical",
    "A8_aftc",
)

# Pre-declared P9 panel dev worst cases (E-40 + E-39 catastrophic pre-fix episode)
DEV_WORST_SPECS: tuple[tuple[str, int, str], ...] = (
    ("combined", 8254, "E40_worst_A10_and_A9"),
    ("nominal", 8112, "E40_worst2_A10"),
    ("combined", 8247, "E40_worst4_A10"),
    ("combined", 8257, "E40_worst2_A4"),
    ("partial_eff", 8206, "E40_worst_A4_and_A9"),
    ("combined", 6203, "E39_worst_catastrophic_LoC"),
)

_E38_COMBINED_BASE = {"combined": 6200}

QUANT_PROFILES: dict[str, dict[str, float]] = {
    "none": {"st": 0.0, "gyro": 0.0, "tach": 0.0, "mag": 0.0},
    "fine_16bit": {"st": 5.0e-5, "gyro": 1.0e-5, "tach": 0.01, "mag": 5.0e-8},
    "coarse_12bit": {"st": 5.0e-4, "gyro": 1.0e-4, "tach": 0.05, "mag": 2.0e-7},
    "severe_10bit": {"st": 1.5e-3, "gyro": 5.0e-4, "tach": 0.20, "mag": 5.0e-7},
}

BIAS_PROFILES: dict[str, dict[str, Any]] = {
    "none": {"st_deg": 0.0, "gyro_rad_s": 0.0},
    "st_0.05deg": {"st_deg": 0.05, "gyro_rad_s": 0.0},
    "st_0.15deg": {"st_deg": 0.15, "gyro_rad_s": 0.0},
    "st_0.30deg": {"st_deg": 0.30, "gyro_rad_s": 0.0},
    "gyro_1mrad_s": {"st_deg": 0.0, "gyro_rad_s": 1.0e-3},
    "gyro_3mrad_s": {"st_deg": 0.0, "gyro_rad_s": 3.0e-3},
}

_WORKER_SC_CFG: Any = None
_WORKER_PROPOSAL: dict[str, Any] = {}
_WORKER_POLICY_CACHE: dict[tuple[str, int, str], TorchMLPResidualPolicy] = {}


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _check_clean_git_tree(*, allow_dirty: bool) -> bool:
    proc = subprocess.run(
        ["git", "-C", str(WORKSPACE_ROOT), "status", "--porcelain"],
        capture_output=True,
        text=True,
        check=False,
    )
    dirty = bool(proc.stdout.strip())
    if dirty and (not allow_dirty):
        raise RuntimeError(
            "Clean-tree integrity rule: commit before running E-41, or pass --allow-dirty."
        )
    return dirty


def _worker_init(sc_yaml_str: str, proposal_json_str: str) -> None:
    global _WORKER_SC_CFG, _WORKER_PROPOSAL, _WORKER_POLICY_CACHE
    _WORKER_SC_CFG = load_spacecraft_config(sc_yaml_str)
    _WORKER_PROPOSAL = json.loads(Path(proposal_json_str).read_text(encoding="utf-8"))
    _WORKER_POLICY_CACHE = {}


def _load_verified_policy(
    arm_id: str,
    train_seed: int,
    precision_mode: Literal["float64", "float32", "int8"] = "float64",
) -> TorchMLPResidualPolicy:
    key = (arm_id, int(train_seed), precision_mode)
    if key in _WORKER_POLICY_CACHE:
        return _WORKER_POLICY_CACHE[key]
    entries = _WORKER_PROPOSAL["confirmatory_trained_arms"][arm_id]
    match = [e for e in entries if int(e["seed"]) == int(train_seed)]
    if not match:
        raise KeyError(f"Missing frozen candidate entry for {arm_id} seed={train_seed}")
    entry = match[0]
    npz_path = WORKSPACE_ROOT / str(entry["repo_npz_path"])
    if _file_sha256(npz_path) != str(entry["npz_file_sha256"]):
        raise ValueError(f"NPZ SHA-256 mismatch for {arm_id} s{train_seed}: {npz_path}")
    pol = TorchMLPResidualPolicy.load(npz_path.parent)
    if str(pol.metadata.get("weights_sha256", "")) != str(entry["weights_sha256"]):
        raise ValueError(f"weights_sha256 mismatch for {arm_id} s{train_seed}")
    if precision_mode != "float64":
        pol = quantize_policy_weights(pol, precision_mode)
    _WORKER_POLICY_CACHE[key] = pol
    return pol


def _sample_controllable_val_panel(
    sc_yaml: Path,
    *,
    stratum_seeds: dict[str, int],
    n_per_stratum: int = 24,
) -> list[tuple[FaultSample, Any]]:
    sc_cfg = load_spacecraft_config(sc_yaml)
    oracle = PhysicalFeasibilityOracle(sc_cfg)
    fs_space = FaultSpace()
    panel: list[tuple[FaultSample, Any]] = []
    for stratum, seed0 in stratum_seeds.items():
        draws = fs_space.sample(
            "val",
            max(n_per_stratum * 3, 36),
            seed=seed0,
            method="sobol",
            stratum=stratum,  # type: ignore[arg-type]
            duration_s=160.0,
        )
        kept = 0
        for fs in draws:
            rep = oracle.evaluate(
                fs.to_scenario_spec(), seed=fs.sample_seed, run_trajectory_opt=False
            )
            if rep.label == "controllable":
                panel.append((fs, rep))
                kept += 1
                if kept == n_per_stratum:
                    break
    return panel


def build_p9_val_dev_panel(sc_yaml: Path) -> list[dict[str, Any]]:
    """Build deterministic n = 36 pre-declared val/dev panel (30 stratified + 6 worst cases)."""
    e40_full = _sample_controllable_val_panel(
        sc_yaml,
        stratum_seeds=E40_FRESH_VAL_SEEDS,
        n_per_stratum=24,
    )
    by_seed_stratum = {(fs.stratum, int(fs.sample_seed)): (fs, rep) for fs, rep in e40_full}

    panel: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for stratum, base_seed in E40_FRESH_VAL_SEEDS.items():
        for offset in range(6):
            s_seed = base_seed + offset
            fs, rep = by_seed_stratum[(stratum, s_seed)]
            seen_ids.add(fs.fault_sample_id)
            panel.append(
                {
                    "panel_subset": "stratified_val_30",
                    "case_tag": f"{stratum}_{offset}",
                    "fault_sample": fs,
                    "oracle_report": rep,
                }
            )

    e38_comb = _sample_controllable_val_panel(
        sc_yaml,
        stratum_seeds=_E38_COMBINED_BASE,
        n_per_stratum=24,
    )
    e38_map = {(fs.stratum, int(fs.sample_seed)): (fs, rep) for fs, rep in e38_comb}

    for stratum, s_seed, tag in DEV_WORST_SPECS:
        lookup = e38_map if (stratum, s_seed) in e38_map else by_seed_stratum
        fs, rep = lookup[(stratum, s_seed)]
        if fs.fault_sample_id in seen_ids:
            continue
        seen_ids.add(fs.fault_sample_id)
        panel.append(
            {
                "panel_subset": "dev_worst_6",
                "case_tag": tag,
                "fault_sample": fs,
                "oracle_report": rep,
            }
        )
    return panel


def _sensor_cfg_from_profiles(quant_profile: str, bias_profile: str) -> SensorSuiteConfig:
    q = QUANT_PROFILES[quant_profile]
    b = BIAS_PROFILES[bias_profile]
    st_axis = math.radians(float(b["st_deg"])) / math.sqrt(3.0)
    gyro_axis = float(b["gyro_rad_s"]) / math.sqrt(3.0)
    return SensorSuiteConfig(
        star_tracker_quant_lsb_rad=float(q["st"]),
        gyro_quant_lsb_rad_s=float(q["gyro"]),
        rw_speed_quant_lsb_rad_s=float(q["tach"]),
        mag_quant_lsb_t=float(q["mag"]),
        star_tracker_static_bias_rad=(st_axis, st_axis, st_axis),
        gyro_static_bias_rad_s=(gyro_axis, gyro_axis, gyro_axis),
    )


def _run_single_episode_job(job: dict[str, Any]) -> dict[str, Any]:
    sc_cfg = _WORKER_SC_CFG
    arm_id = str(job["arm_id"])
    train_seed = int(job["train_seed"])
    precision_mode: Literal["float64", "float32", "int8"] = job.get("precision_mode", "float64")
    pol = (
        _load_verified_policy(arm_id, train_seed, precision_mode=precision_mode)
        if arm_id in ("A10_ccr_v3", "A9_rl_rta", "A4_unstructured_rl")
        else None
    )
    ctrl, use_ora = build_v3_arm(arm_id, sc_cfg, pol, eps_g_nm=V3_DEFAULT_EPS_G_NM)
    sensor_cfg = _sensor_cfg_from_profiles(
        str(job.get("quant_profile", "none")),
        str(job.get("bias_profile", "none")),
    )
    runner = EpisodeRunner(sc_cfg, sensor_config=sensor_cfg)
    spec = ScenarioSpec(**job["scenario_dict"])
    t0 = time.perf_counter()
    log = runner.run_episode(
        ctrl,
        spec,
        seed=int(job["sample_seed"]),
        use_oracle_capability=use_ora,
        record_trace=False,
        log_level="summary",
        v3_window_mode=True,
        compute_feasibility_oracle=True,
        backend=job["backend"],
        control_delay_steps=int(job.get("control_delay_steps", 0)),
        rw_lag_scale_mult=float(job.get("rw_lag_scale_mult", 1.0)),
    )
    wall_s = time.perf_counter() - t0
    m = log.metrics
    return {
        "cache_key": str(job["cache_key"]),
        "part": str(job["part"]),
        "sweep_group": str(job.get("sweep_group", "")),
        "sweep_label": str(job.get("sweep_label", "")),
        "backend": str(job["backend"]),
        "arm_group": arm_id,
        "train_seed": train_seed,
        "panel_subset": str(job["panel_subset"]),
        "case_tag": str(job["case_tag"]),
        "fault_sample_id": str(job["fault_sample_id"]),
        "stratum": str(job["stratum"]),
        "sample_seed": int(job["sample_seed"]),
        "rw_lag_scale_mult": float(job.get("rw_lag_scale_mult", 1.0)),
        "control_delay_steps": int(job.get("control_delay_steps", 0)),
        "quant_profile": str(job.get("quant_profile", "none")),
        "bias_profile": str(job.get("bias_profile", "none")),
        "precision_mode": str(precision_mode),
        "rms_attitude_err_deg": float(m.rms_attitude_err_deg),
        "full_rms_attitude_err_deg": float(m.full_rms_attitude_err_deg),
        "peak_attitude_err_deg": float(m.peak_attitude_err_deg),
        "recovery_time_s": float(m.recovery_time_s),
        "recovered": bool(m.recovered),
        "loss_of_control": bool(m.loss_of_control),
        "failure_reason": "" if m.failure_reason is None else str(m.failure_reason),
        "infeasibility_detected": bool(m.infeasibility_detected),
        "rw_effort_nms": float(m.rw_effort_nms),
        "rw_torque_tv_nm": float(m.rw_torque_tv_nm),
        "mean_rl_torque_nm": float(m.mean_rl_torque_nm),
        "mean_cycle_time_ms": float(m.mean_cycle_time_ms),
        "ep_wall_s": float(wall_s),
    }


def _scenario_to_dict(spec: ScenarioSpec) -> dict[str, Any]:
    return {
        "scenario_id": spec.scenario_id,
        "category": spec.category,
        "split": spec.split,
        "description": spec.description,
        "duration_s": spec.duration_s,
        "initial_attitude_err_deg": spec.initial_attitude_err_deg,
        "initial_rate_err_rad_s": spec.initial_rate_err_rad_s,
        "initial_wheel_momentum_nms": spec.initial_wheel_momentum_nms,
        "inertia_scale_xyz": spec.inertia_scale_xyz,
        "residual_dipole_am2": spec.residual_dipole_am2,
        "rw_time_constant_scale": spec.rw_time_constant_scale,
        "events": spec.events,
    }


def _load_jsonl_cache(path: Path) -> dict[str, dict[str, Any]]:
    cached: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return cached
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        cached[str(row["cache_key"])] = row
    return cached


def _execute_jobs_cached(
    jobs: list[dict[str, Any]],
    *,
    cache_path: Path,
    proposal_path: Path,
    workers: int,
    label: str,
) -> list[dict[str, Any]]:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_map = _load_jsonl_cache(cache_path)
    pending = [j for j in jobs if str(j["cache_key"]) not in cache_map]
    print(
        f"[{label}] total={len(jobs)} cached={len(jobs) - len(pending)} pending={len(pending)}",
        flush=True,
    )
    if pending:
        with cache_path.open("a", encoding="utf-8") as fh:
            if workers <= 1:
                _worker_init(str(SPACECRAFT_YAML), str(proposal_path))
                for idx, job in enumerate(pending, 1):
                    row = _run_single_episode_job(job)
                    fh.write(json.dumps(row) + "\n")
                    cache_map[str(row["cache_key"])] = row
                    if idx % 25 == 0 or idx == len(pending):
                        fh.flush()
                        print(f"[{label}] {idx}/{len(pending)} done", flush=True)
            else:
                with concurrent.futures.ProcessPoolExecutor(
                    max_workers=workers,
                    initializer=_worker_init,
                    initargs=(str(SPACECRAFT_YAML), str(proposal_path)),
                ) as pool:
                    futures = [pool.submit(_run_single_episode_job, j) for j in pending]
                    done_cnt = 0
                    for fut in concurrent.futures.as_completed(futures):
                        row = fut.result()
                        fh.write(json.dumps(row) + "\n")
                        cache_map[str(row["cache_key"])] = row
                        done_cnt += 1
                        if done_cnt % 50 == 0 or done_cnt == len(pending):
                            fh.flush()
                            print(f"[{label}] {done_cnt}/{len(pending)} done", flush=True)
    return [cache_map[str(j["cache_key"])] for j in jobs]


def _run_benchmark(proposal_path: Path) -> None:
    if not is_basilisk_available():
        raise RuntimeError("Benchmark / sim2sim must run inside codes/v3/.venv_bsk (Basilisk).")
    _worker_init(str(SPACECRAFT_YAML), str(proposal_path))
    panel = build_p9_val_dev_panel(SPACECRAFT_YAML)
    bench_items = [x for x in panel if int(x["fault_sample"].sample_seed) in (8090, 8254)]
    for item in bench_items:
        fs = item["fault_sample"]
        sdict = _scenario_to_dict(fs.to_scenario_spec())
        res_pair: dict[str, dict[str, Any]] = {}
        for be in ("fast", "basilisk"):
            row = _run_single_episode_job(
                {
                    "cache_key": f"bench_{be}_{fs.fault_sample_id}",
                    "part": "bench",
                    "backend": be,
                    "arm_id": "A10_ccr_v3",
                    "train_seed": 90001,
                    "panel_subset": item["panel_subset"],
                    "case_tag": item["case_tag"],
                    "fault_sample_id": fs.fault_sample_id,
                    "stratum": fs.stratum,
                    "sample_seed": fs.sample_seed,
                    "scenario_dict": sdict,
                }
            )
            res_pair[be] = row
        ratio = res_pair["basilisk"]["rms_attitude_err_deg"] / max(
            res_pair["fast"]["rms_attitude_err_deg"], 1e-9
        )
        print(
            f"[BENCH] {fs.fault_sample_id} ({fs.stratum}): "
            f"fast={res_pair['fast']['rms_attitude_err_deg']:.4f}deg "
            f"({res_pair['fast']['ep_wall_s']:.2f}s) | "
            f"bsk={res_pair['basilisk']['rms_attitude_err_deg']:.4f}deg "
            f"({res_pair['basilisk']['ep_wall_s']:.2f}s) | "
            f"ratio={ratio:.3f}x bsk_loc={res_pair['basilisk']['loss_of_control']}",
            flush=True,
        )


def _sim2sim_jobs(
    panel: list[dict[str, Any]],
    *,
    a10_strat_seeds: int,
    a49_strat_seeds: int,
    worst_seeds: int,
) -> list[dict[str, Any]]:
    jobs: list[dict[str, Any]] = []
    for item in panel:
        fs = item["fault_sample"]
        subset = str(item["panel_subset"])
        sdict = _scenario_to_dict(fs.to_scenario_spec())
        for arm_id in P9_SIM2SIM_ARMS:
            if arm_id in ("A7Z_zero_residual", "A3_strong_classical", "A8_aftc"):
                seeds = [0]
            elif subset == "dev_worst_6":
                seeds = list(E38_TRAIN_SEEDS[:worst_seeds])
            elif arm_id == "A10_ccr_v3":
                seeds = list(E38_TRAIN_SEEDS[:a10_strat_seeds])
            else:
                seeds = list(E38_TRAIN_SEEDS[:a49_strat_seeds])

            for ts in seeds:
                for be in ("fast", "basilisk"):
                    jobs.append(
                        {
                            "cache_key": f"sim2sim__{be}__{arm_id}__{ts}__{fs.fault_sample_id}",
                            "part": "sim2sim",
                            "sweep_group": subset,
                            "sweep_label": str(item["case_tag"]),
                            "backend": be,
                            "arm_id": arm_id,
                            "train_seed": int(ts),
                            "panel_subset": subset,
                            "case_tag": str(item["case_tag"]),
                            "fault_sample_id": fs.fault_sample_id,
                            "stratum": fs.stratum,
                            "sample_seed": int(fs.sample_seed),
                            "scenario_dict": sdict,
                        }
                    )
    return jobs


def _h8_sweep_configs() -> list[dict[str, Any]]:
    cfgs: list[dict[str, Any]] = []
    # Base operating point shared as reference
    base = {
        "sweep_group": "baseline",
        "sweep_label": "nominal_1x",
        "rw_lag_scale_mult": 1.0,
        "control_delay_steps": 0,
        "quant_profile": "none",
        "bias_profile": "none",
        "precision_mode": "float64",
        "arms": H8_ARMS,
    }
    cfgs.append(base)
    for mult in (0.5, 2.0, 3.0):
        cfgs.append(
            {
                **base,
                "sweep_group": "rw_lag_scale",
                "sweep_label": f"lag_{mult:.1f}x",
                "rw_lag_scale_mult": mult,
            }
        )
    for dly in (1, 2):
        cfgs.append(
            {
                **base,
                "sweep_group": "control_delay",
                "sweep_label": f"delay_{dly}step_{dly * 200}ms",
                "control_delay_steps": dly,
            }
        )
    for qp in ("fine_16bit", "coarse_12bit", "severe_10bit"):
        cfgs.append(
            {
                **base,
                "sweep_group": "sensor_quantization",
                "sweep_label": f"quant_{qp}",
                "quant_profile": qp,
            }
        )
    for bp in ("st_0.05deg", "st_0.15deg", "st_0.30deg", "gyro_1mrad_s", "gyro_3mrad_s"):
        cfgs.append(
            {
                **base,
                "sweep_group": "sensor_bias",
                "sweep_label": f"bias_{bp}",
                "bias_profile": bp,
            }
        )
    for pm in ("float32", "int8"):
        cfgs.append(
            {
                **base,
                "sweep_group": "policy_precision",
                "sweep_label": f"prec_{pm}",
                "precision_mode": pm,
                "arms": ("A10_ccr_v3",),
            }
        )
    return cfgs


def _h8_jobs(panel: list[dict[str, Any]]) -> list[dict[str, Any]]:
    jobs: list[dict[str, Any]] = []
    for cfg in _h8_sweep_configs():
        for arm_id in cfg["arms"]:
            seeds = list(E38_TRAIN_SEEDS) if arm_id == "A10_ccr_v3" else [0]
            for item in panel:
                fs = item["fault_sample"]
                sdict = _scenario_to_dict(fs.to_scenario_spec())
                for ts in seeds:
                    ckey = (
                        f"h8__{cfg['sweep_group']}__{cfg['sweep_label']}__"
                        f"{arm_id}__{ts}__{fs.fault_sample_id}"
                    )
                    jobs.append(
                        {
                            "cache_key": ckey,
                            "part": "h8",
                            "sweep_group": cfg["sweep_group"],
                            "sweep_label": cfg["sweep_label"],
                            "backend": "fast",
                            "arm_id": arm_id,
                            "train_seed": int(ts),
                            "panel_subset": str(item["panel_subset"]),
                            "case_tag": str(item["case_tag"]),
                            "fault_sample_id": fs.fault_sample_id,
                            "stratum": fs.stratum,
                            "sample_seed": int(fs.sample_seed),
                            "rw_lag_scale_mult": cfg["rw_lag_scale_mult"],
                            "control_delay_steps": cfg["control_delay_steps"],
                            "quant_profile": cfg["quant_profile"],
                            "bias_profile": cfg["bias_profile"],
                            "precision_mode": cfg["precision_mode"],
                            "scenario_dict": sdict,
                        }
                    )
    return jobs


def _measure_host_cycle_times(
    panel: list[dict[str, Any]],
    proposal_path: Path,
    out_csv: Path,
) -> list[dict[str, Any]]:
    """Measure desktop-Python host control-cycle timing (mean & p99 ms per step)."""
    _worker_init(str(SPACECRAFT_YAML), str(proposal_path))
    sc_cfg = _WORKER_SC_CFG
    runner = EpisodeRunner(sc_cfg)
    sample_items = panel[:5]  # 5 x 800 = 4,000 control steps per arm
    rows: list[dict[str, Any]] = []
    for arm_id in H8_ARMS:
        step_times_ms: list[float] = []
        pol = _load_verified_policy(arm_id, 90001) if arm_id == "A10_ccr_v3" else None
        for item in sample_items:
            fs = item["fault_sample"]
            ctrl, use_ora = build_v3_arm(arm_id, sc_cfg, pol, eps_g_nm=V3_DEFAULT_EPS_G_NM)
            log = runner.run_episode(
                ctrl,
                fs.to_scenario_spec(),
                seed=int(fs.sample_seed),
                use_oracle_capability=use_ora,
                record_trace=True,
                log_level="full",
                v3_window_mode=True,
                compute_feasibility_oracle=False,
            )
            # Re-run exact per-step cycle timing via metrics + step-level profiler on FastBackend
            step_times_ms.append(float(log.metrics.mean_cycle_time_ms))
        # Direct step-level timing distribution over 800 steps on item 0 for true p99
        fs0 = sample_items[0]["fault_sample"]
        ctrl0, use_ora0 = build_v3_arm(arm_id, sc_cfg, pol, eps_g_nm=V3_DEFAULT_EPS_G_NM)
        from adcs.control.reference import NadirReferenceGenerator
        from adcs.estimation import (
            MultiplicativeEKF,
            OnlineCapabilityEstimator,
            OracleCapabilityEstimator,
        )
        from adcs.faults import FaultInjector
        from adcs.sensors import SensorSuite
        from adcs.simulation.fast import FastSimulatorBackend

        spec0 = fs0.to_scenario_spec()
        sim = FastSimulatorBackend(sc_cfg)
        st = sim.reset()
        sensors = SensorSuite(n_rw=sc_cfg.reaction_wheels.count)
        sensors.reset(seed=int(fs0.sample_seed), q_ib_init=st.q_ib)
        ref_gen = NadirReferenceGenerator()
        mekf = MultiplicativeEKF()
        mekf.reset(q_ib_init=st.q_ib, omega_init=st.omega_body_rad_s, time_s=0.0)
        cap_est = OnlineCapabilityEstimator(sc_cfg)
        cap_ora = OracleCapabilityEstimator(sc_cfg)
        injector = FaultInjector(sc_cfg, spec0.events)
        ctrl0.reset()
        dt = sc_cfg.simulation.control_period_s
        last_cmd = None
        per_step_ms = []
        for _ in range(int(round(spec0.duration_s / dt))):
            act_f, sens_f = injector.evaluate(st.time_s)
            sim.set_fault_state(act_f)
            meas = sensors.measure(st, dt_s=dt, faults=sens_f)
            ref = ref_gen.compute(st.time_s, st.position_eci_m, st.velocity_eci_m_s)
            ts = time.perf_counter()
            est = mekf.update(meas, dt_s=dt)
            cap = (
                cap_ora.estimate(
                    time_s=st.time_s,
                    measurement=meas,
                    last_command=last_cmd,
                    b_field_body_t=meas.mag_body_t,
                    dt_s=dt,
                    truth_override={
                        "actuator_faults": act_f,
                        "wheel_momentum_nms": st.wheel_momentum_nms,
                        "b_field_body_t": st.b_field_body_t,
                    },
                )
                if use_ora0
                else cap_est.estimate(
                    time_s=st.time_s,
                    measurement=meas,
                    last_command=last_cmd,
                    b_field_body_t=meas.mag_body_t,
                    dt_s=dt,
                )
            )
            out = ctrl0.compute(
                estimator_out=est,
                reference=ref,
                capability=cap,
                measurement=meas,
                dt_s=dt,
            )
            per_step_ms.append((time.perf_counter() - ts) * 1000.0)
            last_cmd = out.command
            st = sim.step(
                out.command.rw_torque_cmd_nm, out.command.mtq_dipole_cmd_am2, dt_s=dt
            ).truth
        arr = np.asarray(per_step_ms, dtype=np.float64)
        rows.append(
            {
                "arm_group": arm_id,
                "n_steps": int(len(arr)),
                "step_mean_ms": float(np.mean(arr)),
                "step_median_ms": float(np.median(arr)),
                "step_p95_ms": float(np.percentile(arr, 95)),
                "step_p99_ms": float(np.percentile(arr, 99)),
                "budget_200ms_utilization_p99_pct": float(100.0 * np.percentile(arr, 99) / 200.0),
                "multi_ep_mean_ms": float(np.mean(step_times_ms)),
            }
        )
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out_csv, index=False)
    return rows


def _oracle_audit_worker(job: tuple[str, str, int, int]) -> dict[str, Any]:
    reg, strat, n_samp, seed_lo = job
    sc_cfg = _WORKER_SC_CFG
    oracle = PhysicalFeasibilityOracle(sc_cfg)
    return FaultSpace.audit_region_label_distribution(
        reg,  # type: ignore[arg-type]
        oracle,
        n_samples=n_samp,
        audit_seed=seed_lo,
        method="sobol",
        stratum=strat,  # type: ignore[arg-type]
        include_geometry=False,
    )


def _run_oracle_yield_audit(out_dir: Path, proposal_path: Path, workers: int) -> dict[str, Any]:
    """Audit post-AMEND-03 oracle label distributions strictly using dev seeds 200..999."""
    jobs: list[tuple[str, str, int, int]] = []
    for reg in ("test_ID", "test_OOD", "stress"):
        for strat in CONCRETE_STRATA:
            if strat == "hard_infeas_probe":
                jobs.append((reg, strat, 200, 600))
            else:
                jobs.append((reg, strat, 100, 500))
        jobs.append((reg, "mixed", 200, 700))

    if workers <= 1:
        _worker_init(str(SPACECRAFT_YAML), str(proposal_path))
        results = [_oracle_audit_worker(j) for j in jobs]
    else:
        with concurrent.futures.ProcessPoolExecutor(
            max_workers=workers,
            initializer=_worker_init,
            initargs=(str(SPACECRAFT_YAML), str(proposal_path)),
        ) as pool:
            results = list(pool.map(_oracle_audit_worker, jobs))

    df = pd.DataFrame(results)
    analysis_dir = out_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    df.to_csv(analysis_dir / "p10_oracle_yield_confirmation.csv", index=False)

    summary: dict[str, Any] = {"audit_seeds_used": "dev_200_999_only", "regions": {}}
    ctrl_strata = ("nominal", "bias_stiction", "partial_eff", "combined", "mismatch")
    for reg in ("test_ID", "test_OOD", "stress"):
        sub = df[df["region"] == reg]
        ctrl5 = sub[sub["stratum"].isin(ctrl_strata)]
        probe = sub[sub["stratum"] == "hard_infeas_probe"].iloc[0]
        mixed = sub[sub["stratum"] == "mixed"].iloc[0]
        planned_ctrl_n = 300  # 60 per stratum x 5
        planned_probe_n = 450 if reg == "test_ID" else (250 if reg == "test_OOD" else 200)
        exp_bnd = round(planned_probe_n * float(probe["pct_boundary"]) / 100.0, 1)
        exp_inf = round(planned_probe_n * float(probe["pct_infeasible"]) / 100.0, 1)
        summary["regions"][reg] = {
            "ctrl_5_strata_yield_pct": float(ctrl5["pct_controllable"].mean()),
            "ctrl_5_strata_min_pct": float(ctrl5["pct_controllable"].min()),
            "probe_n_audited": int(probe["n_total"]),
            "probe_pct_controllable": float(probe["pct_controllable"]),
            "probe_pct_boundary": float(probe["pct_boundary"]),
            "probe_pct_infeasible": float(probe["pct_infeasible"]),
            "mixed_pct_ctrl_bnd_inf": [
                float(mixed["pct_controllable"]),
                float(mixed["pct_boundary"]),
                float(mixed["pct_infeasible"]),
            ],
            "planned_v3_p11_draw": {
                "controllable_5x60_total": planned_ctrl_n,
                "hard_infeas_probe_total": planned_probe_n,
                "expected_boundary_from_probe": exp_bnd,
                "expected_infeasible_from_probe": exp_inf,
            },
        }
    (analysis_dir / "p10_oracle_yield_confirmation.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    return summary


def _summarize_sim2sim(raw_df: pd.DataFrame, out_dir: Path) -> None:
    analysis_dir = out_dir / "analysis"
    plots_dir = out_dir / "plots"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    plots_dir.mkdir(parents=True, exist_ok=True)
    raw_df.to_csv(analysis_dir / "p9_sim2sim_raw.csv", index=False)

    fast = raw_df[raw_df["backend"] == "fast"].copy()
    bsk = raw_df[raw_df["backend"] == "basilisk"].copy()
    m = fast.merge(
        bsk,
        on=[
            "arm_group",
            "train_seed",
            "panel_subset",
            "case_tag",
            "fault_sample_id",
            "stratum",
            "sample_seed",
        ],
        suffixes=("_fast", "_bsk"),
    )
    m["ratio_bsk_vs_fast"] = m["rms_attitude_err_deg_bsk"] / np.maximum(
        m["rms_attitude_err_deg_fast"], 1e-9
    )
    m["log_r_reg"] = np.log(
        (m["rms_attitude_err_deg_bsk"] + 0.05) / (m["rms_attitude_err_deg_fast"] + 0.05)
    )

    def _agg(sub: pd.DataFrame, cohort: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for arm, g in sub.groupby("arm_group", sort=True):
            km_f = compute_km_rmst(g["recovery_time_s_fast"], g["recovered_fast"])
            km_b = compute_km_rmst(g["recovery_time_s_bsk"], g["recovered_bsk"])
            conc = float(np.mean(g["loss_of_control_fast"] == g["loss_of_control_bsk"]))
            out.append(
                {
                    "cohort": cohort,
                    "arm_group": str(arm),
                    "n_pairs": int(len(g)),
                    "fast_loc_count": int(g["loss_of_control_fast"].sum()),
                    "bsk_loc_count": int(g["loss_of_control_bsk"].sum()),
                    "loc_concordance_pct": 100.0 * conc,
                    "fast_rms_median_deg": float(g["rms_attitude_err_deg_fast"].median()),
                    "bsk_rms_median_deg": float(g["rms_attitude_err_deg_bsk"].median()),
                    "fast_rms_p95_deg": float(np.percentile(g["rms_attitude_err_deg_fast"], 95)),
                    "bsk_rms_p95_deg": float(np.percentile(g["rms_attitude_err_deg_bsk"], 95)),
                    "raw_ratio_median": float(g["ratio_bsk_vs_fast"].median()),
                    "raw_ratio_p95": float(np.percentile(g["ratio_bsk_vs_fast"], 95)),
                    "raw_ratio_max": float(g["ratio_bsk_vs_fast"].max()),
                    "gmr_reg_bsk_vs_fast": float(np.exp(g["log_r_reg"].mean())),
                    "fast_rmst_80s": float(km_f["rmst_s"]),
                    "bsk_rmst_80s": float(km_b["rmst_s"]),
                    "delta_rmst_bsk_minus_fast_s": float(km_b["rmst_s"] - km_f["rmst_s"]),
                }
            )
        return out

    rows: list[dict[str, Any]] = []
    rows.extend(_agg(m, "ALL"))
    rows.extend(_agg(m[m["panel_subset"] == "stratified_val_30"], "stratified_val_30"))
    rows.extend(_agg(m[m["panel_subset"] == "dev_worst_6"], "dev_worst_6"))
    for strat in sorted(m["stratum"].unique()):
        rows.extend(_agg(m[m["stratum"] == strat], f"stratum_{strat}"))
    sum_df = pd.DataFrame(rows)
    sum_df.to_csv(analysis_dir / "p9_sim2sim_summary.csv", index=False)

    # Worst-6 breakdown table
    wsub = m[m["panel_subset"] == "dev_worst_6"]
    if not wsub.empty:
        wdf = (
            wsub.groupby(["fault_sample_id", "case_tag", "arm_group"], as_index=False)
            .agg(
                fast_rms_mean=("rms_attitude_err_deg_fast", "mean"),
                bsk_rms_mean=("rms_attitude_err_deg_bsk", "mean"),
                ratio_mean=("ratio_bsk_vs_fast", "mean"),
                fast_loc=("loss_of_control_fast", "sum"),
                bsk_loc=("loss_of_control_bsk", "sum"),
            )
            .sort_values(["fault_sample_id", "arm_group"])
        )
        wdf.to_csv(analysis_dir / "p9_sim2sim_dev_worst6.csv", index=False)

    # Plot Fast vs Basilisk comparison
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5), dpi=150)
    overall = sum_df[sum_df["cohort"] == "ALL"].set_index("arm_group")
    arms = [a for a in P9_SIM2SIM_ARMS if a in overall.index]
    x = np.arange(len(arms))
    w = 0.35
    axes[0].bar(
        x - w / 2, [overall.loc[a, "fast_rms_median_deg"] for a in arms], w, label="FastRK4"
    )
    axes[0].bar(
        x + w / 2,
        [overall.loc[a, "bsk_rms_median_deg"] for a in arms],
        w,
        label="Basilisk 2.12.2",
    )
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(arms, rotation=25, ha="right", fontsize=8)
    axes[0].set_ylabel("Median Steady RMS (deg)")
    axes[0].set_title("FastRK4 vs Basilisk 2.12.2 Pointing (n=36 Val/Dev Panel)")
    axes[0].grid(alpha=0.3, axis="y")
    axes[0].legend(fontsize=8)

    axes[1].bar(arms, [overall.loc[a, "gmr_reg_bsk_vs_fast"] for a in arms], color="#2b6cb0")
    axes[1].axhline(1.0, color="black", linestyle="--", linewidth=1.0)
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(arms, rotation=25, ha="right", fontsize=8)
    axes[1].set_ylabel("GMR_reg (Basilisk / Fast)")
    axes[1].set_title("Fast-vs-Basilisk Regularized Degradation Ratio")
    axes[1].grid(alpha=0.3, axis="y")
    fig.tight_layout()
    fig.savefig(plots_dir / "p9_sim2sim_comparison.png")
    plt.close(fig)


def _summarize_h8(raw_df: pd.DataFrame, out_dir: Path) -> None:
    analysis_dir = out_dir / "analysis"
    plots_dir = out_dir / "plots"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    plots_dir.mkdir(parents=True, exist_ok=True)
    raw_df.to_csv(analysis_dir / "p9_h8_sweeps_raw.csv", index=False)

    base = raw_df[raw_df["sweep_group"] == "baseline"].copy()
    base_ref = (
        base.groupby(["arm_group", "train_seed", "fault_sample_id"], as_index=False)[
            "rms_attitude_err_deg"
        ]
        .mean()
        .rename(columns={"rms_attitude_err_deg": "base_rms_deg"})
    )
    m = raw_df.merge(base_ref, on=["arm_group", "train_seed", "fault_sample_id"], how="left")
    m["log_r_vs_nom"] = np.log(
        (m["rms_attitude_err_deg"] + 0.05) / (m["base_rms_deg"] + 0.05)
    )

    rows: list[dict[str, Any]] = []
    for (sgrp, slbl, arm), g in m.groupby(["sweep_group", "sweep_label", "arm_group"], sort=True):
        km = compute_km_rmst(g["recovery_time_s"], g["recovered"])
        rows.append(
            {
                "sweep_group": str(sgrp),
                "sweep_label": str(slbl),
                "arm_group": str(arm),
                "n_rows": int(len(g)),
                "loc_count": int(g["loss_of_control"].sum()),
                "loc_pct": 100.0 * float(g["loss_of_control"].mean()),
                "rms_median_deg": float(g["rms_attitude_err_deg"].median()),
                "rms_p95_deg": float(np.percentile(g["rms_attitude_err_deg"], 95)),
                "gmr_reg_vs_nom": float(np.exp(g["log_r_vs_nom"].mean())),
                "rmst_80s": float(km["rmst_s"]),
                "mean_cycle_ms": float(g["mean_cycle_time_ms"].mean()),
            }
        )
    sum_df = pd.DataFrame(rows)
    sum_df.to_csv(analysis_dir / "p9_h8_sweeps_summary.csv", index=False)

    fig, axes = plt.subplots(2, 2, figsize=(12, 8), dpi=150)
    groups_plot = [
        ("rw_lag_scale", axes[0, 0], "RW Lag Scale Multiplier"),
        ("control_delay", axes[0, 1], "Control Loop Delay (Steps @ 5 Hz)"),
        ("sensor_quantization", axes[1, 0], "Sensor Quantisation Profile"),
        ("sensor_bias", axes[1, 1], "Unmodeled Sensor Bias"),
    ]
    for grp_name, ax, title in groups_plot:
        sub = pd.concat(
            [
                sum_df[sum_df["sweep_group"] == "baseline"],
                sum_df[sum_df["sweep_group"] == grp_name],
            ],
            ignore_index=True,
        )
        for arm in H8_ARMS:
            asub = sub[sub["arm_group"] == arm]
            ax.plot(asub["sweep_label"], asub["rms_median_deg"], marker="o", label=arm)
        ax.set_title(title)
        ax.set_ylabel("Median Steady RMS (deg)")
        ax.tick_params(axis="x", rotation=22, labelsize=8)
        ax.grid(alpha=0.3)
        ax.legend(fontsize=7)
    fig.suptitle("V3-P9 Software-in-the-Loop Sensitivity Sweeps (H8, n=36 Panel)")
    fig.tight_layout()
    fig.savefig(plots_dir / "p9_h8_sweeps.png")
    plt.close(fig)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--part",
        choices=("benchmark", "sim2sim", "h8", "oracle", "report", "all"),
        required=True,
    )
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--proposal", type=Path, default=DEFAULT_FREEZE_PROPOSAL)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--a10-strat-seeds", type=int, default=3)
    parser.add_argument("--a49-strat-seeds", type=int, default=2)
    parser.add_argument("--worst-seeds", type=int, default=8)
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args(argv)

    t0 = time.perf_counter()
    git_dirty = _check_clean_git_tree(allow_dirty=bool(args.allow_dirty))
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = REPO_ROOT / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    panel = build_p9_val_dev_panel(SPACECRAFT_YAML)
    sim_cache = out_dir / "cache" / "sim2sim_cache.jsonl"
    h8_cache = out_dir / "cache" / "h8_cache.jsonl"

    if args.part == "benchmark":
        _run_benchmark(args.proposal)
        return 0

    if args.part in ("sim2sim", "all"):
        if not is_basilisk_available():
            raise RuntimeError("Part 'sim2sim' requires codes/v3/.venv_bsk with Basilisk 2.12.2.")
        jobs = _sim2sim_jobs(
            panel,
            a10_strat_seeds=int(args.a10_strat_seeds),
            a49_strat_seeds=int(args.a49_strat_seeds),
            worst_seeds=int(args.worst_seeds),
        )
        rows = _execute_jobs_cached(
            jobs,
            cache_path=sim_cache,
            proposal_path=args.proposal,
            workers=int(args.workers),
            label="P9-sim2sim",
        )
        _summarize_sim2sim(pd.DataFrame(rows), out_dir)

    if args.part in ("h8", "all"):
        h_jobs = _h8_jobs(panel)
        h_rows = _execute_jobs_cached(
            h_jobs,
            cache_path=h8_cache,
            proposal_path=args.proposal,
            workers=int(args.workers),
            label="P9-H8",
        )
        _summarize_h8(pd.DataFrame(h_rows), out_dir)
        _measure_host_cycle_times(
            panel,
            args.proposal,
            out_dir / "analysis" / "p9_host_cycle_times.csv",
        )

    if args.part in ("oracle", "all"):
        _run_oracle_yield_audit(out_dir, args.proposal, workers=int(args.workers))

    if args.part in ("report", "all"):
        sc_sha = _file_sha256(SPACECRAFT_YAML)
        meta = capture_run_metadata(config_hash=sc_sha, cwd=WORKSPACE_ROOT)
        manifest = {
            "experiment_id": "E-41",
            "mode": "DEV",
            "panel_count": len(panel),
            "stratified_val_count": sum(
                1 for p in panel if p["panel_subset"] == "stratified_val_30"
            ),
            "dev_worst_count": sum(1 for p in panel if p["panel_subset"] == "dev_worst_6"),
            "a10_strat_seeds": int(args.a10_strat_seeds),
            "a49_strat_seeds": int(args.a49_strat_seeds),
            "worst_seeds": int(args.worst_seeds),
            "locked_regions_accessed": False,
            "quarantined_100_109_touched": False,
            "git_commit": meta.git_commit,
            "git_dirty": bool(git_dirty),
            "timestamp_utc": meta.timestamp_utc,
            "wall_time_s": round(time.perf_counter() - t0, 2),
            "status": "VALID (DEV)" if not git_dirty else "DEV",
        }
        (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"[E-41] Manifest written: {out_dir / 'manifest.json'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
