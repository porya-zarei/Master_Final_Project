# PROTOCOL_AMENDMENTS.md — Formal Amendment & Placeholder Log (`RESEARCH_PROTOCOL_V3.md`)

Chronological, append-only record of all pre-freeze placeholder completions, refinements, and post-freeze deviations affecting [`RESEARCH_PROTOCOL_V3.md`](RESEARCH_PROTOCOL_V3.md) per [`AGENT_MISSION.md`](AGENT_MISSION.md) §6.3 and §9 (`V3-P2`, `V3-P10`).

---

## Amendment Log

| ID | Date | Phase | Type | Reason & Summary of Change | Protocol SHA-256 Before | Protocol SHA-256 After |
|---|---|---|---|---|---|---|
| **AMEND-00** | `2026-11-24` | `V3-P2` | **Initial Pre-Registration (`DRAFT v0`)** | Created [`RESEARCH_PROTOCOL_V3.md`](RESEARCH_PROTOCOL_V3.md) prior to any v3 RL training, HP tuning, or confirmatory runs: formal hypotheses `H1–H8`, frozen Holm families `F1 (m=5) / F2 (m=10) / F3 (m=10)` + deterministic `H4`, frozen `SuccessCriteria` + `T_ep = 160.0 s` `v3` `FaultSpace` window rule, noise-floor-regularized log-RMS ratio (`delta_floor = 0.05°`) & practical margins, equal HP budgets, lexicographic `A10a/A10b` selection rule, disjoint seed ranges (`100..109` permanently quarantined; `90001..90008` training; `10000..49999` locked), sample sizes (`>= 300` controllable ID/OOD per rule of three), cluster bootstrap & `RMST(80 s)` plan, and compute gate (`HITL #3` if P8 `> ~48 h`). | *(none — initial creation)* | `a11abc959494f7092d881948688257bcc9ee988a8d637ba931979558a84d2972` |
| **AMEND-01** | `2026-11-24` | `V3-P3` | **Fill `[PLACEHOLDER — P3_ORACLE_BAND]`** | Filled `PhysicalFeasibilityOracle` boundary band `delta_b = 0.05` (`controllable`: `m > 0.05`, `boundary`: `\|m\| <= 0.05`, `infeasible`: `m < -0.05`) and calibrated constants (`dt_oracle_s = 1.0 s`, `torque_norm_floor_nm = 0.015 N·m`, `slew_demand_factor = 4.0`, `rw_rank_sv_thresh = 0.05`, `infeas_persist_s = 3.0 s`, sparse LP `lp_dt_s = 1.0 s`, `lp_slack_tol = 1e-4`), strictly prior to any test access, validated on `290` `dev` samples in `E-31` (`100.0%` non-boundary analytic-vs-LP agreement, `286/286`). | `a11abc959494f7092d881948688257bcc9ee988a8d637ba931979558a84d2972` | `8a24ded15ce87d65382a02348cfc779db206ab0e55d469b29850d5f3f0e0c859` |
| **AMEND-02** | `2026-11-24` | `V3-P4` | **Fill `[PLACEHOLDER — P4_REGION_BOUNDS]`** | Filled exact disjoint numerical sub-intervals across `train` / `test_ID`, `val`, `test_OOD` (incl. held-out wheel `{2}` & 3-fault combined), `stress`, and `test_reserve`, calibrated strictly via dev audit seeds `500..899` (`E-32`: `4,000` samples, `100.0%` controllable across all `5` controllable strata in every region; `23–30%` boundary and `55–56%` infeasible in `hard_infeas_probe`), documented in [`FAULT_REGION_MAP_V3.md`](docs/FAULT_REGION_MAP_V3.md). | `8a24ded15ce87d65382a02348cfc779db206ab0e55d469b29850d5f3f0e0c859` | `eb66af05f5bceeeb25f57e66569c19474fbf9e8335d4d9ff5cee57f650adb546` |

---

## Pre-Freeze Allowed Placeholders Status (`§1.3` — Never Filled From `test_*` Data)

| Placeholder Tag | Target Phase | Status | Filling Evidence / Decision |
|---|---|---|---|
| `[PLACEHOLDER — P3_ORACLE_BAND]` | `V3-P3` | **`FILLED (AMEND-01)`** | **`delta_b = 0.05`** + two-horizon sparse LP validation in [`E-31`](../../docs/research/EXPERIMENT_REGISTRY.md) (`E031_p3_feasibility_validation`: `100.0%` non-boundary agreement `286/286`; `100.0%` non-boundary agreement across `delta_b ∈ {0.02..0.10}`) |
| `[PLACEHOLDER — P4_REGION_BOUNDS]` | `V3-P4` | **`FILLED (AMEND-02)`** | Exact disjoint `REGION_SPECS` intervals + dev oracle label distributions verified in [`E-32`](../../docs/research/EXPERIMENT_REGISTRY.md) (`E032_p4_fault_space_audit`) & [`FAULT_REGION_MAP_V3.md`](docs/FAULT_REGION_MAP_V3.md) |
| `[PLACEHOLDER — P6_RESIDUAL_BUDGET_AND_LYAPUNOV]` | `V3-P6` | `OPEN` | Bounded-influence validity domain `Omega_c`, analytical bound `b(eps_eff, ...)`, residual clamp `eps_g <= 0.06 N·m`, and Lyapunov sublevel set for `A9_rl_rta` (`HITL #2`) |
| `[PLACEHOLDER — P8_FROZEN_CANDIDATES]` | `V3-P8` / `V3-P10` | `OPEN` | `val`-selected `A10` mode (`A10a` vs `A10b`), final SAC step budget & `n_train`, uniform HP configs, and frozen SHA-256 checkpoint/script/config manifest (`v3-protocol-freeze`) |
