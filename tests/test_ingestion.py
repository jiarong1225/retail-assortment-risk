"""Discriminating unit and contract tests for Stage 3 data ingestion and cleaning.

All fixtures in this module are small, explicitly labeled synthetic datasets with
independently determined expected outputs. Tests verify approved cleaning rules
(R1-R8), sentinel normalization, hierarchical category collision prevention,
duplicate basket handling, reconciliation invariants, error handling, and
source-file immutability.
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path

import pandas as pd
import pytest

from assortment_risk.ingestion import (
    DataIngestionReport,
    clean_transactions,
    load_and_clean_data,
    load_product_catalog,
    normalize_optional_label,
    parse_product_catalog,
)


def _synthetic_products_df() -> pd.DataFrame:
    """Small synthetic product catalog covering normal, sentinel, collision, and zero-degree SKUs."""
    return pd.DataFrame(
        [
            # Two valid SKUs in the same composite sub-commodity
            {
                "PRODUCT_ID": 101,
                "DEPARTMENT": "GROCERY",
                "COMMODITY_DESC": "FLUID MILK",
                "SUB_COMMODITY_DESC": "WHITE MILK",
                "BRAND": "National",
                "CURR_SIZE_OF_PRODUCT": "1 GAL",
            },
            {
                "PRODUCT_ID": 102,
                "DEPARTMENT": "GROCERY",
                "COMMODITY_DESC": "FLUID MILK",
                "SUB_COMMODITY_DESC": "WHITE MILK",
                "BRAND": "Private",
                "CURR_SIZE_OF_PRODUCT": " ",
            },
            # Collision test: identical SUB_COMMODITY_DESC ("MISC") under different COMMODITY_DESC
            {
                "PRODUCT_ID": 201,
                "DEPARTMENT": "DRUG GM",
                "COMMODITY_DESC": "TOYS",
                "SUB_COMMODITY_DESC": "MISC",
                "BRAND": "National",
                "CURR_SIZE_OF_PRODUCT": "1 CT",
            },
            {
                "PRODUCT_ID": 202,
                "DEPARTMENT": "DRUG GM",
                "COMMODITY_DESC": "HARDWARE",
                "SUB_COMMODITY_DESC": "MISC",
                "BRAND": "National",
                "CURR_SIZE_OF_PRODUCT": "1 CT",
            },
            # Cross-department commodity collision: same COMMODITY_DESC ("COUPON") across departments
            {
                "PRODUCT_ID": 203,
                "DEPARTMENT": "AUTOMOTIVE",
                "COMMODITY_DESC": "COUPON",
                "SUB_COMMODITY_DESC": "MISC",
                "BRAND": "National",
                "CURR_SIZE_OF_PRODUCT": "",
            },
            # Missing parent commodity with valid sub-commodity -> composite keys must be None
            {
                "PRODUCT_ID": 301,
                "DEPARTMENT": "MISC. TRANS.",
                "COMMODITY_DESC": "NO COMMODITY DESCRIPTION",
                "SUB_COMMODITY_DESC": "SPECIAL ITEM",
                "BRAND": "National",
                "CURR_SIZE_OF_PRODUCT": "",
            },
            # Whitespace-only blank category (mirrors dunnhumby's 15 blank products)
            {
                "PRODUCT_ID": 302,
                "DEPARTMENT": "   ",
                "COMMODITY_DESC": " ",
                "SUB_COMMODITY_DESC": " ",
                "BRAND": "National",
                "CURR_SIZE_OF_PRODUCT": " ",
            },
            # Sentinel UNKNOWN commodity + NO SUBCOMMODITY DESCRIPTION
            {
                "PRODUCT_ID": 303,
                "DEPARTMENT": "  GROCERY  ",
                "COMMODITY_DESC": "UNKNOWN",
                "SUB_COMMODITY_DESC": "NO SUBCOMMODITY DESCRIPTION",
                "BRAND": "Private",
                "CURR_SIZE_OF_PRODUCT": "12 OZ",
            },
            # Fuel / non-grocery product (must be retained by default per R7)
            {
                "PRODUCT_ID": 401,
                "DEPARTMENT": "KIOSK-GAS",
                "COMMODITY_DESC": "COUPON/MISC ITEMS",
                "SUB_COMMODITY_DESC": "GASOLINE-REG UNLEADED",
                "BRAND": "National",
                "CURR_SIZE_OF_PRODUCT": "",
            },
            # Unpurchased catalog product (zero-degree product; must be retained per R6)
            {
                "PRODUCT_ID": 501,
                "DEPARTMENT": "PRODUCE",
                "COMMODITY_DESC": "APPLES",
                "SUB_COMMODITY_DESC": "GALA",
                "BRAND": "National",
                "CURR_SIZE_OF_PRODUCT": "3 LB",
            },
        ]
    )


def _synthetic_transactions_df() -> pd.DataFrame:
    """Small synthetic transactions covering normal, promo $0, qty=0, neg sales, invalid, and fuel."""
    return pd.DataFrame(
        [
            # Valid regular purchases
            {"household_key": 1, "BASKET_ID": 1001, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 3.50},
            {"household_key": 1, "BASKET_ID": 1002, "PRODUCT_ID": 101, "QUANTITY": 2, "SALES_VALUE": 7.00},
            # Valid zero-dollar promotional purchase (R3: must be retained)
            {"household_key": 1, "BASKET_ID": 1002, "PRODUCT_ID": 102, "QUANTITY": 1, "SALES_VALUE": 0.00},
            # Valid fuel purchase with large milligallon quantity (R7: must be retained)
            {"household_key": 2, "BASKET_ID": 2001, "PRODUCT_ID": 401, "QUANTITY": 15250, "SALES_VALUE": 42.75},
            # Excluded under R2: zero quantity (including blank-category product 302)
            {"household_key": 1, "BASKET_ID": 1003, "PRODUCT_ID": 302, "QUANTITY": 0, "SALES_VALUE": 0.00},
            {"household_key": 2, "BASKET_ID": 2002, "PRODUCT_ID": 201, "QUANTITY": 0, "SALES_VALUE": 1.25},
            # Excluded under R2: negative quantity
            {"household_key": 2, "BASKET_ID": 2003, "PRODUCT_ID": 202, "QUANTITY": -1, "SALES_VALUE": 4.00},
            # Excluded under R2: positive quantity with negative sales value
            {"household_key": 2, "BASKET_ID": 2004, "PRODUCT_ID": 202, "QUANTITY": 1, "SALES_VALUE": -2.50},
            # Invalid ID row: non-positive household_key
            {"household_key": 0, "BASKET_ID": 3001, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 3.00},
            # Invalid numeric row: NaN SALES_VALUE
            {"household_key": 2, "BASKET_ID": 2005, "PRODUCT_ID": 201, "QUANTITY": 1, "SALES_VALUE": float("nan")},
        ]
    )


class TestProductCatalogParsing:
    def test_sentinel_whitespace_normalization_and_hierarchical_collisions(self) -> None:
        catalog = parse_product_catalog(_synthetic_products_df())
        assert len(catalog) == 10

        # Same composite sub-commodity key for 101 and 102
        assert catalog[101].category_key("sub_commodity") == ("GROCERY", "FLUID MILK", "WHITE MILK")
        assert catalog[102].category_key("sub_commodity") == ("GROCERY", "FLUID MILK", "WHITE MILK")
        assert catalog[102].size is None  # blank whitespace size normalized to None

        # Prevent false matches across parent commodities despite identical SUB_COMMODITY_DESC="MISC"
        assert catalog[201].category_key("sub_commodity") == ("DRUG GM", "TOYS", "MISC")
        assert catalog[202].category_key("sub_commodity") == ("DRUG GM", "HARDWARE", "MISC")
        assert catalog[203].category_key("sub_commodity") == ("AUTOMOTIVE", "COUPON", "MISC")
        assert len(
            {
                catalog[201].category_key("sub_commodity"),
                catalog[202].category_key("sub_commodity"),
                catalog[203].category_key("sub_commodity"),
            }
        ) == 3

        # Missing parent commodity -> sub_commodity composite key must be None
        assert catalog[301].commodity is None
        assert catalog[301].sub_commodity == "SPECIAL ITEM"
        assert catalog[301].category_key("commodity") is None
        assert catalog[301].category_key("sub_commodity") is None

        # Whitespace-only & sentinel rows normalized to None
        assert catalog[302].department is None
        assert catalog[302].commodity is None
        assert catalog[302].sub_commodity is None
        assert catalog[302].category_key("sub_commodity") is None

        # Stripped whitespace on valid department + sentinel commodity/sub-commodity -> None
        assert catalog[303].department == "GROCERY"
        assert catalog[303].commodity is None
        assert catalog[303].sub_commodity is None

    def test_rejects_duplicate_product_ids_in_catalog(self) -> None:
        df = pd.DataFrame(
            [
                {"PRODUCT_ID": 101, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
                {"PRODUCT_ID": 101, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "CHOC"},
            ]
        )
        with pytest.raises(ValueError, match="duplicate PRODUCT_ID"):
            parse_product_catalog(df)

    def test_rejects_invalid_catalog_product_id(self) -> None:
        df = pd.DataFrame(
            [
                {"PRODUCT_ID": -5, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
            ]
        )
        with pytest.raises(ValueError, match="invalid/non-positive PRODUCT_ID"):
            parse_product_catalog(df)

    def test_rejects_missing_required_catalog_columns(self) -> None:
        df = pd.DataFrame([{"PRODUCT_ID": 101, "DEPARTMENT": "GROCERY"}])
        with pytest.raises(ValueError, match="missing required column"):
            parse_product_catalog(df)

    def test_normalize_optional_label_handles_pd_na_and_sentinels(self) -> None:
        assert normalize_optional_label(pd.NA) is None
        assert normalize_optional_label(float("nan")) is None
        assert normalize_optional_label("  unknown  ") is None
        assert normalize_optional_label("NO COMMODITY DESCRIPTION") is None
        assert normalize_optional_label("  National  ", normalize_sentinels=False) == "National"


class TestTransactionCleaningAndReconciliation:
    def test_cleaning_rules_reconciliation_and_invalid_vs_excluded_separation(self) -> None:
        catalog = parse_product_catalog(_synthetic_products_df())
        result = clean_transactions(_synthetic_transactions_df(), catalog)
        r = result.report

        # Row-count reconciliation
        assert r.raw_transaction_rows == 10
        assert r.cleaned_transaction_rows == 4  # rows for (1,101)x2, (1,102 promo $0), (2,401 fuel)
        assert r.dropped_invalid_id_rows == 1
        assert r.dropped_invalid_numeric_rows == 1
        assert r.dropped_orphan_product_rows == 0
        assert r.total_invalid_rows == 2
        assert r.dropped_nonpositive_quantity_rows == 3  # two qty==0 + one qty==-1
        assert r.dropped_negative_sales_rows == 1
        assert r.total_rule_excluded_rows == 4
        assert r.total_excluded_rows == 6
        assert r.raw_transaction_rows == r.cleaned_transaction_rows + r.total_excluded_rows

        # Retained promo $0 and fuel
        assert r.retained_zero_dollar_rows == 1
        assert 401 in set(result.transactions["PRODUCT_ID"].tolist())
        assert 102 in set(result.transactions["PRODUCT_ID"].tolist())

        # Product counts & unpurchased catalog retention (active: 101, 102, 401 -> 3; zero-degree: 7)
        assert r.catalog_product_count == 10
        assert r.active_product_count == 3
        assert r.zero_degree_product_count == 7
        assert 501 in result.product_catalog
        assert 302 in result.product_catalog  # retained in catalog even though only qty==0 tx existed

        # Sales-value reconciliation (raw valid sum = 3.5+7+0+42.75+0+1.25+4.0-2.5+3.0 = 59.0)
        assert math.isclose(r.retained_sales_value, 53.25)
        assert math.isclose(r.excluded_sales_value, 5.75)
        assert math.isclose(r.raw_valid_sales_value, 59.00)

        # Category diagnostics across the 10-SKU synthetic catalog:
        # Valid composite sub_commodity keys: (GROCERY, FLUID MILK, WHITE MILK),
        # (DRUG GM, TOYS, MISC), (DRUG GM, HARDWARE, MISC), (AUTOMOTIVE, COUPON, MISC),
        # (KIOSK-GAS, COUPON/MISC ITEMS, GASOLINE-REG UNLEADED), (PRODUCE, APPLES, GALA) -> 6
        assert r.catalog_valid_sub_commodity_keys == 6
        assert r.catalog_valid_commodity_keys == 6
        assert r.catalog_missing_sub_commodity_key_count == 3  # 301, 302, 303
        assert r.catalog_missing_commodity_key_count == 3  # 301, 302, 303

    def test_orphan_product_id_raises_in_strict_mode_and_logs_in_non_strict_mode(self) -> None:
        catalog = parse_product_catalog(_synthetic_products_df())
        tx = pd.DataFrame(
            [
                {"household_key": 1, "BASKET_ID": 1001, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 2.0},
                {"household_key": 1, "BASKET_ID": 1001, "PRODUCT_ID": 999999, "QUANTITY": 1, "SALES_VALUE": 5.0},
            ]
        )
        with pytest.raises(ValueError, match="Referential integrity violation"):
            clean_transactions(tx, catalog, strict_referential_integrity=True)

        cleaned = clean_transactions(tx, catalog, strict_referential_integrity=False)
        assert cleaned.report.cleaned_transaction_rows == 1
        assert cleaned.report.dropped_orphan_product_rows == 1
        assert cleaned.report.orphan_product_id_count == 1
        assert math.isclose(cleaned.report.retained_sales_value, 2.0)
        assert math.isclose(cleaned.report.excluded_sales_value, 5.0)

    def test_rejects_basket_belonging_to_multiple_households(self) -> None:
        catalog = parse_product_catalog(_synthetic_products_df())
        tx = pd.DataFrame(
            [
                {"household_key": 1, "BASKET_ID": 5555, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 2.0},
                {"household_key": 2, "BASKET_ID": 5555, "PRODUCT_ID": 102, "QUANTITY": 1, "SALES_VALUE": 3.0},
            ]
        )
        with pytest.raises(ValueError, match="Basket identity violation"):
            clean_transactions(tx, catalog, strict_basket_identity=True)

    def test_duplicate_basket_product_rows_preserve_distinct_basket_and_sales_contract(self) -> None:
        """Duplicate (h, basket, product) rows are diagnosed and aggregate to 1 basket + summed sales."""
        catalog = parse_product_catalog(_synthetic_products_df())
        tx = pd.DataFrame(
            [
                {"household_key": 1, "BASKET_ID": 9001, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 2.50},
                {"household_key": 1, "BASKET_ID": 9001, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 2.50},
                {"household_key": 1, "BASKET_ID": 9002, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 3.00},
            ]
        )
        cleaned = clean_transactions(tx, catalog)
        assert cleaned.report.exact_duplicate_raw_rows == 1
        assert cleaned.report.duplicate_basket_product_rows == 1
        assert cleaned.report.cleaned_transaction_rows == 3
        # Distinct basket weight is 2 (not 3), while total sales sums to 8.00
        agg = cleaned.transactions.groupby(["household_key", "PRODUCT_ID"]).agg(
            baskets=("BASKET_ID", "nunique"),
            sales=("SALES_VALUE", "sum"),
        )
        assert int(agg.loc[(1, 101), "baskets"]) == 2
        assert math.isclose(float(agg.loc[(1, 101), "sales"]), 8.00)

    def test_empty_transactions_retains_full_catalog_as_zero_degree(self) -> None:
        catalog = parse_product_catalog(_synthetic_products_df())
        empty_tx = pd.DataFrame(
            columns=["household_key", "BASKET_ID", "PRODUCT_ID", "QUANTITY", "SALES_VALUE"]
        )
        cleaned = clean_transactions(empty_tx, catalog)
        r = cleaned.report
        assert r.raw_transaction_rows == 0
        assert r.cleaned_transaction_rows == 0
        assert r.unique_households == 0
        assert r.catalog_product_count == 10
        assert r.active_product_count == 0
        assert r.zero_degree_product_count == 10
        assert r.retained_sales_value == 0.0

    def test_rejects_boolean_and_infinite_values_as_invalid(self) -> None:
        catalog = parse_product_catalog(_synthetic_products_df())
        tx = pd.DataFrame(
            [
                {"household_key": True, "BASKET_ID": 1001, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 2.0},
                {"household_key": 1, "BASKET_ID": 1002, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": float("inf")},
                {"household_key": 1, "BASKET_ID": 1003, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 4.0},
            ]
        )
        cleaned = clean_transactions(tx, catalog)
        assert cleaned.report.dropped_invalid_id_rows == 1
        assert cleaned.report.dropped_invalid_numeric_rows == 1
        assert cleaned.report.cleaned_transaction_rows == 1
        assert math.isclose(cleaned.report.retained_sales_value, 4.0)

    def test_rejects_missing_required_transaction_columns(self) -> None:
        catalog = parse_product_catalog(_synthetic_products_df())
        tx = pd.DataFrame([{"household_key": 1, "PRODUCT_ID": 101}])
        with pytest.raises(ValueError, match="missing required column"):
            clean_transactions(tx, catalog)


class TestFileIOAndReportInvariants:
    def test_csv_roundtrip_preserves_original_files_unmodified(self, tmp_path: Path) -> None:
        prod_csv = tmp_path / "product.csv"
        trans_csv = tmp_path / "transaction_data.csv"
        _synthetic_products_df().to_csv(prod_csv, index=False)
        _synthetic_transactions_df().to_csv(trans_csv, index=False)

        prod_hash_before = hashlib.sha256(prod_csv.read_bytes()).hexdigest()
        trans_hash_before = hashlib.sha256(trans_csv.read_bytes()).hexdigest()

        cleaned = load_and_clean_data(prod_csv, trans_csv)
        assert cleaned.report.cleaned_transaction_rows == 4
        assert cleaned.report.catalog_product_count == 10

        assert hashlib.sha256(prod_csv.read_bytes()).hexdigest() == prod_hash_before
        assert hashlib.sha256(trans_csv.read_bytes()).hexdigest() == trans_hash_before

    def test_missing_csv_files_raise_file_not_found(self, tmp_path: Path) -> None:
        missing_prod = tmp_path / "missing_product.csv"
        missing_trans = tmp_path / "missing_tx.csv"
        with pytest.raises(FileNotFoundError):
            load_product_catalog(missing_prod)
        with pytest.raises(FileNotFoundError):
            load_and_clean_data(missing_prod, missing_trans)

    def test_report_catches_broken_row_and_sales_reconciliation(self) -> None:
        """Discriminating invariant check: broken report totals must fail construction."""
        base_kwargs = dict(
            raw_transaction_rows=10,
            cleaned_transaction_rows=8,
            dropped_invalid_id_rows=0,
            dropped_invalid_numeric_rows=0,
            dropped_orphan_product_rows=0,
            dropped_nonpositive_quantity_rows=1,  # sum = 9 != 10!
            dropped_negative_sales_rows=0,
            raw_valid_sales_value=100.0,
            retained_sales_value=90.0,
            excluded_sales_value=10.0,
            unique_households=2,
            unique_baskets=4,
            catalog_product_count=5,
            active_product_count=3,
            zero_degree_product_count=2,
            retained_zero_dollar_rows=0,
            catalog_missing_department_count=0,
            catalog_missing_commodity_count=0,
            catalog_missing_sub_commodity_count=0,
            catalog_valid_sub_commodity_keys=2,
            catalog_valid_commodity_keys=2,
            catalog_missing_sub_commodity_key_count=0,
            catalog_missing_commodity_key_count=0,
            exact_duplicate_raw_rows=0,
            duplicate_basket_product_rows=0,
            multi_household_baskets=0,
            orphan_product_id_count=0,
            strict_referential_integrity=True,
        )
        with pytest.raises(ValueError, match="Row counts do not reconcile"):
            DataIngestionReport(**base_kwargs)

        fixed_rows = dict(base_kwargs, dropped_nonpositive_quantity_rows=2, excluded_sales_value=5.0)
        with pytest.raises(ValueError, match="Sales values do not reconcile"):
            DataIngestionReport(**fixed_rows)
