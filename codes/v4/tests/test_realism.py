"""Unit tests for V4-P7 PEH sensor/actuator realism module."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

V4_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = V4_ROOT.parents[1]
V3_SRC = V4_ROOT.parent / "v3" / "src"
for p in (str(REPO_ROOT), str(V3_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from adcs.interfaces.types import SensorMeasurement

from codes.v4.peh.realism import REALISM_PROFILES, PEHRealismChannel, quantize_bipolar


def _dummy_meas(t: float) -> SensorMeasurement:
    return SensorMeasurement(
        time_s=t,
        gyro_rad_s=np.array([0.01234, -0.00456, 0.00789], dtype=np.float64),
        gyro_valid=True,
        star_tracker_q_ib=np.array([0.9998, 0.01, -0.01, 0.014], dtype=np.float64),
        star_tracker_valid=True,
        star_tracker_age_s=0.0,
        mag_body_t=np.array([2.5e-5, -1.2e-5, 3.1e-5], dtype=np.float64),
        mag_valid=True,
        rw_speed_rad_s=np.array([123.45, -45.67, 89.01], dtype=np.float64),
        rw_speed_valid=(True, True, True),
    )


def test_ideal_baseline_is_exact_passthrough() -> None:
    ch = PEHRealismChannel(REALISM_PROFILES["ideal_baseline"], seed=75000)
    m = _dummy_meas(0.4)
    m2 = ch.filter_measurement(m)
    assert np.array_equal(m2.gyro_rad_s, m.gyro_rad_s)
    assert np.array_equal(m2.star_tracker_q_ib, m.star_tracker_q_ib)
    assert m2.mag_valid is True
    rw_in = np.array([0.111, -0.022, 0.033], dtype=np.float64)
    mtq_in = np.array([0.5, -0.5, 0.0], dtype=np.float64)
    rw_out, mtq_out = ch.apply_actuator_command(rw_in, mtq_in)
    assert np.array_equal(rw_out, rw_in)
    assert np.array_equal(mtq_out, mtq_in)


def test_mtq_blanking_pwm_and_lag_deterministic() -> None:
    c1 = PEHRealismChannel(REALISM_PROFILES["realism_nominal"], seed=75001)
    c2 = PEHRealismChannel(REALISM_PROFILES["realism_nominal"], seed=75001)
    for step in range(4):
        m = _dummy_meas(step * 0.2)
        f1 = c1.filter_measurement(m)
        f2 = c2.filter_measurement(m)
        assert np.allclose(f1.gyro_rad_s, f2.gyro_rad_s, atol=0.0, rtol=0.0)
        assert np.allclose(f1.star_tracker_q_ib, f2.star_tracker_q_ib, atol=0.0, rtol=0.0)
        if step == 0:
            assert f1.mag_valid is True
        else:
            assert f1.mag_valid is False
        assert np.isclose(np.linalg.norm(f1.star_tracker_q_ib), 1.0, atol=1e-12)
        rw1, mtq1 = c1.apply_actuator_command(
            np.array([0.15, -0.1, 0.05], dtype=np.float64),
            np.array([1.2, -0.8, 0.3], dtype=np.float64),
        )
        rw2, mtq2 = c2.apply_actuator_command(
            np.array([0.15, -0.1, 0.05], dtype=np.float64),
            np.array([1.2, -0.8, 0.3], dtype=np.float64),
        )
        assert np.array_equal(rw1, rw2)
        assert np.array_equal(mtq1, mtq2)
        assert np.all(np.abs(mtq1) <= 2.0 * 0.75 + 1e-12)
        assert abs(rw1[0]) <= 0.15 + 2.0e-4
        if step == 0:
            assert abs(rw1[0]) < 0.15
    assert c1.mag_blanked_steps == 3


def test_quantize_bipolar_bounds() -> None:
    x = np.array([-5.0, 0.0, 1.23, 5.0], dtype=np.float64)
    q = quantize_bipolar(x, 2.0, 16)
    assert q[0] == -2.0 and q[3] == 2.0
    assert abs(q[2] - 1.25) <= 1e-12
