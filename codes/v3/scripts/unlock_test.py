"""Researcher-run CLI to generate docs/research/TEST_UNLOCK.json after V3-P10 protocol freeze."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from adcs.faults.space import TestLockError

V3_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = V3_ROOT.parents[1]

DEFAULT_SEALED_REL_PATHS = (
    "codes/v3/RESEARCH_PROTOCOL_V3.md",
    "codes/v3/scripts/analyze_v3_confirmatory.py",
    "codes/v3/src/adcs/faults/space.py",
    "codes/v3/src/adcs/evaluation/feasibility.py",
    "codes/v3/src/adcs/evaluation/metrics.py",
    "codes/v3/spacecraft_config.yaml",
)


def _git_out(repo_root: Path, args: list[str]) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise TestLockError(f"git {args!r} failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Researcher utility to create docs/research/TEST_UNLOCK.json after P10 freeze."
    )
    parser.add_argument("--freeze-tag", type=str, default="v3-protocol-freeze")
    parser.add_argument("--candidate-set-id", type=str, required=True)
    parser.add_argument("--candidates-json", type=Path, required=True)
    parser.add_argument("--regions", type=str, default="test_ID,test_OOD,stress")
    parser.add_argument("--reserve-amendment-id", type=str, default="")
    parser.add_argument(
        "--out",
        type=Path,
        default=REPO_ROOT / "docs" / "research" / "TEST_UNLOCK.json",
    )
    args = parser.parse_args()

    tag_commit = _git_out(
        REPO_ROOT, ["rev-parse", "--verify", f"refs/tags/{args.freeze_tag}^{{commit}}"]
    )
    head_commit = _git_out(REPO_ROOT, ["rev-parse", "HEAD"])
    dirty = _git_out(REPO_ROOT, ["status", "--porcelain"])
    if dirty:
        raise TestLockError(f"Clean working tree required before creating unlock: {dirty}")

    candidates: dict[str, Any] = json.loads(args.candidates_json.read_text(encoding="utf-8"))
    if not isinstance(candidates, dict) or not candidates:
        raise TestLockError("candidates-json must be a non-empty JSON mapping.")

    regions = [r.strip() for r in args.regions.split(",") if r.strip()]
    if "test_reserve" in regions and not args.reserve_amendment_id.strip():
        raise TestLockError("Unlocking 'test_reserve' requires --reserve-amendment-id.")

    manifest_hashes: dict[str, str] = {}
    for rel in DEFAULT_SEALED_REL_PATHS:
        fpath = REPO_ROOT / rel
        if not fpath.exists():
            raise TestLockError(f"Required sealed freeze file missing: {fpath}")
        manifest_hashes[rel] = hashlib.sha256(fpath.read_bytes()).hexdigest()

    payload = {
        "schema_version": "1.0.0",
        "created_utc": datetime.now(UTC).isoformat(),
        "freeze_tag": args.freeze_tag,
        "freeze_tag_commit": tag_commit,
        "git_commit": head_commit,
        "candidate_set_id": args.candidate_set_id,
        "allowed_regions": regions,
        "reserve_amendment_id": args.reserve_amendment_id.strip(),
        "candidates": candidates,
        "freeze_manifest_hashes": manifest_hashes,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote unlock manifest to {args.out} for regions={regions}")


if __name__ == "__main__":
    main()
