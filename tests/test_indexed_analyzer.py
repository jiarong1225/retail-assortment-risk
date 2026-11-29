"""Independent unit and contract tests for Stage 6 IndexedAssortmentAnalyzer.

Verifies hand-calculated rational ground truth (P1/P2/P3 case), architectural
independence from FullScanAnalyzer, multi-product removal edge cases,
simultaneous removal of all alternatives, mixed buffered/unbuffered households,
category collisions, missing categories, gamma boundary cases, and error contracts.
"""

from __future__ import annotations

import ast
import inspect
import math

import pandas as pd
import pytest

import assortment_risk.indexed_analyzer as indexed_module
from assortment_risk.graph import AssortmentGraph
from assortment_risk.indexed_analyzer import IndexedAssortmentAnalyzer
from assortment_risk.ingestion import clean_transactions, parse_product_catalog
from assortment_risk.models import SubstitutionScenario
from assortment_risk.scenarios import (
    FLOAT_ABS_TOL,
    FLOAT_REL_TOL,
    default_scenarios,
    verify_scenario_monotonicity,
)


def _make_p1_p2_p3_graph() -> AssortmentGraph:
    """Exact Stage 5/6 hand-calculated synthetic fixture."""
    products_df = pd.DataFrame(
        [
            {"PRODUCT_ID": 1, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
            {"PRODUCT_ID": 2, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
            {"PRODUCT_ID": 3, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
        ]
    )
    tx_df = pd.DataFrame(
        [
            {"household_key": 10, "BASKET_ID": 100, "PRODUCT_ID": 1, "QUANTITY": 1, "SALES_VALUE": 2.00},
            {"household_key": 10, "BASKET_ID": 100, "PRODUCT_ID": 1, "QUANTITY": 1, "SALES_VALUE": 3.00},
            {"household_key": 10, "BASKET_ID": 101, "PRODUCT_ID": 1, "QUANTITY": 2, "SALES_VALUE": 5.00},
            {"household_key": 10, "BASKET_ID": 102, "PRODUCT_ID": 2, "QUANTITY": 1, "SALES_VALUE": 4.00},
            {"household_key": 10, "BASKET_ID": 103, "PRODUCT_ID": 3, "QUANTITY": 1, "SALES_VALUE": 3.00},
            {"household_key": 10, "BASKET_ID": 104, "PRODUCT_ID": 3, "QUANTITY": 1, "SALES_VALUE": 3.00},
        ]
    )
    return AssortmentGraph.from_cleaned_dataset(
        clean_transactions(tx_df, parse_product_catalog(products_df))
    )


def _make_complex_graph() -> AssortmentGraph:
    """Synthetic fixture covering mixed buffered/unbuffered, collisions, missing categories, promo $0."""
    products_df = pd.DataFrame(
        [
            {"PRODUCT_ID": 101, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
            {"PRODUCT_ID": 102, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
            {"PRODUCT_ID": 103, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "CHOC"},
            {"PRODUCT_ID": 201, "DEPARTMENT": "DRUG GM", "COMMODITY_DESC": "TOYS", "SUB_COMMODITY_DESC": "MISC"},
            {"PRODUCT_ID": 202, "DEPARTMENT": "DRUG GM", "COMMODITY_DESC": "HARDWARE", "SUB_COMMODITY_DESC": "MISC"},
            {"PRODUCT_ID": 301, "DEPARTMENT": "MISC. TRANS.", "COMMODITY_DESC": "NO COMMODITY DESCRIPTION", "SUB_COMMODITY_DESC": "SPECIAL"},
            {"PRODUCT_ID": 302, "DEPARTMENT": "MISC. TRANS.", "COMMODITY_DESC": "UNKNOWN", "SUB_COMMODITY_DESC": "SPECIAL"},
            {"PRODUCT_ID": 501, "DEPARTMENT": "PRODUCE", "COMMODITY_DESC": "APPLES", "SUB_COMMODITY_DESC": "GALA"},
        ]
    )
    tx_df = pd.DataFrame(
        [
            # h=1: 101 (buffered by 102 in WHITE), 201 (unbuffered: 202 is in HARDWARE, not TOYS!)
            {"household_key": 1, "BASKET_ID": 1001, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 4.0},
            {"household_key": 1, "BASKET_ID": 1002, "PRODUCT_ID": 102, "QUANTITY": 1, "SALES_VALUE": 4.0},
            {"household_key": 1, "BASKET_ID": 1003, "PRODUCT_ID": 102, "QUANTITY": 1, "SALES_VALUE": 4.0},
            {"household_key": 1, "BASKET_ID": 1004, "PRODUCT_ID": 201, "QUANTITY": 1, "SALES_VALUE": 10.0},
            {"household_key": 1, "BASKET_ID": 1005, "PRODUCT_ID": 202, "QUANTITY": 1, "SALES_VALUE": 8.0},
            # h=2: 101 ($0 promo) + 103 (CHOC MILK -> alternative only under commodity, not sub_commodity)
            {"household_key": 2, "BASKET_ID": 2001, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 0.0},
            {"household_key": 2, "BASKET_ID": 2002, "PRODUCT_ID": 103, "QUANTITY": 1, "SALES_VALUE": 3.0},
            # h=3: missing-category items 301 and 302
            {"household_key": 3, "BASKET_ID": 3001, "PRODUCT_ID": 301, "QUANTITY": 1, "SALES_VALUE": 2.5},
            {"household_key": 3, "BASKET_ID": 3002, "PRODUCT_ID": 302, "QUANTITY": 1, "SALES_VALUE": 2.5},
        ]
    )
    return AssortmentGraph.from_cleaned_dataset(
        clean_transactions(tx_df, parse_product_catalog(products_df))
    )


class TestIndexedAnalyzerIndependence:
    def test_does_not_import_baseline_or_pandas(self) -> None:
        tree = ast.parse(inspect.getsource(indexed_module))
        imported_modules: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_modules.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                imported_modules.add(node.module)
        assert not any("baseline_analyzer" in m for m in imported_modules)
        assert not any(m == "pandas" or m.startswith("pandas.") for m in imported_modules)
        assert "FullScanAnalyzer" not in indexed_module.__dict__


class TestIndexedAnalyzerHandCalculated:
    def test_exact_p1_p2_p3_ground_truth_at_gamma_0_5_and_boundaries(self) -> None:
        analyzer = IndexedAssortmentAnalyzer(_make_p1_p2_p3_graph())
        scenarios = (
            SubstitutionScenario.conservative("cons"),
            SubstitutionScenario.partial_substitution(0.0, "g0"),
            SubstitutionScenario.partial_substitution(0.5, "g05"),
            SubstitutionScenario.partial_substitution(1.0, "g1"),
            SubstitutionScenario.binary_optimistic("opt"),
        )
        # Duplicate removal selection [1, 2, 1] must deduplicate to {1, 2}
        res = analyzer.analyze_removal([1, 2, 1], granularity="sub_commodity", scenarios=scenarios)
        verify_scenario_monotonicity(res)

        assert res.removed_product_ids == frozenset({1, 2})
        assert res.exposed_household_count == 1
        assert res.unbuffered_household_count == 0

        exp = res.household_exposures[10]
        assert exp.removed_product_weights == {1: 2, 2: 1}
        assert exp.candidate_substitutes_by_product == {1: {3: 2}, 2: {3: 2}}
        assert exp.all_candidate_substitutes == frozenset({3})

        # Exact Stage 5/6 rational values at gamma = 0.5
        assert math.isclose(exp.scenario_freq_risks["g05"], 13.0 / 18.0, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)
        assert math.isclose(exp.scenario_sales_risks["g05"], 61.0 / 84.0, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)
        assert math.isclose(res.aggregate_incidences_at_risk["g05"], 13.0 / 6.0, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)
        assert math.isclose(res.aggregate_sales_at_risk["g05"], 61.0 / 6.0, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)

        # Boundary checks: gamma=0 equals conservative (1.0); binary_optimistic == 0.0
        assert exp.scenario_freq_risks["g0"] == exp.scenario_freq_risks["cons"] == 1.0
        assert exp.scenario_sales_risks["g0"] == exp.scenario_sales_risks["cons"] == 1.0
        assert exp.scenario_freq_risks["opt"] == 0.0
        assert exp.scenario_sales_risks["opt"] == 0.0
        assert 0.0 < exp.scenario_freq_risks["g1"] < exp.scenario_freq_risks["g05"] < 1.0

    def test_simultaneous_removal_of_all_historical_alternatives_makes_household_unbuffered(self) -> None:
        analyzer = IndexedAssortmentAnalyzer(_make_p1_p2_p3_graph())
        scenarios = default_scenarios()
        res = analyzer.analyze_removal([1, 2, 3], granularity="sub_commodity", scenarios=scenarios)
        assert res.exposed_household_count == 1
        assert res.unbuffered_household_count == 1
        exp = res.household_exposures[10]
        assert exp.all_candidate_substitutes == frozenset()
        for s in scenarios:
            assert exp.scenario_freq_risks[s.name] == 1.0
            assert exp.scenario_sales_risks[s.name] == 1.0


class TestIndexedAnalyzerEdgeCasesAndErrors:
    def test_mixed_buffered_and_unbuffered_removed_products_and_collisions(self) -> None:
        """Remove {101, 201}: for h=1, 101 is buffered by 102 (w=2), 201 is unbuffered (202 is in HARDWARE!)."""
        analyzer = IndexedAssortmentAnalyzer(_make_complex_graph())
        scenarios = default_scenarios()
        res = analyzer.analyze_removal([101, 201], granularity="sub_commodity", scenarios=scenarios)
        verify_scenario_monotonicity(res)

        assert res.exposed_household_count == 2  # h=1 (both 101 & 201) and h=2 (101 only)
        assert res.unbuffered_household_count == 2  # h=1 unbuffered on 201; h=2 unbuffered on 101

        h1 = res.household_exposures[1]
        assert h1.has_unbuffered_removed_product is True
        assert h1.is_fully_buffered is False
        assert h1.candidate_substitutes_by_product == {101: {102: 2}, 201: {}}
        # Binary optimistic: r(101)=0, r(201)=1 -> freq = 1/2 = 0.5, sales = 10/14 = 5/7
        opt_name = "Binary Optimistic (Any Historical Alternative)"
        assert math.isclose(h1.scenario_freq_risks[opt_name], 0.5, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)
        assert math.isclose(h1.scenario_sales_risks[opt_name], 10.0 / 14.0, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)

    def test_missing_category_empty_removal_zero_degree_and_error_contracts(self) -> None:
        analyzer = IndexedAssortmentAnalyzer(_make_complex_graph())
        scenarios = default_scenarios()

        # Missing category 301 must not match missing category 302
        res_missing = analyzer.analyze_removal([301], granularity="sub_commodity", scenarios=scenarios)
        assert res_missing.household_exposures[3].candidate_substitutes_by_product == {301: {}}
        assert res_missing.unbuffered_household_count == 1

        # Empty removal & zero-degree catalog SKU
        res_empty = analyzer.analyze_removal([], scenarios=scenarios)
        assert res_empty.exposed_household_count == 0
        assert res_empty.total_households_in_graph == 3

        res_zero = analyzer.analyze_removal([501], scenarios=scenarios)
        assert res_zero.exposed_household_count == 0
        assert res_zero.total_households_in_graph == 3

        # Error contracts
        with pytest.raises(TypeError):
            IndexedAssortmentAnalyzer("not_a_graph")  # type: ignore[arg-type]
        with pytest.raises(KeyError, match="Unknown product_id"):
            analyzer.analyze_removal([99999])
        with pytest.raises(TypeError, match="not bool"):
            analyzer.analyze_removal([False])  # type: ignore[list-item]
        with pytest.raises(ValueError, match="granularity"):
            analyzer.analyze_removal([101], granularity="department")
