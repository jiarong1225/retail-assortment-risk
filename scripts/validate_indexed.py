"""Reproducible Stage 6 real-dataset validation: Indexed vs. Baseline & Product Screening.

Runs BOTH IndexedAssortmentAnalyzer and independent FullScanAnalyzer on:
    - All 5 Stage 5 representative Complete Journey queries
    - 3 additional difficult real-dataset queries (missing category, colliding
      sub-commodity labels across commodities, and a low-sales multi-product batch)

Verifies full semantic output agreement via compare_analysis_results (directly
checking the SPEC.md Falsification Line on real data), verifies scenario
monotonicity, executes ProductScreener across all 92,353 catalog SKUs, and
records reproducible empirical findings and preliminary query timing diagnostics
to reports/indexed_validation.json.

Note: Timing measurements here are preliminary validation diagnostics only;
formal multi-repetition comparative benchmarking is deferred to Stage 7.
"""

from __future__ import annotations

import json
from pathlib import Path
import platform
import sys
import time
from typing import Any

import pandas as pd

from assortment_risk.baseline_analyzer import FullScanAnalyzer
from assortment_risk.graph import AssortmentGraph
from assortment_risk.indexed_analyzer import IndexedAssortmentAnalyzer
from assortment_risk.ingestion import load_and_clean_data
from assortment_risk.models import SubstitutionScenario
from assortment_risk.scenarios import (
    FLOAT_ABS_TOL,
    FLOAT_REL_TOL,
    compare_analysis_results,
    default_scenarios,
    verify_scenario_monotonicity,
)
from assortment_risk.screening import ProductScreener


ROOT_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT_DIR / "data" / "raw"
REPORTS_DIR = ROOT_DIR / "reports"


def select_additional_stage6_queries(
    graph: AssortmentGraph,
    screener: ProductScreener,
) -> dict[str, dict[str, Any]]:
    """Deterministically select 3 difficult real-dataset queries for Stage 6 validation."""
    # 1. Missing-category active SKU: smallest PRODUCT_ID with sub_commodity key == None and d_P >= 10
    missing_cat_pids = sorted(
        pid
        for pid in graph.active_product_ids
        if graph.get_product_category_key(pid, "sub_commodity") is None
        and graph.product_degree(pid) >= 10
    )
    missing_cat_pid = missing_cat_pids[0]

    # 2. Colliding bare SUB_COMMODITY_DESC across distinct (department, commodity) parents:
    #    Find the first lexicographic bare sub_commodity string appearing under >=2 distinct
    #    (department, commodity) parents where each parent has an active SKU with d_P >= 10.
    by_bare_sub: dict[str, dict[tuple[str, str], list[int]]] = {}
    for pid in graph.active_product_ids:
        rec = graph.get_product(pid)
        if (
            rec.sub_commodity is not None
            and rec.department is not None
            and rec.commodity is not None
            and graph.product_degree(pid) >= 10
        ):
            by_bare_sub.setdefault(rec.sub_commodity, {}).setdefault(
                (rec.department, rec.commodity), []
            ).append(pid)

    colliding_label = ""
    colliding_pair: list[int] = []
    for bare_sub in sorted(by_bare_sub.keys()):
        parent_map = by_bare_sub[bare_sub]
        if len(parent_map) >= 2:
            sorted_parents = sorted(parent_map.keys())
            colliding_label = bare_sub
            colliding_pair = [
                min(parent_map[sorted_parents[0]]),
                min(parent_map[sorted_parents[1]]),
            ]
            break

    # 3. Low-sales multi-product batch: bottom-50%-sales active SKUs in GROCERY with >=2 repeat buyers
    #    and >=2 unbuffered households (top 5 by unbuffered_household_count).
    low_unbuf_entries, _ = screener.screen_products(
        granularity="sub_commodity",
        include_unbuffered=True,
        department="GROCERY",
        low_sales_quantile=0.50,
        min_repeat_households=2,
        sort_by="unbuffered_household_count",
        descending=True,
        limit=5,
    )
    low_batch_pids = [e.product_id for e in low_unbuf_entries]

    return {
        "missing_category_single": {
            "product_ids": [missing_cat_pid],
            "granularity": "sub_commodity",
            "selection_criterion": (
                "Smallest active PRODUCT_ID with category_key('sub_commodity') is None "
                "and purchasing_household_count >= 10."
            ),
        },
        "colliding_sub_commodity_label_multi": {
            "product_ids": colliding_pair,
            "granularity": "sub_commodity",
            "selection_criterion": (
                f"Smallest active PRODUCT_IDs (d_P >= 10) from the first two lexicographic "
                f"(department, commodity) parents sharing bare SUB_COMMODITY_DESC == {colliding_label!r}."
            ),
        },
        "low_sales_grocery_unbuffered_batch": {
            "product_ids": low_batch_pids,
            "granularity": "sub_commodity",
            "selection_criterion": (
                "Top 5 bottom-50%-sales active GROCERY SKUs with >=2 repeat households, "
                "ranked by single-product unbuffered_household_count (ties by ascending PRODUCT_ID)."
            ),
        },
    }


