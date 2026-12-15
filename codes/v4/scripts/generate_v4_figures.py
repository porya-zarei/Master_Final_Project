"""Generate deterministic publication figures and FIGURES_INDEX_V4.md from archived V4 data."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

V4_ROOT = Path(__file__).resolve().parents[1]
EXP_DIR = V4_ROOT / "experiments"
FIG_DIR = V4_ROOT / "docs" / "figures"
INDEX_PATH = V4_ROOT / "docs" / "FIGURES_INDEX_V4.md"

matplotlib.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 9.5,
        "axes.titlesize": 10.5,
        "axes.labelsize": 9.5,
        "legend.fontsize": 8.0,
        "xtick.labelsize": 8.5,
        "ytick.labelsize": 8.5,
        "axes.grid": True,
        "grid.alpha": 0.28,
        "figure.dpi": 180,
    }
)


def sha256_file(path: Path) -> str:
    """Return lowercase hex SHA-256 of a file."""
    h = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as fp:
        return list(csv.DictReader(fp))


def _save_fig(fig: plt.Figure, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=180, bbox_inches="tight", metadata={"CreationDate": None})
    plt.close(fig)


def _fig1_timing_breakdown() -> tuple[Path, list[Path], str]:
    p_t1 = EXP_DIR / "E047_timing_memory_freeze" / "e47_t1_block_timing_dwt.csv"
    p_t2_32 = EXP_DIR / "E047_timing_memory_freeze" / "e47_t2_f32_block_timing.csv"
    p_t2_64 = EXP_DIR / "E047_timing_memory_freeze" / "e47_t2_f64_block_timing.csv"

    r_t1 = _read_csv(p_t1)
    r_32 = _read_csv(p_t2_32)
    r_64 = _read_csv(p_t2_64)

    blocks = [
        "MEKF",
        "RLS",
        "LVLH_ESO",
        "LQR_Latch",
        "Symptoms",
        "Supervisor_M3",
        "Actor_Gate",
        "Allocator",
    ]
    labels = ["MEKF", "RLS", "LVLH\nESO", "LQR\nLatch", "Symp.", "Sup.\nM3", "Actor\n+Gate", "Alloc."]

    def _lookup(rows: list[dict[str, str]], subset: str, block: str, col: str) -> float:
        for r in rows:
            if r["subset"] == subset and r["block"] == block:
                return float(r[col])
        raise KeyError((subset, block, col))

    t1_a10_p50 = [_lookup(r_t1, "A10_ccr_v3", b, "median_us") for b in blocks]
    t1_a7z_p50 = [_lookup(r_t1, "A7Z_zero_residual", b, "median_us") for b in blocks]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.8, 4.3))
    x = np.arange(len(blocks))
    w = 0.37
    ax1.bar(x - w / 2, t1_a10_p50, w, color="#1f77b4", label="A10_ccr_v3 (RL Active)")
    ax1.bar(x + w / 2, t1_a7z_p50, w, color="#ff7f0e", label="A7Z_zero_residual (Backbone)")
    ax1.set_xticks(x, labels)
    ax1.set_ylabel("DWT->CYCCNT Median Time (us)")
    ax1.set_title("T1 NUCLEO-H563ZI (250 MHz) Per-Block Step Breakdown")
    ax1.legend(loc="upper left")
    ax1.annotate(
        "Actor+Gate: 237.5 us vs 7.9 us\n(+230.2 us RL total overhead)",
        xy=(6 - w / 2, t1_a10_p50[6]),
        xytext=(3.2, 200.0),
        arrowprops={"arrowstyle": "->", "color": "#333333", "lw": 1.0},
        fontsize=8.2,
    )

    configs = [
        ("T1 f32\nA10", r_t1, "A10_ccr_v3"),
        ("T1 f32\nA7Z", r_t1, "A7Z_zero_residual"),
        ("T2-RT f32\nA10", r_32, "A10_ccr_v3"),
        ("T2-RT f32\nA7Z", r_32, "A7Z_zero_residual"),
        ("T2-RT f64\nA10", r_64, "A10_ccr_v3"),
        ("T2-RT f64\nA7Z", r_64, "A7Z_zero_residual"),
    ]
    cx = np.arange(len(configs))
    meds = [_lookup(rows, sub, "Total", "median_us") for _, rows, sub in configs]
    p99s = [_lookup(rows, sub, "Total", "p99_us") for _, rows, sub in configs]
    maxs = [_lookup(rows, sub, "Total", "max_us") for _, rows, sub in configs]
    wb = 0.25
    ax2.bar(cx - wb, meds, wb, color="#2ca02c", label="Median")
    ax2.bar(cx, p99s, wb, color="#1f77b4", label="p99")
    ax2.bar(cx + wb, maxs, wb, color="#d62728", label="Observed Max")
    ax2.axhline(40_000.0, color="#d62728", linestyle="--", lw=1.3, label="P-H2 Limit (20% = 40 ms)")
    ax2.axhline(200_000.0, color="#111111", linestyle=":", lw=1.3, label="5 Hz Control Step (200 ms)")
    ax2.set_yscale("log")
    ax2.set_ylim(10.0, 4.0e5)
    ax2.set_xticks(cx, [c[0] for c in configs])
    ax2.set_ylabel("Total Step Compute Time (us, log scale)")
    ax2.set_title("Dual-Target Step Compute Margin vs. P-H2 40 ms Budget")
    ax2.legend(loc="upper right", ncol=2)

    out = FIG_DIR / "fig_v4_01_timing_breakdown.png"
    _save_fig(fig, out)
    return out, [p_t1, p_t2_32, p_t2_64], "E-47"


def _fig2_cyclictest_jitter() -> tuple[Path, list[Path], str]:
    p_hist = EXP_DIR / "E047_timing_memory_freeze" / "cyclictest_rt_loaded_1M.txt"
    p_e46 = EXP_DIR / "E046_t2_bringup_golden" / "e46_summary.json"
    p_e47 = EXP_DIR / "E047_timing_memory_freeze" / "e47_summary.json"

    lats: list[int] = []
    cnts: list[int] = []
    for line in p_hist.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        parts = s.split()
        if len(parts) == 2:
            lat, cnt = int(parts[0]), int(parts[1])
            if cnt > 0:
                lats.append(lat)
                cnts.append(cnt)

    e46 = json.loads(p_e46.read_text(encoding="utf-8"))
    e47 = json.loads(p_e47.read_text(encoding="utf-8"))
    lt = e47["t2_loaded_cyclictest_1m"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.1))
    ax1.bar(lats, cnts, width=0.85, color="#1f77b4", edgecolor="none")
    ax1.set_yscale("log")
    ax1.set_xlim(0, max(lats) + 3)
    ax1.set_xlabel("Wakeup Latency Bucket (us)")
    ax1.set_ylabel("Period Count (log scale, N = 1,000,000)")
    ax1.set_title("T2-RT PREEMPT_RT CPU 3 Loaded cyclictest Histogram (stress-ng CPU 0-2)")
    ax1.axvline(lt["p99_us"], color="#ff7f0e", linestyle="--", lw=1.2, label=f"p99 = {lt['p99_us']} us")
    ax1.axvline(lt["max_us"], color="#d62728", linestyle="--", lw=1.2, label=f"Max = {lt['max_us']} us")
    ax1.legend(loc="upper right")

    lat_arr = np.array(lats, dtype=np.float64)
    cnt_arr = np.array(cnts, dtype=np.float64)
    total = float(np.sum(cnt_arr))
    surv = np.maximum(1.0 - (np.cumsum(cnt_arr) - cnt_arr) / total, 1e-7)
    ax2.step(lat_arr, surv, where="post", color="#1f77b4", lw=1.8, label="Loaded PREEMPT_RT 1M (max 83 us)")
    ax2.axvline(
        float(e46["cyclictest_rt"]["max_us"]),
        color="#2ca02c",
        linestyle="-.",
        lw=1.3,
        label=f"Idle PREEMPT_RT Max ({e46['cyclictest_rt']['max_us']} us)",
    )
    ax2.axvline(
        float(e46["cyclictest_stock"]["max_us"]),
        color="#9467bd",
        linestyle=":",
        lw=1.5,
        label=f"Idle Stock Max ({e46['cyclictest_stock']['max_us']} us)",
    )
    ax2.set_yscale("log")
    ax2.set_xlim(0, 95)
    ax2.set_ylim(5e-7, 1.5)
    ax2.set_xlabel("Latency Threshold L (us)")
    ax2.set_ylabel("Exceedance Probability P(latency >= L)")
    ax2.set_title("Wakeup Tail Distribution (0 Overflows > 500 us, 0 Misses > 40 ms)")
    ax2.legend(loc="upper right")

    out = FIG_DIR / "fig_v4_02_cyclictest_jitter.png"
    _save_fig(fig, out)
    return out, [p_hist, p_e46, p_e47], "E-46, E-47"


def _fig3_pil2_parity_attribution() -> tuple[Path, list[Path], str]:
    p_par = EXP_DIR / "E048_pil2_mode_l" / "e48_parity_table.csv"
    p_att = EXP_DIR / "E048_pil2_mode_l" / "e48_a10_vs_a7z_attribution.csv"
    r_par = _read_csv(p_par)
    r_att = _read_csv(p_att)

    want_par = [
        ("FastRK4", "t1_f32_vs_host_c99_f32", "All_50x2", "T1 f32 vs\nHost C99"),
        ("FastRK4", "t2_rt_f32_vs_host_c99_f32", "All_50x2", "T2 f32 vs\nHost C99"),
        ("FastRK4", "t1_f32_vs_t2_rt_f32", "All_50x2", "T1 f32 vs\nT2 f32 (Fast)"),
        ("Basilisk_2.12.2", "t1_f32_vs_t2_rt_f32", "Basilisk_10x2", "T1 f32 vs\nT2 f32 (Bsk)"),
        ("FastRK4", "t2_rt_f64_vs_python_f64", "All_50x2", "T2 f64 vs\nPy f64 (Fast)"),
        ("Basilisk_2.12.2", "t2_rt_f64_vs_python_f64", "Basilisk_10x2", "T2 f64 vs\nPy f64 (Bsk)"),
    ]
    meds, p95s, maxs, p_labels = [], [], [], []
    for bk, ct, sub, lbl in want_par:
        row = next(r for r in r_par if r["backend"] == bk and r["contrast"] == ct and r["subset"] == sub)
        meds.append(max(float(row["median_abs_drms_deg"]), 1e-9))
        p95s.append(max(float(row["p95_abs_drms_deg"]), 1e-9))
        maxs.append(max(float(row["max_abs_drms_deg"]), 1e-9))
        p_labels.append(lbl)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.4))
    px = np.arange(len(p_labels))
    w = 0.26
    ax1.bar(px - w, meds, w, color="#2ca02c", label="Median |dRMS| (floor 1e-9)")
    ax1.bar(px, p95s, w, color="#1f77b4", label="p95 |dRMS|")
    ax1.bar(px + w, maxs, w, color="#ff7f0e", label="Max |dRMS|")
    ax1.axhline(0.002, color="#d62728", linestyle="--", lw=1.2, label="P-H1 Median Tol (0.002 deg)")
    ax1.axhline(0.01, color="#8c1515", linestyle=":", lw=1.3, label="P-H1 Max Tol (0.01 deg)")
    ax1.set_yscale("log")
    ax1.set_ylim(5e-10, 0.05)
    ax1.set_xticks(px, p_labels)
    ax1.set_ylabel("|Delta RMS| (deg, log scale)")
    ax1.set_title("E-48 Mode L Closed-Loop Parity (0 LoC Flips Across 590 Episodes)")
    ax1.legend(loc="lower right", ncol=2, fontsize=7.5)

    want_att = [
        ("FastRK4_Controllable", "python_f64", "FastRK4 Ctrl (n=45) Python f64"),
        ("FastRK4_Controllable", "host_c99_f32", "FastRK4 Ctrl (n=45) Host C99 f32"),
        ("FastRK4_Controllable", "t1_f32", "FastRK4 Ctrl (n=45) T1 MCU f32"),
        ("FastRK4_Controllable", "t2_rt_f32", "FastRK4 Ctrl (n=45) T2-RT f32"),
        ("FastRK4_Controllable", "t2_rt_f64", "FastRK4 Ctrl (n=45) T2-RT f64"),
        ("FastRK4_ID_like", "t1_f32", "FastRK4 ID-like (n=25) T1 f32"),
        ("FastRK4_OOD_like", "t1_f32", "FastRK4 OOD-like (n=20) T1 f32"),
        ("Basilisk_Controllable", "t1_f32", "Basilisk 2.12.2 Ctrl (n=10) T1 f32"),
        ("Basilisk_Controllable", "t2_rt_f32", "Basilisk 2.12.2 Ctrl (n=10) T2-RT f32"),
    ]
    gmrs, lo_err, hi_err, ylbls = [], [], [], []
    for sub, plat, lbl in reversed(want_att):
        row = next(r for r in r_att if r["subset"] == sub and r["platform"] == plat)
        g = float(row["gmr_reg"])
        gmrs.append(g)
        lo_err.append(g - float(row["gmr_ci95_lo"]))
        hi_err.append(float(row["gmr_ci95_hi"]) - g)
        ylbls.append(lbl)

    yy = np.arange(len(ylbls))
    ax2.errorbar(gmrs, yy, xerr=[lo_err, hi_err], fmt="o", color="#1f77b4", ecolor="#1f77b4", capsize=3.5)
    ax2.axvline(1.0, color="#333333", linestyle="--", lw=1.2, label="A7Z Parity Line (1.0)")
    ax2.set_yticks(yy, ylbls)
    ax2.set_xlim(0.84, 1.04)
    ax2.set_xlabel("Paired GMR_reg (A10_ccr_v3 / A7Z_zero_residual, 95% Boot CI)")
    ax2.set_title("Cross-Platform A10 vs A7Z Pointing Attribution Invariance")
    ax2.legend(loc="lower right")

    out = FIG_DIR / "fig_v4_03_pil2_parity_attribution.png"
    _save_fig(fig, out)
    return out, [p_par, p_att], "E-48"


def _fig4_mode_rt_and_h8_delay() -> tuple[Path, list[Path], str]:
    p_rt = EXP_DIR / "E049_pil3_mode_rt_faults" / "e49_mode_rt_vs_l.csv"
    p_h8 = EXP_DIR / "E049_pil3_mode_rt_faults" / "e49_h8_delay_sweep.csv"
    p_sum = EXP_DIR / "E049_pil3_mode_rt_faults" / "e49_summary.json"
    r_rt = _read_csv(p_rt)
    r_h8 = _read_csv(p_h8)
    s49 = json.loads(p_sum.read_text(encoding="utf-8"))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.6, 4.2))
    for tgt, col, mk, lbl in [
        ("t1_f32", "#1f77b4", "o", f"T1 NUCLEO-H563ZI (GMR={s49['p_h4_mode_rt_vs_l']['t1_f32']['gmr_rt_over_l']:.6f})"),
        ("t2_rt_f32", "#d62728", "x", f"T2-RT Loaded (GMR={s49['p_h4_mode_rt_vs_l']['t2_rt_f32']['gmr_rt_over_l']:.6f})"),
    ]:
        sub = [r for r in r_rt if r["target"] == tgt]
        xl = [float(r["mode_l_rms_deg"]) for r in sub]
        yr = [float(r["mode_rt_rms_deg"]) for r in sub]
        ax1.scatter(xl, yr, c=col, marker=mk, s=46 if mk == "x" else 34, label=lbl, alpha=0.88)
    ax1.plot([0.02, 0.18], [0.02, 0.18], "k--", lw=1.1, label="Exact Identity (Mode RT = Mode L)")
    ax1.set_xlabel("Lockstep Mode L RMS Error (deg)")
    ax1.set_ylabel("5 Hz Wall-Clock Mode RT RMS Error (deg)")
    ax1.set_title("E-49 P-H4 Mode RT vs Mode L Trajectory Equivalence (0 RT LoC)")
    ax1.legend(loc="upper left", fontsize=7.8)

    delays = [0.0, 50.0, 100.0, 200.0, 400.0]
    styles = [
        ("t1_f32", "A10_ccr_v3", "#1f77b4", "-", "o", "T1 A10_ccr_v3"),
        ("t1_f32", "A7Z_zero_residual", "#ff7f0e", "-", "s", "T1 A7Z_zero_residual"),
        ("t2_rt_f32", "A10_ccr_v3", "#2ca02c", "--", "^", "T2-RT A10_ccr_v3"),
        ("t2_rt_f32", "A7Z_zero_residual", "#d62728", "--", "d", "T2-RT A7Z_zero_residual"),
    ]
    for tgt, arm, col, ls, mk, lbl in styles:
        vals = []
        for d in delays:
            pts = [
                float(r["rms_deg"])
                for r in r_h8
                if r["target"] == tgt and r["arm"] == arm and abs(float(r["delay_ms"]) - d) < 1e-6
            ]
            vals.append(float(np.median(pts)))
        ax2.plot(delays, vals, color=col, linestyle=ls, marker=mk, lw=1.6, label=lbl)
    ax2.axvline(200.0, color="#555555", linestyle=":", lw=1.2, label="1-Step Margin (200 ms, 0/32 LoC)")
    ax2.set_yscale("log")
    ax2.set_xlabel("Injected Control-Loop Delay (ms)")
    ax2.set_ylabel("Median RMS Attitude Error (deg, log scale)")
    ax2.set_title("H8 Link-Delay Boundary (T1 == T2-RT, 400 ms Knee)")
    ax2.legend(loc="upper left", fontsize=7.6)

    out = FIG_DIR / "fig_v4_04_pil3_mode_rt_and_h8_delay.png"
    _save_fig(fig, out)
    return out, [p_rt, p_h8, p_sum], "E-49"


def _fig5_realism_study() -> tuple[Path, list[Path], str]:
    p_tab = EXP_DIR / "E050_pil_realism" / "e50_summary_table.csv"
    p_att = EXP_DIR / "E050_pil_realism" / "e50_attribution.csv"
    r_tab = _read_csv(p_tab)
    r_att = _read_csv(p_att)

    profiles = ["ideal_baseline", "realism_nominal", "realism_severe"]
    p_lbls = ["Ideal\nBaseline", "Nominal Realism\n(12b, MTQ-Blank, 30ms)", "Severe Realism\n(10b, MTQ-Blank, 60ms)"]
    combos = [
        ("t1_f32", "A10_ccr_v3", "#1f77b4", "T1 A10"),
        ("t1_f32", "A7Z_zero_residual", "#ff7f0e", "T1 A7Z"),
        ("t2_rt_f32", "A10_ccr_v3", "#2ca02c", "T2-RT A10"),
        ("t2_rt_f32", "A7Z_zero_residual", "#d62728", "T2-RT A7Z"),
    ]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.8, 4.3))
    px = np.arange(len(profiles))
    w = 0.19
    for idx, (tgt, arm, col, lbl) in enumerate(combos):
        meds = [
            float(next(r for r in r_tab if r["target"] == tgt and r["profile"] == pr and r["arm"] == arm)["median_rms_deg"])
            for pr in profiles
        ]
        p95s = [
            float(next(r for r in r_tab if r["target"] == tgt and r["profile"] == pr and r["arm"] == arm)["p95_rms_deg"])
            for pr in profiles
        ]
        pos = px + (idx - 1.5) * w
        ax1.bar(pos, meds, w, color=col, alpha=0.88, label=f"{lbl} Med")
        ax1.scatter(pos, p95s, color=col, edgecolor="#111111", s=24, zorder=4)
    ax1.axhline(2.0, color="#8c1515", linestyle="--", lw=1.1, label="LoC Envelope Threshold (2.0 deg)")
    ax1.set_xticks(px, p_lbls)
    ax1.set_ylabel("Attitude Error RMS (deg; markers = p95)")
    ax1.set_title("E-50 Sensor/Actuator Realism Impact (0/180 LoC Across All Cells)")
    ax1.legend(loc="upper left", fontsize=7.5, ncol=2)

    for tgt, col, offset, lbl in [("t1_f32", "#1f77b4", -0.10, "T1 f32"), ("t2_rt_f32", "#d62728", 0.10, "T2-RT f32")]:
        gmrs, lo_e, hi_e = [], [], []
        for pr in profiles:
            row = next(r for r in r_att if r["target"] == tgt and r["profile"] == pr)
            g = float(row["gmr_a10_over_a7z"])
            gmrs.append(g)
            lo_e.append(g - float(row["gmr_ci95_lo"]))
            hi_e.append(float(row["gmr_ci95_hi"]) - g)
        ax2.errorbar(px + offset, gmrs, yerr=[lo_e, hi_e], fmt="o-", color=col, capsize=4, lw=1.4, label=lbl)
    ax2.axhline(1.0, color="#333333", linestyle="--", lw=1.1, label="Backbone Equivalence (1.0)")
    ax2.set_xticks(px, p_lbls)
    ax2.set_ylim(0.83, 1.07)
    ax2.set_ylabel("Paired GMR(A10_ccr_v3 / A7Z_zero_residual)")
    ax2.set_title("Attribution Sensitivity Above vs Below Quantization Floor")
    ax2.legend(loc="lower right")

    out = FIG_DIR / "fig_v4_05_pil_realism_study.png"
    _save_fig(fig, out)
    return out, [p_tab, p_att], "E-50"


def generate_all() -> dict[str, str]:
    """Generate all 5 V4 figures, write FIGURES_INDEX_V4.md, and return output hashes."""
    builders = [
        _fig1_timing_breakdown,
        _fig2_cyclictest_jitter,
        _fig3_pil2_parity_attribution,
        _fig4_mode_rt_and_h8_delay,
        _fig5_realism_study,
    ]
    hashes: dict[str, str] = {}
    lines = [
        "# V4 Figures Provenance Index (`FIGURES_INDEX_V4.md`)",
        "",
        "Generated deterministically by [`codes/v4/scripts/generate_v4_figures.py`](../scripts/generate_v4_figures.py) with zero hardware runs or re-simulation (`CreationDate` metadata stripped for bit-exact PNG reproducibility).",
        "",
        "| Figure Artifact | Source Script | Archived Input Files (`SHA-256` Prefix) | Output PNG `SHA-256` | Registry Provenance |",
        "|---|---|---|---|---|",
    ]
    for fn in builders:
        out_path, inputs, reg = fn()
        out_sha = sha256_file(out_path)
        rel_out = out_path.relative_to(V4_ROOT).as_posix()
        hashes[rel_out] = out_sha
        in_desc = "<br>".join(
            f"`{p.relative_to(V4_ROOT).as_posix()}` (`{sha256_file(p)[:12]}`)" for p in inputs
        )
        lines.append(
            f"| [`{out_path.name}`](figures/{out_path.name}) | `scripts/generate_v4_figures.py` | {in_desc} | `{out_sha}` | `{reg}` |"
        )
    INDEX_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    hashes[INDEX_PATH.relative_to(V4_ROOT).as_posix()] = sha256_file(INDEX_PATH)
    return hashes


def main() -> int:
    hashes = generate_all()
    print(json.dumps({"figures_generated": len(hashes), "hashes": hashes}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
