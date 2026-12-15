"""Generate vector PDF and 600-DPI PNG for Figure 11 (PIL Timing Breakdown).

Reads archived E-47 hardware timing CSV/JSON files deterministically with zero hardware re-runs.
Also inspects image pixel dimensions and DPI across all manuscript figures.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

SUBMISSION_DIR = Path(__file__).resolve().parent
REPO_ROOT = SUBMISSION_DIR.parents[4]
E47_DIR = REPO_ROOT / "codes" / "v4" / "experiments" / "E047_timing_memory_freeze"


def load_block_csv(path: Path) -> dict[tuple[str, str], dict[str, float]]:
    """Load block timing CSV keyed by (subset, block)."""
    rows: dict[tuple[str, str], dict[str, float]] = {}
    with path.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            rows[(row["subset"], row["block"])] = {
                "median_us": float(row["median_us"]),
                "p95_us": float(row["p95_us"]),
                "p99_us": float(row["p99_us"]),
                "max_us": float(row["max_us"]),
                "pct_of_200ms_step": float(row["pct_of_200ms_step"]),
            }
    return rows


def main() -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 8.5,
            "axes.titlesize": 9.5,
            "axes.labelsize": 8.5,
            "legend.fontsize": 7.8,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
        }
    )

    t1 = load_block_csv(E47_DIR / "e47_t1_block_timing_dwt.csv")
    t2_f32 = load_block_csv(E47_DIR / "e47_t2_f32_block_timing.csv")
    t2_f64 = load_block_csv(E47_DIR / "e47_t2_f64_block_timing.csv")
    summary = json.loads((E47_DIR / "e47_summary.json").read_text(encoding="utf-8"))

    blocks = [
        ("MEKF", "6-State MEKF"),
        ("RLS", "Kulhavy RLS"),
        ("LVLH_ESO", "LVLH + ESO"),
        ("LQR_Latch", "CARE-LQR / Latch"),
        ("Symptoms", "Fault Symptoms"),
        ("Supervisor_M3", "Supervisor (5-Mode)"),
        ("Actor_Gate", "Actor MLP + Gate"),
        ("Allocator", "Cap. Allocator"),
        ("Total", "Total Step"),
    ]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.4), constrained_layout=True)

    # Panel (a): STM32H563ZI DWT per-block timing (A10_ccr_v3 vs Backbone-Zero)
    y = np.arange(len(blocks))
    h = 0.36
    a10_med = [t1[("A10_ccr_v3", b[0])]["median_us"] for b in blocks]
    a10_max = [t1[("A10_ccr_v3", b[0])]["max_us"] for b in blocks]
    a7z_med = [t1[("A7Z_zero_residual", b[0])]["median_us"] for b in blocks]

    ax1.barh(y - h / 2, a10_med, height=h, color="#1f4e79", label="CCR v3 (A10) median")
    ax1.barh(y + h / 2, a7z_med, height=h, color="#7fa8c9", label="Backbone-Zero (A7Z) median")
    ax1.scatter(a10_max, y - h / 2, color="#c0392b", marker="d", s=22, zorder=4, label="CCR v3 DWT max")

    for idx, (med_v, max_v) in enumerate(zip(a10_med, a10_max)):
        ax1.text(max(med_v, max_v) + 6.0, idx - h / 2, f"{max_v:.1f}", va="center", fontsize=7.3, color="#1f1f1f")

    ax1.set_yticks(y)
    ax1.set_yticklabels([b[1] for b in blocks])
    ax1.invert_yaxis()
    ax1.set_xlabel("STM32H563ZI (250 MHz Cortex-M33) DWT Time (us)")
    ax1.set_xlim(0, 445)
    ax1.set_title("(a) Microcontroller Per-Block Cycle Profile (DWT maxima)")
    ax1.grid(axis="x", linestyle="--", alpha=0.35)
    ax1.legend(loc="lower right", frameon=True)

    # Panel (b): Cross-target loaded compute percentiles vs 20% engineering margin ceiling
    targets = [
        "STM32H563\n(f32, DWT)",
        "RPi 5 RT\n(f32, soft-RT)",
        "RPi 5 RT\n(f64, soft-RT)",
        "RPi 5 RT\ncyclictest (1M)",
    ]
    p50_vals = [
        t1[("pooled", "Total")]["median_us"],
        t2_f32[("pooled", "Total")]["median_us"],
        t2_f64[("pooled", "Total")]["median_us"],
        float(summary["t2_loaded_cyclictest_1m"]["p50_us"]),
    ]
    p99_vals = [
        t1[("pooled", "Total")]["p99_us"],
        t2_f32[("pooled", "Total")]["p99_us"],
        t2_f64[("pooled", "Total")]["p99_us"],
        float(summary["t2_loaded_cyclictest_1m"]["p99_us"]),
    ]
    max_vals = [
        t1[("pooled", "Total")]["max_us"],
        t2_f32[("pooled", "Total")]["max_us"],
        t2_f64[("pooled", "Total")]["max_us"],
        float(summary["t2_loaded_cyclictest_1m"]["max_us"]),
    ]

    x = np.arange(len(targets))
    w = 0.25
    b1 = ax2.bar(x - w, p50_vals, width=w, color="#2e7d32", label="Median (p50)")
    b2 = ax2.bar(x, p99_vals, width=w, color="#f39c12", label="p99")
    b3 = ax2.bar(x + w, max_vals, width=w, color="#c0392b", label="Observed Max")

    for bars in (b1, b2, b3):
        for rect in bars:
            val = rect.get_height()
            ax2.text(
                rect.get_x() + rect.get_width() / 2.0,
                val + 6.0,
                f"{val:.0f}" if val >= 50 else f"{val:.1f}",
                ha="center",
                va="bottom",
                fontsize=7.0,
            )

    ax2.set_xticks(x)
    ax2.set_xticklabels(targets)
    ax2.set_ylabel("Measured Step / Wakeup Latency (us)")
    ax2.set_ylim(0, 445)
    ax2.set_title("(b) Cross-Target Loaded Timing (< 0.20% of 200 ms Step)")
    ax2.grid(axis="y", linestyle="--", alpha=0.35)
    ax2.legend(loc="upper right", frameon=True)
    ax2.text(
        0.98,
        0.74,
        "200 ms step = 200,000 us\nPre-reg. 20% cap = 40,000 us\nMCU max = 0.194% | SBC max = 0.047%",
        transform=ax2.transAxes,
        ha="right",
        va="top",
        fontsize=7.4,
        bbox={"boxstyle": "round,pad=0.35", "facecolor": "#f7f9fb", "edgecolor": "#b0bec5"},
    )

    out_pdf = SUBMISSION_DIR / "fig11_pil_timing_breakdown.pdf"
    out_png = SUBMISSION_DIR / "fig11_pil_timing_breakdown.png"
    fig.savefig(out_pdf, format="pdf")
    fig.savefig(out_png, format="png", dpi=600)
    plt.close(fig)

    print("IMAGE_AUDIT_START")
    for img_path in sorted(SUBMISSION_DIR.glob("fig*.png")):
        with Image.open(img_path) as im:
            dpi = im.info.get("dpi", (None, None))
            size_kb = img_path.stat().st_size / 1024.0
            print(f"{img_path.name}: width={im.width}, height={im.height}, dpi={dpi}, kb={size_kb:.1f}")
    print(f"fig11_pil_timing_breakdown.pdf: bytes={out_pdf.stat().st_size}")
    print("IMAGE_AUDIT_END")


if __name__ == "__main__":
    main()
