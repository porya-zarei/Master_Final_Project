# V3 Phase 9 Report (`E-41`) — Separate Basilisk `2.12.2` Sim-to-Sim, `H8` Robustness Sweeps & `V3-P10` Pre-Freeze Readiness

- **Status:** **`VALID (DEV)` — Ready for `V3-P10` Freeze Sign-Off (`HITL #4`)**
- **Experiment ID:** `E-41` ([`E041_p9_basilisk_and_h8/manifest.json`](../../experiments/E041_p9_basilisk_and_h8/manifest.json))
- **Date:** `2026-12-02`
- **Engine Commit (`v3` at execution):** `735158d348556e73c396842c7a5d396277fced01` (`git_dirty: false`)
- **Isolated Simulator Environment:** Dedicated `codes/v3/.venv_bsk` (`Python 3.11.15`, `bsk==2.12.2`, `adcs-rl==0.2.0` editable from `codes/v3`); **`codes/v2/` untouched** (`git diff v2-final -- codes/v2` empty).
- **Anti-Leakage Compliance:** Strictly `val/dev` panel (`30` stratified fresh `val` controllable samples from `8090..8443` + `6` `dev`/`val` worst cases from `E-40`/`E-39`) and dev audit seeds (`200..999`) for the Item 6 oracle yield check. Zero locked test seeds (`10000..49999`) or quarantined seeds (`100..109`) accessed.
- **Claims Discipline (`C-15`):** All timing metrics measure **desktop-Python host computational feasibility** only, and all `H8` sweeps are **software-in-the-loop deployment-fidelity sensitivity sweeps** (no real-time, embedded, or flight-readiness claims).

---

## 1. FastRK4 vs. Basilisk `2.12.2` Sim-to-Sim Verification (`1,224` Paired Episodes)

Evaluated all six frozen main candidates on the deterministic **`n = 36` `val/dev` panel** inside `codes/v3/.venv_bsk` (`FastRK4` vs `Basilisk 2.12.2`, total `612` paired comparisons = `1,224` episodes):
- `A10_ccr_v3` (`A10a_clean_obs`, `hp4_low_entropy_utd`, final `200k` checkpoints, all `8` training seeds `90001..90008` on all `36` panel cases = `288` pairs).
- `A4_unstructured_rl` (`eps_g = 0.015 N·m`, `2` seeds on stratified `30` + `8` seeds on worst `6` = `108` pairs) and `A9_rl_rta` (`2` / `8` seeds = `108` pairs).
- `A7Z_zero_residual`, `A3_strong_classical`, and `A8_aftc` (`36` pairs each).

### 1.1 Overall & Cohort Sim-to-Sim Summary ([`p9_sim2sim_summary.csv`](../../experiments/E041_p9_basilisk_and_h8/analysis/p9_sim2sim_summary.csv), [`p9_sim2sim_comparison.png`](../../experiments/E041_p9_basilisk_and_h8/plots/p9_sim2sim_comparison.png))

