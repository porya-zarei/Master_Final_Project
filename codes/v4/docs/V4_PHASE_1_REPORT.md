# V4 Phase 1 Report — No-Hardware PEH Harness, `ICD_V4` Codecs & SIL Regression (`E-44`)

- **Phase:** `V4-P1` (`D-37`, [`RESEARCH_PROTOCOL_V4.md`](../RESEARCH_PROTOCOL_V4.md))
- **Registry Row:** [`E-44`](../../../docs/research/EXPERIMENT_REGISTRY.md) — **VALID (DEV, ENGINEERING)**
- **Artifacts:** [`codes/v4/experiments/E044_peh_sil_regression/`](../experiments/E044_peh_sil_regression/) (`e44_summary.json`, `e44_report.md`, `c6_regression.csv`, `v4_mode_l.csv`, `v4_mode_rt.csv`, `v4_fault_injection.csv`)
- **Total Runtime:** `3498.53 s` (`58 min 18.5 s` across `312` full `160 s` SIL/in-process baseline episodes, `12` Mode RT/L `20 s` runs, and `4` fault-injection episodes)
- **Frozen Science Check:** `git diff --stat v3 -- codes/v1 codes/v2 codes/v3` is empty; `0` locked test-region (`10000..49999`) or quarantined (`100..109`) seeds touched.

---

## 1. Deliverables Implemented

1. **C99 `ICD_V4` Core & Host SIL Server (`codes/v4/icd/`):**
   - [`ccr_icd_v4.h`](../icd/ccr_icd_v4.h): Exact packed little-endian wire structs matching [`ICD_V4.md`](ICD_V4.md) (`12 B` header, `16 B` `HELLO_REQ`, `128 B` `HELLO_RSP`, `48 B` `CFG_RESET`, `16 B` `CFG_ACK`, `104 B` `SENSOR_FRAME`, `80 B` `ACTUATOR_FRAME`, `96 B` `TELEMETRY`, `24 B` `HEARTBEAT`) guarded by `_Static_assert`.
   - [`ccr_crc_v4.{h,c}`](../icd/ccr_crc_v4.c): IEEE CRC-32 (`0xEDB88320`) for UDP datagrams, CCITT-FALSE CRC-16 (`0x1021`, init `0xFFFF`) for serial/COBS framing, and standalone SHA-256 (`ccr_sha256_v4`) for dynamic runtime hashing of both the host executable and the `float32` `ccr_weights_seed90001.h` weight arrays (`expected_f32_weights_sha256 = 9488a11252532cfa2e84c282c48512f1ccfa0a3dc60c68ee253235e69c689651`).
   - [`ccr_cobs.{h,c}`](../icd/ccr_cobs.c): Zero-overhead COBS encoder/decoder with `0x00` packet delimiter and malformed-packet rejection.
   - [`ccr_v4_sil_server.c`](../icd/ccr_v4_sil_server.c) & [`Makefile`](../icd/Makefile): Host C99 reference server supporting `--udp <port>` and `--tcp-cobs <port>`, `CLOCK_MONOTONIC` timestamps, `N_miss = 2` safe fallback hold/decay, stale `seq` rejection, NaN/Inf telemetry guard, and direct linking against read-only [`codes/v3/embedded/`](../../v3/embedded/).
   - [`test_icd_v4.c`](../icd/test_icd_v4.c): Compiled cleanly under `-std=c99 -O2 -Wall -Wextra -Werror` and `-fsanitize=address,undefined` (`crc_ok: true`, `sha256_ok: true`, `cobs_fuzz: 1000`).

