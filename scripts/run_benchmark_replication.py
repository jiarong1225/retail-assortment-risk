"""Stage 10.2 Controlled Three-Method Benchmark Replication & Break-Even Analysis.

Addresses Stage 10.1 independent audit findings AUD-02, AUD-03, and AUD-08
WITHOUT overwriting any original Stage 7 benchmark artifacts
(`reports/benchmark_results.csv`, `reports/benchmark_summary.json`,
`reports/benchmarks.md`).

Compares three independent analysis methods under identical validated inputs,
scenarios, and complete semantic RemovalAnalysisResult output contracts:
    A. FullScanAnalyzer (existing pure-Python two-pass full scan)
    B. VectorizedPandasFullScanAnalyzer (supplementary index-free vectorized
       pandas full-scan reference defined in this script)
    C. IndexedAssortmentAnalyzer (existing bidirectional AssortmentGraph engine)

Experimental Controls:
    - Fixed seed REPLICATION_SEED = 20260507 for nested subsets and randomized
      per-repetition 3-method execution order.
    - Separate warm-up pass + complete 3-way semantic equivalence verification
      (`compare_analysis_results(..., rel_tol=1e-9, abs_tol=1e-9)`) strictly
      OUTSIDE timed regions.
    - 5 measured repetitions for standard conditions; 3 repetitions for costly
      full-dataset graph builds and high-degree (bananas) queries.
    - Identical R2 anchor query (`[833598, 845975]`, `sub_commodity`, 100%)
      repeated in two separate experimental blocks (Block 1 and Block 2) to
      directly measure cross-block timing stability.
    - No `tracemalloc` active during any wall-clock timing loop.
    - Separate post-timing memory pass measuring both Python heap (`tracemalloc`)
      and whole-process Resident Set Size (RSS via Windows GetProcessMemoryInfo).

Outputs (saved separately from Stage 7):
    - reports/benchmark_replication_results.csv
    - reports/benchmark_replication_summary.json
    - reports/figures/benchmark_replication_comparison.png
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
import csv
import ctypes
from ctypes import wintypes
import datetime
import gc
import json
import math
import os
from pathlib import Path
import platform
import random
import statistics
import sys
import time
import tracemalloc
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from assortment_risk.baseline_analyzer import FullScanAnalyzer
from assortment_risk.graph import AssortmentGraph
from assortment_risk.indexed_analyzer import IndexedAssortmentAnalyzer
from assortment_risk.ingestion import CleanedDataset, clean_transactions, load_and_clean_data
from assortment_risk.models import (
    VALID_GRANULARITIES,
    HouseholdExposure,
    ProductRecord,
    RemovalAnalysisResult,
    SubstitutionScenario,
)
from assortment_risk.scenarios import (
    FLOAT_ABS_TOL,
    FLOAT_REL_TOL,
    build_removal_analysis_result,
    compare_analysis_results,
    compute_household_scenario_risks,
    default_scenarios,
    validate_scenarios,
)


ROOT_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT_DIR / "data" / "raw"
REPORTS_DIR = ROOT_DIR / "reports"
FIGURES_DIR = REPORTS_DIR / "figures"

REPLICATION_SEED: int = 20260507
STANDARD_REPS: int = 5
COSTLY_REPS: int = 3

# Exact Stage 7 query IDs preserved for direct comparability
QUERY_ZERO_DEGREE: list[int] = [30937]
QUERY_LOW_DEGREE: list[int] = [27479]
QUERY_MEDIUM_DEGREE: list[int] = [818980]
QUERY_HIGH_DEGREE: list[int] = [1082185]
QUERY_R2_OVERLAP: list[int] = [833598, 845975]
QUERY_R5_OVERLAP: list[int] = [833598, 845975, 838867, 862930, 887220]


def get_process_rss_mb() -> float | None:
    """Return current whole-process Resident Set Size (RSS) in MB on Windows via ctypes."""
    if sys.platform != "win32":
        return None
    try:
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        get_curr_proc = ctypes.windll.kernel32.GetCurrentProcess
        get_curr_proc.restype = wintypes.HANDLE
        handle = get_curr_proc()
        get_mem_info = ctypes.windll.psapi.GetProcessMemoryInfo
        get_mem_info.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            wintypes.DWORD,
        ]
        get_mem_info.restype = wintypes.BOOL
        ok = get_mem_info(handle, ctypes.byref(counters), counters.cb)
        if ok:
            return round(counters.WorkingSetSize / (1024 * 1024), 2)
    except Exception:
        return None
    return None


class VectorizedPandasFullScanAnalyzer:
    """Supplementary independent vectorized pandas full-scan reference for benchmarking.

    Architectural Independence:
        - Holds ONLY `dataset.transactions` (flat cleaned DataFrame) and a copy of
          `dataset.product_catalog` (`O(|P|)` init, matching `FullScanAnalyzer`).
        - Builds ZERO persistent household-product adjacency maps, ZERO product-to-household
          maps, and ZERO category-to-product inverted indexes across queries.
        - Every query scans the cleaned transaction table via vectorized pandas/NumPy
          operations and materializes the complete validated `RemovalAnalysisResult`
          contract (identical to `FullScanAnalyzer` and `IndexedAssortmentAnalyzer`).
    """

    __slots__ = ("_transactions", "_product_catalog")

    def __init__(self, dataset: CleanedDataset) -> None:
        self._transactions = dataset.transactions
        self._product_catalog: dict[int, ProductRecord] = dict(dataset.product_catalog)

    def _validate_removal_ids(self, removal_ids: Iterable[int]) -> frozenset[int]:
        dedup: set[int] = set()
        unknown: list[int] = []
        for raw_pid in removal_ids:
            if isinstance(raw_pid, bool) or not isinstance(raw_pid, int):
                raise TypeError(
                    f"removal_ids must contain int product IDs (not bool), got {type(raw_pid).__name__}."
                )
            if raw_pid not in self._product_catalog:
                unknown.append(raw_pid)
            else:
                dedup.add(raw_pid)
        if unknown:
            raise KeyError(
                f"Unknown product_id(s) not present in product_catalog: {sorted(set(unknown))[:10]}"
            )
        return frozenset(dedup)

    def analyze_removal(
        self,
        removal_ids: Iterable[int],
        *,
        granularity: str = "sub_commodity",
        scenarios: Sequence[SubstitutionScenario] | None = None,
    ) -> RemovalAnalysisResult:
        """Evaluate product removal via vectorized pandas scans with full output parity."""
        if granularity not in VALID_GRANULARITIES:
            raise ValueError(
                f"granularity must be one of {VALID_GRANULARITIES}, got {granularity!r}."
            )
        scen_tuple = validate_scenarios(scenarios)
        removed_set = self._validate_removal_ids(removal_ids)

        tx = self._transactions
        if len(tx) == 0:
            return build_removal_analysis_result(
                removed_product_ids=removed_set,
                granularity=granularity,
                total_households_in_graph=0,
                scenarios=scen_tuple,
                household_exposures={},
            )

        total_households = int(tx["household_key"].nunique())
        if len(removed_set) == 0:
            return build_removal_analysis_result(
                removed_product_ids=removed_set,
                granularity=granularity,
                total_households_in_graph=total_households,
                scenarios=scen_tuple,
                household_exposures={},
            )

        # Pass 1 (vectorized): filter rows belonging to removed_set
        rem_df = tx.loc[tx["PRODUCT_ID"].isin(removed_set)]
        if len(rem_df) == 0:
            return build_removal_analysis_result(
                removed_product_ids=removed_set,
                granularity=granularity,
                total_households_in_graph=total_households,
                scenarios=scen_tuple,
                household_exposures={},
            )

        exposed_hh_arr = rem_df["household_key"].unique()
        exposed_hh_sorted = sorted(int(h) for h in exposed_hh_arr.tolist())

        # Aggregate removed-item weights (distinct baskets) and sales per (h, p)
        rem_agg = (
            rem_df.groupby(["household_key", "PRODUCT_ID"], sort=False)
            .agg(basket_count=("BASKET_ID", "nunique"), sales_value=("SALES_VALUE", "sum"))
        )
        rem_weights_by_hh: dict[int, dict[int, int]] = {h: {} for h in exposed_hh_sorted}
        rem_sales_by_hh: dict[int, dict[int, float]] = {h: {} for h in exposed_hh_sorted}
        for (h_raw, p_raw), b_cnt, s_val in zip(
            rem_agg.index.tolist(),
            rem_agg["basket_count"].tolist(),
            rem_agg["sales_value"].tolist(),
        ):
            h_i = int(h_raw)
            p_i = int(p_raw)
            rem_weights_by_hh[h_i][p_i] = int(b_cnt)
            rem_sales_by_hh[h_i][p_i] = float(s_val)

        # Pass 2 (vectorized): scan rows of exposed households for totals & substitutes
        exp_df = tx.loc[tx["household_key"].isin(exposed_hh_arr)]
        hh_sales_series = exp_df.groupby("household_key", sort=False)["SALES_VALUE"].sum()
        hh_sales_map = {int(k): float(v) for k, v in hh_sales_series.items()}

        # Duplicate-safe total product-basket incidences per exposed household
        exp_dedup = exp_df.drop_duplicates(subset=["household_key", "BASKET_ID", "PRODUCT_ID"])
        hh_inc_series = exp_dedup.groupby("household_key", sort=False).size()
        hh_inc_map = {int(k): int(v) for k, v in hh_inc_series.items()}

        # Query-local category matching over products actually purchased by exposed households
        catalog = self._product_catalog
        cat_of_removed: dict[int, tuple[str, ...] | None] = {
            pid: catalog[pid].category_key(granularity) for pid in removed_set
        }
        affected_cats: set[tuple[str, ...]] = {
            c for c in cat_of_removed.values() if c is not None
        }

        subs_by_hh_cat: dict[int, dict[tuple[str, ...], dict[int, int]]] = {
            h: {} for h in exposed_hh_sorted
        }
        if affected_cats:
            exp_unique_pids = exp_dedup["PRODUCT_ID"].unique().tolist()
            sub_pid_to_cat: dict[int, tuple[str, ...]] = {}
            for raw_pid in exp_unique_pids:
                pid_i = int(raw_pid)
                if pid_i not in removed_set:
                    c_key = catalog[pid_i].category_key(granularity)
                    if c_key is not None and c_key in affected_cats:
                        sub_pid_to_cat[pid_i] = c_key

            if sub_pid_to_cat:
                sub_dedup = exp_dedup.loc[exp_dedup["PRODUCT_ID"].isin(sub_pid_to_cat.keys())]
                sub_counts = sub_dedup.groupby(["household_key", "PRODUCT_ID"], sort=False).size()
                for (h_raw, q_raw), cnt in zip(sub_counts.index.tolist(), sub_counts.tolist()):
                    h_i = int(h_raw)
                    q_i = int(q_raw)
                    c_key = sub_pid_to_cat[q_i]
                    h_cat_map = subs_by_hh_cat[h_i].setdefault(c_key, {})
                    h_cat_map[q_i] = int(cnt)

        # Materialize identical HouseholdExposure objects & aggregate risks
        household_exposures: dict[int, HouseholdExposure] = {}
        for h in exposed_hh_sorted:
            h_rem_w = rem_weights_by_hh[h]
            h_rem_s = rem_sales_by_hh[h]
            h_subs_by_cat = subs_by_hh_cat[h]

            cand_by_prod: dict[int, dict[int, int]] = {}
            sub_w_by_prod: dict[int, int] = {}
            for p in h_rem_w:
                c_key = cat_of_removed[p]
                if c_key is None or c_key not in h_subs_by_cat:
                    cand_by_prod[p] = {}
                    sub_w_by_prod[p] = 0
                else:
                    subs_p = dict(h_subs_by_cat[c_key])
                    cand_by_prod[p] = subs_p
                    sub_w_by_prod[p] = sum(subs_p.values())

            freq_risks, sales_risks = compute_household_scenario_risks(
                removed_product_weights=h_rem_w,
                removed_product_sales=h_rem_s,
                substitute_weights_by_product=sub_w_by_prod,
                scenarios=scen_tuple,
            )
            household_exposures[h] = HouseholdExposure(
                household_key=h,
                removed_product_weights=h_rem_w,
                removed_product_sales=h_rem_s,
                total_purchase_incidences=hh_inc_map[h],
                total_sales_value=hh_sales_map[h],
                candidate_substitutes_by_product=cand_by_prod,
                scenario_freq_risks=freq_risks,
                scenario_sales_risks=sales_risks,
            )

        return build_removal_analysis_result(
            removed_product_ids=removed_set,
            granularity=granularity,
            total_households_in_graph=total_households,
            scenarios=scen_tuple,
            household_exposures=household_exposures,
        )


def summarize_timings(samples: list[float]) -> dict[str, Any]:
    """Return full dispersion summary including CV (std/mean) and raw samples."""
    arr = np.asarray(samples, dtype=np.float64)
    q25, q75 = np.quantile(arr, [0.25, 0.75])
    mean_v = float(arr.mean())
    std_v = float(arr.std(ddof=1)) if len(samples) > 1 else 0.0
    cv_v = (std_v / mean_v) if mean_v > 0.0 else 0.0
    return {
        "n_reps": len(samples),
        "median_s": round(float(statistics.median(samples)), 6),
        "mean_s": round(mean_v, 6),
        "std_s": round(std_v, 6),
        "iqr_s": round(float(q75 - q25), 6),
        "cv": round(cv_v, 4),
        "min_s": round(float(arr.min()), 6),
        "max_s": round(float(arr.max()), 6),
        "samples_s": [round(x, 6) for x in samples],
    }


def compute_breakeven_queries(
    b_full: float,
    t_full: float,
    b_index: float,
    t_index: float,
) -> dict[str, Any]:
    """Compute exact smallest non-negative integer n such that B_idx + n*t_idx <= B_full + n*t_full."""
    if b_index <= b_full and t_index <= t_full:
        return {"breakeven_n": 0, "finite": True, "exact_crossover_float": 0.0}
    if t_full <= t_index:
        return {
            "breakeven_n": None,
            "finite": False,
            "reason": "Full-scan query time <= indexed query time; no finite break-even.",
        }
    delta_b = b_index - b_full
    delta_t = t_full - t_index
    return {
        "breakeven_n": int(max(0, math.ceil(delta_b / delta_t))),
        "finite": True,
        "exact_crossover_float": round(delta_b / delta_t, 3),
        "build_overhead_s": round(delta_b, 4),
        "per_query_savings_s": round(delta_t, 6),
    }


def make_nested_household_subset(
    full_dataset: CleanedDataset,
    selected_households: set[int],
) -> CleanedDataset:
    sub_tx = full_dataset.transactions[
        full_dataset.transactions["household_key"].isin(selected_households)
    ].reset_index(drop=True)
    return clean_transactions(
        sub_tx,
        full_dataset.product_catalog,
        strict_referential_integrity=True,
        strict_basket_identity=True,
    )


def count_substitute_entries(result: RemovalAnalysisResult) -> int:
    return sum(
        len(sub_map)
        for exp in result.household_exposures.values()
        for sub_map in exp.candidate_substitutes_by_product.values()
    )


def run_three_method_condition(
    *,
    condition_id: str,
    block_name: str,
    dataset_fraction: float,
    n_transactions: int,
    n_households: int,
    python_fullscan: FullScanAnalyzer,
    pandas_fullscan: VectorizedPandasFullScanAnalyzer,
    indexed: IndexedAssortmentAnalyzer,
    removal_ids: list[int],
    granularity: str,
    scenarios: tuple[SubstitutionScenario, ...],
    n_reps: int,
    rng: random.Random,
    raw_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Run warm-up + 3-way semantic equivalence verification, then timed randomized-order reps."""
    # Warm-up & mandatory full 3-way equivalence verification OUTSIDE timed region
    res_idx = indexed.analyze_removal(removal_ids, granularity=granularity, scenarios=scenarios)
    res_py = python_fullscan.analyze_removal(removal_ids, granularity=granularity, scenarios=scenarios)
    res_pd = pandas_fullscan.analyze_removal(removal_ids, granularity=granularity, scenarios=scenarios)

    diffs_idx_py = compare_analysis_results(
        res_idx, res_py, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL
    )
    diffs_idx_pd = compare_analysis_results(
        res_idx, res_pd, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL
    )
    if diffs_idx_py:
        raise AssertionError(f"Equivalence failure (Indexed vs Python FullScan) on {condition_id}: {diffs_idx_py[:5]}")
    if diffs_idx_pd:
        raise AssertionError(f"Equivalence failure (Indexed vs Vectorized Pandas) on {condition_id}: {diffs_idx_pd[:5]}")

    exposed_hh = res_idx.exposed_household_count
    unbuf_hh = res_idx.unbuffered_household_count
    sub_entries = count_substitute_entries(res_idx)
    del res_idx, res_py, res_pd

    methods = {
        "python_fullscan": lambda: python_fullscan.analyze_removal(
            removal_ids, granularity=granularity, scenarios=scenarios
        ),
        "pandas_vectorized": lambda: pandas_fullscan.analyze_removal(
            removal_ids, granularity=granularity, scenarios=scenarios
        ),
        "indexed": lambda: indexed.analyze_removal(
            removal_ids, granularity=granularity, scenarios=scenarios
        ),
    }

    timings: dict[str, list[float]] = {k: [] for k in methods}
    rep_orders: list[str] = []

    for rep in range(1, n_reps + 1):
        order = ["indexed", "pandas_vectorized", "python_fullscan"]
        rng.shuffle(order)
        order_label = ">".join(order)
        rep_orders.append(order_label)

        for method_name in order:
            t0 = time.perf_counter()
            out = methods[method_name]()
            elapsed = time.perf_counter() - t0
            del out
            timings[method_name].append(elapsed)
            raw_rows.append(
                {
                    "block": block_name,
                    "condition_id": condition_id,
                    "dataset_fraction": dataset_fraction,
                    "n_transactions": n_transactions,
                    "n_households": n_households,
                    "method": method_name,
                    "rep": rep,
                    "run_order": order_label,
                    "granularity": granularity,
                    "n_removed": len(removal_ids),
                    "n_scenarios": len(scenarios),
                    "exposed_households": exposed_hh,
                    "unbuffered_households": unbuf_hh,
                    "substitute_output_entries": sub_entries,
                    "elapsed_s": round(elapsed, 6),
                }
            )

    py_stats = summarize_timings(timings["python_fullscan"])
    pd_stats = summarize_timings(timings["pandas_vectorized"])
    idx_stats = summarize_timings(timings["indexed"])

    sp_vs_py = round(py_stats["median_s"] / idx_stats["median_s"], 2) if idx_stats["median_s"] > 0 else None
    sp_vs_pd = round(pd_stats["median_s"] / idx_stats["median_s"], 2) if idx_stats["median_s"] > 0 else None
    pd_vs_py = round(py_stats["median_s"] / pd_stats["median_s"], 2) if pd_stats["median_s"] > 0 else None

    print(
        f"  [{condition_id}] |E(R)|={exposed_hh:>4} | "
        f"Indexed={idx_stats['median_s']*1000:6.2f}ms (CV={idx_stats['cv']:.2f}) | "
        f"PandasVec={pd_stats['median_s']*1000:7.1f}ms (CV={pd_stats['cv']:.2f}) | "
        f"PyFullScan={py_stats['median_s']*1000:7.1f}ms (CV={py_stats['cv']:.2f}) | "
        f"vsPd={sp_vs_pd}x vsPy={sp_vs_py}x"
    )

    return {
        "block": block_name,
        "condition_id": condition_id,
        "dataset_fraction": dataset_fraction,
        "n_transactions": n_transactions,
        "n_households": n_households,
        "removal_ids": removal_ids,
        "granularity": granularity,
        "n_scenarios": len(scenarios),
        "exposed_households": exposed_hh,
        "unbuffered_households": unbuf_hh,
        "substitute_output_entries": sub_entries,
        "three_way_equivalence_verified": True,
        "discrepancies_indexed_vs_python": 0,
        "discrepancies_indexed_vs_pandas": 0,
        "rep_run_orders": rep_orders,
        "indexed": idx_stats,
        "pandas_vectorized": pd_stats,
        "python_fullscan": py_stats,
        "median_speedup_indexed_vs_python_x": sp_vs_py,
        "median_speedup_indexed_vs_pandas_x": sp_vs_pd,
        "median_speedup_pandas_vs_python_x": pd_vs_py,
    }


