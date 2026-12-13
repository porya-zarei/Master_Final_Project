# Supplementary Traceability Guide (`CCR v3` — Manuscript to Registry Crosswalk)

This supplementary file maps every descriptive controller, hypothesis, split, protocol-governance, and hardware label used in the journal manuscript ([`PAPER_DRAFT_V3.md`](PAPER_DRAFT_V3.md)) to the project's internal provenance identifiers in [`EXPERIMENT_REGISTRY.md`](../../../../docs/research/EXPERIMENT_REGISTRY.md), [`CLAIMS_TABLE.md`](../../../../docs/research/CLAIMS_TABLE.md), [`DECISIONS.md`](../../../../docs/research/DECISIONS.md), and [`FINAL_RESEARCH_REPORT_V3.md`](../FINAL_RESEARCH_REPORT_V3.md). Keeping internal shorthand outside the main manuscript preserves archival reproducibility without introducing repository-specific jargon into Q1 journal prose.

---

## 1. Controller Arm Crosswalk (`PAPER_DRAFT_V3.md` ↔ Registry IDs)

| Manuscript Nomenclature | Internal Registry Arm ID | Role in Manuscript | Verification Experiments |
|---|---|---|---|
| **Capability-gated residual SAC (`CCR v3`)** | `A10_ccr_v3` (selected `A10a_clean_obs`, `hp4_low_entropy_utd`) | Primary proposed controller (`CARE-LQR + ESO + Kulhavý RLS + rho·alpha·G + M3`, `eps_g = 0.015 N·m`, `8` seeds `90001..90008`) | `E-40`, `E-41`, `E-42`, `E-43` |
| **Zero-residual backbone (`Backbone-Zero`)** | `A7Z_zero_residual` (`A7Z` / shared with `A3_lqr_eso`) | Matched classical control backbone (`tau_rl = 0` inside full `CCR` architecture; bitwise identical `E-42` trajectories to `A3_lqr_eso`) | `E-39b`, `E-40`, `E-41`, `E-42`, `E-43` |
| **Classical baseline (`LQR-ESO`)** | `A3_lqr_eso` | Classical linear-quadratic + nonlinear ESO + `cap_alloc` reference (`Kulhavý RLS`) | `E-40`, `E-41`, `E-42` |
| **Adaptive sliding-mode FTC (`ASMC-FTC`)** | `A8_aftc` (`c02_tight_bl` / `c04` tuned on `E-33`) | Literature nonlinear FTC baseline (adapted Xiao et al., 2012 / Cai et al., 2008; `4` explicit deviations) | `E-33`, `E-41`, `E-42` |
| **Ungated residual RL (`Ungated-RL`)** | `A4_unconstrained_rl` | Same `200k` clean-obs SAC family with unbounded/unmasked residual integration (`eps_g = 0.015 N·m`) | `E-40`, `E-41`, `E-42` |
| **CBF run-time-assurance RL (`CBF-RTA`)** | `A9_rl_rta` | Run-time-assurance QP/CBF safety filter around unconstrained residual SAC (`E-40`, `8` seeds) | `E-40`, `E-41`, `E-42` |
| **Oracle-gated residual RL (`Oracle-Gate`)** | `A6_rl_oracle_gate` (`E-38` `D-29 Go-B` SHA-verified reuse; `hp5`) | Pre-fix oracle-trusted upper-bound reference (reused bit-identical `8` checkpoints; confounded in OOD) | `E-38`, `E-40`, `E-42` |
| **Random gated residual (`Random-Gate`)** | `A7R_random_residual` | Random uniform perturbation inside the identical `CCR` gate & `eps_g = 0.015 N·m` envelope | `E-40`, `E-42` |
| **Isotropic-RLS baseline (`Isotropic-RLS`)** | `A3_v2_estimator` | Legacy pre-fix scalar forgetting (`lambda_iso = 0.992`) classical reference showing bias-cancellation collapse | `E-39`, `E-39b`, `E-42` |
| **Asymmetric-critic symmetric-obs ablation** | `A10b_asym_critic` (`hp4`) | Symmetric noisy actor paired with privileged critic (`A10a` comparator, `E-40`) | `E-40`, `E-42` |
| **ASMC-backbone gated residual** | `A10-aftc_backbone` | Swaps `LQR-ESO` backbone for `ASMC-FTC` under `CCR` gate (`post-hoc` diagnostic) | `E-42` |
| **Component ablations (`H7.1–H7.7`)** | `A10-no_rho`, `A10-no_alpha`, `A10-no_G`, `A10-no_supervisor`, `A10-geom_G`, `A10-lqr_backbone`, `A10-noise_trained` | Single-factor ablations isolating `rho`, `alpha`, `G`, infeasible latch `M3`, geometric `G`, ESO, and clean-obs training | `E-40`, `E-42` |

