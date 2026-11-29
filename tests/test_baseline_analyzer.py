"""Discriminating unit and contract tests for Stage 5 independent FullScanAnalyzer.

All fixtures are small, explicitly labeled synthetic datasets with manually
calculated expected outputs covering:
    - Hand-calculated P1/P2 removal with P3 substitute (13/18 freq, 61/84 sales)
    - Simultaneous multi-product removal excluding R from candidate substitutes
    - Overlapping household sets without double counting
    - Unbuffered households & missing category keys
    - Hierarchical category collisions across commodities and departments
    - Duplicate basket-product rows (distinct baskets vs. transaction rows)
    - Zero-dollar promotional purchases & zero-sales denominator handling
    - Empty removal sets, zero-degree catalog products, unknown product IDs
    - Empty transaction datasets and strict independence from AssortmentGraph
"""

from __future__ import annotations

import inspect
import math

import pandas as pd
import pytest

import assortment_risk.baseline_analyzer as baseline_module
from assortment_risk.baseline_analyzer import FullScanAnalyzer
from assortment_risk.ingestion import clean_transactions, parse_product_catalog
from assortment_risk.models import SubstitutionScenario
from assortment_risk.scenarios import (
    FLOAT_ABS_TOL,
    FLOAT_REL_TOL,
    default_scenarios,
    verify_scenario_monotonicity,
)


