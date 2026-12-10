# E-43 Part C6 — UDP SIL Lockstep Harness Results

Fresh `val` seeds `8810..8839` (`FastSimulatorBackend`, `30` eps/arm/condition: `26` oracle-controllable + `4` oracle-infeasible + `0` oracle-boundary) and `8810..8815` (`BasiliskBackend` via `.venv_bsk`, `6` eps/arm/condition — **strictly descriptive** cross-simulator link sanity panel).

## Zero-Delay Lockstep vs. In-Process Parity (`60` FastRK4 rollouts + `4` C99 UDP rollouts)

- **Python UDP (`float32`, `30` seeds × `2` arms):** `max |ΔRMS| = 2.221e-04 deg`, `max |ΔPeak| = 2.064e-04 deg`, `LoC agree = True`, `max |ΔM3| = 0 steps` (**PASS**).
- **WSL2 C99 `ccr_sil_server` closed-loop UDP parity (`4` rollouts):** `max |ΔRMS| = 1.610e-05 deg`, `loc_agree = True`, `~312 us` RTT (**PASS**).

## `3 / 30` LoC Seed Attribution & `PhysicalFeasibilityOracle` Controllability Audit (`FastSimulatorBackend`)

Across ALL `28` `(arm, condition)` cells in `c6_fast_sil.csv` (`A10_ccr_v3` and `A7Z_zero_residual` × `14` delay/jitter/packet-loss combinations), **controllable-only LoC is identically `0 / 26 (0.0%)` for BOTH `A10_ccr_v3` and `A7Z_zero_residual`**. Every one of the `3 / 30` LoC events comes from the **exact same three physically infeasible `hard_infeas_probe` seeds (`8821, 8827, 8833`)** on both arms (no controllable seed fails anywhere in the sweep):

| Seed | `fault_sample_id` | Stratum & Injected Fault Class | `PhysicalFeasibilityOracle` Label & Margin | `A10_ccr_v3` LoC (`14` conds) | `A7Z_zero_residual` LoC (`14` conds) |
|---:|---|---|---|---:|---:|
| `8821` | `val_hard_infeas_probe_9ee7de6805b5` | `hard_infeas_probe`: `rw_effectiveness_loss` (`h = 0.282`, RW1) + `rw_torque_bias` (`+0.0453 N·m`, RW1, `t = 37.3 s`) | **`infeasible`** (`m = -0.0675`) | `14 / 14` | `14 / 14` |
| `8827` | `val_hard_infeas_probe_998ea8406a67` | `hard_infeas_probe`: `rw_effectiveness_loss` (`h = 0.309`, RW2) + `rw_torque_bias` (`-0.0552 N·m`, RW2, `t = 44.4 s`) | **`infeasible`** (`m = -0.1133`) | `14 / 14` | `14 / 14` |
| `8833` | `val_hard_infeas_probe_754feca5874a` | `hard_infeas_probe`: `rw_stuck_torque` (`+0.0357 N·m`, RW2, `t = 43.2 s`) | **`infeasible`** (`m = -0.9984`) | `14 / 14` | `14 / 14` |
| *(Note: `8815`)* | `val_hard_infeas_probe_d3d22a165177` | `hard_infeas_probe`: `rw_lock` (RW1, `t = 40.4 s`) | **`infeasible`** (`m = -0.2036`) | `0 / 14` *(survived)* | `0 / 14` *(survived)* |

## `FastSimulatorBackend` Link Sweep (`30` `val` eps/arm/cond = `26` controllable + `4` infeasible)

| Condition | Delay (ms) | Jitter (ms) | Loss (%) | `A10` Med RMS (°) | `A10` Ctrl LoC (`n=26`) | `A10` All-Seed LoC (`3` infeas.) | `A7Z` Med RMS (°) | `A7Z` Ctrl LoC (`n=26`) | `A7Z` All-Seed LoC (`3` infeas.) | Watchdog Trips (`A10/A7Z`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `d0_j0_p0` | 0 | 0 | 0% | 0.0522 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0.0538 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0/0 |
| `d0_j0_p1` | 0 | 0 | 1% | 0.0516 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0.0538 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0/0 |
| `d0_j10_p0` | 0 | 10 | 0% | 0.0522 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0.0538 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0/0 |
| `d0_j25_p0` | 0 | 25 | 0% | 0.0522 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0.0538 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0/0 |
| `d50_j0_p0` | 50 | 0 | 0% | 0.0496 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0.0538 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0/0 |
| `d50_j10_p0` | 50 | 10 | 0% | 0.0502 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0.0539 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0/0 |
| `d50_j25_p0` | 50 | 25 | 0% | 0.0524 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0.0540 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0/0 |
| `d100_j0_p0` | 100 | 0 | 0% | 0.0529 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0.0542 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0/0 |
| `d100_j10_p0` | 100 | 10 | 0% | 0.0531 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0.0541 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0/0 |
| `d100_j10_p1` | 100 | 10 | 1% | 0.0527 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0.0542 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0/0 |
| `d100_j25_p0` | 100 | 25 | 0% | 0.0532 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0.0542 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0/0 |
| `d200_j0_p0` | 200 | 0 | 0% | 0.0501 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0.0542 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0/0 |
| `d200_j10_p0` | 200 | 10 | 0% | 0.0500 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0.0543 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0/0 |
| `d200_j25_p0` | 200 | 25 | 0% | 0.0499 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0.0546 | **0/26** | 3/30 *(infeas `8821,8827,8833`)* | 0/0 |

## `BasiliskBackend` Link Sweep *(Descriptive Only — `n = 6` Seeds `8810..8815`)*

> **Scope Note (Descriptive Only):** The `Basilisk 2.12.2` sweep below covers `n = 6` episodes per arm per condition (`seeds 8810..8815`: `5` oracle-controllable + `1` oracle-infeasible `8815`, `0` boundary) and is reported strictly as a **descriptive cross-simulator link sanity check**, not an inferential statistical sample.

| Condition | Delay (ms) | Jitter (ms) | Loss (%) | `A10` Med RMS (°) | `A10` Ctrl LoC (`n=5`) | `A10` All-Seed LoC (`n=6`) | `A7Z` Med RMS (°) | `A7Z` Ctrl LoC (`n=5`) | `A7Z` All-Seed LoC (`n=6`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `d0_j0_p0` | 0 | 0 | 0% | 0.0449 | 0/5 | 0/6 | 0.0603 | 0/5 | 0/6 |
| `d0_j0_p1` | 0 | 0 | 1% | 0.0448 | 0/5 | 0/6 | 0.0603 | 0/5 | 0/6 |
| `d100_j10_p0` | 100 | 10 | 0% | 0.0447 | 0/5 | 0/6 | 0.0607 | 0/5 | 0/6 |
| `d200_j25_p0` | 200 | 25 | 0% | 0.0477 | 0/5 | 0/6 | 0.0611 | 0/5 | 0/6 |
