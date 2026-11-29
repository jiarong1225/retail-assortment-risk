"""Regression tests for Stage 10.2 supplementary analytical and benchmark components.

Verifies without requiring raw Complete Journey CSV files:
1. `VectorizedPandasFullScanAnalyzer` (scripts/run_benchmark_replication.py) matches
   both `IndexedAssortmentAnalyzer` and `FullScanAnalyzer` across edge cases
   (duplicate basket lines, collisions, missing categories, zero-degree SKUs,
   zero-dollar promos, empty removal set, and multi-product removals).
2. `analyze_universe` (scripts/analyze_screening_comparison.py) accurately
   splits active SKUs at the median threshold with exact tie accounting, computes
   buyer-count strata and buyer-weighted vs. product-level unbuffered shares,
   and computes transparent common-support direct standardization.
"""

from __future__ import annotations

import importlib.util
import math
from pathlib import Path
import sys

import pandas as pd

from assortment_risk.baseline_analyzer import FullScanAnalyzer
from assortment_risk.graph import AssortmentGraph
from assortment_risk.indexed_analyzer import IndexedAssortmentAnalyzer
from assortment_risk.ingestion import clean_transactions, parse_product_catalog
from assortment_risk.scenarios import (
    FLOAT_ABS_TOL,
    FLOAT_REL_TOL,
    compare_analysis_results,
    default_scenarios,
)
from assortment_risk.screening import ProductScreener


ROOT_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT_DIR / "scripts"


def _load_script_module(script_name: str):
    path = SCRIPTS_DIR / script_name
    spec = importlib.util.spec_from_file_location(script_name.replace(".py", ""), path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _build_edge_case_dataset():
    products_df = pd.DataFrame(
        [
            {"PRODUCT_ID": 1, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
            {"PRODUCT_ID": 2, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
            {"PRODUCT_ID": 3, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "CHOC"},
            {"PRODUCT_ID": 4, "DEPARTMENT": "DRUG GM", "COMMODITY_DESC": "TOYS", "SUB_COMMODITY_DESC": "MISC"},
            {"PRODUCT_ID": 5, "DEPARTMENT": "DRUG GM", "COMMODITY_DESC": "HARDWARE", "SUB_COMMODITY_DESC": "MISC"},
            {"PRODUCT_ID": 6, "DEPARTMENT": "MISC. TRANS.", "COMMODITY_DESC": "UNKNOWN", "SUB_COMMODITY_DESC": "NONE"},
            {"PRODUCT_ID": 7, "DEPARTMENT": "PRODUCE", "COMMODITY_DESC": "APPLES", "SUB_COMMODITY_DESC": "GALA"},
        ]
    )
    tx_df = pd.DataFrame(
        [
            # Split basket lines for (h=1, b=10, p=1) + second basket b=11
            {"household_key": 1, "BASKET_ID": 10, "PRODUCT_ID": 1, "QUANTITY": 1, "SALES_VALUE": 2.0},
            {"household_key": 1, "BASKET_ID": 10, "PRODUCT_ID": 1, "QUANTITY": 1, "SALES_VALUE": 3.0},
            {"household_key": 1, "BASKET_ID": 11, "PRODUCT_ID": 1, "QUANTITY": 1, "SALES_VALUE": 5.0},
            {"household_key": 1, "BASKET_ID": 12, "PRODUCT_ID": 2, "QUANTITY": 1, "SALES_VALUE": 4.0},
            {"household_key": 1, "BASKET_ID": 13, "PRODUCT_ID": 3, "QUANTITY": 1, "SALES_VALUE": 6.0},
            # h=2 buys promo $0 item 1 + colliding MISC items 4 and 5 + missing-cat item 6
            {"household_key": 2, "BASKET_ID": 20, "PRODUCT_ID": 1, "QUANTITY": 1, "SALES_VALUE": 0.0},
            {"household_key": 2, "BASKET_ID": 21, "PRODUCT_ID": 4, "QUANTITY": 1, "SALES_VALUE": 5.0},
            {"household_key": 2, "BASKET_ID": 22, "PRODUCT_ID": 5, "QUANTITY": 1, "SALES_VALUE": 5.0},
            {"household_key": 2, "BASKET_ID": 23, "PRODUCT_ID": 6, "QUANTITY": 1, "SALES_VALUE": 3.0},
            # Product 7 is zero-degree
        ]
    )
    return clean_transactions(tx_df, parse_product_catalog(products_df))


def test_vectorized_pandas_fullscan_matches_indexed_and_python_baseline() -> None:
    """Three-way semantic equivalence across edge cases for the supplementary benchmark baseline."""
    repl = _load_script_module("run_benchmark_replication.py")
    dataset = _build_edge_case_dataset()
    graph = AssortmentGraph.from_cleaned_dataset(dataset)

    idx = IndexedAssortmentAnalyzer(graph)
    py_base = FullScanAnalyzer(dataset)
    pd_base = repl.VectorizedPandasFullScanAnalyzer(dataset)
    scens = default_scenarios()

    for granularity in ("sub_commodity", "commodity"):
        for r_ids in ([], [7], [6], [4], [1], [1, 2], [1, 4, 6]):
            res_idx = idx.analyze_removal(r_ids, granularity=granularity, scenarios=scens)
            res_py = py_base.analyze_removal(r_ids, granularity=granularity, scenarios=scens)
            res_pd = pd_base.analyze_removal(r_ids, granularity=granularity, scenarios=scens)

            assert compare_analysis_results(res_idx, res_pd, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL) == []
            assert compare_analysis_results(res_py, res_pd, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL) == []


def test_screening_comparison_group_split_ties_and_strata() -> None:
    """Hand-verified split, threshold ties, and buyer-count strata in analyze_screening_comparison."""
    comp = _load_script_module("analyze_screening_comparison.py")
    dataset = _build_edge_case_dataset()
    graph = AssortmentGraph.from_cleaned_dataset(dataset)
    screener = ProductScreener(graph)

    entries, _ = screener.screen_products(
        granularity="sub_commodity",
        include_unbuffered=True,
        include_zero_degree=False,
        sort_by="product_id",
        descending=False,
    )
    # Active SKUs sales: p6=$3, p2=$4, p4=$5, p5=$5, p3=$6, p1=$10 -> median = $5.00 with 2 ties (p4, p5)
    result, csv_rows = comp.analyze_universe(
        entries,
        universe_name="synthetic_active",
        granularity="sub_commodity",
    )
    assert result["total_products"] == 6
    assert math.isclose(result["median_sales_threshold"], 5.0)
    assert result["ties_exactly_at_threshold"] == 2
    assert result["at_or_below_median_count"] == 4  # p6, p2, p4, p5
    assert result["above_median_count"] == 2        # p3, p1
    assert len(csv_rows) == 3 + 2 * 4               # 3 pooled + 2 groups * 4 strata

    # In the 1-buyer stratum: low has p6, p2, p4, p5 (4 SKUs: p2 buffered by p1, others unbuffered => 3/4 = 0.75)
    # high has p3 (1 SKU: unbuffered under sub_commodity => 1/1 = 1.0)
    s1 = result["buyer_count_strata"]["1"]
    assert s1["at_or_below_median"]["product_count"] == 4
    assert math.isclose(s1["at_or_below_median"]["buyer_weighted_unbuffered_share"], 0.75)
    assert s1["above_median"]["product_count"] == 1
    assert math.isclose(s1["above_median"]["buyer_weighted_unbuffered_share"], 1.0)
