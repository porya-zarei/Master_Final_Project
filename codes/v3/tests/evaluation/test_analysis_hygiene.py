"""Unit tests enforcing confirmatory CSV deduplication & unique-episode hygiene (`AMEND-08`)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pandas as pd
import pytest

from adcs.evaluation.confirmatory import (
    deduplicate_arm_aliases,
    summarize_a7r_gmr_noise_band,
    validate_no_duplicate_episodes,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_validate_no_duplicate_episodes_fails_on_duplicate_episode_ids() -> None:
    df = pd.DataFrame(
        [
            {
                "episode_id": "ep_001",
                "arm_group": "A10_ccr_v3",
                "train_seed": 90001,
                "fault_sample_id": "val_combined_aaa",
                "rms_attitude_err_deg": 0.15,
            },
            {
                "episode_id": "ep_001",
                "arm_group": "A10_ccr_v3",
                "train_seed": 90001,
                "fault_sample_id": "val_combined_bbb",
                "rms_attitude_err_deg": 0.25,
            },
        ]
    )
    with pytest.raises(ValueError, match="Duplicate episode_id"):
        validate_no_duplicate_episodes(df)


def test_validate_rejects_e38_style_a10_alias_collision_and_deduplicates() -> None:
    df_aliased = pd.DataFrame(
        [
            {
                "arm_group": "A7Z_zero_residual",
                "train_seed": 0,
                "fault_sample_id": "val_combined_1",
                "rms_attitude_err_deg": 0.20,
                "loss_of_control": False,
            },
            {
                "arm_group": "A10b_asym_critic",
                "train_seed": 90007,
                "fault_sample_id": "val_combined_1",
                "rms_attitude_err_deg": 65.547,
                "loss_of_control": True,
            },
            {
                "arm_group": "A10_ccr_v3",
                "train_seed": 90007,
                "fault_sample_id": "val_combined_1",
                "rms_attitude_err_deg": 65.547,
                "loss_of_control": True,
            },
            {
                "arm_group": "A10a_clean_obs",
                "train_seed": 90007,
                "fault_sample_id": "val_combined_1",
                "rms_attitude_err_deg": 0.18,
                "loss_of_control": False,
            },
        ]
    )
    with pytest.raises(ValueError, match="Un-deduplicated A10 alias collision"):
        validate_no_duplicate_episodes(df_aliased)

    dedup = deduplicate_arm_aliases(df_aliased, selected_a10_variant="A10b_asym_critic")
    validate_no_duplicate_episodes(dedup, selected_a10_variant="A10b_asym_critic")
    assert set(dedup["arm_group"].unique()) == {
        "A7Z_zero_residual",
        "A10_ccr_v3",
        "A10a_clean_obs",
    }
    assert int(dedup["loss_of_control"].sum()) == 1


def test_analyze_v3_confirmatory_deduplicates_e38_raw_csv(tmp_path: Path) -> None:
    raw_csv = (
        REPO_ROOT
        / "experiments"
        / "E038_p8_multiseed_and_selection"
        / "analysis"
        / "e38_val_raw_episodes.csv"
    )
    sel_json = (
        REPO_ROOT
        / "experiments"
        / "E038_p8_multiseed_and_selection"
        / "a10_selection_decision.json"
    )
    assert raw_csv.exists() and sel_json.exists()

    script_path = REPO_ROOT / "scripts" / "analyze_v3_confirmatory.py"
    spec = importlib.util.spec_from_file_location("analyze_v3_confirmatory", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    summary = mod.run_confirmatory_analysis(
        raw_csv=raw_csv,
        selection_json=sel_json,
        out_dir=tmp_path / "e38_hygiene",
    )
    assert summary["input_rows"] == 15840
    assert summary["deduplicated_rows"] == 14880
    assert summary["total_unique_ccr_loc"] == 11


def test_a7r_gmr_noise_band_summary() -> None:
    band = summarize_a7r_gmr_noise_band(
        gmr_by_mode={
            "A7R_sample_seed": 0.944124887,
            "A7R_fixed_seed0": 1.071562829,
            "A7R_pooled_8seeds": 1.066101525,
        },
        n_val=120,
    )
    assert band["n_val"] == 120
    assert band["gmr_min"] == pytest.approx(0.944124887)
    assert band["gmr_max"] == pytest.approx(1.071562829)
    assert band["band_width"] > 0.12
