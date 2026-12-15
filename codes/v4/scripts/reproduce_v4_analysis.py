"""Zero-hardware V4 reproducibility: verify E-44..E-50 archives, regenerate figures, check SHA-256s."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

V4_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = V4_ROOT.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from codes.v4.scripts.generate_v4_figures import generate_all

SEALED_MANIFEST = V4_ROOT / "P4_SEALED_MANIFEST.json"
REPRO_HASHES = V4_ROOT / "REPRO_HASHES_V4.json"
EXP_DIR = V4_ROOT / "experiments"

ARCHIVED_SUMMARIES = (
    "experiments/E044_peh_sil_regression/e44_summary.json",
    "experiments/E045_t1_bringup_golden/e45_summary.json",
    "experiments/E046_t2_bringup_golden/e46_summary.json",
    "experiments/E047_timing_memory_freeze/e47_summary.json",
    "experiments/E048_pil2_mode_l/e48_summary.json",
    "experiments/E049_pil3_mode_rt_faults/e49_summary.json",
    "experiments/E050_pil_realism/e50_summary.json",
)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_sealed_manifest() -> dict[str, str]:
    manifest = json.loads(SEALED_MANIFEST.read_text(encoding="utf-8"))
    out: dict[str, str] = {}
    bad: list[str] = []
    for rel, meta in manifest["sealed_files"].items():
        p = REPO_ROOT / rel
        if not p.exists():
            bad.append(f"missing:{rel}")
            continue
        got = _sha256(p)
        exp = str(meta["sha256"])
        if got != exp:
            bad.append(f"mismatch:{rel}")
        out[rel] = got
    if bad:
        raise RuntimeError(f"P4_SEALED_MANIFEST check failed: {bad}")
    return out


def verify_experiment_archives() -> dict[str, str]:
    hashes: dict[str, str] = {}
    for rel in ARCHIVED_SUMMARIES:
        p = V4_ROOT / rel
        if not p.exists():
            raise FileNotFoundError(f"Missing archived summary: {p}")
        data = json.loads(p.read_text(encoding="utf-8"))
        if rel.endswith(("e49_summary.json", "e50_summary.json")) and not bool(
            data.get("overall_pass")
        ):
            raise RuntimeError(f"Archived overall_pass is false in {rel}")
        hashes[rel] = _sha256(p)
    return hashes


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Reproduce V4 figures and check SHA-256 digests.")
    ap.add_argument(
        "--update-hashes",
        action="store_true",
        help="Write newly generated digests to REPRO_HASHES_V4.json instead of verifying.",
    )
    args = ap.parse_args(argv)

    sealed = verify_sealed_manifest()
    archives = verify_experiment_archives()
    fig_hashes = generate_all()

    payload: dict[str, Any] = {
        "schema_version": 1,
        "sealed_manifest_count": len(sealed),
        "archived_summary_hashes": archives,
        "generated_figure_hashes": fig_hashes,
    }

    if args.update_hashes:
        REPRO_HASHES.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"WROTE {REPRO_HASHES.relative_to(REPO_ROOT).as_posix()} ({len(fig_hashes)} artifacts)")
        return 0

    if not REPRO_HASHES.exists():
        print(f"ERROR: Missing {REPRO_HASHES}", file=sys.stderr)
        return 1
    committed = json.loads(REPRO_HASHES.read_text(encoding="utf-8"))
    mismatches: list[str] = []
    for k, exp in committed.get("archived_summary_hashes", {}).items():
        if archives.get(k) != exp:
            mismatches.append(f"archive:{k}")
    for k, exp in committed.get("generated_figure_hashes", {}).items():
        if fig_hashes.get(k) != exp:
            mismatches.append(f"figure:{k}")
    if mismatches:
        print(f"REPRO_V4_FAIL mismatches={mismatches}", file=sys.stderr)
        return 1

    print(
        f"REPRO_V4_OK: sealed={len(sealed)}/33 | archives={len(archives)}/7 | "
        f"figures_and_index={len(fig_hashes)}/{len(fig_hashes)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
