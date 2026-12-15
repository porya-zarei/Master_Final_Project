# V4 Phase 7 Report — Sensor & Actuator Realism Study on Live Hardware (`E-50`)

- **Phase:** `V4-P7` (`Secondary / Exploratory PIL-4 Realism Study`, branch `v4`, frozen under tag `v4-pil-freeze` / [`P4_SEALED_MANIFEST.json`](../P4_SEALED_MANIFEST.json))
- **Experiment ID:** `E-50` (`VALID (EXPLORATORY / SECONDARY PIL-4 REALISM, ENGINEERING)`)
- **Disjoint V4 Seeds (`75000..75014`):** `15` stratified controllable `160 s` scenarios (`3` per stratum across `nominal`, `bias_stiction`, `partial_eff`, `combined`, `mismatch`) × `2` arms (`A10_ccr_v3`, `A7Z_zero_residual`) × `3` PEH realism profiles (`ideal_baseline`, `realism_nominal`, `realism_severe`) × `2` live hardware targets (`T1 NUCLEO-H563ZI` `COM18`, `T2-RT Raspberry Pi 5` `ccr_t2_f32 :55400`) = **`180` total live `Mode L` hardware episodes** (`wall_time_s = 2,482.9 s`).
- **Isolation:** Implemented strictly inside [`codes/v4/peh/realism.py`](../peh/realism.py) and [`codes/v4/scripts/run_e50_pil_realism.py`](../scripts/run_e50_pil_realism.py); `0` edits to `codes/v1..v3/` or `P4_SEALED_MANIFEST.json` (`33/33` hashes intact).

---

## 1. PEH Realism Profiles (`codes/v4/peh/realism.py`)

| Parameter | `ideal_baseline` | `realism_nominal` | `realism_severe` |
|---|---|---|---|
| Star-tracker latency + update jitter | `0` steps (`0%`) | `1` step + `10%` `+1`-step | `1` step + `35%` `+1`-step |
| Sensor ADC bit depth (`ST`, `gyro`, `mag`, `RW spd`) | Unquantized (`f64→f32` wire) | `12-bit` (`4,096` levels) | `10-bit` (`1,024` levels) |
| Gyro oversampling & `5 Hz` averaging | `1×` | `5×` sub-samples averaged | `5×` sub-samples averaged |
| Magnetometer blanking while MTQ active (`\|\|m_{k-1}\|\| > 0.05 A·m²`) | Disabled (`0` steps) | Enabled (`400/800` med steps) | Enabled (`400/800` med steps) |
| Effective time-multiplexed MTQ duty fraction | `1.00` | `0.75` | `0.60` |
| RW torque DAC quantization + extra actuator loop lag `τ_lag` | Unquantized, `0 ms` | `12-bit` (`4,096`), `30 ms` | `10-bit` (`1,024`), `60 ms` |
| MTQ PWM levels across `[-2.0, 2.0] A·m²` | Continuous | `64` levels | `16` levels |

---

## 2. Executive Summary & Realism Degradation (`e50_summary.json`)

Every single episode (`180/180`) remained **finite with `0` Losses of Control (`0/180` LoC, `UB95 = 18.104%` per `n = 15` cell)** across both `A10_ccr_v3` and `A7Z_zero_residual` on both `T1` and `T2-RT`:

| Target | Profile | Arm | `LoC` (`UB95`) | Med RMS (°) | p95 RMS (°) | Max RMS (°) | `GMR vs ideal` `[95% CI]` | Med Mag Blanked Steps |
|---|---|---|---:|---:|---:|---:|---|---:|
| `T2-RT f32` | `ideal_baseline` | `A10` | `0/15` (`18.104%`) | `0.033977` | `0.094567` | `0.096802` | `1.0000` | `0` |
| `T2-RT f32` | `ideal_baseline` | `A7Z` | `0/15` (`18.104%`) | `0.035387` | `0.125770` | `0.129924` | `1.0000` | `0` |
| `T2-RT f32` | `realism_nominal` | `A10` | `0/15` (`18.104%`) | `0.056093` | `0.226144` | `0.231992` | `1.2677` `[1.1293, 1.4612]` | `400` |
| `T2-RT f32` | `realism_nominal` | `A7Z` | `0/15` (`18.104%`) | `0.053179` | `0.201945` | `0.241647` | `1.1967` `[1.0795, 1.3612]` | `400` |
| `T2-RT f32` | `realism_severe` | `A10` | `0/15` (`18.104%`) | `0.196710` | `0.438980` | `0.451984` | `2.6965` `[2.4492, 3.0164]` | `400` |
| `T2-RT f32` | `realism_severe` | `A7Z` | `0/15` (`18.104%`) | `0.178861` | `0.564887` | `0.817571` | `2.6636` `[2.2669, 3.1644]` | `400` |
| `T1 f32` | `ideal_baseline` | `A10` | `0/15` (`18.104%`) | `0.033977` | `0.094572` | `0.096805` | `1.0000` | `0` |
| `T1 f32` | `ideal_baseline` | `A7Z` | `0/15` (`18.104%`) | `0.035387` | `0.125770` | `0.129924` | `1.0000` | `0` |
| `T1 f32` | `realism_nominal` | `A10` | `0/15` (`18.104%`) | `0.048596` | `0.224029` | `0.226277` | `1.2535` `[1.1206, 1.4504]` | `400` |
| `T1 f32` | `realism_nominal` | `A7Z` | `0/15` (`18.104%`) | `0.053179` | `0.202110` | `0.241647` | `1.1968` `[1.0805, 1.3597]` | `400` |
| `T1 f32` | `realism_severe` | `A10` | `0/15` (`18.104%`) | `0.187294` | `0.426263` | `0.595758` | `2.7023` `[2.4491, 3.0149]` | `400` |
| `T1 f32` | `realism_severe` | `A7Z` | `0/15` (`18.104%`) | `0.198837` | `0.577941` | `0.588618` | `2.6661` `[2.2506, 3.1649]` | `400` |

