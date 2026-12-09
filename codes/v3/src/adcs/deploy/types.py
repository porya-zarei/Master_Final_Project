"""Pure-NumPy deployment types for extracted CCR v3 onboard controller."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

FloatArray = NDArray[np.float64]


@dataclass(frozen=True)
class DeployMeasurements:
    """Self-contained onboard sensor + guidance packet consumed by `CCRController.step`."""

    time_s: float
    gyro_rad_s: FloatArray  # shape (3,)
    gyro_valid: bool
    st_q_ib: FloatArray  # shape (4,) scalar-first quaternion
    st_valid: bool
    st_age_s: float
    mag_body_t: FloatArray  # shape (3,)
    mag_valid: bool
    rw_speed_rad_s: FloatArray  # shape (3,)
    rw_speed_valid: tuple[bool, bool, bool]
    ref_q_ir: FloatArray | None = None  # shape (4,)
    ref_omega_r: FloatArray | None = None  # shape (3,)
    position_eci_m: FloatArray | None = None  # optional fallback for LVLH guidance
    velocity_eci_m_s: FloatArray | None = None


@dataclass(frozen=True)
class DeployCommands:
    """Self-contained onboard actuator command & diagnostic output from `CCRController.step`."""

    rw_torque_cmd_nm: FloatArray  # shape (3,)
    mtq_dipole_cmd_am2: FloatArray  # shape (3,)
    tau_request_nm: FloatArray  # shape (3,)
    tau_allocated_nm: FloatArray  # shape (3,)
    tau_base_nm: FloatArray  # shape (3,)
    tau_rl_raw_nm: FloatArray  # shape (3,)
    tau_rl_gated_nm: FloatArray  # shape (3,)
    mode: str
    mode_code: int
    authority_infeasible: bool
    rl_enabled: bool
    rho: float
    alpha: float
    gamma_obs: float
    cap_confidence: float
    infeasibility_score: float
    diagnostics: dict[str, Any] = field(default_factory=dict)
