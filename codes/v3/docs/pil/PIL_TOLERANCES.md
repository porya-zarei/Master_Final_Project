# PIL Numerical & Hardware-Link Parity Tolerances (`CCR v3 → V4`)

This engineering specification documents the canonical per-signal **absolute and relative** parity tolerances derived from `E-43` (Parts C2–C6, `val` split seeds `8500..8839`) together with a deterministic discontinuity-crossing rule, serving as the baseline acceptance specification frozen at `v4-pil-freeze` (mirrored in `codes/v4/docs/PIL_TOLERANCES.md`).

| Verification Stage | Signal / Metric | Absolute Tolerance | Relative Tolerance | Physical Rationale & Observed `E-43` Value |
|---|---|---:|---:|---|
| **C2 NumPy Ref Extraction** (`float64` vs `torch`) | Attitude `max \|ΔRMS\|` | `<= 1.0e-09°` | `<= 1e-7 %` | Bit-faithful matrix/quaternion parity across `40` rollouts; obs. `4.556e-10°` (`max \|Δrw\| = 2.592e-14 N·m`). |
| **C3 `float32` Precision Study** (`240` eps) | `median \|ΔRMS\|` / `max` | `<= 2.0e-03°` / `1.0e-02°` | `<= 1.0%` of `RMS` | Sub-MEKF (`0.0158°`) margin; obs. `median 9.215e-06°`, `max 6.56e-04°`. |
| **C3 Covariance Integrity** | `MEKF` & `RLS` `min eig` | `> 0.0` (`0` non-PD steps) | `—` | Positive-definite `Kulhavý` + Joseph covariance (`192,000` steps); obs. `MEKF 4.113e-09`, `RLS 5.062e-06`. |
| **C3 Safety Supervisor & LoC** | LoC flips / `M3` (`<= 1` step) | `0` flips / `>= 99.0%` | `—` | Obs. `0/240` LoC flips, `100.00%` `M3` step agree, `99.991%` gate agree. |
| **C4 Open-Loop Golden Replay** (`40k` steps) | `rw_torque_cmd_nm` | `<= 1.0e-04 N·m` | `<= 0.067%` FS (`0.15 N·m`) | Obs. `6.590e-06 N·m`. |
| **C4 Open-Loop Golden Replay** (`40k` steps) | `mtq_dipole_cmd_am2` | `<= 2.0e-02 A·m²` | `<= 1.0%` FS (`2.0 A·m²`) | Accounts for `1/||B||²` amplification under RW saturation (`obs. 1.126e-02 A·m²` at `ep=47, seed=8807, k=456` = `<= 2.2e-07 N·m` physical torque). |
| **C4 Open-Loop Golden Replay** | `tau_rl_gated_nm` | `<= 1.0e-04 N·m` | `<= 0.67%` of `eps_g` (`0.015`) | Obs. `7.029e-06 N·m`. |
| **C4 Open-Loop Golden Replay** | `rho` / `alpha` / `gamma_obs` / `mode` | `5e-3 / 1e-4 / 1e-4 / 0` | `0.5% / 0.01% / 0.01%` FS | Obs. `1.679e-03 / 2.086e-07 / 5.960e-08 / 0` mismatches. |
| **C6 SIL & V4 Mode L PIL** | Closed-loop `median / max \|ΔRMS\|` | `<= 2.0e-03° / <= 1.0e-02°` | `<= 1.0%`, `0` ctrl LoC | Obs. C99 UDP `max 1.610e-05°` (`4/4` eps), Python UDP `2.221e-04°` (`60/60` eps). |

## Documented Rule for Discontinuity & Threshold Crossings Under `float32`

Single-step open-loop deltas exceeding nominal `float32` rounding noise (~`1e-6`) occur only near hard algorithmic switches (actuator saturation clamping, `rho`/`M3` hysteresis boundaries, or weak-field `1/||B||²` MTQ overflow division as in `E-43` C4 `ep=47, seed=8807, k=456`). Any isolated step outlier passes acceptance if **all four conditions hold**:
1. Induced physical body-torque discrepancy satisfies `|Δtau_mtq| + |Δtau_rw| <= 1.0e-05 N·m` (or `1` discrete control-step timing offset at hysteresis edges);
2. `0` persistent supervisor `mode` divergences (`<= 1` step transition shift in `>= 99%` of episodes);
3. Closed-loop trajectory parity preserves `0` controllable LoC flips and `median |ΔRMS| <= 0.002°`, `max |ΔRMS| <= 0.01°`;
4. Every such step is logged with seed, step index `k`, and physical mechanism in the phase verification report.
