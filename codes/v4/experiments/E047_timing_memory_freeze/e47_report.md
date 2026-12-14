# E-47 Summary — `V4-P4` Dual-Target Timing, Memory & Loaded Worst-Case Probes

- **Overall PASS:** `True` (`wall_time_s = 172.47 s`)
- **T1 (`NUCLEO-H563ZI` `DWT->CYCCNT` — measured target cycle maxima, not formal WCET):** med `96322.0` cyc (`385.288 us`), max **`96884` cyc (`387.536 us` = `0.1938%`, `516.08x`)**; Stack HWM `2840/16384 B` (`17.33%`); IWDG resets=`False`; NaN finite=`10/10`
- **T2-RT `cyclictest` (`1,000,000` × `200 us` under `stress-ng` CPUs `0-2`):** `Min 1 / Avg 2 / Max 83 us`, misses>40ms=`0`, throttled=`throttled=0x0`
- **T2-RT `ccr_t2_f32` loaded (`14,400` steps — soft real-time `CLOCK_MONOTONIC`):** med `24.982 us`, max **`94.222 us`**, rx->tx max `263 us`, page faults `0/0`, `throttled=throttled=0x0` (`max 64.4 C`), NaN=`10/10`
- **T2-RT `ccr_t2_f64` loaded (`14,400` steps — soft real-time `CLOCK_MONOTONIC`):** med `27.63 us`, max **`105.871 us`**, rx->tx max `305 us`, page faults `0/0`, `throttled=throttled=0x0` (`max 62.8 C`), NaN=`10/10`
