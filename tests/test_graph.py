"""Discriminating unit and invariant tests for Stage 4 AssortmentGraph.

All fixtures are small, explicitly labeled synthetic datasets with manually
verified expected values designed to catch plausible broken graph
implementations (counting rows instead of distinct baskets, using quantity as
edge weight, dropping zero-degree catalog products, asymmetric indexes,
confusing unique trips with purchase incidences, merging unrelated category
paths, or exposing mutable internal state).
"""

from __future__ import annotations

import math

import pandas as pd
import pytest

from assortment_risk.graph import AssortmentGraph, ProductAggregateStats
from assortment_risk.ingestion import clean_transactions, parse_product_catalog


def _build_synthetic_dataset():
    """Construct a small synthetic CleanedDataset with hand-calculated ground truth.

    Products (7 total):
        101: (GROCERY, FLUID MILK, WHITE MILK)
        102: (GROCERY, FLUID MILK, WHITE MILK)
        201: (DRUG GM, TOYS, MISC)              # sub_commodity collision test
        202: (DRUG GM, HARDWARE, MISC)          # sub_commodity collision test
        203: (AUTOMOTIVE, COUPON, MISC)         # cross-dept collision test
        301: (MISC. TRANS., None, SPECIAL ITEM) # missing parent commodity -> key None
        501: (PRODUCE, APPLES, GALA)            # zero-degree unpurchased catalog SKU

    Transactions (cleaned):
        h=1, b=10, p=101, qty=5, sales=3.00  | same (h=1, b=10, p=101) duplicate/split line:
        h=1, b=10, p=101, qty=2, sales=2.00  | -> w(1, 101) increments by 1 (not 2!), sales += 5.00
        h=1, b=11, p=101, qty=3, sales=4.00     -> w(1, 101) = 2, v(1, 101) = 9.00
        h=1, b=10, p=102, qty=4, sales=0.00     -> SAME basket b=10, promo $0 -> w(1, 102) = 1, v(1, 102) = 0.00
        h=1, b=12, p=201, qty=1, sales=6.50     -> w(1, 201) = 1, v(1, 201) = 6.50
        h=2, b=20, p=101, qty=1, sales=3.50     -> w(2, 101) = 1, v(2, 101) = 3.50
        h=2, b=21, p=202, qty=10, sales=12.00   -> w(2, 202) = 1, v(2, 202) = 12.00
        h=2, b=22, p=301, qty=1, sales=1.50     -> w(2, 301) = 1, v(2, 301) = 1.50 (uncategorized key None)

    Ground-truth summary:
        - |H| = 2 ({1, 2}); |P_cat| = 7; |P_act| = 5 ({101, 102, 201, 202, 301}); zero-degree = 2 ({203, 501})
        - |E| = 6 unique edges (even though there are 8 cleaned transaction rows!)
        - h=1:
            unique baskets = 3 ({10, 11, 12})
            purchase incidences W_tot(1) = w(1,101) + w(1,102) + w(1,201) = 2 + 1 + 1 = 4 (NOT 3 trips, NOT 5 rows, NOT 15 qty!)
            sales total V_tot(1) = 9.00 + 0.00 + 6.50 = 15.50
            degree d_H(1) = 3
        - h=2:
            unique baskets = 3 ({20, 21, 22})
            purchase incidences W_tot(2) = 1 + 1 + 1 = 3
            sales total V_tot(2) = 3.50 + 12.00 + 1.50 = 17.00
            degree d_H(2) = 3
        - Total incidences = 7 (note: 8 cleaned rows because of 1 duplicate basket-product row!)
        - Total sales = 32.50
        - Product 101: d_P = 2, repeat_hh = 1 (only h=1 has w>=2), incidences = 3, sales = 12.50
        - Product 501 & 203: d_P = 0, repeat_hh = 0, incidences = 0, sales = 0.0
    """
    products_df = pd.DataFrame(
        [
            {"PRODUCT_ID": 101, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "FLUID MILK", "SUB_COMMODITY_DESC": "WHITE MILK"},
            {"PRODUCT_ID": 102, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "FLUID MILK", "SUB_COMMODITY_DESC": "WHITE MILK"},
            {"PRODUCT_ID": 201, "DEPARTMENT": "DRUG GM", "COMMODITY_DESC": "TOYS", "SUB_COMMODITY_DESC": "MISC"},
            {"PRODUCT_ID": 202, "DEPARTMENT": "DRUG GM", "COMMODITY_DESC": "HARDWARE", "SUB_COMMODITY_DESC": "MISC"},
            {"PRODUCT_ID": 203, "DEPARTMENT": "AUTOMOTIVE", "COMMODITY_DESC": "COUPON", "SUB_COMMODITY_DESC": "MISC"},
            {"PRODUCT_ID": 301, "DEPARTMENT": "MISC. TRANS.", "COMMODITY_DESC": "NO COMMODITY DESCRIPTION", "SUB_COMMODITY_DESC": "SPECIAL ITEM"},
            {"PRODUCT_ID": 501, "DEPARTMENT": "PRODUCE", "COMMODITY_DESC": "APPLES", "SUB_COMMODITY_DESC": "GALA"},
        ]
    )
    tx_df = pd.DataFrame(
        [
            {"household_key": 1, "BASKET_ID": 10, "PRODUCT_ID": 101, "QUANTITY": 5, "SALES_VALUE": 3.00},
            {"household_key": 1, "BASKET_ID": 10, "PRODUCT_ID": 101, "QUANTITY": 2, "SALES_VALUE": 2.00},
            {"household_key": 1, "BASKET_ID": 11, "PRODUCT_ID": 101, "QUANTITY": 3, "SALES_VALUE": 4.00},
            {"household_key": 1, "BASKET_ID": 10, "PRODUCT_ID": 102, "QUANTITY": 4, "SALES_VALUE": 0.00},
            {"household_key": 1, "BASKET_ID": 12, "PRODUCT_ID": 201, "QUANTITY": 1, "SALES_VALUE": 6.50},
            {"household_key": 2, "BASKET_ID": 20, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 3.50},
            {"household_key": 2, "BASKET_ID": 21, "PRODUCT_ID": 202, "QUANTITY": 10, "SALES_VALUE": 12.00},
            {"household_key": 2, "BASKET_ID": 22, "PRODUCT_ID": 301, "QUANTITY": 1, "SALES_VALUE": 1.50},
        ]
    )
    catalog = parse_product_catalog(products_df)
    return clean_transactions(tx_df, catalog)


