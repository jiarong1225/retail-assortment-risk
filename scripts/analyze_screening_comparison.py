"""Reproducible Stage 10.2 supplementary screening comparison and stratified analysis.

Addresses Stage 10.1 independent audit findings AUD-04 and AUD-09 using the
cleaned dunnhumby Complete Journey dataset:
    1. Compares mutually exclusive active-product sales groups:
       - At or below the active-product median sales threshold (<= median)
       - Strictly above the active-product median sales threshold (> median)
       reporting exact group sizes and ties at the median threshold.
    2. Computes both product-level and buyer-weighted unbuffered shares,
       repeat-buyer shares, singleton-buyer shares, and median buyer counts
       under both hierarchical category granularities (sub_commodity, commodity).
    3. Reproduces the four buyer-count strata (1, 2-4, 5-19, >=20 buyers),
       exact-buyer-count common-support comparisons, and a transparent
       common-distribution standardized comparison (pooled buyer-count weights
       on common support) to isolate buyer-count composition effects.
    4. Provides a sensitivity comparison excluding active zero-sales
       promotional/coupon SKUs (active_positive_sales only).
    5. Computes verified SKU-level profiles for illustrative case-study items
       (including 819089, 873026, 9803383, 1060355, 888560, 10284850, 1053460)
       and a deterministic reproducible top-contrast table.

Outputs:
    - reports/screening_comparison.csv
    - reports/screening_comparison.json
    - reports/figures/screening_comparison_stratified.png
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
import platform
import sys
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from assortment_risk.graph import AssortmentGraph
from assortment_risk.ingestion import load_and_clean_data
from assortment_risk.screening import ProductScreener, ProductScreeningEntry


ROOT_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT_DIR / "data" / "raw"
REPORTS_DIR = ROOT_DIR / "reports"
FIGURES_DIR = REPORTS_DIR / "figures"

STRATA_DEFS: tuple[tuple[str, int, int | None], ...] = (
    ("1", 1, 1),
    ("2-4", 2, 4),
    ("5-19", 5, 19),
    (">=20", 20, None),
)

ILLUSTRATIVE_PIDS: tuple[int, ...] = (
    873026,
    819089,
    9803383,
    1060355,
    888560,
    10284850,
    1053460,
    27479,
)


def _in_stratum(n_buyers: int, lo: int, hi: int | None) -> bool:
    if n_buyers < lo:
        return False
    if hi is not None and n_buyers > hi:
        return False
    return True


def _summarize_group(
    entries: list[ProductScreeningEntry],
) -> dict[str, Any]:
    """Compute exact product-level and buyer-weighted metrics for a group of active SKUs."""
    n_skus = len(entries)
    if n_skus == 0:
        return {
            "product_count": 0,
            "total_buyer_relationships": 0,
            "total_unbuffered_relationships": 0,
            "skus_with_ge1_unbuffered": 0,
            "share_skus_with_ge1_unbuffered": None,
            "skus_100pct_unbuffered": 0,
            "share_skus_100pct_unbuffered": None,
            "buyer_weighted_unbuffered_share": None,
            "mean_product_unbuffered_share": None,
            "median_purchasing_households": None,
            "mean_purchasing_households": None,
            "skus_with_exact_1_buyer": 0,
            "share_skus_with_exact_1_buyer": None,
            "skus_with_ge1_repeat_buyer": 0,
            "share_skus_with_ge1_repeat_buyer": None,
        }

    buyers = np.array([e.purchasing_household_count for e in entries], dtype=np.int64)
    unbuf = np.array(
        [e.unbuffered_household_count if e.unbuffered_household_count is not None else 0 for e in entries],
        dtype=np.int64,
    )
    unbuf_shares = np.array(
        [e.unbuffered_household_share if e.unbuffered_household_share is not None else 0.0 for e in entries],
        dtype=np.float64,
    )
    repeats = np.array([e.repeat_household_count for e in entries], dtype=np.int64)

    total_rel = int(buyers.sum())
    total_unbuf = int(unbuf.sum())
    ge1_unbuf = int((unbuf >= 1).sum())
    all_unbuf = int((unbuf == buyers).sum())
    exact_1 = int((buyers == 1).sum())
    ge1_rep = int((repeats >= 1).sum())

    return {
        "product_count": n_skus,
        "total_buyer_relationships": total_rel,
        "total_unbuffered_relationships": total_unbuf,
        "skus_with_ge1_unbuffered": ge1_unbuf,
        "share_skus_with_ge1_unbuffered": round(ge1_unbuf / n_skus, 6),
        "skus_100pct_unbuffered": all_unbuf,
        "share_skus_100pct_unbuffered": round(all_unbuf / n_skus, 6),
        "buyer_weighted_unbuffered_share": round(total_unbuf / total_rel, 6) if total_rel > 0 else None,
        "mean_product_unbuffered_share": round(float(unbuf_shares.mean()), 6),
        "median_purchasing_households": round(float(np.median(buyers)), 4),
        "mean_purchasing_households": round(float(buyers.mean()), 4),
        "skus_with_exact_1_buyer": exact_1,
        "share_skus_with_exact_1_buyer": round(exact_1 / n_skus, 6),
        "skus_with_ge1_repeat_buyer": ge1_rep,
        "share_skus_with_ge1_repeat_buyer": round(ge1_rep / n_skus, 6),
    }


def analyze_universe(
    entries: list[ProductScreeningEntry],
    *,
    universe_name: str,
    granularity: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Run full comparison-group, buyer-count stratified, and standardized analysis."""
    sales_arr = np.array([e.total_sales_value for e in entries], dtype=np.float64)
    median_threshold = float(np.quantile(sales_arr, 0.50))

    low_group = [e for e in entries if e.total_sales_value <= median_threshold]
    high_group = [e for e in entries if e.total_sales_value > median_threshold]
    tied_at_threshold = [
        e for e in entries if abs(e.total_sales_value - median_threshold) <= 1e-9
    ]

    assert len(low_group) + len(high_group) == len(entries)

    low_summary = _summarize_group(low_group)
    high_summary = _summarize_group(high_group)
    all_summary = _summarize_group(entries)

    csv_rows: list[dict[str, Any]] = []

    def _append_csv_row(
        section: str,
        stratum: str,
        group_label: str,
        stats: dict[str, Any],
    ) -> None:
        csv_rows.append(
            {
                "universe": universe_name,
                "granularity": granularity,
                "section": section,
                "stratum": stratum,
                "sales_group": group_label,
                "median_sales_threshold": round(median_threshold, 4),
                **stats,
            }
        )

    _append_csv_row("pooled", "all", "all_active", all_summary)
    _append_csv_row("pooled", "all", "at_or_below_median", low_summary)
    _append_csv_row("pooled", "all", "above_median", high_summary)

    # Buyer-count strata: 1, 2-4, 5-19, >=20
    strata_results: dict[str, Any] = {}
    for label, lo, hi in STRATA_DEFS:
        s_low = [e for e in low_group if _in_stratum(e.purchasing_household_count, lo, hi)]
        s_high = [e for e in high_group if _in_stratum(e.purchasing_household_count, lo, hi)]
        low_s_stats = _summarize_group(s_low)
        high_s_stats = _summarize_group(s_high)
        sparse_flag = (len(s_low) < 30) or (len(s_high) < 30)
        strata_results[label] = {
            "at_or_below_median": low_s_stats,
            "above_median": high_s_stats,
            "sparse_stratum_lt_30_skus": sparse_flag,
            "buyer_weighted_diff_low_minus_high": (
                round(
                    low_s_stats["buyer_weighted_unbuffered_share"]
                    - high_s_stats["buyer_weighted_unbuffered_share"],
                    6,
                )
                if low_s_stats["buyer_weighted_unbuffered_share"] is not None
                and high_s_stats["buyer_weighted_unbuffered_share"] is not None
                else None
            ),
        }
        _append_csv_row("buyer_stratum", label, "at_or_below_median", low_s_stats)
        _append_csv_row("buyer_stratum", label, "above_median", high_s_stats)

    # Exact buyer-count comparison on common support (k where BOTH groups have >= 1 SKU)
    low_by_k: dict[int, list[ProductScreeningEntry]] = {}
    high_by_k: dict[int, list[ProductScreeningEntry]] = {}
    for e in low_group:
        low_by_k.setdefault(e.purchasing_household_count, []).append(e)
    for e in high_group:
        high_by_k.setdefault(e.purchasing_household_count, []).append(e)

    common_ks = sorted(set(low_by_k.keys()) & set(high_by_k.keys()))
    exact_k_rows: list[dict[str, Any]] = []
    pooled_common_rel_total = 0
    pooled_common_sku_total = 0

    for k in common_ks:
        l_list = low_by_k[k]
        h_list = high_by_k[k]
        l_stats = _summarize_group(l_list)
        h_stats = _summarize_group(h_list)
        pooled_rel_k = l_stats["total_buyer_relationships"] + h_stats["total_buyer_relationships"]
        pooled_sku_k = l_stats["product_count"] + h_stats["product_count"]
        pooled_common_rel_total += pooled_rel_k
        pooled_common_sku_total += pooled_sku_k
        exact_k_rows.append(
            {
                "exact_buyer_count": k,
                "low_product_count": l_stats["product_count"],
                "high_product_count": h_stats["product_count"],
                "low_buyer_relationships": l_stats["total_buyer_relationships"],
                "high_buyer_relationships": h_stats["total_buyer_relationships"],
                "low_buyer_weighted_unbuffered_share": l_stats["buyer_weighted_unbuffered_share"],
                "high_buyer_weighted_unbuffered_share": h_stats["buyer_weighted_unbuffered_share"],
                "diff_low_minus_high": round(
                    l_stats["buyer_weighted_unbuffered_share"]
                    - h_stats["buyer_weighted_unbuffered_share"],
                    6,
                ),
                "sparse_cell_min_n_lt_20": min(l_stats["product_count"], h_stats["product_count"]) < 20,
            }
        )

    # Transparent direct standardization over exact buyer counts with robust common support
    # (1) All common-support exact buyer counts k (both groups >= 1 SKU)
    # (2) Well-supported exact buyer counts k (both groups >= 20 SKUs)
    def _direct_standardize(min_skus_per_group: int) -> dict[str, Any]:
        eligible = [
            row
            for row in exact_k_rows
            if row["low_product_count"] >= min_skus_per_group
            and row["high_product_count"] >= min_skus_per_group
        ]
        if not eligible:
            return {"eligible_exact_k_values": [], "standardized_low": None, "standardized_high": None}
        # Weight each exact k by pooled buyer relationships across both groups on eligible support
        total_w_rel = sum(r["low_buyer_relationships"] + r["high_buyer_relationships"] for r in eligible)
        total_w_sku = sum(r["low_product_count"] + r["high_product_count"] for r in eligible)
        std_low_rel = sum(
            (r["low_buyer_relationships"] + r["high_buyer_relationships"])
            * r["low_buyer_weighted_unbuffered_share"]
            for r in eligible
        ) / total_w_rel
        std_high_rel = sum(
            (r["low_buyer_relationships"] + r["high_buyer_relationships"])
            * r["high_buyer_weighted_unbuffered_share"]
            for r in eligible
        ) / total_w_rel
        std_low_sku = sum(
            (r["low_product_count"] + r["high_product_count"])
            * r["low_buyer_weighted_unbuffered_share"]
            for r in eligible
        ) / total_w_sku
        std_high_sku = sum(
            (r["low_product_count"] + r["high_product_count"])
            * r["high_buyer_weighted_unbuffered_share"]
            for r in eligible
        ) / total_w_sku
        return {
            "min_skus_per_group_rule": min_skus_per_group,
            "exact_k_count": len(eligible),
            "exact_k_min": eligible[0]["exact_buyer_count"],
            "exact_k_max": eligible[-1]["exact_buyer_count"],
            "covered_low_skus": sum(r["low_product_count"] for r in eligible),
            "covered_high_skus": sum(r["high_product_count"] for r in eligible),
            "covered_low_sku_share": round(sum(r["low_product_count"] for r in eligible) / len(low_group), 6),
            "covered_high_sku_share": round(sum(r["high_product_count"] for r in eligible) / len(high_group), 6),
            "covered_low_relationships": sum(r["low_buyer_relationships"] for r in eligible),
            "covered_high_relationships": sum(r["high_buyer_relationships"] for r in eligible),
            "relationship_weighted_standardized_low": round(std_low_rel, 6),
            "relationship_weighted_standardized_high": round(std_high_rel, 6),
            "relationship_weighted_diff_low_minus_high": round(std_low_rel - std_high_rel, 6),
            "sku_weighted_standardized_low": round(std_low_sku, 6),
            "sku_weighted_standardized_high": round(std_high_sku, 6),
            "sku_weighted_diff_low_minus_high": round(std_low_sku - std_high_sku, 6),
        }

    result = {
        "universe": universe_name,
        "granularity": granularity,
        "total_products": len(entries),
        "median_sales_threshold": round(median_threshold, 4),
        "ties_exactly_at_threshold": len(tied_at_threshold),
        "at_or_below_median_count": len(low_group),
        "at_or_below_median_share_of_universe": round(len(low_group) / len(entries), 6),
        "above_median_count": len(high_group),
        "above_median_share_of_universe": round(len(high_group) / len(entries), 6),
        "pooled": {
            "all_active": all_summary,
            "at_or_below_median": low_summary,
            "above_median": high_summary,
        },
        "buyer_count_strata": strata_results,
        "exact_buyer_count_common_support_head": exact_k_rows[:15],
        "exact_buyer_count_common_support_all_count": len(exact_k_rows),
        "standardized_comparisons": {
            "all_common_support_ge1_sku_each": _direct_standardize(1),
            "well_supported_ge20_skus_each": _direct_standardize(20),
        },
    }
    return result, csv_rows


