# E-49 Summary — `V4-P6` `PIL-3` `Mode RT` `5 Hz` + `P-H5` Fault Injection + `H8` Delay Sweep

- **Overall PASS:** `True` (`wall_time_s = 4053.03 s`)
- **`P-H4` `T1 NUCLEO-H563ZI`:** `ΔLoC=0`, `GMR_reg(RT/L)=1.000004`, max RTT=`7.651 ms`, max jitter=`5.784 ms` (flags=`1`)
- **`P-H4` `T2-RT Raspberry Pi 5` (loaded `stress-ng`):** `ΔLoC=0`, `GMR_reg(RT/L)=0.999993`, max RTT=`35.174 ms`, page faults=`0/0`, `throttled=throttled=0x0`
- **`P-H5` Deterministic Faults (`T1` & `T2-RT`):** `20/20` recovered cleanly (`UB95=13.911%`), PASS=`True`
- **`H8` Delay Boundary (`0..200 ms` 0 LoC):** `True`
