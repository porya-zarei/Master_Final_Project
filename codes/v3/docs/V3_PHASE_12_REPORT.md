# CCR v3 Phase 12 Closeout Report, Verification Summary & Release Execution (`HITL #5` & `V3-P12.1 Errata`)

**Branch:** `v3` | **Closeout Status:** `V3-P12 errata` (`v3-final`, `ea800a0`) + `V3-P12.1 errata` (proposed tag `v3-final.1`).
**Verdicts & Scope:** Scientific verdict [`D-32`](../../../docs/research/DECISIONS.md) / [`D-33`](../../../docs/research/DECISIONS.md) (**Branch B with NI caveat**); PIL-readiness scope [`D-34`](../../../docs/research/DECISIONS.md) (`E-43 VALID (DEV, ENGINEERING)`, `val` seeds `8500..8839` ONLY); Researcher decisions [`D-35`](../../../docs/research/DECISIONS.md) (Elsevier *Aerospace Science and Technology* primary / *Acta Astronautica* fallback) & historical [`D-36`](../../../docs/research/DECISIONS.md) (`STM32H743`, proposed for V4 supersession by dual-target PIL `NUCLEO-H563ZI` + `Raspberry Pi 5`). Claims `C-12` and `C-15` remain strictly **`FORBIDDEN`**.

---

## 1. Phase 12 & `V3-P12 errata` Deliverable Inventory

1. **Confirmatory Report Errata ([`FINAL_RESEARCH_REPORT_V3.md`](FINAL_RESEARCH_REPORT_V3.md)):**
   - Executive summary, uniform verdict rule (`H3.1–H3.5` relabeled *Significant; practical margin NOT met → Branch A rejected*), strict backbone attribution for `0/300` OOD & `9/300` stress LoC survivability vs `A8_aftc` (`A3 / A7Z` shared `CARE-LQR + ESO + Kulhavý`), verbatim-quoted `P11_PREDICTIONS.md` grading (**`11 Hit / 1 Partial [H7.2] / 0 Miss / 4 Uncertain→resolved`** + pre-confirmed `H8`), post-hoc confounded `A6` OOD note, explicit `ST 1σ = 0.0496°` / `MEKF = 0.0158°` floors, `10` validity limitations, `AMEND-10` / `v3-protocol-freeze` `H7.4` citation, `E-39b` dev pre/post-fix `M3` latency attribution framed explicitly as a hypothesis, and `6` future-work directions.
2. **Claims, Elsevier Manuscript, Thesis Map & Reproducibility:**
   - [`CLAIMS_TABLE.md`](../../../docs/research/CLAIMS_TABLE.md): Complete `Claim → Hypothesis → E-42/E-41` mapping table, `C-01..C-28` (`16 SUPPORTED / 3 NOT SUPPORTED [C-09, C-19, C-20] / 1 INCONCLUSIVE [C-28] / 5 DOWNGRADED / 1 REFUTED [C-11] / 2 FORBIDDEN [C-12, C-15]`), and `6` verbatim allowed headline sentences (free of `certificate` and `0.05° star-tracker floor`).
   - [`FINAL_RESEARCH_REPORT_V3.md`](FINAL_RESEARCH_REPORT_V3.md) §2.2 / §7 (`dev → test` `P11_PREDICTIONS` framing; `0.0496°` labeled explicitly as `3-axis RMS = √3·σ_ST`).
   - [`PAPER_OUTLINE_V3.md`](paper/PAPER_OUTLINE_V3.md), canonical prose [`PAPER_DRAFT_V3.md`](paper/PAPER_DRAFT_V3.md) (`<= 250`-word Abstract, `0` backticks/internal IDs, clean Q1 attribution & estimator `CVaR10` separation), `20` script-generated PNG figures (`fig01..fig10`) & CSV/MD tables (`tab01..tab05`), verified [`FIGURES_INDEX.md`](paper/FIGURES_INDEX.md), Elsevier-tailored [`references.bib`](paper/references.bib), [`REFERENCES_VERIFICATION.md`](paper/REFERENCES_VERIFICATION.md) (**`52/52` verified `Y`, `0` `TODO-VERIFY`**), [`SUPPLEMENTARY_TRACEABILITY_V3.md`](paper/SUPPLEMENTARY_TRACEABILITY_V3.md), and superseded pre-P12 drafts consolidated under [`docs/paper/archive/`](paper/archive/README.md).
   - Canonical [`THESIS_CHAPTER_MAP_V3.md`](thesis/THESIS_CHAPTER_MAP_V3.md) (Ch1–Ch8 source/registry/figure/word-budget map).
   - [`reproduce_analysis.py`](../scripts/reproduce_analysis.py) (superseded and removed `reproduce_v3_p12.py`), [`REPRODUCE.md`](../REPRODUCE.md), [`REPRO_HASHES.json`](../REPRO_HASHES.json) (`20/20` `paper_artifact_hashes` + separate `figures_index_sha256`), lockfiles (`requirements-lock.txt`, `requirements-bsk-lock.txt`), and [`AI_ASSISTANCE_DISCLOSURE.md`](../AI_ASSISTANCE_DISCLOSURE.md).
   - Governance unlock provenance [`TEST_UNLOCK.json`](../../../docs/research/TEST_UNLOCK.json) committed (`SHA-256: 73f887f1ea451853ec7e5744c7f8b8922194d89f24723cc771befefde4d33cb4`), and `presentation_v3/` added to `.gitignore` (kept untracked).
