# E-43 Part C6 — UDP SIL Lockstep Harness Results

Fresh `val` seeds `8810..8839` (`FastSimulatorBackend`, 30 eps/arm/condition) and `8810..8815` (`BasiliskBackend` via `.venv_bsk`, 6 eps/arm/condition).

## Zero-Delay Lockstep vs In-Process Parity (60 rollouts)
- **Python UDP (`float32`):** `max |dRMS| = 2.221e-04 deg`, `max |dPeak| = 2.064e-04 deg`, `LoC agree = True`, `max |dM3| = 0 steps`
- **WSL2 C99 `ccr_sil_server` UDP parity:** tested=True, eps=4, max_dRMS=1.609676240613145e-05, loc_agree=True

## FastSimulatorBackend Link Sweep (30 val eps per arm per condition)

| Condition | Delay (ms) | Jitter (ms) | Loss (%) | A10 Med RMS (deg) | A10 LoC | A7Z Med RMS (deg) | A7Z LoC | Watchdog Trips (A10/A7Z) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `d0_j0_p0` | 0 | 0 | 0% | 0.0522 | 3/30 | 0.0538 | 3/30 | 0/0 |
| `d0_j0_p1` | 0 | 0 | 1% | 0.0516 | 3/30 | 0.0538 | 3/30 | 0/0 |
| `d0_j10_p0` | 0 | 10 | 0% | 0.0522 | 3/30 | 0.0538 | 3/30 | 0/0 |
| `d0_j25_p0` | 0 | 25 | 0% | 0.0522 | 3/30 | 0.0538 | 3/30 | 0/0 |
| `d50_j0_p0` | 50 | 0 | 0% | 0.0496 | 3/30 | 0.0538 | 3/30 | 0/0 |
| `d50_j10_p0` | 50 | 10 | 0% | 0.0502 | 3/30 | 0.0539 | 3/30 | 0/0 |
| `d50_j25_p0` | 50 | 25 | 0% | 0.0524 | 3/30 | 0.0540 | 3/30 | 0/0 |
| `d100_j0_p0` | 100 | 0 | 0% | 0.0529 | 3/30 | 0.0542 | 3/30 | 0/0 |
| `d100_j10_p0` | 100 | 10 | 0% | 0.0531 | 3/30 | 0.0541 | 3/30 | 0/0 |
| `d100_j10_p1` | 100 | 10 | 1% | 0.0527 | 3/30 | 0.0542 | 3/30 | 0/0 |
| `d100_j25_p0` | 100 | 25 | 0% | 0.0532 | 3/30 | 0.0542 | 3/30 | 0/0 |
| `d200_j0_p0` | 200 | 0 | 0% | 0.0501 | 3/30 | 0.0542 | 3/30 | 0/0 |
| `d200_j10_p0` | 200 | 10 | 0% | 0.0500 | 3/30 | 0.0543 | 3/30 | 0/0 |
| `d200_j25_p0` | 200 | 25 | 0% | 0.0499 | 3/30 | 0.0546 | 3/30 | 0/0 |

## BasiliskBackend Link Sweep (6 val eps per arm per condition)

| Condition | Delay (ms) | Jitter (ms) | Loss (%) | A10 Med RMS (deg) | A10 LoC | A7Z Med RMS (deg) | A7Z LoC |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `d0_j0_p0` | 0 | 0 | 0% | 0.0449 | 0/6 | 0.0603 | 0/6 |
| `d0_j0_p1` | 0 | 0 | 1% | 0.0448 | 0/6 | 0.0603 | 0/6 |
| `d100_j10_p0` | 100 | 10 | 0% | 0.0447 | 0/6 | 0.0607 | 0/6 |
| `d200_j25_p0` | 200 | 25 | 0% | 0.0477 | 0/6 | 0.0611 | 0/6 |
