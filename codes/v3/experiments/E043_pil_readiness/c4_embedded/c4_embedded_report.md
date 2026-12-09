# E-43 Part C4 — Portable C99 Reference & Host Timing

- **Compiler:** WSL2 Ubuntu `gcc 13.3.0` (`-std=c99 -O2 -Wall -Wextra -Werror -fstack-usage` and `-O1 -g -fsanitize=address,undefined`)
- **Golden vector replay (`seeds 8760..8809`, `50` eps / `40,000` steps):** `max |d_rw| = 6.590e-06 N*m`, `max |d_mtq| = 1.126e-02 A*m^2` (`<0.6%` of `2.0 A*m^2` full scale under `1/||B|| ~ 2.8e4`), `max |d_rl| = 7.029e-06 N*m`, `mode mismatches = 0` (**PASS** normal & ASan/UBSan; open-loop harness syncs plant-executed command, closed-loop UDP parity in Part C6)
- **Static size (`ccr_math.o + ccr_controller.o`):** `.text = 54796 B`, `.data = 0 B`, `.bss = 0 B`, peak function stack frame = `1968 B`
- **Op count / step:** `9340 add/sub`, `9370 mul/div`, `32 transcendental` (~`18742` ops)
- **Host-measured timing (100,000 steps, NOT target WCET):** median `8.94 us`, p99 `18.72 us`, max `177.46 us`
- **Sanitizer build check:** `40,000` steps, `0` ASan/UBSan errors.
- **Cross-compiler note:** arm-none-eabi-gcc not installed on host; size/stack reported from host x86_64 gcc 13.3.0 -O2.
