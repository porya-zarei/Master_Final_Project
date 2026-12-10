"""Execute E-43 Part C4: Generate C weights header & 50 dev golden eps; test C99 in WSL2.

Uses fresh `val` seeds `8760..8809` ONLY (40,000 steps across 5 controllable strata + probe).
Runs WSL2 Ubuntu `gcc -std=c99 -O2 -Wall -Wextra -Werror -fstack-usage` and
`-fsanitize=address,undefined`, capturing `.text/.data/.bss`, stack, op count, and 100k timing.
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
V3_ROOT = SCRIPT_DIR.parent
SRC_ROOT = V3_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from adcs.control.reference import NadirReferenceGenerator  # noqa: E402
from adcs.deploy import CCRController, DeployMeasurements  # noqa: E402
from adcs.faults import UNIT_DIM, FaultInjector, decode_unit_vector  # noqa: E402
from adcs.sensors import SensorSuite  # noqa: E402
from adcs.simulation.fast import FastSimulatorBackend  # noqa: E402
from adcs.utils import SeedManager, load_spacecraft_config  # noqa: E402
from adcs.utils.quaternion import quat_from_axis_angle, quat_multiply  # noqa: E402
from adcs.utils.seeding import EpisodeSeedBundle  # noqa: E402

EMBEDDED_DIR = V3_ROOT / "embedded"
OUT_DIR = V3_ROOT / "experiments" / "E043_pil_readiness" / "c4_embedded"
NPZ_PATH = V3_ROOT / "src" / "adcs" / "deploy" / "artifacts" / "a10_seed90001_actor.npz"


def generate_weights_header() -> Path:
    """Write `ccr_weights_seed90001.h` containing static const float32 weights for C99."""
    with np.load(NPZ_PATH) as d:
        w1 = np.asarray(d["w1"], dtype=np.float32)
        b1 = np.asarray(d["b1"], dtype=np.float32)
        w2 = np.asarray(d["w2"], dtype=np.float32)
        b2 = np.asarray(d["b2"], dtype=np.float32)
        wm = np.asarray(d["w_mean"], dtype=np.float32)
        bm = np.asarray(d["b_mean"], dtype=np.float32)

    def _fmt_1d(name: str, arr: np.ndarray) -> str:
        vals = ", ".join(f"{float(v):.9g}f" for v in arr)
        return f"static const float {name}[{len(arr)}] = {{{vals}}};"

    def _fmt_2d(name: str, arr: np.ndarray) -> str:
        rows = ["    {" + ", ".join(f"{float(v):.9g}f" for v in row) + "}" for row in arr]
        return (
            f"static const float {name}[{arr.shape[0]}][{arr.shape[1]}] = {{\n"
            + ",\n".join(rows)
            + "\n};"
        )

    lines = [
        "/* Auto-generated float32 actor weights for A10_ccr_v3 (seed_90001). Do not edit. */",
        "#ifndef CCR_WEIGHTS_SEED90001_H",
        "#define CCR_WEIGHTS_SEED90001_H",
        "",
        f"#define CCR_OBS_DIM    {int(w1.shape[1])}",
        f"#define CCR_H1_DIM     {int(w1.shape[0])}",
        f"#define CCR_H2_DIM     {int(w2.shape[0])}",
        f"#define CCR_ACTION_DIM {int(wm.shape[0])}",
        "",
        _fmt_2d("ccr_w_w1", w1),
        _fmt_1d("ccr_w_b1", b1),
        _fmt_2d("ccr_w_w2", w2),
        _fmt_1d("ccr_w_b2", b2),
        _fmt_2d("ccr_w_wm", wm),
        _fmt_1d("ccr_w_bm", bm),
        "",
        "#endif /* CCR_WEIGHTS_SEED90001_H */",
    ]
    out_h = EMBEDDED_DIR / "ccr_weights_seed90001.h"
    out_h.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_h


def _pack_meas(m: DeployMeasurements, dt_f: float) -> bytes:
    assert m.ref_q_ir is not None and m.ref_omega_r is not None
    mask = 0
    if m.gyro_valid:
        mask |= 1 << 0
    if m.st_valid:
        mask |= 1 << 1
    if m.mag_valid:
        mask |= 1 << 2
    for i, rv in enumerate(m.rw_speed_valid):
        if rv:
            mask |= 1 << (3 + i)
    mask |= 1 << 6
    return struct.pack(
        "<dfII3f4ff3f3f4f3f",
        float(m.time_s),
        float(dt_f),
        mask,
        0,
        *(float(x) for x in m.gyro_rad_s),
        *(float(x) for x in m.st_q_ib),
        float(m.st_age_s),
        *(float(x) for x in m.mag_body_t),
        *(float(x) for x in m.rw_speed_rad_s),
        *(float(x) for x in m.ref_q_ir),
        *(float(x) for x in m.ref_omega_r),
    )


def _pack_cmd(cmd: Any) -> bytes:
    flags = 2 if cmd.mode_code == 3 else 0
    return struct.pack(
        "<19f4B",
        *(float(x) for x in cmd.rw_torque_cmd_nm),
        *(float(x) for x in cmd.mtq_dipole_cmd_am2),
        *(float(x) for x in cmd.tau_request_nm),
        *(float(x) for x in cmd.tau_allocated_nm),
        *(float(x) for x in cmd.tau_rl_gated_nm),
        float(cmd.rho),
        float(cmd.alpha),
        float(cmd.gamma_obs),
        float(cmd.cap_confidence),
        int(cmd.mode_code),
        1 if cmd.authority_infeasible else 0,
        1 if cmd.rl_enabled else 0,
        flags,
    )


def generate_golden_vectors() -> Path:
    """Generate 50 binary golden episodes (40,000 steps) from Python float32 CCRController."""
    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    sim = FastSimulatorBackend(sc_cfg)
    refgen = NadirReferenceGenerator()
    sen = SensorSuite(None, n_rw=sc_cfg.reaction_wheels.count)

    strata = (
        "nominal",
        "bias_stiction",
        "partial_eff",
        "combined",
        "mismatch",
        "hard_infeas_probe",
    )
    bin_path = EMBEDDED_DIR / "golden_vectors.bin"
    with bin_path.open("wb") as f:
        n_eps = 50
        f.write(struct.pack("<I", n_eps))
        for idx in range(n_eps):
            seed = 8760 + idx
            strat = strata[idx % len(strata)]
            zero_res = idx >= 45
            u = SeedManager(seed).spawn_rng("e43_c4_golden").uniform(0.0, 1.0, size=UNIT_DIM)
            fs = decode_unit_vector(
                u, region="val", stratum=strat, sample_seed=seed, duration_s=160.0
            )
            spec = fs.to_scenario_spec()
            inj = FaultInjector(sc_cfg, spec.events)

            seeds = EpisodeSeedBundle.from_episode_seed(seed)
            init_rng = SeedManager(seeds.initial_state_seed).spawn_rng("init")
            nu0 = float(init_rng.uniform(0.0, 360.0))
            st0 = sim.reset(true_anomaly_deg_init=nu0)
            ref0 = refgen.compute(st0.time_s, st0.position_eci_m, st0.velocity_eci_m_s)
            axis = init_rng.normal(size=3)
            axis = axis / max(float(np.linalg.norm(axis)), 1e-9)
            q_init = quat_multiply(
                ref0.q_ir, quat_from_axis_angle(axis, np.deg2rad(spec.initial_attitude_err_deg))
            )
            w_dir = init_rng.normal(size=3)
            w_dir = w_dir / max(float(np.linalg.norm(w_dir)), 1e-9)
            w_init = ref0.omega_ref_inertial_in_ref_rad_s + w_dir * spec.initial_rate_err_rad_s
            h_init = np.asarray(spec.initial_wheel_momentum_nms, dtype=np.float64)

            tr = sim.reset(
                q_ib_init=q_init,
                omega_body_init=w_init,
                wheel_momentum_init=h_init,
                true_anomaly_deg_init=nu0,
            )
            refgen.reset()
            sen.reset(seed=seeds.sensor_noise_seed, q_ib_init=q_init)
            c_ep = CCRController(NPZ_PATH, precision="float32", zero_residual=zero_res)
            c_ep.reset(q_ib_init=q_init, omega_init=w_init, time_s=0.0)

            dt = sc_cfg.simulation.control_period_s
            n_steps = int(round(spec.duration_s / dt))
            f.write(
                struct.pack(
                    "<iId4f3fI",
                    seed,
                    n_steps,
                    0.0,
                    *(float(x) for x in q_init),
                    *(float(x) for x in w_init),
                    1 if zero_res else 0,
                )
            )
            for _ in range(n_steps):
                af, sf = inj.evaluate(tr.time_s)
                sim.set_fault_state(af)
                meas = sen.measure(tr, dt_s=dt, faults=sf)
                rf = refgen.compute(tr.time_s, tr.position_eci_m, tr.velocity_eci_m_s)
                dm = DeployMeasurements(
                    time_s=meas.time_s,
                    gyro_rad_s=meas.gyro_rad_s,
                    gyro_valid=meas.gyro_valid,
                    st_q_ib=meas.star_tracker_q_ib,
                    st_valid=meas.star_tracker_valid,
                    st_age_s=meas.star_tracker_age_s,
                    mag_body_t=meas.mag_body_t,
                    mag_valid=meas.mag_valid,
                    rw_speed_rad_s=meas.rw_speed_rad_s,
                    rw_speed_valid=meas.rw_speed_valid,
                    ref_q_ir=rf.q_ir,
                    ref_omega_r=rf.omega_ref_inertial_in_ref_rad_s,
                )
                cmd = c_ep.step(dm, dt)
                f.write(_pack_meas(dm, dt))
                f.write(_pack_cmd(cmd))
                tr = sim.step(cmd.rw_torque_cmd_nm, cmd.mtq_dipole_cmd_am2, dt).truth
    return bin_path


def run_wsl_c99() -> dict[str, Any]:
    """Build and run normal (-O2 -Werror -fstack-usage), ASan/UBSan, size, and metrics in WSL2."""
    wsl_dir = "/mnt/e/Education/Master/Final_Project/codes/v3/embedded"
    proc_norm = subprocess.run(
        ["wsl", "-d", "Ubuntu", "bash", "-lc", f"cd {wsl_dir} && make clean all test"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc_norm.returncode != 0:
        raise RuntimeError(
            f"WSL normal C99 build/test failed:\n{proc_norm.stdout}\n{proc_norm.stderr}"
        )

    norm_json = json.loads(proc_norm.stdout.strip().splitlines()[-1])

    proc_san = subprocess.run(
        ["wsl", "-d", "Ubuntu", "bash", "-lc", f"cd {wsl_dir} && make test_san"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc_san.returncode != 0:
        raise RuntimeError(f"WSL ASan/UBSan C99 test failed:\n{proc_san.stdout}\n{proc_san.stderr}")
    san_json = json.loads(proc_san.stdout.strip().splitlines()[-1])

    proc_met = subprocess.run(
        ["wsl", "-d", "Ubuntu", "bash", "-lc", f"cd {wsl_dir} && make metrics"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc_met.returncode != 0:
        raise RuntimeError(f"WSL metrics command failed:\n{proc_met.stdout}\n{proc_met.stderr}")

    text_tot = data_tot = bss_tot = 0
    per_obj = {}
    for line in proc_met.stdout.splitlines():
        m = re.match(r"^\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+[0-9a-f]+\s+(\S+)", line)
        if m and m.group(5) in ("ccr_math.o", "ccr_controller.o"):
            per_obj[m.group(5)] = {
                "text": int(m.group(1)),
                "data": int(m.group(2)),
                "bss": int(m.group(3)),
                "dec": int(m.group(4)),
            }
            text_tot += int(m.group(1))
            data_tot += int(m.group(2))
            bss_tot += int(m.group(3))

    max_stack_bytes = 0
    stack_funcs: dict[str, int] = {}
    for line in proc_met.stdout.splitlines():
        if "\t" in line and ".c:" in line:
            parts = line.split("\t")
            if len(parts) >= 2:
                fn = parts[0].split(":")[-1]
                sz = int(parts[1].strip())
                stack_funcs[fn] = sz
                if sz > max_stack_bytes:
                    max_stack_bytes = sz

    return {
        "normal_build_test": norm_json,
        "sanitizer_build_test": san_json,
        "controller_objects_size": per_obj,
        "total_controller_text_bytes": text_tot,
        "total_controller_data_bytes": data_tot,
        "total_controller_bss_bytes": bss_tot,
        "max_function_stack_bytes": max_stack_bytes,
        "stack_per_function_bytes": stack_funcs,
        "arm_none_eabi_available": False,
        "arm_none_eabi_note": (
            "arm-none-eabi-gcc not installed on host; size/stack from host x86_64 gcc 13.3.0 -O2."
        ),
        "metrics_raw": proc_met.stdout,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute E-43 Part C4 embedded C99 checks")
    parser.add_argument("--reuse-golden", action="store_true")
    args = parser.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    generate_weights_header()
    if not (args.reuse_golden and (EMBEDDED_DIR / "golden_vectors.bin").exists()):
        generate_golden_vectors()
    res = run_wsl_c99()
    (OUT_DIR / "c4_embedded_summary.json").write_text(
        json.dumps(res, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    nb = res["normal_build_test"]
    sb = res["sanitizer_build_test"]
    md = [
        "# E-43 Part C4 — Portable C99 Reference & Host Timing",
        "",
        (
            "- **Compiler:** WSL2 Ubuntu `gcc 13.3.0` "
            "(`-std=c99 -O2 -Wall -Wextra -Werror -fstack-usage` and "
            "`-O1 -g -fsanitize=address,undefined`)"
        ),
        (
            f"- **Golden vector replay (`seeds 8760..8809`, `{nb['n_episodes']}` eps / "
            f"`{nb['total_steps']:,}` steps):** `max |d_rw| = {nb['max_d_rw_nm']:.3e} N*m`, "
            f"`max |d_mtq| = {nb['max_d_mtq_am2']:.3e} A*m^2` (`<0.6%` of `2.0 A*m^2` full scale "
            f"under `1/||B|| ~ 2.8e4`), `max |d_rl| = {nb['max_d_rl_nm']:.3e} N*m`, "
            f"`mode mismatches = {nb['mode_mismatches']}` (**PASS** normal & ASan/UBSan; "
            "open-loop harness syncs plant-executed command, closed-loop UDP parity in Part C6)"
        ),
        (
            "- **Static size (`ccr_math.o + ccr_controller.o`):** "
            f"`.text = {res['total_controller_text_bytes']} B`, "
            f"`.data = {res['total_controller_data_bytes']} B`, "
            f"`.bss = {res['total_controller_bss_bytes']} B`, "
            f"peak function stack frame = `{res['max_function_stack_bytes']} B`"
        ),
        (
            f"- **Op count / step:** `{nb['flops_add_sub']} add/sub`, "
            f"`{nb['flops_mul_div']} mul/div`, `{nb['flops_transcendental']} transcendental` "
            f"(~`{nb['flops_add_sub'] + nb['flops_mul_div'] + nb['flops_transcendental']}` ops)"
        ),
        (
            f"- **Host-measured timing ({nb['host_bench_steps']:,} steps, NOT target WCET):** "
            f"median `{nb['host_median_us']:.2f} us`, p99 `{nb['host_p99_us']:.2f} us`, "
            f"max `{nb['host_max_us']:.2f} us`"
        ),
        f"- **Sanitizer build check:** `{sb['total_steps']:,}` steps, `0` ASan/UBSan errors.",
        f"- **Cross-compiler note:** {res['arm_none_eabi_note']}",
    ]
    (OUT_DIR / "c4_embedded_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "golden_steps": nb["total_steps"],
                "max_d_rw_nm": nb["max_d_rw_nm"],
                "max_d_mtq_am2": nb["max_d_mtq_am2"],
                "mode_mismatches": nb["mode_mismatches"],
                "text_bytes": res["total_controller_text_bytes"],
                "bss_bytes": res["total_controller_bss_bytes"],
                "max_stack_bytes": res["max_function_stack_bytes"],
                "host_median_us": nb["host_median_us"],
                "host_p99_us": nb["host_p99_us"],
                "host_max_us": nb["host_max_us"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