| Cohort | Arm Group | Pairs | Fast / Bsk LoC | LoC Concordance | Fast Med (`°`) | Bsk Med (`°`) | Fast p95 (`°`) | Bsk p95 (`°`) | Raw Ratio Med (`p95` / `Max`) | `GMR_reg` (`Bsk / Fast`) | `ΔRMST` (`Bsk - Fast`, `s`) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| **`ALL` (`n=36`)** | **`A10_ccr_v3`** | `288` | **`0` / `0`** | **`100.0%`** | `0.0404` | `0.0405` | `0.1365` | `0.1369` | `1.0001×` (`1.0531` / `1.0782`) | **`0.9948×`** | `-0.035` |
| `ALL` (`n=36`) | `A3_strong_classical` | `36` | `0` / `0` | `100.0%` | `0.0441` | `0.0441` | `0.1504` | `0.1503` | `0.9979×` (`1.0504` / `1.0682`) | `0.9961×` | `-0.011` |
| `ALL` (`n=36`) | `A7Z_zero_residual` | `36` | `0` / `0` | `100.0%` | `0.0441` | `0.0441` | `0.1504` | `0.1503` | `0.9979×` (`1.0504` / `1.0682`) | `0.9961×` | `-0.011` |
| `ALL` (`n=36`) | `A8_aftc` | `36` | `0` / `0` | `100.0%` | `0.0322` | `0.0322` | `0.1073` | `0.1071` | `0.9939×` (`1.0278` / `1.0502`) | `0.9978×` | `+0.011` |
| `ALL` (`n=36`) | `A9_rl_rta` | `108` | `0` / `0` | `100.0%` | `0.2275` | `0.2254` | `0.4580` | `0.4781` | `0.9767×` (`1.5245` / `2.0898`) | `0.9955×` | `+0.006` |
| `ALL` (`n=36`) | `A4_unstructured_rl` | `108` | `0` / `0` | `100.0%` | `0.2608` | `0.2617` | `0.6781` | `0.6373` | `1.0053×` (`1.2646` / `1.8086`) | `1.0002×` | `+0.002` |
| `stratified_val_30` | `A10_ccr_v3` | `240` | `0` / `0` | `100.0%` | `0.0389` | `0.0379` | `0.1131` | `0.1133` | `1.0009×` (`1.0535` / `1.0782`) | `0.9946×` | `-0.043` |
| `dev_worst_6` | `A10_ccr_v3` | `48` | `0` / `0` | `100.0%` | `0.1252` | `0.1280` | `0.1834` | `0.1698` | `0.9993×` (`1.0499` / `1.0570`) | `0.9961×` | `+0.004` |
| `dev_worst_6` | `A8_aftc` | `6` | `0` / `0` | `100.0%` | `0.0927` | `0.0947` | `0.1272` | `0.1239` | `0.9966×` (`1.0253` / `1.0282`) | `0.9986×` | `+0.033` |
| `dev_worst_6` | `A9_rl_rta` | `48` | `0` / `0` | `100.0%` | `0.2777` | `0.2690` | `0.5831` | `0.5093` | `0.9690×` (`1.2284` / `1.2344`) | `0.9760×` | `-0.017` |
| `dev_worst_6` | `A4_unstructured_rl` | `48` | `0` / `0` | `100.0%` | `0.3376` | `0.3255` | `0.9053` | `0.7999` | `0.9993×` (`1.1998` / `1.2641`) | `0.9797×` | `+0.012` |

### 1.2 `dev_worst_6` Per-Scenario Basilisk Parity ([`p9_sim2sim_dev_worst6.csv`](../../experiments/E041_p9_basilisk_and_h8/analysis/p9_sim2sim_dev_worst6.csv))

All six historical worst cases — including `val_combined_be132966b587` (`E-39` pre-fix catastrophic LoC case) and `val_combined_0292c8602282` (`E-40` worst `A10`/`A9` combined sample) — finished with **`0` LoC across all `8` training seeds** in both `FastRK4` and `Basilisk 2.12.2`:

