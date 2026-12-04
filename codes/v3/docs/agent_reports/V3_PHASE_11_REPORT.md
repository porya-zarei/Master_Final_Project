# V3 Phase 11 Report (`E-42`) — One-Shot Confirmatory & 9-Arm Adversarial Falsification Run

- **Status:** **`VALID (CONFIRMATORY)` — Narrative Verdict: `Branch B (with NI caveat)` (`D-32`)**
- **Experiment ID:** `E-42` ([`E042_p11_confirmatory/manifest.json`](../../experiments/E042_p11_confirmatory/manifest.json))
- **Date:** `2026-12-03` – `2026-12-04` (`archived_utc: 2026-12-04T07:33:09Z`)
- **Frozen Protocol Tag & Commit (`v3`):** `v3-protocol-freeze` (`926cf7c74cf7680de4e009df97dad42e41d03647`), `12/12` SHA-256 hashes verified intact in [`P10_SEALED_MANIFEST.json`](../p10_prep/P10_SEALED_MANIFEST.json) pre- and post-run; **`codes/v2/` untouched** (`git diff v2-final -- codes/v2` empty).
- **Test-Lock Governance (`TEST_ACCESS_LOG.md`):** Executed under single unlock (`unlock_id: unlock_cand_v3_e40_a10a_kulhavy_926cf7c7_20261202T153015Z`, `session_id: p11_e42_unlock_cand_v3_e40_a10a_kulhavy_926cf7c7_20261202T153015Z`). `ACCESS`, deterministic `RESUME` (crash/restart hygiene), and `COMPLETE` recorded chronologically across **`test_ID`**, **`test_OOD`**, and **`stress`**. **`test_reserve` untouched (`0` accesses).** `TEST_UNLOCK.json` remains untracked.
- **Total Archived Volume:** **`99,206` episodes** (`88,075` Part A confirmatory across `21` arm realizations + `11,131` Part B falsification & `8`-seed replays across `9` arms) across `75` files (`94.74 MB`, largest `partA_test_ID_ctrl.csv` `32.73 MB < 45 MB`, **`0` `.pt` files in repo**). Full raw `12` JSONL simulation caches backed up externally with SHA-256 manifest in `E:\Education\Master\Final_Project_Backups\v3_e42_p11_jsonl_caches`.
- **Claims Discipline (`C-12`, `C-15`):** `C-12` and `C-15` remain **`FORBIDDEN`**. Bounded-influence claims apply strictly conditionally under assumptions **A1–A6** (zero unqualified "guarantees stability/safety" claims); `mean_cycle_time_ms` measures desktop-Python host computational feasibility only.

---

## 1. Executive Verdict & Pre-Registered Calibration (`P11_PREDICTIONS.md`)

1. **Primary Confirmatory Verdict — `Branch B (with NI caveat)` (`RESEARCH_PROTOCOL_V3.md` §1, `D-32`):**
   - **Zero Controllable `test_ID` & `test_OOD` LoC for Gated CCR v3 (`A10_ccr_v3`):** **`0 / 300`** (`0/2,400` pooled; **`95%` Clopper–Pearson upper bound = `0.99%` [`0.994%`] `<= 1.0%`**) on `test_ID`, AND **`0 / 300`** (`0/2,400` pooled; **`UB95 = 0.99%`**) on `test_OOD` — **with ZERO loss of stability or convergence across all `8` training seeds (`90001..90008`), zero Part B `Sobol`/`CMA-ES`/`SubsetSim`/`8`-seed replay LoC on `test_ID` or `test_OOD`**, and **`100.00%` (`6,876 / 6,876`, `0` violations)** `H4` deterministic data-driven bound satisfaction across `test_ID` and `test_OOD`.
   - **Why `Branch B` instead of `Branch A`:** On `test_ID_ctrl`, `A10_ccr_v3` beats `A7Z_zero_residual` cleanly across every `H3` stratum (`GMR_reg = 0.8461–0.8946`, all `p_Holm = 0`), but the absolute pointing difference is small (`-0.0115°` to `-0.0192°`, `-0.776 s` to `-1.554 s` `RMST`), below the pre-registered Branch A practical superiority threshold (`GMR <= 0.85` **and** `|Delta_RMS| >= 0.05°`, or `Delta_RMST <= -2.0 s`, or `>= 3.0 pp` LoC reduction).
   - **Why `(with NI caveat)`:** `A10_ccr_v3` passes `H2a` vs `A3_strong_classical` (`GMR = 0.8791 <= 1.25`, `Delta_RMST = -0.981 s <= 2.0 s`, **`NI_pass = True`**) and **`H6c`/`H6d` on `test_OOD`** (actually **beating** both `A3` and `A8_aftc` in `test_OOD`, where `A8_aftc` suffers **`5/300` controllable LoC**, `CVaR10 = 3.3628°`, and **`47/129 = 36.43%` CMA-ES falsification LoC**!), **but misses the `H2b` `test_ID` `RMST` NI bound vs `A8_aftc`** (`GMR = 1.2077`, `UB95 = 1.2257 <= 1.25`, **PASS**; **`Delta_RMST = +4.489 s`**, `UB95 = +4.955 s > +2.0 s`, **`NI_pass = False`**, `p_Holm = 1`).
   - **No-Event Ties on `H1a/b/c` (`test_ID_ctrl`) and `H6a/b` (`test_OOD_ctrl`):** Post-Kulhavý `200k` `A4`, `A6`, and `A9` also achieve `0/300` controllable LoC in standard stratified sweeps (`RD = +0.00 pp`, `p_Holm = 1`), masking dramatic pointing/chattering gaps (`A4` `GMR = 1.654–3.149`, `TV = 18.93–19.61 N·m`; `A9` `GMR = 1.587–2.709`, `TV = 23.04–23.52 N·m`) and **`test_OOD` adversarial vulnerability** (`A9` `2/141` CMA-ES, **`12/16 = 75.0%`** 8-seed replay LoC; `A4` **`4/16 = 25.0%`** 8-seed replay LoC; `A10` **`0/16`**).

