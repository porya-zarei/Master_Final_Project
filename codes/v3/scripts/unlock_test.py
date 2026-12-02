"""Researcher-run CLI to generate docs/research/TEST_UNLOCK.json after V3-P10 protocol freeze."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from adcs.faults.space import TestLockError

V3_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = V3_ROOT.parents[1]

DEFAULT_SEALED_REL_PATHS = (
    "codes/v3/RESEARCH_PROTOCOL_V3.md",
    "codes/v3/PROTOCOL_AMENDMENTS.md",
    "codes/v3/spacecraft_config.yaml",
    "codes/v3/scripts/analyze_v3_confirmatory.py",
    "codes/v3/scripts/run_falsification.py",
    "codes/v3/scripts/unlock_test.py",
    "codes/v3/src/adcs/faults/space.py",
    "codes/v3/src/adcs/evaluation/feasibility.py",
    "codes/v3/src/adcs/evaluation/metrics.py",
    "codes/v3/src/adcs/evaluation/confirmatory.py",
    "codes/v3/src/adcs/estimation/capability.py",
    "docs/research/P11_PREDICTIONS.md",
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
    parser.add_argument("--sealed-manifest", type=Path, default=None)
    parser.add_argument("--candidate-set-id", type=str, default=None)
    parser.add_argument("--candidates-json", type=Path, default=None)
    parser.add_argument("--unlock-id", type=str, default=None)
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

    if args.sealed_manifest is not None:
        sm = json.loads(args.sealed_manifest.read_text(encoding="utf-8"))
        candidate_set_id = str(args.candidate_set_id or sm.get("candidate_set_id", "")).strip()
        candidates = (
            json.loads(args.candidates_json.read_text(encoding="utf-8"))
            if args.candidates_json is not None
            else dict(sm.get("candidates", {}))
        )
        sealed_hashes = dict(sm.get("freeze_manifest_hashes", {}))
    else:
        if not args.candidate_set_id or args.candidates_json is None:
            raise TestLockError(
                "Provide --sealed-manifest OR both --candidate-set-id and --candidates-json."
            )
        candidate_set_id = str(args.candidate_set_id).strip()
        candidates = json.loads(args.candidates_json.read_text(encoding="utf-8"))
        sealed_hashes = {}

    if not candidate_set_id or not isinstance(candidates, dict) or not candidates:
        raise TestLockError("candidates/candidate_set_id must be non-empty.")

    regions = [r.strip() for r in args.regions.split(",") if r.strip()]
    if "test_reserve" in regions and not args.reserve_amendment_id.strip():
        raise TestLockError("Unlocking 'test_reserve' requires --reserve-amendment-id.")

    manifest_hashes: dict[str, str] = {}
    rels_to_hash = tuple(sealed_hashes.keys()) if sealed_hashes else DEFAULT_SEALED_REL_PATHS
    for rel in rels_to_hash:
        fpath = REPO_ROOT / rel
        if not fpath.exists():
            raise TestLockError(f"Required sealed freeze file missing: {fpath}")
        digest = hashlib.sha256(fpath.read_bytes()).hexdigest()
        if sealed_hashes and digest.lower() != str(sealed_hashes[rel]).lower():
            raise TestLockError(
                f"Sealed manifest hash mismatch on disk for {rel}: "
                f"{digest} != {sealed_hashes[rel]}"
            )
        manifest_hashes[rel] = digest

    ts_now = datetime.now(UTC)
    unlock_id = (
        str(args.unlock_id).strip()
        if args.unlock_id
        else f"unlock_{candidate_set_id}_{tag_commit[:8]}_{ts_now.strftime('%Y%m%dT%H%M%SZ')}"
    )
    payload = {
        "schema_version": "1.1.0",
        "created_utc": ts_now.isoformat(),
        "unlock_id": unlock_id,
        "freeze_tag": args.freeze_tag,
        "freeze_tag_commit": tag_commit,
        "git_commit": head_commit,
        "candidate_set_id": candidate_set_id,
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