2. **Python PEH Harness (`codes/v4/peh/`):**
   - [`icd_v4.py`](../peh/icd_v4.py): Exact Python struct codecs, COBS encoder/decoder, CRC-16/CRC-32, `expected_f32_weights_sha256` verification from [`a10_seed90001_actor.npz`](../../v3/src/adcs/deploy/artifacts/a10_seed90001_actor.npz), and strict `HELLO` hash gate (`HelloMismatchError`).
   - [`transport.py`](../peh/transport.py): `UdpTransport`, `TcpCobsTransport` (virtual-serial COBS+CRC16 over TCP loopback), `ImpairedTransport` (deterministic packet drop/corruption injection), and NTP-style `CLOCK_MONOTONIC` ping-pong offset calibration.
   - [`runner.py`](../peh/runner.py): Lockstep (`Mode L`) and real-time wall-clock paced (`Mode RT`) episode runner sharing [`evaluate_sil_trajectory`](../peh/runner.py) with [`run_inproc_float32_baseline`](../peh/runner.py), plus `ExternalSilServer` subprocess management.

3. **Automated Tests (`codes/v4/tests/`):**
   - [`test_icd_v4_fuzz.py`](../tests/test_icd_v4_fuzz.py): Wire size checks, standard CRC vectors (`0x29B1` / `0xCBF43926`), `600` randomized frame/COBS/CRC fuzz cases, `HELLO` hash gate pass/mismatch checks, and stale-seq drop test.
   - [`test_v4_p1_sil_regression.py`](../tests/test_v4_p1_sil_regression.py): End-to-end SIL lockstep tests over both UDP and TCP-COBS for `A10_ccr_v3` and `A7Z_zero_residual`.

---

## 2. `E-44` Verification Results

### 2.1 `E-43` C6 Baseline Reproduction (`val` seeds `8810..8839`, `d0_j0_p0`, `72` episodes)

| Transport | Arms | Episodes (`n`) | Median `|dRMS|` (`deg`) | Max `|dRMS|` (`deg`) | LoC Agree | Max `|dM3|` (steps) | Mean RTT (`us`) | `P-H1` Verdict |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `UDP` (`CRC-32`) | `A10_ccr_v3`, `A7Z_zero_residual` | `60` | `8.272e-06` | `2.015e-04` | `60/60` (`True`) | `0` | `189.6` | **PASS** |
| `TCP-COBS` (`CRC-16`) | `A10_ccr_v3`, `A7Z_zero_residual` | `12` (`8810..8815`) | `1.134e-05` | `1.364e-04` | `12/12` (`True`) | `0` | `408.3` | **PASS** |
| **Combined `C6`** | `A10` + `A7Z` | **`72`** | **`8.443e-06`** | **`2.015e-04`** | **`72/72` (`True`)** | **`0`** | — | **PASS** (`<= 0.002°` med, `<= 0.01°` max) |

### 2.2 Fresh `V4` Seed Block `Mode L` SIL Parity vs In-Process Float32 (`val` seeds `70000..70059`, `120` episodes)

| Arm | Episodes (`n`) | Median `|dRMS|` (`deg`) | Max `|dRMS|` (`deg`) | LoC Count (`C99 / Py`) | LoC Agree | Mean RTT (`us`) | Host C99 Step Mean / Max (`us`) | `P-H1` Verdict |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `A10_ccr_v3` | `60` | `5.221e-06` | `4.465e-05` | `0 / 0` | `60/60` (`True`) | `490.8` | `16.69 / 236.397` | **PASS** |
| `A7Z_zero_residual` | `60` | `4.181e-06` | `5.825e-04` | `0 / 0` | `60/60` (`True`) | `491.9` | `11.34 / 342.583` | **PASS** |
| **Combined `Mode L`** | **`120`** | **`5.064e-06`** | **`5.825e-04`** | **`0 / 0`** | **`120/120` (`True`)** | — | **`<= 342.583`** | **PASS** |

*Note: Target step durations above are WSL2 host-measured execution times on developer hardware and are NOT target MCU or SBC WCET bounds.*

### 2.3 `Mode RT` Wall-Clock Pacing & Windows PEH Jitter Baseline (`seeds 70000..70002`, `20 s`, `6` runs)