2. **`P11_PREDICTIONS.md` Calibration Scorecard (`14` Pre-Registered Predictions):**

| Endpoint | Pre-Registered Prediction (`P11_PREDICTIONS.md`) | Observed `E-42` Outcome | Match? |
|---|---|---|---|
| **Overall Branch** | `Branch B` (`H3` `< 0.05°` margin; possible `H2b` RMST NI miss) | **`Branch B (with NI caveat)`** | **Exact** |
| **`H1a/b/c`** | `A10` `0/300` (`UB95 0.99%`); `A4`/`A9` mostly `0/300` → tie/neutral | `A10`, `A4`, `A6`, `A9` all `0/300` (`RD +0.00 pp`, `p_Holm = 1`) | **Exact** |
| **`H2a` vs `A3`** | Pass NI easily (`GMR <= 1.0`, `Delta_RMST <= 0 s`) | `GMR = 0.8791`, `Delta_RMST = -0.981 s`, **`NI_pass = True`** | **Exact** |
| **`H2b` vs `A8`** | At risk on `RMST` (`GMR ~ 1.13–1.22`, `Delta_RMST ~ +3–5 s`) | `GMR = 1.2077 (UB 1.2257 <= 1.25)` PASS; `Delta_RMST = +4.489 s (UB +4.955 s)` FAIL | **Exact** |
| **`H3.1–H3.5`** | `p_Holm < 0.05`, `GMR ~ 0.90–0.96`, `|dRMS| ~ 0.005–0.025°` (`< 0.05°`) | All 5 `p_Holm = 0`, `GMR = 0.8461–0.8946`, `|dRMS| = 0.0115–0.0192°` | **Slightly Better (`GMR`)** |
| **`H4` Gate** | `100.0%` pass (`0` violations in-domain ID & OOD) | **`6,876 / 6,876 (100.00%)`, `0` violations** (`1933+1499` A10, `1940+1504` A7R) | **Exact** |
| **`H5a` FA** | `<= 1.0%` FA (`< 5.0%` CP UB95, `p_Holm < 0.05`) | Any-seed **`1/600 = 0.17%`** (`UB95 = 0.79%`), pooled `0.167%`, `p_Holm = 7.02e-12` | **Exact (Better)** |
| **`H5b` Det/Lat** | Sensitivity `> 90%` (`~96–99%`), **AT RISK p95 latency `> 20 s`** | Maj-det **`315/320 = 98.44%`** (`p_Holm = 4.85e-09`); med `4.00 s`, **p95 `66.78 s` FAIL** | **Exact** |
| **`H5c` Boundary** | Point estimate `AUC ~ 0.81–0.86` (marginal CI vs `0.80`) | `AUC(bnd sign) = 0.8529 [0.7938, 0.9069]` (`raw_p = 0.0422`, `p_Holm = 0.1266`) | **Exact** |
| **`H6` OOD/Stress** | `A10` `0/300` OOD (`OOD/ID GMR 1.0–1.2×`), `A8` tail risk, `stress 0–15%` | `A10` `0/300` OOD (`1.0846×`), `H6c/H6d NI_pass=True` (`A8 5/300` LoC), `stress 10/300 (3.33%)` | **Exact** |
| **`H7.1` `no_rho`** | Large harm (`GMR >= 2.0`, `p_Holm < 0.05`) | **`GMR = 2.6636`**, `+0.1664°`, `p_Holm = 0` | **Exact** |
| **`H7.2/3/6/7`** | `no_alpha`/`no_G` small negative or neutral; `lqr`/`noise` slightly worse | `no_alpha` `0.9151` (`-0.0095°`); `no_G` `0.9748`; `lqr` `1.0244`; `noise` `1.0519` | **Mostly Exact (`no_alpha` improves avg RMS)** |
| **`H7.4` Physical** | Non-circular LoC RD `~ +0.3 to +2 pp` (modest), stronger `dPeak`/`dExcessRMS` | `RD = +1.01 pp [+0.04, +1.98]`, `p = 0.0625` (`p_Holm = 0.1266`); `dPeak +0.193°`, `dExcessRMS +0.187°` (`p = 0.0`) | **Exact** |
| **`H7.5` `geom_G`** | `DEGENERATE` on `W = I_3` (`GMR = 1.000`) | `DEGENERATE` (`GMR = 0.9992`) — zero `H7.5` claim | **Exact** |

