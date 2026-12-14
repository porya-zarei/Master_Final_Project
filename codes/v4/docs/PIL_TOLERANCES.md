# PIL Numerical & Discontinuity-Crossing Tolerances (`PIL_TOLERANCES.md` — `FROZEN at v4-pil-freeze`)

**Status:** `FROZEN at v4-pil-freeze` (`2026-12-13`). Canonical dual-target acceptance thresholds mirrored from validated [`codes/v3/docs/pil/PIL_TOLERANCES.md`](../../v3/docs/pil/PIL_TOLERANCES.md) and extended to `T1` (`NUCLEO-H563ZI` `float32`), `T2` (`Raspberry Pi 5` `float32` + `float64`), and cross-target `P-H1 / P-H6`.

| Test Scope | Signal / Metric | Absolute Tolerance | Relative Tolerance | Reference Value / Basis (`E-43`) |
|---|---|---:|---:|---|
| **Open-Loop Golden Replay (`>= 50` eps)** (`T1 f32`, `T2 f32` vs Host C99 `f32`) | `rw_torque_cmd_nm` | `<= 1.0e-04 N·m` | `<= 0.067%` FS (`0.15 N·m`) | `E-43` C4 host obs.: `6.590e-06 N·m`. |
| **Open-Loop Golden Replay (`>= 50` eps)** | `mtq_dipole_cmd_am2` | `<= 2.0e-02 A·m²` | `<= 1.0%` FS (`2.0 A·m²`) | `E-43` C4 obs.: `1.126e-02 A·m²` at `ep=47, seed=8807, k=456` (`<= 2.2e-07 N·m` physical torque under `1/\|\|B\|\|²`). |
| **Open-Loop Golden Replay** | `tau_rl_gated_nm` | `<= 1.0e-04 N·m` | `<= 0.67%` of `eps_g` (`0.015`) | `E-43` C4 obs.: `7.029e-06 N·m`. |
| **Open-Loop Golden Replay** | `rho` / `alpha` / `gamma_obs` | `5e-3 / 1e-4 / 1e-4` | `0.5% / 0.01% / 0.01%` | `E-43` C4 obs.: `1.679e-03 / 2.086e-07 / 5.960e-08`. |
| **Closed-Loop Mode L (`P-H1` vs Host C99 `f32`)** | `median \|ΔRMS\|` / `max \|ΔRMS\|` | `<= 2.0e-03° / <= 1.0e-02°` | `<= 1.0%` | `E-43` C6 C99 UDP: `1.610e-05°`; C3 `f32`: `med 9.215e-06°`, `max 6.56e-04°`. |
| **Closed-Loop Mode L Safety (`P-H1`)** | LoC flips / `M3` (`±1` step) | `0` flips / `>= 99.0%` | `—` | `E-43` C3 & C6: `0` flips, `100.00%` `M3` agreement. |
| **Target `T2` `float64` (`P-H6` vs `v3` Python `f64`)** | `max \|ΔRMS\|` | `<= 1.0e-09°` | `<= 1e-7%` | `E-43` C2 obs.: `4.556e-10°` (`max \|Δrw\| = 2.592e-14 N·m`). |
| **Cross-Target `T1 f32` vs `T2 f32` (`P-H6`)** | `median \|ΔRMS\|` / LoC flips | `<= 2.0e-03°` / `0` flips | `<= 1.0%` | Consistent IEEE-754 single-precision (`fpv5-sp-d16` vs `ARMv8 NEON/FP`). |

## Documented Discontinuity-Crossing Rule (`float32` Hard Thresholds)

When two IEEE-754 single-precision implementations (`fpv5-sp-d16` Cortex-M33 vs `x86_64` SSE2 vs Cortex-A76 FMA) evaluate across a non-smooth branch (RW saturation + weak-field `1/||B||²` MTQ overflow division, `rho` deadzone turn-on `sc = 0.06`, or `M3` persistence threshold), a single-step LSB difference (~`1e-7`) can shift a switch by one step or scale MTQ demand by `~4×10⁴` (`E-43` C4 `ep=47, seed=8807, k=456`). Any isolated outlier passes if and only if **all four invariants hold**:
1. Resulting physical body-torque delta satisfies `|Δtau_mtq| + |Δtau_rw| <= 1.0e-05 N·m` (or a single-step `<= 1 Δt` hysteresis offset);
2. `0` persistent supervisor mode divergences across the episode (`M3` timing diff `<= 1` step in `>= 99%` of runs);
3. Closed-loop episode parity satisfies `median |ΔRMS| <= 0.002°`, `max |ΔRMS| <= 0.01°`, and `0` LoC flips;
4. Every such step is logged `(target, seed, step_k, signal, mechanism)` in the phase report.
