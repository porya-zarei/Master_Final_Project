"""Synthetic unit tests for pre-freeze confirmatory statistics (Item 5)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from adcs.evaluation.confirmatory import (
    compute_km_rmst,
    exact_clopper_pearson,
    exact_mcnemar_paired,
    holm_bonferroni_adjust,
    validate_no_duplicate_episodes,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_analyze_module():
    script_path = REPO_ROOT / "scripts" / "analyze_v3_confirmatory.py"
    spec = importlib.util.spec_from_file_location("analyze_v3_confirmatory", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_clopper_pearson_zero_and_boundary_events() -> None:
    zero = exact_clopper_pearson(0, 300, alpha=0.05)
    assert zero["ci_low"] == 0.0
    assert zero["upper_95"] == pytest.approx(1.0 - 0.05 ** (1.0 / 300.0), rel=1e-12)
    assert zero["upper_95"] < 0.01  # Rule of three bound (< 1% at 95% confidence)
    assert zero["ci_high"] > zero["upper_95"]

    all_hit = exact_clopper_pearson(300, 300, alpha=0.05)
    assert all_hit["rate"] == 1.0
    assert all_hit["ci_high"] == 1.0
    assert all_hit["upper_95"] == 1.0
    assert all_hit["ci_low"] > 0.98

    with pytest.raises(ValueError):
        exact_clopper_pearson(0, 0)
    with pytest.raises(ValueError):
        exact_clopper_pearson(5, 4)


def test_mcnemar_zero_discordant_pairs_and_asymmetric_discordance() -> None:
    # 0/300 vs 0/300 (zero discordant pairs) -> p_value == 1.0, finite CI containing 0.0
    z_zeros = np.zeros(300, dtype=bool)
    res0 = exact_mcnemar_paired(z_zeros, z_zeros, alternative="less")
    assert res0["n_discordant"] == 0.0
    assert res0["p_value"] == 1.0
    assert res0["risk_diff"] == 0.0
    assert res0["ci_low"] < 0.0 < res0["ci_high"]

    # Concordant non-zero pairs (10/100 both fail on exact same indices) -> 0 discordant
    z_same = np.array([i < 10 for i in range(100)], dtype=bool)
    res_same = exact_mcnemar_paired(z_same, z_same, alternative="two-sided")
    assert res_same["n11"] == 10.0
    assert res_same["n_discordant"] == 0.0
    assert res_same["p_value"] == 1.0

    # Strict superiority: arm has 0 LoC, ref has 8 discordant LoC
    z_arm = np.zeros(100, dtype=bool)
    z_ref = np.array([i < 8 for i in range(100)], dtype=bool)
    res_win = exact_mcnemar_paired(z_arm, z_ref, alternative="less")
    assert res_win["n10"] == 0.0
    assert res_win["n01"] == 8.0
    assert res_win["risk_diff"] == pytest.approx(-0.08)
    assert res_win["p_value"] == pytest.approx(0.5**8, rel=1e-12)
    assert res_win["ci_high"] < 0.0


def test_km_rmst_censoring_exact_cases() -> None:
    # 1. Zero censoring -> RMST == arithmetic mean
    rm0 = compute_km_rmst([10.0, 20.0, 30.0, 40.0], [True, True, True, True], tau_max=80.0)
    assert rm0["rmst_s"] == pytest.approx(25.0)
    assert rm0["n_censored"] == 0.0

    # 2. Partial censoring: [10, 20, NaN, 95] with tau_max=80 -> 10 + 0.75*10 + 0.50*60 = 47.5 s
    rm_part = compute_km_rmst(
        [10.0, 20.0, float("nan"), 95.0],
        [True, True, False, True],
        tau_max=80.0,
    )
    assert rm_part["rmst_s"] == pytest.approx(47.5)
    assert rm_part["n_events"] == 2.0
    assert rm_part["n_censored"] == 2.0

    # 3. 100% censored -> RMST == tau_max
    rm_all = compute_km_rmst([float("nan"), 120.0, 5.0], [False, True, False], tau_max=80.0)
    assert rm_all["rmst_s"] == pytest.approx(80.0)
    assert rm_all["n_censored"] == 3.0


def test_holm_and_duplicate_episode_rejection() -> None:
    adj = holm_bonferroni_adjust([0.04, 0.005, float("nan"), 0.02])
    assert adj[1] == pytest.approx(0.015)
    assert adj[3] == pytest.approx(0.04)
    assert adj[0] == pytest.approx(0.04)
    assert np.isnan(adj[2])

    df_dup = pd.DataFrame(
        [
            {"arm_group": "A10_ccr_v3", "train_seed": 90001, "fault_sample_id": "s1"},
            {"arm_group": "A10_ccr_v3", "train_seed": 90001, "fault_sample_id": "s1"},
        ]
    )
    with pytest.raises(ValueError, match="Duplicate episode keys"):
        validate_no_duplicate_episodes(df_dup)


def test_analyze_v3_confirmatory_synthetic_null_and_planted_effects(tmp_path: Path) -> None:
    mod = _load_analyze_module()

    def _build_synthetic_csv(path: Path, a10_rms: float, a4_loc_count: int) -> None:
        rows = []
        for i in range(25):
            fid = f"syn_combined_{i:03d}"
            rows.append(
                {
                    "episode_id": f"A7Z__{fid}",
                    "arm_group": "A7Z_zero_residual",
                    "train_seed": 0,
                    "fault_sample_id": fid,
                    "stratum": "combined",
                    "rms_attitude_err_deg": 0.20,
                    "recovery_time_s": 30.0,
                    "recovered": True,
                    "loss_of_control": False,
                    "infeasibility_detected": False,
                    "mean_rho": 0.2,
                    "mean_alpha": 0.8,
                    "mean_rho_x_alpha": 0.16,
                    "mean_rl_torque_nm": 0.0,
                    "max_rl_gated_norm_nm": 0.0,
                    "rl_active_fraction": 0.0,
                    "rta_intervention_fraction": 0.0,
                    "rw_torque_rate_rms_nm_s": 0.02,
                    "rw_torque_tv_nm": 4.0,
                    "rw_speed_zero_crossings": 0,
                    "effort_normalized_pointing_deg_nms": 0.6,
                    "rw_effort_nms": 3.0,
                    "rw_saturation_fraction": 0.0,
                    "infeasible_no_loc": False,
                }
            )
            rows.append(
                {
                    "episode_id": f"A4__{fid}",
                    "arm_group": "A4_unstructured_rl",
                    "train_seed": 90001,
                    "fault_sample_id": fid,
                    "stratum": "combined",
                    "rms_attitude_err_deg": 0.50,
                    "recovery_time_s": float("nan") if i < a4_loc_count else 35.0,
                    "recovered": i >= a4_loc_count,
                    "loss_of_control": i < a4_loc_count,
                    "infeasibility_detected": False,
                    "mean_rho": 1.0,
                    "mean_alpha": 1.0,
                    "mean_rho_x_alpha": 1.0,
                    "mean_rl_torque_nm": 0.01,
                    "max_rl_gated_norm_nm": 0.015,
                    "rl_active_fraction": 0.9,
                    "rta_intervention_fraction": 0.0,
                    "rw_torque_rate_rms_nm_s": 0.05,
                    "rw_torque_tv_nm": 12.0,
                    "rw_speed_zero_crossings": 2,
                    "effort_normalized_pointing_deg_nms": 1.2,
                    "rw_effort_nms": 4.0,
                    "rw_saturation_fraction": 0.0,
                    "infeasible_no_loc": False,
                }
            )
            rows.append(
                {
                    "episode_id": f"A10__{fid}",
                    "arm_group": "A10_ccr_v3",
                    "train_seed": 90001,
                    "fault_sample_id": fid,
                    "stratum": "combined",
                    "rms_attitude_err_deg": a10_rms,
                    "recovery_time_s": 24.0 if a10_rms < 0.20 else 36.0,
                    "recovered": True,
                    "loss_of_control": False,
                    "infeasibility_detected": False,
                    "mean_rho": 0.2,
                    "mean_alpha": 0.8,
                    "mean_rho_x_alpha": 0.16,
                    "mean_rl_torque_nm": 0.002,
                    "max_rl_gated_norm_nm": 0.01,
                    "rl_active_fraction": 0.2,
                    "rta_intervention_fraction": 0.0,
                    "rw_torque_rate_rms_nm_s": 0.02,
                    "rw_torque_tv_nm": 4.2,
                    "rw_speed_zero_crossings": 0,
                    "effort_normalized_pointing_deg_nms": 0.5,
                    "rw_effort_nms": 3.0,
                    "rw_saturation_fraction": 0.0,
                    "infeasible_no_loc": False,
                }
            )
        pd.DataFrame(rows).to_csv(path, index=False)

    # Planted null: zero LoC everywhere, GMR == 1.0
    null_csv = tmp_path / "null.csv"
    _build_synthetic_csv(null_csv, a10_rms=0.20, a4_loc_count=0)
    mod.run_confirmatory_analysis(raw_csv=null_csv, out_dir=tmp_path / "out_null", n_boot=200)
    pw_null = json.loads((tmp_path / "out_null" / "confirmatory_pairwise_stats.json").read_text())
    vs_a4_null = [r for r in pw_null if r["comparator"] == "A4_unstructured_rl"][0]
    assert vs_a4_null["mcnemar_p_value"] == 1.0
    vs_a7z_null = [r for r in pw_null if r["comparator"] == "A7Z_zero_residual"][0]
    assert vs_a7z_null["gmr_reg"] == pytest.approx(1.0)

    # Planted positive Branch A + H1 pass
    pos_csv = tmp_path / "pos.csv"
    _build_synthetic_csv(pos_csv, a10_rms=0.14, a4_loc_count=10)
    mod.run_confirmatory_analysis(raw_csv=pos_csv, out_dir=tmp_path / "out_pos", n_boot=200)
    pw_pos = json.loads((tmp_path / "out_pos" / "confirmatory_pairwise_stats.json").read_text())
    vs_a4_pos = [r for r in pw_pos if r["comparator"] == "A4_unstructured_rl"][0]
    assert vs_a4_pos["mcnemar_p_value"] < 0.005
    vs_a7z_pos = [r for r in pw_pos if r["comparator"] == "A7Z_zero_residual"][0]
    assert vs_a7z_pos["gmr_reg"] < 0.85

    # Planted negative / harmful Branch C
    neg_csv = tmp_path / "neg.csv"
    _build_synthetic_csv(neg_csv, a10_rms=0.35, a4_loc_count=0)
    mod.run_confirmatory_analysis(raw_csv=neg_csv, out_dir=tmp_path / "out_neg", n_boot=200)
    pw_neg = json.loads((tmp_path / "out_neg" / "confirmatory_pairwise_stats.json").read_text())
    vs_a7z_neg = [r for r in pw_neg if r["comparator"] == "A7Z_zero_residual"][0]
    assert vs_a7z_neg["gmr_reg"] > 1.25