class TestAssortmentGraphConstructionAndAggregation:
    def test_vertices_edges_and_duplicate_basket_vs_quantity_discrimination(self) -> None:
        """Discriminates distinct-basket weight from raw row count and raw QUANTITY."""
        dataset = _build_synthetic_dataset()
        graph = AssortmentGraph.from_cleaned_dataset(dataset)
        graph.verify_invariants()

        assert graph.household_count == 2
        assert graph.catalog_product_count == 7
        assert graph.active_product_count == 5
        assert graph.zero_degree_product_count == 2
        assert graph.edge_count == 6

        # (h=1, p=101) has 3 tx rows, total QUANTITY=10, but 2 distinct baskets ({10, 11}) and $9.00 sales
        edge_1_101 = graph.get_edge(1, 101)
        assert edge_1_101 is not None
        assert edge_1_101.basket_count == 2  # catches row-counting bug (3) and qty bug (10)
        assert math.isclose(edge_1_101.sales_value, 9.00)

        # (h=1, p=102) is a $0.00 promotional purchase in the same basket b=10 as p=101
        edge_1_102 = graph.get_edge(1, 102)
        assert edge_1_102 is not None
        assert edge_1_102.basket_count == 1
        assert edge_1_102.sales_value == 0.0

        # (h=2, p=202) has QUANTITY=10 in 1 basket -> weight must be 1, not 10
        edge_2_202 = graph.get_edge(2, 202)
        assert edge_2_202 is not None
        assert edge_2_202.basket_count == 1
        assert math.isclose(edge_2_202.sales_value, 12.00)

        # Valid pair with no edge returns None (not KeyError)
        assert graph.get_edge(1, 202) is None
        assert graph.get_edge(1, 501) is None

    def test_incidences_vs_unique_trips_and_aggregate_reconciliation(self) -> None:
        """Discriminates product-basket purchase incidences from unique trips and raw rows."""
        graph = AssortmentGraph.from_cleaned_dataset(_build_synthetic_dataset())

        # h=1 has 3 unique baskets ({10, 11, 12}), 5 raw rows, but 4 purchase incidences (2+1+1)
        assert graph.household_degree(1) == 3
        assert graph.household_purchase_incidences(1) == 4
        assert math.isclose(graph.household_sales_total(1), 15.50)

        assert graph.household_degree(2) == 3
        assert graph.household_purchase_incidences(2) == 3
        assert math.isclose(graph.household_sales_total(2), 17.00)

        # Total incidences across graph = 7 (strictly less than 8 cleaned rows due to 1 dup basket row)
        assert graph.total_purchase_incidences == 7
        assert math.isclose(graph.total_sales_value, 32.50)

        # Product aggregate stats for 101 (bought by h=1 twice and h=2 once)
        stats_101 = graph.get_product_stats(101)
        assert stats_101.purchasing_household_count == 2
        assert stats_101.repeat_household_count == 1
        assert stats_101.total_purchase_incidences == 3
        assert math.isclose(stats_101.total_sales_value, 12.50)

        # Graph density
        assert math.isclose(graph.density_active, 6 / (2 * 5))
        assert math.isclose(graph.density_catalog, 6 / (2 * 7))

    def test_bidirectional_symmetry_and_shared_edge_stats_instance(self) -> None:
        """Both adjacency indexes represent identical edges sharing the same immutable EdgeStats."""
        graph = AssortmentGraph.from_cleaned_dataset(_build_synthetic_dataset())

        for h in graph.household_ids:
            for p, f_edge in graph.get_household_products(h).items():
                rev_map = graph.get_product_households(p)
                assert h in rev_map
                assert rev_map[h] is f_edge

        for p in graph.active_product_ids:
            for h, r_edge in graph.get_product_households(p).items():
                fwd_map = graph.get_household_products(h)
                assert p in fwd_map
                assert fwd_map[p] is r_edge

    def test_zero_degree_catalog_products_remain_queryable(self) -> None:
        """Zero-degree products (203, 501) are retained and query cleanly with degree 0."""
        graph = AssortmentGraph.from_cleaned_dataset(_build_synthetic_dataset())
        for zero_pid in (203, 501):
            assert graph.has_product(zero_pid) is True
            assert zero_pid not in graph.active_product_ids
            assert graph.product_degree(zero_pid) == 0
            assert len(graph.get_product_households(zero_pid)) == 0
            stats = graph.get_product_stats(zero_pid)
            assert stats == ProductAggregateStats(
                product_id=zero_pid,
                purchasing_household_count=0,
                repeat_household_count=0,
                total_purchase_incidences=0,
                total_sales_value=0.0,
            )


