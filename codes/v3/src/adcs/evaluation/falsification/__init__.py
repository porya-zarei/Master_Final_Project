"""Adversarial and rare-event falsification engine for CCR v3 (`V3-P7`)."""

from adcs.evaluation.falsification.cache import (
    FalsificationCache,
    load_checkpoint,
    make_cache_key,
    save_checkpoint_atomic,
)
from adcs.evaluation.falsification.engine import (
    ADCSFalsificationEvaluator,
    ArmTarget,
    FalsificationRunConfig,
    annotate_worst_cases,
    validate_falsification_access,
)
from adcs.evaluation.falsification.reporting import (
    build_falsification_tables,
    plot_failure_maps,
    plot_searcher_and_coverage,
)
from adcs.evaluation.falsification.searchers import (
    BatchEvaluatorProtocol,
    CMAESSearcher,
    CoverageEstimate,
    EvalPointResult,
    RareEventEstimate,
    SearcherResult,
    SobolRandomSearcher,
    SubsetSimulationSearcher,
    compute_controllable_coverage,
    reflect_unit_cube,
)
from adcs.evaluation.falsification.severity import (
    FAILURE_TAXONOMY_CATEGORIES,
    FailureTaxonomyResult,
    classify_failure_taxonomy,
    clopper_pearson_ci,
    clopper_pearson_upper,
    compute_failure_severity,
)

__all__ = [
    "ADCSFalsificationEvaluator",
    "ArmTarget",
    "BatchEvaluatorProtocol",
    "CMAESSearcher",
    "CoverageEstimate",
    "EvalPointResult",
    "FAILURE_TAXONOMY_CATEGORIES",
    "FailureTaxonomyResult",
    "FalsificationCache",
    "FalsificationRunConfig",
    "RareEventEstimate",
    "SearcherResult",
    "SobolRandomSearcher",
    "SubsetSimulationSearcher",
    "annotate_worst_cases",
    "build_falsification_tables",
    "classify_failure_taxonomy",
    "clopper_pearson_ci",
    "clopper_pearson_upper",
    "compute_controllable_coverage",
    "compute_failure_severity",
    "load_checkpoint",
    "make_cache_key",
    "plot_failure_maps",
    "plot_searcher_and_coverage",
    "reflect_unit_cube",
    "save_checkpoint_atomic",
    "validate_falsification_access",
]
