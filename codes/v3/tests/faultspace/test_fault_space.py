"""Unit and geometric-disjointness tests for V3-P4 Parameterized FaultSpace."""

from __future__ import annotations

import numpy as np
import pytest

from adcs.evaluation import PhysicalFeasibilityOracle
from adcs.faults import (
    CONCRETE_STRATA,
    QUARANTINED_SEEDS,
    REGION_SPECS,
    UNIT_DIM,
    FaultInjector,
    FaultSpace,
    decode_unit_vector,
)
from adcs.utils import load_spacecraft_config

SPACECRAFT_YAML = (
    __import__("pathlib").Path(__file__).resolve().parents[2] / "spacecraft_config.yaml"
)


def test_deterministic_sampling_random_sobol_lhs() -> None:
    fs = FaultSpace()
    for method in ("random", "sobol", "lhs"):
        a = fs.sample("val", 12, seed=5050, method=method, stratum="mixed")  # type: ignore[arg-type]
        b = fs.sample("val", 12, seed=5050, method=method, stratum="mixed")  # type: ignore[arg-type]
        assert [x.fault_sample_id for x in a] == [x.fault_sample_id for x in b]
        assert [x.to_scenario_spec() for x in a] == [x.to_scenario_spec() for x in b]


def test_quarantined_and_out_of_range_seeds_rejected() -> None:
    fs = FaultSpace()
    for q_seed in QUARANTINED_SEEDS:
        with pytest.raises(ValueError):
            fs.sample("train", 1, seed=q_seed)
        with pytest.raises(ValueError):
            fs.audit_region_label_distribution(
                "val", PhysicalFeasibilityOracle(load_spacecraft_config(SPACECRAFT_YAML)),
                n_samples=2,
                audit_seed=q_seed,
            )

    # Wrong region seed ranges must raise ValueError
    with pytest.raises(ValueError):
        fs.sample("train", 5, seed=5050)
    with pytest.raises(ValueError):
        fs.sample("val", 5, seed=1500)
    with pytest.raises(ValueError):
        fs.sample("val", 10, seed=9995)  # overflows val range > 9999


def test_region_parameter_disjointness_and_inertia_validity() -> None:
    def _open_disjoint(a: tuple[float, float], b: tuple[float, float]) -> bool:
        return a[1] <= b[0] + 1e-12 or b[1] <= a[0] + 1e-12

    train_s = REGION_SPECS["train"]
    val_s = REGION_SPECS["val"]
    ood_s = REGION_SPECS["test_OOD"]
    stress_s = REGION_SPECS["stress"]

    # Check continuous severity/timing/initial brackets have disjoint open interiors across
    # train vs val vs test_OOD vs stress
    bracket_attrs = (
        "rw_bias_mag_range_nm",
        "rw_coulomb_range_nm",
        "onset_range_s",
        "ramp_range_s",
        "st_dropout_dur_range_s",
        "inertia_dev_range",
        "rw_lag_scale_range",
        "init_att_deg_range",
        "init_rate_rad_s_range",
        "init_h_mag_range_nms",
        "mtq_eff_range",
    )
    ordered = (train_s, val_s, ood_s, stress_s)
    for attr in bracket_attrs:
        for i in range(len(ordered)):
            for j in range(i + 1, len(ordered)):
                bi = getattr(ordered[i], attr)
                bj = getattr(ordered[j], attr)
                assert _open_disjoint(bi, bj), (
                    f"Overlap on {attr}: {ordered[i].name} vs {ordered[j].name}"
                )

    # Check multi-bracket rw_eff_brackets disjointness across train, val, OOD, stress
    for i in range(len(ordered)):
        for j in range(i + 1, len(ordered)):
            for bi in ordered[i].rw_eff_brackets:
                for bj in ordered[j].rw_eff_brackets:
                    assert _open_disjoint(bi, bj)

    # Check primary wheel index OOD holdout
    assert set(train_s.primary_wheel_indices).isdisjoint(set(ood_s.primary_wheel_indices))

    # Check physical triangle inequality holds for extreme stress inertia mismatches
    fs = FaultSpace()
    for region in ("train", "val"):
        seed = 1200 if region == "train" else 5200
        for s in fs.sample(region, 20, seed=seed, stratum="mismatch"):  # type: ignore[arg-type]
            eig = np.sort(np.asarray(s.inertia_scale_xyz))
            assert eig[0] > 0.0 and eig[0] + eig[1] > eig[2]


def test_scenario_export_and_fault_injector_compatibility() -> None:
    sc_cfg = load_spacecraft_config(SPACECRAFT_YAML)
    oracle = PhysicalFeasibilityOracle(sc_cfg)
    fs = FaultSpace()
    for idx, strat in enumerate(CONCRETE_STRATA):
        samples = fs.sample("val", 4, seed=5300 + idx * 10, stratum=strat, method="lhs")
        for smp in samples:
            spec = smp.to_scenario_spec()
            assert spec.duration_s == 160.0
            assert spec.split == "val"
            inj = FaultInjector(sc_cfg, spec.events)
            for t in (0.0, 20.0, 60.0, 120.0):
                inj.evaluate(t)
            rep = oracle.evaluate(spec, seed=smp.sample_seed, run_trajectory_opt=False)
            assert rep.label in ("controllable", "boundary", "infeasible")


def test_unit_vector_decode_for_falsification() -> None:
    rng = np.random.default_rng(77)
    u = rng.random(UNIT_DIM)
    s1 = decode_unit_vector(u, region="val", stratum="combined", sample_seed=5600)
    s2 = decode_unit_vector(u, region="val", stratum="combined", sample_seed=5600)
    assert s1.fault_sample_id == s2.fault_sample_id
    assert len(s1.unit_vector) == UNIT_DIM
    with pytest.raises(ValueError):
        decode_unit_vector(np.ones(5), region="val", stratum="nominal", sample_seed=5600)
