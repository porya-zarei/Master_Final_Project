"""One-command zero-resimulation confirmatory & figure reproducibility harness (`V3-P12`).

Verifies:
1. All 12 sealed SHA-256 digests in `P10_SEALED_MANIFEST.json` and empty `codes/v2` diff vs
   `v2-final`.
2. Re-execution of frozen `scripts/analyze_v3_confirmatory.py` on archived `E-42` CSVs against
   `analysis_official/`.
3. Regeneration of all paper figures, tables, and `FIGURES_INDEX.md` via
   `scripts/generate_paper_artifacts.py`.
4. Exact SHA-256 hash comparison against committed `REPRO_HASHES.json` (exits non-zero on
   mismatch).

Optional opt-in flag `--resimulate-dev` executes a 5-episode `dev/val` smoke run (`val` seeds
8490..8494) confirming pipeline health without touching test regions or E-43 seeds (8500..8999).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
V3_ROOT = SCRIPT_DIR.parent
REPO_ROOT = V3_ROOT.parent.parent
SRC_ROOT = V3_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from generate_paper_artifacts import generate_all  # noqa: E402

MANIFEST_PATH = V3_ROOT / "docs" / "p10_prep" / "P10_SEALED_MANIFEST.json"
E42_DIR = V3_ROOT / "experiments" / "E042_p11_confirmatory"
E40_DIR = V3_ROOT / "experiments" / "E040_p8_kulhavy_retrain_and_fresh_val"
OFFICIAL_DIR = E42_DIR / "analysis_official"
HASH_FILE = V3_ROOT / "REPRO_HASHES.json"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_sealed_manifest(*, skip_git_check: bool = False) -> dict[str, Any]:
    """Verify all 12 sealed SHA-256 digests and `codes/v2` immutability vs `v2-final`."""
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    hashes: dict[str, str] = manifest["freeze_manifest_hashes"]
    mismatches: list[dict[str, str]] = []
    for rel_path, expected in sorted(hashes.items()):
        fpath = REPO_ROOT / rel_path
        if not fpath.exists():
            mismatches.append({"path": rel_path, "expected": expected, "actual": "MISSING"})
            continue
        actual = _sha256_file(fpath)
        if actual != expected:
            mismatches.append({"path": rel_path, "expected": expected, "actual": actual})
    if mismatches:
        raise RuntimeError(f"Sealed manifest verification failed: {mismatches}")

    v2_clean: bool | None = None
    if not skip_git_check:
        proc = subprocess.run(
            ["git", "diff", "--quiet", "v2-final", "--", "codes/v1", "codes/v2"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        v2_clean = proc.returncode == 0
        if not v2_clean:
            raise RuntimeError("codes/v1 or codes/v2 differs from immutable tag v2-final")
    return {"sealed_verified": f"{len(hashes)}/{len(hashes)}", "v1_v2_clean": v2_clean}


def rerun_frozen_confirmatory(tmp_root: Path) -> dict[str, str]:
    """Re-run frozen `analyze_v3_confirmatory.py` on archived `E-42` CSVs and verify parity."""
    analyzer = SCRIPT_DIR / "analyze_v3_confirmatory.py"
    work_dir = tmp_root / "confirmatory"
    work_dir.mkdir(parents=True, exist_ok=True)
    pooled_csv = work_dir / "_pooled_probe.csv"
    df_p = pd.concat(
        [
            pd.read_csv(E42_DIR / "partA_test_ID_probe.csv", low_memory=False),
            pd.read_csv(E42_DIR / "partA_test_OOD_probe.csv", low_memory=False),
        ],
        ignore_index=True,
    )
    df_p.to_csv(pooled_csv, index=False)

    cohorts = (
        ("test_ID_ctrl", E42_DIR / "partA_test_ID_ctrl.csv"),
        ("test_OOD_ctrl", E42_DIR / "partA_test_OOD_ctrl.csv"),
        ("stress_ctrl", E42_DIR / "partA_stress_ctrl.csv"),
        ("pooled_ID_OOD_probe_h7_4", pooled_csv),
    )
    summary: dict[str, str] = {}
    for cohort, csv_path in cohorts:
        out_dir = work_dir / cohort
        out_dir.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            [
                sys.executable,
                str(analyzer),
                "--raw-csv",
                str(csv_path),
                "--out-dir",
                str(out_dir),
            ],
            cwd=V3_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Frozen analyzer failed for {cohort}:\n{proc.stderr}")
        rep = json.loads((out_dir / "analysis_hygiene_summary.json").read_text(encoding="utf-8"))
        off = json.loads(
            (OFFICIAL_DIR / cohort / "analysis_hygiene_summary.json").read_text(encoding="utf-8")
        )
        for k in (
            "input_rows",
            "deduplicated_rows",
            "n_unique_arms",
            "n_unique_fault_samples",
            "total_unique_ccr_loc",
            "n_pairwise_comparisons",
        ):
            if rep[k] != off[k]:
                raise RuntimeError(f"{cohort} mismatch on {k}: {rep[k]} != {off[k]}")
        summary[cohort] = _sha256_file(out_dir / "analysis_hygiene_summary.json")
    return summary


def run_dev_resimulate_smoke() -> list[dict[str, Any]]:
    """Opt-in 5-episode `val` dev smoke run confirming pipeline health (`val` seeds 8490..8494)."""
    from adcs.control import V3_DEFAULT_EPS_G_NM, build_v3_arm
    from adcs.control.residual_rl import TorchMLPResidualPolicy
    from adcs.evaluation import EpisodeRunner, PhysicalFeasibilityOracle
    from adcs.faults import UNIT_DIM, decode_unit_vector
    from adcs.utils import SeedManager, load_spacecraft_config

    sc_cfg = load_spacecraft_config(V3_ROOT / "spacecraft_config.yaml")
    runner = EpisodeRunner(sc_cfg)
    oracle = PhysicalFeasibilityOracle(sc_cfg)
    pol = TorchMLPResidualPolicy.load(E40_DIR / "checkpoints" / "A10a_clean_obs" / "seed_90001")
    ctrl_a10, _ = build_v3_arm("A10_ccr_v3", sc_cfg, pol, eps_g_nm=V3_DEFAULT_EPS_G_NM)
    ctrl_a7z, _ = build_v3_arm("A7Z_zero_residual", sc_cfg, None, eps_g_nm=V3_DEFAULT_EPS_G_NM)

    rows = []
    strata = ("nominal", "bias_stiction", "partial_eff", "combined", "mismatch")
    for idx, strat in enumerate(strata):
        seed = 8490 + idx
        rng = SeedManager(seed).spawn_rng("dev_resim_smoke")
        u = rng.uniform(0.0, 1.0, size=UNIT_DIM)
        fs = decode_unit_vector(u, region="val", stratum=strat, sample_seed=seed, duration_s=160.0)
        spec = fs.to_scenario_spec()
        rep = oracle.evaluate(spec, seed=seed, run_trajectory_opt=False)
        log10 = runner.run_episode(
            ctrl_a10, spec, seed=seed, v3_window_mode=True, oracle_report=rep
        )
        log7z = runner.run_episode(
            ctrl_a7z, spec, seed=seed, v3_window_mode=True, oracle_report=rep
        )
        rows.append(
            {
                "seed": seed,
                "stratum": strat,
                "a10_rms_deg": round(float(log10.metrics.rms_attitude_err_deg), 5),
                "a7z_rms_deg": round(float(log7z.metrics.rms_attitude_err_deg), 5),
                "a10_loc": bool(log10.metrics.loss_of_control),
            }
        )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Reproduce CCR v3 confirmatory tables & figures.")
    parser.add_argument(
        "--skip-git-check", action="store_true", help="Skip git diff v2-final check."
    )
    parser.add_argument(
        "--write-hashes", action="store_true", help="Write REPRO_HASHES.json instead of checking."
    )
    parser.add_argument(
        "--resimulate-dev",
        action="store_true",
        help="Opt-in 5-episode dev/val smoke simulation (seeds 8490..8494).",
    )
    args = parser.parse_args()

    sealed = verify_sealed_manifest(skip_git_check=args.skip_git_check)
    with tempfile.TemporaryDirectory() as td:
        conf_hashes = rerun_frozen_confirmatory(Path(td))
    art_hashes = generate_all()
    idx_sha = _sha256_file(V3_ROOT / "docs" / "paper" / "FIGURES_INDEX.md")

    payload = {
        "schema_version": "1.0.0",
        "sealed": sealed,
        "confirmatory_json_hashes": conf_hashes,
        "paper_artifact_hashes": art_hashes,
        "figures_index_sha256": idx_sha,
    }
    if args.write_hashes:
        HASH_FILE.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(
            f"Wrote {HASH_FILE} with {len(art_hashes)} tracked artifacts + figures_index_sha256."
        )
    else:
        if not HASH_FILE.exists():
            print(f"ERROR: Missing {HASH_FILE}. Run once with --write-hashes.", file=sys.stderr)
            return 2
        expected = json.loads(HASH_FILE.read_text(encoding="utf-8"))
        mismatches = []
        for k, exp_v in expected["paper_artifact_hashes"].items():
            act_v = art_hashes.get(k)
            if act_v != exp_v:
                mismatches.append((k, exp_v, act_v))
        if expected.get("figures_index_sha256") != idx_sha:
            mismatches.append(
                ("docs/paper/FIGURES_INDEX.md", expected.get("figures_index_sha256"), idx_sha)
            )
        for k, exp_v in expected["confirmatory_json_hashes"].items():
            act_v = conf_hashes.get(k)
            if act_v != exp_v:
                mismatches.append((f"confirmatory:{k}", exp_v, act_v))
        if mismatches:
            for item in mismatches:
                print(
                    f"HASH MISMATCH: {item[0]} expected={item[1]} actual={item[2]}", file=sys.stderr
                )
            return 1
        n_paper = len(expected["paper_artifact_hashes"])
        print(
            f"REPRO_OK: sealed={sealed['sealed_verified']} | "
            f"confirmatory={len(conf_hashes)}/4 | paper_artifacts={len(art_hashes)}/{n_paper} "
            "+ figures_index exact SHA-256 match."
        )

    if args.resimulate_dev:
        smoke = run_dev_resimulate_smoke()
        print(f"DEV_RESIM_SMOKE (5 val episodes): {json.dumps(smoke)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