def generate_replication_figure(summary: dict[str, Any], out_path: Path) -> None:
    """Create a 2-panel comparison figure: 3-method query latency & break-even comparison."""
    conds = summary["conditions"]
    ordered_keys = [
        ("zero_degree_30937", "Zero\n(30937)"),
        ("low_degree_27479", "Low\n(27479)"),
        ("medium_degree_818980", "Medium\n(818980)"),
        ("block1_anchor_R2_sub", "R2 Sub\n(Blk 1)"),
        ("block2_anchor_R2_sub", "R2 Sub\n(Blk 2)"),
        ("gran_R2_commodity", "R2 Comm"),
        ("multi_R5_overlap", "R5 Sub"),
        ("high_degree_1082185", "High\n(Bananas)"),
    ]

    fig, axes = plt.subplots(1, 2, figsize=(13.2, 4.9), dpi=140)

    x = np.arange(len(ordered_keys))
    w = 0.27
    idx_ms = [conds[k]["indexed"]["median_s"] * 1000.0 for k, _ in ordered_keys]
    pd_ms = [conds[k]["pandas_vectorized"]["median_s"] * 1000.0 for k, _ in ordered_keys]
    py_ms = [conds[k]["python_fullscan"]["median_s"] * 1000.0 for k, _ in ordered_keys]

    axes[0].bar(x - w, idx_ms, w, label="Indexed (AssortmentGraph)", color="#2B6CB0")
    axes[0].bar(x, pd_ms, w, label="Vectorized Pandas Full Scan", color="#38A169")
    axes[0].bar(x + w, py_ms, w, label="Python-Loop FullScanAnalyzer", color="#DD6B20")
    axes[0].set_yscale("log")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels([lbl for _, lbl in ordered_keys], fontsize=7.8)
    axes[0].set_ylabel("Median Query Latency (ms, log scale)")
    axes[0].set_title(
        "Three-Method Query Latency Comparison (100% Dataset)\n"
        "All Three Methods Produce Verified Identical Full Outputs"
    )
    axes[0].grid(axis="y", which="both", alpha=0.25)
    axes[0].spines["top"].set_visible(False)
    axes[0].spines["right"].set_visible(False)
    axes[0].legend(loc="upper left", fontsize=7.8)

    # Panel 2: Amortized cumulative cost projection C(n) = B + n * t for Mixed Interactive Workload
    be = summary["amortized_breakeven"]
    b_idx = be["build_cost_indexed_s"]
    b_py = be["build_cost_python_fullscan_s"]
    b_pd = be["build_cost_pandas_vectorized_s"]
    mix_py = be["vs_python_fullscan"]["mixed_interactive_workload"]
    mix_pd = be["vs_pandas_vectorized"]["mixed_interactive_workload"]

    n_max = max(80, int(mix_pd["breakeven"]["breakeven_n"] or 60) + 18)
    n_vals = np.arange(0, n_max + 1)
    c_idx = b_idx + n_vals * mix_py["t_index_median_s"]
    c_py = b_py + n_vals * mix_py["t_baseline_median_s"]
    c_pd = b_pd + n_vals * mix_pd["t_baseline_median_s"]

    axes[1].plot(n_vals, c_idx, linewidth=2.2, color="#2B6CB0", label=f"Indexed (Build={b_idx:.2f}s)")
    axes[1].plot(
        n_vals,
        c_pd,
        linewidth=2.2,
        color="#38A169",
        linestyle="--",
        label=f"Vectorized Pandas (n*={mix_pd['breakeven']['breakeven_n']})",
    )
    axes[1].plot(
        n_vals,
        c_py,
        linewidth=2.2,
        color="#DD6B20",
        linestyle=":",
        label=f"Python FullScan (n*={mix_py['breakeven']['breakeven_n']})",
    )
    if mix_py["breakeven"]["finite"]:
        n_py = mix_py["breakeven"]["breakeven_n"]
        axes[1].axvline(n_py, color="#DD6B20", linestyle=":", alpha=0.6)
    if mix_pd["breakeven"]["finite"]:
        n_pd = mix_pd["breakeven"]["breakeven_n"]
        axes[1].axvline(n_pd, color="#38A169", linestyle="--", alpha=0.6)
    axes[1].set_xlabel("Number of Mixed Interactive Queries (n)")
    axes[1].set_ylabel("Projected Cumulative Cost C(n) [seconds]")
    axes[1].set_title(
        "Mixed Interactive Workload Break-Even (Analytical)\n"
        "50% Low + 30% Med + 15% Measured R5 + 5% High",
        fontsize=10.5,
    )
    axes[1].set_xlim(0, n_max)
    axes[1].set_ylim(0, max(float(c_pd[-1]) * 1.15, float(c_idx[-1]) * 2.0))
    axes[1].grid(alpha=0.25)
    axes[1].spines["top"].set_visible(False)
    axes[1].spines["right"].set_visible(False)
    axes[1].legend(loc="upper left", fontsize=8.0)

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path)
    plt.close(fig)


