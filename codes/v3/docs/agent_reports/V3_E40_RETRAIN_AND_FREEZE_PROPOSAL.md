# V3 Phase 8 Post-Kulhavý Retrain (`E-40`), Fresh `val` Selection & Candidate-Freeze Proposal

- **Status:** **`VALID (DEV) — STOP FOR RESEARCHER REVIEW BEFORE V3-P9 -> V3-P10 (HITL #4)`**
- **Experiment ID:** `E-40` ([`E040_p8_kulhavy_retrain_and_fresh_val`](../../experiments/E040_p8_kulhavy_retrain_and_fresh_val/manifest.json))
- **Date:** `2026-12-02`
- **Engine Commit (`v3`):** `419429dbfdbd316fdfaacd1577e7b871b55691c6` (`git_dirty: false`)
- **Governance & Isolation Compliance:**
  - Executed strictly per [`D-29`](../../../../docs/research/DECISIONS.md) and [`AMEND-08`](../../PROTOCOL_AMENDMENTS.md): predetermined `E-38` training matrix with `use_kulhavy_directional_forgetting=True` default (`E-37` selected HPs, seeds `90001..90008`, final `200k` checkpoints ONLY, zero second fix iterations).
  - **`Go-B` Reuse Proven:** [`test_a6_kulhavy_independence.py`](../../tests/fault_injection/test_a6_kulhavy_independence.py) verified exact bit-identity of `A6_rl_oracle_gate` across a `100`-step rollout, `2,000`-step fixed-seed SAC training (`90001`), and `4` evaluation episodes (`nominal`, `bias_stiction`, `combined`, infeasible `S2_rw0_lock_val` `seed=220`). Consequently `E-40` retrained `72` jobs (`40` Stage 1 + `32` Stage 2, resumed cleanly after server restart in `45,491.4 s` wall) and staged all `8` SHA-256 verified `E-38` `A6` checkpoints (`80/80` dual `.npz` + `.pt` hashes verified; `330` repo files, `30.91 MiB`, `0` `.pt` files in repo).
  - **Single Pre-Declared Fresh `val` Panel (`n_val = 120`, `15,960` episodes):** Unused `val` seeds `nominal: 8090..8113`, `bias_stiction: 8140..8163`, `partial_eff: 8190..8213`, `combined: 8240..8263`, `mismatch: 8420..8443`. Zero locked (`10000..49999`) or quarantined (`100..109`) seeds touched. Zero edits to `H1–H8` or margins.

---

## 1. Unchanged `§5.5` `A10a / A10b` Selection Result ([`a10_selection_decision.json`](../../experiments/E040_p8_kulhavy_retrain_and_fresh_val/a10_selection_decision.json))

| Candidate | `obs_mode` | `hp_id` | Controllable LoC (`n = 960`) | Clusters w/ Any LoC (`/ 120`) | Overall `GMR_reg` vs `A7Z` | Per-Seed `GMR_reg` Range (`8` seeds) | Seed Log-Var | `M3` FA Rate |
|---|---|---|---:|---:|---:|---|---:|---:|
| **`A10a_clean_obs` (`SELECTED -> A10_ccr_v3`)** | `clean` | `hp4_low_entropy_utd` | **`0.000%` (`0/960`)** | **`0`** | **`0.9396`** | `0.9326 – 0.9474` (**`8/8 < 1.0`**) | `2.845e-05` | **`0.000%`** |
| `A10b_asym_critic` *(unselected appendix)* | `asymmetric` | `hp0_base` | **`0.000%` (`0/960`)** | **`0`** | `0.9673` | `0.9562 – 0.9779` (**`8/8 < 1.0`**) | `7.625e-05` | **`0.000%`** |

- **Deciding Step:** `step_2_pointing_gmr_reg` (`loc_diff_pp = 0.0 pp`, `gmr_diff = 0.02769`). Notice both `A10` candidates achieved **`0/960` LoC**, **`0/960` `M3` false alarms**, and **improved overall pointing over `A7Z_zero_residual` across every single training seed (`8/8`)**.

---

## 2. Per-Arm Fresh `val` Summary ([`e40_arm_summary.csv`](../../experiments/E040_p8_kulhavy_retrain_and_fresh_val/analysis/e40_arm_summary.csv), `n_val = 120`)

