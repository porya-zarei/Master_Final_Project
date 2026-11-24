"""Shared evaluation metrics, episode runner, statistical analysis, and plotting."""

from adcs.evaluation.feasibility import (
    FeasibilityOracleConfig,
    FeasibilityReport,
    PhysicalFeasibilityOracle,
    TrajectoryOptResult,
)
from adcs.evaluation.metrics import EpisodeMetrics, SuccessCriteria, compute_episode_metrics
from adcs.evaluation.runner import EpisodeLog, EpisodeRunner, EpisodeStepRecord

__all__ = [
    "EpisodeLog",
    "EpisodeMetrics",
    "EpisodeRunner",
    "EpisodeStepRecord",
    "FeasibilityOracleConfig",
    "FeasibilityReport",
    "PhysicalFeasibilityOracle",
    "SuccessCriteria",
    "TrajectoryOptResult",
    "compute_episode_metrics",
]