class TestHierarchicalCategoryIndexes:
    def test_prevents_sub_commodity_and_cross_department_collisions(self) -> None:
        """Products sharing bare label 'MISC' across different parents must never share a bucket."""
        graph = AssortmentGraph.from_cleaned_dataset(_build_synthetic_dataset())

        assert graph.category_count("sub_commodity") == 5
        assert graph.category_count("commodity") == 5

        assert graph.get_category_products(("GROCERY", "FLUID MILK", "WHITE MILK"), "sub_commodity") == frozenset({101, 102})
        assert graph.get_category_products(("DRUG GM", "TOYS", "MISC"), "sub_commodity") == frozenset({201})
        assert graph.get_category_products(("DRUG GM", "HARDWARE", "MISC"), "sub_commodity") == frozenset({202})
        assert graph.get_category_products(("AUTOMOTIVE", "COUPON", "MISC"), "sub_commodity") == frozenset({203})
        # Zero-degree SKU 501 is still indexed in its valid category
        assert graph.get_category_products(("PRODUCE", "APPLES", "GALA"), "sub_commodity") == frozenset({501})

    def test_missing_category_keys_return_empty_and_never_match(self) -> None:
        """Product 301 has missing parent commodity -> category_key is None and returns empty set."""
        graph = AssortmentGraph.from_cleaned_dataset(_build_synthetic_dataset())
        assert graph.get_product_category_key(301, "sub_commodity") is None
        assert graph.get_product_category_key(301, "commodity") is None
        assert graph.get_category_products(None, "sub_commodity") == frozenset()
        assert graph.get_category_products(None, "commodity") == frozenset()
        # Non-existent valid tuple also returns empty frozenset
        assert graph.get_category_products(("GROCERY", "NONEXISTENT"), "commodity") == frozenset()


