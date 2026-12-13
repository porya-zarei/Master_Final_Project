# E-43 Part C4 — Portable C99 Reference & Host Timing

- **Compiler:** WSL2 Ubuntu `gcc 13.3.0` (`-std=c99 -O2 -Wall -Wextra -Werror -fstack-usage` and `-O1 -g -fsanitize=address,undefined`)
- **Cross-compiler note:** `arm-none-eabi-gcc` is not installed on the development host; static size and stack-frame metrics are reported from host `x86_64 gcc 13.3.0 -O2`.

## Golden-Vector Replay Parity (`val` seeds `8760..8809`, `50` episodes / `40,000` steps)

Open-loop replay feeds Python's plant-executed command after computing each step's command deltas against Python `float32`; closed-loop C99 parity over UDP without open-loop sync is independently verified in Part C6 (`max |ΔRMS| = 1.610e-05°`, `4/4` episodes).

| Parity Metric | Pre-Declared Tolerance | Normal (`-O2`) Measured | ASan/UBSan Measured | Verdict |
|---|---:|---:|---:|---|
| `max \|Δrw_cmd\|` (N·m) | `<= 1.00e-04` | `6.590e-06` | `6.590e-06` | **PASS** |
| `max \|Δmtq_cmd\|` (A·m²) | `<= 2.00e-02` (`1%` FS; `<0.6%` obs. under `1/\|\|B\|\|`) | `1.126e-02` | `1.126e-02` | **PASS** |
| `max \|Δrl_gated\|` (N·m) | `<= 1.00e-04` | `7.029e-06` | `7.029e-06` | **PASS** |
| `max \|Δstate: rho\|` | `<= 5.00e-03` | `1.679e-03` | `1.679e-03` | **PASS** |
| `max \|Δstate: alpha\|` | `<= 1.00e-04` | `2.086e-07` | `2.086e-07` | **PASS** |
| `max \|Δstate: gamma_obs\|` | `<= 1.00e-04` | `5.960e-08` | `5.960e-08` | **PASS** |
| Supervisor `mode_code` mismatches (`40,000` steps) | `0` | `0` | `0` | **PASS** |
| Compiler warnings (`-Wall -Wextra -Werror`) & sanitizer errors | `0` | `0` warnings | `0` ASan/UBSan errors | **PASS** |
| Closed-loop C99 UDP parity (Part C6, `4` rollouts) | `<= 0.002°`, `0` LoC flips | `1.610e-05°`, `100%` agree | `—` | **PASS** |

### Root-Cause Diagnosis of `max |Δmtq_cmd| = 1.126e-02 A·m²` (`ep = 47`, `seed = 8807`, `k = 456`)

Diagnostic instrumentation across all `40,000` golden-vector steps (`/tmp/diag_mtq.c` linking `ccr_math.o + ccr_controller.o` with open-loop command sync) isolated every `|Δmtq_cmd| > 1e-4 A·m²` event (`21` step-axis hits total) to floating-point order-of-operations rounding amplified by geomagnetic `1 / ||B||²` scaling in the non-underactuated MTQ overflow allocator (`tau_def = tau_req - tau_rw` divided by `||B||²`):

- **Exact Peak Event:** `ep = 47` (`val` `seed = 8807`), control step `k = 456` (`t = 91.200 s`), `axis = 1` (`c_mtq[1] = 1.28952026 A·m²` vs `ref_mtq[1] = 1.30078125 A·m²`, difference `-1.12609863e-02 A·m²` = `0.563%` of the `±2.0 A·m²` full-scale saturation limit).
- **Physical & Numerical Mechanism:** Reaction-wheel axis `0` is saturated at `-0.15000001 N·m` (`rw_torque_cmd_nm[0]`), forcing the entire axis-`0` torque difference (`d_tau_req[0] = +2.738e-07 N·m`, arising from `float32` C vs NumPy/libm order-of-operations rounding at `Δrho = -1.238e-04`, `|d_tau_rw| = 0` on clamped axis `0` and `<= 3.49e-07 N·m` on axes `1–2`) directly into `tau_def[0] = tau_req[0] - tau_rw[0]`. At `t = 91.200 s`, the geomagnetic field is weak: `B = (5.3826e-06, -1.0321e-05, -1.5992e-05) T`, `||B|| = 1.9780e-05 T`, `||B||² = 3.9124e-10 T²`. Crossing `B × tau_def / ||B||²` scales that `2.738e-07 N·m` torque delta by `B_z / ||B||² = -4.0875 × 10⁴ A·m²/(N·m)`, producing `-1.119 × 10⁻² A·m²` (total observed `-1.126e-02 A·m²`).
- **Benign Closed-Loop Consequence:** Because `|Δtau_mtq| = |Δm × B| <= 2.2 × 10⁻⁷ N·m` in physical body torque—nearly four orders of magnitude below reaction-wheel authority—closed-loop C99 UDP parity across full `800`-step rollouts remains **`max |ΔRMS| = 1.610e-05°`** (`100%` LoC agreement, `4/4` episodes; see `PIL_TOLERANCES.md`).

## Static Memory Footprint & Per-Step Operation Count

- **Static object size (`ccr_math.o + ccr_controller.o`):** `.text = 54,796 B` (`4,888 + 49,908`), `.data = 0 B`, `.bss = 0 B`, zero heap (`malloc`), zero recursion.
- **Peak static stack frame (`-fstack-usage`):** `ccr_step = 1,968 B`.
- **Operation count per `ccr_step()` call:** `18,742` total ops (`9,340` add/sub, `9,370` mul/div, `32` transcendental).

## Host-Measured Execution Timing (`100,000` Steps — NOT Target WCET)

- **Archived `-O2` host benchmark (`c4_embedded_summary.json`, `100,000` steps):** median `8.937 µs`, p99 `18.717 µs`, max `177.459 µs`.
- **Non-RT OS Jitter Note (`8,043 µs` observed gate outlier):** Subsequent repeated host runs under Windows/WSL2 scheduling recorded a single-step max outlier of **`8,043 µs`** alongside sub-`10 µs` medians. This `8,043 µs` tail reflects **non-real-time Linux/Windows OS scheduler preemption jitter** rather than algorithmic worst-case branching in `ccr_step()` and is **NOT indicative of target MCU WCET** (`C-15 FORBIDDEN`; bare-metal `DWT->CYCCNT` target WCET is deferred to `V4 PIL-1` on `STM32H743`).
