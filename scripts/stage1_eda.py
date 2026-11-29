"""Reproducible Stage 1 dataset profiling and exploratory data analysis script.

Inspects raw datasets in data/raw/ without modifying them, computes descriptive,
data-quality, behavioral, and bipartite-graph statistics, saves structured summary
outputs to reports/eda_summary.json, and generates diagnostic figures in
reports/figures/.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


ROOT_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT_DIR / "data" / "raw"
REPORTS_DIR = ROOT_DIR / "reports"
FIGURES_DIR = REPORTS_DIR / "figures"

SENTINEL_STRINGS = {
    "",
    "NO COMMODITY DESCRIPTION",
    "NO SUBCOMMODITY DESCRIPTION",
    "NONE",
    "NULL",
    "N/A",
    "NA",
    "UNKNOWN",
}


def summarize_series_quantiles(s: pd.Series) -> dict[str, float]:
    """Return standard descriptive statistics and quantiles for a numeric Series."""
    if len(s) == 0:
        return {}
    q = s.quantile([0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99, 1.0])
    return {
        "count": int(s.count()),
        "mean": float(s.mean()),
        "std": float(s.std(ddof=1)) if len(s) > 1 else 0.0,
        "min": float(q.loc[0.0]),
        "p10": float(q.loc[0.1]),
        "p25": float(q.loc[0.25]),
        "median": float(q.loc[0.5]),
        "p75": float(q.loc[0.75]),
        "p90": float(q.loc[0.9]),
        "p95": float(q.loc[0.95]),
        "p99": float(q.loc[0.99]),
        "max": float(q.loc[1.0]),
    }


def inspect_dataframe(df: pd.DataFrame, path: Path) -> dict[str, Any]:
    """Produce schema, missingness, whitespace/sentinel, and duplicate diagnostics."""
    col_info: list[dict[str, Any]] = []
    for col in df.columns:
        ser = df[col]
        info: dict[str, Any] = {
            "column": col,
            "dtype": str(ser.dtype),
            "null_count": int(ser.isna().sum()),
            "null_pct": float(ser.isna().mean() * 100.0),
            "n_unique": int(ser.nunique(dropna=True)),
        }
        if ser.dtype == "object":
            non_null = ser.dropna().astype(str)
            stripped = non_null.str.strip()
            ws_only = int((stripped == "").sum())
            has_edge_ws = int((non_null != stripped).sum())
            upper_stripped = stripped.str.upper()
            sentinel_counts = {
                val: int((upper_stripped == val).sum())
                for val in sorted(SENTINEL_STRINGS)
                if val != "" and int((upper_stripped == val).sum()) > 0
            }
            info["whitespace_only_count"] = ws_only
            info["leading_or_trailing_ws_count"] = has_edge_ws
            info["sentinel_value_counts"] = sentinel_counts
        else:
            info["min"] = float(ser.min()) if ser.notna().any() else None
            info["max"] = float(ser.max()) if ser.notna().any() else None
        col_info.append(info)

    return {
        "file_name": path.name,
        "file_size_bytes": int(path.stat().st_size),
        "file_size_mb": round(path.stat().st_size / (1024 * 1024), 3),
        "n_rows": int(len(df)),
        "n_cols": int(df.shape[1]),
        "exact_duplicate_rows": int(df.duplicated().sum()),
        "columns": col_info,
    }


def main() -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    product_path = RAW_DIR / "product.csv"
    trans_path = RAW_DIR / "transaction_data.csv"

    print("Loading raw CSV files...")
    products = pd.read_csv(product_path)
    trans = pd.read_csv(trans_path)

    summary: dict[str, Any] = {}

    # ------------------------------------------------------------------
    # 1. Dataset Inspection & Data Quality
    # ------------------------------------------------------------------
    print("Running dataset inspection...")
    summary["inspection"] = {
        "product": inspect_dataframe(products, product_path),
        "transaction_data": inspect_dataframe(trans, trans_path),
    }

    # Key & referential integrity checks
    prod_ids = set(products["PRODUCT_ID"].dropna().unique())
    trans_prod_ids = set(trans["PRODUCT_ID"].dropna().unique())
    orphan_prod_ids = trans_prod_ids - prod_ids
    unpurchased_prod_ids = prod_ids - trans_prod_ids

    # Check uniqueness of keys in transaction_data
    dup_basket_prod = int(trans.duplicated(subset=["BASKET_ID", "PRODUCT_ID"]).sum())
    dup_hh_basket_prod = int(
        trans.duplicated(subset=["household_key", "BASKET_ID", "PRODUCT_ID"]).sum()
    )

    # Check consistency of BASKET_ID -> household_key, DAY, WEEK_NO, STORE_ID
    basket_hh_nunique = trans.groupby("BASKET_ID")["household_key"].nunique()
    basket_day_nunique = trans.groupby("BASKET_ID")["DAY"].nunique()
    basket_store_nunique = trans.groupby("BASKET_ID")["STORE_ID"].nunique()

    # Invalid / anomalous values in transaction_data
    qty_zero = int((trans["QUANTITY"] == 0).sum())
    qty_neg = int((trans["QUANTITY"] < 0).sum())
    sales_zero = int((trans["SALES_VALUE"] == 0).sum())
    sales_neg = int((trans["SALES_VALUE"] < 0).sum())
    qty_zero_sales_pos = int(((trans["QUANTITY"] == 0) & (trans["SALES_VALUE"] > 0)).sum())
    qty_pos_sales_zero = int(((trans["QUANTITY"] > 0) & (trans["SALES_VALUE"] == 0)).sum())
    qty_pos_sales_neg = int(((trans["QUANTITY"] > 0) & (trans["SALES_VALUE"] < 0)).sum())
    retail_disc_pos = int((trans["RETAIL_DISC"] > 0).sum())
    coupon_disc_pos = int((trans["COUPON_DISC"] > 0).sum())
    coupon_match_pos = int((trans["COUPON_MATCH_DISC"] > 0).sum())

    hh_nonpos = int((trans["household_key"] <= 0).sum())
    prod_nonpos_trans = int((trans["PRODUCT_ID"] <= 0).sum())
    prod_nonpos_cat = int((products["PRODUCT_ID"] <= 0).sum())
    prod_id_dups = int(products["PRODUCT_ID"].duplicated().sum())

    # TRANS_TIME format check (HHMM: 0..2359 and MM < 60)
    tt_hours = trans["TRANS_TIME"] // 100
    tt_mins = trans["TRANS_TIME"] % 100
    invalid_trans_time = int(
        ((trans["TRANS_TIME"] < 0) | (tt_hours > 23) | (tt_mins > 59)).sum()
    )

    # DAY vs WEEK_NO consistency (dunnhumby Week 1 = DAY 1..5, then 7-day weeks; Week 102 = DAY 706..711)
    expected_week = ((trans["DAY"] + 1) // 7) + 1
    day_week_mismatch = int((trans["WEEK_NO"] != expected_week).sum())
    tiny_pos_sales_rows = int(((trans["SALES_VALUE"] > 0) & (trans["SALES_VALUE"] < 0.01)).sum())

    # Inspect extreme QUANTITY records by commodity
    merged = trans.merge(
        products[
            [
                "PRODUCT_ID",
                "DEPARTMENT",
                "BRAND",
                "COMMODITY_DESC",
                "SUB_COMMODITY_DESC",
                "CURR_SIZE_OF_PRODUCT",
            ]
        ],
        on="PRODUCT_ID",
        how="left",
    )

    high_qty_rows = merged[merged["QUANTITY"] > 100]
    high_qty_by_comm = (
        high_qty_rows["COMMODITY_DESC"]
        .value_counts()
        .head(10)
        .to_dict()
    )
    qty_zero_by_comm = (
        merged[merged["QUANTITY"] == 0]["COMMODITY_DESC"]
        .value_counts()
        .head(10)
        .to_dict()
    )
    sales_zero_by_comm = (
        merged[merged["SALES_VALUE"] == 0]["COMMODITY_DESC"]
        .value_counts()
        .head(10)
        .to_dict()
    )

    # Product catalog quality diagnostics
    dept_stripped = products["DEPARTMENT"].fillna("").astype(str).str.strip()
    comm_stripped = products["COMMODITY_DESC"].fillna("").astype(str).str.strip()
    subcomm_stripped = products["SUB_COMMODITY_DESC"].fillna("").astype(str).str.strip()
    brand_stripped = products["BRAND"].fillna("").astype(str).str.strip()
    size_stripped = products["CURR_SIZE_OF_PRODUCT"].fillna("").astype(str).str.strip()

    unknown_dept_mask = dept_stripped.isin(["", "NONE"])
    unknown_comm_mask = comm_stripped.isin(["", "NO COMMODITY DESCRIPTION", "UNKNOWN"])
    unknown_subcomm_mask = subcomm_stripped.isin(["", "NO SUBCOMMODITY DESCRIPTION", "UNKNOWN"])
    blank_size_mask = size_stripped == ""

    # How many transactions hit those unknown-category products?
    m_dept = merged["DEPARTMENT"].fillna("").astype(str).str.strip()
    m_comm = merged["COMMODITY_DESC"].fillna("").astype(str).str.strip()
    m_subcomm = merged["SUB_COMMODITY_DESC"].fillna("").astype(str).str.strip()

    summary["data_quality"] = {
        "product_id_duplicates_in_catalog": prod_id_dups,
        "orphan_product_ids_in_transactions": len(orphan_prod_ids),
        "unpurchased_catalog_products": len(unpurchased_prod_ids),
        "unpurchased_catalog_pct": round(len(unpurchased_prod_ids) / len(prod_ids) * 100.0, 2),
        "duplicate_basket_product_rows": dup_basket_prod,
        "duplicate_hh_basket_product_rows": dup_hh_basket_prod,
        "baskets_with_multiple_households": int((basket_hh_nunique > 1).sum()),
        "baskets_with_multiple_days": int((basket_day_nunique > 1).sum()),
        "baskets_with_multiple_stores": int((basket_store_nunique > 1).sum()),
        "quantity_zero_rows": qty_zero,
        "quantity_negative_rows": qty_neg,
        "sales_value_zero_rows": sales_zero,
        "sales_value_negative_rows": sales_neg,
        "qty_zero_and_sales_pos_rows": qty_zero_sales_pos,
        "qty_pos_and_sales_zero_rows": qty_pos_sales_zero,
        "qty_pos_and_sales_neg_rows": qty_pos_sales_neg,
        "retail_disc_positive_rows": retail_disc_pos,
        "coupon_disc_positive_rows": coupon_disc_pos,
        "coupon_match_disc_positive_rows": coupon_match_pos,
        "nonpositive_household_keys": hh_nonpos,
        "nonpositive_product_ids_trans": prod_nonpos_trans,
        "nonpositive_product_ids_catalog": prod_nonpos_cat,
        "invalid_trans_time_rows": invalid_trans_time,
        "day_week_mismatch_rows_offset_formula": day_week_mismatch,
        "tiny_positive_sales_lt_0_01_rows": tiny_pos_sales_rows,
        "high_quantity_gt_100_rows": int(len(high_qty_rows)),
        "high_quantity_gt_100_top_commodities": high_qty_by_comm,
        "qty_zero_top_commodities": qty_zero_by_comm,
        "sales_zero_top_commodities": sales_zero_by_comm,
        "catalog_unknown_or_blank_department": int(unknown_dept_mask.sum()),
        "catalog_unknown_or_blank_commodity": int(unknown_comm_mask.sum()),
        "catalog_unknown_or_blank_subcommodity": int(unknown_subcomm_mask.sum()),
        "catalog_blank_size": int(blank_size_mask.sum()),
        "catalog_brand_counts": brand_stripped.value_counts().to_dict(),
        "trans_unknown_or_blank_department": int(m_dept.isin(["", "NONE"]).sum()),
        "trans_unknown_or_blank_commodity": int(
            m_comm.isin(["", "NO COMMODITY DESCRIPTION", "UNKNOWN"]).sum()
        ),
        "trans_unknown_or_blank_subcommodity": int(
            m_subcomm.isin(["", "NO SUBCOMMODITY DESCRIPTION", "UNKNOWN"]).sum()
        ),
        "fuel_or_coupon_misc_rows": {
            "COUPON/MISC ITEMS": int((m_comm == "COUPON/MISC ITEMS").sum()),
            "GASOLINE-REG UNLEADED": int((m_comm == "GASOLINE-REG UNLEADED").sum()),
            "FUEL_DEPARTMENT": int((m_dept == "FUEL").sum()),
            "KIOSK-GAS_DEPARTMENT": int((m_dept == "KIOSK-GAS").sum()),
            "MISC_TRANS_DEPARTMENT": int((m_dept == "MISC. TRANS.").sum()),
        },
        "day_min": int(trans["DAY"].min()),
        "day_max": int(trans["DAY"].max()),
        "week_min": int(trans["WEEK_NO"].min()),
        "week_max": int(trans["WEEK_NO"].max()),
        "trans_time_min": int(trans["TRANS_TIME"].min()),
        "trans_time_max": int(trans["TRANS_TIME"].max()),
    }

    # ------------------------------------------------------------------
    # 2. Transaction Characteristics (Full Raw vs Positive-Quantity View)
    # ------------------------------------------------------------------
    print("Computing transaction characteristics...")
    n_households = int(trans["household_key"].nunique())
    n_products_trans = int(trans["PRODUCT_ID"].nunique())
    n_products_catalog = int(products["PRODUCT_ID"].nunique())
    n_baskets = int(trans["BASKET_ID"].nunique())
    n_stores = int(trans["STORE_ID"].nunique())

    n_depts_cat = int(dept_stripped.nunique())
    n_comms_cat = int(comm_stripped.nunique())
    n_subcomms_cat = int(subcomm_stripped.nunique())
    n_depts_trans = int(m_dept.nunique())
    n_comms_trans = int(m_comm.nunique())
    n_subcomms_trans = int(m_subcomm.nunique())

    hh_tx_counts = trans.groupby("household_key").size()
    hh_basket_counts = trans.groupby("household_key")["BASKET_ID"].nunique()
    hh_spend = trans.groupby("household_key")["SALES_VALUE"].sum()
    hh_qty = trans.groupby("household_key")["QUANTITY"].sum()
    hh_weeks = trans.groupby("household_key")["WEEK_NO"].nunique()

    prod_tx_counts = trans.groupby("PRODUCT_ID").size()
    prod_basket_counts = trans.groupby("PRODUCT_ID")["BASKET_ID"].nunique()
    prod_hh_counts = trans.groupby("PRODUCT_ID")["household_key"].nunique()
    prod_spend = trans.groupby("PRODUCT_ID")["SALES_VALUE"].sum()
    prod_qty = trans.groupby("PRODUCT_ID")["QUANTITY"].sum()

    # Sales & transaction concentration (Pareto)
    sorted_prod_spend = prod_spend.sort_values(ascending=False)
    total_spend = float(sorted_prod_spend.sum())
    sorted_prod_tx = prod_tx_counts.sort_values(ascending=False)
    total_tx = int(len(trans))

    concentration: dict[str, dict[str, float]] = {}
    for pct in [1, 5, 10, 20, 50]:
        k = max(1, int(round(len(sorted_prod_spend) * pct / 100.0)))
        concentration[f"top_{pct}pct"] = {
            "n_products": k,
            "share_of_sales_pct": round(float(sorted_prod_spend.iloc[:k].sum()) / total_spend * 100.0, 2),
            "share_of_transactions_pct": round(float(sorted_prod_tx.iloc[:k].sum()) / total_tx * 100.0, 2),
        }

    # Weekly temporal patterns
    weekly = trans.groupby("WEEK_NO").agg(
        transactions=("PRODUCT_ID", "size"),
        baskets=("BASKET_ID", "nunique"),
        active_households=("household_key", "nunique"),
        sales_value=("SALES_VALUE", "sum"),
    )

    summary["transactions"] = {
        "total_rows": total_tx,
        "unique_households": n_households,
        "unique_products_in_transactions": n_products_trans,
        "unique_products_in_catalog": n_products_catalog,
        "unique_baskets": n_baskets,
        "unique_stores": n_stores,
        "categories_catalog": {
            "departments": n_depts_cat,
            "commodities": n_comms_cat,
            "sub_commodities": n_subcomms_cat,
        },
        "categories_purchased": {
            "departments": n_depts_trans,
            "commodities": n_comms_trans,
            "sub_commodities": n_subcomms_trans,
        },
        "total_sales_value": round(total_spend, 2),
        "quantity_distribution_raw": summarize_series_quantiles(trans["QUANTITY"]),
        "sales_value_distribution_raw": summarize_series_quantiles(trans["SALES_VALUE"]),
        "quantity_distribution_positive": summarize_series_quantiles(
            trans.loc[trans["QUANTITY"] > 0, "QUANTITY"]
        ),
        "sales_value_distribution_positive": summarize_series_quantiles(
            trans.loc[trans["SALES_VALUE"] > 0, "SALES_VALUE"]
        ),
        "household_tx_count": summarize_series_quantiles(hh_tx_counts),
        "household_basket_count": summarize_series_quantiles(hh_basket_counts),
        "household_total_spend": summarize_series_quantiles(hh_spend),
        "household_active_weeks": summarize_series_quantiles(hh_weeks),
        "product_tx_count": summarize_series_quantiles(prod_tx_counts),
        "product_basket_count": summarize_series_quantiles(prod_basket_counts),
        "product_total_spend": summarize_series_quantiles(prod_spend),
        "product_concentration": concentration,
        "weekly_summary": {
            "n_weeks": int(len(weekly)),
            "transactions_per_week": summarize_series_quantiles(weekly["transactions"]),
            "active_households_per_week": summarize_series_quantiles(weekly["active_households"]),
            "sales_per_week": summarize_series_quantiles(weekly["sales_value"]),
            "early_weeks_1_to_10_avg_hh": round(float(weekly.loc[1:10, "active_households"].mean()), 1),
            "mid_weeks_20_to_90_avg_hh": round(float(weekly.loc[20:90, "active_households"].mean()), 1),
            "week_1_active_hh": int(weekly.loc[1, "active_households"]),
            "week_102_active_hh": int(weekly.loc[102, "active_households"]),
        },
    }

    # ------------------------------------------------------------------
    # 3. Household Purchasing Behavior & Within-Category Multi-Product History
    # ------------------------------------------------------------------
    print("Analyzing household purchasing behavior...")
    hh_distinct_prods = trans.groupby("household_key")["PRODUCT_ID"].nunique()
    hh_distinct_depts = merged.assign(_d=m_dept).groupby("household_key")["_d"].nunique()
    hh_distinct_comms = merged.assign(_c=m_comm).groupby("household_key")["_c"].nunique()
    hh_distinct_subcomms = merged.assign(_s=m_subcomm).groupby("household_key")["_s"].nunique()

    # Build household-product edge table (all rows vs positive-quantity rows)
    edges_raw = (
        trans.groupby(["household_key", "PRODUCT_ID"], as_index=False)
        .agg(
            tx_count=("BASKET_ID", "size"),
            basket_count=("BASKET_ID", "nunique"),
            total_qty=("QUANTITY", "sum"),
            total_sales=("SALES_VALUE", "sum"),
        )
    )

    pos_trans = trans[trans["QUANTITY"] > 0]
    edges_pos = (
        pos_trans.groupby(["household_key", "PRODUCT_ID"], as_index=False)
        .agg(
            tx_count=("BASKET_ID", "size"),
            basket_count=("BASKET_ID", "nunique"),
            total_qty=("QUANTITY", "sum"),
            total_sales=("SALES_VALUE", "sum"),
        )
    )

    # Check difference between tx_count and basket_count on edges
    edges_tx_ne_basket = int((edges_raw["tx_count"] != edges_raw["basket_count"]).sum())
    edges_pos_tx_ne_basket = int((edges_pos["tx_count"] != edges_pos["basket_count"]).sum())

    # Repeat purchase patterns (using positive-quantity basket_count and raw tx_count)
    repeat_share_edges_raw = float((edges_raw["tx_count"] >= 2).mean() * 100.0)
    repeat_share_edges_pos = float((edges_pos["basket_count"] >= 2).mean() * 100.0)
    hh_repeat_ratio = (
        edges_pos.assign(is_rep=edges_pos["basket_count"] >= 2)
        .groupby("household_key")["is_rep"]
        .mean()
    )
    # Household-level purchasing concentration: share of household baskets/rows in top-1 and top-10 products
    hh_top1_share = (
        edges_pos.groupby("household_key")["basket_count"].max()
        / edges_pos.groupby("household_key")["basket_count"].sum()
    )

    # Within-category multi-product purchasing history (on positive-quantity edges with clean category strings)
    prod_cat = products[["PRODUCT_ID", "DEPARTMENT", "COMMODITY_DESC", "SUB_COMMODITY_DESC"]].copy()
    for c in ["DEPARTMENT", "COMMODITY_DESC", "SUB_COMMODITY_DESC"]:
        prod_cat[c] = prod_cat[c].fillna("").astype(str).str.strip()

    edges_pos_cat = edges_pos.merge(prod_cat, on="PRODUCT_ID", how="left")

    # For each (household, commodity), count distinct products purchased
    hh_comm_nprod = (
        edges_pos_cat[edges_pos_cat["COMMODITY_DESC"].ne("") & edges_pos_cat["COMMODITY_DESC"].ne("NO COMMODITY DESCRIPTION")]
        .groupby(["household_key", "COMMODITY_DESC"])["PRODUCT_ID"]
        .nunique()
    )
    hh_subcomm_nprod = (
        edges_pos_cat[edges_pos_cat["SUB_COMMODITY_DESC"].ne("") & edges_pos_cat["SUB_COMMODITY_DESC"].ne("NO SUBCOMMODITY DESCRIPTION")]
        .groupby(["household_key", "SUB_COMMODITY_DESC"])["PRODUCT_ID"]
        .nunique()
    )

    # Edge-level: for each (household, product) edge, does household have >=1 OTHER product in same commodity/sub-commodity?
    edges_valid_comm = edges_pos_cat[
        ~edges_pos_cat["COMMODITY_DESC"].isin(["", "NO COMMODITY DESCRIPTION"])
    ].copy()
    comm_counts_per_hh = edges_valid_comm.groupby(["household_key", "COMMODITY_DESC"])["PRODUCT_ID"].transform("count")
    edge_has_comm_alt_pct = float((comm_counts_per_hh > 1).mean() * 100.0)

    edges_valid_subcomm = edges_pos_cat[
        ~edges_pos_cat["SUB_COMMODITY_DESC"].isin(["", "NO SUBCOMMODITY DESCRIPTION"])
    ].copy()
    subcomm_counts_per_hh = edges_valid_subcomm.groupby(["household_key", "SUB_COMMODITY_DESC"])["PRODUCT_ID"].transform("count")
    edge_has_subcomm_alt_pct = float((subcomm_counts_per_hh > 1).mean() * 100.0)

    summary["household_behavior"] = {
        "distinct_products_per_hh": summarize_series_quantiles(hh_distinct_prods),
        "distinct_departments_per_hh": summarize_series_quantiles(hh_distinct_depts),
        "distinct_commodities_per_hh": summarize_series_quantiles(hh_distinct_comms),
        "distinct_subcommodities_per_hh": summarize_series_quantiles(hh_distinct_subcomms),
        "repeat_edges_pct_raw_tx_ge2": round(repeat_share_edges_raw, 2),
        "repeat_edges_pct_pos_baskets_ge2": round(repeat_share_edges_pos, 2),
        "hh_fraction_of_products_repeated": summarize_series_quantiles(hh_repeat_ratio),
        "hh_top1_product_basket_share": summarize_series_quantiles(hh_top1_share),
        "hh_commodity_pairs_total": int(len(hh_comm_nprod)),
        "hh_commodity_pairs_with_2plus_products_pct": round(float((hh_comm_nprod >= 2).mean() * 100.0), 2),
        "hh_commodity_nprod_dist": summarize_series_quantiles(hh_comm_nprod),
        "hh_subcommodity_pairs_total": int(len(hh_subcomm_nprod)),
        "hh_subcommodity_pairs_with_2plus_products_pct": round(float((hh_subcomm_nprod >= 2).mean() * 100.0), 2),
        "hh_subcommodity_nprod_dist": summarize_series_quantiles(hh_subcomm_nprod),
        "edge_has_same_commodity_alt_pct": round(edge_has_comm_alt_pct, 2),
        "edge_has_same_subcommodity_alt_pct": round(edge_has_subcomm_alt_pct, 2),
    }

    # ------------------------------------------------------------------
    # 4. Product Characteristics & Low-Selling Product Exposure
    # ------------------------------------------------------------------
    print("Analyzing product characteristics...")
    prods_per_dept = prod_cat.groupby("DEPARTMENT")["PRODUCT_ID"].nunique()
    prods_per_comm = prod_cat.groupby("COMMODITY_DESC")["PRODUCT_ID"].nunique()
    prods_per_subcomm = prod_cat.groupby("SUB_COMMODITY_DESC")["PRODUCT_ID"].nunique()

    # Purchased products per category
    purchased_prod_cat = prod_cat[prod_cat["PRODUCT_ID"].isin(edges_pos["PRODUCT_ID"].unique())]
    purch_prods_per_comm = purchased_prod_cat.groupby("COMMODITY_DESC")["PRODUCT_ID"].nunique()
    purch_prods_per_subcomm = purchased_prod_cat.groupby("SUB_COMMODITY_DESC")["PRODUCT_ID"].nunique()

    # Product-level summary table on positive-quantity transactions
    prod_stats = (
        edges_pos.groupby("PRODUCT_ID", as_index=False)
        .agg(
            n_households=("household_key", "count"),
            total_baskets=("basket_count", "sum"),
            total_tx=("tx_count", "sum"),
            total_sales=("total_sales", "sum"),
            max_hh_baskets=("basket_count", "max"),
            n_repeat_hh=("basket_count", lambda s: int((s >= 2).sum())),
        )
        .merge(prod_cat, on="PRODUCT_ID", how="left")
    )

    # Identify low-selling products with high repeat purchase concentration (non-obvious insight!)
    bottom_50_sales_thresh = float(prod_stats["total_sales"].median())
    low_sales_prods = prod_stats[prod_stats["total_sales"] <= bottom_50_sales_thresh]
    low_sales_with_repeat = low_sales_prods[low_sales_prods["n_repeat_hh"] >= 1]
    low_sales_high_freq = low_sales_prods[low_sales_prods["max_hh_baskets"] >= 5]

    top_depts = (
        merged.assign(_d=m_dept)
        .groupby("_d")
        .agg(
            transactions=("PRODUCT_ID", "size"),
            unique_products=("PRODUCT_ID", "nunique"),
            sales_value=("SALES_VALUE", "sum"),
        )
        .sort_values("transactions", ascending=False)
        .head(10)
    )

    summary["product_characteristics"] = {
        "distinct_hh_per_product_raw": summarize_series_quantiles(prod_hh_counts),
        "distinct_hh_per_product_pos": summarize_series_quantiles(prod_stats["n_households"]),
        "products_bought_by_1_hh_count": int((prod_stats["n_households"] == 1).sum()),
        "products_bought_by_1_hh_pct": round(float((prod_stats["n_households"] == 1).mean() * 100.0), 2),
        "products_bought_by_le5_hh_pct": round(float((prod_stats["n_households"] <= 5).mean() * 100.0), 2),
        "products_bought_by_le10_hh_pct": round(float((prod_stats["n_households"] <= 10).mean() * 100.0), 2),
        "products_with_tx_eq1_pct": round(float((prod_stats["total_tx"] == 1).mean() * 100.0), 2),
        "products_per_dept_catalog": summarize_series_quantiles(prods_per_dept),
        "products_per_commodity_catalog": summarize_series_quantiles(prods_per_comm),
        "products_per_subcommodity_catalog": summarize_series_quantiles(prods_per_subcomm),
        "singleton_commodities_catalog": int((prods_per_comm == 1).sum()),
        "singleton_subcommodities_catalog": int((prods_per_subcomm == 1).sum()),
        "singleton_commodities_purchased": int((purch_prods_per_comm == 1).sum()),
        "singleton_subcommodities_purchased": int((purch_prods_per_subcomm == 1).sum()),
        "median_product_sales_pos": round(bottom_50_sales_thresh, 2),
        "low_sales_products_count": int(len(low_sales_prods)),
        "low_sales_products_with_repeat_hh_count": int(len(low_sales_with_repeat)),
        "low_sales_products_with_repeat_hh_pct": round(len(low_sales_with_repeat) / len(low_sales_prods) * 100.0, 2),
        "low_sales_products_with_hh_5plus_baskets_count": int(len(low_sales_high_freq)),
        "top_10_departments": top_depts.reset_index().rename(columns={"_d": "DEPARTMENT"}).to_dict(orient="records"),
    }

    # ------------------------------------------------------------------
    # 5. Graph-Oriented Exploratory Analysis
    # ------------------------------------------------------------------
    print("Computing bipartite graph statistics...")
    n_h_raw = int(edges_raw["household_key"].nunique())
    n_p_raw = int(edges_raw["PRODUCT_ID"].nunique())
    n_e_raw = int(len(edges_raw))
    density_raw = n_e_raw / (n_h_raw * n_p_raw)

    n_h_pos = int(edges_pos["household_key"].nunique())
    n_p_pos = int(edges_pos["PRODUCT_ID"].nunique())
    n_e_pos = int(len(edges_pos))
    density_pos = n_e_pos / (n_h_pos * n_p_pos)
    density_pos_full_catalog = n_e_pos / (n_h_pos * n_products_catalog)

    hh_deg_pos = edges_pos.groupby("household_key")["PRODUCT_ID"].count()
    prod_deg_pos = edges_pos.groupby("PRODUCT_ID")["household_key"].count()

    # Edge-weight distribution breakdown
    w_baskets = edges_pos["basket_count"]
    weight_buckets = {
        "w_eq_1": int((w_baskets == 1).sum()),
        "w_eq_1_pct": round(float((w_baskets == 1).mean() * 100.0), 2),
        "w_2_to_4": int(((w_baskets >= 2) & (w_baskets <= 4)).sum()),
        "w_2_to_4_pct": round(float(((w_baskets >= 2) & (w_baskets <= 4)).mean() * 100.0), 2),
        "w_5_to_9": int(((w_baskets >= 5) & (w_baskets <= 9)).sum()),
        "w_5_to_9_pct": round(float(((w_baskets >= 5) & (w_baskets <= 9)).mean() * 100.0), 2),
        "w_10_plus": int((w_baskets >= 10).sum()),
        "w_10_plus_pct": round(float((w_baskets >= 10).mean() * 100.0), 2),
    }

    # Product-level household exposure variation across sales deciles
    prod_stats["sales_decile"] = pd.qcut(prod_stats["total_sales"], q=10, labels=False, duplicates="drop") + 1
    decile_exposure = (
        prod_stats.groupby("sales_decile")
        .agg(
            n_products=("PRODUCT_ID", "count"),
            min_sales=("total_sales", "min"),
            max_sales=("total_sales", "max"),
            mean_hh=("n_households", "mean"),
            median_hh=("n_households", "median"),
            max_hh=("n_households", "max"),
            mean_baskets=("total_baskets", "mean"),
        )
        .reset_index()
    )

    summary["bipartite_graph"] = {
        "raw": {
            "n_households": n_h_raw,
            "n_products_purchased": n_p_raw,
            "n_edges": n_e_raw,
            "density": round(density_raw, 6),
            "sparsity_pct": round((1.0 - density_raw) * 100.0, 4),
            "edges_where_tx_ne_basket": edges_tx_ne_basket,
            "tx_to_edge_compression_ratio": round(total_tx / n_e_raw, 3),
            "edge_weight_tx_count": summarize_series_quantiles(edges_raw["tx_count"]),
            "edge_weight_basket_count": summarize_series_quantiles(edges_raw["basket_count"]),
        },
        "positive_quantity_cleaned": {
            "n_transactions": int(len(pos_trans)),
            "n_households": n_h_pos,
            "n_products_purchased": n_p_pos,
            "n_products_catalog": n_products_catalog,
            "n_edges": n_e_pos,
            "density_purchased_products": round(density_pos, 6),
            "density_full_catalog": round(density_pos_full_catalog, 6),
            "sparsity_purchased_pct": round((1.0 - density_pos) * 100.0, 4),
            "edges_where_tx_ne_basket": edges_pos_tx_ne_basket,
            "tx_to_edge_compression_ratio": round(len(pos_trans) / n_e_pos, 3),
            "edge_weight_basket_count": summarize_series_quantiles(edges_pos["basket_count"]),
            "edge_weight_tx_count": summarize_series_quantiles(edges_pos["tx_count"]),
            "edge_weight_buckets": weight_buckets,
            "household_degree": summarize_series_quantiles(hh_deg_pos),
            "product_degree": summarize_series_quantiles(prod_deg_pos),
            "avg_tx_to_avg_prod_degree_ratio": round(len(pos_trans) / float(prod_deg_pos.mean()), 1),
        },
        "exposure_by_sales_decile": decile_exposure.round(2).to_dict(orient="records"),
    }

    # Save structured summary JSON
    summary_path = REPORTS_DIR / "eda_summary.json"
    with summary_path.open("w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"Saved summary JSON to {summary_path}")

    # ------------------------------------------------------------------
    # 6. Diagnostic Visualizations (Saved to reports/figures/)
    # ------------------------------------------------------------------
    print("Generating visualizations...")
    plt.rcParams.update(
        {
            "figure.dpi": 150,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "grid.alpha": 0.25,
            "font.size": 10,
        }
    )

    # Figure 1: Bipartite Graph Degree & Edge-Weight Distributions (3-panel)
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))

    axes[0].hist(hh_deg_pos, bins=50, color="#2B6CB0", edgecolor="white", alpha=0.9)
    axes[0].axvline(hh_deg_pos.median(), color="#C53030", linestyle="--", label=f"Median: {hh_deg_pos.median():.0f}")
    axes[0].set_title("Household Degree Distribution\n(Distinct Products per Household)")
    axes[0].set_xlabel("Distinct Products Purchased")
    axes[0].set_ylabel("Number of Households")
    axes[0].legend()

    axes[1].hist(np.log10(prod_deg_pos), bins=45, color="#2F855A", edgecolor="white", alpha=0.9)
    axes[1].axvline(np.log10(prod_deg_pos.median()), color="#C53030", linestyle="--", label=f"Median: {prod_deg_pos.median():.0f}")
    axes[1].set_title("Product Degree Distribution\n(Distinct Households per Product, log10)")
    axes[1].set_xlabel("log10(Distinct Purchasing Households)")
    axes[1].set_ylabel("Number of Products")
    axes[1].legend()

    w_capped = edges_pos["basket_count"].clip(upper=15)
    bins = np.arange(0.5, 16.5, 1.0)
    axes[2].hist(w_capped, bins=bins, color="#B7791F", edgecolor="white", alpha=0.9)
    axes[2].set_title("Edge Weight Distribution\n(Baskets per Household-Product, Capped at 15+)")
    axes[2].set_xlabel("Purchase Frequency (Distinct Baskets)")
    axes[2].set_ylabel("Number of Edges")
    axes[2].set_xticks([1, 2, 3, 5, 10, 15])
    axes[2].set_xticklabels(["1", "2", "3", "5", "10", "15+"])

    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "bipartite_graph_distributions.png")
    plt.close(fig)

    # Figure 2: Product Sales Concentration (Lorenz-style) & Temporal Coverage
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.5))

    cum_prods = np.arange(1, len(sorted_prod_spend) + 1) / len(sorted_prod_spend) * 100.0
    cum_sales = sorted_prod_spend.cumsum().values / total_spend * 100.0
    cum_tx = sorted_prod_tx.cumsum().values / total_tx * 100.0
    axes[0].plot(cum_prods, cum_sales, label="Cumulative Sales Value (%)", color="#2B6CB0", linewidth=2)
    axes[0].plot(cum_prods, cum_tx, label="Cumulative Transactions (%)", color="#D69E2E", linewidth=2, linestyle="--")
    axes[0].plot([0, 100], [0, 100], color="#718096", linestyle=":", label="Uniform Baseline")
    axes[0].set_title("Product Popularity and Sales Concentration")
    axes[0].set_xlabel("Top Ranked Products (%)")
    axes[0].set_ylabel("Cumulative Share (%)")
    axes[0].legend()

    ax_r = axes[1].twinx()
    l1 = axes[1].plot(weekly.index, weekly["transactions"] / 1000.0, color="#2B6CB0", linewidth=1.8, label="Transactions (thousands)")
    l2 = ax_r.plot(weekly.index, weekly["active_households"], color="#C53030", linewidth=1.5, alpha=0.85, label="Active Households")
    axes[1].set_title("Weekly Transaction Volume and Active Households")
    axes[1].set_xlabel("Week Number (WEEK_NO)")
    axes[1].set_ylabel("Transactions (thousands)", color="#2B6CB0")
    ax_r.set_ylabel("Active Households", color="#C53030")
    ax_r.spines["top"].set_visible(False)
    lines = l1 + l2
    labels = [ln.get_label() for ln in lines]
    axes[1].legend(lines, labels, loc="lower right")

    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "concentration_and_temporal_patterns.png")
    plt.close(fig)

    # Figure 3: Within-Category Multi-Product Coverage & Sales Decile Exposure
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.5))

    categories_lbl = ["Same Commodity\n(COMMODITY_DESC)", "Same Sub-Commodity\n(SUB_COMMODITY_DESC)"]
    edge_alt_vals = [edge_has_comm_alt_pct, edge_has_subcomm_alt_pct]
    edge_no_alt_vals = [100.0 - edge_has_comm_alt_pct, 100.0 - edge_has_subcomm_alt_pct]
    x = np.arange(len(categories_lbl))
    axes[0].bar(x, edge_alt_vals, width=0.5, color="#2F855A", label="Has ≥1 Other Historical Product")
    axes[0].bar(x, edge_no_alt_vals, width=0.5, bottom=edge_alt_vals, color="#E53E3E", alpha=0.85, label="No Historical Same-Category Alternative")
    for idx, val in enumerate(edge_alt_vals):
        axes[0].text(idx, val / 2, f"{val:.1f}%", ha="center", va="center", color="white", fontweight="bold")
        axes[0].text(idx, val + (100 - val) / 2, f"{100 - val:.1f}%", ha="center", va="center", color="white", fontweight="bold")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(categories_lbl)
    axes[0].set_ylabel("Share of Household-Product Edges (%)")
    axes[0].set_title("Observed Within-Category Alternatives per Edge")
    axes[0].set_ylim(0, 122)
    axes[0].legend(loc="upper center", frameon=True, fontsize=8.5)

    axes[1].bar(decile_exposure["sales_decile"], decile_exposure["mean_hh"], color="#4C51BF", alpha=0.85, label="Mean Households")
    axes[1].plot(decile_exposure["sales_decile"], decile_exposure["median_hh"], color="#DD6B20", marker="o", linewidth=2, label="Median Households")
    axes[1].set_title("Product Household Exposure by Sales Decile\n(1 = Lowest Sales, 10 = Highest Sales)")
    axes[1].set_xlabel("Product Total Sales Decile")
    axes[1].set_ylabel("Distinct Purchasing Households per Product")
    axes[1].set_xticks(decile_exposure["sales_decile"])
    axes[1].legend()

    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "category_alternatives_and_exposure.png")
    plt.close(fig)

    print("EDA complete! Figures saved to", FIGURES_DIR)


if __name__ == "__main__":
    main()