3. **Engineering PIL-Readiness Package (`E-43 VALID (DEV, ENGINEERING)`, `val` seeds `8500..8839` ONLY):**
   - [`COMPUTE_INVENTORY.md`](pil/COMPUTE_INVENTORY.md), pure-NumPy [`src/adcs/deploy/`](../src/adcs/deploy/controller.py) + frozen `a10_seed90001_actor.{npz,onnx}`, portable C99 static-memory reference [`embedded/`](../embedded/ccr_controller.c), [`ICD_V3.md`](pil/ICD_V3.md), external UDP SIL harness [`sil/`](../sil/__init__.py), and updated [`V4_PIL_HIL_MISSION_DRAFT.md`](pil/V4_PIL_HIL_MISSION_DRAFT.md) (`STM32H743` `Nucleo-H743ZI2` approved primary).
4. **Final Consistency Audit:**
   - [`audit_final.py`](../scripts/audit_final.py) with expanded `certif(?:ied|icate|y|ication)` forbidden lint -> [`AUDIT_REPORT.md`](AUDIT_REPORT.md) (**PASS, 0 unresolved items**).

---

## 2. `E-43` Engineering Verification Summary (`val` Split ONLY)

### C2 Closed-Loop Equivalence (`val` seeds `8500..8519`, `40` rollouts / `32,000` steps)
- **Frozen Artifacts:** `a10_seed90001_actor.npz` (file `SHA-256: 3f532c3db50615cb321c66cf0f763801fe300bf9ee5285f68835479d9a8f0aa3`, weights tensor `06dbd56fc29690e4b42c0f52fa5601171839e55f320b5e9a3c8ed26d010bb907`), `a10_seed90001_actor.onnx` (IR v8, opset 17, `SHA-256: 0f54c62cae4ac7991cb341c9b861d75dbec7746c6032ef6f6e2c574cd13d2cac`), `manifest.json` (`1d90fe1ab3c28b6196d73f863181885d12e2ed979d8e40a16f2e1b2a62e51072`).
- **Parity (`float64`):** `max |Δrw| = 2.592e-14 N·m`, `max |Δmtq| = 6.537e-12 A·m²`, `max |Δatt_err| = 4.556e-10°` (`<= 1e-9°`), `0` supervisor mode mismatches (**40/40 PASS**).

### C3 Numerical Precision (`val` seeds `8520..8759`, `240` eps / `192,000` steps)
| Pre-Declared Criterion | Threshold | `float32` Measured | Verdict |
|---|---|---|---|
| Pointing `median \|ΔRMS\|` | `<= 0.00200°` | `0.000009°` (`9.215e-06°`, max `0.000656°`) | **PASS** |
| LoC flips vs `float64` | `0 / 240` | `0 / 240` | **PASS** |
| `M3` trigger timing (`<= 1` step) | `>= 99.0%` | `100.00%` | **PASS** |
| Non-PD covariance steps (`MEKF` + `RLS`) | `0` | `0` (`MEKF min_eig 4.113e-09`, `RLS min_eig 5.062e-06`) | **PASS** |

- **Telemetry & Exploratory `int8`:** `float32` MEKF max asymmetry `8.709e-15`, gate activation agreement `99.991%`. Exploratory `int8` actor-only quantization gave `median |ΔRMS| = 0.000189°`, `0/240` LoC flips, `98.75%` M3 (`<= 1` step), and `99.832%` gate agree.

