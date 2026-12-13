# E-44 Report — `V4-P1` PEH Harness & `ICD_V4` SIL Regression

- **Wall Time:** `3498.53 s` | **Overall Parity (`P-H1`):** C6=True | V4 Mode L=True
- **C6 Reproduction (`8810..8839`, 72 eps):** median |dRMS| = `8.443e-06°`, max = `2.015e-04°`, LoC agree = `True`, max dM3 = `0` steps
- **Fresh V4 Mode L (`70000..70059`, 120 eps):** median |dRMS| = `5.064e-06°`, max = `5.825e-04°`, LoC A10=`0/60`, A7Z=`0/60`, all agree=`True`
- **Mode RT Wall-Clock (`6` eps):** max |dRMS| = `0.000e+00°`, max RTT = `1754.8 us`, max Windows PEH jitter = `4.262 ms`
- **P-H5 Fault Injection (`4` scenarios):** all_recovered_finite=`True`, watchdog_trips=`3`