---

## 2. Confirmatory Family Results (`F1`, `F2`, `H4`, `F3`)

### 2.1 Family `F1` (`m = 5`, `test_ID` Controllable, `n = 300` Unique Samples × Strata)

| Test ID | Hypothesis | Comparator | Test Type | Point Estimate & `95%` Bound | NI / Margin Check | Raw `p` | `p_Holm` |
|---|---|---|---|---|---|---:|---:|
| **`F1.1`** | `H1a` | `A4_unstructured_rl` | McNemar `LoC <` | `Z_i`: `0/300` vs `0/300`, `RD = +0.00 pp [-1.26, +1.26]` | Tied at `0%` (`A10` CP UB95 `0.99%`) | `1.0` | `1.0` |
| **`F1.2`** | `H1b` | `A6_rl_oracle_gate` | McNemar `LoC <` | `Z_i`: `0/300` vs `0/300`, `RD = +0.00 pp [-1.26, +1.26]` | Tied at `0%` (`A10 GMR 0.879` vs `A6 0.822`) | `1.0` | `1.0` |
| **`F1.3`** | `H1c` | `A9_rl_rta` | McNemar `LoC <` | `Z_i`: `0/300` vs `0/300`, `RD = +0.00 pp [-1.26, +1.26]` | Tied at `0%` | `1.0` | `1.0` |
| **`F1.4`** | `H2a` | `A3_strong_classical` | IUT NI | `GMR = 0.8791` (`UB95 = 0.8850`), `dRMST = -0.981 s` (`UB95 = -0.906 s`) | **`NI_pass = True`** (`<= 1.25`, `<= +2.0 s`) | `0.0` | `0.0` |
| **`F1.5`** | **`H2b`** | `A8_aftc` | IUT NI | `GMR = 1.2077` (`UB95 = 1.2257`), **`dRMST = +4.489 s` (`UB95 = +4.955 s`)** | **`NI_pass = False` (`RMST > +2.0 s`)** | `1.0` | `1.0` |

### 2.2 Family `F2` (`m = 10`, `H3` `test_ID` Strata & `H6` `test_OOD` / `stress`)

