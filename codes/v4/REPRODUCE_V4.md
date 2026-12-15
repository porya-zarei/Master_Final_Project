# V4 Processor-in-the-Loop Reproducibility Guide (`REPRODUCE_V4.md`)

**Mission Seal:** Branch `v4`, protocol seal `v4-pil-freeze` (`P4_SEALED_MANIFEST.json`, `33` artifacts), closeout tag `v4-final`.

## 1. Zero-Hardware One-Command Re-Analysis & Figure Regeneration

Regenerates all `5` V4 figures ([`FIGURES_INDEX_V4.md`](docs/FIGURES_INDEX_V4.md)) from the archived `E-44..E-50` CSV/JSON datasets on disk without connecting the STM32 board or Raspberry Pi 5, verifies all `33/33` sealed files in [`P4_SEALED_MANIFEST.json`](P4_SEALED_MANIFEST.json), and exits non-zero on any SHA-256 mismatch against [`REPRO_HASHES_V4.json`](REPRO_HASHES_V4.json):

```bash
python codes/v4/scripts/reproduce_v4_analysis.py
```

- **Expected Runtime:** `< 5 s` on desktop Python (`3.11+` / `3.14+` with `numpy`, `scipy`, `matplotlib`, `paramiko`, `pyserial`).
- **Expected Output:** `REPRO_V4_OK: sealed=33/33 | archives=7/7 | figures_and_index=6/6`.

---

## 2. Offline Host & C99 / PEH Quality Verification

1. **Lint, Static Type Check & Unit/SIL Tests:**
   ```bash
   python -m ruff check codes/v4 --exclude codes/v4/targets/stm32h563/third_party
   python -m mypy --config-file codes/v3/pyproject.toml --explicit-package-bases --follow-imports=silent --ignore-missing-imports codes/v4/peh codes/v4/scripts codes/v4/tests
   python -m pytest codes/v4/tests -v
   ```
2. **C99 `ICD_V4` Normal & ASan/UBSan Tests (WSL2 `gcc 13.3.0`):**
   ```bash
   wsl -e bash -lc "cd /mnt/e/Education/Master/Final_Project/codes/v4/icd && make clean all test test_san"
   ```
3. **Final Consistency & Legacy Isolation Audits (`V4` + `V3`):**
   ```bash
   python codes/v4/scripts/audit_v4_final.py
   python codes/v3/scripts/audit_final.py
   git diff --stat v3 -- codes/v1 codes/v2 codes/v3
   ```

---

## 3. Frozen Binary & Sealed Weight Digests (`v4-pil-freeze`)

| Artifact | SHA-256 Digest |
|---|---|
| `a10_seed90001_actor.npz` (`v3-final`) | `3f532c3db50615cb321c66cf0f763801fe300bf9ee5285f68835479d9a8f0aa3` |
| `a10_seed90001_actor.onnx` (`v3-final`) | `0f54c62cae4ac7991cb341c9b861d75dbec7746c6032ef6f6e2c574cd13d2cac` |
| `ccr_weights_f32.h` (`T1` & `T2` `f32`) | `9488a11252532cfa2e84c282c48512f1ccfa0a3dc60c68ee253235e69c689651` |
| `ccr_weights_f64.h` (`T2` `f64`) | `06dbd56fc29690e4b42c0f52fa5601171839e55f320b5e9a3c8ed26d010bb907` |
| `T1` `ccr_v4_t1.bin` (`75,632 B`, `NUCLEO-H563ZI`) | `4a2c44919e1ce0928507ed4e399a742d20159a722a6365b387cac599516981bc` |
| `T2-RT` `ccr_t2_f32` (`RPi 5`, `6.12.87-rt`) | `54ff493f12fbd692be067d2cff38aa10d58539df7996b275f409ed185b0558e4` |
| `T2-RT` `ccr_t2_f64` (`RPi 5`, `6.12.87-rt`) | `754c395e5b4e1c4109f372f45ee80f81a3e79fedfb548e8180ced33ea96b4812` |
| `P4_SEALED_MANIFEST.json` (`33` files) | `23c47b0093a2e9b4f1b84c8fd1ac00395a26c3519445ec38444c11d2036e83f0` |
