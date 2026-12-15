"""V4 final consistency, manifest, figure-hash, registry, forbidden-phrase, and isolation auditor."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

V4_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = V4_ROOT.parents[1]
DOCS = V4_ROOT / "docs"
AUDIT_MD = DOCS / "AUDIT_REPORT_V4.md"

FORBIDDEN_REGEX = re.compile(
    r"\b(?:guarantee(?:d|s|ing)?|certif(?:ied|icate|y|ication)|proven|provably|"
    r"flight-ready|space-qualified|real-time capable|HIL-validated|hard real-time)\b",
    re.IGNORECASE,
)

ALLOW_NEGATION_MARKERS = (
    "forbidden",
    "never ",
    'no "',
    "no `",
    "zero ",
    "not ",
    "remain ",
    "stays ",
    "stay ",
    "deferred",
    "neither ",
    "without ",
    "lint",
    "avoid",
    "prohibit",
)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def check_sealed_manifest() -> tuple[bool, list[str]]:
    manifest = json.loads((V4_ROOT / "P4_SEALED_MANIFEST.json").read_text(encoding="utf-8"))
    failures: list[str] = []
    for rel, meta in manifest["sealed_files"].items():
        p = REPO_ROOT / rel
        if not p.exists():
            failures.append(f"Missing sealed file: {rel}")
        elif _sha256(p) != str(meta["sha256"]):
            failures.append(f"Sealed file mismatch: {rel}")
    return len(failures) == 0, failures


def check_figures_and_repro() -> tuple[bool, dict[str, Any]]:
    repro = json.loads((V4_ROOT / "REPRO_HASHES_V4.json").read_text(encoding="utf-8"))
    idx_txt = (DOCS / "FIGURES_INDEX_V4.md").read_text(encoding="utf-8")
    mismatches: list[str] = []
    indexed = 0
    for line in idx_txt.splitlines():
        if not line.startswith("| [`fig_v4_"):
            continue
        cols = [c.strip() for c in line.split("|")[1:-1]]
        if len(cols) < 5:
            continue
        name = cols[0].split("`")[1]
        idx_sha = cols[3].strip("`")
        rel = f"docs/figures/{name}"
        p = V4_ROOT / rel
        indexed += 1
        if not p.exists():
            mismatches.append(f"Missing PNG: {rel}")
            continue
        actual = _sha256(p)
        if actual != idx_sha:
            mismatches.append(f"Index mismatch: {rel}")
        if repro.get("generated_figure_hashes", {}).get(rel) != actual:
            mismatches.append(f"Repro mismatch: {rel}")
    idx_actual = _sha256(DOCS / "FIGURES_INDEX_V4.md")
    if repro.get("generated_figure_hashes", {}).get("docs/FIGURES_INDEX_V4.md") != idx_actual:
        mismatches.append("Repro mismatch: docs/FIGURES_INDEX_V4.md")
    return indexed == 5 and not mismatches, {"indexed_pngs": indexed, "mismatches": mismatches}


def check_forbidden_phrases() -> tuple[bool, dict[str, Any]]:
    targets = [
        V4_ROOT / "AGENT_MISSION.md",
        V4_ROOT / "RESEARCH_PROTOCOL_V4.md",
        V4_ROOT / "PROTOCOL_AMENDMENTS_V4.md",
        V4_ROOT / "REPRODUCE_V4.md",
        DOCS / "V4_FINAL_REPORT.md",
        DOCS / "THESIS_INTEGRATION_V4.md",
        DOCS / "V4_PHASE_6_REPORT.md",
        DOCS / "V4_PHASE_7_REPORT.md",
        DOCS / "V4_PHASE_8_REPORT.md",
        DOCS / "FIGURES_INDEX_V4.md",
        REPO_ROOT / "docs" / "research" / "CLAIMS_TABLE.md",
    ]
    violations: list[dict[str, str]] = []
    allowlisted: list[dict[str, str]] = []
    scanned = 0
    for p in targets:
        if not p.exists():
            continue
        scanned += 1
        rel = p.relative_to(REPO_ROOT).as_posix()
        for idx, line in enumerate(p.read_text(encoding="utf-8").splitlines(), start=1):
            m = FORBIDDEN_REGEX.search(line)
            if not m:
                continue
            rec = {"file": rel, "line": str(idx), "term": m.group(0), "text": line.strip()}
            if any(mark in line.lower() for mark in ALLOW_NEGATION_MARKERS):
                allowlisted.append(rec)
            else:
                violations.append(rec)
    return len(violations) == 0, {
        "files_scanned": scanned,
        "violations": violations,
        "allowlisted_negations": allowlisted,
    }


def check_registry_and_seeds() -> tuple[bool, dict[str, Any]]:
    reg = (REPO_ROOT / "docs" / "research" / "EXPERIMENT_REGISTRY.md").read_text(encoding="utf-8")
    claims = (REPO_ROOT / "docs" / "research" / "CLAIMS_TABLE.md").read_text(encoding="utf-8")
    final_rep = (DOCS / "V4_FINAL_REPORT.md").read_text(encoding="utf-8")
    missing_rows = []
    for eid in ("E-44", "E-45", "E-46", "E-47", "E-48", "E-49", "E-50"):
        rx = re.compile(rf"\|\s*\*\*{eid}\*\*[^\n]+\*\*VALID")
        if not rx.search(reg):
            missing_rows.append(eid)
    seed_leaks: list[str] = []
    for p in (V4_ROOT / "experiments").rglob("*.json"):
        txt = p.read_text(encoding="utf-8")
        if '"test_ID"' in txt or '"test_OOD"' in txt or '"test_reserve"' in txt:
            seed_leaks.append(p.relative_to(V4_ROOT).as_posix())
    required_nums = ["387.54", "94.222", "0.9447", "1.000004", "0.999993", "2,840"]
    missing_nums = [n for n in required_nums if n not in final_rep]
    has_v4_claims = "C-29" in claims and "C-12" in claims and "C-15" in claims
    ok = not missing_rows and not seed_leaks and not missing_nums and has_v4_claims
    return ok, {
        "missing_valid_rows": missing_rows,
        "seed_leaks": seed_leaks,
        "missing_nums": missing_nums,
        "has_v4_claims": has_v4_claims,
    }


def check_isolation() -> tuple[bool, str]:
    proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "diff", "--stat", "v3", "--", "codes/v1", "codes/v2", "codes/v3"],
        capture_output=True,
        text=True,
        check=False,
    )
    out = (proc.stdout or "").strip()
    return proc.returncode == 0 and out == "", out


def main() -> int:
    sealed_ok, sealed_bad = check_sealed_manifest()
    fig_ok, fig_det = check_figures_and_repro()
    forb_ok, forb_det = check_forbidden_phrases()
    reg_ok, reg_det = check_registry_and_seeds()
    iso_ok, iso_out = check_isolation()
    all_ok = all([sealed_ok, fig_ok, forb_ok, reg_ok, iso_ok])

    lines = [
        "# CCR v4 Final Consistency Audit Report (`AUDIT_REPORT_V4.md`)",
        "",
        f"**Overall Verdict:** `{'PASS (0 unresolved)' if all_ok else 'FAIL'}`",
        "",
        "| Check Category | Result | Summary Details |",
        "|---|---|---|",
        f"| `P4_SEALED_MANIFEST.json` (`33` artifacts) | `{'PASS' if sealed_ok else 'FAIL'}` | `bad={sealed_bad}` |",
        f"| Figures & `REPRO_HASHES_V4.json` | `{'PASS' if fig_ok else 'FAIL'}` | `indexed={fig_det['indexed_pngs']}`, `mismatches={fig_det['mismatches']}` |",
        f"| Forbidden-Phrase Lint (`C-12`/`C-15`) | `{'PASS' if forb_ok else 'FAIL'}` | `scanned={forb_det['files_scanned']}`, `violations={len(forb_det['violations'])}` |",
        f"| Registry (`E-44..E-50`), Claims & Seed Split | `{'PASS' if reg_ok else 'FAIL'}` | `missing={reg_det['missing_valid_rows']}`, `leaks={reg_det['seed_leaks']}` |",
        f"| Legacy Freeze (`git diff v3 -- codes/v1..v3`) | `{'PASS' if iso_ok else 'FAIL'}` | `{'empty' if iso_ok else iso_out}` |",
    ]
    AUDIT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "all_ok": all_ok,
                "sealed_ok": sealed_ok,
                "fig_ok": fig_ok,
                "forb_ok": forb_ok,
                "reg_ok": reg_ok,
                "iso_ok": iso_ok,
                "forb_violations": forb_det["violations"],
                "reg_det": reg_det,
            }
        )
    )
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
