# FAULT_REGION_MAP_V3.md — Parameterized Fault Manifold, Disjoint Splits & Oracle Label Audit

**Phase:** `V3-P4` (`E-32`, `AMEND-02`)  
**Source Module:** [`codes/v3/src/adcs/faults/space.py`](../src/adcs/faults/space.py)  
**Audit Experiment:** [`E032_p4_fault_space_audit`](../experiments/E032_p4_fault_space_audit/manifest.json) (`VALID (DEV)`, `git_dirty: false`)  
**Visualization:** [`region_map.png`](../experiments/E032_p4_fault_space_audit/region_map.png)

![Parameterized FaultSpace Region Partition & Feasibility Audit](../experiments/E032_p4_fault_space_audit/region_map.png)

---

## 1. 18-Dimensional Unit-Hypercube Parametrization (`u ∈ [0, 1]^18`)

Every fault sample `f` is deterministically decoded by `decode_unit_vector(u, region, stratum, sample_seed)` (`FaultSpace.sample` supports `method ∈ {"random", "sobol", "lhs"}`, emitting stable SHA-256 `fault_sample_id`s and `160.0 s` `ScenarioSpec`s):

| Index | Dimension(s) Controlled | Physical Audit & Plant Link (`spacecraft_config.yaml`) |
|---|---|---|
| `u[0]` | Mixed-stratum selector | Draws `nominal` (`15%`), `bias_stiction` (`20%`), `partial_eff` (`20%`), `combined` (`20%`), `mismatch` (`15%`), `hard_infeas_probe` (`10%`) |
| `u[1]` | Initial attitude error `deg` | `[10°, 60°]` across regions; well within RW capture momentum (`6.0 N·m·s`) |
| `u[2]` | Initial angular rate error `rad/s` | `[0.008, 0.030] rad/s` (`<= 0.50 N·m·s` body momentum vs `6.0 N·m·s` limit) |
| `u[3..6]` | Initial wheel momentum `h_init` (`N·m·s`) | Controllable `[0, 5.1]` leaves `>= 0.43 N·m·s` headroom above transient slew reserve (`<= 0.47 N·m·s`); `hard_infeas_probe` extends to `[4.2, 5.6]` |
| `u[7..9]` | Fault onset `s`, ramp `s`, duration mode | Onset `[10, 60] s` leaves `>= 100 s` in `160 s` episodes; `50%` abrupt / `50%` linear ramp `[5, 30] s`; `65%` persistent / `20%` windowed / `15%` intermittent |
| `u[10]` | Primary wheel / permutation index | Single-wheel `partial_eff`/`bias_stiction` hold out wheel `{2}` for `test_OOD` vs `{0, 1}` in `train`/`test_ID`; `combined` permutes faults across distinct wheels |
| `u[11..14]` | Stratum severity (`eff`, `bias`, `coulomb/stiction`, `inertia_dev`, probe family) | Max bias `0.040 N·m` + Coulomb `0.020 N·m` (`27%`–`40%` of `0.15 N·m` box); max `inertia_dev = 0.30` preserves principal inertia triangle inequality (`0.70 + 0.70 > 1.30`) |
| `u[15..17]` | Residual dipole (`±0.10 A·m²`), ST dropout dur (`[10, 60] s`), combined friction & lag (`0.85..2.50×`) | Consistent with LEO `IGRF-14` disturbance scale (`~3e-6 N·m`) and `tau_c = 0.1 s` RW lag |

---

## 2. Exact Disjoint Region Parameter Bounds (`REGION_SPECS`)

`test_ID` shares exact parameter intervals with `train` (drawing from disjoint seeds `10000..19999`), `val` occupies adjacent bracketing intervals (`5000..9999`), `test_OOD` occupies harder out-of-distribution severities/wheels/timings (`20000..29999`), `stress` probes extreme physical boundaries (`30000..39999`), and `test_reserve` alternates `test_ID`/`test_OOD` bounds under sealed seeds `40000..49999`:

| Parameter | `train` & `test_ID` | `val` (Adjacent) | `test_OOD` (Held-Out) | `stress` (Extreme Limit) |
|---|---|---|---|---|
| `rw_eff_brackets` | `[0.35, 0.85]` | `[0.28, 0.35] ∪ [0.85, 0.92]` | `[0.18, 0.28]` | `[0.10, 0.18]` |
| `rw_bias_mag_range` (`N·m`) | `[0.005, 0.025]` | `[0.025, 0.030]` | `[0.030, 0.036]` | `[0.036, 0.040]` |
| `rw_coulomb_range` (`N·m`) | `[0.003, 0.012]` | `[0.012, 0.015]` | `[0.015, 0.018]` | `[0.018, 0.020]` |
| Primary RW indices | `{0, 1}` | `{0, 1, 2}` | `{2}` *(held-out wheel)* | `{0, 1, 2}` |
| `onset_range_s` (`s`) | `[10.0, 35.0]` | `[35.0, 45.0]` | `[45.0, 55.0]` | `[55.0, 60.0]` |
| `ramp_range_s` (`s`, when ramped) | `[5.0, 15.0]` | `[15.0, 22.0]` | `[22.0, 27.0]` | `[27.0, 30.0]` |
| `st_dropout_dur_range_s` (`s`) | `[10.0, 25.0]` | `[25.0, 32.0]` | `[32.0, 42.0]` | `[42.0, 60.0]` |
| `inertia_dev_range` (`±frac`) | `[0.05, 0.16]` | `[0.16, 0.20]` | `[0.20, 0.26]` | `[0.26, 0.30]` |
| `rw_lag_scale_range` (`×`) | `[0.85, 1.40]` | `[1.40, 1.75]` | `[1.75, 2.15]` | `[2.15, 2.50]` |
| `init_att_deg_range` (`deg`) | `[10.0, 30.0]` | `[30.0, 36.0]` | `[36.0, 48.0]` | `[48.0, 60.0]` |
| `init_rate_rad_s_range` | `[0.008, 0.018]` | `[0.018, 0.022]` | `[0.022, 0.026]` | `[0.026, 0.030]` |
| `init_h_mag_range_nms` | `[0.0, 2.8]` | `[2.8, 3.6]` | `[3.6, 4.4]` | `[4.4, 5.1]` |
| `mtq_eff_range` | `[0.50, 1.00]` | `[0.40, 0.50]` | `[0.25, 0.40]` | `[0.15, 0.25]` |
| `combined_fault_count` | `2` | `2` | `3` | `3` |

*(Verified by `test_region_parameter_disjointness_and_inertia_validity`.)*

---

## 3. Oracle Feasibility Label Distribution (`E-32`, Dev Audit Seeds `500..899`, `4,000` Samples)

Every single sample was scored by the trajectory-independent `PhysicalFeasibilityOracle` (`delta_b = 0.05`) without running closed-loop simulations or touching test seeds (`10000..49999`):

| Region | Controllable Strata (`nominal`, `bias_stiction`, `partial_eff`, `combined`, `mismatch`, `5×100` each) | `hard_infeas_probe` (`n=100`: `ctrl / bnd / inf`) | `mixed` (`n=200`: `ctrl / bnd / inf`) | `mixed` Signed Margin (`p10 / p50 / p90`) |
|---|---|---|---|---|
| **`train`** | **`100.0%` controllable (`500/500`)** | `21.0% / 23.0% / 56.0%` | `91.5% / 2.5% / 6.0%` | `+0.524 / +0.712 / +0.856` |
| **`val`** | **`100.0%` controllable (`500/500`)** | `19.0% / 25.0% / 56.0%` | `91.5% / 2.5% / 6.0%` | `+0.369 / +0.437 / +0.494` |
| **`test_ID`** | **`100.0%` controllable (`500/500`)** | `21.0% / 23.0% / 56.0%` | `91.5% / 2.5% / 6.0%` | `+0.524 / +0.712 / +0.856` |
| **`test_OOD`** | **`100.0%` controllable (`500/500`)** | `16.0% / 29.0% / 55.0%` | `91.5% / 2.5% / 6.0%` | `+0.224 / +0.297 / +0.353` |
| **`stress`** | **`100.0%` controllable (`500/500`)** | `14.0% / 30.0% / 56.0%` | `91.0% / 3.0% / 6.0%` | `+0.094 / +0.167 / +0.216` |

- **Confirmatory Sample-Size Sufficiency (`RESEARCH_PROTOCOL_V3.md` §7.1):** Because all five controllable strata achieve `100.0%` oracle-controllable yield and `hard_infeas_probe` produces `23%–29%` `boundary` + `55%–56%` `infeasible` yields, drawing `n >= 60` per each of the `5` controllable strata (`300` controllable) + `n = 450` `hard_infeas_probe` (`~104` boundary, `~252` infeasible) in `test_ID` and `n = 200` `hard_infeas_probe` (`~58` boundary, `~110` infeasible) in `test_OOD` cleanly exceeds every §7 sample-size target.

---

## 4. Cryptographic Test-Lock Workflow (`§6.1`)

1. All calls to `FaultSpace.sample(region)` for `region ∈ {"test_ID", "test_OOD", "stress", "test_reserve"}` invoke `TestLockGuard.verify_and_log` prior to generating samples.
2. Requires: (a) git tag `v3-protocol-freeze`, (b) clean git working tree (ignoring only `TEST_UNLOCK.json` & `TEST_ACCESS_LOG.md`), (c) matching SHA-256 digests in `freeze_manifest_hashes`, (d) researcher-created [`TEST_UNLOCK.json`](../../docs/research/TEST_UNLOCK.json) (created at `V3-P10` via [`unlock_test.py`](../scripts/unlock_test.py)), (e) `reserve_amendment_id` if accessing `test_reserve`, and (f) zero prior `(candidate_set_id, region)` entries in [`TEST_ACCESS_LOG.md`](../../docs/research/TEST_ACCESS_LOG.md).
3. Quarantined seeds `100..109` and cross-region seed blocks are unconditionally rejected everywhere.
