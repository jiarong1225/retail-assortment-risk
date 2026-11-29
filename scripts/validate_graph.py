"""Reproducible Stage 4 real-dataset AssortmentGraph validation and diagnostics script.

Constructs AssortmentGraph from the actual cleaned Complete Journey dataset,
verifies all graph invariants, reconciles vertices, edges, incidences, sales,
and hierarchical category indexes against reference values, clarifies
household-category pair counts (all pairs vs. >=2-product pairs), and measures
preliminary graph-construction runtime and Python heap memory diagnostics.

Writes structured output to reports/graph_validation.json.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import platform
import sys
import time
import tracemalloc
from typing import Any

import numpy as np
import pandas as pd

from assortment_risk.graph import AssortmentGraph
from assortment_risk.ingestion import load_and_clean_data


ROOT_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT_DIR / "data" / "raw"
REPORTS_DIR = ROOT_DIR / "reports"

STAGE4_REFERENCE_VALUES: dict[str, int | float] = {
    "household_count": 2_500,
    "catalog_product_count": 92_353,
    "active_product_count": 92_015,
    "zero_degree_product_count": 338,
    "cleaned_transaction_rows": 2_581_266,
    "edge_count": 1_395_171,
    "unique_cleaned_baskets": 275_889,
    "total_purchase_incidences": 2_581_266,
    "total_sales_value": 8_057_443.80,
    "sub_commodity_category_count": 3_842,
    "commodity_category_count": 351,
}


def summarize_array(values: list[int]) -> dict[str, float | int]:
    """Compute descriptive statistics and quantiles for a non-empty integer list."""
    arr = np.asarray(values, dtype=np.float64)
    q = np.quantile(arr, [0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99, 1.0])
    return {
        "count": len(values),
        "mean": round(float(arr.mean()), 4),
        "std": round(float(arr.std(ddof=1)), 4) if len(values) > 1 else 0.0,
        "min": int(q[0]),
        "p10": round(float(q[1]), 2),
        "p25": round(float(q[2]), 2),
        "median": round(float(q[3]), 2),
        "p75": round(float(q[4]), 2),
        "p90": round(float(q[5]), 2),
        "p95": round(float(q[6]), 2),
        "p99": round(float(q[7]), 2),
        "max": int(q[8]),
    }


def compute_category_diagnostics_from_graph(graph: AssortmentGraph) -> dict[str, Any]:
    """Verify category-valid edges and clarify all vs. >=2-product household-category pairs."""
    diagnostics: dict[str, Any] = {}
    for granularity in ("sub_commodity", "commodity"):
        valid_cat_edges = 0
        missing_cat_edges = 0
        hh_cat_all_pairs = 0
        hh_cat_ge2_pairs = 0
        hh_cat_singleton_pairs = 0
        edges_with_alt = 0
        edges_without_alt_valid_cat = 0

        # Precompute product -> composite key once in O(|P|)
        prod_key = {
            pid: graph.get_product_category_key(pid, granularity)
            for pid in graph.catalog_product_ids
        }

        for h in graph.household_ids:
            cat_counts: dict[tuple[str, ...], int] = {}
            for p in graph.get_household_products(h):
                key = prod_key[p]
                if key is None:
                    missing_cat_edges += 1
                else:
                    valid_cat_edges += 1
                    cat_counts[key] = cat_counts.get(key, 0) + 1

            for cnt in cat_counts.values():
                hh_cat_all_pairs += 1
                if cnt >= 2:
                    hh_cat_ge2_pairs += 1
                    edges_with_alt += cnt
                else:
                    hh_cat_singleton_pairs += 1
                    edges_without_alt_valid_cat += 1

        diagnostics[granularity] = {
            "valid_composite_category_keys_in_catalog": graph.category_count(granularity),
            "edges_with_valid_category_key": valid_cat_edges,
            "edges_with_missing_category_key": missing_cat_edges,
            "edges_with_ge1_historical_alt": edges_with_alt,
            "edges_without_alt_valid_category": edges_without_alt_valid_cat,
            "edges_with_ge1_alt_pct_of_valid_cat": round(
                edges_with_alt / valid_cat_edges * 100.0, 2
            ),
            "edges_with_ge1_alt_pct_of_all_edges": round(
                edges_with_alt / graph.edge_count * 100.0, 2
            ),
            "hh_category_pairs_all_ge1_product": hh_cat_all_pairs,
            "hh_category_pairs_with_2plus_products": hh_cat_ge2_pairs,
            "hh_category_pairs_with_exactly_1_product": hh_cat_singleton_pairs,
            "hh_category_pairs_2plus_pct_of_all_pairs": round(
                hh_cat_ge2_pairs / hh_cat_all_pairs * 100.0, 2
            ),
        }

    return diagnostics


def main() -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    product_path = RAW_DIR / "product.csv"
    trans_path = RAW_DIR / "transaction_data.csv"

    print("Step 1/4: Loading and cleaning raw datasets...")
    t_ingest_start = time.perf_counter()
    dataset = load_and_clean_data(product_path, trans_path)
    ingest_seconds = time.perf_counter() - t_ingest_start

    print("Step 2/4: Constructing AssortmentGraph (untraced timing + separate tracemalloc pass)...")
    t_build_start = time.perf_counter()
    graph = AssortmentGraph.from_cleaned_dataset(dataset)
    build_seconds = time.perf_counter() - t_build_start

    # Separate traced pass so tracemalloc allocation hooks do not distort wall-clock build time
    tracemalloc.start()
    _traced_graph = AssortmentGraph.from_cleaned_dataset(dataset)
    current_bytes, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    del _traced_graph

    print("Step 3/4: Auditing all AssortmentGraph invariants...")
    t_verify_start = time.perf_counter()
    graph.verify_invariants()
    verify_seconds = time.perf_counter() - t_verify_start

    print("Step 4/4: Computing degree, edge-weight, and category diagnostics...")
    hh_degrees = [graph.household_degree(h) for h in graph.household_ids]
    prod_degrees_active = [graph.product_degree(p) for p in graph.active_product_ids]
    edge_weights = [
        edge.basket_count
        for h in graph.household_ids
        for edge in graph.get_household_products(h).values()
    ]

    # Verify aggregate reconciliation directly against DataIngestionReport
    sum_hh_incidences = sum(graph.household_purchase_incidences(h) for h in graph.household_ids)
    sum_hh_sales = sum(graph.household_sales_total(h) for h in graph.household_ids)
    sum_prod_incidences = sum(
        graph.get_product_stats(p).total_purchase_incidences for p in graph.catalog_product_ids
    )
    sum_prod_sales = sum(
        graph.get_product_stats(p).total_sales_value for p in graph.catalog_product_ids
    )

    reconciliation = {
        "graph_total_incidences_equals_sum_hh_incidences": (
            graph.total_purchase_incidences == sum_hh_incidences
        ),
        "graph_total_incidences_equals_sum_prod_incidences": (
            graph.total_purchase_incidences == sum_prod_incidences
        ),
        "graph_total_incidences_equals_cleaned_rows_on_this_dataset": (
            graph.total_purchase_incidences == dataset.report.cleaned_transaction_rows
        ),
        "graph_total_sales_matches_ingestion_retained_sales": math.isclose(
            graph.total_sales_value, dataset.report.retained_sales_value, abs_tol=1e-2
        ),
        "graph_total_sales_matches_sum_hh_sales": math.isclose(
            graph.total_sales_value, sum_hh_sales, abs_tol=1e-2
        ),
        "graph_total_sales_matches_sum_prod_sales": math.isclose(
            graph.total_sales_value, sum_prod_sales, abs_tol=1e-2
        ),
        "retained_sales_difference": round(
            graph.total_sales_value - dataset.report.retained_sales_value, 6
        ),
    }

    actual_values: dict[str, int | float] = {
        "household_count": graph.household_count,
        "catalog_product_count": graph.catalog_product_count,
        "active_product_count": graph.active_product_count,
        "zero_degree_product_count": graph.zero_degree_product_count,
        "cleaned_transaction_rows": dataset.report.cleaned_transaction_rows,
        "edge_count": graph.edge_count,
        "unique_cleaned_baskets": dataset.report.unique_baskets,
        "total_purchase_incidences": graph.total_purchase_incidences,
        "total_sales_value": round(graph.total_sales_value, 2),
        "sub_commodity_category_count": graph.category_count("sub_commodity"),
        "commodity_category_count": graph.category_count("commodity"),
    }

    reference_comparison: dict[str, dict[str, Any]] = {}
    all_matched = True
    for key, expected in STAGE4_REFERENCE_VALUES.items():
        actual = actual_values[key]
        if isinstance(expected, float):
            diff = round(float(actual) - expected, 4)
            matched = math.isclose(float(actual), expected, abs_tol=1e-2)
        else:
            diff = int(actual) - expected
            matched = diff == 0
        if not matched:
            all_matched = False
        reference_comparison[key] = {
            "expected_reference": expected,
            "actual_stage4": actual,
            "difference": diff,
            "exact_match": matched,
        }

    category_diagnostics = compute_category_diagnostics_from_graph(graph)

    output = {
        "environment": {
            "python_version": sys.version.split()[0],
            "pandas_version": pd.__version__,
            "numpy_version": np.__version__,
            "platform": platform.platform(),
        },
        "graph_summary": {
            "household_count": graph.household_count,
            "catalog_product_count": graph.catalog_product_count,
            "active_product_count": graph.active_product_count,
            "zero_degree_product_count": graph.zero_degree_product_count,
            "edge_count": graph.edge_count,
            "total_purchase_incidences": graph.total_purchase_incidences,
            "total_sales_value": round(graph.total_sales_value, 2),
            "density_active": round(graph.density_active, 6),
            "density_catalog": round(graph.density_catalog, 6),
            "sparsity_active_pct": round((1.0 - graph.density_active) * 100.0, 4),
        },
        "distributions": {
            "household_degree": summarize_array(hh_degrees),
            "product_degree_active": summarize_array(prod_degrees_active),
            "edge_weight_baskets": summarize_array(edge_weights),
        },
        "invariants_verified": True,
        "reconciliation": reconciliation,
        "reference_value_comparison": reference_comparison,
        "all_reference_values_matched": all_matched,
        "category_diagnostics": category_diagnostics,
        "preliminary_build_diagnostics": {
            "note": (
                "Preliminary single-run build diagnostics (untraced wall-clock build time; "
                "separate tracemalloc heap pass). Formal comparative benchmarks deferred to Stage 7."
            ),
            "ingestion_seconds": round(ingest_seconds, 3),
            "graph_build_seconds_untraced": round(build_seconds, 3),
            "invariant_audit_seconds": round(verify_seconds, 3),
            "graph_persistent_python_heap_mb": round(current_bytes / (1024 * 1024), 2),
            "graph_build_peak_python_heap_mb": round(peak_bytes / (1024 * 1024), 2),
        },
    }

    out_path = REPORTS_DIR / "graph_validation.json"
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    print(f"Saved Stage 4 graph validation to {out_path}")
    print(f"All reference values matched: {all_matched}")
    print(
        f"Build time: {build_seconds:.3f}s | Persistent heap: "
        f"{current_bytes / (1024 * 1024):.2f} MB | Peak heap: "
        f"{peak_bytes / (1024 * 1024):.2f} MB"
    )


if __name__ == "__main__":
    main()
