"""Pure-Python view-model and formatting helpers for the Stage 8 Streamlit application.

Strictly reuses CleanedDataset, AssortmentGraph, IndexedAssortmentAnalyzer,
ProductScreener, and scenarios.py without duplicating any core mathematical or
graph logic. Kept independent of Streamlit runtime calls so all four interaction
modes can be verified directly via automated pytest tests.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any

import pandas as pd

from assortment_risk.graph import AssortmentGraph
from assortment_risk.indexed_analyzer import IndexedAssortmentAnalyzer
from assortment_risk.models import (
    VALID_GRANULARITIES,
    ProductRecord,
    RemovalAnalysisResult,
    SubstitutionScenario,
)
from assortment_risk.scenarios import (
    default_scenarios,
    verify_scenario_monotonicity,
)
from assortment_risk.screening import (
    VALID_ACTIVITY_STATUSES,
    ProductScreener,
    ProductScreeningEntry,
)


UNCATEGORIZED_DISPLAY: str = "Uncategorized (None)"
UNCATEGORIZED_FILTER_TOKEN: str = "__UNCATEGORIZED__"


@dataclass(frozen=True, slots=True)
class PresetCaseStudy:
    """Curated reproducible removal preset grounded in verified Stage 6 findings."""

    key: str
    label: str
    product_ids: tuple[int, ...]
    default_granularity: str
    summary: str


PRESET_CASE_STUDIES: tuple[PresetCaseStudy, ...] = (
    PresetCaseStudy(
        key="deli_cheese_pair",
        label="Deli Processed Bulk Cheese Pair (833598, 845975) — Overlap & Granularity Shift",
        product_ids=(833598, 845975),
        default_granularity="sub_commodity",
        summary=(
            "Two DELI / CHEESES / CHEESE: PROCESSED BULK SKUs (88 unique exposed households, "
            "6 overlapping). Unbuffered households drop from 13 (sub_commodity) to 3 (commodity)."
        ),
    ),
    PresetCaseStudy(
        key="low_sales_grocery_batch",
        label="Low-Sales GROCERY Batch (5 SKUs, $50.44 total) — Overlooked Exposure",
        product_ids=(971633, 1060355, 1023871, 1082152, 1111304),
        default_granularity="sub_commodity",
        summary=(
            "Five bottom-50%-sales GROCERY SKUs exposing 61 unique households (39 unbuffered; "
            "Binary Optimistic risk = 38.50 due to one mixed buffered/unbuffered household)."
        ),
    ),
    PresetCaseStudy(
        key="niche_unbuffered_deli",
        label="Low-Sales Niche Deli Pack (819089, $9.50) — 100% Unbuffered, 42.9% Repeat",
        product_ids=(819089,),
        default_granularity="sub_commodity",
        summary=(
            "Contrasts with similarly low-sales drink mix 873026 ($9.57, 0% unbuffered): "
            "all 14 buyers of 819089 have zero other historical sub-commodity alternatives."
        ),
    ),
    PresetCaseStudy(
        key="buffered_drink_mix",
        label="Low-Sales Drink Mix Pouch (873026, $9.57) — 0% Unbuffered (Fully Buffered)",
        product_ids=(873026,),
        default_granularity="sub_commodity",
        summary=(
            "Reaches 33 households at only $9.57 total sales, yet every buyer historically "
            "purchased other SOFT DRINK POWDER POUCHES SKUs (0 unbuffered)."
        ),
    ),
    PresetCaseStudy(
        key="high_reach_bananas",
        label="High-Reach Staple: Bananas (1082185) — 2,069 Households (82.8%)",
        product_ids=(1082185,),
        default_granularity="sub_commodity",
        summary=(
            "Highest-degree SKU in the catalog (2,069 households, 29,757 incidences, $29,481.43); "
            "87.7% of exposed households have no other historical BANANAS SKU."
        ),
    ),
    PresetCaseStudy(
        key="colliding_sub_commodity",
        label="Edge Case: Colliding Bare Label 'ADDITIVES/FLUIDS' (884547, 950653)",
        product_ids=(884547, 950653),
        default_granularity="sub_commodity",
        summary=(
            "Both SKUs share bare SUB_COMMODITY_DESC 'ADDITIVES/FLUIDS' under DRUG GM, "
            "but belong to distinct commodities (AUTOMOTIVE vs. HARDWARE); composite keys prevent false matches."
        ),
    ),
    PresetCaseStudy(
        key="missing_category_sku",
        label="Edge Case: Missing Category Key (833349, MISC. TRANS.)",
        product_ids=(833349,),
        default_granularity="sub_commodity",
        summary=(
            "Composite category key is None; yields empty candidate substitute sets and 17/17 "
            "unbuffered households across all scenarios (zero uncertainty spread)."
        ),
    ),
    PresetCaseStudy(
        key="zero_degree_sku",
        label="Edge Case: Zero-Degree Catalog SKU (30937, Unpurchased)",
        product_ids=(30937,),
        default_granularity="sub_commodity",
        summary=(
            "Valid catalog SKU with 0 cleaned purchases; returns 0 exposed households and $0.00 risk cleanly."
        ),
    ),
)


def format_optional_label(value: str | None) -> str:
    """Format an optional normalized label for UI display."""
    return value if value is not None else UNCATEGORIZED_DISPLAY


def format_category_key(key: tuple[str, ...] | None) -> str:
    """Format a hierarchical composite category key tuple for readable UI display."""
    if key is None:
        return UNCATEGORIZED_DISPLAY
    return " / ".join(key)


def format_activity_status(status: str) -> str:
    """Human-readable label for a ProductScreeningEntry activity_status."""
    labels = {
        "active_positive_sales": "Active (Positive Sales)",
        "active_zero_sales": "Active (Zero-Dollar Promo/Coupon)",
        "zero_degree_catalog": "Zero-Degree Catalog (Unpurchased)",
    }
    return labels.get(status, status)


def parse_product_id_input(
    raw_text: str,
    catalog: Mapping[int, ProductRecord],
) -> tuple[list[int], list[str]]:
    """Parse comma/whitespace/semicolon-separated product IDs against the catalog.

    Preserves first-seen order while deduplicating repeated IDs and returning
    clear user-facing validation errors for non-integer tokens or unknown IDs.
    """
    stripped = raw_text.strip()
    if not stripped:
        return [], []

    tokens = [tok for tok in re.split(r"[\s,;]+", stripped) if tok]
    valid_ids: list[int] = []
    seen: set[int] = set()
    invalid_tokens: list[str] = []
    unknown_ids: list[int] = []

    for tok in tokens:
        if not re.fullmatch(r"[+-]?\d+", tok):
            invalid_tokens.append(tok)
            continue
        pid = int(tok)
        if pid <= 0 or pid not in catalog:
            unknown_ids.append(pid)
            continue
        if pid not in seen:
            seen.add(pid)
            valid_ids.append(pid)

    errors: list[str] = []
    if invalid_tokens:
        sample = ", ".join(repr(t) for t in invalid_tokens[:5])
        errors.append(f"Non-integer product ID token(s) ignored: {sample}.")
    if unknown_ids:
        sample = ", ".join(str(x) for x in sorted(set(unknown_ids))[:10])
        errors.append(f"Unknown product ID(s) not found in product catalog: {sample}.")
    return valid_ids, errors


def build_catalog_taxonomy(graph: AssortmentGraph) -> dict[str, Any]:
    """Precompute sorted cascading taxonomy options once from AssortmentGraph."""
    departments: set[str] = set()
    dept_to_commodities: dict[str | None, set[str]] = {}
    dept_comm_to_subs: dict[tuple[str | None, str | None], set[str]] = {}
    has_uncat_dept = False
    has_uncat_comm: dict[str | None, bool] = {}
    has_uncat_sub: dict[tuple[str | None, str | None], bool] = {}

    for rec in graph.product_catalog.values():
        dept = rec.department
        comm = rec.commodity
        sub = rec.sub_commodity

        if dept is None:
            has_uncat_dept = True
        else:
            departments.add(dept)

        comm_bucket = dept_to_commodities.setdefault(dept, set())
        if comm is None:
            has_uncat_comm[dept] = True
        else:
            comm_bucket.add(comm)

        sub_bucket = dept_comm_to_subs.setdefault((dept, comm), set())
        if sub is None:
            has_uncat_sub[(dept, comm)] = True
        else:
            sub_bucket.add(sub)

    return {
        "departments": sorted(departments),
        "has_uncategorized_department": has_uncat_dept,
        "dept_to_commodities": {k: sorted(v) for k, v in dept_to_commodities.items()},
        "has_uncategorized_commodity": has_uncat_comm,
        "dept_comm_to_subs": {k: sorted(v) for k, v in dept_comm_to_subs.items()},
        "has_uncategorized_sub": has_uncat_sub,
    }


def _sku_activity_status(d_p: int, total_sales: float) -> str:
    if d_p == 0:
        return "zero_degree_catalog"
    return "active_positive_sales" if total_sales > 0.0 else "active_zero_sales"


def build_product_explorer_table(
    graph: AssortmentGraph,
    *,
    product_id_query: str = "",
    department: str | None = None,
    commodity: str | None = None,
    sub_commodity: str | None = None,
    brand_query: str = "",
    activity_filter: str = "all",
    sort_by: str = "purchasing_household_count",
    descending: bool = True,
    limit: int = 200,
) -> tuple[pd.DataFrame, int, list[str]]:
    """Filter catalog products via AssortmentGraph aggregates for Mode A (Product Explorer).

    Args:
        graph: Prebuilt read-only ``AssortmentGraph``.
        product_id_query: Optional exact or comma-separated ``PRODUCT_ID`` lookup.
        department: Exact department name, ``UNCATEGORIZED_FILTER_TOKEN`` for ``None``,
            or ``None`` for all departments.
        commodity: Exact commodity name, ``UNCATEGORIZED_FILTER_TOKEN``, or ``None``.
        sub_commodity: Exact sub-commodity name, ``UNCATEGORIZED_FILTER_TOKEN``, or ``None``.
        brand_query: Case-insensitive substring filter on ``brand`` or category labels.
        activity_filter: ``"all"`` or one of ``VALID_ACTIVITY_STATUSES``.
        sort_by: Column to sort matches by (ties broken by ascending ``product_id``).
        descending: Sort direction.
        limit: Maximum rows returned for UI rendering (prevents rendering 92k rows).

    Returns:
        Tuple ``(dataframe, total_matches_before_limit, validation_messages)``.
    """
    if activity_filter != "all" and activity_filter not in VALID_ACTIVITY_STATUSES:
        raise ValueError(f"Invalid activity_filter: {activity_filter!r}.")
    if limit < 1:
        raise ValueError(f"limit must be >= 1, got {limit}.")

    messages: list[str] = []
    if product_id_query.strip():
        candidate_pids, parse_errors = parse_product_id_input(
            product_id_query, graph.product_catalog
        )
        messages.extend(parse_errors)
    else:
        candidate_pids = list(graph.catalog_product_ids)

    brand_needle = brand_query.strip().lower()
    rows: list[dict[str, Any]] = []

    for pid in candidate_pids:
        rec = graph.get_product(pid)
        if department == UNCATEGORIZED_FILTER_TOKEN:
            if rec.department is not None:
                continue
        elif department is not None and rec.department != department:
            continue

        if commodity == UNCATEGORIZED_FILTER_TOKEN:
            if rec.commodity is not None:
                continue
        elif commodity is not None and rec.commodity != commodity:
            continue

        if sub_commodity == UNCATEGORIZED_FILTER_TOKEN:
            if rec.sub_commodity is not None:
                continue
        elif sub_commodity is not None and rec.sub_commodity != sub_commodity:
            continue

        if brand_needle:
            haystack = " ".join(
                part
                for part in (
                    rec.brand,
                    rec.department,
                    rec.commodity,
                    rec.sub_commodity,
                    rec.size,
                )
                if part is not None
            ).lower()
            if brand_needle not in haystack:
                continue

        stats = graph.get_product_stats(pid)
        status = _sku_activity_status(stats.purchasing_household_count, stats.total_sales_value)
        if activity_filter != "all" and status != activity_filter:
            continue

        d_p = stats.purchasing_household_count
        rep_share = stats.repeat_household_count / d_p if d_p > 0 else 0.0
        rows.append(
            {
                "product_id": pid,
                "department": format_optional_label(rec.department),
                "commodity": format_optional_label(rec.commodity),
                "sub_commodity": format_optional_label(rec.sub_commodity),
                "brand": format_optional_label(rec.brand),
                "size": format_optional_label(rec.size),
                "activity_status": status,
                "purchasing_household_count": d_p,
                "repeat_household_count": stats.repeat_household_count,
                "repeat_household_share": rep_share,
                "total_purchase_incidences": stats.total_purchase_incidences,
                "total_sales_value": round(stats.total_sales_value, 2),
            }
        )

    valid_sort_cols = {
        "product_id",
        "purchasing_household_count",
        "repeat_household_count",
        "repeat_household_share",
        "total_purchase_incidences",
        "total_sales_value",
    }
    sort_col = sort_by if sort_by in valid_sort_cols else "purchasing_household_count"
    rows.sort(
        key=lambda r: (
            -r[sort_col] if descending else r[sort_col],
            r["product_id"],
        )
    )
    total_matches = len(rows)
    df = pd.DataFrame(rows[:limit])
    return df, total_matches, messages


def build_product_profile(
    graph: AssortmentGraph,
    product_id: int,
    *,
    top_households_limit: int = 25,
) -> dict[str, Any]:
    """Build a detailed single-product profile from AssortmentGraph read-only views."""
    rec = graph.get_product(product_id)
    stats = graph.get_product_stats(product_id)
    sub_key = graph.get_product_category_key(product_id, "sub_commodity")
    comm_key = graph.get_product_category_key(product_id, "commodity")
    sub_peers = max(0, len(graph.get_category_products(sub_key, "sub_commodity")) - 1) if sub_key else 0
    comm_peers = max(0, len(graph.get_category_products(comm_key, "commodity")) - 1) if comm_key else 0

    d_p = stats.purchasing_household_count
    status = _sku_activity_status(d_p, stats.total_sales_value)
    hh_map = graph.get_product_households(product_id)

    hh_rows = [
        {
            "household_key": h,
            "distinct_baskets_for_sku": edge.basket_count,
            "sku_sales_value": round(edge.sales_value, 2),
            "total_household_incidences": graph.household_purchase_incidences(h),
            "total_household_sales": round(graph.household_sales_total(h), 2),
        }
        for h, edge in hh_map.items()
    ]
    hh_rows.sort(
        key=lambda r: (
            -r["distinct_baskets_for_sku"],
            -r["sku_sales_value"],
            r["household_key"],
        )
    )

    return {
        "record": rec,
        "stats": stats,
        "activity_status": status,
        "activity_label": format_activity_status(status),
        "repeat_household_share": stats.repeat_household_count / d_p if d_p > 0 else 0.0,
        "avg_incidences_per_buyer": stats.total_purchase_incidences / d_p if d_p > 0 else 0.0,
        "avg_sales_per_incidence": (
            stats.total_sales_value / stats.total_purchase_incidences
            if stats.total_purchase_incidences > 0
            else 0.0
        ),
        "sub_commodity_key": sub_key,
        "sub_commodity_key_label": format_category_key(sub_key),
        "sub_commodity_peer_count": sub_peers,
        "commodity_key": comm_key,
        "commodity_key_label": format_category_key(comm_key),
        "commodity_peer_count": comm_peers,
        "top_households_df": pd.DataFrame(hh_rows[:top_households_limit]),
        "total_purchasing_households": len(hh_rows),
    }


def build_screening_dataframe(entries: Sequence[ProductScreeningEntry]) -> pd.DataFrame:
    """Convert ProductScreener output entries into a clean tabular DataFrame."""
    rows = [
        {
            "product_id": e.product_id,
            "department": format_optional_label(e.department),
            "commodity": format_optional_label(e.commodity),
            "sub_commodity": format_optional_label(e.sub_commodity),
            "brand": format_optional_label(e.brand),
            "activity_status": e.activity_status,
            "activity_label": format_activity_status(e.activity_status),
            "total_sales_value": round(e.total_sales_value, 2),
            "purchasing_household_count": e.purchasing_household_count,
            "repeat_household_count": e.repeat_household_count,
            "repeat_household_share": round(e.repeat_household_share, 4),
            "total_purchase_incidences": e.total_purchase_incidences,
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
        for e in entries
    ]
    return pd.DataFrame(rows)


def filter_screening_entries_by_status(
    entries: Sequence[ProductScreeningEntry],
    allowed_statuses: Sequence[str],
) -> list[ProductScreeningEntry]:
    """Filter ProductScreeningEntry records by explicit activity_status values."""
    allowed = set(allowed_statuses)
    return [e for e in entries if e.activity_status in allowed]


def build_sensitivity_scenarios(
    selected_gamma: float,
    grid_gammas: Sequence[float] = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0),
) -> tuple[tuple[SubstitutionScenario, ...], str]:
    """Construct Conservative, Binary Optimistic, and parametric gamma grid scenarios.

    Always includes the user-selected ``selected_gamma`` (rounded to 4 decimals
    for naming consistency) without duplicating an existing grid point.
    """
    sel_g = round(float(selected_gamma), 4)
    if not (0.0 <= sel_g <= 1.0):
        raise ValueError(f"selected_gamma must be in [0.0, 1.0], got {selected_gamma!r}.")

    unique_gammas = sorted({round(float(g), 4) for g in grid_gammas} | {sel_g})
    scenarios: list[SubstitutionScenario] = [SubstitutionScenario.conservative()]
    selected_name = ""
    for g in unique_gammas:
        label = f"partial_gamma_{g:.2f}" if abs(g - round(g, 2)) < 1e-9 else f"partial_gamma_{g:.4f}"
        scen = SubstitutionScenario.partial_substitution(g, name=label)
        scenarios.append(scen)
        if abs(g - sel_g) < 1e-9:
            selected_name = scen.name
    scenarios.append(SubstitutionScenario.binary_optimistic())
    return tuple(scenarios), selected_name


def run_removal_view(
    analyzer: IndexedAssortmentAnalyzer,
    removal_ids: Sequence[int],
    *,
    granularity: str = "sub_commodity",
    scenarios: Sequence[SubstitutionScenario] | None = None,
    max_household_rows: int = 100,
) -> dict[str, Any]:
    """Execute IndexedAssortmentAnalyzer and assemble Mode C tables and KPIs."""
    if granularity not in VALID_GRANULARITIES:
        raise ValueError(f"granularity must be one of {VALID_GRANULARITIES}, got {granularity!r}.")
    scen_tuple = tuple(scenarios) if scenarios is not None else default_scenarios()
    result = analyzer.analyze_removal(removal_ids, granularity=granularity, scenarios=scen_tuple)
    verify_scenario_monotonicity(result)

    graph = analyzer.graph
    removed_sku_rows = []
    for pid in sorted(result.removed_product_ids):
        rec = graph.get_product(pid)
        stats = graph.get_product_stats(pid)
        cat_key = graph.get_product_category_key(pid, granularity)
        removed_sku_rows.append(
            {
                "product_id": pid,
                "department": format_optional_label(rec.department),
                "commodity": format_optional_label(rec.commodity),
                "sub_commodity": format_optional_label(rec.sub_commodity),
                "brand": format_optional_label(rec.brand),
                "composite_category_key": format_category_key(cat_key),
                "purchasing_households": stats.purchasing_household_count,
                "repeat_households": stats.repeat_household_count,
                "total_incidences": stats.total_purchase_incidences,
                "total_sales_value": round(stats.total_sales_value, 2),
            }
        )

    scenario_rows = []
    for scen in result.scenarios:
        scenario_rows.append(
            {
                "scenario_name": scen.name,
                "mode": scen.mode,
                "gamma": scen.gamma,
                "households_at_risk_equiv": round(result.aggregate_households_at_risk[scen.name], 4),
                "incidences_at_risk": round(result.aggregate_incidences_at_risk[scen.name], 4),
                "historical_sales_at_risk": round(result.aggregate_sales_at_risk[scen.name], 2),
            }
        )

    # Pick representative scenario names for household table columns if present
    scen_names = [s.name for s in result.scenarios]
    mid_name = next((s.name for s in result.scenarios if s.mode == "partial_substitution" and s.gamma == 0.50), scen_names[0])
    opt_name = next((s.name for s in result.scenarios if s.mode == "binary_optimistic"), scen_names[-1])

    hh_rows = []
    for h, exp in result.household_exposures.items():
        all_subs = exp.all_candidate_substitutes
        hh_rows.append(
            {
                "household_key": h,
                "removed_skus_bought": len(exp.removed_product_weights),
                "removed_incidences": exp.removed_purchase_incidences,
                "removed_sales_value": round(exp.removed_sales_value, 2),
                "removed_incidence_share": round(exp.removed_incidence_share, 4),
                "removed_sales_share": round(exp.removed_sales_share, 4),
                "distinct_candidate_substitutes": len(all_subs),
                "has_unbuffered_sku": exp.has_unbuffered_removed_product,
                f"freq_risk_{mid_name}": round(exp.scenario_freq_risks[mid_name], 4),
                f"freq_risk_{opt_name}": round(exp.scenario_freq_risks[opt_name], 4),
            }
        )
    hh_rows.sort(
        key=lambda r: (
            -int(r["has_unbuffered_sku"]),
            -r["removed_incidences"],
            -r["removed_sales_value"],
            r["household_key"],
        )
    )

    return {
        "result": result,
        "removed_skus_df": pd.DataFrame(removed_sku_rows),
        "scenario_summary_df": pd.DataFrame(scenario_rows),
        "households_df": pd.DataFrame(hh_rows[:max_household_rows]),
        "total_exposed_households": len(hh_rows),
        "ordered_exposed_household_ids": [r["household_key"] for r in hh_rows[:max_household_rows]],
    }


def build_household_substitute_detail(
    graph: AssortmentGraph,
    result: RemovalAnalysisResult,
    household_key: int,
) -> pd.DataFrame:
    """Build exact per-removed-SKU candidate substitute table for one exposed household."""
    exp = result.household_exposures[household_key]
    rows: list[dict[str, Any]] = []
    for rem_pid in sorted(exp.removed_product_weights.keys()):
        rem_rec = graph.get_product(rem_pid)
        cat_key = graph.get_product_category_key(rem_pid, result.granularity)
        rem_w = exp.removed_product_weights[rem_pid]
        rem_v = exp.removed_product_sales[rem_pid]
        subs = exp.candidate_substitutes_by_product[rem_pid]

        if not subs:
            rows.append(
                {
                    "removed_product_id": rem_pid,
                    "removed_sku_label": f"{format_optional_label(rem_rec.sub_commodity)} ({format_optional_label(rem_rec.brand)})",
                    "category_key": format_category_key(cat_key),
                    "removed_baskets": rem_w,
                    "removed_sales": round(rem_v, 2),
                    "candidate_substitute_id": None,
                    "substitute_sku_label": "None (No remaining historical same-category alternative)",
                    "substitute_baskets": 0,
                }
            )
        else:
            for sub_pid, sub_w in sorted(subs.items(), key=lambda kv: (-kv[1], kv[0])):
                sub_rec = graph.get_product(sub_pid)
                rows.append(
                    {
                        "removed_product_id": rem_pid,
                        "removed_sku_label": f"{format_optional_label(rem_rec.sub_commodity)} ({format_optional_label(rem_rec.brand)})",
                        "category_key": format_category_key(cat_key),
                        "removed_baskets": rem_w,
                        "removed_sales": round(rem_v, 2),
                        "candidate_substitute_id": sub_pid,
                        "substitute_sku_label": f"{format_optional_label(sub_rec.sub_commodity)} ({format_optional_label(sub_rec.brand)}, {format_optional_label(sub_rec.size)})",
                        "substitute_baskets": sub_w,
                    }
                )
    return pd.DataFrame(rows)


def run_sensitivity_view(
    analyzer: IndexedAssortmentAnalyzer,
    removal_ids: Sequence[int],
    *,
    selected_gamma: float = 0.50,
) -> dict[str, Any]:
    """Run Mode D side-by-side scenario & granularity sensitivity analysis."""
    scenarios, selected_name = build_sensitivity_scenarios(selected_gamma)
    res_sub = analyzer.analyze_removal(removal_ids, granularity="sub_commodity", scenarios=scenarios)
    res_comm = analyzer.analyze_removal(removal_ids, granularity="commodity", scenarios=scenarios)
    verify_scenario_monotonicity(res_sub)
    verify_scenario_monotonicity(res_comm)

    cons_name = next(s.name for s in scenarios if s.mode == "conservative")
    opt_name = next(s.name for s in scenarios if s.mode == "binary_optimistic")

    curve_rows = []
    for scen in scenarios:
        if scen.mode == "partial_substitution":
            curve_rows.append(
                {
                    "gamma": float(scen.gamma) if scen.gamma is not None else 0.0,
                    "scenario_name": scen.name,
                    "sub_hh_risk": res_sub.aggregate_households_at_risk[scen.name],
                    "comm_hh_risk": res_comm.aggregate_households_at_risk[scen.name],
                    "sub_inc_risk": res_sub.aggregate_incidences_at_risk[scen.name],
                    "comm_inc_risk": res_comm.aggregate_incidences_at_risk[scen.name],
                    "sub_sales_risk": res_sub.aggregate_sales_at_risk[scen.name],
                    "comm_sales_risk": res_comm.aggregate_sales_at_risk[scen.name],
                }
            )
    curve_df = pd.DataFrame(curve_rows).sort_values("gamma").reset_index(drop=True)

    comparison_rows = []
    for label, s_name in (
        ("Conservative (Within-Model Upper Bound)", cons_name),
        (f"Selected Parametric (gamma = {selected_gamma:.2f})", selected_name),
        ("Binary Optimistic (Within-Model Lower Bound)", opt_name),
    ):
        comparison_rows.append(
            {
                "scenario": label,
                "sub_commodity_hh_risk": round(res_sub.aggregate_households_at_risk[s_name], 4),
                "commodity_hh_risk": round(res_comm.aggregate_households_at_risk[s_name], 4),
                "sub_commodity_inc_risk": round(res_sub.aggregate_incidences_at_risk[s_name], 4),
                "commodity_inc_risk": round(res_comm.aggregate_incidences_at_risk[s_name], 4),
                "sub_commodity_sales_risk": round(res_sub.aggregate_sales_at_risk[s_name], 2),
                "commodity_sales_risk": round(res_comm.aggregate_sales_at_risk[s_name], 2),
            }
        )

    return {
        "scenarios": scenarios,
        "selected_scenario_name": selected_name,
        "conservative_name": cons_name,
        "optimistic_name": opt_name,
        "result_sub_commodity": res_sub,
        "result_commodity": res_comm,
        "curve_df": curve_df,
        "comparison_df": pd.DataFrame(comparison_rows),
    }


def load_benchmark_summary(path: Path) -> dict[str, Any] | None:
    """Safely load Stage 7 benchmark_summary.json if present for reference display."""
    if not path.is_file():
        return None
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except Exception:
        return None
