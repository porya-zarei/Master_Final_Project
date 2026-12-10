# CCR v3 Phase 12 Closeout Report, Verification Summary & Release Proposal (`HITL #5`)

**Branch:** `v3` | **Closeout Status:** Scientific & Engineering deliverables complete; **STOPPED at HITL #5** (no new tags created, no pushes, no deletions).
**Verdicts & Scope:** Scientific verdict [`D-32`](../../../docs/research/DECISIONS.md) / [`D-33`](../../../docs/research/DECISIONS.md) (**Branch B with NI caveat**); PIL-readiness scope [`D-34`](../../../docs/research/DECISIONS.md) (`E-43 VALID (DEV, ENGINEERING)`, `val` seeds `8500..8839` ONLY). Claims `C-12` and `C-15` remain strictly **`FORBIDDEN`**.

---

## 1. Phase 12 Deliverable Inventory (Parts A–D)

1. **Part A — Confirmatory Report Errata (`c2a4003`):**
   - Updated [`FINAL_RESEARCH_REPORT_V3.md`](FINAL_RESEARCH_REPORT_V3.md) with an executive summary, explicit verdict legend (`H3.1–H3.5` relabeled *Significant; practical margin NOT met → Branch A rejected*), strict backbone attribution for `0/300` OOD & `9/300` stress LoC survivability vs `A8_aftc` (`A3 / A7Z` shared `CARE-LQR + ESO + Kulhavý`), graded `P11_PREDICTIONS.md` outcomes (`12 Hit / 0 Partial / 0 Miss / 4 Uncertain→resolved`), post-hoc confounded `A6` OOD note, explicit `ST 1σ = 0.0496°` / `MEKF = 0.0158°` floors, `10` validity limitations, `AMEND-10` / `v3-protocol-freeze` `H7.4` citation, and `6` future-work directions.
2. **Part B — Claims, Publication, Thesis & Reproducibility (`3483c1e`):**
   - [`CLAIMS_TABLE.md`](../../../docs/research/CLAIMS_TABLE.md): `C-01..C-27` with final statuses (`C-12`, `C-15` `FORBIDDEN`) and `7` verbatim allowed headline sentences.
   - [`PAPER_OUTLINE_V3.md`](paper/PAPER_OUTLINE_V3.md), full prose [`PAPER_DRAFT_V3.md`](paper/PAPER_DRAFT_V3.md) (`~8,003` words), `10` script-generated PNG figures (`fig01..fig10`), `5` CSV/MD tables (`tab01..tab05`), [`FIGURES_INDEX.md`](paper/FIGURES_INDEX.md), [`references.bib`](paper/references.bib), [`REFERENCES_VERIFICATION.md`](paper/REFERENCES_VERIFICATION.md) (`22/22` verified `Y`, `0` `TODO-VERIFY`).
   - [`THESIS_CHAPTER_MAP_V3.md`](thesis/THESIS_CHAPTER_MAP_V3.md) (Ch1–Ch8 source/registry/figure/word-budget map).
   - [`reproduce_analysis.py`](../scripts/reproduce_analysis.py), [`REPRODUCE.md`](../REPRODUCE.md), [`REPRO_HASHES.json`](../REPRO_HASHES.json), lockfiles (`requirements-lock.txt`, `requirements-bsk-lock.txt`), [`AI_ASSISTANCE_DISCLOSURE.md`](../AI_ASSISTANCE_DISCLOSURE.md).
3. **Part C — Engineering PIL-Readiness Package (`E-43`, `03e661a`, `2ca750a`, `c6fe5a0`):**
   - Pre-declared on `val` seeds `8500..8999` (`0` test/reserve/`100..109` seeds, zero retraining/HP edits) before any `E-43` execution.
   - Deliverables: [`COMPUTE_INVENTORY.md`](pil/COMPUTE_INVENTORY.md), [`src/adcs/deploy/`](../src/adcs/deploy/controller.py) + `a10_seed90001_actor.{npz,onnx}`, [`embedded/`](../embedded/ccr_controller.c) C99 static-memory reference, [`ICD_V3.md`](pil/ICD_V3.md), [`sil/`](../sil/__init__.py) UDP lockstep harness, and [`V4_PIL_HIL_MISSION_DRAFT.md`](pil/V4_PIL_HIL_MISSION_DRAFT.md).
