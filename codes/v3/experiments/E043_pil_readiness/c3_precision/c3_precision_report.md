# E-43 Part C3 — Float64 to Float32 Numerical Precision Study

- **Episodes:** `240` `val` episodes (`seeds 8520..8759`: `120` ID-like ctrl5 + `80` mixed + `40` hard_infeas_probe)
- **Overall Pre-Declared Criterion Verdict (`float32`):** **PASS**

| Pre-Declared Criterion | Threshold | Measured (`float32`) | Verdict |
|---|---|---|---|
| Pointing `median |Delta RMS|` | `<= 0.00200 deg` | `0.000009 deg` (p95 `0.00010`, max `0.00066`) | **PASS** |
| Loss-of-control flips | `0` / `240` | `0` / `240` | **PASS** |
| `M3` trigger timing (`<= 1` step) | `>= 99.0%` | `100.00%` | **PASS** |
| Covariance PD checks (`MEKF` & `RLS`) | `0` non-PD steps | `0` (`MEKF=0`, `RLS=0`) | **PASS** |

## Conditioning Telemetry (`float32` Across 192,000 Steps)
- **MEKF `P_6x6`:** `min_eig = 4.113e-09`, `max_cond = 1.794e+03`, `max_asym = 8.709e-15`
- **Kulhavy RLS `P_2x2`:** `min_eig = 5.062e-06`, `max_cond = 1.554e+04`
- **Gate activation agreement:** `99.991%`; `median |Delta Peak| = 0.000000 deg` (max `0.00113 deg`)

## Exploratory Post-Training Quantization (`int8` Actor Only, Labelled Exploratory)
- `median |Delta RMS| = 0.000189 deg` (p95 `0.02614`, max `0.27137`), LoC flips = `0`, `M3 <= 1 step` = `98.75%`, gate agree = `99.832%`.