### C4 Portable C99 Reference (WSL2 `gcc 13.3.0 -O2` & ASan/UBSan, `val` seeds `8760..8809`, `40,000` steps)
| Parity / Verification Metric | Tolerance | Normal (`-O2`) / ASan Measured | Verdict |
|---|---:|---:|---|
| `max \|Δrw_cmd\|` (N·m) | `<= 1.00e-04` | `6.590e-06` | **PASS** |
| `max \|Δmtq_cmd\|` (A·m²) | `<= 2.00e-02` (`<0.6%` FS under `1/\|\|B\|\|`) | `1.126e-02` | **PASS** |
| `max \|Δrl_gated\|` (N·m) | `<= 1.00e-04` | `7.029e-06` | **PASS** |
| `max \|Δstate (rho / alpha / gamma_obs)\|` | `<= 5e-3 / 1e-4 / 1e-4` | `1.679e-03 / 2.086e-07 / 5.960e-08` | **PASS** |
| Mode mismatches / ASan+UBSan errors | `0` | `0 / 40,000` mismatches, `0` errors | **PASS** |
| Closed-loop C99 UDP parity (`4` rollouts, Part C6) | `<= 0.002°`, `0` flips | `1.610e-05°`, `100%` agree | **PASS** |

- **Footprint & Ops:** `ccr_math.o + ccr_controller.o` `.text = 54,796 B`, `.data = 0 B`, `.bss = 0 B`, peak stack frame (`ccr_step`) = `1,968 B`, `~18,742` ops/step (`9,340` add/sub, `9,370` mul/div, `32` transcendental). (`arm-none-eabi-gcc` not installed on Windows/WSL2 host.)
- **Host-Measured Timing (`100,000` steps — NOT target WCET):** archived `-O2` benchmark median `8.937 us`, p99 `18.717 us`, max `177.459 us`. Non-RT OS scheduler jitter outliers up to **`8,043 us`** observed during repeated Windows/WSL2 host gate runs reflect host OS preemption jitter and are **NOT indicative of target MCU WCET** (`C-15 FORBIDDEN`).

### C6 External UDP SIL Lockstep (`val` seeds `8810..8839` FastRK4, `8810..8815` Basilisk `.venv_bsk`)
- **Zero-delay Parity:** Python `float32` UDP (`60` FastRK4 rollouts) `max |ΔRMS| = 2.221e-04°`, `100%` LoC agree, `0` ΔM3; WSL2 C99 `ccr_sil_server` closed-loop UDP (`4` rollouts) `max |ΔRMS| = 1.610e-05°`, `100%` LoC agree, `~312 us` RTT.
- **Controllable vs. Infeasible LoC Attribution (`FastRK4` `n = 30` = `26` controllable + `4` infeasible):** Across ALL `14` delay (`0–200 ms`), jitter (`0–25 ms`), and `1%`-loss conditions, **controllable-only LoC is `0 / 26 (0.0%)` for BOTH `A10_ccr_v3` and `A7Z_zero_residual`**, and all `3 / 30` LoC events correspond to the exact same three oracle-infeasible `hard_infeas_probe` seeds on both arms:
  - `8821` (`rw_effectiveness_loss` `0.282` + `rw_torque_bias` `+0.0453 N·m` on RW1, oracle **`infeasible`**, `m = -0.0675`): `14/14` LoC on both `A10` and `A7Z`.
  - `8827` (`rw_effectiveness_loss` `0.309` + `rw_torque_bias` `-0.0552 N·m` on RW2, oracle **`infeasible`**, `m = -0.1133`): `14/14` LoC on both `A10` and `A7Z`.
  - `8833` (`rw_stuck_torque` `+0.0357 N·m` on RW2, oracle **`infeasible`**, `m = -0.9984`): `14/14` LoC on both `A10` and `A7Z`.
  - *(Note: fourth infeasible seed `8815` [`rw_lock` RW1, `m = -0.2036`] survived `0/14` LoC on both arms.)*
- **`BasiliskBackend` Link Sweep *(Descriptive Only — `n = 6` seeds `8810..8815`: `5` controllable + `1` infeasible `8815`)*:** `A10_ccr_v3` tracks `0.0447–0.0477°` median RMS vs `A7Z` `0.0603–0.0611°` (`0/5` ctrl LoC, `0/6` all-seed LoC; strictly descriptive cross-simulator check, not an inferential sample).

