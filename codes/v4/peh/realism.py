"""PEH sensor/actuator realism module for V4-P7 (discrete, deterministic, PIL-isolated)."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, replace
from typing import Literal

import numpy as np
from adcs.interfaces.types import FloatArray, SensorMeasurement
from adcs.utils.quaternion import quat_canonicalize, quat_normalize

RealismProfileName = Literal["ideal_baseline", "realism_nominal", "realism_severe"]


@dataclass(frozen=True)
class RealismProfile:
    """Deterministic PEH sensor and actuator realism configuration."""

    name: RealismProfileName
    enabled: bool = True
    # 1. Star-tracker latency (extra steps beyond SensorSuite) and update jitter probability
    st_latency_steps: int = 0
    st_jitter_prob: float = 0.0
    # 2. Sensor ADC LSB full-scale bit depth (0 = unquantized)
    st_adc_bits: int = 0
    gyro_adc_bits: int = 0
    mag_adc_bits: int = 0
    rw_speed_adc_bits: int = 0
    # 3. Gyro oversampling sub-samples averaged to 5 Hz (1 = disabled)
    gyro_oversample_n: int = 1
    # 4. Magnetometer blanking during active time-multiplexed MTQ windows
    mag_blank_on_mtq: bool = False
    mtq_blank_thresh_am2: float = 0.05
    mtq_duty_fraction: float = 1.0
    # 5. RW torque DAC quantization + extra first-order actuator lag
    rw_dac_levels: int = 0
    rw_extra_lag_tau_s: float = 0.0
    # 6. MTQ PWM quantization levels across [-2.0, 2.0] A*m^2
    mtq_pwm_levels: int = 0


REALISM_PROFILES: dict[RealismProfileName, RealismProfile] = {
    "ideal_baseline": RealismProfile(
        name="ideal_baseline",
        enabled=False,
    ),
    "realism_nominal": RealismProfile(
        name="realism_nominal",
        enabled=True,
        st_latency_steps=1,
        st_jitter_prob=0.10,
        st_adc_bits=12,
        gyro_adc_bits=12,
        mag_adc_bits=12,
        rw_speed_adc_bits=12,
        gyro_oversample_n=5,
        mag_blank_on_mtq=True,
        mtq_blank_thresh_am2=0.05,
        mtq_duty_fraction=0.75,
        rw_dac_levels=4096,
        rw_extra_lag_tau_s=0.03,
        mtq_pwm_levels=64,
    ),
    "realism_severe": RealismProfile(
        name="realism_severe",
        enabled=True,
        st_latency_steps=1,
        st_jitter_prob=0.35,
        st_adc_bits=10,
        gyro_adc_bits=10,
        mag_adc_bits=10,
        rw_speed_adc_bits=10,
        gyro_oversample_n=5,
        mag_blank_on_mtq=True,
        mtq_blank_thresh_am2=0.05,
        mtq_duty_fraction=0.60,
        rw_dac_levels=1024,
        rw_extra_lag_tau_s=0.06,
        mtq_pwm_levels=16,
    ),
}


def quantize_bipolar(arr: FloatArray, full_scale: float, levels: int) -> FloatArray:
    """Quantize values uniformly onto a symmetric bipolar DAC/ADC grid."""
    if levels <= 1 or full_scale <= 0.0:
        return arr.copy()
    lsb = (2.0 * full_scale) / float(levels)
    clipped = np.clip(arr, -full_scale, full_scale)
    return np.asarray(np.round(clipped / lsb) * lsb, dtype=np.float64)


class PEHRealismChannel:
    """Stateful per-episode deterministic sensor & actuator realism channel."""

    def __init__(
        self,
        profile: RealismProfile,
        *,
        seed: int,
        dt_s: float = 0.2,
        rw_full_scale_nm: float = 0.31,
        mtq_full_scale_am2: float = 2.0,
    ) -> None:
        self.profile = profile
        self._dt_s = float(dt_s)
        self._rw_fs = float(rw_full_scale_nm)
        self._mtq_fs = float(mtq_full_scale_am2)
        self._rng = np.random.default_rng(int(seed) + 77_003)
        self._st_hist: deque[tuple[float, FloatArray]] = deque(maxlen=8)
        self._prev_gyro: FloatArray | None = None
        self._rw_lag_state = np.zeros(3, dtype=np.float64)
        self._prev_mtq_cmd = np.zeros(3, dtype=np.float64)
        self.mag_blanked_steps = 0
        self.st_jittered_steps = 0

    def reset(self) -> None:
        """Reset channel history at episode start."""
        self._st_hist.clear()
        self._prev_gyro = None
        self._rw_lag_state = np.zeros(3, dtype=np.float64)
        self._prev_mtq_cmd = np.zeros(3, dtype=np.float64)
        self.mag_blanked_steps = 0
        self.st_jittered_steps = 0

    def filter_measurement(self, meas: SensorMeasurement) -> SensorMeasurement:
        """Apply sensor latency, jitter, quantization, gyro oversampling, and MTQ blanking."""
        if not self.profile.enabled:
            return meas

        p = self.profile
        # 1 & 2. Star-tracker queue latency + update jitter + ADC quantization
        st_q = meas.star_tracker_q_ib.copy()
        if p.st_adc_bits > 0:
            st_q = quat_canonicalize(quat_normalize(quantize_bipolar(st_q, 1.0, 1 << p.st_adc_bits)))
        if meas.star_tracker_valid:
            self._st_hist.append((float(meas.time_s), st_q.copy()))
        st_valid = bool(meas.star_tracker_valid)
        st_age = float(meas.star_tracker_age_s)
        if p.st_latency_steps > 0 and self._st_hist:
            extra_jit = 1 if (p.st_jitter_prob > 0.0 and self._rng.random() < p.st_jitter_prob) else 0
            if extra_jit > 0:
                self.st_jittered_steps += 1
            delay_steps = p.st_latency_steps + extra_jit
            idx = max(0, len(self._st_hist) - 1 - delay_steps)
            st_time_d, st_q = self._st_hist[idx]
            st_q = st_q.copy()
            st_age = max(st_age, float(meas.time_s) - st_time_d)

        # 3. Gyro oversampled averaging (linearly interpolated sub-samples + ADC LSB)
        gyro = meas.gyro_rad_s.copy()
        prev_g = gyro if self._prev_gyro is None else self._prev_gyro
        self._prev_gyro = gyro.copy()
        if p.gyro_oversample_n > 1:
            n_sub = p.gyro_oversample_n
            acc = np.zeros(3, dtype=np.float64)
            for s in range(n_sub):
                frac = float(s + 1) / float(n_sub)
                g_sub = prev_g * (1.0 - frac) + gyro * frac
                g_sub = g_sub + self._rng.normal(0.0, 1.0e-4, size=3)
                if p.gyro_adc_bits > 0:
                    g_sub = quantize_bipolar(g_sub, 0.5, 1 << p.gyro_adc_bits)
                acc += g_sub
            gyro = acc / float(n_sub)
        elif p.gyro_adc_bits > 0:
            gyro = quantize_bipolar(gyro, 0.5, 1 << p.gyro_adc_bits)

        # 4. Magnetometer ADC quantization + blanking during active MTQ step
        mag = meas.mag_body_t.copy()
        if p.mag_adc_bits > 0:
            mag = quantize_bipolar(mag, 1.0e-4, 1 << p.mag_adc_bits)
        mag_valid = bool(meas.mag_valid)
        if p.mag_blank_on_mtq and float(np.linalg.norm(self._prev_mtq_cmd)) > p.mtq_blank_thresh_am2:
            mag_valid = False
            self.mag_blanked_steps += 1

        # 5. RW tachometer quantization
        rw_spd = meas.rw_speed_rad_s.copy()
        if p.rw_speed_adc_bits > 0:
            rw_spd = quantize_bipolar(rw_spd, 600.0, 1 << p.rw_speed_adc_bits)

        return replace(
            meas,
            gyro_rad_s=gyro,
            star_tracker_q_ib=st_q,
            star_tracker_valid=st_valid,
            star_tracker_age_s=st_age,
            mag_body_t=mag,
            mag_valid=mag_valid,
            rw_speed_rad_s=rw_spd,
        )

    def apply_actuator_command(
        self, rw_cmd_nm: FloatArray, mtq_cmd_am2: FloatArray
    ) -> tuple[FloatArray, FloatArray]:
        """Quantize RW DAC / MTQ PWM commands and apply first-order RW loop lag + duty scaling."""
        rw = np.asarray(rw_cmd_nm, dtype=np.float64).copy()
        mtq = np.asarray(mtq_cmd_am2, dtype=np.float64).copy()
        self._prev_mtq_cmd = mtq.copy()

        if not self.profile.enabled:
            return rw, mtq

        p = self.profile
        if p.rw_dac_levels > 1:
            rw = quantize_bipolar(rw, self._rw_fs, p.rw_dac_levels)
        if p.rw_extra_lag_tau_s > 0.0:
            alpha = 1.0 - math.exp(-self._dt_s / p.rw_extra_lag_tau_s)
            self._rw_lag_state = self._rw_lag_state + alpha * (rw - self._rw_lag_state)
            rw = self._rw_lag_state.copy()

        if p.mtq_pwm_levels > 1:
            mtq = quantize_bipolar(mtq, self._mtq_fs, p.mtq_pwm_levels)
        if p.mtq_duty_fraction < 1.0:
            mtq = mtq * float(p.mtq_duty_fraction)
        return rw, mtq
