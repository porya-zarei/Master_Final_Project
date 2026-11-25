"""Control modules: reference generation, classical control, allocation, safety, supervisor, RL."""

from adcs.control.arms import (
    DEFAULT_TUNED_AFTC_CONFIG,
    V3_ARM_SPECS,
    V3_DEFAULT_EPS_G_NM,
    ArmSpec,
    build_v3_arm,
    default_cap_alloc,
    default_v3_gate_config,
    default_v3_supervisor_config,
)

__all__ = [
    "ArmSpec",
    "DEFAULT_TUNED_AFTC_CONFIG",
    "V3_ARM_SPECS",
    "V3_DEFAULT_EPS_G_NM",
    "build_v3_arm",
    "default_cap_alloc",
    "default_v3_gate_config",
    "default_v3_supervisor_config",
]
