"""Reproducible Stage 5 real-dataset validation for independent FullScanAnalyzer.

Runs representative removal queries on the actual cleaned Complete Journey
dataset, independently cross-checks core exposure counts and totals against
direct pandas DataFrame filtering, verifies within-model scenario monotonicity,
and logs preliminary execution timing (formal benchmarks deferred to Stage 7).

Writes structured output to reports/baseline_validation.json.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import platform
import sys
import time
from typing import Any

import pandas as pd

from assortment_risk.baseline_analyzer import FullScanAnalyzer
from assortment_risk.ingestion import load_and_clean_data
from assortment_risk.scenarios import (
    FLOAT_ABS_TOL,
    FLOAT_REL_TOL,
    default_scenarios,
    verify_scenario_monotonicity,
)


ROOT_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT_DIR / "data" / "raw"
REPORTS_DIR = ROOT_DIR / "reports"


def independent_pandas_check(
    cleaned_tx: pd.DataFrame,
    removal_ids: list[int],
) -> dict[str, int | float]:
    """Independently compute exposed household count, removed incidences, and removed sales via pandas."""
    sub = cleaned_tx[cleaned_tx["PRODUCT_ID"].isin(removal_ids)]
    if len(sub) == 0:
        return {
            "exposed_households": 0,
            "removed_incidences": 0,
            "removed_sales": 0.0,
        }
    edge_baskets = sub.groupby(["household_key", "PRODUCT_ID"])["BASKET_ID"].nunique()
    return {
        "exposed_households": int(sub["household_key"].nunique()),
        "removed_incidences": int(edge_baskets.sum()),
        "removed_sales": float(math.fsum(sub["SALES_VALUE"].tolist())),
    }


def select_representative_queries(
    cleaned_tx: pd.DataFrame,
    catalog: dict[int, Any],
) -> dict[str, dict[str, Any]]:
    """Deterministically select representative product IDs from actual Complete Journey data."""
    prod_hh = cleaned_tx.groupby("PRODUCT_ID")["household_key"].nunique()
    edge_w = cleaned_tx.groupby(["household_key", "PRODUCT_ID"])["BASKET_ID"].nunique()
    prod_max_w = edge_w.groupby("PRODUCT_ID").max()

    # 1. Low-frequency product: smallest PRODUCT_ID with 3 <= households <= 5, max edge weight >= 2,
    #    and a valid composite sub_commodity key.
    low_candidates = sorted(
        int(pid)
        for pid, hh_cnt in prod_hh.items()
        if 3 <= int(hh_cnt) <= 5
        and int(prod_max_w.loc[pid]) >= 2
        and catalog[int(pid)].category_key("sub_commodity") is not None
    )
    low_pid = low_candidates[0]

    # 2. High-frequency product: active product with maximum distinct purchasing households
    #    (ties broken by smallest PRODUCT_ID).
    max_hh = int(prod_hh.max())
    high_pid = min(int(pid) for pid, cnt in prod_hh.items() if int(cnt) == max_hh)

    # 3. Zero-degree catalog product: smallest catalog PRODUCT_ID absent from cleaned transactions.
    active_pids = set(int(pid) for pid in prod_hh.index.tolist())
    zero_pid = min(pid for pid in catalog if pid not in active_pids)

    # 4. Multi-product overlapping removal: select a valid composite sub_commodity containing >= 3
    #    products where 2 products have overlapping purchasing households (moderate size: 20-80 hh each).
    moderate_pids = sorted(
        int(pid)
        for pid, hh_cnt in prod_hh.items()
        if 25 <= int(hh_cnt) <= 60
        and catalog[int(pid)].category_key("sub_commodity") is not None
    )
    by_subcomm: dict[tuple[str, ...], list[int]] = {}
    for pid in moderate_pids:
        key = catalog[pid].category_key("sub_commodity")
        if key is not None:
            by_subcomm.setdefault(key, []).append(pid)

    overlap_pair: list[int] = []
    overlap_count = 0
    for key in sorted(by_subcomm.keys()):
        pids = by_subcomm[key]
        if len(pids) < 2:
            continue
        p_a, p_b = pids[0], pids[1]
        hh_a = set(cleaned_tx.loc[cleaned_tx["PRODUCT_ID"] == p_a, "household_key"].tolist())
        hh_b = set(cleaned_tx.loc[cleaned_tx["PRODUCT_ID"] == p_b, "household_key"].tolist())
        shared = len(hh_a & hh_b)
        if shared >= 5:
            overlap_pair = [p_a, p_b]
            overlap_count = shared
            break

    return {
        "low_frequency_single": {
            "product_ids": [low_pid],
            "selection_criterion": (
                "Smallest PRODUCT_ID with 3 <= households <= 5, >=1 repeat buyer (w >= 2), "
                "and valid composite sub_commodity key."
            ),
            "granularity": "sub_commodity",
        },
        "high_frequency_single": {
            "product_ids": [high_pid],
            "selection_criterion": (
                "Active PRODUCT_ID with highest distinct purchasing household count "
                "(ties broken by smallest PRODUCT_ID)."
            ),
            "granularity": "sub_commodity",
        },
        "zero_degree_single": {
            "product_ids": [zero_pid],
            "selection_criterion": "Smallest catalog PRODUCT_ID with zero cleaned purchases.",
            "granularity": "sub_commodity",
        },
        "multi_product_overlap_sub_commodity": {
            "product_ids": overlap_pair,
            "selection_criterion": (
                f"First lexicographic composite sub_commodity with >=2 moderate-reach SKUs "
                f"(25-60 households each) sharing >=5 overlapping households (observed overlap: {overlap_count})."
            ),
            "granularity": "sub_commodity",
        },
        "multi_product_overlap_commodity": {
            "product_ids": overlap_pair,
            "selection_criterion": (
                "Same overlapping multi-product removal set evaluated at broader composite "
                "commodity granularity for sensitivity comparison."
            ),
            "granularity": "commodity",
        },
    }


def main() -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    product_path = RAW_DIR / "product.csv"
    trans_path = RAW_DIR / "transaction_data.csv"

    print("Loading and cleaning raw datasets...")
    dataset = load_and_clean_data(product_path, trans_path)

    t_init_start = time.perf_counter()
    analyzer = FullScanAnalyzer(dataset)
    init_seconds = time.perf_counter() - t_init_start

    scenarios = default_scenarios()
    query_specs = select_representative_queries(dataset.transactions, dataset.product_catalog)

    query_results: dict[str, Any] = {}
    all_checks_passed = True

    for label, spec in query_specs.items():
        pids = spec["product_ids"]
        gran = spec["granularity"]
        print(f"Running FullScanAnalyzer query '{label}': R={pids}, granularity={gran}...")

        t0 = time.perf_counter()
        result = analyzer.analyze_removal(pids, granularity=gran, scenarios=scenarios)
        elapsed = time.perf_counter() - t0

        # Verify within-model scenario monotonicity & bounds
        verify_scenario_monotonicity(result)

        # Independent pandas cross-check
        ref = independent_pandas_check(dataset.transactions, pids)
        hh_match = result.exposed_household_count == ref["exposed_households"]
        inc_match = result.total_removed_incidences == ref["removed_incidences"]
        sales_match = math.isclose(
            result.total_removed_sales,
            float(ref["removed_sales"]),
            rel_tol=FLOAT_REL_TOL,
            abs_tol=FLOAT_ABS_TOL,
        )
        if not (hh_match and inc_match and sales_match):
            all_checks_passed = False

        sku_meta = [
            {
                "product_id": pid,
                "department": dataset.product_catalog[pid].department,
                "commodity": dataset.product_catalog[pid].commodity,
                "sub_commodity": dataset.product_catalog[pid].sub_commodity,
            }
            for pid in pids
        ]

        query_results[label] = {
            "product_ids": pids,
            "products_metadata": sku_meta,
            "selection_criterion": spec["selection_criterion"],
            "granularity": gran,
            "preliminary_query_seconds": round(elapsed, 3),
            "exposed_household_count": result.exposed_household_count,
            "exposed_household_rate": round(result.exposed_household_rate, 6),
            "unbuffered_household_count": result.unbuffered_household_count,
            "total_removed_incidences": result.total_removed_incidences,
            "total_removed_sales": round(result.total_removed_sales, 2),
            "aggregate_households_at_risk": {
                k: round(v, 4) for k, v in result.aggregate_households_at_risk.items()
            },
            "aggregate_incidences_at_risk": {
                k: round(v, 4) for k, v in result.aggregate_incidences_at_risk.items()
            },
            "aggregate_sales_at_risk": {
                k: round(v, 2) for k, v in result.aggregate_sales_at_risk.items()
            },
            "uncertainty_spread": {
                "households": round(result.scenario_uncertainty_spread("households"), 4),
                "incidences": round(result.scenario_uncertainty_spread("incidences"), 4),
                "sales": round(result.scenario_uncertainty_spread("sales"), 2),
            },
            "monotonicity_verified": True,
            "independent_pandas_cross_check": {
                "exposed_households_match": hh_match,
                "removed_incidences_match": inc_match,
                "removed_sales_match": sales_match,
                "sales_abs_diff": abs(result.total_removed_sales - float(ref["removed_sales"])),
            },
        }

    output = {
        "environment": {
            "python_version": sys.version.split()[0],
            "pandas_version": pd.__version__,
            "platform": platform.platform(),
        },
        "note": (
            "Preliminary Stage 5 real-dataset validation of independent FullScanAnalyzer. "
            "Formal comparative benchmarking against IndexedAssortmentAnalyzer is deferred to Stage 7."
        ),
        "analyzer_init_seconds": round(init_seconds, 4),
        "all_independent_checks_passed": all_checks_passed,
        "queries": query_results,
    }

    out_path = REPORTS_DIR / "baseline_validation.json"
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    print(f"Saved Stage 5 baseline validation to {out_path}")
    print(f"All independent cross-checks passed: {all_checks_passed}")


if __name__ == "__main__":
    main()
