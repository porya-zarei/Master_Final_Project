# AGENT_MISSION.md — v3 (Final Merged Contract)

## Assured Capability-Gated Residual RL for Fault-Tolerant Spacecraft Attitude Control
### Bounded influence · Physically-grounded feasibility · Falsification-verified · Pre-registered

**Place this file at `codes/v3/AGENT_MISSION.md`.** It is the master execution contract for the coding/research agent working on v3 of `porya-zarei/Master_Final_Project`. It extends — and does not replace — the v2 contract (`codes/v2/AGENT_MISSION.md`), whose engineering principles, phase-report discipline and "no success claim without evidence" rule remain in force.

**Thesis:** *Fault-Tolerant Attitude Control of Satellites Using Reinforcement Learning.*
**Target output:** one Q1-quality journal paper + the final thesis chapters, both generated from the same frozen, reproducible evidence.

---

## 0. Read this first (60-second summary)

- **v1** = prototype (`codes/v1`, archived). **v2** = validated CCR v2 platform (`codes/v2`, frozen after E003 / E-29). **v3** = turn v2 into evidence that survives hostile Q1 review.
- v2 built a good system, but its evidence has **validity problems** (§3): test scenarios were re-used across pilots, the "best" arm was found post-hoc, there is no zero-residual control, the infeasibility label depends on controller trajectories, "0 % LoC" has no confidence bound, and many significant differences are operationally irrelevant (≈ 0.01° against a 2° success envelope).
- **The single most important open question:** v2 evidence shows that *giving RL more authority makes things worse* (`no_rho`, `no_alpha`, `A6`, `A4` all degrade) and the mean gated residual is < 2 % of wheel authority. So it is **not yet shown that RL contributes anything** beyond the classical backbone + gate. v3 answers this **first** (Phase P1, a cheap dev diagnostic) because the answer selects the paper's narrative (§1.3).
- v3 contributions (target): **(C1)** a capability-gated residual-RL architecture with need/trust separation and an infeasibility-aware supervisor, with RL's contribution measured against a zero-residual control; **(C2)** a conditional **bounded-influence (practical stability) result** for the gated residual, numerically verified on the actual code; **(C3)** a **trajectory-independent physical-feasibility oracle** that separates controller failure from physical impossibility; **(C4)** **falsification-based verification** (adversarial + statistical) of failure probability over a declared fault space with region-based held-out generalization (ID / OOD / stress); **(C5)** a **pre-registered, one-shot confirmatory evaluation** against strong baselines, including a published adaptive FTC and an RL + run-time-assurance (CBF/Simplex) filter.
- **Order of work (do not reorder):**
  `P0 audit → P1 RL-contribution diagnostic → P2 protocol draft → P3 feasibility oracle → P4 fault space + test-lock → P5 arms & baselines → P6 theory → P7 falsification engine → P8 training upgrade & candidate selection → P9 implementability & Basilisk → P10 protocol freeze → P11 one-shot confirmatory → P12 paper + thesis package`.
- Stop for researcher sign-off at the HITL gates (§13).

---

## 1. Mission statement, target claim and narrative branches

### 1.1 Target thesis claim (to be tested, not assumed)

> *A capability-gated residual-RL layer around a strong classical/ESO backbone (i) is **non-inferior** to strong classical and published adaptive fault-tolerant controllers in pointing and recovery, (ii) **improves** recovery in identified fault regimes where the classical backbone is limited, (iii) has a **strictly lower loss-of-control probability** than ungated, oracle-gated and RTA/CBF-filtered RL, (iv) has a **bounded-influence (practical-stability) property** under stated assumptions, (v) **correctly recognizes physical infeasibility** with bounded latency and low false-alarm rate, and (vi) retains these properties on **held-out fault regions** (OOD) — with failure probabilities **verified by adversarial fault search with confidence bounds**.*

Every task must serve this sentence. If an experiment or feature does not, move it to an appendix or drop it.

### 1.2 Contributions → paper sections → thesis chapters

| ID | Contribution | Evidence phase | Paper section | Thesis chapter |
|---|---|---|---|---|
| C1 | Capability-gated residual RL (`rho·alpha·G`) + supervisor; RL value measured vs zero-residual | P1, P5, P8, P11 | Method, Results | Ch. 4 (architecture), Ch. 6 (results) |
| C2 | Bounded-influence / practical-stability result for the gated residual | P6 | Theory | Ch. 5 |
| C3 | Trajectory-independent feasibility oracle; infeasibility detection latency/false-alarm | P3, P11 | Evaluation methodology, Results | Ch. 3 (problem & faults), Ch. 6 |
| C4 | Parameterised fault space with region splits; falsification & failure-probability bounds | P4, P7, P11 | Verification | Ch. 6, Ch. 7 |
| C5 | Pre-registered one-shot confirmatory evaluation vs strong baselines (AFTC, RTA-RL) | P10, P11 | Results | Ch. 6 |
| (S) | Sim-to-sim (Basilisk) transfer and implementability robustness | P9 | Results / Discussion | Ch. 7 |

### 1.3 Narrative branches (decided by evidence, never by preference)

After P1 (dev diagnostic) and again after P11 (confirmatory), the narrative is chosen by this rule and recorded as a decision:

| Outcome of `A10_ccr_v3` vs `A7Z_zero_residual` | Paper narrative |
|---|---|
| **Branch A — RL adds value** in ≥ 1 pre-declared regime (practically meaningful, significant within family F2) and is non-inferior elsewhere | "Assured residual RL improves fault recovery where classical control is limited, with bounded influence and verified failure probability." (Strongest; primary target.) |
| **Branch B — RL neutral** (non-inferior everywhere, no practically meaningful gain) | "Capability-gated integration makes RL *safe-by-construction*: bounded influence, verified failure probability, correct infeasibility handling — RL can be added without risk; benefits are regime-limited." (Still publishable: C2–C5 carry the paper.) |
| **Branch C — RL harmful** somewhere | Report honestly; characterise *where and why* via falsification maps and gate logs; contribution becomes the verification methodology + gating as a protective mechanism. |

**If P1 indicates Branch B/C,** the agent may — **during development only, on train/val regions** — attempt to make the residual useful (e.g., fault-exposed training distribution, reward terms for recovery time, trust-dependent residual budget, observation set improvements). Each attempt is a registered dev experiment. Never tune, relabel, or re-split to rescue a hypothesis after the freeze.

---

## 2. Lineage and repository state (verify everything in P0)

The table below is the best current knowledge. **The repository is the source of truth**; report every disagreement.