4. **Part D — Consistency Audit, Living Docs & Quality Gates:**
   - [`audit_final.py`](../scripts/audit_final.py) -> [`AUDIT_REPORT.md`](AUDIT_REPORT.md) (**PASS, 0 unresolved items**).
   - Updated [`EXPERIMENT_REGISTRY.md`](../../../docs/research/EXPERIMENT_REGISTRY.md) (`E-43`), [`DECISIONS.md`](../../../docs/research/DECISIONS.md) (`D-33`, `D-34`), and [`PROGRESS_LOG.md`](../../../docs/research/PROGRESS_LOG.md).

---

## 2. `E-43` Engineering Verification Summary (`val` Split ONLY)

### C2 Closed-Loop Equivalence (`val` seeds `8500..8519`, `40` rollouts / `32,000` steps)
- **Artifacts:** `a10_seed90001_actor.npz` (file SHA-256 `3f532c3d...`, weights SHA-256 `06dbd56f...`) & `a10_seed90001_actor.onnx` (IR v8, opset 17, file SHA-256 `0f54c62c...`, float32 self-check diff `0.0`).
- **Parity (`float64`):** `max |Δrw| = 2.592e-14 N·m`, `max |Δmtq| = 6.537e-12 A·m²`, `max |Δatt_err| = 4.556e-10°` (`<= 1e-9`), `0` supervisor mode mismatches (**40/40 PASS**).

### C3 Numerical Precision (`val` seeds `8520..8759`, `240` eps / `192,000` steps)
| Pre-Declared Criterion | Threshold | `float32` Measured | Verdict |
|---|---|---|---|
| Pointing `median \|ΔRMS\|` | `<= 0.00200°` | `0.000009°` (`9.215e-06°`, max `0.000656°`) | **PASS** |
| LoC flips vs `float64` | `0 / 240` | `0 / 240` | **PASS** |
| `M3` trigger timing (`<= 1` step) | `>= 99.0%` | `100.00%` | **PASS** |
| Non-PD covariance steps (`MEKF` + `RLS`) | `0` | `0` (`MEKF min_eig 4.113e-09`, `RLS min_eig 5.062e-06`) | **PASS** |

- **Telemetry & Exploratory `int8`:** `float32` MEKF max asymmetry `8.709e-15`, gate activation agreement `99.991%`. Exploratory `int8` actor-only quantization gave `median |ΔRMS| = 0.000189°`, `0/240` LoC flips, `98.75%` M3 (`<= 1` step), and `99.832%` gate agree.

### C4 Portable C99 Reference (WSL2 `gcc 13.3.0 -O2` & ASan/UBSan, `val` seeds `8760..8809`)
- **Golden Replay (`50` eps / `40,000` steps, open-loop plant-command sync):** `max |Δrw| = 6.590e-06 N·m`, `max |Δmtq| = 1.126e-02 A·m²` (`<0.6%` of `2.0 A·m²` under `1/||B||`), `max |Δrl| = 7.029e-06 N·m`, `0` mode mismatches, `0` compiler warnings (`-Wall -Wextra -Werror`), `0` ASan/UBSan errors.
- **Footprint & Ops:** `ccr_math.o + ccr_controller.o` `.text = 54,796 B`, `.data = 0 B`, `.bss = 0 B`, peak stack frame (`ccr_step`) = `1,968 B`, `~18,742` ops/step (`9,340` add/sub, `9,370` mul/div, `32` transcendental).
- **Host-Measured Timing (`100,000` steps, NOT target WCET):** median `8.937 us`, p99 `18.717 us`, max `177.459 us`. Cross-compiler note: `arm-none-eabi-gcc` is not installed on host.

### C6 External UDP SIL Lockstep (`val` seeds `8810..8839` FastRK4, `8810..8815` Basilisk `.venv_bsk`)
- **Zero-delay Parity (`60` FastRK4 rollouts):** Python `float32` UDP `max |ΔRMS| = 2.221e-04°`, `100%` LoC agree, `0` ΔM3; WSL2 C99 `ccr_sil_server` closed-loop UDP (`4` rollouts) `max |ΔRMS| = 1.610e-05°`, `100%` LoC agree, `~312 us` RTT.
- **Link Impairments (`FastRK4` `30` eps/arm/cond; `Basilisk 2.12.2` `6` eps/arm/cond):** Across `0–200 ms` delay, `0–25 ms` jitter, and `1%` packet loss (`watchdog_limit_misses = 2`), `A10_ccr_v3` tracks `0.0496–0.0532°` median RMS vs `A7Z` `0.0538–0.0546°` in `FastRK4` (sharing `3/30` infeasible LoC identically across all conditions) and `0.0447–0.0477°` vs `0.0603–0.0611°` (`0/6` LoC) in `Basilisk 2.12.2`.

