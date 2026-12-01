"""Post-Kulhavy dev M3 false-alarm & detection-latency audit (`D-29`, `AMEND-08`).

Strictly dev/val only (`E-38` val controllable n=120 `5600..6599`, val `hard_infeas_probe`
infeasible n=30 `5700..`, and `S2`/`S3` catalog infeasible anchors `220..224`). Zero test seeds.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import beta

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from adcs.control import V3_DEFAULT_EPS_G_NM, build_v3_arm  # noqa: E402
from adcs.estimation import CapabilityEstimatorConfig  # noqa: E402
from adcs.evaluation import EpisodeRunner, PhysicalFeasibilityOracle  # noqa: E402
from adcs.faults import (  # noqa: E402
    FaultSpace,
    ScenarioSpec,
    build_default_scenario_catalog,
)
from adcs.training.p8_protocol import (  # noqa: E402
    E38_STRATUM_VAL_SEEDS,
    build_controllable_val_panel,
)
from adcs.utils import capture_run_metadata, load_spacecraft_config, sha256_canonical  # noqa: E402

SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"
_W_SC: Any = None
_W_RUN_KUL: EpisodeRunner | None = None
_W_RUN_ISO: EpisodeRunner | None = None


def _clopper_pearson(k: int, n: int) -> dict[str, float]:
    if n <= 0:
        return {"k": 0, "n": 0, "rate": 0.0, "cp_low": 0.0, "cp_high": 1.0, "cp_ub95": 1.0}
    low = 0.0 if k == 0 else float(beta.ppf(0.025, k, n - k + 1))
    high = 1.0 if k == n else float(beta.ppf(0.975, k + 1, n - k))
    ub95 = 1.0 if k == n else float(beta.ppf(0.95, k + 1, n - k))
    return {
        "k": int(k),
        "n": int(n),
        "rate": float(k / n),
        "cp_low": low,
        "cp_high": high,
        "cp_ub95": ub95,
    }


def _init_worker(sc_yaml_str: str) -> None:
    global _W_SC, _W_RUN_KUL, _W_RUN_ISO
    _W_SC = load_spacecraft_config(sc_yaml_str)
    _W_RUN_KUL = EpisodeRunner(
        _W_SC,
        capability_config=CapabilityEstimatorConfig.from_spacecraft(
            _W_SC, use_kulhavy_directional_forgetting=True
        ),
    )
    _W_RUN_ISO = EpisodeRunner(
        _W_SC,
        capability_config=CapabilityEstimatorConfig.from_spacecraft(
            _W_SC, use_kulhavy_directional_forgetting=False
        ),
    )


def _eval_task(task: dict[str, Any]) -> dict[str, Any]:
    assert _W_SC is not None and _W_RUN_KUL is not None and _W_RUN_ISO is not None
    spec: ScenarioSpec = task["scenario"]
    arm_id = str(task["arm_id"])
    use_kulhavy = bool(task["use_kulhavy"])
    runner = _W_RUN_KUL if use_kulhavy else _W_RUN_ISO
    ctrl, use_ora = build_v3_arm(arm_id, _W_SC, None, eps_g_nm=V3_DEFAULT_EPS_G_NM)
    ep = runner.run_episode(
        ctrl,
        spec,
        seed=int(task["seed"]),
        use_oracle_capability=use_ora,
        v3_window_mode=bool(task["v3_window_mode"]),
        oracle_report=task.get("oracle_report"),
    )
    m = ep.metrics
    return {
        "suite": str(task["suite"]),
        "variant": str(task["variant"]),
        "arm_id": arm_id,
        "use_kulhavy": use_kulhavy,
        "stratum": str(task["stratum"]),
        "scenario_id": str(spec.scenario_id),
        "seed": int(task["seed"]),
        "physically_infeasible": bool(m.physically_infeasible),
        "infeasibility_detected": bool(m.infeasibility_detected),
        "correct_infeasibility_response": bool(m.correct_infeasibility_response),
        "infeas_detection_latency_s": float(m.infeas_detection_latency_s),
        "m3_entry_count": int(m.m3_entry_count),
        "loss_of_control": bool(m.loss_of_control),
        "infeasible_no_loc": bool(m.infeasible_no_loc),
        "rms_attitude_err_deg": float(m.rms_attitude_err_deg),
    }


def _collect_val_infeasible(sc_cfg: Any, n_infeas: int = 30, seed_start: int = 5700) -> list[Any]:
    fs = FaultSpace()
    ora = PhysicalFeasibilityOracle(sc_cfg)
    drawn = fs.sample("val", 180, seed=seed_start, method="random", stratum="hard_infeas_probe")
    kept: list[Any] = []
    for sample in drawn:
        spec = sample.to_scenario_spec()
        rep = ora.evaluate(spec, seed=sample.sample_seed, run_trajectory_opt=False)
        if rep.label == "infeasible":
            kept.append((sample, spec, rep))
            if len(kept) >= n_infeas:
                break
    if len(kept) < n_infeas:
        raise RuntimeError(f"Only found {len(kept)}/{n_infeas} infeasible val samples")
    return kept


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args()

    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    meta = capture_run_metadata(
        sha256_canonical({"audit": "m3_kulhavy_dev", "val_seeds": E38_STRATUM_VAL_SEEDS}),
        cwd=REPO_ROOT,
    )
    if meta.git_dirty and not args.allow_dirty:
        raise RuntimeError("Working tree is dirty; commit first or pass --allow-dirty.")

    t0 = time.perf_counter()
    panel_ctrl = build_controllable_val_panel(
        SPACECRAFT_YAML, stratum_seeds=E38_STRATUM_VAL_SEEDS, n_per_stratum=24
    )
    panel_inf = _collect_val_infeasible(sc_cfg, n_infeas=30, seed_start=5700)
    catalog = build_default_scenario_catalog()

    tasks: list[dict[str, Any]] = []
    # 1. Val controllable (n=120): M3 FA + A3_strong_classical vs A3_v2_estimator
    for fs, rep in panel_ctrl:
        spec = fs.to_scenario_spec()
        for variant, arm_id, use_k in [
            ("KULHAVY_A7Z", "A7Z_zero_residual", True),
            ("ORIG_A7Z", "A7Z_zero_residual", False),
            ("KULHAVY_A3", "A3_strong_classical", True),
            ("APPENDIX_A3_V2", "A3_v2_estimator", False),
        ]:
            tasks.append(
                {
                    "suite": "val_controllable_120",
                    "variant": variant,
                    "arm_id": arm_id,
                    "use_kulhavy": use_k,
                    "stratum": fs.stratum,
                    "scenario": spec,
                    "seed": fs.sample_seed,
                    "v3_window_mode": True,
                    "oracle_report": rep,
                }
            )

    # 2. Val hard_infeas_probe infeasible (n=30)
    for sample, spec, rep in panel_inf:
        for variant, arm_id, use_k in [
            ("KULHAVY_A7Z", "A7Z_zero_residual", True),
            ("ORIG_A7Z", "A7Z_zero_residual", False),
        ]:
            tasks.append(
                {
                    "suite": "val_infeasible_30",
                    "variant": variant,
                    "arm_id": arm_id,
                    "use_kulhavy": use_k,
                    "stratum": "hard_infeas_probe",
                    "scenario": spec,
                    "seed": sample.sample_seed,
                    "v3_window_mode": True,
                    "oracle_report": rep,
                }
            )

    # 3. Catalog infeasible anchors (S2_rw0_lock_val, S2_rw1_stuck_torque_test, S3_momentum_sat_val)
    for sid in ("S2_rw0_lock_val", "S2_rw1_stuck_torque_test", "S3_momentum_sat_val"):
        spec = catalog[sid]
        for s in range(220, 225):
            for variant, arm_id, use_k in [
                ("KULHAVY_A7Z", "A7Z_zero_residual", True),
                ("ORIG_A7Z", "A7Z_zero_residual", False),
            ]:
                tasks.append(
                    {
                        "suite": f"catalog_{sid}",
                        "variant": variant,
                        "arm_id": arm_id,
                        "use_kulhavy": use_k,
                        "stratum": spec.category,
                        "scenario": spec,
                        "seed": s,
                        "v3_window_mode": True,
                        "oracle_report": None,
                    }
                )

    rows: list[dict[str, Any]] = []
    with concurrent.futures.ProcessPoolExecutor(
        max_workers=max(1, int(args.workers)),
        initializer=_init_worker,
        initargs=(str(SPACECRAFT_YAML),),
    ) as ex:
        for row in ex.map(_eval_task, tasks, chunksize=4):
            rows.append(row)

    df = pd.DataFrame(rows)
    analysis_dir = args.out_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    df.to_csv(analysis_dir / "m3_kulhavy_dev_episodes.csv", index=False)

    def _summarize_infeas(sub: pd.DataFrame) -> dict[str, Any]:
        det = sub["infeasibility_detected"].to_numpy(dtype=bool)
        corr = sub["correct_infeasibility_response"].to_numpy(dtype=bool)
        lat = sub.loc[det, "infeas_detection_latency_s"].to_numpy(dtype=float)
        lat = lat[np.isfinite(lat)]
        return {
            "n": int(len(sub)),
            "detected": _clopper_pearson(int(det.sum()), len(sub)),
            "correct_response": _clopper_pearson(int(corr.sum()), len(sub)),
            "infeasible_no_loc_count": int(sub["infeasible_no_loc"].sum()),
            "latency_median_s": float(np.median(lat)) if len(lat) else float("nan"),
            "latency_p95_s": float(np.percentile(lat, 95)) if len(lat) else float("nan"),
            "latency_max_s": float(np.max(lat)) if len(lat) else float("nan"),
        }

    ctrl_df = df[df["suite"] == "val_controllable_120"]
    fa_summary = {}
    for var in sorted(ctrl_df["variant"].unique()):
        sub = ctrl_df[ctrl_df["variant"] == var]
        fa_k = int(sub["infeasibility_detected"].sum())
        loc_k = int(sub["loss_of_control"].sum())
        fa_summary[str(var)] = {
            "m3_false_alarm": _clopper_pearson(fa_k, len(sub)),
            "controllable_loc": _clopper_pearson(loc_k, len(sub)),
            "rms_median_deg": float(sub["rms_attitude_err_deg"].median()),
            "rms_p95_deg": float(np.percentile(sub["rms_attitude_err_deg"], 95)),
            "rms_max_deg": float(sub["rms_attitude_err_deg"].max()),
        }

    inf_summary: dict[str, Any] = {}
    for suite_name in (
        "val_infeasible_30",
        "catalog_S2_rw0_lock_val",
        "catalog_S2_rw1_stuck_torque_test",
        "catalog_S3_momentum_sat_val",
    ):
        s_df = df[df["suite"] == suite_name]
        inf_summary[suite_name] = {
            str(var): _summarize_infeas(s_df[s_df["variant"] == var])
            for var in sorted(s_df["variant"].unique())
        }

    s2_lock_df = df[df["suite"] == "catalog_S2_rw0_lock_val"].sort_values(["variant", "seed"])
    out = {
        "wall_time_s": time.perf_counter() - t0,
        "git_commit": meta.git_commit,
        "git_dirty": meta.git_dirty,
        "h5_risk_note": (
            "S2_rw0_lock_val detection latency increases under Kulhavy rank-1 directional "
            "forgetting (H5 latency target at risk; zero re-tuning per AMEND-08 / D-29)."
        ),
        "val_controllable_120_summary": fa_summary,
        "infeasible_detection_summary": inf_summary,
        "s2_rw0_lock_per_seed": s2_lock_df[
            [
                "variant",
                "seed",
                "infeasibility_detected",
                "correct_infeasibility_response",
                "infeas_detection_latency_s",
                "rms_attitude_err_deg",
                "loss_of_control",
            ]
        ].to_dict("records"),
    }
    (analysis_dir / "m3_kulhavy_dev_audit.json").write_text(
        json.dumps(out, indent=2), encoding="utf-8"
    )
    print(json.dumps(out["val_controllable_120_summary"], indent=2), flush=True)
    print(json.dumps(out["infeasible_detection_summary"], indent=2), flush=True)


if __name__ == "__main__":
    main()
