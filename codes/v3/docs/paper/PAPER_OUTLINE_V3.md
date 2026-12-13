# Paper Outline (`CCR v3` — Journal Manuscript Blueprint)

- **Target Venue:** Primary Target Venue: *Aerospace Science and Technology* (Elsevier) | Fallback Venue: *Acta Astronautica* (Elsevier) — swappable Elsevier article template (`elsarticle-num`)
- **Core Narrative Anchor (`D-32`):** **Precision-vs-Robustness Trade-Off & Conditional Assured Integration (`Branch B (with NI caveat)`)**

---

## Three Candidate Journal Titles

1. **Option 1 (Balanced Precision–Robustness Focus):** *Capability-Gated Residual Reinforcement Learning for Fault-Tolerant Spacecraft Attitude Control: Precision–Robustness Trade-Offs and Conditional Bounded-Influence Verification*
2. **Option 2 (Assured-Integration & Verification Methodology Focus):** *Conditional Assured Integration of Residual Reinforcement Learning in Spacecraft Attitude Control Under Actuator Faults and Star-Tracker Outages*
3. **Option 3 (Brief Archival Engineering Form):** *Safe-by-Construction Capability Gating and Directional Forgetting for Residual-RL Spacecraft Attitude Fault Tolerance*

---

## Bounded Contributions Mapped to `CLAIMS_TABLE.md` (`<= 4` Contributions)

1. **Contribution 1 (`C-08`, `C-10`, `C-19`, `C-22`, `C-27`) — Capability-Gated Residual Architecture & Directional-Forgetting Identification:** Formulates the deterministic `rho · alpha · G` authority gate (`eps_g = 0.015 N·m`) + physics-grounded `M3` supervisor over a `CARE-LQR + ESO + cap_alloc` backbone, paired with Kulhavý (1987) rank-1 directional forgetting (`C-27`) that removes isotropic-RLS constant-bias covariance collapse (`A3_v2_estimator`) in the evaluated conditions and isolates residual RL contributions against a zero-residual control (`A7Z`).
2. **Contribution 2 (`C-24`, `C-12`) — Conditional Discrete-Time Bounded-Influence Envelope (`H4`):** Derives a data-driven per-episode bounded-influence bound $b_{\mathrm{ep}}(\varepsilon_g, \hat{\delta}_h, \hat{\gamma}_{\mathrm{obs}}, w_{\mathrm{bg}})$ for the `5 Hz` ZOH + `0.1 s` RW-lag closed loop under explicit assumptions `A1–A6`, empirically confirmed across `6,876 / 6,876 (100.00%)` in-domain confirmatory episodes (`<= 3.15%` consumed).
3. **Contribution 3 (`C-13`, `C-20`, `C-21`, `C-25`, `C-26`) — Trajectory-Independent Feasibility Oracle, Adversarial Falsification & Sim-to-Sim Verification:** Introduces an off-trajectory polytope + MTQ $\perp B$ + nadir-projected momentum oracle (`delta_b = 0.05`) partitioning disjoint `test_ID`, `test_OOD`, `stress`, and `test_reserve` manifolds, paired with `CMA-ES`/`SubsetSim` falsification (`11,131` eps) and live **Basilisk `2.12.2`** cross-validation (`612` pairs, `100.0%` LoC concordance).
4. **Contribution 4 (`C-09`, `C-11`, `C-20`) — Pre-Registered Precision–Robustness Attribution:** Demonstrates cleanly via `99,206` locked `E-42` episodes that `0/300` OOD LoC survivability relative to `A8_aftc` (`5/300`, `36.43%` CMA-ES LoC) is owned by the classical `A3/A7Z` backbone and preserved by `A10_ccr_v3` with modest, sub-noise-floor (`< 0.05°`) ID gains, while transparently refuting `v2` `alpha` RMS claims (`H7.2`) and reporting `H2b`, `H5b`, `H5c`, and `H7.4` misses.

---

## Manuscript Sections

