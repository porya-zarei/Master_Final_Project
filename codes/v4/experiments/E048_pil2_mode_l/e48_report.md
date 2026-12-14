# E-48 Summary — `V4-P5` Confirmatory `PIL-2` `Mode L` Verification

- **Overall PASS:** `True` (`wall_time_s = 6248.12 s`)
- **`P-H1` (`T1 f32` vs `Host C99 f32`, `100` eps):** flips=`0` (`UB95=2.951%`), med `|dRMS|=5.169e-07°`, max `=1.676e-05°`, M3=`100.0%`
- **`P-H1` (`T2-RT f32` vs `Host C99 f32`, `100` eps):** flips=`0` (`UB95=2.951%`), med `|dRMS|=0.000e+00°`, max `=1.042e-05°`, M3=`100.0%`
- **`P-H6` (`T1 f32` vs `T2-RT f32` FastRK4 / Basilisk):** Fast med `|dRMS|=2.222e-07°` max `=1.699e-05°`; BSK med `=1.303e-07°` max `=8.514e-06°`
- **`P-H6` (`T2-RT f64` Pure-`f64` `8k` steps):** `max |dRW|=5.356e-13 N*m`, PASS=`True`
- **T2 Health:** throttled=`throttled=0x0 -> throttled=0x0`, minflt_delta=`{'ccr_t2_f32': 0, 'ccr_t2_f64': 0}`, majflt_delta=`{'ccr_t2_f32': 0, 'ccr_t2_f64': 0}`