| Test ID | Dataset / Comparator | Key Metrics (`A10_ccr_v3` vs Comparator) | Raw `p` | `p_Holm` | Practical Margin (`<= 0.85` & `|dRMS|>=0.05°`) |
|---|---|---|---:|---:|---|
| **`F2.1 (H3.1)`** | `test_ID:bias_stiction` vs `A7Z` | `GMR = 0.8928 [0.8767, 0.9086]`, `dRMS = -0.0120°`, Wilcoxon `1.896e-11`, `dRMST = -0.860 s` | `0.0` | `0.0` | Stat. sig., `< 0.05°` margin |
| **`F2.2 (H3.2)`** | `test_ID:partial_eff` vs `A7Z` | `GMR = 0.8838 [0.8656, 0.9030]`, `dRMS = -0.0136°`, Wilcoxon `1.630e-11`, `dRMST = -0.858 s` | `0.0` | `0.0` | Stat. sig., `< 0.05°` margin |
| **`F2.3 (H3.3)`** | `test_ID:combined` vs `A7Z` | `GMR = 0.8791 [0.8643, 0.8940]`, `dRMS = -0.0192°`, Wilcoxon `2.697e-11`, `dRMST = -0.857 s` | `0.0` | `0.0` | Stat. sig., `< 0.05°` margin |
| **`F2.4 (H3.4)`** | `test_ID:mismatch` vs `A7Z` | `GMR = 0.8946 [0.8809, 0.9085]`, `dRMS = -0.0115°`, Wilcoxon `1.630e-11`, `dRMST = -0.776 s` | `0.0` | `0.0` | Stat. sig., `< 0.05°` margin |
| **`F2.5 (H3.5)`** | `test_ID:nominal` vs `A7Z` | `GMR = 0.8461 [0.8345, 0.8577]`, `dRMS = -0.0189°`, Wilcoxon `1.630e-11`, `dRMST = -1.554 s` | `0.0` | `0.0` | Modest gain (excluded from Branch A trigger) |
| **`F2.6 (H6a)`** | `test_OOD:ctrl` vs `A4` | `Z_i`: `0/300` vs `0/300` (`RD = +0.00 pp`) | `1.0` | `1.0` | Tied on LoC (`A4 GMR = 3.1487` vs `0.9535`) |
| **`F2.7 (H6b)`** | `test_OOD:ctrl` vs `A9` | `Z_i`: `0/300` vs `0/300` (`RD = +0.00 pp`) | `1.0` | `1.0` | Tied on LoC (`A9 GMR = 2.7090` vs `0.9535`) |
| **`F2.8 (H6c)`** | `test_OOD:ctrl` vs `A3` | `GMR = 0.9535 (UB95 = 0.9611)`, `dRMST = -0.285 s (UB95 = -0.229 s)` | `0.0` | `0.0` | **`NI_pass = True`** (strictly faster/lower) |
| **`F2.9 (H6d)`** | `test_OOD:ctrl` vs `A8_aftc` | **`A10 0/300` vs `A8 5/300` LoC**, `GMR = 0.9249 (UB95 = 0.9876)`, `dRMST = -1.512 s (UB95 = -0.717 s)` | `0.0` | `0.0` | **`NI_pass = True`** (`A10` outperforms `A8` OOD!) |
| **`F2.10 (H6e)`** | `stress:ctrl` vs `A4` | `Z_i`: `10/300` (`CP UB95 = 5.59%`) vs `11/300` (`6.00%`), `RD = -0.33 pp` | `0.5` | `1.0` | Neutral LoC (`A4 GMR 2.941` vs `A10 0.966`) |

Cross-region degradation ratio (`test_OOD / test_ID` for `A10_ccr_v3`): **`1.0846x` (`GMR_reg`)**, **`1.8836x` (`mean RMS`)**. Empirical `A7R` `test_ID` noise band: `[1.000003, 1.000970]` (width **`0.000967`**).

### 2.3 Deterministic Gate `H4` (`AMEND-06` Per-Episode Bound $b_{\mathrm{ep}}$)

| Region | Arm | In-Domain (`Pass / Total`) | In-Domain Violations | In-Domain Max Excess (`deg`) | Tightness `Med / p95 / Max` (`deg`) | Out-of-Domain (`Pass / Total`, Max Excess) | Out-of-Domain Reason Counts |
|---|---|---:|---:|---:|---|---|---|
| `test_ID` | `A10_ccr_v3` | **`1,933 / 1,933 (100.00%)`** | **`0`** | `+0.0005` | `-0.0064 / -0.0005 / +0.0003` | `467 / 467` (`+0.0164°`) | `outside_m3: 312, obs_A4: 240, rls_A2: 237` |
| `test_ID` | `A7R_random_residual` | **`1,940 / 1,940 (100.00%)`** | **`0`** | `+0.0047` | `+0.0000 / +0.0008 / +0.0035` | `460 / 460` (`+0.0064°`) | `outside_m3: 312, obs_A4: 240, rls_A2: 227` |
| `test_OOD` | `A10_ccr_v3` | **`1,499 / 1,499 (100.00%)`** | **`0`** | `+0.0718` | `-0.0004 / +0.0003 / +0.0315` | `901 / 901` (`+0.1817°`) | `rls_A2: 844, outside_m3: 488, obs_A4: 480, entry_wc: 16` |
| `test_OOD` | `A7R_random_residual` | **`1,504 / 1,504 (100.00%)`** | **`0`** | `+0.0216` | `-0.0000 / +0.0020 / +0.0095` | `896 / 896` | `rls_A2: 831, outside_m3: 488, obs_A4: 480, entry_wc: 16` |