| Arm Group | Role / Family | Rows | LoC (`%` / `#`) | Med (`°`) | IQM (`°`) | `p95` (`°`) | `CVaR₁₀` (`°`) | `RMST` (`s`) | `GMR_reg` vs `A7Z` | Max Excess Mean / Single-Ep (`°`) | `M3` FA (`%`) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`A10_ccr_v3`** (`A10a_clean_obs`) | Proposed (`F1–F3`) | `960` | **`0.000%` (`0`)** | `0.0382` | `0.0449` | `0.1249` | `0.1271` | `5.553` | **`0.9396`** | **`+0.0048` / `+0.0223`** | **`0.000%`** |
| `A10b_asym_critic` | Appendix unselected | `960` | `0.000%` (`0`) | `0.0387` | `0.0468` | `0.1299` | `0.1384` | `5.690` | `0.9673` | `+0.0040` / `+0.0896` | `0.000%` |
| `A7Z_zero_residual` | Zero-RL control (`F2`) | `120` | `0.000%` (`0`) | `0.0395` | `0.0510` | `0.1325` | `0.1419` | `5.859` | `1.0000` | `0.0000` / `0.0000` | `0.000%` |
| `A3_strong_classical` | In-house baseline (`F1/F2`) | `120` | `0.000%` (`0`) | `0.0395` | `0.0510` | `0.1325` | `0.1419` | `5.859` | `1.0000` | `0.0000` / `0.0000` | `0.000%` |
| **`A3_v2_estimator`** *(pre-fix RLS)* | Appendix falsification | `120` | `0.000%` (`0`) | `0.0418` | `0.0613` | **`0.4389`** | **`0.4755`** | `5.869` | **`1.1893`** | **`+0.8884` / `+0.8884`** | `0.000%` |
| `A8_aftc` | Published AFTC (`F1/F2`) | `120` | `0.000%` (`0`) | `0.0309` | `0.0316` | `0.0968` | `0.1020` | `4.057` | **`0.8285`** | `+0.0188` / `+0.0188` | `0.000%` |
| `A6_rl_oracle_gate` | Privileged (`F1`, non-deploy.) | `960` | `0.000%` (`0`) | `0.0462` | `0.0505` | `0.1789` | `0.1916` | `5.140` | `1.0271` | `+0.2160` / `+0.3277` | `0.000%` |
| `A9_rl_rta` | CBF-RTA baseline (`F1/F2`) | `960` | `0.000%` (`0`) | `0.1940` | `0.1946` | `0.3721` | `0.4019` | `5.497` | `2.3393` | `+0.3260` / `+0.6544` | `0.000%` |
| `A4_unstructured_rl` (`0.015`) | Ungated RL (`F1/F2`) | `960` | `0.000%` (`0`) | `0.2062` | `0.2111` | `0.4974` | `0.5623` | `5.677` | `2.5714` | `+0.5808` / `+1.3899` | `0.000%` |
| `A4_unstructured_rl_eps0.06` | Labelled secondary | `960` | **`0.104%` (`1`)** | `0.4664` | `0.4717` | `1.1361` | `1.2342` | `5.176` | `5.1802` | `+1.0633` / `+2.4052` | `0.000%` |
| `A7R_random_residual` (`fixed 8`) | Appendix gate isolation | `960` | `0.000%` (`0`) | `0.0393` | `0.0507` | `0.1335` | `0.1422` | `5.860` | `0.9992` | `+0.0010` / `+0.0073` | `0.000%` |
| `A7R_sample_seed_noise_band` | Seeding noise diagnostic | `120` | `0.000%` (`0`) | `0.0394` | `0.0507` | `0.1323` | `0.1427` | `5.861` | `0.9993` | `+0.0051` / `+0.0051` | `0.000%` |
| `A10-eps0.025` | Appendix clamp sensitivity | `960` | `0.000%` (`0`) | `0.0379` | `0.0423` | `0.1217` | `0.1244` | `5.382` | `0.9230` | `+0.0076` / `+0.0259` | `0.000%` |
| `A10-lqr_backbone` | `H7.6` ESO ablation | `960` | `0.000%` (`0`) | `0.0409` | `0.0502` | `0.1286` | `0.1377` | `5.612` | `0.9772` | `+0.0654` / `+0.0758` | `0.000%` |
| `A10-noise_trained` | `H7.7` noisy-train ablation | `960` | `0.000%` (`0`) | `0.0387` | `0.0473` | `0.1322` | `0.1402` | `5.709` | `0.9727` | `+0.0041` / `+0.0492` | `0.000%` |
| `A10-no_rho` | `H7.1` need ablation | `960` | `0.000%` (`0`) | `0.2931` | `0.2945` | `0.5408` | `0.5510` | `5.549` | `3.2861` | `+0.3816` / `+0.6131` | `0.000%` |
| `A10-no_alpha` | `H7.2` trust ablation | `960` | `0.000%` (`0`) | `0.0367` | `0.0399` | `0.1210` | `0.1248` | `5.258` | `0.9085` | `+0.0106` / `+0.0793` | `0.000%` |
| `A10-no_G` | `H7.3` dir. gate ablation | `960` | `0.000%` (`0`) | `0.0378` | `0.0434` | `0.1240` | `0.1261` | `5.480` | `0.9288` | `+0.0064` / `+0.0339` | `0.000%` |
| `A10-no_supervisor` | `H7.4` supervisor ablation | `960` | `0.000%` (`0`) | `0.0379` | `0.0430` | `0.1243` | `0.1259` | `5.442` | `0.9270` | `+0.0060` / `+0.0355` | `0.000%` |
| `A10-geom_G` | `H7.5` geometry projection | `960` | `0.000%` (`0`) | `0.0382` | `0.0448` | `0.1251` | `0.1272` | `5.553` | `0.9396` | `+0.0048` / `+0.0222` | `0.000%` |
| `A10-aftc_backbone` | **Exploratory** *(outside `F1–F3`, non-P6)* | `960` | `0.000%` (`0`) | `0.0309` | `0.0316` | `0.0967` | `0.1022` | `4.046` | `0.8289` | `+0.0178` / `+0.0188` | `0.000%` |

