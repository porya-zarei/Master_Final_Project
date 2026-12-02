# `V3-P10` Protocol & Candidate Freeze Checklist (Pre-`HITL #4` Prep)

Prepared during `E-40` execution and updated post-`E-40`. Follow sequentially after `V3-P9` Basilisk validation and prior to unlocking `test_ID` / `test_OOD` / `stress`:

1. **Predetermined `E-40` Retrain & Fresh `val` Selection Complete:**
   - [x] `E-40` completed (`72` retrained `200k` final checkpoints + `8` SHA-verified `E-38` `A6` checkpoints under `Go-B`), mirrored to `codes/v3/experiments/E040_p8_kulhavy_retrain_and_fresh_val/` with **0** `.pt` files in git.
   - [x] Fresh `val` evaluation (`n_val = 120`, unused seeds `8090..8113`, `8140..8163`, `8190..8213`, `8240..8263`, `8420..8443`) run **once**, `A10a_clean_obs` selected over `A10b_asym_critic` by unchanged `§5.5` rule (`0.0%` LoC, `GMR_reg = 0.9396` vs `0.9673`), **zero** second fix iterations.
   - [x] All `80` `(policy_weights.npz, policy_checkpoint.pt)` dual SHA-256 hashes verified against `E040/candidate_freeze_proposal.json`.
   - [x] `H5` risk & `A7R` `n_val = 120` GMR noise band recorded transparently; `A3_v2_estimator` comparator included.

2. **`V3-P9` Sim-to-Sim (Basilisk `2.12.2`) & Implementability Complete:**
   - [ ] Frozen `A10_ccr_v3` (`A10a_clean_obs`) + `A3_strong_classical`, `A3_v2_estimator`, `A7Z_zero_residual`, `A8_aftc` evaluated on the `n >= 30` frozen `val/dev` panel inside `codes/v2/.venv_bsk` (`Fast` vs `Basilisk`).
   - [ ] Delay (`{0, 200, 400} ms`), RW lag (`{0.5, 1.0, 2.0, 3.0}`), quantization (`float32` / `int8`), and desktop-Python host cycle time (`mean`, `p99`) reported with `C-15` wording preserved.

3. **Analysis Script & Test-Lock Verification (`RESEARCH_PROTOCOL_V3.md` §6.3, §7.2.7):**
   - [x] `scripts/analyze_v3_confirmatory.py` dry-run verified on dev data (`e38_val_raw_episodes.csv` -> `15,840 -> 14,880` deduplicated rows) and on synthetic null/positive/negative confirmatory fixtures (`tests/evaluation/test_analysis_hygiene.py`).
   - [ ] Full `ruff check --no-cache src scripts tests`, `mypy src`, `pytest tests` pass with **0** failures; `git diff v2-final -- codes/v2` empty at freeze commit.

4. **Seal `[PLACEHOLDER — P8_FROZEN_CANDIDATES]` & Tag `v3-protocol-freeze` (`HITL #4`):**
   - [ ] Fill `[PLACEHOLDER — P8_FROZEN_CANDIDATES]` in `RESEARCH_PROTOCOL_V3.md`, log closing pre-freeze amendment in `PROTOCOL_AMENDMENTS.md`, finalize `D-28` (`APPROVED`), and commit with **clean** `git status`.
   - [ ] Populate `P10_SEALED_MANIFEST_TEMPLATE.json` with exact SHA-256 digests (`RESEARCH_PROTOCOL_V3.md`, `PROTOCOL_AMENDMENTS.md`, `spacecraft_config.yaml`, `analyze_v3_confirmatory.py`, `space.py`, `feasibility.py`, `metrics.py`, `confirmatory.py`, `capability.py`, and all frozen policies).
   - [ ] Stop for **HITL #4** researcher sign-off -> apply annotated git tag `v3-protocol-freeze` -> researcher-signed `docs/research/TEST_UNLOCK.json` for one-shot `V3-P11` execution.