---

## 2. Hypothesis, Dataset Split, Governance & Decision Crosswalk

| Manuscript Reference | Internal Identifier(s) | Source Report & Artifact Mapping |
|---|---|---|
| **Confirmatory evaluation study** (`99,206` eps) | `E-42` (`V3-P11`: Part A `88,006` + Part B `11,200`) | [`FINAL_RESEARCH_REPORT_V3.md`](../FINAL_RESEARCH_REPORT_V3.md), `tab01..tab05`, [`REPRODUCE.md`](../../REPRODUCE.md) |
| **Cross-simulator & perturbation study** (`7,344` eps) | `E-41` (`V3-P9`: `1,224` FastRK4/Basilisk + `6,120` sweeps) | [`V3_PHASE_9_REPORT.md`](../agent_reports/V3_PHASE_9_REPORT.md), `fig08`, `fig09` |
| **Precision & C99 PIL-readiness study** (`val` only) | `E-43` (`V3-P12`: Parts C1–C6, `val` seeds `8500..8839`) | [`V3_PHASE_12_REPORT.md`](../V3_PHASE_12_REPORT.md), [`c4_embedded_report.md`](../../experiments/E043_pil_readiness/c4_embedded/c4_embedded_report.md), [`PIL_TOLERANCES.md`](../pil/PIL_TOLERANCES.md) |
| **Root-cause estimator fix & retrain** | `E-39`, `E-39b`, `E-40` (`D-29`, `AMEND-08`, `Go-B`) | [`V3_E39_ROOT_CAUSE_REPORT.md`](../agent_reports/V3_E39_ROOT_CAUSE_REPORT.md), [`V3_E40_RETRAIN_AND_FREEZE_PROPOSAL.md`](../agent_reports/V3_E40_RETRAIN_AND_FREEZE_PROPOSAL.md), `fig06` |
| **Nominal, ID-fault & OOD/Stress splits** | `test_ID` (`5` strata × `60` clusters), `test_OOD` (`300` clusters), `stress` (`300` clusters), `test_reserve` (sealed, zero access) | [`FAULT_REGION_MAP_V3.md`](../FAULT_REGION_MAP_V3.md), [`TEST_UNLOCK.json`](../../../../docs/research/TEST_UNLOCK.json) |
| **Pre-registered hypothesis families (`F1–F3`)** | `H1a–c`, `H2a–b`, `H3.1–H3.5`, `H4`, `H5a–c`, `H6a–e`, `H7.1–H7.7`, `H8` | [`FINAL_RESEARCH_REPORT_V3.md`](../FINAL_RESEARCH_REPORT_V3.md) §2.1, [`P11_PREDICTIONS.md`](../../../../docs/research/P11_PREDICTIONS.md) |
| **Oracle & clean-obs leakage fixes** | `W14` (actor observation sanitization), `AMEND-03` (trajectory-independent feasibility oracle), `AMEND-06` (`b_ep`), `AMEND-09` (`H7.5`), `AMEND-10` (`H7.4`) | [`PROTOCOL_AMENDMENTS.md`](../../PROTOCOL_AMENDMENTS.md), [`P10_SEALED_MANIFEST.json`](../p10_prep/P10_SEALED_MANIFEST.json) |
| **Verdict & open engineering tracks** | `D-32` (`Branch B` with NI caveat), `Q-16` (dual-rate infeasible detector track), `D-37` (`STM32H563ZI` + `Raspberry Pi 5` PIL targets) | [`DECISIONS.md`](../../../../docs/research/DECISIONS.md), [`CLAIMS_TABLE.md`](../../../../docs/research/CLAIMS_TABLE.md) |
| **Simulator integrator** | `FastRK4` Python `float64` plant vs. live **Basilisk `2.12.2`** | [`REPRODUCE.md`](../../REPRODUCE.md) §1, `src/adcs/sim/` |
