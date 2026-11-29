"""Reproducible Stage 8 real-dataset validation for all four Streamlit interaction modes.

Verifies that the application helper layer (`ui_helpers.py`) operating on the
actual cleaned dunnhumby dataset reproduces the exact outputs of
`AssortmentGraph`, `IndexedAssortmentAnalyzer`, and `ProductScreener` across
all Stage 6 representative cases and preserves graph invariants.

Saves structured evidence to `reports/app_validation.json`.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import time
from typing import Any

from assortment_risk.graph import AssortmentGraph
from assortment_risk.indexed_analyzer import IndexedAssortmentAnalyzer
from assortment_risk.ingestion import load_and_clean_data
from assortment_risk.scenarios import (
    FLOAT_ABS_TOL,
    FLOAT_REL_TOL,
    compare_analysis_results,
    default_scenarios,
)
from assortment_risk.screening import ProductScreener
from assortment_risk.ui_helpers import (
    build_catalog_taxonomy,
    build_household_substitute_detail,
    build_product_explorer_table,
    build_product_profile,
    build_screening_dataframe,
    filter_screening_entries_by_status,
    run_removal_view,
    run_sensitivity_view,
)


ROOT_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT_DIR / "data" / "raw"
REPORTS_DIR = ROOT_DIR / "reports"


def main() -> None:
    t0 = time.perf_counter()
    dataset = load_and_clean_data(RAW_DIR / "product.csv", RAW_DIR / "transaction_data.csv")
    t_ingest = time.perf_counter() - t0

    t1 = time.perf_counter()
    graph = AssortmentGraph.from_cleaned_dataset(dataset)
    t_build = time.perf_counter() - t1

    analyzer = IndexedAssortmentAnalyzer(graph)
    screener = ProductScreener(graph)
    taxonomy = build_catalog_taxonomy(graph)

    # ------------------------------------------------------------------
    # Mode A: Product Explorer (real dataset)
    # ------------------------------------------------------------------
    t_a = time.perf_counter()
    df_a, total_a, msgs_a = build_product_explorer_table(
        graph, product_id_query="819089, 873026, 30937, 833349, 1082185"
    )
    assert msgs_a == [] and total_a == 5
    prof_819089 = build_product_profile(graph, 819089)
    prof_30937 = build_product_profile(graph, 30937)
    prof_833349 = build_product_profile(graph, 833349)
    assert prof_819089["stats"].purchasing_household_count == 14
    assert prof_819089["stats"].repeat_household_count == 6
    assert prof_30937["activity_status"] == "zero_degree_catalog"
    assert prof_833349["sub_commodity_key"] is None
    mode_a_s = time.perf_counter() - t_a

    # ------------------------------------------------------------------
    # Mode B: Assortment Risk Screening (real dataset)
    # ------------------------------------------------------------------
    t_b = time.perf_counter()
    entries, meta = screener.screen_products(
        granularity="sub_commodity",
        include_unbuffered=True,
        include_zero_degree=True,
        low_sales_quantile=0.50,
        sort_by="rank_gap_exposure_minus_sales",
        descending=True,
    )
    pos_entries = filter_screening_entries_by_status(entries, ["active_positive_sales"])
    zero_sales_entries = filter_screening_entries_by_status(entries, ["active_zero_sales"])
    df_pos = build_screening_dataframe(pos_entries)
    mode_b_s = time.perf_counter() - t_b

    assert meta["scope_active_positive_sales_products"] == 91_905
    assert meta["scope_active_zero_sales_products"] == 110
    assert meta["scope_zero_degree_catalog_products"] == 338
    assert math.isclose(meta["quantile_sales_threshold"], 10.98, abs_tol=1e-2)
    assert any(e.product_id == 1053460 for e in zero_sales_entries)
    row_819089 = df_pos[df_pos["product_id"] == 819089].iloc[0]
    row_873026 = df_pos[df_pos["product_id"] == 873026].iloc[0]
    assert int(row_819089["unbuffered_household_count"]) == 14
    assert int(row_873026["unbuffered_household_count"]) == 0

    # ------------------------------------------------------------------
    # Mode C: Product Removal Analysis (all 8 Stage 6 representative cases)
    # ------------------------------------------------------------------
    stage6_cases = [
        ("low_freq_27479", [27479], "sub_commodity"),
        ("high_freq_1082185", [1082185], "sub_commodity"),
        ("zero_degree_30937", [30937], "sub_commodity"),
        ("missing_cat_833349", [833349], "sub_commodity"),
        ("colliding_additives", [884547, 950653], "sub_commodity"),
        ("low_sales_grocery_5", [971633, 1060355, 1023871, 1082152, 1111304], "sub_commodity"),
        ("cheese_pair_sub", [833598, 845975], "sub_commodity"),
        ("cheese_pair_comm", [833598, 845975], "commodity"),
    ]
    scens = default_scenarios()
    cons_name = next(s.name for s in scens if s.mode == "conservative")
    mid_name = next(
        s.name
        for s in scens
        if s.mode == "partial_substitution" and s.gamma is not None and abs(s.gamma - 0.50) < 1e-9
    )
    opt_name = next(s.name for s in scens if s.mode == "binary_optimistic")
    mode_c_records: list[dict[str, Any]] = []
    for name, pids, gran in stage6_cases:
        t_c = time.perf_counter()
        view = run_removal_view(analyzer, pids, granularity=gran, scenarios=scens, max_household_rows=50)
        elapsed_c = time.perf_counter() - t_c
        direct = analyzer.analyze_removal(pids, granularity=gran, scenarios=scens)
        diffs = compare_analysis_results(
            view["result"], direct, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL
        )
        assert diffs == [], f"Mode C mismatch on {name}: {diffs}"

        sample_hh_sub_rows = 0
        if view["ordered_exposed_household_ids"]:
            first_h = view["ordered_exposed_household_ids"][0]
            sub_df = build_household_substitute_detail(graph, view["result"], first_h)
            sample_hh_sub_rows = len(sub_df)

        mode_c_records.append(
            {
                "case": name,
                "removal_ids": pids,
                "granularity": gran,
                "exposed_households": view["result"].exposed_household_count,
                "unbuffered_households": view["result"].unbuffered_household_count,
                "removed_incidences": view["result"].total_removed_incidences,
                "removed_sales": round(view["result"].total_removed_sales, 2),
                "hh_risk_opt": round(view["result"].aggregate_households_at_risk[opt_name], 4),
                "hh_risk_g50": round(view["result"].aggregate_households_at_risk[mid_name], 4),
                "hh_risk_cons": round(view["result"].aggregate_households_at_risk[cons_name], 4),
                "exact_match_with_analyzer": True,
                "sample_hh_substitute_rows": sample_hh_sub_rows,
                "elapsed_ms": round(elapsed_c * 1000.0, 2),
            }
        )

    # ------------------------------------------------------------------
    # Mode D: Scenario Sensitivity Analysis (Cheese pair at gamma=0.50 & 0.35)
    # ------------------------------------------------------------------
    t_d = time.perf_counter()
    sens = run_sensitivity_view(analyzer, [833598, 845975], selected_gamma=0.35)
    mode_d_s = time.perf_counter() - t_d
    assert sens["result_sub_commodity"].unbuffered_household_count == 13
    assert sens["result_commodity"].unbuffered_household_count == 3
    assert len(sens["curve_df"]) == 12
    assert math.isclose(
        sens["result_sub_commodity"].aggregate_households_at_risk["partial_gamma_0.50"],
        62.2889,
        abs_tol=1e-3,
    )
    assert math.isclose(
        sens["result_commodity"].aggregate_households_at_risk["partial_gamma_0.50"],
        52.9788,
        abs_tol=1e-3,
    )

    # Confirm read-only graph invariants after exercising all 4 modes
    graph.verify_invariants()

    summary = {
        "startup_timings_s": {
            "load_and_clean_data": round(t_ingest, 3),
            "assortment_graph_build": round(t_build, 3),
            "total_cold_start": round(t_ingest + t_build, 3),
        },
        "taxonomy_summary": {
            "named_departments": len(taxonomy["departments"]),
            "has_uncategorized_department": taxonomy["has_uncategorized_department"],
        },
        "mode_a_product_explorer": {
            "verified": True,
            "elapsed_ms": round(mode_a_s * 1000.0, 2),
            "sku_819089_buyers": prof_819089["stats"].purchasing_household_count,
            "sku_819089_repeat": prof_819089["stats"].repeat_household_count,
            "sku_30937_status": prof_30937["activity_status"],
            "sku_833349_sub_key": prof_833349["sub_commodity_key"],
        },
        "mode_b_risk_screening": {
            "verified": True,
            "elapsed_s": round(mode_b_s, 3),
            "scope_active_positive_sales": meta["scope_active_positive_sales_products"],
            "scope_active_zero_sales": meta["scope_active_zero_sales_products"],
            "scope_zero_degree_catalog": meta["scope_zero_degree_catalog_products"],
            "median_sales_cutoff": meta["quantile_sales_threshold"],
            "low_sales_positive_matched": len(pos_entries),
            "low_sales_zero_dollar_matched": len(zero_sales_entries),
            "sku_819089_unbuffered": int(row_819089["unbuffered_household_count"]),
            "sku_873026_unbuffered": int(row_873026["unbuffered_household_count"]),
        },
        "mode_c_removal_analysis": {
            "all_8_stage6_cases_exact_match": True,
            "cases": mode_c_records,
        },
        "mode_d_sensitivity_analysis": {
            "verified": True,
            "elapsed_ms": round(mode_d_s * 1000.0, 2),
            "removal_ids": [833598, 845975],
            "selected_gamma": 0.35,
            "curve_points": len(sens["curve_df"]),
            "sub_unbuffered": sens["result_sub_commodity"].unbuffered_household_count,
            "comm_unbuffered": sens["result_commodity"].unbuffered_household_count,
            "sub_hh_risk_g35": round(
                sens["result_sub_commodity"].aggregate_households_at_risk["partial_gamma_0.35"], 4
            ),
            "comm_hh_risk_g35": round(
                sens["result_commodity"].aggregate_households_at_risk["partial_gamma_0.35"], 4
            ),
            "sub_hh_risk_g50": round(
                sens["result_sub_commodity"].aggregate_households_at_risk["partial_gamma_0.50"], 4
            ),
            "comm_hh_risk_g50": round(
                sens["result_commodity"].aggregate_households_at_risk["partial_gamma_0.50"], 4
            ),
        },
        "graph_invariants_preserved": True,
    }

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = REPORTS_DIR / "app_validation.json"
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(f"Saved Stage 8 real-dataset app validation to: {out_path}")
    print(f"Cold start: ingest={t_ingest:.2f}s + graph={t_build:.2f}s = {t_ingest + t_build:.2f}s")
    print(f"Mode A: {mode_a_s * 1000:.2f} ms | Mode B: {mode_b_s:.2f} s | Mode D: {mode_d_s * 1000:.2f} ms")
    print("All 4 interaction modes and all 8 Stage 6 representative cases verified with 0 discrepancies!")


if __name__ == "__main__":
    main()
