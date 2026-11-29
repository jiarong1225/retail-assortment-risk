"""Retail Assortment Risk Analysis under Consumer Substitution Uncertainty.

Stage 2-6 local pre-checkpoint package: domain models, data ingestion,
bipartite graph, shared scenario calculations, independent full-scan baseline,
indexed assortment analyzer, and product screening module.
"""

from assortment_risk.baseline_analyzer import FullScanAnalyzer
from assortment_risk.graph import AssortmentGraph, ProductAggregateStats
from assortment_risk.indexed_analyzer import IndexedAssortmentAnalyzer
from assortment_risk.ingestion import (
    CleanedDataset,
    DataIngestionReport,
    clean_transactions,
    load_and_clean_data,
    load_product_catalog,
    normalize_optional_label,
    parse_product_catalog,
)
from assortment_risk.models import (
    VALID_GRANULARITIES,
    VALID_SCENARIO_MODES,
    EdgeStats,
    HouseholdExposure,
    ProductRecord,
    RemovalAnalysisResult,
    SubstitutionScenario,
)
from assortment_risk.scenarios import (
    FLOAT_ABS_TOL,
    FLOAT_REL_TOL,
    build_removal_analysis_result,
    compare_analysis_results,
    compute_household_scenario_risks,
    default_scenarios,
    historical_alternative_weight_ratio,
    validate_scenarios,
    verify_scenario_monotonicity,
)
from assortment_risk.screening import (
    VALID_ACTIVITY_STATUSES,
    VALID_SORT_FIELDS,
    ProductScreener,
    ProductScreeningEntry,
    compute_single_product_unbuffered_counts,
)

__all__ = [
    "FLOAT_ABS_TOL",
    "FLOAT_REL_TOL",
    "VALID_ACTIVITY_STATUSES",
    "VALID_GRANULARITIES",
    "VALID_SCENARIO_MODES",
    "VALID_SORT_FIELDS",
    "AssortmentGraph",
    "CleanedDataset",
    "DataIngestionReport",
    "EdgeStats",
    "FullScanAnalyzer",
    "HouseholdExposure",
    "IndexedAssortmentAnalyzer",
    "ProductAggregateStats",
    "ProductRecord",
    "ProductScreener",
    "ProductScreeningEntry",
    "RemovalAnalysisResult",
    "SubstitutionScenario",
    "build_removal_analysis_result",
    "clean_transactions",
    "compare_analysis_results",
    "compute_household_scenario_risks",
    "compute_single_product_unbuffered_counts",
    "default_scenarios",
    "historical_alternative_weight_ratio",
    "load_and_clean_data",
    "load_product_catalog",
    "normalize_optional_label",
    "parse_product_catalog",
    "validate_scenarios",
    "verify_scenario_monotonicity",
]