- **Off-Site & Local Backup Topology (`REPRODUCE.md`):** Off-site copies reside on `OneDrive` (`C:\Users\ASUS\OneDrive\Master_Final_Project_v3_final_backup`, `84` verified files) and GitHub `origin` (`git@github.com:porya-zarei/Master_Final_Project.git`; repository privacy verified in browser as `gh` CLI is not installed locally), while `D:\Master_Final_Project_v3_final_backup` and `E:\Education\Master\Final_Project_Backups` are same-machine different-volume mirrors; copying the verified bundle/checkpoints to a physically disconnected external USB/NVMe drive remains an explicit researcher action item (**TODO**).
- **C4 MTQ Parity Root Cause (`ep=47`, `seed=8807`, `k=456`):** Diagnostic replay verified all `21` steps with `|Δmtq_cmd| > 1e-4 A·m²` (`peak = 1.126e-02 A·m²` on axis `1`) come from `float32` `Δtau_req[0] = +2.738e-07 N·m` during RW0 saturation (`-0.15 N·m`) scaled by `B_z / ||B||² = -4.088 × 10⁴ A·m²/(N·m)` (`||B|| = 1.978e-05 T`), producing `<= 2.2e-07 N·m` physical torque delta and `1.610e-05°` closed-loop C99 UDP RMS parity (see [`PIL_TOLERANCES.md`](pil/PIL_TOLERANCES.md)).

---

## 3. Release, Tagging, Backup & Zenodo Package Summary (`HITL #5` Approved)

### 3.1 Approved Tag & Release Note
- **Tag:** `v3-final` (annotated tag on the `V3-P12 errata` commit on branch `v3`).
- **Release Note:**
  > **`v3-final` — CCR v3 Confirmatory Research & PIL-Readiness Release:** Closes CCR v3 (`D-32`..`D-36`: **Branch B with NI caveat**, `0/300` ID & OOD controllable LoC, `6,876/6,876` `H4` bounded-influence pass, `0/16` OOD falsification replay LoC via shared `CARE-LQR + ESO + Kulhavý` backbone + effort-neutral precision residual). Includes full Elsevier-formatted prose paper draft + `20/20` deterministic artifacts + verified `FIGURES_INDEX.md` + `22/22` verified references, zero-resimulation reproducibility script (`REPRO_HASHES.json`), committed `TEST_UNLOCK.json` provenance, and `E-43` PIL-readiness package targeting `STM32H743` (`Nucleo-H743ZI2`). `C-12` & `C-15` remain `FORBIDDEN`; `test_reserve` remains untouched.

### 3.2 Zenodo Reproducibility Package List *(Prepared Only — NO DOI Minted)*
To prepare a standalone Zenodo deposit alongside manuscript submission (*do not mint DOI until researcher initiates deposit*):
1. `codes/v3/REPRODUCE.md`, `codes/v3/REPRO_HASHES.json`, `codes/v3/requirements-lock.txt`, `codes/v3/requirements-bsk-lock.txt`
2. `codes/v3/RESEARCH_PROTOCOL_V3.md`, `codes/v3/PROTOCOL_AMENDMENTS.md`, `codes/v3/spacecraft_config.yaml`, `codes/v3/docs/p10_prep/P10_SEALED_MANIFEST.json`, `docs/research/TEST_UNLOCK.json`
3. `codes/v3/scripts/{analyze_v3_confirmatory,run_falsification,unlock_test,generate_paper_artifacts,reproduce_analysis,audit_final}.py`
4. `codes/v3/src/adcs/`, `codes/v3/embedded/`, `codes/v3/sil/`, `codes/v3/tests/`
5. `codes/v3/experiments/{E031,E032,E039,E039b,E040,E041,E042,E043}` archived CSV/JSON summaries & `policy_weights.npz` actors (plus optional external `.pt` tarball `v3_e40_pt_checkpoints_backup` + `backup_sha256_manifest.json`)
6. `codes/v3/docs/{FINAL_RESEARCH_REPORT_V3.md,AUDIT_REPORT.md,V3_PHASE_12_REPORT.md}`, `codes/v3/docs/paper/{PAPER_DRAFT_V3.md,PAPER_OUTLINE_V3.md,FIGURES_INDEX.md,REFERENCES_VERIFICATION.md,references.bib,figures/*,tables/*}`, `codes/v3/docs/pil/*`, `codes/v3/docs/thesis/THESIS_CHAPTER_MAP_V3.md`, `docs/research/{CLAIMS_TABLE,DECISIONS,EXPERIMENT_REGISTRY,P11_PREDICTIONS}.md`