| Fault Sample ID | Case Tag | `A10_ccr_v3` (`Fast / Bsk` `°`, `Ratio`) | `A3 / A7Z` (`Fast / Bsk` `°`, `Ratio`) | `A8_aftc` (`Fast / Bsk` `°`, `Ratio`) | `A9_rl_rta` (`Fast / Bsk` `°`, `Ratio`) | `A4_unstructured_rl` (`Fast / Bsk` `°`, `Ratio`) | LoC (`Fast / Bsk`) |
|---|---|---:|---:|---:|---:|---:|---:|
| `val_combined_0292c8602282` | `E40_worst_A10_and_A9` | `0.1823 / 0.1685` (`0.924×`) | `0.1953 / 0.1814` (`0.929×`) | `0.1321 / 0.1280` (`0.969×`) | `0.4152 / 0.3730` (`0.918×`) | `0.3895 / 0.3749` (`0.966×`) | `0 / 0` |
| `val_combined_7be5b5dbddbd` | `E40_worst2_A4` | `0.1265 / 0.1291` (`1.021×`) | `0.1323 / 0.1346` (`1.017×`) | `0.1028 / 0.1045` (`1.016×`) | `0.3074 / 0.2942` (`0.954×`) | `0.7132 / 0.6871` (`0.948×`) | `0 / 0` |
| `val_combined_be132966b587` | `E39_worst_catastrophic_LoC` | `0.0801 / 0.0829` (`1.035×`) | `0.0844 / 0.0886` (`1.050×`) | `0.0616 / 0.0616` (`0.999×`) | `0.2219 / 0.2296` (`1.051×`) | `0.3334 / 0.3375` (`1.018×`) | `0 / 0` |
| `val_combined_e29539947673` | `E40_worst4_A10` | `0.1376 / 0.1371` (`0.997×`) | `0.1401 / 0.1396` (`0.997×`) | `0.1124 / 0.1117` (`0.994×`) | `0.2430 / 0.2199` (`0.943×`) | `0.3085 / 0.2967` (`0.972×`) | `0 / 0` |
| `val_nominal_d6293a76d4d3` | `E40_worst2_A10` | `0.1199 / 0.1215` (`1.014×`) | `0.1567 / 0.1559` (`0.995×`) | `0.0826 / 0.0849` (`1.028×`) | `0.3067 / 0.3116` (`1.019×`) | `0.2542 / 0.2633` (`1.039×`) | `0 / 0` |
| `val_partial_eff_26c17f71aba6` | `E40_worst_A4_and_A9` | `0.0362 / 0.0357` (`0.988×`) | `0.0374 / 0.0375` (`1.002×`) | `0.0400 / 0.0391` (`0.979×`) | `0.3634 / 0.3722` (`1.000×`) | `0.3837 / 0.3595` (`0.976×`) | `0 / 0` |

**Takeaway:** Sim-to-sim discrepancy between `FastRK4` and `Basilisk 2.12.2` is negligible (`GMR_reg = 0.9948×..1.0002×`, `100.0%` LoC concordance across `612` pairs). Unlike `A9_rl_rta` (`max 2.09×`) and `A4_unstructured_rl` (`max 1.81×`), gated `A10_ccr_v3` never exceeded `1.0782×` raw ratio across all `288` pairs.

---

## 2. Software-in-the-Loop Deployment-Fidelity Sensitivity Sweeps (`H8`, `6,120` Episodes)

All five `H8` sweep dimensions ran on the `n = 36` panel across `A10_ccr_v3` (`8` seeds = `288` eps per setting) and classical comparators `A7Z_zero_residual`, `A3_strong_classical`, and `A8_aftc` (`36` eps per setting) ([`p9_h8_sweeps_summary.csv`](../../experiments/E041_p9_basilisk_and_h8/analysis/p9_h8_sweeps_summary.csv), [`p9_h8_sweeps.png`](../../experiments/E041_p9_basilisk_and_h8/plots/p9_h8_sweeps.png)):

### 2.1 RW Lag Multiplier & Control Loop Delay Sweeps (`5 Hz` Outer Loop, `dt = 0.2 s`)

| Sweep Setting | `A10_ccr_v3` LoC / Med / `GMR` (`RMST`) | `A3_strong_classical` LoC / Med / `GMR` | `A7Z_zero_residual` LoC / Med / `GMR` | `A8_aftc` LoC / Med / `GMR` |
|---|---|---|---|---|
| **Baseline (`1.0×` lag, `0 ms` delay)** | `0.0%` (`0/288`) / `0.0404°` / `1.0000×` (`5.42 s`) | `0.0%` / `0.0441°` / `1.0000×` | `0.0%` / `0.0441°` / `1.0000×` | `0.0%` / `0.0322°` / `1.0000×` |
| **RW lag `0.5×`** | `0.0%` (`0/288`) / `0.0400°` / `0.9955×` (`5.37 s`) | `0.0%` / `0.0439°` / `0.9983×` | `0.0%` / `0.0439°` / `0.9983×` | `0.0%` / `0.0324°` / `0.9986×` |
| **RW lag `2.0×`** | `0.0%` (`0/288`) / `0.0406°` / `0.9950×` (`5.40 s`) | `0.0%` / `0.0445°` / `0.9994×` | `0.0%` / `0.0445°` / `0.9994×` | `0.0%` / `0.0339°` / `1.0040×` |
| **RW lag `3.0×`** | `0.0%` (`0/288`) / `0.0403°` / `0.9887×` (`5.40 s`) | `0.0%` / `0.0447°` / `0.9949×` | `0.0%` / `0.0447°` / `0.9949×` | `0.0%` / `0.0335°` / `0.9988×` |
| **Delay `1 step` (`200 ms`)** | `0.0%` (`0/288`) / `0.0403°` / `0.9736×` (`5.42 s`) | `0.0%` / `0.0444°` / `0.9778×` | `0.0%` / `0.0444°` / `0.9778×` | `0.0%` / `0.0324°` / `0.9808×` |
| **Delay `2 steps` (`400 ms`)** | **`12.5%` (`36/288`)** / `0.9549°` / `11.065×` (`24.02 s`) | `11.1%` (`4/36`) / `0.9637°` / `10.295×` | `11.1%` (`4/36`) / `0.9637°` / `10.295×` | `0.0%` (`0/36`) / `0.2621°` / `4.154×` (`6.28 s`) |

