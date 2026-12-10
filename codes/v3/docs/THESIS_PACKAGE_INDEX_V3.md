# Thesis Package Index (`CCR v3`)

- **Branch & Base Freeze Tag:** `v3` (`v3-protocol-freeze` `926cf7c`, confirmatory archive `E-42` `b9a6557`)
- **Final Confirmatory Verdict (`D-32`):** **`Branch B (with NI caveat)`** across **`99,206` locked episodes** (`test_ID`, `test_OOD`, `stress`; `test_reserve` untouched; `codes/v2/` untouched).

---

## 1. Governance, Protocols & Registries

| Document | Role | Location |
|---|---|---|
| **Pre-Registered Protocol** | Locked `H1–H8`, `F1–F3`, `AMEND-00..10`, test-lock semantics | [`codes/v3/RESEARCH_PROTOCOL_V3.md`](../RESEARCH_PROTOCOL_V3.md) |
| **Amendments Ledger** | Chronological `AMEND-00..AMEND-10` audit trail | [`codes/v3/PROTOCOL_AMENDMENTS.md`](../PROTOCOL_AMENDMENTS.md) |
| **Sealed Manifest** | `12/12` SHA-256 frozen hashes + `80` dual policy digests | [`codes/v3/docs/p10_prep/P10_SEALED_MANIFEST.json`](p10_prep/P10_SEALED_MANIFEST.json) |
| **Pre-Run Predictions** | Calibrated `H1–H8` predictions frozen prior to unlock | [`docs/research/P11_PREDICTIONS.md`](../../../docs/research/P11_PREDICTIONS.md) |
| **Experiment Registry** | Master `E-01..E-43` validation status table | [`docs/research/EXPERIMENT_REGISTRY.md`](../../../docs/research/EXPERIMENT_REGISTRY.md) |
| **Decisions Ledger** | Research decisions `D-01..D-36` (`D-32` Branch B verdict; `D-35`/`D-36` HITL #5) | [`docs/research/DECISIONS.md`](../../../docs/research/DECISIONS.md) |
| **Claims Table** | `C-01..C-28` (`C-24` conditional `SUPPORTED`; `v2` `C-11` refuted; `C-12/15` `FORBIDDEN`) | [`docs/research/CLAIMS_TABLE.md`](../../../docs/research/CLAIMS_TABLE.md) |
| **Verified Bibliography** | `22` publisher/DOI-verified citations (`Kulhavy 1987`, `Basilisk`, etc.) | [`docs/research/REFERENCES_V3.md`](../../../docs/research/REFERENCES_V3.md) |
| **Test Access Audit** | Chronological `ACCESS` / `RESUME` / `COMPLETE` rows (`0` `test_reserve`) | [`docs/research/TEST_ACCESS_LOG.md`](../../../docs/research/TEST_ACCESS_LOG.md) |
| **Open Questions** | Resolved thesis questions + post-v3 `Q-15` (HIL), `Q-16` (dual-rate `M3`) | [`docs/research/OPEN_QUESTIONS.md`](../../../docs/research/OPEN_QUESTIONS.md) |

---

## 2. Reports, Thesis Map, Paper Drafts & Publication Figures

- **Capstone Research Report (Revised Pre-P12):** [`codes/v3/docs/FINAL_RESEARCH_REPORT_V3.md`](FINAL_RESEARCH_REPORT_V3.md)
- **Thesis Chapter Map (`Ch. 1–8` + `App.`):** [`codes/v3/docs/thesis/THESIS_CHAPTER_MAP_V3.md`](thesis/THESIS_CHAPTER_MAP_V3.md)
- **Phase 11 Confirmatory Technical Report:** [`codes/v3/docs/agent_reports/V3_PHASE_11_REPORT.md`](agent_reports/V3_PHASE_11_REPORT.md)
- **Earlier Phase Reports (`V3-P0..P9`):** [`codes/v3/docs/agent_reports/`](agent_reports) (`V3_PHASE_{0..9}_REPORT.md`, `V3_E39_ROOT_CAUSE_REPORT.md`, `V3_E40_RETRAIN_AND_FREEZE_PROPOSAL.md`)
- **Canonical Manuscript Outline & Full Prose Draft (`#1–#22` Verified Elsevier References Only):**
  - Manuscript Outline: [`codes/v3/docs/paper/PAPER_OUTLINE_V3.md`](paper/PAPER_OUTLINE_V3.md)
  - Full Canonical Manuscript Draft: [`codes/v3/docs/paper/PAPER_DRAFT_V3.md`](paper/PAPER_DRAFT_V3.md)
  - Superseded Working Draft Archive: [`codes/v3/docs/paper/archive/README.md`](paper/archive/README.md)
- **Theoretical & System Manuals:**
  - Bounded-Influence Theory (`THEORY_STATUS: LOCAL_PRACTICAL_ISS_CONDITIONAL`): [`codes/v3/docs/THEORY_BOUNDED_INFLUENCE.md`](THEORY_BOUNDED_INFLUENCE.md)
  - Baselines, Fault Geometry & SIL/HIL Readiness: [`BASELINES_V3.md`](BASELINES_V3.md), [`FAULT_REGION_MAP_V3.md`](FAULT_REGION_MAP_V3.md), [`SIL_HIL_READINESS.md`](SIL_HIL_READINESS.md), [`V3_AUDIT.md`](V3_AUDIT.md)
- **All 12 `300 dpi` Publication Figures (`codes/v3/docs/figures_v3/`):**
  - Generator: [`codes/v3/scripts/generate_v3_p12_figures.py`](../scripts/generate_v3_p12_figures.py)
  - `fig01_architecture_and_safety_pipeline.png` through `fig12_case_study_trajectories.png` under [`codes/v3/docs/figures_v3/`](figures_v3)

---

## 3. Experiment Archives (`E-30` – `E-42`) & External Backups

| ID | Archive Folder | Scope / Status |
|---|---|---|
| `E-30` – `E-35` | `codes/v3/experiments/E030..E035` | P1 diagnostic (`1,620` eps), P3 oracle (`290`), P4 fault space (`4,000`), P5 baselines (`3,640`), P6 theory (`1,540`), P7 dev falsification (`4,725`) |
| `E-36` – `E-40` | `codes/v3/experiments/E036..E040` | P8 pilot (`4×200k`), `E-37` HP parity (`60` runs), `E-38` multiseed, `E-39`/`E-39b` Kulhavý root-cause & dev remeasure, **`E-40` retrain & fresh `val` selection (`80` dual `.npz` checkpoints)** |
| `E-41` | `codes/v3/experiments/E041_p9_basilisk_and_h8` | **`1,224` paired `FastRK4` vs Basilisk `2.12.2`** + `6,120` `H8` sensitivity eps + `P10` oracle audit |
| **`E-42`** | [`codes/v3/experiments/E042_p11_confirmatory`](../experiments/E042_p11_confirmatory/manifest.json) | **`99,206` confirmatory + 9-arm falsification eps** (`75` files, `94.74 MB`, `0` `.pt` in git) |
| External Backups | `E:\Education\Master\Final_Project_Backups\` | `v3_e40_pt_checkpoints_backup` (`80` `.pt` checkpoints, `77.09 MB`), `v3_e42_p11_jsonl_caches` (`12` JSONL caches + SHA-256 manifest), pre-freeze `git bundle` |

---

## 4. One-Command Offline Reproducibility & Test Verification

```powershell
Set-Location E:\Education\Master\Final_Project\codes\v3

# Canonical one-command offline verification (12/12 sealed hashes + v2 immutability +
# full E-42 confirmatory re-analysis + 20/20 paper artifacts + index SHA-256 check):
python scripts/reproduce_analysis.py

# Fast figure & table regeneration only:
python scripts/generate_paper_artifacts.py

# Final consistency audit & quality suite:
python scripts/audit_final.py
python -m ruff check src scripts tests sil
python -m mypy src
python -m pytest tests
```