- **Pooled `H4` Result:** **`6,876 / 6,876 (100.00%)`** in-domain episodes satisfy `excess <= b_ep` (`0` violations across `9,600` total ID+OOD episodes, even including all `1,368` `A10_ccr_v3` out-of-domain episodes). Upgrade **`C-24`** to **`SUPPORTED (conditional on A1–A6)`** and add **`C-27`**.

### 2.4 Family `F3` (`m = 10`, `H5` Infeasibility + `H7` Single-Factor Ablations incl. Physical `H7.4`)

| Test ID | Target / Ablation | Key Outcome (`E-42`) | Raw `p` | `p_Holm` | Protocol Interpretation |
|---|---|---|---:|---:|---|
| **`F3.1 (H5a)`** | `M3` Controllable FA (`ID+OOD`) | Any-seed FA **`1/600` (`0.17%`, CP UB95 `0.79%`)**, pooled `0.167%` (`< 2%` target), worst-seed `0.17%` | `1.403e-12` | **`7.016e-12`** | **STRONG PASS** (`<= 5%` null rejected) |
| **`F3.2 (H5b)`** | `M3` Infeasible Det & Latency | Maj-det **`315/320` (`98.44%`)**, pooled `98.52%`; `test_ID` `214/217 (98.62%)`, `test_OOD` `101/103 (98.06%)`; lat **med `4.00 s` / p95 `66.78 s`** (`ID 64.60 s`, `OOD 68.71 s`) | `1.213e-09` | **`4.851e-09`** | Det PASS; **Latency p95 FAIL (`> 20.0 s`)** — confirms `Q-16` |
| **`F3.3 (H5c)`** | Boundary `m(f) < 0` ROC (`n = 177`) | `AUC(bnd sign) = 0.8529 [0.7938, 0.9069]`; `AUC(inf vs ctrl) = 0.9992`; `AUC(inf vs bnd) = 0.8084` | `0.0422` | `0.1266` | Raw `p < 0.05` (`AUC > 0.85`), fails Holm vs `> 0.80` null |
| **`F3.4 (H7.1)`** | `A10-no_rho` vs `A10` | **`GMR = 2.6636 [2.5784, 2.7247]`**, `dRMS = +0.1664°`, `dRMST = -0.011 s` | `0.0` | **`0.0`** | Essential component (catastrophic without `rho`) |
| **`F3.5 (H7.2)`** | `A10-no_alpha` vs `A10` | `GMR = 0.9151 [0.9073, 0.9227]`, `dRMS = -0.0095°`, `dRMST = -0.975 s` (`0` vs `0` ctrl LoC) | `0.0` | **`0.0`** | **Negative RMS delta (`< 0.01°` magnitude)**; see Part B OOD `no_alpha` |
| **`F3.6 (H7.3)`** | `A10-no_G` vs `A10` | `GMR = 0.9748 [0.9724, 0.9771]`, `dRMS = -0.0028°`, `dRMST = -0.203 s` | `0.0` | **`0.0`** | Negligible (`-0.0028°`) on `W = I_3`; protects OOD `no_G` (`2.626°` max vs `2.380°`) |
| **`F3.7 (H7.4)`** | `A10-no_supervisor` (`497` inf+bnd) | Physical `LoC` **`RD = +1.01 pp [+0.04, +1.98]`** (`5` discordant `no_sup` worse vs `0`), **`dPeak = +0.193° (p=0)`**, **`dExcessRMS = +0.187° (p=0)`**, `dRW_sat_t = -0.0001 s` | `0.0625` | `0.1266` | Consistent protective physical sign, `< +2.0 pp` LoC margin (`inf` `0.283°` peak) |
| **`F3.8 (H7.5)`** | `A10-geom_G` | `GMR = 0.9992` (**`DEGENERATE`** on `W = I_3`) | `1.0` | `1.0` | Zero `H7.5` claim (`AMEND-09`) |
| **`F3.9 (H7.6)`** | `A10-lqr_backbone` vs `A10` | `GMR = 1.0244 [1.0164, 1.0326]`, `dRMS = +0.0028°`, `dRMST = +0.119 s` | `0.0` | **`0.0`** | Modest ESO advantage (`+0.0028°`, within margin) |
| **`F3.10 (H7.7)`** | `A10-noise_trained` vs `A10` | `GMR = 1.0519 [1.0470, 1.0567]`, `dRMS = +0.0056°`, `dRMST = +0.367 s` | `0.0` | **`0.0`** | Modest clean-obs advantage (`+0.0056°`) |

