"""Reproducible Stage 3 real-dataset ingestion validation and hierarchical coverage check.

Runs the Stage 3 ingestion pipeline against unmodified files in data/raw/,
reconciles all counts and sales values against Stage 1 EDA reference values,
verifies hierarchical composite category cardinalities, and recomputes
historical candidate-alternative coverage using the approved composite keys.

Writes structured validation output to reports/ingestion_validation.json.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from assortment_risk.ingestion import load_and_clean_data


ROOT_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT_DIR / "data" / "raw"
REPORTS_DIR = ROOT_DIR / "reports"

STAGE1_REFERENCE_VALUES: dict[str, int] = {
    "raw_transaction_rows": 2_595_732,
    "cleaned_transaction_rows": 2_581_266,
    "unique_households": 2_500,
    "catalog_product_count": 92_353,
    "active_product_count": 92_015,
    "zero_degree_product_count": 338,
    "retained_zero_dollar_rows": 4_451,
    "dropped_nonpositive_quantity_rows": 14_466,
    "catalog_valid_sub_commodity_keys": 3_842,
    "catalog_valid_commodity_keys": 351,
}


def compute_hierarchical_alternative_coverage(
    cleaned_tx: pd.DataFrame,
    catalog: dict[int, Any],
) -> dict[str, Any]:
    """Compute observed within-category alternative coverage using hierarchical keys."""
    # Unique (household_key, PRODUCT_ID) edges from cleaned transactions
    edges = (
        cleaned_tx.groupby(["household_key", "PRODUCT_ID"], as_index=False)
        .agg(basket_count=("BASKET_ID", "nunique"), total_sales=("SALES_VALUE", "sum"))
    )
    total_edges = len(edges)

    results: dict[str, Any] = {
        "total_unique_edges": total_edges,
        "edges_where_tx_ne_basket": int(
            (
                cleaned_tx.groupby(["household_key", "PRODUCT_ID"])["BASKET_ID"].size()
                != cleaned_tx.groupby(["household_key", "PRODUCT_ID"])["BASKET_ID"].nunique()
            ).sum()
        ),
    }

    for granularity in ("sub_commodity", "commodity"):
        cat_map = {pid: rec.category_key(granularity) for pid, rec in catalog.items()}
        key_series = edges["PRODUCT_ID"].map(cat_map)
        valid_mask = key_series.notna()
        valid_edges = edges.loc[valid_mask].copy()
        valid_edges["cat_key"] = key_series.loc[valid_mask]

        # Household-category pair count of distinct products purchased
        hh_cat_nprod = valid_edges.groupby(["household_key", "cat_key"])["PRODUCT_ID"].nunique()
        # Edge-level: does the household have >=1 other historically purchased item in same key?
        edge_cat_counts = valid_edges.groupby(["household_key", "cat_key"])["PRODUCT_ID"].transform(
            "count"
        )
        edges_with_alt = int((edge_cat_counts > 1).sum())
        edges_without_alt_valid_cat = int((edge_cat_counts == 1).sum())
        edges_missing_cat = int((~valid_mask).sum())

        results[granularity] = {
            "edges_with_valid_category_key": len(valid_edges),
            "edges_with_missing_category_key": edges_missing_cat,
            "edges_with_ge1_alt_count": edges_with_alt,
            "edges_without_alt_valid_cat_count": edges_without_alt_valid_cat,
            "edges_with_ge1_alt_pct_of_valid_cat": round(
                edges_with_alt / len(valid_edges) * 100.0, 2
            ),
            "edges_with_ge1_alt_pct_of_all_edges": round(
                edges_with_alt / total_edges * 100.0, 2
            ),
            "edges_without_alt_pct_of_all_edges": round(
                (edges_without_alt_valid_cat + edges_missing_cat) / total_edges * 100.0, 2
            ),
            "hh_category_pairs_total": len(hh_cat_nprod),
            "hh_category_pairs_with_2plus_products_pct": round(
                float((hh_cat_nprod >= 2).mean() * 100.0), 2
            ),
            "hh_category_nprod_median": float(hh_cat_nprod.median()),
            "hh_category_nprod_mean": round(float(hh_cat_nprod.mean()), 3),
        }

    return results


def main() -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    product_path = RAW_DIR / "product.csv"
    trans_path = RAW_DIR / "transaction_data.csv"

    print("Running Stage 3 ingestion pipeline on raw datasets...")
    dataset = load_and_clean_data(product_path, trans_path)
    report_dict = dataset.report.to_dict()

    reference_comparison: dict[str, dict[str, Any]] = {}
    all_matched = True
    for key, expected in STAGE1_REFERENCE_VALUES.items():
        actual = report_dict[key]
        diff = actual - expected
        matched = diff == 0
        if not matched:
            all_matched = False
        reference_comparison[key] = {
            "expected_reference": expected,
            "actual_stage3": actual,
            "difference": diff,
            "exact_match": matched,
        }

    print("Computing hierarchical composite-key candidate-alternative coverage...")
    hierarchical_coverage = compute_hierarchical_alternative_coverage(
        dataset.transactions, dataset.product_catalog
    )

    output = {
        "product_csv_size_bytes": product_path.stat().st_size,
        "transaction_csv_size_bytes": trans_path.stat().st_size,
        "pandas_version": pd.__version__,
        "ingestion_report": report_dict,
        "reference_value_comparison": reference_comparison,
        "all_reference_values_matched": all_matched,
        "hierarchical_alternative_coverage": hierarchical_coverage,
    }

    out_path = REPORTS_DIR / "ingestion_validation.json"
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    print(f"Saved validation report to {out_path}")
    print("All Stage 1/2 reference values matched:", all_matched)
    print(
        "Hierarchical sub_commodity alt coverage (% of valid-cat edges / % of all edges):",
        hierarchical_coverage["sub_commodity"]["edges_with_ge1_alt_pct_of_valid_cat"],
        "/",
        hierarchical_coverage["sub_commodity"]["edges_with_ge1_alt_pct_of_all_edges"],
    )
    print(
        "Hierarchical commodity alt coverage (% of valid-cat edges / % of all edges):",
        hierarchical_coverage["commodity"]["edges_with_ge1_alt_pct_of_valid_cat"],
        "/",
        hierarchical_coverage["commodity"]["edges_with_ge1_alt_pct_of_all_edges"],
    )


if __name__ == "__main__":
    main()