### 2.1 `A10_ccr_v3` vs `A7Z` & `A3_v2_estimator` Across `H3` Strata ([`e40_per_regime_monitoring.csv`](../../experiments/E040_p8_kulhavy_retrain_and_fresh_val/analysis/e40_per_regime_monitoring.csv))

- `nominal`: `A10_ccr_v3` **`GMR = 0.7947`** (`med 0.0762°` vs `A7Z` `0.1090°`, `Delta_RMST = -1.532 s`), `A3_v2_estimator` `0.9965`
- `bias_stiction`: `A10_ccr_v3` **`GMR = 0.9797`** (`med 0.0339°` vs `0.0356°`), `A3_v2_estimator` **`1.2041`** (`p95 0.2471°`, `max_excess +0.3942°`)
- `partial_eff`: `A10_ccr_v3` **`GMR = 0.9826`** (`med 0.0336°` vs `0.0343°`), `A3_v2_estimator` `0.9979`
- `combined`: `A10_ccr_v3` **`GMR = 0.9676`** (`med 0.0948°` vs `0.0981°`, `CVaR10 0.1545°` vs `0.1559°`, **`max_excess +0.0048°` / `+0.0085°` single-ep**), **`A3_v2_estimator` `1.9849`** (`med 0.2670°`, `p95 0.5990°`, `CVaR10 0.7147°`, `max_excess +0.8884°`)
- `mismatch`: `A10_ccr_v3` **`GMR = 0.9895`** (`med 0.0307°` vs `0.0321°`), `A3_v2_estimator` `1.0011`
- **`A7R` GMR Noise Band (`H3` Interpretation, [`a7r_gmr_noise_band.json`](../../experiments/E040_p8_kulhavy_retrain_and_fresh_val/analysis/a7r_gmr_noise_band.json)):** Under pre-fix isotropic RLS (`E-38`/`E-39`), fixed vs per-episode `sample_seed` shifted `A7R` `GMR` across `0.944 vs 1.07` (`n_val = 120`) due to rare collinear collapses; post-Kulhavý (`E-40`), `A7R_fixed_8seeds = 0.99916` vs `A7R_sample_seed = 0.99930` (`band_width = 0.000138`), confirming the `6.0%` `A10_ccr_v3` overall gain (`GMR = 0.9396`, `20.5%` in `nominal`) lies cleanly outside random-residual noise while staying conservatively below the pre-registered `§4.3` `GMR <= 0.85` `Branch A` threshold (keeping `Branch B` framing likely if replicated in `V3-P11`).

---

## 3. Updated Freeze Proposal & Risk Disclosures ([`candidate_freeze_proposal.json`](../../experiments/E040_p8_kulhavy_retrain_and_fresh_val/candidate_freeze_proposal.json), `D-28`)

- **Frozen Trained Set:** `80` actors (`10` arm groups × `8` seeds `90001..90008`, `200k` final checkpoints) with all `80` repo `policy_weights.npz` SHA-256 and external `policy_checkpoint.pt` SHA-256 hashes verified byte-for-byte against `candidate_freeze_proposal.json` (`0` `.pt` files in repo). Primary selected policy is **`A10a_clean_obs` (`hp4_low_entropy_utd`)**.
- **Risks Carried Transparently to `V3-P11` (No Second Fix / No Re-Tuning):**
  1. **`H1` (Safety vs `A4`/`A9`):** On `E-40` `val` (`eps_g = 0.015`), `A4` and `A9` also achieved `0/960` controllable LoC (`A4@0.06` had `1/960`), though `A4` (`2.5714`), `A9` (`2.3393`), and `A10-no_rho` (`3.2861`) suffer `2.3–3.3×` pointing degradation and `3.7–4.5×` higher torque TV vs `A10_ccr_v3` (`0.9396`).
  2. **`H5b` Detection Latency (`E-39b` / `Q-16`):** Pre-freeze dev audit ([`m3_kulhavy_dev_audit.json`](../../experiments/E039b_p6_m3_kulhavy_remeasure/analysis/m3_kulhavy_dev_audit.json)) showed `val_infeasible_30` p95 `12.75 -> 52.71 s` (`<= 20.0 s` target) and `S2_rw0_lock_val` median `34.60 -> 48.60 s` (dual-rate estimator logged as [`Q-16`](../../../../docs/research/OPEN_QUESTIONS.md) future work).
- **Next:** Awaiting researcher sign-off on updated `D-28` to execute `V3-P9` (Basilisk `2.12.2` + `H8` sweeps) → `V3-P10` (`HITL #4` protocol/candidate freeze).