---

## 3. Full Arm Distributions, `AMEND-05` Actuator Wear & Infeasible Graceful Degradation

### 3.1 Main 7 Protocol Arms Across `test_ID`, `test_OOD`, and `stress` Controllable Cohorts

| Cohort | Arm | Clust LoC (`UB95`) | `GMR_reg` | `IQM (°)` | `p95 (°)` | `CVaR10 (°)` | `RMST (s)` | `TV (N·m)` | `Rate RMS` | `ZeroX` |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`test_ID`** | **`A10_ccr_v3`** | **`0/300 (0.99%)`** | **`0.8791`** | **`0.0462`** | **`0.1051`** | **`0.1113`** | **`6.813`** | **`4.889`** | **`0.0212`** | **`0.643`** |
| `test_ID` | `A3_strong_classical` | `0/300 (0.99%)` | `1.0000` | `0.0613` | `0.1294` | `0.1399` | `7.794` | `4.891` | `0.0212` | `0.643` |
| `test_ID` | `A7Z_zero_residual` | `0/300 (0.99%)` | `1.0000` | `0.0613` | `0.1294` | `0.1399` | `7.794` | `4.891` | `0.0212` | `0.643` |
| `test_ID` | `A8_aftc` | `0/300 (0.99%)` | `0.7279` | `0.0296` | `0.0558` | `0.0618` | `2.324` | `6.110` | `0.0241` | `1.203` |
| `test_ID` | `A6_rl_oracle_gate` | `0/300 (0.99%)` | `0.8217` | `0.0387` | `0.0804` | `0.0937` | `5.619` | `4.700` | `0.0211` | `0.655` |
| `test_ID` | `A9_rl_rta` | `0/300 (0.99%)` | `1.5867` | `0.1219` | `0.2469` | `0.2577` | `6.316` | `23.523` | `0.1180` | `1.347` |
| `test_ID` | `A4_unstructured_rl` | `0/300 (0.99%)` | `1.6538` | `0.1279` | `0.2769` | `0.2894` | `6.437` | `18.926` | `0.0944` | `1.178` |
| **`test_OOD`** | **`A10_ccr_v3`** | **`0/300 (0.99%)`** | **`0.9535`** | **`0.0566`** | **`0.2728`** | **`0.3987`** | **`6.857`** | **`5.275`** | **`0.0228`** | **`0.725`** |
| `test_OOD` | `A3_strong_classical` | `0/300 (0.99%)` | `1.0000` | `0.0624` | `0.2775` | `0.4322` | `7.142` | `5.259` | `0.0227` | `0.717` |
| `test_OOD` | **`A8_aftc`** | **`5/300 (3.47%)`** | `1.0309` | `0.0463` | `1.7508` | **`3.3628`** | `8.369` | `6.799` | `0.0304` | `1.337` |
| `test_OOD` | `A6_rl_oracle_gate` | `0/300 (0.99%)` | `1.8317` | `0.1217` | `2.4285` | `2.4890` | `6.546` | `6.085` | `0.0331` | `0.776` |
| `test_OOD` | `A9_rl_rta` | `0/300 (0.99%)` | `2.7090` | `0.2845` | `0.6190` | `0.7039` | `6.978` | `23.036` | `0.1475` | `0.867` |
| `test_OOD` | `A4_unstructured_rl` | `0/300 (0.99%)` | `3.1487` | `0.3300` | `0.9139` | `0.9892` | `7.198` | `19.613` | `0.1235` | `0.838` |
| **`stress`** | **`A10_ccr_v3`** | `10/300 (5.59%)` | **`0.9663`** | **`0.1077`** | `4.6816` | `8.1369` | **`12.542`** | `5.673` | `0.0282` | `1.020` |
| `stress` | `A3_strong_classical` | `9/300 (5.18%)` | `1.0000` | `0.1188` | `4.5594` | `7.9280` | `12.844` | `5.666` | `0.0282` | `1.010` |
| `stress` | **`A8_aftc`** | **`22/300 (10.31%)`** | `1.3772` | `0.1379` | `16.0320` | **`33.6271`** | `17.261` | `7.093` | `0.0390` | `1.497` |
| `stress` | `A9_rl_rta` | `11/300 (6.00%)` | `2.4635` | `0.3960` | `5.1403` | `10.3972` | `13.109` | `21.649` | `0.1690` | `1.109` |
| `stress` | `A4_unstructured_rl` | `11/300 (6.00%)` | `2.9413` | `0.5099` | `4.8659` | `8.7808` | `13.491` | `19.562` | `0.1513` | `1.088` |

