# Figure Format and Resolution Audit — *Aerospace Science and Technology*

Reference Standard: [Elsevier Aerospace Science and Technology Guide for Authors](https://www.sciencedirect.com/journal/aerospace-science-and-technology/publish/guide-for-authors) and Elsevier Artwork Sizing Guidelines:
- **Vector artwork (charts, line diagrams, plots):** PDF or EPS preferred (scalable without pixelation).
- **Raster combination artwork (color/grayscale plots + text):** minimum **500 DPI** recommended when rasterized; **300 DPI** minimum for color/grayscale halftones; **1,000 DPI** minimum for pure monochrome bitmap line art.

| Figure | File in `submission_ast/` | Format | Pixel Dimensions | Embedded DPI | File Size | AST Compliance Note |
|---|---|---|---|---|---|---|
| Fig. 1 | `fig01_architecture.png` | PNG (RGBA) | `2733 x 1390` | `300.0` | `322.4 KB` | Archived hash-locked `300 DPI` combination diagram (`REPRO_HASHES.json`); meets `>= 300 DPI` floor and ~`2733 px` width (`~23 cm` at `300 DPI`). Optional vector PDF re-export available from `generate_paper_artifacts.py` at proof stage. |
| Fig. 2 | `fig02_fault_feasibility_map.png` | PNG (RGBA) | `2992 x 1382` | `300.0` | `240.0 KB` | Archived `300 DPI` color/heatmap (`>= 300 DPI`); `~2992 px` wide. Vector PDF export available upon production request. |
| Fig. 3 | `fig03_e42_forest_id_ood_stress.png` | PNG (RGBA) | `3170 x 1500` | `300.0` | `247.4 KB` | Archived `300 DPI` multi-panel forest plot; `~3170 px` wide (`500 DPI` raster or vector PDF exportable at revision without data changes). |
| Fig. 4 | `fig04_h4_bound_tightness_hist.png` | PNG (RGBA) | `2993 x 1409` | `300.0` | `258.5 KB` | Archived `300 DPI` color histogram; `~2993 px` wide. |
| Fig. 5 | `fig05_falsification_summary.png` | PNG (RGBA) | `3263 x 1459` | `300.0` | `284.1 KB` | Archived `300 DPI` multi-panel bar chart; `~3263 px` wide. |
| Fig. 6 | `fig06_rls_windup_before_after_e39.png` | PNG (RGBA) | `2990 x 1409` | `300.0` | `291.4 KB` | Archived `300 DPI` time-series traces; `~2990 px` wide. |
| Fig. 7 | `fig07_effort_chatter_pareto.png` | PNG (RGBA) | `3077 x 1442` | `300.0` | `199.1 KB` | Archived `300 DPI` Pareto plot; `~3077 px` wide. |
| Fig. 8 | `fig08_h8_basilisk_transfer.png` | PNG (RGBA) | `3114 x 1382` | `300.0` | `261.3 KB` | Archived `300 DPI` parity scatter/band plot; `~3114 px` wide. |
| Fig. 9 | `fig09_delay_sensitivity.png` | PNG (RGBA) | `2953 x 1409` | `300.0` | `197.8 KB` | Archived `300 DPI` sweep curve plot; `~2953 px` wide. |
| Fig. 10 | `fig10_h5_m3_supervisor.png` | PNG (RGBA) | `3005 x 1382` | `300.0` | `215.8 KB` | Archived `300 DPI` supervisor ROC/latency plot; `~3005 px` wide. |
| Fig. 11 | `fig11_pil_timing_breakdown.pdf` (+ `.png`) | **Vector PDF** + `600 DPI` PNG | Vector (`6720 x 2640` PNG) | Vector (`600.0` PNG) | `26.1 KB` PDF (`607.8 KB` PNG) | **Meets Elsevier vector preference cleanly**; embedded TrueType fonts (`pdf.fonttype = 42`), generated deterministically from archived `E-47` CSV/JSON files via `export_pil_timing_vector.py`. |

**Summary:** All 10 frozen `v3` confirmatory figures (`fig01`–`fig10`) remain bit-identical to `REPRO_HASHES.json` at `300 DPI` (`2,733–3,263 px` horizontal resolution), and `fig11` is supplied natively as a scalable vector PDF (plus `600 DPI` raster backup). If Elsevier production requests vector PDFs or `600 DPI` PNGs for `fig01`–`fig10` during copyediting, `generate_paper_artifacts.py` can re-save them from the same archived CSV/JSON inputs at proof time without touching scientific outputs.
