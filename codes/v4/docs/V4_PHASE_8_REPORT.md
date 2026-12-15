# V4 Phase 8 Report — Final PIL Closeout, Figures, Reproducibility & Governance (`v4-final`)

- **Phase:** `V4-P8` (`Final Closeout` on branch `v4`, sealed protocol `v4-pil-freeze`, closeout decision [`D-39`](../../../docs/research/DECISIONS.md))
- **Registry Coverage:** [`E-44`](../../../docs/research/EXPERIMENT_REGISTRY.md)..[`E-50`](../../../docs/research/EXPERIMENT_REGISTRY.md) all marked `VALID`; `0` test-region or quarantined seeds touched; empty `git diff --stat v3 -- codes/v1 codes/v2 codes/v3`.

---

## 1. Deliverables Closed Out in `V4-P8`

1. **Deterministic Publication Figures & Provenance Index:**
   - [`codes/v4/scripts/generate_v4_figures.py`](../scripts/generate_v4_figures.py) generates `5` PNG figures under [`codes/v4/docs/figures/`](figures/) strictly from archived `E-46..E-50` CSV/JSON datasets without hardware or re-simulation, plus [`FIGURES_INDEX_V4.md`](FIGURES_INDEX_V4.md) recording every input/output SHA-256 digest and registry row.
2. **Final PIL Technical Report & Thesis/Paper Integration:**
   - [`V4_FINAL_REPORT.md`](V4_FINAL_REPORT.md) synthesizes the complete `P-H1..P-H6` scorecard (all `SUPPORTED`), Host vs. `T1 NUCLEO-H563ZI` (`DWT max 387.54 µs`, `2,840 B` stack, `0` heap/`0` soft-double) vs. `T2-RT Raspberry Pi 5` (`1M cyclictest Max 83 µs`, `f32`/`f64` `94.222 / 105.871 µs`, `0/0` page faults, `throttled=0x0`), `E-50` realism analysis, and limitations.
   - [`THESIS_INTEGRATION_V4.md`](THESIS_INTEGRATION_V4.md) maps `V4` directly onto Thesis `§7.5` and `§8.4` alongside a verbatim Q1 paper PIL subsection.
3. **One-Command Reproducibility Package:**
   - [`codes/v4/scripts/reproduce_v4_analysis.py`](../scripts/reproduce_v4_analysis.py), [`codes/v4/REPRO_HASHES_V4.json`](../REPRO_HASHES_V4.json), and [`codes/v4/REPRODUCE_V4.md`](../REPRODUCE_V4.md) verify `33/33` sealed `P4_SEALED_MANIFEST.json` artifacts, `7/7` archived experiment JSONs, regenerate all `5` PNGs + `FIGURES_INDEX_V4.md`, and verify bit-identical SHA-256 hashes offline (`< 5 s`).
4. **Automated Consistency Audit & Claims/Decisions Closure:**
   - [`codes/v4/scripts/audit_v4_final.py`](../scripts/audit_v4_final.py) writes [`AUDIT_REPORT_V4.md`](AUDIT_REPORT_V4.md) confirming `0` unresolved items across sealed manifest, figure hashes, forbidden `C-12`/`C-15` phrases, `E-44..E-50` registry validity, seed-split isolation, and `v1..v3` freeze.
   - Updated [`CLAIMS_TABLE.md`](../../../docs/research/CLAIMS_TABLE.md) with `C-29..C-32` (`SUPPORTED`, `D-37`-compliant phrasing; `C-12`/`C-15` remain `FORBIDDEN`) and appended [`D-39`](../../../docs/research/DECISIONS.md).
5. **Hardware Wrap-Up:**
   - Cleanly stopped `T2-RT` binaries and shut down Raspberry Pi 5 (`sudo shutdown -h now` over SSH; `vcgencmd get_throttled == throttled=0x0`, `40.0°C`, verified SSH port `22` closed).