| Transport | Seed | Stratum | `Mode L` RMS (`deg`) | `Mode RT` RMS (`deg`) | `|dRMS|` (`deg`) | Mean / P99 / Max RTT (`us`) | Max PEH Jitter (`ms`) | Jitter Flagged (`> 5 ms`) |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `udp` | `70000` | `nominal` | `21.999489` | `21.999489` | `0.0` | `815.8 / 1379.9 / 1440.8` | `4.262` | `False` |
| `tcp_cobs` | `70000` | `nominal` | `21.999489` | `21.999489` | `0.0` | `902.0 / 1476.3 / 1754.8` | `0.046` | `False` |
| `udp` | `70001` | `bias_stiction` | `21.914321` | `21.914321` | `0.0` | `746.5 / 1181.7 / 1278.8` | `0.048` | `False` |
| `tcp_cobs` | `70001` | `bias_stiction` | `21.914321` | `21.914321` | `0.0` | `995.4 / 1482.3 / 1562.4` | `0.040` | `False` |
| `udp` | `70002` | `partial_eff` | `23.838045` | `23.838045` | `0.0` | `710.0 / 1071.5 / 1375.4` | `0.020` | `False` |
| `tcp_cobs` | `70002` | `partial_eff` | `23.838045` | `23.838045` | `0.0` | `981.3 / 1374.4 / 1404.7` | `2.418` | `False` |

All `6/6` `Mode RT` runs matched their `Mode L` trajectories to `0.0°` RMS difference (`LoC agree = True`, `0` jitter spikes above the `5 ms` Windows PEH warning threshold; max observed PEH pacing jitter `4.262 ms`, max RTT `1754.8 us`).

### 2.4 `P-H5` Transport & Process Fault Injection (`seed 70010`, `20 s`, `4` scenarios)

| Scenario | Dropped / Corrupted | Watchdog Trips | Final RMS (`deg`) | Final Peak (`deg`) | Recovered Finite |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `drop_burst_gt_nmiss` (`steps 10..13`) | `4 / 0` | `2` | `25.110` | `36.025` | **`True`** |
| `crc_corrupt_burst` (`steps 20..22`) | `0 / 3` | `1` | `25.126` | `36.025` | **`True`** |
| `nan_sensor_inject` (`steps 30..32`) | `0 / 0` | `0` | `24.330` | `36.025` | **`True`** |
| `mid_episode_kill_restart` (`step 45`) | `0 / 0` | `0` | `24.122` | `36.025` | **`True`** |

*(Note: Seed `70010` `partial_eff` over the first `20 s` window starts from a `36.025°` slew initial transient, so steady-window RMS `24.1–25.1°` simply reflects the short `20 s` settle window and remains finite with `0` NaNs and prompt watchdog recovery across all 4 stress scenarios.)*

---

## 3. Quality Gates & Isolation

- `ruff check codes/v4`: Passed (`0` errors).
- `python -m mypy --explicit-package-bases --ignore-missing-imports codes/v4/peh codes/v4/scripts/run_e44_v4_p1_sil.py codes/v4/tests`: Passed (`0` issues across `7` files).
- `python -m pytest codes/v4/tests`: Passed (`6 passed`, covering struct sizes, CRC vectors, `600` frame/COBS/CRC fuzz tests, `HELLO` hash gate, and UDP + TCP-COBS SIL parity).
- `wsl make -C .../codes/v4/icd clean all test test_san`: Passed (`-Wall -Wextra -Werror` and `-fsanitize=address,undefined` clean, `1,000` C99 COBS fuzz iterations).
- `git diff --stat v3 -- codes/v1 codes/v2 codes/v3`: Empty (v1–v3 untouched).
- `python codes/v3/scripts/audit_final.py`: Passed (`all_ok: true`).

## 4. Next Phase Readiness

Ready to proceed to **`V4-P2`**: **T1 (`NUCLEO-H563ZI`) CMake + `STM32CubeH5` firmware bring-up, `arm-none-eabi-gcc` zero-soft-double audit, automated `flash_and_verify.py` (`STM32_Programmer_CLI` + `HELLO` over `COM18`), `DWT->CYCCNT` timing benchmark, and `>= 50`-episode USB VCP golden-vector replay**.
