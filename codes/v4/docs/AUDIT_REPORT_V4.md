# CCR v4 Final Consistency Audit Report (`AUDIT_REPORT_V4.md`)

**Overall Verdict:** `PASS (0 unresolved)`

| Check Category | Result | Summary Details |
|---|---|---|
| `P4_SEALED_MANIFEST.json` (`33` artifacts) | `PASS` | `bad=[]` |
| Figures & `REPRO_HASHES_V4.json` | `PASS` | `indexed=5`, `mismatches=[]` |
| Forbidden-Phrase Lint (`C-12`/`C-15`) | `PASS` | `scanned=11`, `violations=0` |
| Registry (`E-44..E-50`), Claims & Seed Split | `PASS` | `missing=[]`, `leaks=[]` |
| Legacy Freeze (`git diff v3 -- codes/v1..v3`) | `PASS` | `empty` |