def generate_comparison_figure(summary: dict[str, Any], out_path: Path) -> None:
    """Create a 2-panel comparison figure showing pooled vs. buyer-count stratified results."""
    sub_all = summary["analyses"]["all_active_sub_commodity"]
    strata = sub_all["buyer_count_strata"]
    pooled_low = sub_all["pooled"]["at_or_below_median"]
    pooled_high = sub_all["pooled"]["above_median"]

    fig, axes = plt.subplots(1, 2, figsize=(12.4, 4.8), dpi=140)

    # Panel 1: Pooled comparison across metrics
    metrics = [
        ("SKUs w/ >=1\nUnbuffered HH", "share_skus_with_ge1_unbuffered"),
        ("SKUs 100%\nUnbuffered", "share_skus_100pct_unbuffered"),
        ("Buyer-Weighted\nUnbuffered Share", "buyer_weighted_unbuffered_share"),
        ("SKUs w/ Exact\n1 Buyer", "share_skus_with_exact_1_buyer"),
        ("SKUs w/ >=1\nRepeat Buyer", "share_skus_with_ge1_repeat_buyer"),
    ]
    x = np.arange(len(metrics))
    width = 0.36
    low_vals = [pooled_low[k] * 100.0 for _, k in metrics]
    high_vals = [pooled_high[k] * 100.0 for _, k in metrics]

    b1 = axes[0].bar(
        x - width / 2,
        low_vals,
        width,
        label=f"<= Median ($10.98, n={pooled_low['product_count']:,})",
        color="#2B6CB0",
    )
    b2 = axes[0].bar(
        x + width / 2,
        high_vals,
        width,
        label=f"> Median ($10.98, n={pooled_high['product_count']:,})",
        color="#DD6B20",
    )
    for bars in (b1, b2):
        for bar in bars:
            h = bar.get_height()
            axes[0].text(
                bar.get_x() + bar.get_width() / 2,
                h + 1.2,
                f"{h:.1f}%",
                ha="center",
                va="bottom",
                fontsize=7.5,
            )
    axes[0].set_xticks(x)
    axes[0].set_xticklabels([m[0] for m in metrics], fontsize=8.2)
    axes[0].set_ylabel("Percentage (%)")
    axes[0].set_ylim(0, 95)
    axes[0].set_title("Pooled Active-SKU Comparison (sub_commodity)\nComposition Drives Unadjusted Differences")
    axes[0].grid(axis="y", alpha=0.25)
    axes[0].spines["top"].set_visible(False)
    axes[0].spines["right"].set_visible(False)
    axes[0].legend(loc="upper right", fontsize=8)

    # Panel 2: Buyer-weighted unbuffered share stratified by buyer count
    s_labels = ["1 buyer", "2-4 buyers", "5-19 buyers", ">=20 buyers\n(low n=8*)"]
    s_keys = ["1", "2-4", "5-19", ">=20"]
    xs = np.arange(len(s_keys))
    s_low_vals = [strata[k]["at_or_below_median"]["buyer_weighted_unbuffered_share"] * 100.0 for k in s_keys]
    s_high_vals = [strata[k]["above_median"]["buyer_weighted_unbuffered_share"] * 100.0 for k in s_keys]

    sb1 = axes[1].bar(xs - width / 2, s_low_vals, width, label="<= Median ($10.98)", color="#2B6CB0")
    sb2 = axes[1].bar(xs + width / 2, s_high_vals, width, label="> Median ($10.98)", color="#DD6B20")
    for idx, (bar_l, bar_h) in enumerate(zip(sb1, sb2)):
        k = s_keys[idx]
        nl = strata[k]["at_or_below_median"]["product_count"]
        nh = strata[k]["above_median"]["product_count"]
        axes[1].text(
            bar_l.get_x() + bar_l.get_width() / 2,
            bar_l.get_height() + 1.1,
            f"{bar_l.get_height():.1f}%\n(n={nl:,})",
            ha="center",
            va="bottom",
            fontsize=7.2,
        )
        axes[1].text(
            bar_h.get_x() + bar_h.get_width() / 2,
            bar_h.get_height() + 1.1,
            f"{bar_h.get_height():.1f}%\n(n={nh:,})",
            ha="center",
            va="bottom",
            fontsize=7.2,
        )
    axes[1].set_xticks(xs)
    axes[1].set_xticklabels(s_labels, fontsize=8.5)
    axes[1].set_ylabel("Buyer-Weighted Unbuffered Share (%)")
    axes[1].set_ylim(0, 68)
    sparse_ge20_n = strata[">=20"]["at_or_below_median"]["product_count"]
    sparse_ge20_rel = strata[">=20"]["at_or_below_median"]["total_buyer_relationships"]
    axes[1].set_title(
        "Buyer-Weighted Unbuffered Share by Buyer-Count Stratum\n"
        f"*Sparse Low-Sales >=20 Stratum (n={sparse_ge20_n} SKUs, {sparse_ge20_rel:,} Buyer Rel.)",
        fontsize=10.5,
    )
    axes[1].grid(axis="y", alpha=0.25)
    axes[1].spines["top"].set_visible(False)
    axes[1].spines["right"].set_visible(False)
    axes[1].legend(loc="upper right", fontsize=8)

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path)
    plt.close(fig)