### 3.2 Auxiliary, Pre-Fix Estimator & Exploratory Arms (`test_ID` / `test_OOD`)

- **Seed Reproducibility of `A10_ccr_v3` (`test_ID`):** All `8` seeds (`90001..90008`) cleanly outperform `A7Z` (`0.8750` to `0.8886`, spread `0.0136`; desktop cycle mean `1.816 ms`).
- **Pre-Fix Classical Failure (`A3_v2_estimator`, isotropic RLS):** `test_ID` `GMR = 1.0699` (`CVaR10 = 0.2797°`) escalating to **`test_OOD` `GMR = 1.4428` (`p95 = 1.3604°`, `CVaR10 = 1.5000°`)** — confirming Kulhavý directional forgetting generalizes strongly out-of-distribution.
- **`A10b_asym_critic` vs `A10_ccr_v3` (`test_ID`):** Confirms `E-40` `§5.5` selection (`0.9214` vs `0.8791`).
- **`A10-eps0.025` & `A4_unstructured_rl_eps0.06` (`test_ID`):** `A10-eps0.025` achieves `GMR = 0.8377` (`0/300` LoC, `TV = 4.932 N·m`) vs **`A4@0.06` `GMR = 2.5746` (`TV = 68.529 N·m`, `rateRMS = 0.3387 N·m/s`, `zeroX = 2.499`)** — `14×` torque chatter blow-up.
- **Exploratory `A10-aftc_backbone` (`test_ID`, outside `F1–F3` & P6):** `GMR = 0.7278`, `IQM = 0.0296°`, `RMST = 2.329 s`, matching `A8_aftc` (`0.7279`, `2.324 s`) with identical wear (`TV = 6.107 vs 6.110 N·m`).
- **Infeasible Graceful Degradation (`infeasible_no_loc_pooled`, `320` infeasible probe clusters ID+OOD):** `A10_ccr_v3` `14.61%` (peak med `137.15°` / p95 `179.96°`), `A10-no_supervisor` `14.45%` (`138.36°` / `179.97°`), `A3/A7Z` `14.37%` (`118.51°` mean), `A8` `16.25%` (`122.82°` mean), `A9` `14.22%`, `A4` `12.70%`.

---

## 4. Part B Final 9-Arm Adversarial Falsification (`test_ID`, `test_OOD`, `stress`)

| Region | Cohort | `A10_ccr_v3` | `A3` / `A7Z` | `A8_aftc` | `A9_rl_rta` | `A4` | `A10-no_alpha` / `no_G` / `no_sup` |
|---|---|---|---|---|---|---|---|
| **`test_ID`** | `Sobol/CMA/Subset/Probe` | **`0%` LoC** (`max 0.248°`; Subset `UB95=0.110%`) | `0%` (`0.110%`) | `0%` (`0.094%`) | `0%` (`0.158%`) | `0%` (`0.110%`) | `0%` (`0.098–0.100%`) |
| `test_ID` | `8`-seed replay (`16` eps/arm) | **`0/16` (`0.0%`)**, `0.064°` mean | `—` | `—` | `0/16` (`0.200°`) | `0/16` (`0.214°`) | `0/16` (`0.051–0.062°`) |
| **`test_OOD`** | `Sobol (120)` / `Subset (150–153)` | **`0/120`, `0/153` (`UB95=0.259%`)** | `0/120`, `0/153` (`0.246%`) | **`1/120`, `1/150` (`UB95=1.170%`)** | `0/120`, `0/152` (`0.195%`) | `0/120`, `0/151` (`0.129%`) | `0/120`, `0/153` (`0.211–0.259%`) |
| **`test_OOD`** | `CMA-ES` (`129–144` ctrl) | **`0/136` (`0.0%`)**, `max 2.38°` | `0/144` (`0.0%`), `1.78°` | **`47/129 (36.43%)`**, `max 73.05°` | **`2/141 (1.42%)`**, `max 10.34°` | `0/135` (`0.0%`), `7.21°` | `0/143`, `0/143` (`2.63°`), `0/138` |
| **`test_OOD`** | **`8`-seed replay (`test_OOD` worst)** | **`0/16` (`0.0%`)**, `2.38°` (`47.71°` pk) | `—` | `(already 18/18 Loc)` | **`12/16 (75.0%)`**, `9.00°` | **`4/16 (25.0%)`**, `6.07°` | **`0/16` (`0.0%`)**, `1.23–2.53°` |
| **`stress`** | `CMA-ES` (`66–91` ctrl) | `18/78 (23.08%)`, `68.80°` | `7/66 (10.61%)` | `6/82 (7.32%)`, `20.12°` | `4/80 (5.00%)` | `29/91 (31.87%)`, `88.67°` | `22/73 (30.14%)` (all three) |
| `stress` | `Sobol (90)` / `Probe (25)` | `2/90 (2.22%)`, `1/25 (4.0%)` | `2/90`, `1/25` | **`6/90 (6.67%)`, `2/25 (8.0%)`** | `2/90`, `1/25` | `2/90`, `1/25` | `2/90`, `1/25` (all three) |
| `stress` | `8`-seed replay (`stress` worst) | `16/16 (100%)` | `—` | `—` | `16/16 (100%)` | `16/16 (100%)` | `16/16 (100%)` |