---

## 3. Release, Tagging & Off-Machine Backup Proposal *(Awaiting `HITL #5` — NOT EXECUTED)*

### 3.1 Proposed Tag & Release Note
- **Proposed Tag:** `v3-final` on the closeout commit on branch `v3`. *(Do NOT create/push without researcher approval.)*
- **Draft Release Note:**
  > **`v3-final` — CCR v3 Confirmatory Research & PIL-Readiness Release:** Closes CCR v3 (`D-32`/`D-33`: **Branch B with NI caveat**, `0/300` ID & OOD controllable LoC, `6,876/6,876` `H4` bounded-influence pass, `0/16` OOD falsification replay LoC via shared `CARE-LQR + ESO + Kulhavý` backbone + effort-neutral precision residual). Includes full prose paper draft + `21/21` deterministic artifacts + `22/22` verified references, zero-resimulation reproducibility script (`REPRO_HASHES.json`), and `E-43` PIL-readiness package (`CCRController`, `float32` PASS, C99 reference, `ICD_V3`, UDP SIL harness with Basilisk 2.12.2, and V4 draft mission). `C-12` & `C-15` remain `FORBIDDEN`; `test_reserve` remains untouched.

### 3.2 Branch & Tag Inventory
| Ref | Type | Purpose / State |
|---|---|---|
| `master` | Branch | Consolidated repository base through `v2` (`codes/v1`, `codes/v2`) |
| `residual-rl` | Branch | Historical `v2` development branch |
| `v3` | Branch (active) | Complete `V3-P0..P12` codebase, confirmatory artifacts & `E-43` package |
| `v2-final` | Tag (existing) | Frozen `codes/v2` baseline (`git diff v2-final -- codes/v1 codes/v2` empty) |
| `v3-protocol-freeze` | Tag (existing) | Confirmatory pre-`E-42` freeze (`926cf7c`, `12/12` sealed digests intact) |
| `v3-final` | Tag (**PROPOSED**) | Closeout commit at `HITL #5` upon researcher approval |

### 3.3 Off-Machine Backup Plan & SHA-256 Checksums
Copy the following to redundant off-machine storage (institutional Git remote + encrypted external/cloud archive) upon approval:
1. **Git repository & bundle:** Push branch `v3` + tags (`v2-final`, `v3-protocol-freeze`, `v3-final`), plus archive fresh `git bundle` (baseline pre-freeze bundle at `E:\Education\Master\Final_Project_Backups\Master_Final_Project_pre_freeze_v3.bundle`, `218,821,316 B`, SHA-256 `3137e001a671ea50a3575335ec112fafc46f659be7b7dace3f0c7b9dcbd378ee` -> supersede with post-`v3-final` bundle).
2. **External `.pt` training checkpoints (`80` files, `77.09 MB`):** Already mirrored at `E:\Education\Master\Final_Project_Backups\v3_e40_pt_checkpoints_backup\E040` with manifest `backup_sha256_manifest.json` (`41,018 B`, SHA-256 `71e8ceb8b10e3f2f5167b936e664218a28ed24eb531743fbe450050bc64eef61`); replicate off-machine.
3. **Deployed controller exports (`codes/v3/src/adcs/deploy/artifacts/`):**
   - `a10_seed90001_actor.npz` (`52,436 B`): `3f532c3db50615cb321c66cf0f763801fe300bf9ee5285f68835479d9a8f0aa3` (weights tensor hash `06dbd56fc29690e4b42c0f52fa5601171839e55f320b5e9a3c8ed26d010bb907`)
   - `a10_seed90001_actor.onnx` (`25,803 B`): `0f54c62cae4ac7991cb341c9b861d75dbec7746c6032ef6f6e2c574cd13d2cac`
   - `manifest.json` (`1,385 B`): `1d90fe1ab3c28b6196d73f863181885d12e2ed979d8e40a16f2e1b2a62e51072`

### 3.4 Optional Zenodo Reproducibility Archive Plan
Bundle `codes/v3/REPRODUCE.md`, `REPRO_HASHES.json`, `requirements*-lock.txt`, `scripts/{generate_paper_artifacts,reproduce_analysis,audit_final}.py`, `experiments/{E031,E032,E039,E040,E041,E042}/` CSV/JSON summaries, `src/adcs/`, `embedded/`, `sil/`, and `docs/paper/` into a clean versioned archive (`ccr-v3-reproducibility.tar.gz`) for Zenodo DOI minting alongside manuscript submission.