def main() -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    print("Step 1/4: Loading cleaned Complete Journey dataset and building AssortmentGraph...")
    dataset = load_and_clean_data(RAW_DIR / "product.csv", RAW_DIR / "transaction_data.csv")
    graph = AssortmentGraph.from_cleaned_dataset(dataset)
    screener = ProductScreener(graph)

    print("Step 2/4: Screening active SKUs under sub_commodity and commodity granularities...")
    all_sub_entries, all_sub_meta = screener.screen_products(
        granularity="sub_commodity",
        include_unbuffered=True,
        include_zero_degree=False,
        sort_by="product_id",
        descending=False,
    )
    all_comm_entries, _ = screener.screen_products(
        granularity="commodity",
        include_unbuffered=True,
        include_zero_degree=False,
        sort_by="product_id",
        descending=False,
    )

    pos_sub_entries = [e for e in all_sub_entries if e.activity_status == "active_positive_sales"]
    pos_comm_entries = [e for e in all_comm_entries if e.activity_status == "active_positive_sales"]
    zero_sales_entries = [e for e in all_sub_entries if e.activity_status == "active_zero_sales"]

    print("Step 3/4: Computing comparison groups, buyer-count strata, and standardized metrics...")
    analyses: dict[str, Any] = {}
    all_csv_rows: list[dict[str, Any]] = []

    for key, entries, u_name, gran in (
        ("all_active_sub_commodity", all_sub_entries, "all_active", "sub_commodity"),
        ("all_active_commodity", all_comm_entries, "all_active", "commodity"),
        ("positive_sales_sub_commodity", pos_sub_entries, "active_positive_sales_only", "sub_commodity"),
        ("positive_sales_commodity", pos_comm_entries, "active_positive_sales_only", "commodity"),
    ):
        res, rows = analyze_universe(entries, universe_name=u_name, granularity=gran)
        analyses[key] = res
        all_csv_rows.extend(rows)

    # Verify illustrative SKU profiles and deterministic top-contrast positive-sales low-sales tables
    sub_by_id = {e.product_id: e for e in all_sub_entries}
    comm_by_id = {e.product_id: e for e in all_comm_entries}

    illustrative_profiles: list[dict[str, Any]] = []
    for pid in ILLUSTRATIVE_PIDS:
        es = sub_by_id[pid]
        ec = comm_by_id[pid]
        illustrative_profiles.append(
            {
                "product_id": pid,
                "department": es.department,
                "commodity": es.commodity,
                "sub_commodity": es.sub_commodity,
                "activity_status": es.activity_status,
                "total_sales_value": round(es.total_sales_value, 2),
                "sales_rank": es.sales_rank,
                "purchasing_household_count": es.purchasing_household_count,
                "exposure_rank": es.exposure_rank,
                "rank_gap_exposure_minus_sales": es.rank_gap_exposure_minus_sales,
                "repeat_household_count": es.repeat_household_count,
                "repeat_household_share": round(es.repeat_household_share, 6),
                "sub_commodity_unbuffered_count": es.unbuffered_household_count,
                "sub_commodity_unbuffered_share": round(es.unbuffered_household_share or 0.0, 6),
                "commodity_unbuffered_count": ec.unbuffered_household_count,
                "commodity_unbuffered_share": round(ec.unbuffered_household_share or 0.0, 6),
            }
        )

    # Deterministic reproducible low-sales positive-merchandise selection rules:
    # Rule A: Top 5 active_positive_sales SKUs <= $10.98 with >= 10 buyers and 100% unbuffered (by buyers desc, pid asc)
    # Rule B: Top 5 active_positive_sales SKUs <= $10.98 with >= 10 buyers and 0% unbuffered (by buyers desc, pid asc)
    median_all_active = analyses["all_active_sub_commodity"]["median_sales_threshold"]
    pos_low_ge10 = [
        e
        for e in pos_sub_entries
        if e.total_sales_value <= median_all_active and e.purchasing_household_count >= 10
    ]
    top_100pct_unbuf = sorted(
        [e for e in pos_low_ge10 if e.unbuffered_household_count == e.purchasing_household_count],
        key=lambda e: (-e.purchasing_household_count, -e.repeat_household_count, e.product_id),
    )[:5]
    top_0pct_unbuf = sorted(
        [e for e in pos_low_ge10 if e.unbuffered_household_count == 0],
        key=lambda e: (-e.purchasing_household_count, -e.repeat_household_count, e.product_id),
    )[:5]

    def _compact_sku(e: ProductScreeningEntry) -> dict[str, Any]:
        return {
            "product_id": e.product_id,
            "department": e.department,
            "commodity": e.commodity,
            "sub_commodity": e.sub_commodity,
            "total_sales_value": round(e.total_sales_value, 2),
            "purchasing_household_count": e.purchasing_household_count,
            "repeat_household_count": e.repeat_household_count,
            "repeat_household_share": round(e.repeat_household_share, 4),
            "unbuffered_household_count": e.unbuffered_household_count,
            "unbuffered_household_share": round(e.unbuffered_household_share or 0.0, 4),
            "sales_rank": e.sales_rank,
            "exposure_rank": e.exposure_rank,
            "rank_gap_exposure_minus_sales": e.rank_gap_exposure_minus_sales,
        }

    # Check exact details of the sparse >=20-buyer low-sales stratum
    sparse_ge20_low_all = [
        _compact_sku(e)
        for e in sorted(
            [
                e
                for e in all_sub_entries
                if e.total_sales_value <= median_all_active and e.purchasing_household_count >= 20
            ],
            key=lambda e: (-e.purchasing_household_count, e.product_id),
        )
    ]

    summary: dict[str, Any] = {
        "environment": {
            "python_version": sys.version.split()[0],
            "pandas_version": pd.__version__,
            "numpy_version": np.__version__,
            "platform": platform.platform(),
        },
        "dataset_active_universe": {
            "total_catalog_skus": graph.catalog_product_count,
            "active_skus": len(all_sub_entries),
            "active_positive_sales_skus": len(pos_sub_entries),
            "active_zero_sales_skus": len(zero_sales_entries),
            "zero_degree_catalog_skus": graph.zero_degree_product_count,
            "active_universe_metadata": all_sub_meta,
        },
        "analyses": analyses,
        "sparse_ge20_low_sales_all_active_skus": sparse_ge20_low_all,
        "illustrative_sku_profiles": illustrative_profiles,
        "deterministic_contrast_examples_sub_commodity": {
            "selection_rule_100pct_unbuffered": (
                "Top 5 active_positive_sales SKUs with total_sales_value <= $10.98, "
                "purchasing_household_count >= 10, and unbuffered_household_count == purchasing_household_count, "
                "sorted by (-purchasing_household_count, -repeat_household_count, product_id)."
            ),
            "top_5_100pct_unbuffered": [_compact_sku(e) for e in top_100pct_unbuf],
            "selection_rule_0pct_unbuffered": (
                "Top 5 active_positive_sales SKUs with total_sales_value <= $10.98, "
                "purchasing_household_count >= 10, and unbuffered_household_count == 0, "
                "sorted by (-purchasing_household_count, -repeat_household_count, product_id)."
            ),
            "top_5_0pct_unbuffered": [_compact_sku(e) for e in top_0pct_unbuf],
        },
    }

    print("Step 4/4: Writing CSV, JSON, and comparison figure...")
    csv_path = REPORTS_DIR / "screening_comparison.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(all_csv_rows[0].keys()))
        writer.writeheader()
        writer.writerows(all_csv_rows)

    json_path = REPORTS_DIR / "screening_comparison.json"
    with json_path.open("w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    fig_path = FIGURES_DIR / "screening_comparison_stratified.png"
    generate_comparison_figure(summary, fig_path)

    sub_all = analyses["all_active_sub_commodity"]
    sub_pos = analyses["positive_sales_sub_commodity"]
    print(f"Saved: {csv_path} ({len(all_csv_rows)} rows)")
    print(f"Saved: {json_path}")
    print(f"Saved: {fig_path}")
    print("\n--- Summary Check (all_active, sub_commodity) ---")
    print(
        f"Median=${sub_all['median_sales_threshold']:.2f} (ties={sub_all['ties_exactly_at_threshold']}): "
        f"low={sub_all['at_or_below_median_count']:,} ({sub_all['at_or_below_median_share_of_universe']*100:.2f}%), "
        f"high={sub_all['above_median_count']:,} ({sub_all['above_median_share_of_universe']*100:.2f}%)"
    )
    for grp in ("at_or_below_median", "above_median"):
        s = sub_all["pooled"][grp]
        print(
            f"  {grp}: ge1_unbuf={s['share_skus_with_ge1_unbuffered']*100:.2f}%, "
            f"100pct_unbuf={s['share_skus_100pct_unbuffered']*100:.2f}%, "
            f"buyer_wtd={s['buyer_weighted_unbuffered_share']*100:.2f}%, "
            f"mean_sku={s['mean_product_unbuffered_share']*100:.2f}%, "
            f"med_buyers={s['median_purchasing_households']}, "
            f"1_buyer={s['share_skus_with_exact_1_buyer']*100:.2f}%, "
            f"ge1_rep={s['share_skus_with_ge1_repeat_buyer']*100:.2f}%"
        )
    print("\n--- Buyer-Count Strata (all_active, sub_commodity) ---")
    for label, _, _ in STRATA_DEFS:
        st = sub_all["buyer_count_strata"][label]
        lo_s = st["at_or_below_median"]
        hi_s = st["above_median"]
        print(
            f"  {label:>4}: low={lo_s['buyer_weighted_unbuffered_share']*100:.2f}% "
            f"(n={lo_s['product_count']:,}, rel={lo_s['total_buyer_relationships']:,}) | "
            f"high={hi_s['buyer_weighted_unbuffered_share']*100:.2f}% "
            f"(n={hi_s['product_count']:,}, rel={hi_s['total_buyer_relationships']:,})"
        )
    print("\n--- Positive-Sales-Only Sensitivity (sub_commodity) ---")
    print(
        f"Median=${sub_pos['median_sales_threshold']:.2f} (ties={sub_pos['ties_exactly_at_threshold']}): "
        f"low={sub_pos['at_or_below_median_count']:,}, high={sub_pos['above_median_count']:,}"
    )
    for label, _, _ in STRATA_DEFS:
        st = sub_pos["buyer_count_strata"][label]
        lo_s = st["at_or_below_median"]
        hi_s = st["above_median"]
        print(
            f"  {label:>4}: low={lo_s['buyer_weighted_unbuffered_share']*100:.2f}% "
            f"(n={lo_s['product_count']:,}, rel={lo_s['total_buyer_relationships']:,}) | "
            f"high={hi_s['buyer_weighted_unbuffered_share']*100:.2f}% "
            f"(n={hi_s['product_count']:,}, rel={hi_s['total_buyer_relationships']:,})"
        )


if __name__ == "__main__":
    main()