| Section | Focus & Key Figures/Tables | Source Artifacts & Citations |
|---|---|---|
| **Abstract** | Precision–robustness framing (`Branch B (with NI caveat)`), `6,876` `H4`, backbone `0/300` OOD attribution vs `A8_aftc`, sub-margin `H3` gains, `H2b` RMST (`4.49 s`), `<= 250` words / `<= 6` numbers per AST Guide for Authors. | `FINAL_RESEARCH_REPORT_V3.md` §1 |
| **I. Introduction & Research Gap** | Contrast classical AFTC, CBF-RTA/Simplex RL, and spacecraft DRL against design-assurance gaps (`C-12`, `C-15`, OOD replay collapse, OLS/RLS windup); state the `4` mapped contributions. | `[1]`–`[18]`, `[22]`, `Fig. 1` |
| **II. System, Spacecraft Bus & Parameterized Fault Model** | `100 kg` rigid bus (`W = I_3`, $3\times$ RW + $3\times$ MTQ, `5 Hz`/`100 Hz`, IGRF-14, GG + dipole, aero/SRP out of scope), 18-dim disjoint regions (`train`, `val`, `test_ID`, `test_OOD`, `stress`, `test_reserve`), trajectory-independent polytope oracle. | `spacecraft_config.yaml`, `E-31`, `E-32`, `Fig. 2`, `[19]` |
| **III. CCR v3 Architecture & Estimator Synthesis** | `CARE-LQR + ESO + cap_alloc`; Kulhavý (1987) rank-1 directional forgetting (`A3_v2_estimator` root-cause resolution); deterministic `rho · alpha · G` gate; physics `M0–M4` supervisor; asymmetric vs clean-obs training (`A10a/b`). | `E-39`, `E-40`, `Fig. 1`, `Fig. 6`, `[10]`, `[11]`–`[13]`, `[22]` |
| **IV. Conditional Bounded-Influence Theory (`A1–A6`)** | Formalize assumptions `A1–A6`, discrete `6×6` Lyapunov matrix `P_6` (`c = 0.020294`, `Omega_c = 5.72°`), $b_{\mathrm{ep}}(\varepsilon_g, \hat{\delta}_h, \hat{\gamma}_{\mathrm{obs}}, w_{\mathrm{bg}})$ theorem statement without `C-12` guarantees, `eps_g = 0.015 N·m` selection vs `0.060 N·m`. | `THEORY_BOUNDED_INFLUENCE.md`, `E-34`, `E-39b`, `Fig. 4`, `[5]` |
| **V. Verification Methodology & Pre-Registration** | `AMEND-00..10` & `P11_PREDICTIONS.md`, `TestLockGuard`, HITL gates `#0–#4`, equal `hp0..hp5` `200k` 8-seed training, two-stage cluster bootstrap (`B = 5,000`), Phipson–Smyth bounds, `GMR_reg` (`delta_floor = 0.05°`), `RMST(80 s)`, `F1–F3`, Sobol/CMA-ES/SubsetSim falsification. | `RESEARCH_PROTOCOL_V3.md`, `E-35`, `E-37`, `E-40`, `[20]`, `[21]` |
| **VI. Results (`E-42`, `E-41`)** | Lead with `Branch B (with NI caveat)` claim; Table 1 (`6`-arm merged `A3/A7Z`); Table 2 (`LoC`, `UB95`, McNemar OOD/stress attribution); Table 3 (`H1–H8` scorecard); `H4` tightness (`<= 3.15%`, Table 4); `H5a–c`; `H7.1–H7.7` & `AMEND-10` `H7.4` (Table 5); Part B falsification; `E-41` Basilisk `2.12.2` & `H8` delay sweeps; labelled post-hoc analyses (`A6` hypothesis, `A10-aftc_backbone`). | `E-41`, `E-42`, `Fig. 3`–`Fig. 10`, `tab01`–`tab05` |
| **VII. Discussion** | Precision-vs-robustness tension (`A8` vs `A3/A7Z` vs `A10` vs `A4/A9`); when RL helps (noise-floor-bounded ID refinement, low chatter) and when it does not (`>= 0.05°` `Branch A`, OOD vs classical backbone); how falsification uncovered isotropic RLS windup harming classical control (`A3_v2_estimator`). | `CLAIMS_TABLE.md`, `E-39`, `E-42` |
| **VIII. Limitations & Threats to Validity** | All `10` explicit validity limits (`ST 0.0496°` 3-axis RMS / `MEKF 0.0158°` floors, `W = I_3`, `500 km` LEO, pre-fix `6×2` HPs, targeted CMA-ES counts vs priors, `H4` `3.15%` conservatism, `stress_combined_21882f8caecd`, `H5b` `66.78 s` latency `Q-16`, `400 ms` backbone delay, simulation-only + `E-43` software-only parity, `C-15 FORBIDDEN`). | `FINAL_RESEARCH_REPORT_V3.md` §7 |
| **IX. Conclusion & Future Engineering Path** | Assured conditional integration summary + dual-rate `M3` (`Q-16`), 4-wheel pyramid, duty-cycle `H4` tightening, and PIL-only dual-target roadmap (`D-37`: `NUCLEO-H563ZI` USB + `Raspberry Pi 5` Ethernet; HIL deferred); cross-walked via `SUPPLEMENTARY_TRACEABILITY_V3.md` and `52/52` verified references (`REFERENCES_VERIFICATION.md`). | `FINAL_RESEARCH_REPORT_V3.md` §8, `ECSS2024MLHandbook`, `EASACoDANN2020`, `PIL_TOLERANCES.md` |