def main() -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    product_path = RAW_DIR / "product.csv"
    trans_path = RAW_DIR / "transaction_data.csv"

    print("Step 1/4: Loading cleaned dataset and constructing AssortmentGraph + analyzers...")
    dataset = load_and_clean_data(product_path, trans_path)
    graph = AssortmentGraph.from_cleaned_dataset(dataset)
    indexed = IndexedAssortmentAnalyzer(graph)
    baseline = FullScanAnalyzer(dataset)
    screener = ProductScreener(graph)

    # Full 7-scenario sensitivity grid (includes gamma=0 and gamma=1 endpoints plus defaults)
    scenarios = (
        SubstitutionScenario.conservative(),
        SubstitutionScenario.partial_substitution(0.00),
        SubstitutionScenario.partial_substitution(0.25),
        SubstitutionScenario.partial_substitution(0.50),
        SubstitutionScenario.partial_substitution(0.75),
        SubstitutionScenario.partial_substitution(1.00),
        SubstitutionScenario.binary_optimistic(),
    )

    # All 5 Stage 5 representative queries + 3 difficult Stage 6 queries
    query_specs: dict[str, dict[str, Any]] = {
        "stage5_low_frequency_single": {
            "product_ids": [27479],
            "granularity": "sub_commodity",
            "selection_criterion": "Stage 5 query 1: low-frequency repeat-buyer white bread SKU.",
        },
        "stage5_high_frequency_single": {
            "product_ids": [1082185],
            "granularity": "sub_commodity",
            "selection_criterion": "Stage 5 query 2: highest-reach active SKU (BANANAS).",
        },
        "stage5_zero_degree_single": {
            "product_ids": [30937],
            "granularity": "sub_commodity",
            "selection_criterion": "Stage 5 query 3: zero-degree catalog SKU.",
        },
        "stage5_multi_overlap_sub_commodity": {
            "product_ids": [833598, 845975],
            "granularity": "sub_commodity",
            "selection_criterion": "Stage 5 query 4: overlapping deli cheese SKUs (sub_commodity).",
        },
        "stage5_multi_overlap_commodity": {
            "product_ids": [833598, 845975],
            "granularity": "commodity",
            "selection_criterion": "Stage 5 query 5: overlapping deli cheese SKUs (commodity).",
        },
    }
    query_specs.update(select_additional_stage6_queries(graph, screener))

    print("Step 2/4: Running differential Indexed vs. Baseline comparison on 8 real queries...")
    query_comparisons: dict[str, Any] = {}
    all_equivalent = True

    for label, spec in query_specs.items():
        pids = spec["product_ids"]
        gran = spec["granularity"]
        print(f"  Comparing '{label}': R={pids}, granularity={gran}...")

        t0 = time.perf_counter()
        idx_res = indexed.analyze_removal(pids, granularity=gran, scenarios=scenarios)
        idx_sec = time.perf_counter() - t0

        t1 = time.perf_counter()
        base_res = baseline.analyze_removal(pids, granularity=gran, scenarios=scenarios)
        base_sec = time.perf_counter() - t1

        diffs = compare_analysis_results(
            idx_res, base_res, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL
        )
        verify_scenario_monotonicity(idx_res)
        if diffs:
            all_equivalent = False

        sku_meta = [
            {
                "product_id": pid,
                "department": graph.get_product(pid).department,
                "commodity": graph.get_product(pid).commodity,
                "sub_commodity": graph.get_product(pid).sub_commodity,
                "sales_value": round(graph.get_product_stats(pid).total_sales_value, 2),
                "purchasing_households": graph.get_product_stats(pid).purchasing_household_count,
                "repeat_households": graph.get_product_stats(pid).repeat_household_count,
            }
            for pid in pids
        ]

        query_comparisons[label] = {
            "product_ids": pids,
            "products_metadata": sku_meta,
            "selection_criterion": spec["selection_criterion"],
            "granularity": gran,
            "exact_and_tolerance_equivalent": len(diffs) == 0,
            "discrepancy_count": len(diffs),
            "discrepancies_sample": diffs[:5],
            "monotonicity_verified": True,
            "preliminary_indexed_seconds": round(idx_sec, 6),
            "preliminary_baseline_seconds": round(base_sec, 3),
            "exposed_household_count": idx_res.exposed_household_count,
            "exposed_household_rate": round(idx_res.exposed_household_rate, 6),
            "unbuffered_household_count": idx_res.unbuffered_household_count,
            "total_removed_incidences": idx_res.total_removed_incidences,
            "total_removed_sales": round(idx_res.total_removed_sales, 2),
            "aggregate_households_at_risk": {
                k: round(v, 4) for k, v in idx_res.aggregate_households_at_risk.items()
            },
            "aggregate_incidences_at_risk": {
                k: round(v, 4) for k, v in idx_res.aggregate_incidences_at_risk.items()
            },
            "aggregate_sales_at_risk": {
                k: round(v, 2) for k, v in idx_res.aggregate_sales_at_risk.items()
            },
            "uncertainty_spread": {
                "households": round(idx_res.scenario_uncertainty_spread("households"), 4),
                "incidences": round(idx_res.scenario_uncertainty_spread("incidences"), 4),
                "sales": round(idx_res.scenario_uncertainty_spread("sales"), 2),
            },
        }

    print("Step 3/4: Executing full-catalog ProductScreener diagnostics...")
    t_screen = time.perf_counter()
    all_active_entries, all_active_meta = screener.screen_products(
        granularity="sub_commodity",
        include_unbuffered=True,
        include_zero_degree=False,
        sort_by="total_sales_value",
        descending=True,
    )
    screening_seconds = time.perf_counter() - t_screen

    low_by_hh, low_meta = screener.screen_products(
        granularity="sub_commodity",
        include_unbuffered=True,
        low_sales_quantile=0.50,
        sort_by="purchasing_household_count",
        descending=True,
        limit=10,
    )
    low_by_repeat, _ = screener.screen_products(
        granularity="sub_commodity",
        include_unbuffered=True,
        low_sales_quantile=0.50,
        sort_by="repeat_household_count",
        descending=True,
        limit=10,
    )
    low_by_unbuffered, _ = screener.screen_products(
        granularity="sub_commodity",
        include_unbuffered=True,
        low_sales_quantile=0.50,
        sort_by="unbuffered_household_count",
        descending=True,
        limit=10,
    )
    low_by_rank_gap, _ = screener.screen_products(
        granularity="sub_commodity",
        include_unbuffered=True,
        low_sales_quantile=0.50,
        sort_by="rank_gap_exposure_minus_sales",
        descending=True,
        limit=10,
    )

    # Summary statistics over bottom 50% active products
    median_sales = low_meta["quantile_sales_threshold"]
    low_all = [e for e in all_active_entries if e.total_sales_value <= median_sales]
    low_with_repeat = sum(1 for e in low_all if e.repeat_household_count >= 1)
    low_with_unbuffered = sum(
        1 for e in low_all if e.unbuffered_household_count is not None and e.unbuffered_household_count >= 1
    )
    low_100pct_unbuffered = sum(
        1
        for e in low_all
        if e.unbuffered_household_count is not None
        and e.unbuffered_household_count == e.purchasing_household_count
    )

    def _entry_dict(e: Any) -> dict[str, Any]:
        return {
            "product_id": e.product_id,
            "department": e.department,
            "commodity": e.commodity,
            "sub_commodity": e.sub_commodity,
            "activity_status": e.activity_status,
            "purchasing_household_count": e.purchasing_household_count,
            "repeat_household_count": e.repeat_household_count,
            "repeat_household_share": round(e.repeat_household_share, 4),
            "total_purchase_incidences": e.total_purchase_incidences,
            "total_sales_value": round(e.total_sales_value, 2),
            "unbuffered_household_count": e.unbuffered_household_count,
            "unbuffered_household_share": (
                round(e.unbuffered_household_share, 4)
                if e.unbuffered_household_share is not None
                else None
            ),
            "sales_rank": e.sales_rank,
            "exposure_rank": e.exposure_rank,
            "rank_gap_exposure_minus_sales": e.rank_gap_exposure_minus_sales,
        }

    print("Step 4/4: Saving reports/indexed_validation.json...")
    output = {
        "environment": {
            "python_version": sys.version.split()[0],
            "pandas_version": pd.__version__,
            "platform": platform.platform(),
        },
        "note": (
            "Stage 6 real-dataset differential equivalence validation and screening findings. "
            "Query timings are preliminary validation diagnostics, not formal Stage 7 benchmarks."
        ),
        "all_queries_equivalent": all_equivalent,
        "differential_queries": query_comparisons,
        "screening_summary": {
            "preliminary_full_catalog_screening_seconds": round(screening_seconds, 3),
            "active_universe_metadata": all_active_meta,
            "bottom_50pct_sales_metadata": low_meta,
            "bottom_50pct_total_products": len(low_all),
            "bottom_50pct_with_ge1_repeat_hh": low_with_repeat,
            "bottom_50pct_with_ge1_repeat_hh_pct": round(low_with_repeat / len(low_all) * 100.0, 2),
            "bottom_50pct_with_ge1_unbuffered_hh_subcomm": low_with_unbuffered,
            "bottom_50pct_with_ge1_unbuffered_hh_subcomm_pct": round(
                low_with_unbuffered / len(low_all) * 100.0, 2
            ),
            "bottom_50pct_fully_unbuffered_subcomm": low_100pct_unbuffered,
            "top_10_low_sales_by_households": [_entry_dict(e) for e in low_by_hh],
            "top_10_low_sales_by_repeat_households": [_entry_dict(e) for e in low_by_repeat],
            "top_10_low_sales_by_unbuffered_households": [_entry_dict(e) for e in low_by_unbuffered],
            "top_10_low_sales_by_exposure_minus_sales_rank_gap": [
                _entry_dict(e) for e in low_by_rank_gap
            ],
        },
    }

    out_path = REPORTS_DIR / "indexed_validation.json"
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    print(f"Saved Stage 6 validation to {out_path}")
    print(f"All 8 real-dataset queries equivalent (Indexed == Baseline): {all_equivalent}")
    print(f"Full-catalog screening with exact unbuffered counts: {screening_seconds:.3f}s")


if __name__ == "__main__":
    main()
