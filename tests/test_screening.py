"""Discriminating unit and contract tests for Stage 6 ProductScreener.

Verifies:
    - Exact agreement between O(|E| + |P|) single-product unbuffered household
      counts and running IndexedAssortmentAnalyzer.analyze_removal([p]) per SKU
    - Clear separation of active_positive_sales, active_zero_sales, and zero_degree_catalog
    - Transparent low-sales quantile threshold excluding zero-degree SKUs
    - Competition ranking, exposure-vs-sales rank gaps, and deterministic tie-breaking
    - Department and hierarchical category filtering and invalid-input errors
"""

from __future__ import annotations

import math

import pandas as pd
import pytest

from assortment_risk.graph import AssortmentGraph
from assortment_risk.indexed_analyzer import IndexedAssortmentAnalyzer
from assortment_risk.ingestion import clean_transactions, parse_product_catalog
from assortment_risk.screening import (
    ProductScreener,
    compute_single_product_unbuffered_counts,
)


def _make_screening_graph() -> AssortmentGraph:
    products_df = pd.DataFrame(
        [
            # High sales, moderate reach (2 hh, $50)
            {"PRODUCT_ID": 101, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
            # Low sales ($4), broad reach (3 hh, 2 repeat!) -> huge positive exposure-vs-sales rank gap!
            {"PRODUCT_ID": 102, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
            # Active zero-sales promotional-only SKU (2 hh, $0.00)
            {"PRODUCT_ID": 103, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "SNACKS", "SUB_COMMODITY_DESC": "CHIPS"},
            # Exact tie in sales ($4) and households (1) with SKU 202
            {"PRODUCT_ID": 201, "DEPARTMENT": "DRUG GM", "COMMODITY_DESC": "TOYS", "SUB_COMMODITY_DESC": "MISC"},
            {"PRODUCT_ID": 202, "DEPARTMENT": "DRUG GM", "COMMODITY_DESC": "HARDWARE", "SUB_COMMODITY_DESC": "MISC"},
            # Missing category SKU (all buyers must be unbuffered)
            {"PRODUCT_ID": 301, "DEPARTMENT": "MISC. TRANS.", "COMMODITY_DESC": "UNKNOWN", "SUB_COMMODITY_DESC": "ITEM"},
            # Zero-degree catalog SKU (unpurchased)
            {"PRODUCT_ID": 501, "DEPARTMENT": "PRODUCE", "COMMODITY_DESC": "APPLES", "SUB_COMMODITY_DESC": "GALA"},
        ]
    )
    tx_df = pd.DataFrame(
        [
            # 101: h=1 ($25), h=2 ($25) -> 2 hh, $50
            {"household_key": 1, "BASKET_ID": 1, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 25.0},
            {"household_key": 2, "BASKET_ID": 2, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 25.0},
            # 102: h=1 (2 baskets, $2), h=2 (2 baskets, $1), h=3 (1 basket, $1) -> 3 hh, 2 repeat, $4
            {"household_key": 1, "BASKET_ID": 1, "PRODUCT_ID": 102, "QUANTITY": 1, "SALES_VALUE": 1.0},
            {"household_key": 1, "BASKET_ID": 3, "PRODUCT_ID": 102, "QUANTITY": 1, "SALES_VALUE": 1.0},
            {"household_key": 2, "BASKET_ID": 2, "PRODUCT_ID": 102, "QUANTITY": 1, "SALES_VALUE": 0.5},
            {"household_key": 2, "BASKET_ID": 4, "PRODUCT_ID": 102, "QUANTITY": 1, "SALES_VALUE": 0.5},
            {"household_key": 3, "BASKET_ID": 5, "PRODUCT_ID": 102, "QUANTITY": 1, "SALES_VALUE": 1.0},
            # 103: active zero-sales ($0.00 promo) bought by h=1 and h=3
            {"household_key": 1, "BASKET_ID": 6, "PRODUCT_ID": 103, "QUANTITY": 1, "SALES_VALUE": 0.0},
            {"household_key": 3, "BASKET_ID": 7, "PRODUCT_ID": 103, "QUANTITY": 1, "SALES_VALUE": 0.0},
            # 201 & 202: h=4 buys both (colliding bare 'MISC' in TOYS vs HARDWARE -> both unbuffered!)
            {"household_key": 4, "BASKET_ID": 8, "PRODUCT_ID": 201, "QUANTITY": 1, "SALES_VALUE": 4.0},
            {"household_key": 4, "BASKET_ID": 9, "PRODUCT_ID": 202, "QUANTITY": 1, "SALES_VALUE": 4.0},
            # 301: missing category, bought by h=4
            {"household_key": 4, "BASKET_ID": 10, "PRODUCT_ID": 301, "QUANTITY": 1, "SALES_VALUE": 2.0},
        ]
    )
    return AssortmentGraph.from_cleaned_dataset(
        clean_transactions(tx_df, parse_product_catalog(products_df))
    )


class TestProductScreener:
    def test_fast_unbuffered_counts_match_individual_removal_queries_exactly(self) -> None:
        """O(|E|+|P|) membership count must match IndexedAssortmentAnalyzer([p]) for EVERY catalog SKU."""
        graph = _make_screening_graph()
        analyzer = IndexedAssortmentAnalyzer(graph)

        for granularity in ("sub_commodity", "commodity"):
            fast_counts = compute_single_product_unbuffered_counts(graph, granularity=granularity)
            for pid in graph.catalog_product_ids:
                single_res = analyzer.analyze_removal([pid], granularity=granularity)
                assert fast_counts[pid] == single_res.unbuffered_household_count, (
                    f"Mismatch for pid={pid}, granularity={granularity}: "
                    f"{fast_counts[pid]} != {single_res.unbuffered_household_count}"
                )

    def test_activity_status_separation_ranks_and_tie_breaking(self) -> None:
        graph = _make_screening_graph()
        screener = ProductScreener(graph)

        # Active sales values (6 active SKUs): [0.0, 2.0, 4.0, 4.0, 4.0, 50.0] -> median = 4.0
        median_sales = screener.active_sales_quantile_threshold(0.50)
        assert median_sales is not None and math.isclose(median_sales, 4.0)

        entries, meta = screener.screen_products(
            include_zero_degree=True,
            sort_by="total_sales_value",
            descending=True,
        )
        assert meta["scope_active_products"] == 6
        assert meta["scope_active_positive_sales_products"] == 5
        assert meta["scope_active_zero_sales_products"] == 1
        assert meta["scope_zero_degree_catalog_products"] == 1

        by_id = {e.product_id: e for e in entries}
        assert by_id[101].activity_status == "active_positive_sales"
        assert by_id[103].activity_status == "active_zero_sales"
        assert by_id[501].activity_status == "zero_degree_catalog"
        assert by_id[501].sales_rank is None and by_id[501].exposure_rank is None

        # Competition ranking for ties at $4.0 (102, 201, 202 all share sales_rank == 2)
        assert by_id[101].sales_rank == 1
        assert by_id[102].sales_rank == by_id[201].sales_rank == by_id[202].sales_rank == 2
        assert by_id[301].sales_rank == 5
        assert by_id[103].sales_rank == 6

        # Exposure rank: 102 has 3 hh (rank 1), 101 & 103 tie at 2 hh (rank 2)
        assert by_id[102].exposure_rank == 1
        assert by_id[102].rank_gap_exposure_minus_sales == 2 - 1  # +1 (higher exposure than sales!)
        assert by_id[103].exposure_rank == 2
        assert by_id[103].rank_gap_exposure_minus_sales == 6 - 2  # +4

        # Deterministic tie-breaking by ascending product_id among $4.0 ties: [102, 201, 202]
        tied_order = [e.product_id for e in entries if math.isclose(e.total_sales_value, 4.0)]
        assert tied_order == [102, 201, 202]

    def test_low_sales_screening_and_department_filters(self) -> None:
        graph = _make_screening_graph()
        screener = ProductScreener(graph)

        # Bottom 50% active SKUs (sales <= 4.0), excluding zero-degree by default
        low_entries, meta = screener.screen_products(
            low_sales_quantile=0.50,
            min_repeat_households=1,
            sort_by="purchasing_household_count",
        )
        assert meta["quantile_sales_threshold"] == 4.0
        assert [e.product_id for e in low_entries] == [102]
        assert low_entries[0].repeat_household_count == 2
        assert low_entries[0].unbuffered_household_count == 1  # only h=3 lacks 101

        # Department filter
        drug_entries, _ = screener.screen_products(department="DRUG GM", sort_by="product_id", descending=False)
        assert [e.product_id for e in drug_entries] == [201, 202]

    def test_invalid_screening_arguments_raise(self) -> None:
        screener = ProductScreener(_make_screening_graph())
        with pytest.raises(ValueError, match="sort_by"):
            screener.screen_products(sort_by="nonexistent")
        with pytest.raises(ValueError, match="include_unbuffered=True"):
            screener.screen_products(include_unbuffered=False, sort_by="unbuffered_household_count")
        with pytest.raises(ValueError, match="quantile"):
            screener.active_sales_quantile_threshold(0.0)
        with pytest.raises(ValueError, match="granularity"):
            screener.screen_products(granularity="department")