| Item | Fact (to verify) |
|---|---|
| v1 | `codes/v1/` archived verbatim. Do not modify. |
| v2 | `codes/v2/` (`adcs-rl` 0.1.0). CCR v2 law: `tau_cmd = tau_classical + rho * alpha * G * tau_rl`. Supervisor modes `M0..M4` (`M3_UNKNOWN_INVALID_UNSAFE` latch; re-entry via `M4`). Backbones: LQR (`A7_ccr_v2_full`) and LQR+ESO (`A7_ccr_v2_eso`). Shared box-constrained `cap_alloc` for all learned arms in E003. |
| Gate | `src/adcs/control/safety/gate.py::DeterministicAuthorityGate.evaluate`. Hard clamp `max_residual_torque_nm = 0.06` N·m; `action_scale_nm = 0.06` (`configs/ccr_v2.yaml`). Wheel torque limit 0.15 N·m (`spacecraft_config.yaml`). Worst-case residual = **40 % of wheel authority**, while v2's *mean* gated residual ≈ 0.0027 N·m (< 2 %). **Any certificate must be stated for the worst case, not the mean.** |
| Supervisor | `src/adcs/control/supervisor/supervisor.py::ControlValiditySupervisor` (+ `symptoms.py`). |
| Estimation | `estimation/mekf.py` (MEKF, IGRF-14 deg-13), `estimation/capability.py` (online RLS effectiveness/bias + confidence cap). |
| Controller | `control/residual_rl/controller.py::CCRController`; NumPy policy inference (`policy.py`, 30→64→64→3 MLP). |
| Classical | `control/classical/{baselines,lqr}.py` (`A3_strong_classical`: CARE-LQR + ESO/DOB + `cap_alloc` + observability gain schedule + MTQ unloading). |
| Training | `training/env.py::ADCSResidualEnv`, `training/sac.py` (custom SAC). E003: 30k steps × seeds {42,107,211}; ≈ 48 steps/s. |
| Evaluation | `evaluation/runner.py::EpisodeRunner`; `metrics.py::compute_episode_metrics` + `SuccessCriteria` (success 2.0° / 0.015 rad/s sustained 5 s; recovery deadline 80 s; LoC if steady RMS > 8° or post-recovery peak > 25°); `statistics.py` (`paired_bootstrap_comparison`, `apply_holm_bonferroni`, `summarize_failure_breakdown`). |
| Faults | `faults/catalog.py` (`FaultEvent`, `ScenarioSpec`, `FaultInjector`, `build_default_scenario_catalog`); scenarios `S0..S8` with `split ∈ {train,val,test}`. |
| Driver | `scripts/run_phase9_10_experiments.py` (arms dict, training, eval, analysis). |
| Tests | v2 baseline: `47 passed, 2 skipped`, `ruff` clean; Basilisk suite `5 passed` in `.venv_bsk` (Python 3.11). Main: Python 3.14.6, NumPy 2.5.0, Windows 11. |
| Basilisk | 2.12.2; 8-regime parity validated **for the plant and `StrongClassicalController` only**. RL/CCR arms **never** run in Basilisk. |
| Living docs | `docs/research/{MASTER_ROADMAP,PROGRESS_LOG,DECISIONS,EXPERIMENT_REGISTRY,CLAIMS_TABLE,OPEN_QUESTIONS}.md`. Latest IDs at time of writing: D-19, E-29, C-23, Q-14. Always read files for next free IDs. |
| Reproducibility | **E003 manifest records `git_dirty: true`.** |

**Discrepancies to resolve in P0:**
1. `README.md` says "4-wheel pyramid RW", `spacecraft_config.yaml` says `count: 3`, `orthogonal`. Determine what was actually evaluated; this changes what "wheel lock" and "infeasible" mean (with 3 orthogonal wheels, a single lock makes the RW set rank-deficient and only MTQ ⟂ **B** remains on that axis).
2. **What exactly was "clean-trained" in v2?** The report says the SAC policy was trained on *clean state observations* (actor sees clean state) but justifies it via *critic* variance. Determine from `training/env.py`/`sac.py` whether actor, critic or both saw clean state. This decides whether `A10` formalises v2 or is a new method (§8).

---

## 3. Known weaknesses of v2 that v3 MUST address

