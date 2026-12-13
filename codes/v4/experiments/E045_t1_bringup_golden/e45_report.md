# E-45 Report — `V4-P2` T1 `NUCLEO-H563ZI` Bring-up & Golden Replay

- **Wall Time:** `1176.23 s` | **Clock:** `250.0 MHz` | **TZEN:** `0xC3`
- **Open-Loop Golden (`70` eps, `56000` steps):** max `|dRW|=4.673e-06 N*m`, max `|dMTQ|=3.747e-04 A*m^2`, max `|dRL|=3.312e-08 N*m`, max `|dtau_body|=5.749e-06 N*m`, PASS=`True`
- **Measured Target `DWT->CYCCNT` Timing:** med `96298.0` cyc (`385.192 us`), p99 `96678.0` cyc (`386.712 us`), max `96959` cyc (`387.836 us` = `0.1939%` of `200 ms`, `515.68x` margin)
- **Stack High-Water Mark (`P-H3`):** `2840` / `16384` B (`17.33%`), PASS=`True`
- **Closed-Loop Smoke (`10` eps):** med `|dRMS|=6.100e-06 deg`, max `1.576e-05 deg`, LoC agree=`True`, PASS=`True`
