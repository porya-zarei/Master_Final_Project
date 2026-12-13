"""Execute E-44 (V4-P1): No-hardware PEH SIL regression, Mode L/RT parity, and P-H5 faults.

- Part A: Reproduces E-43 C6 val seeds 8810..8839 (FastRK4, A10 + A7Z) over ICD_V4 UDP
  (all 30 seeds x 2 arms = 60 eps) and virtual-serial TCP-COBS+CRC16 (8810..8815 x 2 = 12 eps),
  verifying parity against E-43 archived `c6_sil_fast_results.csv` (d0_j0_p0) and float32 deploy.
- Part B: Evaluates fresh V4 seeds 70000..70059 (Mode L 60x2 = 120 eps vs in-process float32,
  Mode RT wall-clock 6x20 s runs across UDP & COBS, and P-H5 loss/CRC/NaN/kill recovery).
"""

from __future__ import annotations

import csv
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np

V4_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = V4_ROOT.parents[1]
V3_ROOT = V4_ROOT.parent / "v3"
V3_SRC = V3_ROOT / "src"
for p in (str(REPO_ROOT), str(V3_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from adcs.faults import decode_unit_vector
from adcs.faults.space import UNIT_DIM, ScenarioSpec
from adcs.utils import SeedManager, load_spacecraft_config

from codes.v4.peh import (
    ExternalSilServer,
    ImpairedTransport,
    TcpCobsTransport,
    UdpTransport,
    expected_f32_weights_sha256,
    get_wsl_host_ip,
    run_inproc_float32_baseline,
    run_pil_episode,
)

NPZ_PATH = V3_SRC / "adcs" / "deploy" / "artifacts" / "a10_seed90001_actor.npz"
E43_C6_CSV = V3_ROOT / "experiments" / "E043_pil_readiness" / "c6_sil" / "c6_fast_sil.csv"
OUT_DIR = V4_ROOT / "experiments" / "E044_peh_sil_regression"
WSL_BIN = "/mnt/e/Education/Master/Final_Project/codes/v4/icd/ccr_v4_sil_server"

E43_STRATA = ("nominal", "bias_stiction", "partial_eff", "combined", "mismatch", "hard_infeas_probe")
V4_CTRL_STRATA = ("nominal", "bias_stiction", "partial_eff", "combined", "mismatch")


def _make_e43_spec(seed: int) -> tuple[str, ScenarioSpec]:
    strat = E43_STRATA[(seed - 8810) % len(E43_STRATA)]
    u = SeedManager(seed).spawn_rng("e43_c6_sil").uniform(0.0, 1.0, size=UNIT_DIM)
    fs = decode_unit_vector(u, region="val", stratum=strat, sample_seed=seed, duration_s=160.0)
    return strat, fs.to_scenario_spec()


def _make_v4_spec(seed: int, *, duration_s: float = 160.0) -> tuple[str, ScenarioSpec]:
    strat = V4_CTRL_STRATA[(seed - 70000) % len(V4_CTRL_STRATA)]
    u = SeedManager(seed).spawn_rng("v4_p1_sil").uniform(0.0, 1.0, size=UNIT_DIM)
    fs = decode_unit_vector(
        u, region="val", stratum=strat, sample_seed=seed, duration_s=duration_s
    )
    return strat, fs.to_scenario_spec()


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    t0_wall = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    wsl_ip = get_wsl_host_ip("Ubuntu")

    # Load archived E-43 C6 baseline (d0_j0_p0)
    e43_ref: dict[tuple[int, str], dict[str, str]] = {}
    with E43_C6_CSV.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["condition"] == "d0_j0_p0":
                e43_ref[(int(row["seed"]), row["arm"])] = row

    cmd_udp = ["wsl", "-d", "Ubuntu", "bash", "-lc", f"{WSL_BIN} --udp 19131 --any"]
    cmd_cobs = ["wsl", "-d", "Ubuntu", "bash", "-lc", f"{WSL_BIN} --tcp-cobs 19132 --any"]

    c6_rows: list[dict[str, Any]] = []
    v4_l_rows: list[dict[str, Any]] = []
    v4_rt_rows: list[dict[str, Any]] = []
    fault_rows: list[dict[str, Any]] = []

    with ExternalSilServer(cmd_udp) as srv_udp, ExternalSilServer(cmd_cobs) as srv_cobs:
        tr_udp = UdpTransport(wsl_ip, srv_udp.port, timeout_s=2.0)
        tr_udp.connect()
        tr_cobs = TcpCobsTransport(wsl_ip, srv_cobs.port, timeout_s=2.0)
        tr_cobs.connect()
        try:
            # --- Part A: E-43 C6 Regression (8810..8839 UDP + 8810..8815 COBS) ---
            for seed in range(8810, 8840):
                strat, spec = _make_e43_spec(seed)
                for zero_res in (False, True):
                    res = run_pil_episode(
                        sc_cfg=sc_cfg,
                        spec=spec,
                        seed=seed,
                        transport=tr_udp,
                        npz_path=NPZ_PATH,
                        zero_residual=zero_res,
                        run_mode="L",
                    )
                    ref_r = e43_ref[(seed, res.arm)]
                    ref_rms = float(ref_r["rms_deg"])
                    ref_loc = ref_r["loc"].strip().lower() in ("1", "true")
                    ref_m3 = int(ref_r["m3_step"])
                    c6_rows.append(
                        {
                            "transport": "udp",
                            "seed": seed,
                            "stratum": strat,
                            "arm": res.arm,
                            "v4_rms_deg": res.rms_deg,
                            "e43_rms_deg": ref_rms,
                            "delta_rms_deg": abs(res.rms_deg - ref_rms),
                            "v4_loc": res.loc,
                            "e43_loc": ref_loc,
                            "loc_agree": (res.loc == ref_loc),
                            "v4_m3_step": res.m3_step,
                            "e43_m3_step": ref_m3,
                            "delta_m3_step": (
                                0 if (res.m3_step < 0 and ref_m3 < 0) else abs(res.m3_step - ref_m3)
                            ),
                            "mean_rtt_us": res.mean_rtt_us,
                            "max_target_step_us": res.max_target_step_us,
                        }
                    )

            for seed in range(8810, 8816):
                strat, spec = _make_e43_spec(seed)
                for zero_res in (False, True):
                    res = run_pil_episode(
                        sc_cfg=sc_cfg,
                        spec=spec,
                        seed=seed,
                        transport=tr_cobs,
                        npz_path=NPZ_PATH,
                        zero_residual=zero_res,
                        run_mode="L",
                    )
                    ref_r = e43_ref[(seed, res.arm)]
                    ref_rms = float(ref_r["rms_deg"])
                    ref_loc = ref_r["loc"].strip().lower() in ("1", "true")
                    ref_m3 = int(ref_r["m3_step"])
                    c6_rows.append(
                        {
                            "transport": "tcp_cobs",
                            "seed": seed,
                            "stratum": strat,
                            "arm": res.arm,
                            "v4_rms_deg": res.rms_deg,
                            "e43_rms_deg": ref_rms,
                            "delta_rms_deg": abs(res.rms_deg - ref_rms),
                            "v4_loc": res.loc,
                            "e43_loc": ref_loc,
                            "loc_agree": (res.loc == ref_loc),
                            "v4_m3_step": res.m3_step,
                            "e43_m3_step": ref_m3,
                            "delta_m3_step": (
                                0 if (res.m3_step < 0 and ref_m3 < 0) else abs(res.m3_step - ref_m3)
                            ),
                            "mean_rtt_us": res.mean_rtt_us,
                            "max_target_step_us": res.max_target_step_us,
                        }
                    )

            # --- Part B1: Fresh V4 Seeds 70000..70059 Mode L (UDP vs host Python f32) ---
            for seed in range(70000, 70060):
                strat, spec = _make_v4_spec(seed, duration_s=160.0)
                for zero_res in (False, True):
                    py_rms, _py_pk, py_loc = run_inproc_float32_baseline(
                        sc_cfg=sc_cfg, spec=spec, seed=seed, npz_path=NPZ_PATH, zero_residual=zero_res
                    )
                    res = run_pil_episode(
                        sc_cfg=sc_cfg,
                        spec=spec,
                        seed=seed,
                        transport=tr_udp,
                        npz_path=NPZ_PATH,
                        zero_residual=zero_res,
                        run_mode="L",
                    )
                    v4_l_rows.append(
                        {
                            "seed": seed,
                            "stratum": strat,
                            "arm": res.arm,
                            "c99_rms_deg": res.rms_deg,
                            "py_f32_rms_deg": py_rms,
                            "delta_rms_deg": abs(res.rms_deg - py_rms),
                            "c99_loc": res.loc,
                            "py_loc": py_loc,
                            "loc_agree": (res.loc == py_loc),
                            "mean_rtt_us": res.mean_rtt_us,
                            "mean_target_step_us": res.mean_target_step_us,
                            "max_target_step_us": res.max_target_step_us,
                        }
                    )

            # --- Part B2: Mode RT Wall-Clock Runs (seeds 70000..70002, 20 s each) ---
            for seed in (70000, 70001, 70002):
                strat, spec_rt = _make_v4_spec(seed, duration_s=20.0)
                for tname, tr_obj in (("udp", tr_udp), ("tcp_cobs", tr_cobs)):
                    res_l = run_pil_episode(
                        sc_cfg=sc_cfg,
                        spec=spec_rt,
                        seed=seed,
                        transport=tr_obj,
                        npz_path=NPZ_PATH,
                        zero_residual=False,
                        run_mode="L",
                    )
                    res_rt = run_pil_episode(
                        sc_cfg=sc_cfg,
                        spec=spec_rt,
                        seed=seed,
                        transport=tr_obj,
                        npz_path=NPZ_PATH,
                        zero_residual=False,
                        run_mode="RT",
                        peh_jitter_warn_ms=5.0,
                    )
                    v4_rt_rows.append(
                        {
                            "transport": tname,
                            "seed": seed,
                            "stratum": strat,
                            "mode_l_rms_deg": res_l.rms_deg,
                            "mode_rt_rms_deg": res_rt.rms_deg,
                            "delta_rms_deg": abs(res_rt.rms_deg - res_l.rms_deg),
                            "mode_l_loc": res_l.loc,
                            "mode_rt_loc": res_rt.loc,
                            "mean_rtt_us": res_rt.mean_rtt_us,
                            "p99_rtt_us": res_rt.p99_rtt_us,
                            "max_rtt_us": res_rt.max_rtt_us,
                            "max_peh_jitter_ms": res_rt.max_peh_jitter_ms,
                            "peh_jitter_flagged": res_rt.peh_jitter_flagged,
                            "clock_offset_us": res_rt.clock_offset_us,
                        }
                    )
        finally:
            tr_udp.close()
            tr_cobs.close()

        # --- Part B3: P-H5 Transport & Process Fault Injection ---
        for label, drop_s, corr_s, nan_s, restart_s in (
            ("drop_burst_gt_nmiss", {10, 11, 12, 13}, set(), set(), None),
            ("crc_corrupt_burst", set(), {20, 21, 22}, set(), None),
            ("nan_sensor_inject", set(), set(), {30, 31, 32}, None),
            ("mid_episode_kill_restart", set(), set(), set(), 45),
        ):
            _, spec_f = _make_v4_spec(70010, duration_s=20.0)
            raw_t = UdpTransport(wsl_ip, srv_udp.port, timeout_s=0.15)
            imp = ImpairedTransport(
                raw_t, seed=70010, force_drop_steps=drop_s, force_corrupt_steps=corr_s
            )
            imp.connect()
            try:
                rf = run_pil_episode(
                    sc_cfg=sc_cfg,
                    spec=spec_f,
                    seed=70010,
                    transport=imp,
                    npz_path=NPZ_PATH,
                    zero_residual=False,
                    run_mode="L",
                    nan_inject_steps=nan_s,
                    mid_episode_restart_step=restart_s,
                    restart_callback=(lambda: srv_udp.kill_and_restart("Ubuntu"))
                    if restart_s is not None
                    else None,
                )
                row = asdict(rf)
                row["fault_scenario"] = label
                row["recovered_finite"] = bool(np.isfinite(rf.rms_deg))
                fault_rows.append(row)
            finally:
                imp.close()

    _write_csv(OUT_DIR / "c6_regression.csv", c6_rows)
    _write_csv(OUT_DIR / "v4_mode_l.csv", v4_l_rows)
    _write_csv(OUT_DIR / "v4_mode_rt.csv", v4_rt_rows)
    _write_csv(OUT_DIR / "v4_fault_injection.csv", fault_rows)

    c6_dr = [float(r["delta_rms_deg"]) for r in c6_rows]
    c6_udp_dr = [float(r["delta_rms_deg"]) for r in c6_rows if r["transport"] == "udp"]
    c6_cobs_dr = [float(r["delta_rms_deg"]) for r in c6_rows if r["transport"] == "tcp_cobs"]
    v4_dr = [float(r["delta_rms_deg"]) for r in v4_l_rows]

    c6_rep: dict[str, Any] = {
        "total_episodes": len(c6_rows),
        "udp_episodes": len(c6_udp_dr),
        "cobs_episodes": len(c6_cobs_dr),
        "median_delta_rms_deg": float(np.median(c6_dr)),
        "max_delta_rms_deg": float(np.max(c6_dr)),
        "all_loc_agree": all(bool(r["loc_agree"]) for r in c6_rows),
        "max_delta_m3_step": int(max(int(r["delta_m3_step"]) for r in c6_rows)),
        "pass_p_h1": bool(
            np.median(c6_dr) <= 0.002
            and np.max(c6_dr) <= 0.01
            and all(bool(r["loc_agree"]) for r in c6_rows)
        ),
    }
    v4_l_rep: dict[str, Any] = {
        "seeds": "70000..70059",
        "total_episodes": len(v4_l_rows),
        "median_delta_rms_deg": float(np.median(v4_dr)),
        "max_delta_rms_deg": float(np.max(v4_dr)),
        "all_loc_agree": all(bool(r["loc_agree"]) for r in v4_l_rows),
        "loc_a10": sum(1 for r in v4_l_rows if r["arm"] == "A10_ccr_v3" and r["c99_loc"]),
        "loc_a7z": sum(1 for r in v4_l_rows if r["arm"] == "A7Z_zero_residual" and r["c99_loc"]),
        "max_target_step_us": float(max(float(r["max_target_step_us"]) for r in v4_l_rows)),
        "pass_p_h1": bool(
            np.median(v4_dr) <= 0.002
            and np.max(v4_dr) <= 0.01
            and all(bool(r["loc_agree"]) for r in v4_l_rows)
        ),
    }
    v4_rt_rep: dict[str, Any] = {
        "episodes": len(v4_rt_rows),
        "all_loc_agree": all(bool(r["mode_l_loc"] == r["mode_rt_loc"]) for r in v4_rt_rows),
        "max_delta_rms_deg": float(max(float(r["delta_rms_deg"]) for r in v4_rt_rows)),
        "max_rtt_us": float(max(float(r["max_rtt_us"]) for r in v4_rt_rows)),
        "max_peh_jitter_ms": float(max(float(r["max_peh_jitter_ms"]) for r in v4_rt_rows)),
        "jitter_flagged_episodes": sum(1 for r in v4_rt_rows if r["peh_jitter_flagged"]),
    }
    fault_rep: dict[str, Any] = {
        "scenarios": len(fault_rows),
        "all_recovered_finite": all(bool(r["recovered_finite"]) for r in fault_rows),
        "watchdog_trips_total": sum(int(r["watchdog_trips"]) for r in fault_rows),
    }
    summary: dict[str, Any] = {
        "experiment_id": "E-44",
        "phase": "V4-P1",
        "wall_time_s": round(time.perf_counter() - t0_wall, 2),
        "hello_weights_sha256": expected_f32_weights_sha256(NPZ_PATH),
        "c6_reproduction": c6_rep,
        "v4_fresh_mode_l": v4_l_rep,
        "v4_mode_rt": v4_rt_rep,
        "p_h5_fault_injection": fault_rep,
    }
    (OUT_DIR / "e44_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    md = [
        "# E-44 Report — `V4-P1` PEH Harness & `ICD_V4` SIL Regression",
        "",
        (
            f"- **Wall Time:** `{summary['wall_time_s']} s` | **Overall Parity (`P-H1`):** "
            f"C6={c6_rep['pass_p_h1']} | V4 Mode L={v4_l_rep['pass_p_h1']}"
        ),
        (
            f"- **C6 Reproduction (`8810..8839`, {c6_rep['total_episodes']} eps):** "
            f"median |dRMS| = `{c6_rep['median_delta_rms_deg']:.3e}°`, "
            f"max = `{c6_rep['max_delta_rms_deg']:.3e}°`, "
            f"LoC agree = `{c6_rep['all_loc_agree']}`, "
            f"max dM3 = `{c6_rep['max_delta_m3_step']}` steps"
        ),
        (
            f"- **Fresh V4 Mode L (`70000..70059`, {v4_l_rep['total_episodes']} eps):** "
            f"median |dRMS| = `{v4_l_rep['median_delta_rms_deg']:.3e}°`, "
            f"max = `{v4_l_rep['max_delta_rms_deg']:.3e}°`, "
            f"LoC A10=`{v4_l_rep['loc_a10']}/60`, A7Z=`{v4_l_rep['loc_a7z']}/60`, "
            f"all agree=`{v4_l_rep['all_loc_agree']}`"
        ),
        (
            f"- **Mode RT Wall-Clock (`6` eps):** max |dRMS| = `{v4_rt_rep['max_delta_rms_deg']:.3e}°`, "
            f"max RTT = `{v4_rt_rep['max_rtt_us']:.1f} us`, "
            f"max Windows PEH jitter = `{v4_rt_rep['max_peh_jitter_ms']:.3f} ms`"
        ),
        (
            f"- **P-H5 Fault Injection (`4` scenarios):** all_recovered_finite=`{fault_rep['all_recovered_finite']}`, "
            f"watchdog_trips=`{fault_rep['watchdog_trips_total']}`"
        ),
    ]
    (OUT_DIR / "e44_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0 if (c6_rep["pass_p_h1"] and v4_l_rep["pass_p_h1"] and fault_rep["all_recovered_finite"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