### 2.2 Sensor Quantisation, Unmodeled Sensor Bias & Policy Weight Precision Sweeps

| Sweep Setting | `A10_ccr_v3` LoC / Med / `GMR` | `A3_strong_classical` LoC / Med / `GMR` | `A7Z_zero_residual` LoC / Med / `GMR` | `A8_aftc` LoC / Med / `GMR` |
|---|---|---|---|---|
| **Quantisation `16-bit`** (`ST 5e-5 rad`, `G 1e-5`, `T 0.01`, `M 5e-8`) | `0.0%` / `0.0401°` / `0.9992×` | `0.0%` / `0.0441°` / `0.9996×` | `0.0%` / `0.0441°` / `0.9996×` | `0.0%` / `0.0335°` / `1.0021×` |
| **Quantisation `12-bit`** (`ST 5e-4 rad`, `G 1e-4`, `T 0.05`, `M 2e-7`) | `0.0%` / `0.0403°` / `1.0015×` | `0.0%` / `0.0441°` / `1.0019×` | `0.0%` / `0.0441°` / `1.0019×` | `0.0%` / `0.0347°` / `1.0089×` |
| **Quantisation `10-bit`** (`ST 1.5e-3 rad`, `G 5e-4`, `T 0.20`, `M 5e-7`) | `0.0%` / `0.0547°` / `1.0539×` | `0.0%` / `0.0480°` / `1.0238×` | `0.0%` / `0.0480°` / `1.0238×` | `0.0%` / `0.0410°` / `1.0791×` |
| **Unmodeled Gyro Bias `1 mrad/s`** | `0.0%` / `0.0403°` / `0.9996×` | `0.0%` / `0.0440°` / `0.9996×` | `0.0%` / `0.0440°` / `0.9996×` | `0.0%` / `0.0322°` / `0.9996×` |
| **Unmodeled Gyro Bias `3 mrad/s`** | `0.0%` / `0.0403°` / `0.9993×` | `0.0%` / `0.0440°` / `0.9987×` | `0.0%` / `0.0440°` / `0.9987×` | `0.0%` / `0.0322°` / `1.0005×` |
| **Unmodeled ST Bias `0.05°`** | `0.0%` / `0.0715°` / `1.2108×` | `0.0%` / `0.0730°` / `1.1958×` | `0.0%` / `0.0730°` / `1.1958×` | `0.0%` / `0.0599°` / `1.2535×` |
| **Unmodeled ST Bias `0.15°`** | `0.0%` / `0.1629°` / `1.9762×` | `0.0%` / `0.1643°` / `1.8962×` | `0.0%` / `0.1643°` / `1.8962×` | `0.0%` / `0.1537°` / `2.1697×` |
| **Unmodeled ST Bias `0.30°`** | `0.0%` / `0.3066°` / `3.2902×` | `0.0%` / `0.3096°` / `3.1145×` | `0.0%` / `0.3096°` / `3.1145×` | `0.0%` / `0.3019°` / `3.6814×` |
| **Policy Precision `float32`** (`A10` only) | `0.0%` / `0.0404°` / `1.0000×` | `—` | `—` | `—` |
| **Policy Precision `int8`** (`A10` only) | `0.0%` / `0.0403°` / `0.9996×` | `—` | `—` | `—` |

