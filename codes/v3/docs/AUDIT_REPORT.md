# CCR v3 Final Consistency & Provenance Audit (`AUDIT_REPORT.md`)

**Overall Status:** PASS (0 unresolved items)

## Summary Checks
- **P10_SEALED_MANIFEST (12 files):** PASS (`failures=0`)
- **FIGURES_INDEX & REPRO_HASHES (20/20 artifacts + index SHA-256):** PASS (`indexed=20`, `repro_artifacts=20`, `mismatches=0`)
- **References & Citations (`PAPER_DRAFT_V3.md`):** PASS (`cited=52/52`, `verified_Y=52`, `TODO-VERIFY=0`)
- **Journal Manuscript Hygiene (`PAPER_DRAFT_V3.md`):** PASS (`abstract_words=187`, `backticks=0`, `leaked_ids=0`)
- **Forbidden-phrase lint (`17` docs):** PASS (`affirmative_violations=0`, `explicit_negation_contexts=5`)
- **Registry-linked numeric consistency (`E-42`, `E-43`):** PASS (`21/21` passed)
- **Legacy code isolation (`git diff v2-final -- codes/v1 codes/v2`):** PASS (empty)

## Audited Explicit Negation / Prohibition References
Every occurrence below describes prohibited claims (`FORBIDDEN` / negation), not an affirmative claim:
- `codes/v3/docs/FINAL_RESEARCH_REPORT_V3.md:91` (`certificate`): | **`H4` (`AMEND-06`)** | `"EXPECTED PASS (100.0% in-domain certificate)"` *(verbatim pre-errata sealed quote; not an affirmative `C-12` claim — bounded-influence bound `b_ep`)* | **`6,876 / 6,876 (100.00%)`** in-domain (`0` violations ID + OOD) | **Hit** — Zero in-domain bound violations occurred across `6,876` ID+OOD episodes (`<= 3.15%` consumed). |
- `codes/v3/docs/V3_PHASE_12_REPORT.md:13` (`certificate`): - [`CLAIMS_TABLE.md`](../../../docs/research/CLAIMS_TABLE.md): Complete `Claim → Hypothesis → E-42/E-41` mapping table, `C-01..C-28` (`16 SUPPORTED / 3 NOT SUPPORTED [C-09, C-19, C-20] / 1 INCONCLUSIVE [C-28] / 5 DOWNGRADED / 1 REFUTED [C-11] / 2 FORBIDDEN [C-12, C-15]`), and `6` verbatim allowed headline sentences (free of `certificate` and `0.05° star-tracker floor`).
- `codes/v3/docs/paper/PAPER_OUTLINE_V3.md:33` (`guarantees`): | **IV. Conditional Bounded-Influence Theory (`A1–A6`)** | Formalize assumptions `A1–A6`, discrete `6×6` Lyapunov matrix `P_6` (`c = 0.020294`, `Omega_c = 5.72°`), $b_{\mathrm{ep}}(\varepsilon_g, \hat{\delta}_h, \hat{\gamma}_{\mathrm{obs}}, w_{\mathrm{bg}})$ theorem statement without `C-12` guarantees, `eps_g = 0.015 N·m` selection vs `0.060 N·m`. | `THEORY_BOUNDED_INFLUENCE.md`, `E-34`, `E-39b`, `Fig. 4`, `[5]` |
- `docs/research/CLAIMS_TABLE.md:75` (`guarantees`): | **C-12** | The safety gate or supervisor proves unconditional Lyapunov/CBF stability or safety guarantees | `—` (`D-04`, `D-18`, `D-23`, `D-32`) | **FORBIDDEN** | **FORBIDDEN** — Unqualified safety or stability assertions (`guarantee`, `certified`, `certificate`, `certify`, `certification`, `proven`, `provably safe`) may NEVER be written; only the conditional discrete-time excess bound `b_ep` under assumptions `A1–A6` (`C-24`) may be stated. |
- `docs/research/CLAIMS_TABLE.md:78` (`flight-ready`): | **C-15** | Hardware-in-the-loop (HIL), target processor real-time determinism, or flight readiness has been demonstrated | `—` (`D-07`, `D-12`, `D-18`, `D-32`) | **FORBIDDEN** | **FORBIDDEN** — Zero processor-in-the-loop (PIL), hardware-in-the-loop (HIL), target WCET, or flight-ready/space-qualified claims may be stated in v3; only host-measured CPU timing, software `float32`/C99 parity, and desktop lockstep SIL (`E-43`) exist prior to `V4`. |
