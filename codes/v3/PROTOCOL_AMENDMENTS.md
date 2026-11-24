# PROTOCOL_AMENDMENTS.md — Formal Amendment & Placeholder Log (`RESEARCH_PROTOCOL_V3.md`)

Chronological, append-only record of all pre-freeze placeholder completions, refinements, and post-freeze deviations affecting [`RESEARCH_PROTOCOL_V3.md`](RESEARCH_PROTOCOL_V3.md) per [`AGENT_MISSION.md`](AGENT_MISSION.md) §6.3 and §9 (`V3-P2`, `V3-P10`).

---

## Amendment Log

| ID | Date | Phase | Type | Reason & Summary of Change | Protocol SHA-256 Before | Protocol SHA-256 After |
|---|---|---|---|---|---|---|
| **AMEND-00** | `2026-11-24` | `V3-P2` | **Initial Pre-Registration (`DRAFT v0`)** | Created [`RESEARCH_PROTOCOL_V3.md`](RESEARCH_PROTOCOL_V3.md) prior to any v3 RL training, HP tuning, or confirmatory runs: formal hypotheses `H1–H8`, frozen Holm families `F1 (m=5) / F2 (m=10) / F3 (m=10)` + deterministic `H4`, frozen `SuccessCriteria` + `T_ep = 160.0 s` `v3` `FaultSpace` window rule, noise-floor-regularized log-RMS ratio (`delta_floor = 0.05°`) & practical margins, equal HP budgets, lexicographic `A10a/A10b` selection rule, disjoint seed ranges (`100..109` permanently quarantined; `90001..90008` training; `10000..49999` locked), sample sizes (`>= 300` controllable ID/OOD per rule of three), cluster bootstrap & `RMST(80 s)` plan, and compute gate (`HITL #3` if P8 `> ~48 h`). | *(none — initial creation)* | `a11abc959494f7092d881948688257bcc9ee988a8d637ba931979558a84d2972` |

---

## Pre-Freeze Allowed Placeholders Status (`§1.3` — Never Filled From `test_*` Data)

| Placeholder Tag | Target Phase | Status | Filling Evidence / Decision |
|---|---|---|---|
| `[PLACEHOLDER — P3_ORACLE_BAND]` | `V3-P3` | `OPEN` | Signed authority margin band `delta_b`, momentum-budget thresholds, and trajectory-optimization concordance (`src/adcs/evaluation/feasibility.py`) |
| `[PLACEHOLDER — P4_REGION_BOUNDS]` | `V3-P4` | `OPEN` | Exact numerical sub-intervals (`train / val / test_ID / test_OOD / stress / test_reserve`) and per-region oracle label counts verifying `N >= 300` controllable ID/OOD (`src/adcs/faults/space.py`) |
| `[PLACEHOLDER — P6_RESIDUAL_BUDGET_AND_LYAPUNOV]` | `V3-P6` | `OPEN` | Bounded-influence validity domain `Omega_c`, analytical bound `b(eps_eff, ...)`, residual clamp `eps_g <= 0.06 N·m`, and Lyapunov sublevel set for `A9_rl_rta` (`HITL #2`) |
| `[PLACEHOLDER — P8_FROZEN_CANDIDATES]` | `V3-P8` / `V3-P10` | `OPEN` | `val`-selected `A10` mode (`A10a` vs `A10b`), final SAC step budget & `n_train`, uniform HP configs, and frozen SHA-256 checkpoint/script/config manifest (`v3-protocol-freeze`) |