**Interpretation:** `A10_ccr_v3` sustains `0.0%` LoC and `GMR_reg <= 1.054×` across all RW lag multipliers (`0.5×–3.0×`), `1`-step (`200 ms`) loop delay, `10/12/16-bit` sensor quantisation, `<= 3 mrad/s` unmodeled gyro bias (rejected online by the MEKF), and `float32`/`int8` policy weight quantization (`0.9996×`). Unmodeled static star-tracker boresight biases add linearly to closed-loop attitude error without destabilizing any arm. At `2`-step (`400 ms`) outer-loop delay, phase-margin erosion causes shared LQR/ESO oscillation (`12.5%` LoC `A10`, `11.1%` LoC `A3`/`A7Z`).

---

## 3. Desktop-Python Host Computational Feasibility (`C-15`)

Measured over `800` closed-loop control steps in Python on the host workstation ([`p9_host_cycle_times.csv`](../../experiments/E041_p9_basilisk_and_h8/analysis/p9_host_cycle_times.csv)):

| Arm Group | Steps | Step Mean (`ms`) | Step Median (`ms`) | Step p95 (`ms`) | Step p99 (`ms`) | Share of `200 ms` (`5 Hz`) Step | Multi-Ep Mean (`ms`) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`A10_ccr_v3`** | `800` | `1.891` | `1.858` | `2.843` | `3.293` | `1.65%` | `1.959` |
| `A7Z_zero_residual` | `800` | `1.917` | `1.829` | `2.719` | `3.121` | `1.56%` | `2.088` |
| `A3_strong_classical` | `800` | `1.034` | `0.787` | `2.048` | `2.402` | `1.20%` | `1.672` |
| `A8_aftc` | `800` | `1.420` | `1.332` | `2.026` | `2.392` | `1.20%` | `1.492` |

*(Per `C-15`, these numbers establish **desktop-Python host computational feasibility** only and carry no real-time/embedded claim.)*

---

## 4. `V3-P10` Oracle Label Distribution & Yield Confirmation (Item 6, Dev Seeds `200..999` Only)

Audited on dev seeds `200..999` (`0` locked test seeds accessed) under the post-`AMEND-03` `PhysicalFeasibilityOracle` ([`p10_oracle_yield_confirmation.json`](../../experiments/E041_p9_basilisk_and_h8/analysis/p10_oracle_yield_confirmation.json), [`p10_oracle_yield_confirmation.csv`](../../experiments/E041_p9_basilisk_and_h8/analysis/p10_oracle_yield_confirmation.csv)):

| Region | 5 Ctrl Strata Yield (`mean` / `min`) | `hard_infeas_probe` (`n = 200`): Ctrl / Boundary / Infeasible | `mixed` (`n = 200`): Ctrl / Bnd / Inf | Pre-Planned `V3-P11` Draw Strategy (`>= 300` Ctrl Guaranteed) |
|---|---|---|---|---|
| **`test_ID`** | **`100.0%` / `100.0%`** | `24.5%` / **`24.0%`** / **`51.5%`** | `92.0%` / `3.0%` / `5.0%` | `5 × 60 = 300` ctrl + `450` `hard_infeas_probe` (`~108` bnd, `~232` inf) |
| **`test_OOD`** | **`96.0%` / `96.0%`** | `34.5%` / **`21.0%`** / **`44.5%`** | `91.5%` / `4.5%` / `4.0%` | Draw `65–75` per ctrl stratum filtered to `controllable` -> `300` ctrl (`5 × 60`) + `250` `hard_infeas_probe` (`~52.5` bnd, `~111.2` inf) |
| **`stress`** | `77.2%` / `77.0%` | `36.5%` / `18.0%` / `45.5%` | `63.0%` / `23.5%` / `13.5%` | Filter controllable draws to target `>= 150` (`300` ctrl planned from `~77.2%` yield + `200` probe) |

Both `test_ID` (`100.0%`) and `test_OOD` (`96.0%`) exceed the `>= 300` oracle-controllable sample target and meet all boundary (`>= 100` ID / `>= 50` OOD) and infeasible (`>= 100` ID / `>= 50` OOD) sample targets.