| # | Weakness | Evidence | v3 workstream |
|---|---|---|---|
| W1 | **Test-set reuse/leakage.** E001/E002 evaluated the same `*_test` scenarios (seeds 100–105); ESO arm, RLS fix and S0 variance fix were added after seeing them; E003 reused 100–109. E003 is design-informing, not confirmatory. | `experiments/E00{1,2,3}/manifest.json` | P0 reclassify; P4 fresh fault space; §6 test-lock |
| W2 | **No zero-residual control.** RL contribution unattributable. | arm list | P1, P5 |
| W3 | **Infeasibility label is trajectory-dependent & heuristic** (`min_oracle_rank < 3` or zero-margin steps ≥ 40 %, along the episode's own trajectory; relabelled from A1/A3 runs). Circular, threshold-sensitive; only S2/S3 exist. | `metrics.py`, `runner.py`, driver ≈ L545–565 | P3 |
| W3b | **"100 % correct infeasibility response" is true by construction** (M3 zeroes residual). Latency, false alarms and boundary behaviour unmeasured. | `gate.py` M3 branch | P3, P7, P11 |
| W4 | **"0.00 % LoC" without confidence bounds**; 210 episodes from 3 policies × 70 clustered pairs. | report §4.1 | §10, P11 |
| W5 | **Significance ≠ relevance.** `no_G` mean diff +0.0007°; `no_supervisor` median +0.0048°; "3.3× on S8" is outlier-driven (A3 S8 mean 0.4037° vs median 0.1661°). | `summary_test_by_category.csv` | §10 practical margins |
| W6 | **Statistical unit & families.** 70 "pairs" = 7 hand-picked scenarios × 10 seeds; Holm families not pre-declared; `n_train = 3`. | `statistics.py` | §10 |
| W7 | **RL under-trained; tuning parity unproven** (30k steps, no convergence evidence, no equal HP budget). | E003 manifest | P8 |
| W8 | **Best result is post-hoc** (`Abl_A7_clean_trained`; its mean is worse than A3). | C-22 | P8 pre-specified selection |
| W9 | **No literature baselines**: no published adaptive FTC, no RTA/CBF-filtered RL. A3 is the author's own design. | arm list | P5 |
| W10 | **RL arms never run in Basilisk**; no delay/quantisation/float32 robustness. | `PHASE_3_REPORT.md` | P9 |
| W11 | **15-arm sprawl; table-heavy reporting.** | report | P12 |
| W12 | **Reproducibility hygiene** (`git_dirty: true`). | E003 manifest | §6 clean-tree |
| W13 | **RL value not demonstrated**: more RL authority ⇒ worse (no_rho, no_alpha, A6, A4); A7_eso vs A3 not significant (p_Holm 0.659). Gating currently looks *protective*, not *enabling*. | report Tables 4.2, 4.4 | P1, §1.3 |
| W14 | **"Clean-trained" mechanism ambiguous** (actor-clean vs critic-clean). | report Q6 | P0, P8 |
| W15 | **Hand-picked 9-scenario suite** cannot support generalization claims; fault onset/severity/combination coverage is sparse. | `catalog.py` | P4, P7 |
| W16 | **Theory absent**; worst-case residual (40 % authority) never analysed; no statement of what is guaranteed when `M3` is not latched. | report scope note | P6 |

---

## 4. Scope

**In scope:** audit & reclassification of v2 evidence; RL-contribution diagnostic; pre-registered protocol; trajectory-independent feasibility oracle; parameterised fault space with region splits and test-lock; new control arms (zero-residual, random-residual, published AFTC, RL+RTA/CBF, final CCR v3); bounded-influence theory + numerical verification; falsification engine; upgraded RL training with HP parity and convergence evidence; Basilisk execution of RL/CCR arms and implementability sweeps; one-shot confirmatory evaluation; final report, paper draft, thesis chapter package, claims update.

**Out of scope (unless the researcher opens a new phase):**
- HIL / embedded C99 / flight claims (`C-15` stays **FORBIDDEN**; desktop-Python timing = "host feasibility" only). Keep `SIL_HIL_READINESS.md` as future work.
- New RL algorithms as the method (SAC remains primary; others only as labelled comparisons if needed).
- Graceful degradation / degraded-mission objectives beyond the infeasible boundary (reserved for a second paper). *Preserve hooks:* log feasibility margin and M3 latch time per episode; keep supervisor interface extensible.
- Meta-RL / online policy adaptation; JEPA / world models / new network families.

---

## 5. Authority, required reading, conflict handling, IDs

**Read completely before changing code:** this file; `codes/v2/AGENT_MISSION.md`; `codes/v2/CONTROL_ARCHITECTURE.md`; `codes/v2/RESEARCH_PROTOCOL.md`; `codes/v2/docs/FINAL_RESEARCH_REPORT.md`; all `docs/research/*.md` living docs (esp. `CLAIMS_TABLE.md`, `DECISIONS.md`, `EXPERIMENT_REGISTRY.md`); `spacecraft_config.yaml`; `configs/*.yaml`; `control/classical/{baselines,lqr}.py`; `control/allocation/allocator.py`; `estimation/{capability,mekf}.py`; `control/safety/gate.py`; `control/supervisor/{supervisor,symptoms}.py`; `control/residual_rl/{controller,policy}.py`; `training/{env,sac}.py`; `evaluation/{runner,metrics,statistics}.py`; `faults/catalog.py`; the driver script; E001–E003 manifests.

**Authority order:** (1) this file → workflow, phases, integrity; (2) `RESEARCH_PROTOCOL_V3.md` (drafted P2, frozen P10) → methodology; (3) `CONTROL_ARCHITECTURE.md` + v3 addendum → architecture; (4) configs → parameters.

**Conflicts:** never silently choose. State the conflict, implications and proposed resolution; record as a numbered decision in `DECISIONS.md` **before** proceeding.

**ID discipline:** decisions `D-20…`, experiments `E-30…`, claims `C-24…`, questions next free `Q-xx`. Register an experiment **before** using its numbers. A number may be quoted only if its registry row is `VALID`/`PARTIAL` with caveats. Dev runs are labelled `DEV` and never become confirmatory evidence.

---

## 6. Integrity rules (mandatory)

1. **Test-lock.** The `test` region of the fault space (P4) is inaccessible to development. `FaultSpace.sample(region="test")` raises unless **all** hold: (a) git tag `v3-protocol-freeze` exists and protocol/analysis-plan hashes match the sealed manifest; (b) the candidate set (arm names + policy checkpoint SHA-256 + config hashes) is registered and frozen; (c) clean working tree; (d) researcher-created `docs/research/TEST_UNLOCK.json` references (a)–(c). Every unlock is appended to `docs/research/TEST_ACCESS_LOG.md`. **Each frozen candidate set may touch the test region once.** A sealed `test_reserve` region exists solely for one corrective re-run after a documented bug, via a protocol amendment.
2. **Clean-tree rule.** Registry-producing runs refuse to start on a dirty tree (`--allow-dirty` for dev only ⇒ outputs labelled `DEV`).
3. **Pre-registration before data.** Hypotheses and primary endpoints are drafted and hashed in P2 (before any v3 training), and fully frozen in P10. `scripts/analyze_v3_confirmatory.py` must exist, be unit-tested on synthetic and dev data, and be hashed into the freeze before test access. Amendments → `PROTOCOL_AMENDMENTS.md` (date, reason), reported as deviations.
4. **No oracle circularity.** Feasibility labels computed independently of any controller trajectory (P3). Deployed arms must not read `h_true` or any truth state; extend the v2 zero-oracle-leakage test to every new arm.
5. **Fairness.** Same plant/fault/sensor realisation per paired comparison; same estimator and `cap_alloc` where applicable; **same tuning budget** (configurations × seeds) per arm, tuned on train/val only; privileged information (oracle capability, privileged critic, truth state) is labelled in the arm name and excluded from "deployable" comparisons.
6. **Theory honesty.** No theorem without derivation + numerical check. Otherwise `THEORY_STATUS: CONJECTURE` with the exact gap. `C-12` remains **FORBIDDEN** until the researcher/advisor signs off a specific conditional statement.
7. **Citations.** Never fabricate references. Locate and verify real sources for AFTC, RTA/CBF, residual-RL and related work; record full bibliographic details (DOI) in `docs/research/REFERENCES_V3.md`; mark anything unverifiable `UNVERIFIED`.
8. **Backward compatibility.** Default v3 config ⇒ bit-identical A3/A7 episodes vs stored v2 results on a regression set (`S0_nominal_test` seed 100 + two more chosen in P0). New features behind config flags.
9. **Report everything.** Failed episodes, crashes, resets, boundary/infeasible cases and negative results are kept and reported. No cherry-picking.
10. **Small steps.** One milestone at a time; tests after every meaningful change; no destructive operations, history rewrites, pushes or external publication without explicit approval.

---

## 7. Hypotheses and primary endpoints (draft in P2, frozen in P10)

P2 may sharpen wording/margins but must not silently drop any hypothesis.

| ID | Hypothesis | Primary endpoint & test (draft) | Family |
|---|---|---|---|
| **H1 — Safety superiority** | `A10_ccr_v3` has lower controllable-LoC probability than `A4` (ungated), `A6` (oracle-gated) and `A9_rl_rta` (RL + RTA/CBF). | Per-fault-sample binary LoC paired on identical samples; risk difference with Newcombe/exact CI; exact McNemar (one-sided); Clopper–Pearson per arm. | F1 |
| **H2 — Non-inferiority** | `A10` is non-inferior to `A3` and `A8_aftc` on pointing and recovery. | Log-ratio of steady RMS (candidate margin: upper CI of ratio ≤ 1.25) and recovery time (candidate margin: +2 s); two-stage cluster bootstrap one-sided CI; also p95 and CVaR₁₀ of RMS. Margins justified vs 2° envelope and sensor noise floor, then frozen. | F1 |
| **H3 — Residual contribution** | RL adds value over `A7Z_zero_residual` (same backbone/gate/supervisor) in pre-declared regimes (additive bias/stiction, partial effectiveness, combined faults, model mismatch) and does not degrade nominal. | Two-sided paired test per regime stratum with practical margin; **report whichever sign occurs**. | F2 |
| **H4 — Bounded influence** | Gated residual influence is bounded as predicted by P6. | (i) Fraction of runs within the theorem's validity domain with ultimate error ≤ predicted bound (must be 100 %; any violation = bug in theory/assumptions); (ii) max‖x_gated − x_zero‖ over matched runs ≤ γ(ε); bound tightness ratio. | F3 |
| **H5 — Infeasibility handling** | Supervisor detects physical authority loss with bounded latency and low false-alarm rate, incl. near the boundary. | Detection latency (oracle-infeasibility onset → M3 latch); false-alarm rate (M3 on oracle-controllable samples) with CP upper bound; ROC/AUC of latch vs feasibility margin on the boundary band. | F3 |
| **H6 — Generalization** | `A10` retains H1/H2 properties on OOD region and degrades gracefully (no LoC on controllable samples) on stress region. | ID vs OOD vs stress stratified LoC (CP bounds), RMS ratio, recovery; degradation ratio OOD/ID with CI. | F2 |
| **H7 — Mechanism (need/trust/capability/supervisor)** | Each of `rho`, `alpha`, `G`, supervisor contributes measurably (practically meaningful) to safety or performance. | Paired ablations vs `A10` on the confirmatory set; practical margin; LoC CP bounds. | F3 |
| **H8 — Sim-to-sim transfer** (secondary) | RL/CCR arms keep performance in Basilisk and under implementability perturbations. | Fast-vs-Basilisk degradation ratio per metric on a frozen subset; sweep tables. | Secondary |

**Sample-size rule (binding).** "LoC ≤ 1 % at 95 % with zero failures" requires ≥ **299 independent controllable fault samples per arm** (rule of three). Plan ≥ 300 per region for ID and OOD (≥ 1,000 stratified preferred if compute allows). Independence = distinct fault samples, not repeated seeds of the same fault. Training seeds are nested replicates (§10).

---

## 8. Arm matrix (final names fixed in P5; keep the main table ≈ 6–7 arms)

All arms use the same plant, sensors, MEKF, capability estimator and `cap_alloc` unless the arm definition says otherwise.

| Arm | Definition | Role | Table |
|---|---|---|---|
| `A3_strong_classical` | v2, unchanged. | Strong in-house classical reference | Main |
| `A8_aftc` | **Published adaptive FTC** (e.g., adaptive sliding-mode or adaptive backstepping with Lyapunov-based effectiveness/bias estimation for RW-actuated rigid spacecraft). Locate a real, well-cited source; implement faithfully; document deviations; tune with the **same budget as A3** on train/val only. | External classical FTC baseline | Main |
| `A7Z_zero_residual` | Final backbone + gate + supervisor with `tau_rl ≡ 0`. | Isolates RL contribution (W2/W13) | Main |
| `A4_unstructured_rl` | v2 arm retrained under v3 protocol. | Ungated RL | Main |
| `A9_rl_rta` | Same SAC policy class, no capability gate, filtered by a **run-time-assurance / CBF-QP safety filter** with the same backup (backbone). Safe set from backbone Lyapunov sublevel set (from P6) and/or attitude-rate-momentum bounds; minimum-norm modification under torque box; log intervention rate. Cite source (Simplex / CBF-QP literature, verified). | Standard "safe RL" alternative | Main |
| `A10_ccr_v3` | **Pre-specified final method:** ESO backbone + capability gate (`rho·alpha·G`) + supervisor + SAC residual trained under the selected training mode (see below), deployed behind the full noisy gate. | Proposed method | Main |
| `A6_rl_oracle_gate` | v2 arm retrained; privileged (oracle capability). | Privileged upper reference (labelled, non-deployable) | Main or appendix |
| `A7R_random_residual` | Same as A7Z, residual = bounded random within `action_scale`, through full gate. | Shows the gate, not the policy, bounds influence | Appendix (+ H4) |
| Ablations | `A10-no_rho`, `A10-no_alpha`, `A10-no_G`, `A10-no_supervisor`, `A10-geom_G`, `A10-lqr_backbone` (isolates ESO), `A10-noise_trained` | H7 mechanism evidence | Appendix |

**A10 training-mode selection (fixes W8/W14).** Screen, on **val** only, two pre-declared variants:
- `A10a_clean_obs`: actor and critic trained on clean state (what v2 likely did — confirm in P0); deployed on MEKF estimates behind the gate.
- `A10b_asym_critic`: actor sees only onboard-available (noisy/estimated) observations; critic sees clean/truth state (asymmetric actor-critic; privileged *training* information, labelled).
Selection rule (declared in P2 before screening): lowest val controllable-LoC, then best val log-RMS ratio vs `A7Z`, then lower seed variance; ties ⇒ `A10b` (deployment-consistent). The non-selected variant is reported as an appendix ablation.

**Required tests:** zero-residual ≡ backbone bit-identically when the gate is inactive; random residual never exceeds the gate bound; RTA never increases barrier violation relative to its backup; no deployed arm reads `h_true`/truth state; asymmetric training never leaks privileged inputs into the exported actor.

---

## 9. Phases, deliverables and exit gates

Each phase ends with `docs/agent_reports/V3_PHASE_<N>_REPORT.md` (format §13) and a `PROGRESS_LOG.md` entry. Run `ruff`, `mypy` (as configured) and the full pytest suite at the end of every phase; the v2 baseline (`47 passed, 2 skipped`) must never regress.

### V3-P0 — Audit, freeze v2, scaffold v3
- Record `git status`, branch, commit; tag current master `v2-final` (no history rewrite; never touch uncommitted user work — ask first).
- Create `codes/v3/` as a copy of `codes/v2/` (code, configs, tests, docs); bump to `adcs-rl` 0.2.0; `codes/v2/` immutable.
- Run v2 suites (main + `.venv_bsk`). Reproduce ≥ 3 stored E003 episodes bit-for-bit. Record versions/hashes and available compute (CPU cores, RAM, GPU).
- Resolve: wheel-count discrepancy; "clean-trained" semantics (W14); verify every claim in §2–§3 against files with file/line evidence; list wrong ones.
- **Reclassify v2 evidence (propose; researcher confirms):** E003 → "design-informing; test scenarios previously touched by E001/E002"; downgrade affected claims (at minimum `C-09`, `C-13`, `C-19`, `C-20`, `C-22`) to `PARTIAL` with the leakage caveat; keep numbers, change wording. Record as `D-20`.
- Deliver `codes/v3/docs/V3_AUDIT.md`: repo map; v1 summary; v2 architecture reconstructed from source (backbone, RL algorithm, observation/action interface and units, residual scaling, need/trust computation, capability estimation, allocator, supervisor, reward, fault handling, training/eval protocol); verified v2 results with source artifacts; test status; tech debt & potential bugs; reusable / needs-versioned-change / missing components; risk list.

**Exit gate:** v3 scaffold installs; all v2 tests pass in v3; determinism check passes; audit and `D-20` written. **→ HITL gate #0 (light): researcher confirms reclassification.**

### V3-P1 — RL-contribution diagnostic (DEV, cheap, early)
Purpose: decide the narrative branch early (§1.3) and expose design issues before expensive work.
- Implement `A7Z_zero_residual` and `A7R_random_residual` (config flags, no other change).
- Run on the existing v2 scenario suite (`S0..S8`, **dev use only**, new dev seeds — not 100–109) with the existing E003 policies: `A3`, `A7_ccr_v2_eso`, `A7Z` (ESO backbone), `A7Z` (LQR backbone), `A7_ccr_v2_full`, `Abl_A7_clean_trained`, `A7R`.
- Report: per-scenario A7 vs A7Z differences (mean, median, p95, LoC), residual magnitude/direction statistics, how often `rho·alpha` is non-negligible, gate/supervisor activation, and whether `A7Z_eso` ≈ `A3` (i.e., whether gate/supervisor alone change anything).
- Write a short diagnosis: where (if anywhere) the residual helps; hypotheses for why authority hurts (policy quality, training distribution, observation set, reward, action scale).
- Register as `E-30` (`DEV`). Record provisional branch as a decision.

**Exit gate:** diagnostic report; provisional narrative branch recorded; list of dev-phase design changes worth trying (if Branch B/C), each with a falsifiable expectation.

### V3-P2 — Protocol draft and early pre-registration
Write `codes/v3/RESEARCH_PROTOCOL_V3.md` (draft v0, hashed and committed **before any v3 training**): hypotheses (§7); primary/secondary/exploratory endpoints; success/LoC/recovery definitions (reuse `SuccessCriteria` unless a recorded decision changes them); practical-significance margins with justification (2° envelope, sensor noise floor, v2 seed variability); arm list and fairness rules; A10 selection rule; tuning budgets; seed ranges (dev / val / confirmatory disjoint; never reuse 100–109); sample sizes; statistical plan (§10) with **pre-declared Holm families F1–F3**; stopping/exclusion rules (ideally none; boundary samples handled per P3); deviation policy; compute budget.
Placeholders allowed only for items that depend on P3/P4 (oracle thresholds, region bounds); they must be filled before P10 and their later values must not be chosen using test data.

**Exit gate:** draft protocol committed with hash; researcher acknowledgement recorded. **→ HITL gate #1.**

### V3-P3 — Trajectory-independent physical feasibility oracle (fixes W3/W3b)
Deliver `src/adcs/evaluation/feasibility.py`:
1. **Analytic authority margin** `m(f)` for fault sample `f` (signed; > 0 controllable): remaining wheel torque polytope under effectiveness/lock/stuck-torque/bias; MTQ torque restricted to ⟂ **B** along the orbit (from the orbit/IGRF model, not the controller trajectory); vs required torque (disturbances + stuck torque + bias + bounded gyroscopic terms over the success envelope). Plus a **momentum-budget term** (accumulated disturbance/stuck-torque impulse vs wheel momentum capacity + MTQ unloading capability over the horizon). Plus time-averaged controllability rank.
2. **Best-case trajectory-optimisation check** (finite-horizon LP/QP/SQP or direct collocation under the *true* fault, actuator box and momentum limits): can *any* admissible control bring the state into the success envelope by the recovery deadline? Run on a stratified subset to validate the analytic margin; report agreement/confusion.
3. **Labels:** `controllable` / `boundary` (|m| within a justified band) / `infeasible`. **No controller trajectory used.** Boundary samples excluded from binary endpoints and analysed separately (H5).
4. Validate on `S0..S8` (expect S2, S3 infeasible), confusion table vs v2 heuristic, threshold-sensitivity table.
5. Instrument the runner: per-episode M3 latch time, oracle margin trace (evaluation-only, never visible to controllers), intervention counts, residual-influence statistics.

**Exit gate:** tests (known-feasible, known-infeasible, boundary monotonicity in severity, no controller dependence); validation report; sensitivity table.

### V3-P4 — Parameterised fault space, region splits and test-lock (fixes W1/W15)
Deliver `src/adcs/faults/space.py`:
- `FaultSpace` with typed dimensions, bounds and distributions; deterministic sampling by `(seed, method ∈ {random, sobol, lhs})`; stable `fault_sample_id` hashes; export to `ScenarioSpec`/`FaultEvent` (reuse `FaultInjector`; extend fault types only if necessary, tested and physically justified).
- **Initial dimension set** (audit physical plausibility & units against the spacecraft config; refine and justify in P2/P4): faulted wheel index; effectiveness ∈ [0.10, 1.0]; additive torque bias ∈ ±0.04 N·m; Coulomb/stiction ∈ [0, 0.02] N·m; stuck torque ∈ [0, 0.05] N·m; lock (bool); onset ∈ [10, 60] s; ramp ∈ [0, 30] s (abrupt vs incipient); duration (persistent / windowed / intermittent); MTQ effectiveness/dropout; star-tracker dropout ∈ [0, 60] s; ST glitch; gyro bias/noise spike; inertia mismatch ±30 %; residual dipole; RW lag scale; initial attitude error ∈ [10°, 60°]; initial wheel momentum; fault count 1–3 simultaneous; fault transitions (fault removal / second fault).
- **Region partition by region, not by episode:** `train` (inner ranges), `val` (adjacent/interleaved), `test` split into **`test_ID`** (held-out realisations from the training distribution) and **`test_OOD`** (outer severity band, held-out wheel index, held-out onset window, held-out multi-fault combinations, larger inertia mismatch), **`stress`** (extreme-but-physically-defensible; characterises limits, not routine robustness), `test_reserve` (sealed). Document and plot the region map. `S0..S8` remain named dev anchors only.
- Test-lock per §6.1, with tests: access without unlock raises; unlock requires tag + clean tree + registered candidates; second access by same candidate set raises; every access logged.
- Report the oracle label distribution per region (controllable/boundary/infeasible) so sample sizes meet §7.

**Exit gate:** deterministic sampling tests; region-disjointness test; test-lock tests; region-map doc; label distribution table.

### V3-P5 — Arms, controls and stronger baselines (fixes W2/W9)
Implement every arm in §8 behind config flags using the same estimator, `cap_alloc`, observation set and tuning budget.
- `A8_aftc`: literature search → choose one well-cited adaptive FTC for RW-actuated rigid spacecraft with effectiveness/bias faults; document the source, equations, mapping to this plant, deviations (e.g., saturation handling, discretisation at 5 Hz), and tuning budget. Verify on dev samples that it is competently tuned (not a strawman): report its nominal and faulted performance vs A3.
- `A9_rl_rta`: implement a minimum-norm CBF-QP (or Simplex switching) filter on the proposed residual with backup = backbone; verified source; log intervention rate; feed the safe set from P6 when available (provisional set allowed, updated after P6 before training).
- Tests from §8. Fairness checklist (tuning budgets table) in the report.

**Exit gate:** all arms run on dev samples; fairness checklist signed; zero-leakage tests pass.

### V3-P6 — Bounded-influence theory (fixes W16) — HITL gate #2
Deliver `docs/THEORY_BOUNDED_INFLUENCE.md` and `scripts/verify_bounded_influence.py`.
1. Derive for the **actual backbone law** in code (LQR/ESO, gain schedule, `cap_alloc`), not an idealised one.
2. State plant (rigid body + RW, attitude-error parameterisation, quaternion double-cover/unwinding handling), backbone, gate bound `‖τ_rl,gated‖ ≤ ε_g`, and assumptions: **A1** bounded external disturbance; **A2** effectiveness-mismatch bound from RLS (checked empirically vs RLS confidence); **A3** saturation handled via margin or explicit analysis of `cap_alloc` box limits; **A4** bounded MEKF estimation error; **A5** sampled-data effects (5 Hz control / 100 Hz plant); **A6** ESO convergence/bounded observer error.
3. **Target statement:** under A1–A6, trajectories starting in Ω_c remain in Ω_c and satisfy `limsup ‖e(t)‖ ≤ b(ε_eff, d̄, δ_h, …)`, where `b` recovers the backbone result at `ε = 0`; in `M3` the residual is zero so the loop reduces to the backbone. Expect a **local/practical (ISS-type) result**, not global. Consider a state-dependent effective bound `ε_eff = ‖rho·alpha·G‖·ε_g` in addition to the worst case.
4. **Theory-informed residual budget (design decision, before P8 training):** if the bound at `ε_g = 0.06 N·m` is vacuous (e.g., Ω_c empty or `b` > success envelope), compute the largest `ε_g` giving a non-vacuous bound that keeps the success envelope, and propose it as the v3 clamp. Record as a decision; this is applied to **all** gated arms before training and is a legitimate pre-freeze design change.
5. **Numerical verification (mandatory, on actual code):** sampled Lyapunov-decrease checks; adversarial residuals at the gate bound (constant, sinusoidal, bang-bang, worst-direction via optimisation) vs predicted bound; paired residual-influence test vs zero-residual; bound-tightness ratio.
6. **Honesty gate:** if the bound is vacuous, needs indefensible assumptions or fails numerically ⇒ `THEORY_STATUS: CONJECTURE`, exact gap documented; empirical claim labelled "bounded influence by construction, empirically verified". Never write "guarantee", "proof of safety", "certified" without researcher-approved wording.
7. Provide the Lyapunov sublevel set to `A9_rl_rta` (theory/baseline consistency).

**Exit gate:** derivation reviewed by researcher/advisor (recorded); verification passes on dev data; claim wording drafted for `C-24+`. **→ HITL gate #2.**

### V3-P7 — Falsification engine (adversarial & rare-event verification)
Deliver `src/adcs/evaluation/falsification/` and `scripts/run_falsification.py`:
- Objective: find fault samples maximising failure severity (peak/steady error, LoC indicator, recovery time) **restricted to oracle-controllable samples** (P3).
- Searchers: random/Sobol baseline (required); CMA-ES or Optuna-TPE/Bayesian optimisation (required); subset simulation or importance sampling for rare-event probability (required for failure-probability estimate; keep simple and validated). Deterministic seeds, resumable, cached by `(fault_sample_id, arm, policy_hash, config_hash)`, parallel.
- Outputs per arm: failure maps over pairs of key dimensions (e.g., effectiveness × bias, onset × severity); **controllable-space coverage** (importance-weighted recovered volume fraction); estimated failure probability with confidence bounds under the declared distribution; replayable worst-case list; failure taxonomy linked to logged signals (gate/trust, estimator error, saturation, supervisor decision).
- **Two strictly separated uses:** *dev-falsification* (train/val) may drive design; *final falsification* of frozen candidates on `test` is part of P11, one-shot.
- Compare searcher efficiency (failures found per 1,000 episodes).

**Exit gate:** engine tests (determinism, resume, coverage estimator on a synthetic known-volume problem, rare-event estimator on a known-probability problem); dev-falsification report on v2 arms showing whether it finds failures the 9 hand-picked scenarios missed.

### V3-P8 — Training upgrade, HP parity and candidate selection (fixes W7/W8/W14)
- **Throughput first:** profile v2 (~48 steps/s); improve via vectorised/parallel envs, update-to-data ratio, device use — **without changing algorithm semantics**; record before/after.
- **Convergence pilot** on val learning curves to choose the step budget (target ≥ 150k unless an earlier plateau is shown); **n_train ≥ 5 floor, 8 target** (8 allows minimum two-sided sign-test p ≈ 0.008).
- **Asymmetric training** cleanly in `training/asymmetric.py`; tests prove the exported actor uses only onboard-available inputs.
- **Training distribution:** train region of the fault space (P4) + nominal, mixture ratio declared in protocol; reward unchanged from v2 unless P1 justified a change (recorded decision, applied to all learned arms).
- **HP parity:** identical search budget (configurations × seeds) for `A4`, `A6`, `A9`, `A10a`, `A10b`; tuned on val only; budget table in report.
- **Candidate selection** using the pre-declared rule (§8) on val; select ≤ 2–3 finalists; never on one lucky seed.
- Save per policy: config, seed, normalisation state, curves, reward components, SHA-256, git commit (clean tree). Resume must not silently change RNG state or config.
- Produce a compute plan for the full matrix; **researcher approval if > ~48 compute-hours** (HITL gate #3).

**Exit gate:** convergence evidence; parity table; selected A10 variant recorded as decision; one arm reproducibly trained end-to-end from a clean checkout.

### V3-P9 — Implementability and sim-to-sim evidence (fixes W10)
- Export policies to NPZ; run RL/CCR arms in **Basilisk 2.12.2** (`.venv_bsk`; controller code Basilisk-free, exchange via files) on a frozen **val/dev** subset: bias/stiction, combined faults, and worst cases from dev-falsification.
- Robustness sweeps (fast backend, then Basilisk subset): actuator lag scale; 1–2 step control delay; sensor quantisation; sensor bias; float32 and int8 policy inference.
- Report fast-vs-Basilisk degradation ratios (H8) and sweep tables. **No HIL/embedded claims.**

**Exit gate:** Basilisk RL/CCR runs reproducible; sweep tables; limitations stated.

### V3-P10 — Protocol freeze — HITL gate #4
- Fill all protocol placeholders (oracle thresholds, region bounds, margins, sample sizes, families) using only train/val/dev information; diff vs P2 draft recorded as amendments with reasons.
- Finalise and unit-test `scripts/analyze_v3_confirmatory.py` on synthetic data with known effects (type-I/II sanity) and on dev data; it must produce every table/figure in the final report from raw CSVs.
- Freeze candidates (arm names, checkpoint SHA-256, config hashes) in a sealed manifest (SHA-256 of protocol, analysis script, configs, fault-space spec, `SuccessCriteria`, oracle spec).
- Researcher approves ⇒ tag `v3-protocol-freeze` ⇒ researcher creates `TEST_UNLOCK.json`.

**Exit gate:** sign-off in `DECISIONS.md`; tag created; manifest sealed; clean tree.

### V3-P11 — One-shot pre-registered confirmatory evaluation
Preconditions (all must hold, else **STOP**): P0–P10 gates met; candidates frozen and hashed; clean tree; tag present; analysis-script hash matches; `TEST_UNLOCK.json` present.
- Draw confirmatory samples from `test_ID`, `test_OOD`, `stress` (≥ 300 controllable samples per region for ID and OOD; stratified; boundary and infeasible samples tracked separately for H5); run every registered arm on identical samples; learned arms with all `n_train` policies.
- Run **final falsification** of frozen candidates on the test region.
- Run `analyze_v3_confirmatory.py` **unchanged**. Report every pre-registered endpoint, including negative ones. Deviations → `PROTOCOL_AMENDMENTS.md`.
- Register as `E-3x` with manifest (commit, hashes, seeds, versions, config hash, wall time), raw per-episode CSV, failure categories, analysis CSVs. Record final narrative branch (§1.3).

**Exit gate:** registry entry `VALID` (or `PARTIAL` with caveats); analysis reproducible from raw data by one command.

### V3-P12 — Report, paper and thesis package
- `docs/FINAL_RESEARCH_REPORT_V3.md`: narrative leads with the thesis claim (§1.1) and the branch outcome, not RMS rankings. **Main table ≈ 6–7 arms** (`A3`, `A8_aftc`, `A7Z`, `A4`, `A9_rl_rta`, `A10`, optionally `A6` labelled privileged); ablations in one appendix table.
- **Required figures:** architecture diagram; fault-region map; feasibility oracle validation (analytic vs trajectory-optimisation); learning curves with seed bands; performance profiles / IQM with CIs; per-arm failure maps; coverage & failure-probability with CIs; ID/OOD/stress degradation; bound-vs-observed (theory) and residual-influence plot; infeasibility latency/false-alarm/boundary ROC; RTA intervention rate; fast-vs-Basilisk degradation; one or two time-series case studies (worst case and typical) with gate/trust/supervisor signals.
- Update `CLAIMS_TABLE.md` (`C-24+`), `EXPERIMENT_REGISTRY.md`, `OPEN_QUESTIONS.md`, `PROGRESS_LOG.md`, `DECISIONS.md`; mark v2 claims per D-20.
- `docs/PAPER_OUTLINE_V3.md` + `docs/paper/` draft (LaTeX or Markdown): Abstract; Introduction (problem, gap, contributions C1–C5); Related work (residual RL for attitude control, adaptive FTC, safe RL / RTA / CBF, verification/falsification — **verified references only**); Problem formulation (plant, faults, feasibility); Method (CCR v3); Theory (P6, with status); Verification methodology (oracle, fault space, falsification, pre-registration); Results; Discussion (when RL helps, when it does not, limitations); Conclusion. Candidate venues (verify current scope/quartile before submission): IEEE TAES, Aerospace Science and Technology, Acta Astronautica, Advances in Space Research, JGCD.
- `docs/THESIS_CHAPTER_MAP_V3.md`: maps Ch. 1 Introduction, Ch. 2 Background & literature, Ch. 3 Spacecraft model, faults & feasibility, Ch. 4 CCR architecture (v1→v2→v3 evolution, including lessons from v2 audit), Ch. 5 Theory, Ch. 6 Experimental methodology & results, Ch. 7 Verification, transfer & implementability, Ch. 8 Conclusions & future work (graceful degradation, HIL) — each section linked to source artifacts.
- Reproducibility package: manifests, hashes, environment lock, one-command re-analysis and figure regeneration; AI-assistance disclosure note in repo docs.

**Exit gate:** report, paper draft and claims table consistent with the registry; every number traceable to a `VALID`/`PARTIAL` row; figures regenerated from raw data by script.

---

## 10. Statistics rules (draft for P2, frozen in P10)

- **Unit of analysis:** the *fault sample* (cluster). Learned arms: summarise outcomes across `n_train` policies **per fault sample** for paired tests, **and** report per-training-seed analysis (seeds are the unit for policy-variance/reproducibility claims). CIs via two-stage (fault-sample × training-seed) cluster bootstrap.
- **Binary LoC:** paired exact McNemar; risk difference with Newcombe/exact CI; single-arm Clopper–Pearson. Zero-event claims always quote the 95 % upper bound.
- **Continuous endpoints:** log-ratio of RMS for non-inferiority; paired Wilcoxon only as robustness check; report median, IQM, p90/p95, CVaR₁₀, IQR — never mean alone; analyse mean–median discrepancies and the high-error tail.
- **Recovery time:** censored at the deadline; Kaplan–Meier / restricted mean survival time.
- **Multiplicity:** families F1 (H1, H2), F2 (H3 strata, H6), F3 (H4, H5, H7); step-down Holm within family; membership frozen.
- **Practical significance:** every comparison states its practical margin (relative to the 2° envelope and sensor noise floor); differences below margin are "not practically meaningful" regardless of p-value.
- **RL reporting:** IQM with stratified bootstrap CIs over seeds, performance profiles, learning curves; never compare returns across different reward functions.
- **Seeds:** dev, val, confirmatory ranges disjoint and declared; do not reuse 100–109.
- **Failure taxonomy:** every LoC or severe episode categorised (estimator failure, gate/trust misjudgement, saturation, supervisor false negative/positive, policy action, backbone limitation, oracle mislabel) with linked logs.

---

## 11. Metrics (definitions fixed by `SuccessCriteria` unless a recorded decision changes them)

Attitude error RMS (steady-state window defined in protocol) and median; p90/p95, CVaR₁₀, worst case (interpreted carefully); recovery success probability and time (2° / 0.015 rad/s sustained 5 s, deadline 80 s); LoC rate (steady RMS > 8° or post-recovery peak > 25°) on oracle-controllable samples only; infeasibility detection latency, false-alarm rate, ROC on boundary band; actuator torque-time effort, saturation fraction; wheel momentum and saturation events; residual magnitude, `rho`, `alpha`, `G` statistics, supervisor mode occupancy, RTA intervention rate; ID/OOD/stress and fault-type breakdowns; host CPU time (labelled "desktop-Python host feasibility").

---

## 12. Technical notes the agent must respect

- **Control law & gate:** `tau_cmd = tau_classical + rho·alpha·G·tau_rl`; gated residual hard-clamped (0.06 N·m in v2, possibly revised by P6 decision) *before* allocation; residual then passes through `cap_alloc` and true effectiveness — theory must account for estimated-vs-true effectiveness mismatch.
- **Supervisor:** `M3` forces `alpha = 0` and zero residual immediately; re-entry via `M4`. Keep semantics; *measure* them.
- **UNKNOWN health:** conservative, consistent with v2; never silently compensate for unknown health.
- **Reset order & actuator-health state:** audit v2 reset-related lessons; test reset determinism for every arm.
- **Logging levels:** configurable (summary / diagnostic / full trace) so large campaigns remain fast; diagnostic logs include classical command, raw RL action, need, trust, G, effective authority, capability estimates, supervisor state & reason, allocated command, saturation, faults, oracle margin (eval-only), errors.
- **Units/frames/quaternions:** unchanged from v2; stop and investigate ambiguity.
- **Platform:** Windows 11 primary, Basilisk in `.venv_bsk` (3.11); keep paths and multiprocessing portable.

---

## 13. Human-in-the-loop gates, reporting format, session responses

**Stop and wait for researcher sign-off at:**
- **#0** end of P0 (evidence reclassification `D-20`);
- **#1** end of P2 (protocol draft hash);
- **#2** end of P6 (theory review, residual-budget decision);
- **#3** P8 compute plan > ~48 compute-hours;
- **#4** P10 (protocol freeze, tag, `TEST_UNLOCK.json`).

**Phase report** (`docs/agent_reports/V3_PHASE_<N>_REPORT.md`):
1. Status `COMPLETE | PARTIAL | BLOCKED`.
2. What was inspected/implemented.
3. Files created/changed.
4. Exact commands run.
5. Tests and exact pass/fail counts.
6. Results with registry IDs (including neutral/negative).
7. Decisions and deviations (IDs).
8. Risks, blockers, open questions.
9. Decision: proceed / revise / stop.
10. Next phase's bounded task and prerequisites.
Do not mark `COMPLETE` if a required check was not run.

**Every work-session final response** states: what was actually changed; what was actually run; observed results (numbers with paths); what is incomplete/blocked; the exact next action. **No success claims without evidence.**

Maintain a machine-readable manifest (JSON/YAML) per experiment: run ID, commit, clean-tree flag, config hash, seeds, policy hashes, fault-space version, environment, wall time.

---

## 14. Claims discipline (extends `CLAIMS_TABLE.md`)

- Stability wording allowed: *"bounded-influence (practical-stability) property of the gated residual under assumptions A1–A6 (conditional)"*. Forbidden without researcher-approved text: "guarantees", "certified safe", "proven stable" (global), "formally verified".
- "0 failures in n samples" always followed by the 95 % upper bound and the sample definition.
- Statistical significance is never the sole basis of a "benefit" claim; state practical magnitude.
- "Novel" only where the related-work review (verified references) supports it.
- "Generalizes" only for regions actually tested (ID/OOD/stress), with stated ranges.
- No hardware/real-time/flight wording (`C-15` FORBIDDEN).
- Statuses: `SUPPORTED`, `PARTIAL`, `OPEN`, `REFUTED`, `FORBIDDEN`; each claim cites registry rows and caveats.

---

## 15. Compute guidance (plan, then measure and report)

At v2 speed (≈ 48 steps/s): 150k steps ≈ 52 min/policy → 8 seeds × ~6 learned arms (+ HP search) ≈ 40–80 h serial ⇒ **optimise throughput and parallelise first** (P8). Confirmatory: ≈ (ID 300 + OOD 300 + stress ~150) samples × (learned arms × 8 seeds + classical arms) ≈ 25–35k episodes ≈ 4–5 h at 1.9 eps/s (less with parallel workers). Falsification ≈ 5,000 episodes ≈ 45 min per candidate per region. Cache all episode results keyed by `(fault_sample_id, arm, policy_hash, config_hash)`.

---

## 16. Repository layout (additions to the v2 tree)

```text
codes/v3/
  AGENT_MISSION.md                  # this file
  RESEARCH_PROTOCOL_V3.md           # draft P2, frozen P10
  PROTOCOL_AMENDMENTS.md
  CONTROL_ARCHITECTURE.md           # + v3 addendum (A7Z, A8, A9, A10, asymmetric training, residual budget)
  configs/ccr_v3*.yaml              # versioned, commented, validated
  src/adcs/
    faults/space.py                 # FaultSpace, regions, test-lock
    evaluation/feasibility.py       # P3 oracle
    evaluation/falsification/       # P7
    control/classical/aftc.py       # A8
    control/safety/rta.py           # A9 filter
    training/asymmetric.py          # privileged critic
  scripts/
    run_v3_diagnostic.py            # P1
    run_v3_experiments.py
    run_falsification.py
    verify_bounded_influence.py
    analyze_v3_confirmatory.py      # pre-registered analysis
    make_v3_figures.py              # all figures from raw data
    unlock_test.py                  # researcher-run
  tests/{feasibility,faultspace,integrity,arms,rta,theory,falsification,training,regression}/
  experiments/E03x_*/               # manifests, raw CSVs, analysis, figures
  docs/
    V3_AUDIT.md
    THEORY_BOUNDED_INFLUENCE.md
    FINAL_RESEARCH_REPORT_V3.md
    PAPER_OUTLINE_V3.md
    THESIS_CHAPTER_MAP_V3.md
    paper/
    agent_reports/V3_PHASE_*_REPORT.md
docs/research/{TEST_ACCESS_LOG.md,TEST_UNLOCK.json,REFERENCES_V3.md}
```

Follow the actual repository structure where it differs; record deviations as decisions.

---

## 17. Risk register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| RL adds nothing over `A7Z` (Branch B) | Medium–High | High | Detect in P1; dev-phase improvements on train/val; Branch B narrative still publishable via C2–C5 |
| Bound vacuous at 0.06 N·m | High | Medium | P6 theory-informed residual budget; else `CONJECTURE` with empirical bounded-influence evidence |
| AFTC baseline poorly reproduced (strawman accusation) | Medium | High | Faithful implementation, equal tuning budget, report sanity performance, document deviations |
| Too few controllable samples after oracle labelling | Medium | High | Check label distribution in P4; stratify; increase samples before freeze |
| Compute overrun | Medium | Medium | Throughput work first; HITL #3; cache; trim seeds to 5 floor only with recorded decision |
| Oracle disagrees with trajectory optimisation | Medium | Medium | Boundary band; report confusion; use the conservative label |
| Test-region contamination | Low | Critical | Test-lock code + clean-tree + one-shot rule; `test_reserve` |
| Basilisk RL integration problems | Medium | Low | Secondary endpoint; subset only; document limitations |
| Scope creep / architecture inflation | Medium | High | §4 out-of-scope list; every task must serve §1.1 |

---

## 18. Definition of done

v3 is successful when it produces a **scientifically defensible, reproducible answer** to H1–H8 on held-out fault regions, with: a frozen protocol, one-shot confirmatory data, honest narrative branch, theory status stated, failure probabilities with confidence bounds, external baselines competently implemented, and a paper draft + thesis chapter map whose every number traces to a registry row. A more complex controller that is not measurably or mechanistically better is **not** success; a rigorously analysed neutral or negative result **is**.

**Priority order:** scientific validity → reproducibility → clear contribution → performance. Never architecture size, cherry-picking or a predetermined positive result.

---

## 19. Mission start instruction

Start with **V3-P0 only.** Do not generate a large codebase in one pass. Audit the actual repository and environment, verify every statement in §2–§3 with file/line evidence, resolve the wheel-count and "clean-trained" questions, create the v3 scaffold, prove v2 behaviour is reproducible, write `docs/V3_AUDIT.md` and the `D-20` proposal, then stop at HITL gate #0. Next, run the P1 diagnostic — it is cheap and it decides the paper's narrative. Proceed phase by phase, stopping at every HITL gate. Preserve all user work. The repository — not this document — is the source of truth; tell the researcher whenever they disagree.
