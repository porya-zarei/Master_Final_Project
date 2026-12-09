"""Unit tests validating E-43 Part C3 float32 precision and Part C4 C99 artifacts."""

from __future__ import annotations

import json
from pathlib import Path

V3_ROOT = Path(__file__).resolve().parents[2]
E43_ROOT = V3_ROOT / "experiments" / "E043_pil_readiness"
EMBEDDED_DIR = V3_ROOT / "embedded"


def test_c3_precision_summary_and_criteria() -> None:
    p = E43_ROOT / "c3_precision" / "c3_precision_summary.json"
    assert p.exists(), f"Missing C3 summary JSON: {p}"
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["n_episodes"] == 240
    f32 = data["float32"]
    assert "criteria" in f32
    assert f32["overall_pass"] is True
    assert f32["loc_flips"] == 0
    assert f32["m3_agree_1step_pct"] == 100.0
    assert f32["rls_non_pd_steps"] == 0
    assert f32["mekf_non_pd_steps"] == 0
    assert f32["mekf_max_asym_global"] < 1e-12
    assert "int8_actor_exploratory" in data


def test_c4_embedded_c99_artifacts_and_golden() -> None:
    p = E43_ROOT / "c4_embedded" / "c4_embedded_summary.json"
    assert p.exists(), f"Missing C4 summary JSON: {p}"
    data = json.loads(p.read_text(encoding="utf-8"))
    nb = data["normal_build_test"]
    sb = data["sanitizer_build_test"]
    assert nb["n_episodes"] == 50
    assert nb["total_steps"] == 40000
    assert nb["mode_mismatches"] == 0
    assert nb["max_d_rw_nm"] <= 2e-5
    assert nb["max_d_mtq_am2"] <= 2e-2
    assert sb["total_steps"] == 40000
    assert sb["mode_mismatches"] == 0
    assert data["total_controller_text_bytes"] > 0
    assert (EMBEDDED_DIR / "ccr_weights_seed90001.h").exists()
    assert (EMBEDDED_DIR / "ccr_icd.h").exists()
    assert (EMBEDDED_DIR / "ccr_controller.c").exists()
