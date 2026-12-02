"""Shared evaluation metrics, episode runner, statistical analysis, and plotting."""

from adcs.evaluation.confirmatory import (
    compute_gmr_vs_ref,
    compute_km_rmst,
    deduplicate_arm_aliases,
    evaluate_h7_4_physical_supervisor_contrast,
    exact_clopper_pearson,
    exact_mcnemar_paired,
    holm_bonferroni_adjust,
    summarize_a7r_gmr_noise_band,
    two_stage_cluster_bootstrap_gmr_rmst,
    validate_no_duplicate_episodes,
)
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
    "compute_gmr_vs_ref",
    "compute_km_rmst",
    "deduplicate_arm_aliases",
    "evaluate_h7_4_physical_supervisor_contrast",
    "exact_clopper_pearson",
    "exact_mcnemar_paired",
    "holm_bonferroni_adjust",
    "summarize_a7r_gmr_noise_band",
    "two_stage_cluster_bootstrap_gmr_rmst",
    "validate_no_duplicate_episodes",
]
