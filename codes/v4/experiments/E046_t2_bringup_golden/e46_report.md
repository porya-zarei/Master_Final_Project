# E-46 Combined Report — `V4-P3` T2 `Raspberry Pi 5` Dual-Kernel & Dual-Precision Bring-Up

- **Stock Kernel (`6.12.75+rpt-rpi-2712`):** open-loop PASS=`True`, soft-RT max step=`22.648 us`, page faults=`0/0`, throttled=`throttled=0x0`
- **PREEMPT_RT Kernel (`6.12.87+rpt-rpi-v8-rt`):** open-loop PASS=`True`, soft-RT max step=`23.037 us` (`0.0115%` of `200 ms`), page faults=`0/0`, throttled=`throttled=0x0`
- **`cyclictest` (`100k` × `1 ms`):** Stock=`{'min_us': 1, 'act_us': 1, 'avg_us': 1, 'max_us': 7}`, PREEMPT_RT=`{'min_us': 1, 'act_us': 1, 'avg_us': 1, 'max_us': 6}`
- **Pure `float64` `P-H6` On-Target Parity (RT):** max `|dRW|=6.835e-13 N*m`, PASS=`True`
- **Overall `E-46` PASS:** `True`