class TestGraphEdgeCasesErrorHandlingAndImmutability:
    def test_unknown_identifiers_and_invalid_granularity_raise(self) -> None:
        graph = AssortmentGraph.from_cleaned_dataset(_build_synthetic_dataset())

        assert graph.has_household(9999) is False
        assert graph.has_product(9999) is False
        assert graph.has_household(True) is False
        assert graph.has_product(True) is False

        with pytest.raises(KeyError):
            graph.get_household_products(9999)
        with pytest.raises(KeyError):
            graph.household_degree(9999)
        with pytest.raises(KeyError):
            graph.household_purchase_incidences(9999)
        with pytest.raises(KeyError):
            graph.household_sales_total(9999)
        with pytest.raises(KeyError):
            graph.get_product(9999)
        with pytest.raises(KeyError):
            graph.get_product_households(9999)
        with pytest.raises(KeyError):
            graph.product_degree(9999)
        with pytest.raises(KeyError):
            graph.get_product_stats(9999)
        with pytest.raises(KeyError):
            graph.get_edge(9999, 101)
        with pytest.raises(KeyError):
            graph.get_edge(1, 9999)

        with pytest.raises(ValueError, match="granularity"):
            graph.get_category_products(("GROCERY", "FLUID MILK"), "department")
        with pytest.raises(ValueError, match="granularity"):
            graph.category_keys("department")
        with pytest.raises(ValueError, match="granularity"):
            graph.get_product_category_key(101, "department")

    def test_empty_transactions_graph_retains_catalog_and_passes_invariants(self) -> None:
        products_df = pd.DataFrame(
            [
                {"PRODUCT_ID": 101, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
                {"PRODUCT_ID": 102, "DEPARTMENT": " ", "COMMODITY_DESC": " ", "SUB_COMMODITY_DESC": " "},
            ]
        )
        empty_tx = pd.DataFrame(
            columns=["household_key", "BASKET_ID", "PRODUCT_ID", "QUANTITY", "SALES_VALUE"]
        )
        dataset = clean_transactions(empty_tx, parse_product_catalog(products_df))
        graph = AssortmentGraph.from_cleaned_dataset(dataset)
        graph.verify_invariants()

        assert graph.household_count == 0
        assert graph.catalog_product_count == 2
        assert graph.active_product_count == 0
        assert graph.zero_degree_product_count == 2
        assert graph.edge_count == 0
        assert graph.total_purchase_incidences == 0
        assert graph.total_sales_value == 0.0
        assert graph.density_active == 0.0
        assert graph.density_catalog == 0.0
        assert graph.product_degree(101) == 0
        assert graph.category_count("sub_commodity") == 1

    def test_public_views_block_external_mutation(self) -> None:
        """Public query views must raise TypeError on attempted mutation."""
        graph = AssortmentGraph.from_cleaned_dataset(_build_synthetic_dataset())

        hh_view = graph.get_household_products(1)
        with pytest.raises(TypeError):
            hh_view[999] = hh_view[101]  # type: ignore[index]

        prod_view = graph.get_product_households(101)
        with pytest.raises(TypeError):
            prod_view[999] = prod_view[1]  # type: ignore[index]

        zero_view = graph.get_product_households(501)
        with pytest.raises(TypeError):
            zero_view[1] = prod_view[1]  # type: ignore[index]

        cat_view = graph.product_catalog
        with pytest.raises(TypeError):
            cat_view[999] = cat_view[101]  # type: ignore[index]

    def test_verify_invariants_catches_asymmetric_corrupted_graph(self) -> None:
        """Discriminating invariant test: verify_invariants() catches asymmetric adjacency tampering."""
        graph = AssortmentGraph.from_cleaned_dataset(_build_synthetic_dataset())
        # Simulate a broken builder that omitted one reverse edge
        del graph._product_to_households[101][2]
        with pytest.raises(AssertionError, match="Missing reverse adjacency entry"):
            graph.verify_invariants()
