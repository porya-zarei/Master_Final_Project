# E-43 Part C2 — Pure-NumPy Deploy Controller Equivalence & Export

- **Exported artifacts:** `codes/v3/src/adcs/deploy/artifacts/a10_seed90001_actor.npz` (`3f532c3db50615cb...`), `codes/v3/src/adcs/deploy/artifacts/a10_seed90001_actor.onnx` (IR v8, opset 17)
- **Seeds:** `8500..8519 (val split ONLY)` (40 rollouts, 32,000 closed-loop steps across A10_ccr_v3 and A7Z_zero_residual)
- **Worst `max |Delta command|`:** `6.537e-12` (threshold `<= 1.0e-9`)
- **Worst `max |Delta att_err_deg|`:** `4.556e-10 deg` (threshold `<= 1.0e-9 deg`)
- **Verdict:** **PASS** (`40/40`, `0` supervisor mode mismatches)

| Arm | Episodes | Max `|d_rw_cmd|` (N*m) | Max `|d_mtq_cmd|` (A*m^2) | Max `|d_att|` (deg) | Mode Mismatches | Pass (`<= 1e-9`) |
|---|---|---|---|---|---|---|
| `A10_ccr_v3` | 20 | 9.298e-15 | 6.423e-12 | 3.726e-10 | 0 | PASS |
| `A7Z_zero_residual` | 20 | 2.592e-14 | 6.537e-12 | 4.556e-10 | 0 | PASS |