def _make_p1_p2_p3_dataset():
    """Exact synthetic fixture for the Stage 5 Section 9 hand-calculated case."""
    products_df = pd.DataFrame(
        [
            {"PRODUCT_ID": 1, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
            {"PRODUCT_ID": 2, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
            {"PRODUCT_ID": 3, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
        ]
    )
    tx_df = pd.DataFrame(
        [
            # P1 in 2 distinct baskets totaling $10 (split line in b=10 verifies distinct-basket vs row count!)
            {"household_key": 10, "BASKET_ID": 100, "PRODUCT_ID": 1, "QUANTITY": 1, "SALES_VALUE": 2.00},
            {"household_key": 10, "BASKET_ID": 100, "PRODUCT_ID": 1, "QUANTITY": 1, "SALES_VALUE": 3.00},
            {"household_key": 10, "BASKET_ID": 101, "PRODUCT_ID": 1, "QUANTITY": 2, "SALES_VALUE": 5.00},
            # P2 in 1 basket totaling $4
            {"household_key": 10, "BASKET_ID": 102, "PRODUCT_ID": 2, "QUANTITY": 1, "SALES_VALUE": 4.00},
            # P3 in 2 distinct baskets totaling $6
            {"household_key": 10, "BASKET_ID": 103, "PRODUCT_ID": 3, "QUANTITY": 1, "SALES_VALUE": 3.00},
            {"household_key": 10, "BASKET_ID": 104, "PRODUCT_ID": 3, "QUANTITY": 1, "SALES_VALUE": 3.00},
        ]
    )
    return clean_transactions(tx_df, parse_product_catalog(products_df))


def _make_rich_synthetic_dataset():
    """Multi-household synthetic fixture exercising collisions, overlaps, promo $0, and zero-degree SKUs."""
    products_df = pd.DataFrame(
        [
            # Same composite sub_commodity: 101, 102, 103
            {"PRODUCT_ID": 101, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "FLUID MILK", "SUB_COMMODITY_DESC": "WHITE MILK"},
            {"PRODUCT_ID": 102, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "FLUID MILK", "SUB_COMMODITY_DESC": "WHITE MILK"},
            {"PRODUCT_ID": 103, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "FLUID MILK", "SUB_COMMODITY_DESC": "WHITE MILK"},
            # Same commodity ("FLUID MILK"), DIFFERENT sub_commodity ("CHOC MILK")
            {"PRODUCT_ID": 104, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "FLUID MILK", "SUB_COMMODITY_DESC": "CHOC MILK"},
            # Collision test: same bare sub_commodity "MISC" under different commodities/departments
            {"PRODUCT_ID": 201, "DEPARTMENT": "DRUG GM", "COMMODITY_DESC": "TOYS", "SUB_COMMODITY_DESC": "MISC"},
            {"PRODUCT_ID": 202, "DEPARTMENT": "DRUG GM", "COMMODITY_DESC": "HARDWARE", "SUB_COMMODITY_DESC": "MISC"},
            {"PRODUCT_ID": 203, "DEPARTMENT": "AUTOMOTIVE", "COMMODITY_DESC": "COUPON", "SUB_COMMODITY_DESC": "MISC"},
            # Missing category keys (two separate SKUs with None keys must NOT match each other!)
            {"PRODUCT_ID": 301, "DEPARTMENT": "MISC. TRANS.", "COMMODITY_DESC": "NO COMMODITY DESCRIPTION", "SUB_COMMODITY_DESC": "ITEM A"},
            {"PRODUCT_ID": 302, "DEPARTMENT": "MISC. TRANS.", "COMMODITY_DESC": "UNKNOWN", "SUB_COMMODITY_DESC": "ITEM A"},
            # Zero-degree unpurchased catalog SKU
            {"PRODUCT_ID": 501, "DEPARTMENT": "PRODUCE", "COMMODITY_DESC": "APPLES", "SUB_COMMODITY_DESC": "GALA"},
        ]
    )
    tx_df = pd.DataFrame(
        [
            # Household 1: buys 101 (2 baskets, $8), 102 (1 basket, $4), 104 (3 baskets, $9)
            {"household_key": 1, "BASKET_ID": 1001, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 4.0},
            {"household_key": 1, "BASKET_ID": 1002, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 4.0},
            {"household_key": 1, "BASKET_ID": 1002, "PRODUCT_ID": 102, "QUANTITY": 1, "SALES_VALUE": 4.0},
            {"household_key": 1, "BASKET_ID": 1003, "PRODUCT_ID": 104, "QUANTITY": 1, "SALES_VALUE": 3.0},
            {"household_key": 1, "BASKET_ID": 1004, "PRODUCT_ID": 104, "QUANTITY": 1, "SALES_VALUE": 3.0},
            {"household_key": 1, "BASKET_ID": 1005, "PRODUCT_ID": 104, "QUANTITY": 1, "SALES_VALUE": 3.0},
            # Household 2: buys 102 (1 basket, $0 promo!), 103 (2 baskets, $6)
            {"household_key": 2, "BASKET_ID": 2001, "PRODUCT_ID": 102, "QUANTITY": 1, "SALES_VALUE": 0.0},
            {"household_key": 2, "BASKET_ID": 2002, "PRODUCT_ID": 103, "QUANTITY": 1, "SALES_VALUE": 3.0},
            {"household_key": 2, "BASKET_ID": 2003, "PRODUCT_ID": 103, "QUANTITY": 1, "SALES_VALUE": 3.0},
            # Household 3: buys colliding "MISC" items 201 and 202, plus missing-category 301 and 302
            {"household_key": 3, "BASKET_ID": 3001, "PRODUCT_ID": 201, "QUANTITY": 1, "SALES_VALUE": 5.0},
            {"household_key": 3, "BASKET_ID": 3002, "PRODUCT_ID": 202, "QUANTITY": 1, "SALES_VALUE": 7.0},
            {"household_key": 3, "BASKET_ID": 3003, "PRODUCT_ID": 301, "QUANTITY": 1, "SALES_VALUE": 2.0},
            {"household_key": 3, "BASKET_ID": 3004, "PRODUCT_ID": 302, "QUANTITY": 1, "SALES_VALUE": 3.0},
        ]
    )
    return clean_transactions(tx_df, parse_product_catalog(products_df))


class TestFullScanAnalyzerIndependence:
    def test_baseline_module_does_not_import_or_reference_assortment_graph(self) -> None:
        source = inspect.getsource(baseline_module)
        assert "from assortment_risk.graph" not in source
        assert "import assortment_risk.graph" not in source
        assert "AssortmentGraph" not in baseline_module.__dict__


class TestFullScanHandCalculatedCases:
    def test_exact_p1_p2_removal_with_p3_substitute_and_duplicate_basket_line(self) -> None:
        """Independently calculated ground truth under gamma=0.5:
        - Exposed household: {10}
        - Removed weights: {1: 2, 2: 1} (despite 3 rows for P1, distinct baskets == 2!)
        - Removed sales: {1: 10.0, 2: 4.0}
        - Eligible substitutes for both P1 and P2: {3: 2} (P1 and P2 strictly excluded!)
        - Freq risk = 13/18, Sales risk = 61/84
        - Agg households = 13/18, Agg incidences = 13/6, Agg sales = 61/6
        """
        analyzer = FullScanAnalyzer(_make_p1_p2_p3_dataset())
        scen = SubstitutionScenario.partial_substitution(0.5, name="gamma_0.5")
        # Also include duplicate selection [1, 2, 1] to verify deduplication
        result = analyzer.analyze_removal([1, 2, 1], granularity="sub_commodity", scenarios=(scen,))

        assert result.removed_product_ids == frozenset({1, 2})
        assert result.exposed_household_count == 1
        assert result.total_households_in_graph == 1
        assert result.unbuffered_household_count == 0

        exp = result.household_exposures[10]
        assert exp.removed_product_weights == {1: 2, 2: 1}
        assert exp.total_purchase_incidences == 5  # 2 + 1 + 2 (NOT 6 raw rows!)
        assert math.isclose(exp.total_sales_value, 20.0, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)
        assert exp.candidate_substitutes_by_product == {1: {3: 2}, 2: {3: 2}}
        assert exp.all_candidate_substitutes == frozenset({3})

        assert math.isclose(exp.scenario_freq_risks["gamma_0.5"], 13.0 / 18.0, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)
        assert math.isclose(exp.scenario_sales_risks["gamma_0.5"], 61.0 / 84.0, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)
        assert math.isclose(result.aggregate_households_at_risk["gamma_0.5"], 13.0 / 18.0, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)
        assert math.isclose(result.aggregate_incidences_at_risk["gamma_0.5"], 13.0 / 6.0, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)
        assert math.isclose(result.aggregate_sales_at_risk["gamma_0.5"], 61.0 / 6.0, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)


class TestFullScanMultiProductGranularityAndEdgeCases:
    def test_overlapping_households_granularity_shift_and_promo_zero_sales(self) -> None:
        """Removing {101, 102}:
        - Household 1 bought BOTH 101 and 102 (counted ONCE, not twice!).
          * Under sub_commodity: no remaining WHITE MILK -> unbuffered (risk=1.0 all scenarios).
          * Under commodity: 104 (CHOC MILK, w=3) IS a remaining FLUID MILK alternative!
        - Household 2 bought 102 ($0.00 promo) and 103 (WHITE MILK, w=2) -> buffered under BOTH
          granularities, with sales_risk == 0.0 due to zero-denominator contract!
        """
        analyzer = FullScanAnalyzer(_make_rich_synthetic_dataset())
        scenarios = default_scenarios()

        res_sub = analyzer.analyze_removal([101, 102], granularity="sub_commodity", scenarios=scenarios)
        verify_scenario_monotonicity(res_sub)

        assert res_sub.exposed_household_count == 2  # {1, 2}, no double counting of h=1
        assert res_sub.total_households_in_graph == 3
        assert res_sub.unbuffered_household_count == 1  # only h=1 is unbuffered

        h1_sub = res_sub.household_exposures[1]
        assert h1_sub.candidate_substitutes_by_product == {101: {}, 102: {}}
        for s in scenarios:
            assert h1_sub.scenario_freq_risks[s.name] == 1.0
            assert h1_sub.scenario_sales_risks[s.name] == 1.0

        h2_sub = res_sub.household_exposures[2]
        assert h2_sub.candidate_substitutes_by_product == {102: {103: 2}}
        assert h2_sub.removed_sales_value == 0.0
        for s in scenarios:
            assert h2_sub.scenario_sales_risks[s.name] == 0.0
        # For h=2, w(102)=1, w_sub=2 -> b=2/3; under gamma=0.5, freq_risk = 1 - 0.5*(2/3) = 2/3
        assert math.isclose(
            h2_sub.scenario_freq_risks["Partial Substitution (gamma=0.50)"],
            2.0 / 3.0,
            rel_tol=FLOAT_REL_TOL,
            abs_tol=FLOAT_ABS_TOL,
        )
        # Aggregate sales at risk under sub_commodity = $12.00 across all scenarios (since h=1 unbuffered, h=2 $0)
        for s in scenarios:
            assert math.isclose(res_sub.aggregate_sales_at_risk[s.name], 12.0, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)

        # Now switch to broader commodity granularity: h=1 gains 104 (w=3) as substitute!
        res_comm = analyzer.analyze_removal([101, 102], granularity="commodity", scenarios=scenarios)
        verify_scenario_monotonicity(res_comm)
        assert res_comm.unbuffered_household_count == 0
        h1_comm = res_comm.household_exposures[1]
        assert h1_comm.candidate_substitutes_by_product == {101: {104: 3}, 102: {104: 3}}
        # Under binary optimistic, h=1 sales risk drops from $12.00 to $0.00
        assert res_comm.aggregate_sales_at_risk["Binary Optimistic (Any Historical Alternative)"] == 0.0

    def test_hierarchical_collision_and_missing_categories_never_create_false_substitutes(self) -> None:
        """Household 3 bought 201 (TOYS/MISC) & 202 (HARDWARE/MISC), and 301 & 302 (both None keys).
        Removing 201 must NOT match 202; removing 301 must NOT match 302!
        """
        analyzer = FullScanAnalyzer(_make_rich_synthetic_dataset())
        scenarios = default_scenarios()

        res_collision = analyzer.analyze_removal([201], granularity="sub_commodity", scenarios=scenarios)
        assert res_collision.exposed_household_count == 1
        assert res_collision.household_exposures[3].candidate_substitutes_by_product == {201: {}}
        assert res_collision.unbuffered_household_count == 1

        res_missing = analyzer.analyze_removal([301], granularity="sub_commodity", scenarios=scenarios)
        assert res_missing.exposed_household_count == 1
        assert res_missing.household_exposures[3].candidate_substitutes_by_product == {301: {}}
        for s in scenarios:
            assert res_missing.household_exposures[3].scenario_freq_risks[s.name] == 1.0

    def test_empty_removal_zero_degree_product_unknown_id_and_empty_dataset(self) -> None:
        analyzer = FullScanAnalyzer(_make_rich_synthetic_dataset())
        scenarios = default_scenarios()

        # Empty removal set
        res_empty = analyzer.analyze_removal([], scenarios=scenarios)
        assert res_empty.removed_product_ids == frozenset()
        assert res_empty.exposed_household_count == 0
        assert res_empty.total_households_in_graph == 3
        assert res_empty.exposed_household_rate == 0.0

        # Valid zero-degree catalog product (501)
        res_zero = analyzer.analyze_removal([501], scenarios=scenarios)
        assert res_zero.removed_product_ids == frozenset({501})
        assert res_zero.exposed_household_count == 0
        assert res_zero.total_households_in_graph == 3

        # Unknown product ID raises KeyError; boolean raises TypeError; invalid granularity raises ValueError
        with pytest.raises(KeyError, match="Unknown product_id"):
            analyzer.analyze_removal([999999])
        with pytest.raises(TypeError, match="not bool"):
            analyzer.analyze_removal([True])  # type: ignore[list-item]
        with pytest.raises(ValueError, match="granularity"):
            analyzer.analyze_removal([101], granularity="department")

        # Empty transactions dataset
        products_df = pd.DataFrame(
            [{"PRODUCT_ID": 101, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"}]
        )
        empty_tx = pd.DataFrame(
            columns=["household_key", "BASKET_ID", "PRODUCT_ID", "QUANTITY", "SALES_VALUE"]
        )
        empty_analyzer = FullScanAnalyzer(clean_transactions(empty_tx, parse_product_catalog(products_df)))
        res_no_tx = empty_analyzer.analyze_removal([101], scenarios=scenarios)
        assert res_no_tx.exposed_household_count == 0
        assert res_no_tx.total_households_in_graph == 0
        assert res_no_tx.exposed_household_rate == 0.0