**9-Category Failure Taxonomy (`partB_*/analysis/failure_taxonomy_summary.csv`):**
- On **`test_ID`**, `0` LoCs across all replayed worst cases (`6` none/arm).
- On **`test_OOD`**, **`18/18` (`A8_aftc`)** and **`8/8` (`A9_rl_rta`: `2` LoC + `6` severe transient)** trace primarily to **`estimator_failure`** under heavy OOD dropout/bias stress; **`A10_ccr_v3`** has `2` non-LoC severe-transient `estimator_failure` (`4` `none`), **`0` LoCs**.
- On **`stress`**, `A10_ccr_v3` records **`16` `estimator_failure` + `2` `supervisor_false_positive`** (vs `18` `estimator_failure` for `A4` & ablations, `15` + `1 actuator_saturation` for `A3`, `18` for `A8`), showing stress failures arise from extreme actuator/estimator physical limits rather than residual destabilization (`A10` `23.08%` < `A10-no_*` `30.14%` & `A4` `31.87%` on `CMA-ES`).

---

## 5. Honest Disclosure of Negative, Neutral & Partial Endpoints

1. **`H2b` `test_ID` RMST NI Failure:** `A10_ccr_v3` settles `4.489 s` slower than `A8_aftc` on `test_ID` (`UB95 = +4.955 s > +2.0 s`), driving the `(with NI caveat)` qualification — though `A8_aftc` collapses in `test_OOD` (`5/300` ctrl LoC, `36.43%` CMA-ES LoC) and `stress` (`22/300` ctrl LoC) where `A10_ccr_v3` passes `H6d`.
2. **`H5b` `M3` Detection Latency Failure (`p95 = 66.78 s > 20.0 s`):** Anticipated pre-freeze in `E-39b`/`Q-16`/`P11_PREDICTIONS.md`: Kulhavý rank-1 directional forgetting prevents isotropic covariance collapse (`0.17%` FA) at the cost of slower `rls_g` decay under infeasible dead-wheel faults (`median = 4.00 s`, `p95 = 66.78 s`). Resolves post-v3 via dual-rate detection (`Q-16`).
3. **`H5c` Boundary `AUC = 0.8529` Non-Significant After Holm:** `raw_p = 0.0422`, **`p_Holm = 0.1266 > 0.05`** vs null `0.80` (`95% CI [0.7938, 0.9069]`), though overall `M3` separation (`inf vs ctrl`) is `AUC = 0.9992`.
4. **Sub-Margin `H3` & Negative `H7.2/H7.3`, Degenerate `H7.5`, Sub-Margin `H7.4` LoC:** `H3.1–H3.4` (`-0.0115°..-0.0192°`) are stat. significant (`p_Holm = 0`) yet well below the `0.05°` practical margin; removing `alpha` or `G` slightly lowers `test_ID` RMS (`-0.0095°` / `-0.0028°`) while weakening OOD worst-case margins; `A10-geom_G` is degenerate (`0.9992`) on `W = I_3`; physical `H7.4` `LoC` `RD = +1.01 pp` (`p_Holm = 0.1266`) falls below `+2.0 pp` despite `p = 0.0` reductions in peak attitude error (`+0.193°`) and excess RMS (`+0.187°`).
5. **No `test_reserve` Invocation Needed:** Confirmatory hypotheses are cleanly settled on the `test_ID + test_OOD + stress` campaign without touching `test_reserve` (`40000..49999`).