---

## 3. Paired `A10_ccr_v3` vs. `A7Z_zero_residual` Attribution Under Realism (`e50_attribution.csv`)

| Target | Profile | `n_pairs` | `A10` / `A7Z` LoC | `A10` / `A7Z` Med RMS (°) | `GMR(A10 / A7Z)` `[95% CI]` | `p_raw` | `p_Holm` |
|---|---|---:|---|---:|---|---:|---:|
| `T2-RT f32` | `ideal_baseline` | `15` | `0 / 0` | `0.033977 / 0.035387` | **`0.9383`** `[0.8919, 0.9782]` | `0.000427` | **`0.002563`** |
| `T2-RT f32` | `realism_nominal` | `15` | `0 / 0` | `0.056093 / 0.053179` | `0.9940` `[0.9568, 1.0286]` | `0.890381` | `0.908386` |
| `T2-RT f32` | `realism_severe` | `15` | `0 / 0` | `0.196710 / 0.178861` | `0.9499` `[0.8612, 1.0449]` | `0.106995` | `0.427979` |
| `T1 f32` | `ideal_baseline` | `15` | `0 / 0` | `0.033977 / 0.035387` | **`0.9383`** `[0.8899, 0.9795]` | `0.000427` | **`0.002563`** |
| `T1 f32` | `realism_nominal` | `15` | `0 / 0` | `0.048596 / 0.053179` | `0.9827` `[0.9446, 1.0211]` | `0.421204` | `0.908386` |
| `T1 f32` | `realism_severe` | `15` | `0 / 0` | `0.187294 / 0.198837` | `0.9510` `[0.8805, 1.0132]` | `0.302795` | `0.908386` |

### Key Scientific Insights
1. **Attribution Under Sensor/Actuator Realism:** Under `ideal_baseline`, `A10` reproduces the small residual refinement observed in `E-48` (`GMR_reg = 0.9383` `[0.8899, 0.9795]` on `T1`; `[0.8919, 0.9782]` on `T2-RT`, `p_Holm = 0.002563`). Under emulated sensor/actuator non-idealities (`1`-step ST latency, `12-bit`/`10-bit` sensor ADC & RW DAC quantization, `30–60 ms` actuator lag, and `400/800` MTQ-active `mag_valid` blanking steps), RMS error increases `1.20–2.70×` (`0.049–0.199°`) while both arms hold `0/180` LoC (`UB95 = 18.104%` per `n = 15` cell). **With `n = 15` scenarios per cell, no `A10` vs `A7Z` difference was detectable under emulated sensor/actuator non-idealities (`nominal` `0.9827` [`0.9446, 1.0211`] / `0.9940` [`0.9568, 1.0286`], `p_Holm = 0.908`; `severe` `0.9510` [`0.8805, 1.0132`] / `0.9499` [`0.8612, 1.0449`], `p_Holm = 0.428–0.908`; equivalence not tested). The residual was trained on idealized sensor models; realism-randomized training is future work.**
2. **Cross-Target Quantizer & Switching Sensitivity (`T1` vs. `T2-RT`):** On `ideal_baseline`, `T1` and `T2-RT` match within `med |ΔRMS| = 6.605e-08°` (`max 7.170e-06°`, `0` LoC flips). On `realism_nominal` (`12-bit`, `64`-level MTQ), `med |ΔRMS|` remains `1.071e-05°` (`max 0.010878°`). Under `realism_severe`, single-trajectory `T1` vs `T2` divergence (`med |ΔRMS| = 0.020657°`, `max = 0.244206°`) comes directly from **quantizer/switching sensitivity**: tiny `~1e-7` single-precision FMA rounding differences between Cortex-M33 (`fpv5-sp-d16`) and Cortex-A76 flip coarse `10-bit` ADC/DAC, `16`-level MTQ PWM, or `||m_{k-1}|| > 0.05` blanking thresholds on single threshold-crossing steps, without inducing any LoC flips or changing aggregate cross-target `GMR_vs_ideal` (`2.702` vs `2.697`).

---

## 4. Target Hardware Health (`2,482.9 s`)

- **`T1` (`NUCLEO-H563ZI` `COM18`, `4a2c4491...`):** `uptime_us` advanced continuously (`4,557,596,037 → 7,040,357,136 µs`, `+2,482.76 s`), **`0` IWDG resets**.
- **`T2-RT` (`Raspberry Pi 5`, `ccr_t2_f32` `54ff493f...`, `pid 3934 → 3934`):** **`0` minor / `0` major page faults (`minflt_delta = 0`, `majflt_delta = 0`)**, `vcgencmd get_throttled == throttled=0x0` pre and post (`52.1°C` post-run).
- *Scope Reminder (`C-12`, `C-15`):* All `E-50` evaluations use emulated sensor/actuator impairments on the host PEH driving physical target processors; zero HIL, flight-readiness, or certified claims are made.
