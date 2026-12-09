# AI-Assisted Development and Analysis Disclosure (`CCR v3`)

This disclosure documents the use of agentic AI coding and research-assistance tools in producing the software, verification suites, documentation, and manuscript drafts of the **CCR v3** spacecraft attitude fault-tolerant control repository (`codes/v3/`), together with the human oversight controls governing every scientific decision.

## 1. Scope of Agent Assistance
Under direct instruction and step-by-step approval from the thesis author (researcher), an AI software-engineering assistant contributed to:
- Refactoring and implementing the modular `adcs` simulation, estimation, classical control, gating, supervisor, falsification, and vectorized SAC training stack (`codes/v3/src/adcs/`);
- Writing unit, integration, zero-oracle-leakage, `float32` parity, and external SIL lockstep tests (`codes/v3/tests/`);
- Authoring deterministic experiment drivers, analysis scripts, figure generators, the portable C99 reference controller (`codes/v3/embedded/`), and the one-command reproducibility harness (`scripts/reproduce_analysis.py`);
- Drafting structured technical reports, research protocol amendments, the Q1 manuscript draft (`PAPER_DRAFT_V3.md`), thesis chapter mapping, and PIL/HIL readiness documentation.

## 2. Human Researcher Governance and Oversight
All scientific authority, protocol locks, and verdict approvals remained strictly under human control:
- **Human-in-the-Loop (HITL) Gates #0–#5:** The researcher reviewed and ruled on every phase transition: `D-20` (`HITL #0` reclassification of `v2` evidence), `D-22` (`HITL #1` early protocol pre-registration), `D-23`/`D-25` (`HITL #2` `LOCAL_PRACTICAL_ISS_CONDITIONAL` theory status and `eps_g = 0.015 N·m` selection), `D-27` (`HITL #3` `V3-P8` `full_6cfg_8seeds_200k` compute plan), `D-29` (approval of Kulhavý rank-1 directional forgetting after the `E-39` root-cause stop), `D-31` (`HITL #4` pre-freeze `AMEND-10` conditions and creation of git tag `v3-protocol-freeze`), and `HITL #5` (release/backup sign-off).
- **Cryptographic Test-Region Access (`TEST_UNLOCK.json`):** Access to the held-out `test_ID`, `test_OOD`, and `stress` regions in `V3-P11` (`E-42`) was blocked in code (`TestLockGuard`) until the researcher manually created `docs/research/TEST_UNLOCK.json` referencing the frozen tag and sealed `P10_SEALED_MANIFEST.json` digests; `test_reserve` was never unlocked or accessed.
- **Errata and Audit Accountability (`D-24` & `P12` Part A):** When agent-generated drafts introduced an erroneous terminology slip (`(RL curriculum & PPO residual)` in `V3_PHASE_6_REPORT.md` vs. actual P7 *Falsification*, logged in `D-24`) or overstated causal/attribution framing (`FINAL_RESEARCH_REPORT_V3.md` post-P11 Part A errata), the researcher enforced full git/code verification (`0` PPO files in `v3`), mandatory post-compaction standing-doc re-reading, backbone-vs-RL attribution corrections, and Phipson–Smyth p-value reporting bounds.

## 3. Verifiability and Integrity Controls
- All reported quantitative results originate exclusively from deterministic simulation scripts and frozen analysis code (`scripts/analyze_v3_confirmatory.py`, hashed in `P10_SEALED_MANIFEST.json`) executed on archived CSVs without re-simulation (`scripts/reproduce_analysis.py` + `REPRO_HASHES.json`).
- Automated consistency checking (`scripts/audit_final.py`) verifies numerical agreement between reports/manuscript tables and source CSV/JSON artifacts, forbidden-phrase compliance (`C-12`, `C-15`), citation verification (`REFERENCES_VERIFICATION.md`), and output hash integrity.
- All bibliographic citations were verified individually against publisher DOIs, official URLs, or local extracted source documents.
