# `V3-P9` Basilisk Non-Learned Arms & Harness Preparation Notes

Prepared during `E-40` execution (`commit 419429d`) and finalized post-`E-40` prior to `V3-P9` execution. Zero frozen-candidate or RL Basilisk runs executed prior to `E-40` review.

## 1. Environment & Compatibility Smoke Check (`basilisk_nonlearned_smoke.py`)
- **Python / Simulator Runtime:** `E:\Education\Master\Final_Project\codes\v2\.venv_bsk\Scripts\python.exe` (`Python 3.11.15`, Basilisk `2.12.2`, `is_basilisk_available() == True`), adding `E:\Education\Master\Final_Project\codes\v3\src` to `sys.path`.
- **Single-Threaded `20 s` (`100` steps @ `5 Hz`) Nadir Pointing Check (`15°` initial attitude offset, `seed=220`):**
  - `A3_strong_classical` (`use_kulhavy_directional_forgetting=True`): `14.998° -> 2.322°`
  - `A3_v2_estimator` (`use_kulhavy_directional_forgetting=False`): `14.998° -> 2.328°`
  - `A7Z_zero_residual` (`use_kulhavy_directional_forgetting=True`): `14.998° -> 2.322°`
  - `A8_aftc` (`c10_lam22_fast`, `use_kulhavy_directional_forgetting=True`): `14.994° -> 0.405°`
- All `4` non-learned `v3` controllers execute cleanly on `BasiliskBackend` ([`backend.py`](../../src/adcs/simulation/basilisk/backend.py)) with `CapabilityEstimatorConfig` honored (`A3` `True` vs `A3_v2_estimator` `False`).

## 2. Planned `V3-P9` Harness Specification (After Freeze Review)
1. **Frozen `val/dev` Subset (`n >= 30`):** Sampled strictly from `val`/`dev` (`bias_stiction`, `combined`, worst-case `val` cases, zero `test_ID`/`test_OOD`/`stress`), comparing `FastSimulatorBackend` vs `BasiliskBackend` (`RMS_bsk / RMS_fast`, recovery delta, LoC concordance) across `A3_strong_classical`, `A3_v2_estimator`, `A7Z_zero_residual`, `A8_aftc`, and frozen `A10_ccr_v3` (`A10a_clean_obs`).
2. **Implementability Sweeps ([`RESEARCH_PROTOCOL_V3.md`](../../RESEARCH_PROTOCOL_V3.md) §2.4 `H8`):**
   - RW lag scale `{0.5, 1.0, 2.0, 3.0}`
   - Control delay `{0, 1, 2}` steps (`{0, 200, 400} ms`)
   - Sensor quantisation (star tracker / gyro / tachometer) & unmodeled sensor bias
   - Policy weight quantization (`float32`, `int8`)
   - Desktop-Python host cycle time (`mean`, `p99` ms — labelled *desktop-Python host computational feasibility* per `C-15`, never embedded/flight RT).
