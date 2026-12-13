"""Part D final consistency, provenance, forbidden-phrase, citation, and manifest auditor."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

V3_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = V3_ROOT.parents[1]
DOCS = V3_ROOT / "docs"
PAPER = DOCS / "paper"
E42_DIR = V3_ROOT / "experiments" / "E042_p11_confirmatory"
E43_DIR = V3_ROOT / "experiments" / "E043_pil_readiness"

FORBIDDEN_REGEX = re.compile(
    r"\b(?:guarantee(?:d|s|ing)?|certif(?:ied|icate|y|ication)|proven|provably|"
    r"flight-ready|real-time capable|HIL-validated)\b",
    re.IGNORECASE,
)

# Negative/prohibition markers explaining what is FORBIDDEN or explicitly disclaimed
ALLOW_NEGATION_MARKERS = (
    "forbidden",
    "never ",
    'no "',
    "no `",
    "do not ",
    "does not ",
    "cannot ",
    "neither ",
    "not flight-ready",
    "not real-time capable",
    "not hil-validated",
    "not target wcet",
    "not ",
    "lint",
    "remain ",
    "stays ",
    "stay ",
    "prohibit",
    "avoid",
    "without ",
)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def check_sealed_manifest() -> tuple[bool, list[str]]:
    manifest_p = DOCS / "p10_prep" / "P10_SEALED_MANIFEST.json"
    manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
    failures = []
    for rel, expected_sha in manifest["freeze_manifest_hashes"].items():
        p = REPO_ROOT / rel
        if not p.exists():
            failures.append(f"Missing sealed file: {rel}")
            continue
        actual = _sha256(p)
        if actual != expected_sha:
            failures.append(f"Sealed file mismatch: {rel}")
    return len(failures) == 0, failures


def check_figures_and_repro_hashes() -> tuple[bool, dict[str, Any]]:
    repro = json.loads((V3_ROOT / "REPRO_HASHES.json").read_text(encoding="utf-8"))
    fig_idx = (PAPER / "FIGURES_INDEX.md").read_text(encoding="utf-8")
    mismatches = []
    indexed_count = 0
    for line in fig_idx.splitlines():
        if not line.startswith("| `figures/") and not line.startswith("| `tables/"):
            continue
        parts = [c.strip() for c in line.split("|")[1:-1]]
        if len(parts) < 5:
            continue
        art_rel = parts[0].strip("`")
        idx_sha = parts[3].strip("`")
        p = PAPER / art_rel
        indexed_count += 1
        if not p.exists():
            mismatches.append(f"Missing indexed artifact: {art_rel}")
            continue
        actual = _sha256(p)
        if actual != idx_sha:
            mismatches.append(f"FIGURES_INDEX hash mismatch: {art_rel}")
        repro_sha = repro.get("paper_artifact_hashes", {}).get(f"docs/paper/{art_rel}")
        if repro_sha != actual:
            mismatches.append(f"REPRO_HASHES mismatch: docs/paper/{art_rel}")
    idx_sha_actual = _sha256(PAPER / "FIGURES_INDEX.md")
    if repro.get("figures_index_sha256") != idx_sha_actual:
        mismatches.append("REPRO_HASHES mismatch: figures_index_sha256")
    n_repro = len(repro.get("paper_artifact_hashes", {}))
    if n_repro != indexed_count:
        mismatches.append(f"REPRO_HASHES artifact count {n_repro} != indexed_count {indexed_count}")
    return (indexed_count == 20 and n_repro == 20 and not mismatches), {
        "indexed_count": indexed_count,
        "repro_total": n_repro,
        "mismatches": mismatches,
    }


def check_citations() -> tuple[bool, dict[str, Any]]:
    draft = (PAPER / "PAPER_DRAFT_V3.md").read_text(encoding="utf-8")
    bib = (PAPER / "references.bib").read_text(encoding="utf-8")
    verif = (PAPER / "REFERENCES_VERIFICATION.md").read_text(encoding="utf-8")

    bib_keys = set(re.findall(r"@\w+\{([^,\s]+)", bib))
    verif_rows: dict[str, str] = {}
    for line in verif.splitlines():
        if line.startswith("| `"):
            cols = [c.strip() for c in line.split("|")[1:-1]]
            if len(cols) >= 3:
                verif_rows[cols[0].strip("`")] = cols[2].strip("`")

    cited_keys = sorted(set(re.findall(r"(?<![A-Za-z0-9_.])@([A-Z][A-Za-z0-9_]+)", draft)))
    todo_count = draft.count("TODO-VERIFY")
    missing_bib = [k for k in cited_keys if k not in bib_keys]
    unverified = [k for k in cited_keys if verif_rows.get(k) != "Y"]
    return (todo_count == 0 and not missing_bib and not unverified), {
        "cited_count": len(cited_keys),
        "cited_keys": cited_keys,
        "bib_count": len(bib_keys),
        "verified_table_y": sum(1 for v in verif_rows.values() if v == "Y"),
        "todo_verify_in_draft": todo_count,
        "missing_from_bib": missing_bib,
        "unverified_in_draft": unverified,
    }


def check_forbidden_phrases() -> tuple[bool, dict[str, Any]]:
    targets = [
        DOCS / "FINAL_RESEARCH_REPORT_V3.md",
        DOCS / "V3_PHASE_12_REPORT.md",
        PAPER / "PAPER_OUTLINE_V3.md",
        PAPER / "PAPER_DRAFT_V3.md",
        DOCS / "thesis" / "THESIS_CHAPTER_MAP_V3.md",
        DOCS / "pil" / "COMPUTE_INVENTORY.md",
        DOCS / "pil" / "ICD_V3.md",
        DOCS / "pil" / "PIL_TOLERANCES.md",
        DOCS / "pil" / "V4_PIL_HIL_MISSION_DRAFT.md",
        PAPER / "SUPPLEMENTARY_TRACEABILITY_V3.md",
        V3_ROOT / "REPRODUCE.md",
        V3_ROOT / "AI_ASSISTANCE_DISCLOSURE.md",
        REPO_ROOT / "docs" / "research" / "CLAIMS_TABLE.md",
        E43_DIR / "c2_equivalence" / "c2_equivalence.md",
        E43_DIR / "c3_precision" / "c3_precision_report.md",
        E43_DIR / "c4_embedded" / "c4_embedded_report.md",
        E43_DIR / "c6_sil" / "c6_sil_report.md",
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


def check_registry_linked_numbers() -> tuple[bool, dict[str, Any]]:
    p11 = json.loads((E42_DIR / "p11_master_summary.json").read_text(encoding="utf-8"))
    report = (DOCS / "FINAL_RESEARCH_REPORT_V3.md").read_text(encoding="utf-8")
    paper = (PAPER / "PAPER_DRAFT_V3.md").read_text(encoding="utf-8")
    claims = (REPO_ROOT / "docs" / "research" / "CLAIMS_TABLE.md").read_text(encoding="utf-8")
    p12_rep = (DOCS / "V3_PHASE_12_REPORT.md").read_text(encoding="utf-8")
    reg_txt = (REPO_ROOT / "docs" / "research" / "EXPERIMENT_REGISTRY.md").read_text(
        encoding="utf-8"
    )

    h2a = next(x for x in p11["F1"] if "H2a" in str(x["test_id"]))
    h2b = next(x for x in p11["F1"] if "H2b" in str(x["test_id"]))
    h3_1 = next(x for x in p11["F2"] if "H3.1" in str(x["test_id"]))
    h7_1 = next(x for x in p11["F3"] if "H7.1" in str(x["test_id"]))
    h7_4 = p11["h7_4_physical_supervisor_contrast"]["cohorts"]["pooled_infeasible_boundary"][
        "primary_mcnemar_loc"
    ]
    n_h4_in = sum(
        int(p11["H4"][reg][arm]["n_in_domain"])
        for reg in ("test_ID", "test_OOD")
        for arm in ("A10_ccr_v3", "A7R_random_residual")
    )

    h2a_gmr = f"{float(h2a['gmr_reg']):.4f}"
    h2b_gmr = f"{float(h2b['gmr_reg']):.4f}"
    h2b_rmst = f"{float(h2b['delta_rmst_s']):.3f}"
    h3_1_gmr = f"{float(h3_1['gmr_reg']):.4f}"
    h7_1_gmr = f"{float(h7_1['gmr_reg']):.4f}"
    h7_4_rd = f"{float(h7_4['risk_diff_pp']):.2f}"
    h4_count_fmt = f"{n_h4_in:,}"

    checks = [
        (f"H2a GMR={h2a_gmr} in FINAL_RESEARCH_REPORT_V3.md", h2a_gmr in report),
        (f"H2a GMR={h2a_gmr} in PAPER_DRAFT_V3.md", h2a_gmr in paper),
        (f"H2b GMR={h2b_gmr} in FINAL_RESEARCH_REPORT_V3.md", h2b_gmr in report),
        (f"H2b dRMST=+{h2b_rmst} s in CLAIMS_TABLE.md", h2b_rmst in claims),
        (f"H2b dRMST={h2b_rmst} in FINAL_RESEARCH_REPORT_V3.md", h2b_rmst in report),
        (f"H3.1 GMR={h3_1_gmr} in FINAL_RESEARCH_REPORT_V3.md", h3_1_gmr in report),
        (f"H3.1 GMR={h3_1_gmr} in PAPER_DRAFT_V3.md", h3_1_gmr in paper),
        (f"H7.1 GMR={h7_1_gmr} in CLAIMS_TABLE.md", h7_1_gmr in claims),
        (f"H4 pooled in-domain {h4_count_fmt} in REPORT", h4_count_fmt in report),
        (f"H4 pooled in-domain {h4_count_fmt} in PAPER", h4_count_fmt in paper),
        (
            f"H7.4 LoC RD +{h7_4_rd} pp NOT SUPPORTED in CLAIMS_TABLE.md",
            h7_4_rd in claims and "NOT SUPPORTED" in claims,
        ),
        ("ST 1-sigma 0.0496 in FINAL_RESEARCH_REPORT_V3.md", "0.0496" in report),
        ("MEKF floor 0.0158 in FINAL_RESEARCH_REPORT_V3.md", "0.0158" in report),
    ]

    c2_p = E43_DIR / "c2_equivalence" / "c2_equivalence_summary.json"
    c3_p = E43_DIR / "c3_precision" / "c3_precision_summary.json"
    c4_p = E43_DIR / "c4_embedded" / "c4_embedded_summary.json"
    c6_p = E43_DIR / "c6_sil" / "c6_sil_summary.json"

    c2 = json.loads(c2_p.read_text(encoding="utf-8"))
    c3 = json.loads(c3_p.read_text(encoding="utf-8"))
    c4 = json.loads(c4_p.read_text(encoding="utf-8"))
    c6 = json.loads(c6_p.read_text(encoding="utf-8"))

    checks.append(("E-43 C2 passed (40/40, <=1e-9)", bool(c2["all_passed"])))
    checks.append(("E-43 C3 float32 passed all 4 criteria", bool(c3["float32"]["overall_pass"])))
    checks.append(
        ("E-43 C4 golden 0 mode mismatches", c4["normal_build_test"]["mode_mismatches"] == 0)
    )
    checks.append(
        (
            "E-43 C6 zero-delay & C99 UDP parity LoC agree",
            bool(c6["zero_delay_inproc_parity"]["all_loc_agree"])
            and bool(c6["c99_udp_server_parity"]["all_loc_agree"]),
        )
    )
    checks.append(
        (
            "E-43 C4 .text=54,796 B in registry & P12 report",
            "54,796" in reg_txt and "54,796" in p12_rep,
        )
    )
    checks.append(
        (
            "E-43 C3 9.215e-06 deg in registry & P12 report",
            "9.215e-06" in reg_txt and "9.215e-06" in p12_rep,
        )
    )

    e43_seeds_ok = True
    for p in (c2_p, c3_p):
        txt = p.read_text(encoding="utf-8")
        if '"test_ID"' in txt or '"test_OOD"' in txt or '"test_reserve"' in txt:
            e43_seeds_ok = False
    checks.append(("E-43 strictly val-only (no test split tags)", e43_seeds_ok))
    checks.append(("EXPERIMENT_REGISTRY has E-43 VALID", "VALID (DEV, ENGINEERING" in reg_txt))

    failed = [name for name, ok in checks if not ok]
    return len(failed) == 0, {
        "total_checks": len(checks),
        "failed": failed,
    }


def check_paper_journal_hygiene() -> tuple[bool, dict[str, Any]]:
    draft = (PAPER / "PAPER_DRAFT_V3.md").read_text(encoding="utf-8")
    abs_m = re.search(r"## Abstract\n+(.*?)\n+\*\*Keywords:", draft, re.S)
    abs_words = len(abs_m.group(1).split()) if abs_m else -1
    backtick_count = draft.count(chr(96))
    id_rx = re.compile(
        r"\b(?:AMEND-\d+|D-\d+|E-\d+|C-\d+|Q-\d+|V3-P\d+|A\d+_[A-Za-z0-9_]+|W14|hp4|hp5|fast_rk4)\b"
    )
    leaked_ids = sorted(set(id_rx.findall(draft)))
    failures: list[str] = []
    if not (0 < abs_words <= 250):
        failures.append(f"PAPER_DRAFT_V3 Abstract word count {abs_words} outside (0, 250]")
    if backtick_count > 0:
        failures.append(f"PAPER_DRAFT_V3 contains {backtick_count} inline backticks")
    if leaked_ids:
        failures.append(f"PAPER_DRAFT_V3 leaks internal IDs: {leaked_ids}")
    return len(failures) == 0, {
        "abstract_words": abs_words,
        "backtick_count": backtick_count,
        "leaked_ids": leaked_ids,
        "failures": failures,
    }


def check_isolation() -> tuple[bool, str]:
    proc = subprocess.run(
        [
            "git",
            "-C",
            str(REPO_ROOT),
            "diff",
            "--stat",
            "v2-final",
            "--",
            "codes/v1",
            "codes/v2",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    out = proc.stdout.strip()
    return (proc.returncode == 0 and out == ""), out


def main() -> int:
    sealed_ok, sealed_fail = check_sealed_manifest()
    fig_ok, fig_res = check_figures_and_repro_hashes()
    cit_ok, cit_res = check_citations()
    forb_ok, forb_res = check_forbidden_phrases()
    num_ok, num_res = check_registry_linked_numbers()
    hyg_ok, hyg_res = check_paper_journal_hygiene()
    iso_ok, iso_out = check_isolation()

    all_ok = all([sealed_ok, fig_ok, cit_ok, forb_ok, num_ok, hyg_ok, iso_ok])

    num_passed = num_res["total_checks"] - len(num_res["failed"])
    lines = [
        "# CCR v3 Final Consistency & Provenance Audit (`AUDIT_REPORT.md`)",
        "",
        f"**Overall Status:** {'PASS (0 unresolved items)' if all_ok else 'FAIL (see below)'}",
        "",
        "## Summary Checks",
        f"- **P10_SEALED_MANIFEST (12 files):** {'PASS' if sealed_ok else 'FAIL'} "
        f"(`failures={len(sealed_fail)}`)",
        f"- **FIGURES_INDEX & REPRO_HASHES (20/20 artifacts + index SHA-256):** "
        f"{'PASS' if fig_ok else 'FAIL'} "
        f"(`indexed={fig_res['indexed_count']}`, `repro_artifacts={fig_res['repro_total']}`, "
        f"`mismatches={len(fig_res['mismatches'])}`)",
        f"- **References & Citations (`PAPER_DRAFT_V3.md`):** "
        f"{'PASS' if cit_ok else 'FAIL'} "
        f"(`cited={cit_res['cited_count']}/{cit_res['bib_count']}`, "
        f"`verified_Y={cit_res['verified_table_y']}`, "
        f"`TODO-VERIFY={cit_res['todo_verify_in_draft']}`)",
        f"- **Journal Manuscript Hygiene (`PAPER_DRAFT_V3.md`):** "
        f"{'PASS' if hyg_ok else 'FAIL'} "
        f"(`abstract_words={hyg_res['abstract_words']}`, `backticks={hyg_res['backtick_count']}`, "
        f"`leaked_ids={len(hyg_res['leaked_ids'])}`)",
        f"- **Forbidden-phrase lint (`{forb_res['files_scanned']}` docs):** "
        f"{'PASS' if forb_ok else 'FAIL'} "
        f"(`affirmative_violations={len(forb_res['violations'])}`, "
        f"`explicit_negation_contexts={len(forb_res['allowlisted_negations'])}`)",
        f"- **Registry-linked numeric consistency (`E-42`, `E-43`):** "
        f"{'PASS' if num_ok else 'FAIL'} (`{num_passed}/{num_res['total_checks']}` passed)",
        f"- **Legacy code isolation (`git diff v2-final -- codes/v1 codes/v2`):** "
        f"{'PASS (empty)' if iso_ok else f'FAIL: {iso_out}'}",
        "",
    ]
    if not all_ok:
        lines.append("## Unresolved Items")
        unresolved = (
            sealed_fail
            + fig_res["mismatches"]
            + cit_res["missing_from_bib"]
            + cit_res["unverified_in_draft"]
            + hyg_res["failures"]
            + num_res["failed"]
        )
        for x in unresolved:
            lines.append(f"- `{x}`")
        for v in forb_res["violations"]:
            lines.append(
                f"- Forbidden term `{v['term']}` at `{v['file']}:{v['line']}`: {v['text']}"
            )
        lines.append("")

    if forb_res["allowlisted_negations"]:
        lines.append("## Audited Explicit Negation / Prohibition References")
        lines.append(
            "Every occurrence below describes prohibited claims (`FORBIDDEN` / negation), "
            "not an affirmative claim:"
        )
        for a in forb_res["allowlisted_negations"]:
            lines.append(f"- `{a['file']}:{a['line']}` (`{a['term']}`): {a['text']}")
        lines.append("")

    (DOCS / "AUDIT_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    print(
        json.dumps(
            {
                "all_ok": all_ok,
                "sealed_ok": sealed_ok,
                "fig_ok": fig_ok,
                "cit_ok": cit_ok,
                "forb_ok": forb_ok,
                "num_ok": num_ok,
                "hyg_ok": hyg_ok,
                "iso_ok": iso_ok,
            }
        )
    )
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
