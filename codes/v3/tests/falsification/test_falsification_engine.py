"""Exit-gate tests for the V3-P7 falsification engine."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from adcs.evaluation.falsification import (
    FAILURE_TAXONOMY_CATEGORIES,
    ADCSFalsificationEvaluator,
    ArmTarget,
    BatchEvaluatorProtocol,
    CMAESSearcher,
    EvalPointResult,
    FalsificationCache,
    FalsificationRunConfig,
    SobolRandomSearcher,
    SubsetSimulationSearcher,
    build_falsification_tables,
    classify_failure_taxonomy,
    compute_controllable_coverage,
    compute_failure_severity,
    make_cache_key,
    plot_failure_maps,
    plot_searcher_and_coverage,
    validate_falsification_access,
)
from adcs.evaluation.metrics import EpisodeMetrics
from adcs.evaluation.runner import EpisodeStepRecord
from adcs.faults import QUARANTINED_SEEDS, SEED_RANGES, TestLockError
from adcs.interfaces.types import FloatArray
from adcs.utils import sha256_canonical

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE_ROOT = REPO_ROOT.parents[1]
SPACECRAFT_YAML = REPO_ROOT / "spacecraft_config.yaml"


class _CachedSyntheticEvaluator(BatchEvaluatorProtocol):
    """Deterministic synthetic `[0, 1]^d` evaluator backed by `FalsificationCache`."""

    def __init__(
        self,
        score_fn: Any,
        *,
        ctrl_fn: Any = None,
        threshold: float = 1.0,
        cache: FalsificationCache | None = None,
        tag: str = "synth",
    ) -> None:
        self._score_fn = score_fn
        self._ctrl_fn = (lambda u: True) if ctrl_fn is None else ctrl_fn
        self._threshold = float(threshold)
        self.cache = cache
        self.tag = tag
        self.uncached_eval_calls = 0

    def evaluate_batch(
        self,
        u_batch: FloatArray,
        seed_batch: np.ndarray,
        *,
        simulate_non_controllable: bool,
    ) -> list[EvalPointResult]:
        del simulate_non_controllable
        out: list[EvalPointResult] = []
        to_put: list[tuple[str, dict[str, Any]]] = []
        for u_row, s_val in zip(u_batch, seed_batch, strict=True):
            s_int = int(s_val)
            sample_id = sha256_canonical(
                {"u": [round(float(x), 12) for x in u_row], "s": s_int}
            )[:16]
            ckey = make_cache_key(
                fault_sample_id=sample_id,
                arm_id=self.tag,
                policy_hash="none",
                config_hash="synth",
            )
            if self.cache is not None:
                cached = self.cache.get(ckey, count_stat=True)
                if cached is not None:
                    out.append(EvalPointResult.from_dict(cached))
                    continue

            self.uncached_eval_calls += 1
            is_ctrl = bool(self._ctrl_fn(u_row))
            score = float(self._score_fn(u_row, s_int))
            is_fail = bool(is_ctrl and score >= self._threshold)
            rec = EvalPointResult(
                u=tuple(float(v) for v in u_row),
                sample_seed=s_int,
                search_score=score if is_ctrl else -0.5,
                severity=max(0.0, score) if is_ctrl else 0.0,
                is_controllable=is_ctrl,
                is_boundary=False,
                is_infeasible=(not is_ctrl),
                is_failure=is_fail,
                is_degraded=is_fail,
                oracle_label="controllable" if is_ctrl else "infeasible",
                oracle_margin=0.6 if is_ctrl else -0.6,
                payload={"fault_sample_id": sample_id},
            )
            if self.cache is not None:
                to_put.append((ckey, rec.to_dict()))
            out.append(rec)
        if self.cache is not None and to_put:
            self.cache.put_many(to_put)
        return out


def _synth_quadratic_score(u: FloatArray, seed: int) -> float:
    target = np.array([0.78, 0.24, 0.61, 0.35], dtype=np.float64)
    dist2 = float(np.sum((u[:4] - target) ** 2))
    jitter = ((seed % 17) - 8) * 1e-4
    return float(max(0.0, 1.45 - 3.0 * dist2 + jitter))


def test_falsification_exact_determinism_sobol_cma_subset(tmp_path: Path) -> None:
    ev1 = _CachedSyntheticEvaluator(_synth_quadratic_score)
    ev2 = _CachedSyntheticEvaluator(_synth_quadratic_score)

    sobol1 = SobolRandomSearcher(
        dim=4, n_samples=32, seed=5000, seed_range=(5000, 9999), method="sobol", batch_size=16
    ).run(ev1)
    sobol2 = SobolRandomSearcher(
        dim=4, n_samples=32, seed=5000, seed_range=(5000, 9999), method="sobol", batch_size=16
    ).run(ev2)
    assert [r.u for r in sobol1.records] == [r.u for r in sobol2.records]
    assert [r.search_score for r in sobol1.records] == [r.search_score for r in sobol2.records]

    cma1 = CMAESSearcher(
        dim=4, budget=48, seed=5100, seed_range=(5000, 9999), pop_size=8, sigma0=0.25
    ).run(ev1)
    cma2 = CMAESSearcher(
        dim=4, budget=48, seed=5100, seed_range=(5000, 9999), pop_size=8, sigma0=0.25
    ).run(ev2)
    assert [r.u for r in cma1.records] == [r.u for r in cma2.records]
    assert [r.search_score for r in cma1.records] == [r.search_score for r in cma2.records]
    assert cma1.max_severity_ctrl == pytest.approx(cma2.max_severity_ctrl, abs=0.0)

    sub1 = SubsetSimulationSearcher(
        dim=4, n_per_level=50, p0=0.2, max_levels=3, failure_threshold=1.0, seed=5200
    ).run(ev1)
    sub2 = SubsetSimulationSearcher(
        dim=4, n_per_level=50, p0=0.2, max_levels=3, failure_threshold=1.0, seed=5200
    ).run(ev2)
    assert [r.u for r in sub1.records] == [r.u for r in sub2.records]
    assert sub1.rare_event_estimate == sub2.rare_event_estimate
    del tmp_path


def test_falsification_resume_and_cache_integrity(tmp_path: Path) -> None:
    # 1. Verify Sobol resume + cache deduplication produces bit-identical output
    ev_full = _CachedSyntheticEvaluator(_synth_quadratic_score)
    full_sobol = SobolRandomSearcher(
        dim=4, n_samples=24, seed=5000, seed_range=(5000, 9999), batch_size=8
    ).run(ev_full)

    cache_s = FalsificationCache(tmp_path / "sobol_cache.jsonl")
    # Write a truncated partial line to confirm cache resilience to interrupted flushes
    with cache_s.cache_path.open("a", encoding="utf-8") as fh:
        fh.write('{"cache_key":"truncated_half_line')
    cache_s_reloaded = FalsificationCache(tmp_path / "sobol_cache.jsonl")
    ckpt_s = tmp_path / "sobol_ckpt.json"
    ev_res_s = _CachedSyntheticEvaluator(_synth_quadratic_score, cache=cache_s_reloaded)
    part_s = SobolRandomSearcher(
        dim=4,
        n_samples=24,
        seed=5000,
        seed_range=(5000, 9999),
        batch_size=8,
        checkpoint_path=ckpt_s,
    ).run(ev_res_s, max_batches=1)
    assert part_s.n_total_evals == 8
    done_s = SobolRandomSearcher(
        dim=4,
        n_samples=24,
        seed=5000,
        seed_range=(5000, 9999),
        batch_size=8,
        checkpoint_path=ckpt_s,
    ).run(ev_res_s)
    assert [r.u for r in done_s.records] == [r.u for r in full_sobol.records]
    assert [r.search_score for r in done_s.records] == [r.search_score for r in full_sobol.records]
    assert ev_res_s.uncached_eval_calls == 24
    # Re-running Sobol without checkpoint on populated cache gets 100% cache hits!
    SobolRandomSearcher(
        dim=4, n_samples=24, seed=5000, seed_range=(5000, 9999), batch_size=8
    ).run(ev_res_s)
    assert cache_s_reloaded.hits >= 24
    assert ev_res_s.uncached_eval_calls == 24

    # 2. Verify CMA-ES resume matches uninterrupted run bit-for-bit
    full_cma = CMAESSearcher(dim=4, budget=40, seed=5100, seed_range=(5000, 9999), pop_size=8).run(
        ev_full
    )
    ckpt_c = tmp_path / "cma_ckpt.json"
    part_c = CMAESSearcher(
        dim=4, budget=40, seed=5100, seed_range=(5000, 9999), pop_size=8, checkpoint_path=ckpt_c
    ).run(ev_full, max_generations=2)
    assert part_c.n_total_evals == 16
    done_c = CMAESSearcher(
        dim=4, budget=40, seed=5100, seed_range=(5000, 9999), pop_size=8, checkpoint_path=ckpt_c
    ).run(ev_full)
    assert [r.u for r in done_c.records] == [r.u for r in full_cma.records]
    assert [r.search_score for r in done_c.records] == [r.search_score for r in full_cma.records]

    # 3. Verify Subset Simulation resume matches uninterrupted run bit-for-bit
    full_sub = SubsetSimulationSearcher(
        dim=4, n_per_level=50, p0=0.2, max_levels=3, failure_threshold=1.0, seed=5200
    ).run(ev_full)
    ckpt_sub = tmp_path / "sub_ckpt.json"
    part_sub = SubsetSimulationSearcher(
        dim=4,
        n_per_level=50,
        p0=0.2,
        max_levels=3,
        failure_threshold=1.0,
        seed=5200,
        checkpoint_path=ckpt_sub,
    ).run(ev_full, max_levels_to_run=1)
    assert part_sub.rare_event_estimate is not None
    assert part_sub.rare_event_estimate.levels_run == 1
    done_sub = SubsetSimulationSearcher(
        dim=4,
        n_per_level=50,
        p0=0.2,
        max_levels=3,
        failure_threshold=1.0,
        seed=5200,
        checkpoint_path=ckpt_sub,
    ).run(ev_full)
    assert [r.u for r in done_sub.records] == [r.u for r in full_sub.records]
    assert done_sub.rare_event_estimate == full_sub.rare_event_estimate


def test_coverage_estimator_synthetic_known_volume() -> None:
    """Validate controllable volume recovery under uniform & biased importance sampling."""
    from scipy.stats.qmc import Sobol

    # Ground truth in [0, 1]^4: controllable if u_0 <= 0.80 (V_ctrl = 0.80),
    # recovered safely inside controllable if u_1 <= 0.85 (V_rec_true = 0.85).
    sobol = Sobol(d=4, scramble=True, rng=np.random.default_rng(123))
    u_unif = sobol.random_base2(11)  # 2,048 points
    ctrl_unif = u_unif[:, 0] <= 0.80
    safe_unif = u_unif[:, 1] <= 0.85
    cov_unif = compute_controllable_coverage(ctrl_unif, safe_unif, weights=None)
    assert abs(cov_unif.controllable_volume_frac - 0.80) < 0.015
    assert abs(cov_unif.recovered_coverage_frac - 0.85) < 0.02
    assert cov_unif.ci_low <= 0.85 <= cov_unif.ci_high

    # Importance-sampled skewed proposal q(u_1): oversample u_1 in (0.85, 1.0] with prob 0.50 ->
    # q(u_1) = 0.50/0.85 on [0, 0.85] and 0.50/0.15 on (0.85, 1].
    # Unweighted empirical safe rate (~0.50) is strongly biased vs 0.85, while IS recovers 0.85.
    rng = np.random.default_rng(777)
    n_is = 4000
    u0 = rng.random(n_is)
    is_tail_u1 = rng.random(n_is) < 0.50
    u1 = np.where(is_tail_u1, rng.uniform(0.85, 1.0, size=n_is), rng.uniform(0.0, 0.85, size=n_is))
    q_u1 = np.where(is_tail_u1, 0.50 / 0.15, 0.50 / 0.85)
    weights = 1.0 / q_u1
    ctrl_is = u0 <= 0.80
    safe_is = u1 <= 0.85

    naive_unweighted = float(np.mean(safe_is[ctrl_is]))
    assert abs(naive_unweighted - 0.50) < 0.04  # Confirm strong proposal skew
    cov_is = compute_controllable_coverage(ctrl_is, safe_is, weights=weights, n_boot=1500, seed=99)
    assert abs(cov_is.recovered_coverage_frac - 0.85) < 0.02
    assert cov_is.ci_low <= 0.85 <= cov_is.ci_high


def test_subset_simulation_synthetic_known_rare_event_probability() -> None:
    """Validate Au & Beck Subset Simulation against exact analytic tail probability p = 1e-3."""
    dim = 10
    p_true = 1.0e-3
    threshold = float(stats.norm.ppf(1.0 - p_true))  # 3.090232306...

    def _gauss_tail_score(u: FloatArray, seed: int) -> float:
        del seed
        z = stats.norm.ppf(np.clip(u, 1e-12, 1.0 - 1e-12))
        return float(np.sum(z) / np.sqrt(dim))

    ev = _CachedSyntheticEvaluator(_gauss_tail_score, threshold=threshold)
    sub = SubsetSimulationSearcher(
        dim=dim,
        n_per_level=400,
        p0=0.2,
        max_levels=6,
        failure_threshold=threshold,
        proposal_halfwidth=0.25,
        seed_jump_prob=0.0,
        seed=42,
        seed_range=(5000, 9999),
    ).run(ev)

    rare = sub.rare_event_estimate
    assert rare is not None
    assert rare.reached_failure_threshold is True
    assert 3.0e-4 <= rare.p_fail_uncond <= 3.0e-3
    assert rare.ci_low_cond <= p_true <= rare.ci_high_cond
    assert sub.n_ctrl_failures >= 50  # vs ~1-2 in 1,600 crude uniform samples


def test_falsification_test_lock_and_region_isolation() -> None:
    for locked in ("test_ID", "test_OOD", "stress", "test_reserve"):
        with pytest.raises(TestLockError):
            validate_falsification_access(mode="dev", region=locked, repo_root=WORKSPACE_ROOT)
        with pytest.raises(TestLockError):
            validate_falsification_access(
                mode="final",
                region=locked,
                repo_root=REPO_ROOT / "nonexistent_test_root",
                seed=SEED_RANGES[locked][0],
            )
    for bad_seed in sorted(QUARANTINED_SEEDS)[:3]:
        with pytest.raises(ValueError, match="quarantined"):
            validate_falsification_access(
                mode="dev", region="val", repo_root=WORKSPACE_ROOT, seed=bad_seed
            )
    # Dev access on train & val inside valid seed blocks must succeed cleanly
    assert (
        validate_falsification_access(
            mode="dev", region="train", repo_root=WORKSPACE_ROOT, seed=1000
        )
        == {}
    )
    assert (
        validate_falsification_access(
            mode="dev", region="val", repo_root=WORKSPACE_ROOT, seed=5000
        )
        == {}
    )


def _make_metrics(
    *,
    arm: str = "A10_ccr_v3",
    rms: float = 0.5,
    peak: float = 1.5,
    rec: bool = True,
    rec_t: float = 10.0,
    loc: bool = False,
    reason: str | None = None,
    oracle_label: str = "controllable",
    oracle_margin: float = 0.5,
    sat: float = 0.0,
    infeas_det: bool = False,
    infeas_lat: float = float("nan"),
    mean_rho: float = 0.2,
    mean_alpha: float = 0.8,
) -> EpisodeMetrics:
    return EpisodeMetrics(
        schema_version="1.0.0",
        scenario_id="val_mixed_abc",
        category="combined",
        split="val",
        controller_arm=arm,
        seed=5000,
        rms_attitude_err_deg=rms,
        recovery_time_s=rec_t if rec else float("nan"),
        recovered=rec,
        loss_of_control=loc,
        failure_reason=reason,
        physically_infeasible=(oracle_label == "infeasible"),
        full_rms_attitude_err_deg=rms,
        peak_attitude_err_deg=peak,
        p95_attitude_err_deg=rms * 1.1,
        p99_attitude_err_deg=rms * 1.2,
        rms_rate_err_rad_s=0.005,
        peak_rate_err_rad_s=0.02,
        rw_effort_nms=1.2,
        rw_energy_proxy=0.05,
        mtq_effort_am2_s=10.0,
        rw_saturation_fraction=sat,
        req_vs_achieved_torque_rms_nm=0.002,
        mean_rho=mean_rho,
        mean_alpha=mean_alpha,
        mean_rl_torque_nm=0.002,
        gate_reject_count=0,
        mode_transition_count=1,
        mean_cycle_time_ms=1.0,
        infeasibility_detected=infeas_det,
        correct_infeasibility_response=(oracle_label == "infeasible" and infeas_det),
        oracle_label=oracle_label,
        oracle_margin=oracle_margin,
        infeas_detection_latency_s=infeas_lat,
        infeasible_no_loc=(oracle_label == "infeasible" and not loc),
    )


def _make_step(
    *,
    att: float = 1.0,
    est_att: float = 1.0,
    gamma: float = 0.95,
    cap_est: float = 0.8,
    cap_ora: float = 0.8,
    h_w: float = 1.0,
    rho: float = 0.8,
    alpha: float = 0.8,
    g_xyz: float = 1.0,
) -> EpisodeStepRecord:
    z = np.zeros(3, dtype=np.float64)
    return EpisodeStepRecord(
        time_s=50.0,
        att_err_deg=att,
        rate_err_rad_s=0.005,
        est_att_err_deg=est_att,
        gamma_obs=gamma,
        tau_base_nm=z,
        tau_rl_raw_nm=z,
        tau_rl_gated_nm=z,
        tau_request_nm=z,
        tau_allocated_nm=z,
        tau_achieved_total_nm=z,
        rw_torque_cmd_nm=z,
        rw_torque_achieved_nm=z,
        wheel_momentum_nms=np.array([h_w, 0.0, 0.0]),
        mtq_dipole_cmd_am2=z,
        mtq_torque_achieved_nm=z,
        rho=rho,
        alpha=alpha,
        directional_gain_xyz=np.full(3, g_xyz),
        cap_margin_est_xyz=np.full(3, cap_est),
        cap_margin_oracle_xyz=np.full(3, cap_ora),
        mode="M1_NOMINAL",
        rejected_reason=None,
    )


def test_failure_taxonomy_and_boundary_infeasible_separation(tmp_path: Path) -> None:
    assert len(FAILURE_TAXONOMY_CATEGORIES) == 9

    # 1. numerical_or_crash
    t_num = classify_failure_taxonomy(
        _make_metrics(rms=float("nan"), loc=True, reason="non_finite_state")
    )
    assert t_num.primary_mode == "numerical_or_crash"

    # 2. oracle_mislabel_candidate
    t_ora = classify_failure_taxonomy(
        _make_metrics(rms=12.0, loc=True, oracle_label="controllable"),
        lp_feasible=False,
    )
    assert t_ora.primary_mode == "oracle_mislabel_candidate"

    # 3. supervisor_false_negative
    t_fn = classify_failure_taxonomy(
        _make_metrics(rms=15.0, loc=True, oracle_label="infeasible", infeas_det=False)
    )
    assert t_fn.primary_mode == "supervisor_false_negative"

    # 4. supervisor_false_positive
    t_fp = classify_failure_taxonomy(
        _make_metrics(rms=0.2, loc=False, oracle_label="controllable", infeas_det=True),
        has_st_dropout=False,
    )
    assert t_fp.primary_mode == "supervisor_false_positive"

    # 5. estimator_failure
    t_est = classify_failure_taxonomy(
        _make_metrics(rms=4.0, loc=False),
        steps=[_make_step(att=5.0, est_att=1.2, cap_est=0.8, cap_ora=0.2)],
    )
    assert t_est.primary_mode == "estimator_failure"

    # 6. actuator_saturation
    t_sat = classify_failure_taxonomy(
        _make_metrics(rms=9.5, loc=True, sat=0.72),
        steps=[_make_step(h_w=5.95)],
    )
    assert t_sat.primary_mode == "actuator_saturation"

    # 7. policy_action_harmful
    t_harm = classify_failure_taxonomy(
        _make_metrics(arm="A4_unstructured_rl", rms=11.0, loc=True),
        matched_a7z_metrics=_make_metrics(arm="A7Z_zero_residual", rms=0.25, loc=False),
    )
    assert t_harm.primary_mode == "policy_action_harmful"

    # 8. gate_trust_misjudgement
    t_gate = classify_failure_taxonomy(
        _make_metrics(rms=3.5, loc=False, mean_rho=0.8, mean_alpha=0.8),
        steps=[_make_step(att=1.5, est_att=1.5, gamma=0.30, rho=0.8, alpha=0.8, g_xyz=1.0)],
    )
    assert t_gate.primary_mode == "gate_trust_misjudgement"

    # 9. backbone_limitation
    t_bb = classify_failure_taxonomy(
        _make_metrics(rms=9.0, loc=True),
        matched_a7z_metrics=_make_metrics(arm="A7Z_zero_residual", rms=9.1, loc=True),
    )
    assert t_bb.primary_mode == "backbone_limitation"

    # Severity separation check: controllable >= 0, non-controllable < 0
    sev_c, sc_c = compute_failure_severity(
        _make_metrics(rms=9.0, loc=True, oracle_label="controllable")
    )
    sev_b, sc_b = compute_failure_severity(
        _make_metrics(rms=12.0, loc=True, oracle_label="boundary", oracle_margin=0.01)
    )
    assert sev_c >= 1.0 and sc_c >= 1.0
    assert sev_b >= 1.0 and sc_b <= -0.05

    # End-to-end ADCS tiny evaluator smoke + separate boundary / infeasible_no_loc tables + plots
    sc_sha = sha256_canonical({"yaml": SPACECRAFT_YAML.read_text(encoding="utf-8")})
    cache = FalsificationCache(tmp_path / "adcs_cache.jsonl")
    ev = ADCSFalsificationEvaluator(
        sc_config_path=SPACECRAFT_YAML,
        sc_config_sha256=sc_sha,
        target=ArmTarget(arm_id="A7Z_zero_residual", label="A7Z_zero_residual"),
        run_config=FalsificationRunConfig(
            region="val", stratum="hard_infeas_probe", mode="dev", duration_s=12.0, max_workers=1
        ),
        cache=cache,
    )
    res_smoke = SobolRandomSearcher(
        dim=18,
        n_samples=2,
        seed=5000,
        seed_range=(5000, 9999),
        batch_size=2,
        simulate_non_controllable=True,
    ).run(ev)
    assert res_smoke.n_total_evals == 2
    for rec in res_smoke.records:
        for col in (
            "rw_torque_rate_rms_nm_s",
            "rw_torque_tv_nm",
            "rw_speed_zero_crossings",
            "effort_normalized_pointing_deg_nms",
            "infeasible_no_loc",
        ):
            assert col in rec.payload

    # Build tables with controllable, boundary, and infeasible (incl. infeasible_no_loc) rows
    synth_df = pd.DataFrame(
        [
            {
                **res_smoke.records[0].payload,
                "cohort": "sobol",
                "oracle_label": "controllable",
                "oracle_margin": 0.45,
                "loss_of_control": False,
                "infeasible_no_loc": False,
                "episode_simulated": True,
                "rms_attitude_err_deg": 0.15,
                "infeasibility_detected": False,
            },
            {
                **res_smoke.records[0].payload,
                "cohort": "hard_infeas_probe",
                "oracle_label": "boundary",
                "oracle_margin": 0.02,
                "loss_of_control": False,
                "infeasible_no_loc": False,
                "episode_simulated": True,
                "rms_attitude_err_deg": 1.2,
                "infeasibility_detected": True,
            },
            {
                **res_smoke.records[0].payload,
                "cohort": "hard_infeas_probe",
                "oracle_label": "infeasible",
                "oracle_margin": -0.45,
                "loss_of_control": False,
                "infeasible_no_loc": True,
                "episode_simulated": True,
                "rms_attitude_err_deg": 1.8,
                "infeasibility_detected": True,
                "correct_infeasibility_response": True,
                "infeas_detection_latency_s": 4.0,
            },
        ]
    )
    tables = build_falsification_tables(synth_df, [], pd.DataFrame())
    assert len(tables["arm_controllable_summary"]) == 1
    assert len(tables["boundary_samples_summary"]) == 1
    assert len(tables["infeasible_samples_summary"]) == 1
    assert int(tables["infeasible_samples_summary"].iloc[0]["infeasible_no_loc_count"]) == 1
    assert plot_failure_maps(synth_df, tmp_path / "fmap.png").exists()
    assert plot_searcher_and_coverage(
        pd.DataFrame(
            [
                {
                    "controller_arm": "A7Z_zero_residual",
                    "searcher_name": "sobol",
                    "loc_per_1000_ctrl": 0.0,
                    "rare_event_p_fail_cond": 0.0,
                    "rare_event_ub95_cond": 0.02,
                },
                {
                    "controller_arm": "A7Z_zero_residual",
                    "searcher_name": "subset_sim",
                    "loc_per_1000_ctrl": 0.0,
                    "rare_event_p_fail_cond": 0.0,
                    "rare_event_ub95_cond": 0.01,
                },
            ]
        ),
        tables["arm_controllable_summary"],
        tmp_path / "cov.png",
    ).exists()
