"""Shared evaluation metrics, episode runner, statistical analysis, and plotting."""

from adcs.evaluation.falsification import (
    ADCSFalsificationEvaluator,
    ArmTarget,
    CMAESSearcher,
    FalsificationCache,
    FalsificationRunConfig,
    SobolRandomSearcher,
    SubsetSimulationSearcher,
)
from adcs.evaluation.feasibility import (
    FeasibilityOracleConfig,
    FeasibilityReport,
    PhysicalFeasibilityOracle,
    TrajectoryOptResult,
)
from adcs.evaluation.metrics import EpisodeMetrics, SuccessCriteria, compute_episode_metrics
from adcs.evaluation.runner import EpisodeLog, EpisodeRunner, EpisodeStepRecord

__all__ = [
    "ADCSFalsificationEvaluator",
    "ArmTarget",
    "CMAESSearcher",
    "EpisodeLog",
    "EpisodeMetrics",
    "EpisodeRunner",
    "EpisodeStepRecord",
    "FalsificationCache",
    "FalsificationRunConfig",
    "FeasibilityOracleConfig",
    "FeasibilityReport",
    "PhysicalFeasibilityOracle",
    "SobolRandomSearcher",
    "SubsetSimulationSearcher",
    "SuccessCriteria",
    "TrajectoryOptResult",
    "compute_episode_metrics",
]