def main() -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    run_started_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
    rng = random.Random(REPLICATION_SEED)
    scenarios_default = default_scenarios()
    raw_rows: list[dict[str, Any]] = []

    print("=== Stage 10.2 Controlled Three-Method Benchmark Replication ===")
    rss_start = get_process_rss_mb()

    # Load cleaned dataset once (common prerequisite)
    t_ing0 = time.perf_counter()
    full_dataset = load_and_clean_data(RAW_DIR / "product.csv", RAW_DIR / "transaction_data.csv")
    ingest_single_s = time.perf_counter() - t_ing0
    rss_after_ingest = get_process_rss_mb()
    print(f"Loaded cleaned dataset ({len(full_dataset.transactions):,} rows) in {ingest_single_s:.3f}s | RSS={rss_after_ingest} MB")

    # ------------------------------------------------------------------
    # Block 0: One-time Initialization & Build Costs (100% Dataset)
    # ------------------------------------------------------------------
    print("\n--- Block 0: Initialization & Graph Construction (100% dataset) ---")
    # Warm-up
    py_full = FullScanAnalyzer(full_dataset)
    pd_full = VectorizedPandasFullScanAnalyzer(full_dataset)
    graph_full = AssortmentGraph.from_cleaned_dataset(full_dataset)
    idx_full = IndexedAssortmentAnalyzer(graph_full)

    py_init_times: list[float] = []
    pd_init_times: list[float] = []
    idx_init_times: list[float] = []
    for _ in range(STANDARD_REPS):
        t0 = time.perf_counter()
        py_full = FullScanAnalyzer(full_dataset)
        py_init_times.append(time.perf_counter() - t0)

        t0 = time.perf_counter()
        pd_full = VectorizedPandasFullScanAnalyzer(full_dataset)
        pd_init_times.append(time.perf_counter() - t0)

        t0 = time.perf_counter()
        idx_full = IndexedAssortmentAnalyzer(graph_full)
        idx_init_times.append(time.perf_counter() - t0)

    graph_build_times: list[float] = []
    for _ in range(COSTLY_REPS):
        gc.collect()
        t0 = time.perf_counter()
        graph_full = AssortmentGraph.from_cleaned_dataset(full_dataset)
        graph_build_times.append(time.perf_counter() - t0)
    idx_full = IndexedAssortmentAnalyzer(graph_full)
    rss_after_graph = get_process_rss_mb()

    init_summary = {
        "common_ingestion_single_load_s": round(ingest_single_s, 6),
        "python_fullscan_init": summarize_timings(py_init_times),
        "pandas_vectorized_init": summarize_timings(pd_init_times),
        "assortment_graph_build": summarize_timings(graph_build_times),
        "indexed_analyzer_init": summarize_timings(idx_init_times),
    }
    print(
        f"  Graph build med={init_summary['assortment_graph_build']['median_s']:.3f}s "
        f"(samples={init_summary['assortment_graph_build']['samples_s']}, CV={init_summary['assortment_graph_build']['cv']:.3f}) | "
        f"PyInit={init_summary['python_fullscan_init']['median_s']*1000:.2f}ms | "
        f"PdInit={init_summary['pandas_vectorized_init']['median_s']*1000:.2f}ms"
    )

    conditions: dict[str, Any] = {}

    # ------------------------------------------------------------------
    # Block 1: Repeated Anchor R2 (Start) + Core Full-Dataset Matrix
    # ------------------------------------------------------------------
    print("\n--- Block 1: Anchor R2 + Full-Dataset Query Matrix ---")
    full_matrix = [
        ("block1_anchor_R2_sub", "block1_anchor", QUERY_R2_OVERLAP, "sub_commodity", STANDARD_REPS),
        ("zero_degree_30937", "core_100pct", QUERY_ZERO_DEGREE, "sub_commodity", STANDARD_REPS),
        ("low_degree_27479", "core_100pct", QUERY_LOW_DEGREE, "sub_commodity", STANDARD_REPS),
        ("medium_degree_818980", "core_100pct", QUERY_MEDIUM_DEGREE, "sub_commodity", STANDARD_REPS),
        ("high_degree_1082185", "core_100pct", QUERY_HIGH_DEGREE, "sub_commodity", COSTLY_REPS),
        ("multi_R5_overlap", "core_100pct", QUERY_R5_OVERLAP, "sub_commodity", STANDARD_REPS),
        ("gran_R2_commodity", "core_100pct", QUERY_R2_OVERLAP, "commodity", STANDARD_REPS),
    ]
    for cid, blk, pids, gran, reps in full_matrix:
        conditions[cid] = run_three_method_condition(
            condition_id=cid,
            block_name=blk,
            dataset_fraction=1.0,
            n_transactions=len(full_dataset.transactions),
            n_households=graph_full.household_count,
            python_fullscan=py_full,
            pandas_fullscan=pd_full,
            indexed=idx_full,
            removal_ids=pids,
            granularity=gran,
            scenarios=scenarios_default,
            n_reps=reps,
            rng=rng,
            raw_rows=raw_rows,
        )

    # ------------------------------------------------------------------
    # Block 2: Selected Subset Scaling (10%, 50%) + Repeated Anchor R2 (End)
    # ------------------------------------------------------------------
    print("\n--- Block 2: Subset Scaling (10%, 50%) & Repeated Anchor R2 ---")
    sub_rng = random.Random(REPLICATION_SEED)
    shuffled_hh = sorted(graph_full.household_ids)
    sub_rng.shuffle(shuffled_hh)

    subset_profiles: dict[str, Any] = {}
    for frac, label in ((0.10, "scale_10pct_R2_sub"), (0.50, "scale_50pct_R2_sub")):
        k_hh = int(round(len(shuffled_hh) * frac))
        sub_ds = make_nested_household_subset(full_dataset, set(shuffled_hh[:k_hh]))
        t_sb0 = time.perf_counter()
        sub_g = AssortmentGraph.from_cleaned_dataset(sub_ds)
        sub_build_s = time.perf_counter() - t_sb0
        subset_profiles[label] = {
            "fraction": frac,
            "n_households": sub_g.household_count,
            "n_transactions": len(sub_ds.transactions),
            "n_edges": sub_g.edge_count,
            "single_graph_build_s": round(sub_build_s, 6),
        }
        conditions[label] = run_three_method_condition(
            condition_id=label,
            block_name="subset_scaling",
            dataset_fraction=frac,
            n_transactions=len(sub_ds.transactions),
            n_households=sub_g.household_count,
            python_fullscan=FullScanAnalyzer(sub_ds),
            pandas_fullscan=VectorizedPandasFullScanAnalyzer(sub_ds),
            indexed=IndexedAssortmentAnalyzer(sub_g),
            removal_ids=QUERY_R2_OVERLAP,
            granularity="sub_commodity",
            scenarios=scenarios_default,
            n_reps=STANDARD_REPS,
            rng=rng,
            raw_rows=raw_rows,
        )
        del sub_ds, sub_g
        gc.collect()

    conditions["block2_anchor_R2_sub"] = run_three_method_condition(
        condition_id="block2_anchor_R2_sub",
        block_name="block2_anchor",
        dataset_fraction=1.0,
        n_transactions=len(full_dataset.transactions),
        n_households=graph_full.household_count,
        python_fullscan=py_full,
        pandas_fullscan=pd_full,
        indexed=idx_full,
        removal_ids=QUERY_R2_OVERLAP,
        granularity="sub_commodity",
        scenarios=scenarios_default,
        n_reps=STANDARD_REPS,
        rng=rng,
        raw_rows=raw_rows,
    )

    # ------------------------------------------------------------------
    # Anchor Stability Diagnostic (Block 1 vs Block 2 identical R2 query)
    # ------------------------------------------------------------------
    b1 = conditions["block1_anchor_R2_sub"]
    b2 = conditions["block2_anchor_R2_sub"]
    anchor_stability = {}
    for m in ("indexed", "pandas_vectorized", "python_fullscan"):
        m1 = b1[m]["median_s"]
        m2 = b2[m]["median_s"]
        ratio = round(max(m1, m2) / min(m1, m2), 4) if min(m1, m2) > 0 else None
        pct_diff = round((m2 - m1) / m1 * 100.0, 2) if m1 > 0 else None
        anchor_stability[m] = {
            "block1_median_s": m1,
            "block1_iqr_s": b1[m]["iqr_s"],
            "block1_cv": b1[m]["cv"],
            "block2_median_s": m2,
            "block2_iqr_s": b2[m]["iqr_s"],
            "block2_cv": b2[m]["cv"],
            "block2_vs_block1_pct_change": pct_diff,
            "max_to_min_block_median_ratio": ratio,
        }

    # ------------------------------------------------------------------
    # Block 3: Separate Memory Diagnostics (Whole-Process RSS + tracemalloc)
    # ------------------------------------------------------------------
    print("\n--- Block 3: Separate Memory Diagnostics (Whole-Process RSS + tracemalloc) ---")
    gc.collect()
    rss_before_mem_pass = get_process_rss_mb()

    # Traced query peaks (strictly separate from wall-clock timing)
    query_heap_diag: dict[str, Any] = {}
    for q_label, pids in (
        ("low_degree_27479", QUERY_LOW_DEGREE),
        ("R2_overlap", QUERY_R2_OVERLAP),
        ("high_degree_1082185", QUERY_HIGH_DEGREE),
    ):
        row_m: dict[str, Any] = {"removal_ids": pids}
        for m_name, fn in (
            ("indexed", lambda p=pids: idx_full.analyze_removal(p, granularity="sub_commodity", scenarios=scenarios_default)),
            ("pandas_vectorized", lambda p=pids: pd_full.analyze_removal(p, granularity="sub_commodity", scenarios=scenarios_default)),
            ("python_fullscan", lambda p=pids: py_full.analyze_removal(p, granularity="sub_commodity", scenarios=scenarios_default)),
        ):
            gc.collect()
            rss_pre = get_process_rss_mb()
            tracemalloc.start()
            res_tmp = fn()
            curr_b, peak_b = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            rss_post = get_process_rss_mb()
            del res_tmp
            gc.collect()
            row_m[m_name] = {
                "tracemalloc_retained_mb": round(curr_b / (1024 * 1024), 4),
                "tracemalloc_peak_mb": round(peak_b / (1024 * 1024), 4),
                "rss_before_mb": rss_pre,
                "rss_after_query_before_del_mb": rss_post,
            }
        query_heap_diag[q_label] = row_m

    rss_end = get_process_rss_mb()
    print(
        f"  Whole-process RSS (MB): start={rss_start} -> after_ingest={rss_after_ingest} -> "
        f"after_graph={rss_after_graph} -> end={rss_end}"
    )

    # ------------------------------------------------------------------
    # Block 4: Updated Break-Even Analysis (Both Baselines + Uncertainty)
    # ------------------------------------------------------------------
    print("\n--- Block 4: Updated Amortized Break-Even Analysis ---")
    b_idx = (
        init_summary["assortment_graph_build"]["median_s"]
        + init_summary["indexed_analyzer_init"]["median_s"]
    )
    b_idx_min = (
        init_summary["assortment_graph_build"]["min_s"]
        + init_summary["indexed_analyzer_init"]["min_s"]
    )
    b_idx_max = (
        init_summary["assortment_graph_build"]["max_s"]
        + init_summary["indexed_analyzer_init"]["max_s"]
    )
    b_py = init_summary["python_fullscan_init"]["median_s"]
    b_pd = init_summary["pandas_vectorized_init"]["median_s"]

    # Exact mixed interactive workload (50% low + 30% med + 15% measured R5 + 5% high)
    mix_spec = (
        ("low_degree_27479", 0.50),
        ("medium_degree_818980", 0.30),
        ("multi_R5_overlap", 0.15),
        ("high_degree_1082185", 0.05),
    )

    def _build_breakeven_suite(baseline_key: str, b_base: float) -> dict[str, Any]:
        suite: dict[str, Any] = {}
        for cid in (
            "zero_degree_30937",
            "low_degree_27479",
            "medium_degree_818980",
            "high_degree_1082185",
            "block1_anchor_R2_sub",
            "block2_anchor_R2_sub",
            "gran_R2_commodity",
            "multi_R5_overlap",
        ):
            t_b = conditions[cid][baseline_key]["median_s"]
            t_i = conditions[cid]["indexed"]["median_s"]
            suite[cid] = {
                "t_baseline_median_s": t_b,
                "t_index_median_s": t_i,
                "breakeven": compute_breakeven_queries(b_base, t_b, b_idx, t_i),
            }

        t_b_mix_med = sum(w * conditions[cid][baseline_key]["median_s"] for cid, w in mix_spec)
        t_i_mix_med = sum(w * conditions[cid]["indexed"]["median_s"] for cid, w in mix_spec)
        # Sensitivity bounds across observed min/max samples (fast baseline + slow build vs slow baseline + fast build)
        t_b_mix_fast = sum(w * conditions[cid][baseline_key]["min_s"] for cid, w in mix_spec)
        t_b_mix_slow = sum(w * conditions[cid][baseline_key]["max_s"] for cid, w in mix_spec)
        t_i_mix_fast = sum(w * conditions[cid]["indexed"]["min_s"] for cid, w in mix_spec)
        t_i_mix_slow = sum(w * conditions[cid]["indexed"]["max_s"] for cid, w in mix_spec)

        suite["mixed_interactive_workload"] = {
            "composition": "50% low_degree + 30% medium_degree + 15% measured multi_R5_overlap + 5% high_degree (analytical projection)",
            "t_baseline_median_s": round(t_b_mix_med, 6),
            "t_index_median_s": round(t_i_mix_med, 6),
            "breakeven": compute_breakeven_queries(b_base, t_b_mix_med, b_idx, t_i_mix_med),
            "sensitivity_range_observed_samples": {
                "lowest_n_star_scenario": compute_breakeven_queries(b_base, t_b_mix_slow, b_idx_min, t_i_mix_fast),
                "highest_n_star_scenario": compute_breakeven_queries(b_base, t_b_mix_fast, b_idx_max, t_i_mix_slow),
            },
        }
        return suite

    be_vs_py = _build_breakeven_suite("python_fullscan", b_py)
    be_vs_pd = _build_breakeven_suite("pandas_vectorized", b_pd)

    print(
        f"  Mixed workload break-even vs Python FullScan: "
        f"n* = {be_vs_py['mixed_interactive_workload']['breakeven']['breakeven_n']} "
        f"(observed sample range: "
        f"{be_vs_py['mixed_interactive_workload']['sensitivity_range_observed_samples']['lowest_n_star_scenario']['breakeven_n']}–"
        f"{be_vs_py['mixed_interactive_workload']['sensitivity_range_observed_samples']['highest_n_star_scenario']['breakeven_n']})"
    )
    print(
        f"  Mixed workload break-even vs Vectorized Pandas: "
        f"n* = {be_vs_pd['mixed_interactive_workload']['breakeven']['breakeven_n']} "
        f"(observed sample range: "
        f"{be_vs_pd['mixed_interactive_workload']['sensitivity_range_observed_samples']['lowest_n_star_scenario']['breakeven_n']}–"
        f"{be_vs_pd['mixed_interactive_workload']['sensitivity_range_observed_samples']['highest_n_star_scenario']['breakeven_n']})"
    )

    summary: dict[str, Any] = {
        "run_timestamp_utc": run_started_utc,
        "environment": {
            "python_version": sys.version.split()[0],
            "pandas_version": pd.__version__,
            "numpy_version": np.__version__,
            "platform": platform.platform(),
            "processor": platform.processor(),
            "cpu_count_logical": os.cpu_count(),
            "timer": "time.perf_counter()",
            "replication_seed": REPLICATION_SEED,
            "machine_load_disclosure": (
                "Executed on a standard local Windows 11 workstation; background OS processes "
                "and CPU boost/thermal states were NOT locked or artificially controlled."
            ),
        },
        "protocol": {
            "methods": [
                "python_fullscan (existing src/assortment_risk/baseline_analyzer.py)",
                "pandas_vectorized (supplementary index-free vectorized pandas reference)",
                "indexed (existing src/assortment_risk/indexed_analyzer.py)",
            ],
            "warmup_runs_per_condition": 1,
            "standard_reps": STANDARD_REPS,
            "costly_reps": COSTLY_REPS,
            "execution_order": "Randomized per repetition across the 3 methods using REPLICATION_SEED=20260507.",
            "equivalence_tolerance": {"rel_tol": FLOAT_REL_TOL, "abs_tol": FLOAT_ABS_TOL},
            "all_conditions_three_way_equivalent": True,
            "tracemalloc_disabled_during_timing": True,
        },
        "initialization_and_build": init_summary,
        "subset_profiles": subset_profiles,
        "conditions": conditions,
        "anchor_stability_block1_vs_block2": anchor_stability,
        "memory_diagnostics": {
            "note": (
                "Measured in a dedicated post-timing pass. Distinguishes Python heap allocations "
                "(tracemalloc) from whole-process Resident Set Size (Windows GetProcessMemoryInfo RSS)."
            ),
            "process_rss_mb": {
                "start_of_script": rss_start,
                "after_data_ingestion": rss_after_ingest,
                "after_graph_build": rss_after_graph,
                "before_memory_pass": rss_before_mem_pass,
                "end_of_script": rss_end,
                "delta_after_graph_minus_after_ingest_mb": (
                    round(rss_after_graph - rss_after_ingest, 2)
                    if rss_after_graph is not None and rss_after_ingest is not None
                    else None
                ),
            },
            "query_memory_diagnostics": query_heap_diag,
        },
        "amortized_breakeven": {
            "note": (
                "Analytical projection C(n) = B + n * t excluding common data ingestion symmetrically. "
                "Uses measured multi_R5_overlap (NOT approximated by R2) for the mixed interactive workload."
            ),
            "build_cost_indexed_s": round(b_idx, 6),
            "build_cost_python_fullscan_s": round(b_py, 6),
            "build_cost_pandas_vectorized_s": round(b_pd, 6),
            "vs_python_fullscan": be_vs_py,
            "vs_pandas_vectorized": be_vs_pd,
        },
    }

    csv_path = REPORTS_DIR / "benchmark_replication_results.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(raw_rows[0].keys()))
        writer.writeheader()
        writer.writerows(raw_rows)

    json_path = REPORTS_DIR / "benchmark_replication_summary.json"
    with json_path.open("w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    fig_path = FIGURES_DIR / "benchmark_replication_comparison.png"
    generate_replication_figure(summary, fig_path)

    print(f"\nSaved raw CSV:   {csv_path} ({len(raw_rows)} measured rows)")
    print(f"Saved summary:   {json_path}")
    print(f"Saved figure:    {fig_path}")


if __name__ == "__main__":
    main()
