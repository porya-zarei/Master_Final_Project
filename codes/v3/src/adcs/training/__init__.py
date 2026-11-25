"""Gymnasium training environment and deterministic PyTorch SAC trainer."""

from adcs.training.asymmetric import V3SACConfig, V3SACTrainResult, train_v3_sac
from adcs.training.env import ADCSResidualEnv, EnvTrainConfig
from adcs.training.sac import SACConfig, SACTrainResult, train_sac
from adcs.training.v3_env import (
    CRITIC_OBS_DIM_ASYM,
    PRIVILEGED_EXTRA_DIM,
    ObsMode,
    SubprocV3EnvPool,
    V3EnvTrainConfig,
    V3ResidualEnv,
    default_obs_mode_for_arm,
)

__all__ = [
    "ADCSResidualEnv",
    "CRITIC_OBS_DIM_ASYM",
    "EnvTrainConfig",
    "ObsMode",
    "PRIVILEGED_EXTRA_DIM",
    "SACConfig",
    "SACTrainResult",
    "SubprocV3EnvPool",
    "V3EnvTrainConfig",
    "V3ResidualEnv",
    "V3SACConfig",
    "V3SACTrainResult",
    "default_obs_mode_for_arm",
    "train_sac",
    "train_v3_sac",
]
