"""Reproducible Stage 7 formal comparative performance benchmarking suite.

Evaluates IndexedAssortmentAnalyzer (backed by AssortmentGraph) against the
independent FullScanAnalyzer under identical validated inputs, scenarios, and
full semantic output contracts across:
    1. Initialization, graph construction, and optional invariant-audit costs
    2. Nested household dataset-size scaling (10%, 25%, 50%, 100% of households)
    3. Product popularity tiers (zero-, low-, medium-, high-degree SKUs)
    4. Multiple-product removal scaling (|R| in {1, 2, 5, 10, 25} + dispersed |R|=10)
    5. Category-granularity (sub_commodity vs. commodity) & scenario-count sensitivity
    6. Separate memory diagnostics (tracemalloc Python heap; optional Windows RSS probe)
    7. Amortized total cost and exact break-even query-count analysis

Methodology:
    - Fixed seed BENCHMARK_SEED = 20260507 for all subset and query selections.
    - Monotonic high-resolution timer time.perf_counter().
    - 1 untimed warm-up run per condition (also executing full compare_analysis_results
      correctness verification outside timed regions).
    - Alternating/interleaved execution order (even reps: Indexed -> Baseline;
      odd reps: Baseline -> Indexed) to mitigate ordering/thermal drift.
    - 5 measured repetitions for fast/moderate queries; 3 measured repetitions for
      costly full-dataset builds and high-reach / |R|=25 queries.
    - Memory measured in an isolated tracemalloc pass so allocation hooks never
      distort untraced wall-clock runtimes.

Outputs:
    - reports/benchmark_results.csv (raw per-repetition timings)
    - reports/benchmark_summary.json (aggregated stats, break-even, memory, env)
    - reports/figures/benchmark_scaling_and_popularity.png
    - reports/figures/benchmark_multi_removal_and_granularity.png
    - reports/figures/benchmark_breakeven_and_memory.png
"""

from __future__ import annotations

import csv
import ctypes
from ctypes import wintypes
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
from assortment_risk.models import SubstitutionScenario
from assortment_risk.scenarios import (
    FLOAT_ABS_TOL,
    FLOAT_REL_TOL,
    compare_analysis_results,
    default_scenarios,
)


ROOT_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT_DIR / "data" / "raw"
REPORTS_DIR = ROOT_DIR / "reports"
FIGURES_DIR = REPORTS_DIR / "figures"

BENCHMARK_SEED: int = 20260507
STANDARD_REPS: int = 5
COSTLY_REPS: int = 3
SUBSET_FRACTIONS: tuple[float, ...] = (0.10, 0.25, 0.50, 1.00)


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
        get_mem_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
        get_mem_info.restype = wintypes.BOOL
        ok = get_mem_info(handle, ctypes.byref(counters), counters.cb)
        if ok:
            return round(counters.WorkingSetSize / (1024 * 1024), 2)
    except Exception:
        return None
    return None


def summarize_timings(samples: list[float]) -> dict[str, Any]:
    """Return median, mean, std, IQR, min, max, and raw samples in seconds."""
    arr = np.asarray(samples, dtype=np.float64)
    q25, q75 = np.quantile(arr, [0.25, 0.75])
    return {
        "n_reps": len(samples),
        "median_s": round(float(statistics.median(samples)), 6),
        "mean_s": round(float(arr.mean()), 6),
        "std_s": round(float(arr.std(ddof=1)), 6) if len(samples) > 1 else 0.0,
        "iqr_s": round(float(q75 - q25), 6),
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
        return {"breakeven_n": 0, "finite": True, "reason": "Indexed cheaper on build and query."}
    if t_full <= t_index:
        return {
            "breakeven_n": None,
            "finite": False,
            "reason": "FullScan median query time is <= Indexed median query time; no finite break-even.",
        }
    delta_build = b_index - b_full
    delta_query = t_full - t_index
    n_star = max(0, math.ceil(delta_build / delta_query))
    return {
        "breakeven_n": int(n_star),
        "finite": True,
        "exact_crossover_float": round(delta_build / delta_query, 3),
        "build_overhead_s": round(delta_build, 4),
        "per_query_savings_s": round(delta_query, 6),
    }


def make_nested_household_subset(
    full_dataset: CleanedDataset,
    selected_households: set[int],
) -> CleanedDataset:
    """Create a validated CleanedDataset for a household subset retaining full 92,353-SKU catalog."""
    sub_tx = full_dataset.transactions[
        full_dataset.transactions["household_key"].isin(selected_households)
    ].reset_index(drop=True)
    return clean_transactions(
        sub_tx,
        full_dataset.product_catalog,
        strict_referential_integrity=True,
        strict_basket_identity=True,
    )


def count_substitute_output_entries(result: Any) -> int:
    """Total number of (h, p, q) candidate substitute entries materialized in RemovalAnalysisResult."""
    return sum(
        len(sub_map)
        for exp in result.household_exposures.values()
        for sub_map in exp.candidate_substitutes_by_product.values()
    )


def select_predefined_benchmark_queries(graph: AssortmentGraph) -> dict[str, Any]:
    """Deterministically select all benchmark queries BEFORE running any timed comparisons."""
    # Popularity tiers based on actual product degree d_P(p)
    # Zero-degree: Stage 5-6 SKU 30937 (d_P=0)
    # Low-degree: Stage 5-6 SKU 27479 (d_P=4)
    # Medium-degree (~P95 = 69): smallest active PRODUCT_ID with d_P == 69 and valid sub_commodity
    med_candidates = sorted(
        pid
        for pid in graph.active_product_ids
        if graph.product_degree(pid) == 69
        and graph.get_product_category_key(pid, "sub_commodity") is not None
    )
    med_pid = med_candidates[0]

    # High-degree: Stage 5-6 max-degree SKU 1082185 (BANANAS, d_P=2069)
    high_pid = 1082185

    # Multi-product removal pool (nested sizes 1, 2, 5, 10, 25) starting from Stage 5-6 deli cheese pair:
    # Start with [833598, 845975] (both in DELI / CHEESES / CHEESE: PROCESSED BULK),
    # then extend with moderate-degree SKUs (25 <= d_P <= 60) in DELI / CHEESES first (overlapping),
    # then deterministically by ascending PRODUCT_ID among moderate-degree SKUs.
    deli_cheese_extra = sorted(
        pid
        for pid in graph.active_product_ids
        if pid not in (833598, 845975)
        and graph.get_product(pid).department == "DELI"
        and graph.get_product(pid).commodity == "CHEESES"
        and 25 <= graph.product_degree(pid) <= 60
    )
    general_moderate = sorted(
        pid
        for pid in graph.active_product_ids
        if pid not in (833598, 845975)
        and pid not in deli_cheese_extra
        and 25 <= graph.product_degree(pid) <= 60
        and graph.get_product_category_key(pid, "sub_commodity") is not None
    )
    nested_pool = ([833598, 845975] + deli_cheese_extra + general_moderate)[:25]

    # Dispersed |R|=10 set: 10 moderate-degree SKUs (25 <= d_P <= 60) from 10 distinct composite sub_commodities
    dispersed_10: list[int] = []
    seen_sub_keys: set[tuple[str, ...]] = set()
    for pid in general_moderate:
        key = graph.get_product_category_key(pid, "sub_commodity")
        if key is not None and key not in seen_sub_keys:
            seen_sub_keys.add(key)
            dispersed_10.append(pid)
            if len(dispersed_10) == 10:
                break

    return {
        "popularity": {
            "zero_degree": [30937],
            "low_degree": [27479],
            "medium_degree": [med_pid],
            "high_degree": [high_pid],
        },
        "multi_removal": {
            "R_1": nested_pool[:1],
            "R_2_overlap": nested_pool[:2],
            "R_5_overlap": nested_pool[:5],
            "R_10_overlap": nested_pool[:10],
            "R_10_dispersed": dispersed_10,
            "R_25_mixed": nested_pool[:25],
        },
    }


def run_paired_query_benchmark(
    *,
    experiment_group: str,
    condition_id: str,
    dataset_fraction: float,
    n_transactions: int,
    n_households: int,
    indexed: IndexedAssortmentAnalyzer,
    baseline: FullScanAnalyzer,
    graph: AssortmentGraph,
    removal_ids: list[int],
    granularity: str,
    scenarios: tuple[SubstitutionScenario, ...],
    n_reps: int,
    raw_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Run 1 untimed warm-up + equivalence audit, then n_reps interleaved timed comparisons."""
    # Untimed warm-up + strict Falsification Line equivalence check (outside timed loop)
    idx_warm = indexed.analyze_removal(removal_ids, granularity=granularity, scenarios=scenarios)
    base_warm = baseline.analyze_removal(removal_ids, granularity=granularity, scenarios=scenarios)
    diffs = compare_analysis_results(
        idx_warm, base_warm, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL
    )
    if diffs:
        raise AssertionError(
            f"Equivalence failure during benchmark {condition_id}: {diffs[:5]}"
        )

    sum_degrees = sum(graph.product_degree(pid) for pid in set(removal_ids))
    sub_entries = count_substitute_output_entries(idx_warm)
    exposed_hh = idx_warm.exposed_household_count
    unbuffered_hh = idx_warm.unbuffered_household_count

    idx_times: list[float] = []
    base_times: list[float] = []

    # Interleaved execution: even rep = Indexed first; odd rep = Baseline first
    for rep in range(n_reps):
        if rep % 2 == 0:
            t0 = time.perf_counter()
            _ = indexed.analyze_removal(removal_ids, granularity=granularity, scenarios=scenarios)
            t_idx = time.perf_counter() - t0

            t1 = time.perf_counter()
            _ = baseline.analyze_removal(removal_ids, granularity=granularity, scenarios=scenarios)
            t_base = time.perf_counter() - t1
            order = "indexed_first"
        else:
            t1 = time.perf_counter()
            _ = baseline.analyze_removal(removal_ids, granularity=granularity, scenarios=scenarios)
            t_base = time.perf_counter() - t1

            t0 = time.perf_counter()
            _ = indexed.analyze_removal(removal_ids, granularity=granularity, scenarios=scenarios)
            t_idx = time.perf_counter() - t0
            order = "baseline_first"

        idx_times.append(t_idx)
        base_times.append(t_base)

        for algo_name, elapsed in (("indexed", t_idx), ("baseline", t_base)):
            raw_rows.append(
                {
                    "experiment_group": experiment_group,
                    "condition_id": condition_id,
                    "dataset_fraction": dataset_fraction,
                    "n_transactions": n_transactions,
                    "n_households": n_households,
                    "algorithm": algo_name,
                    "rep_index": rep + 1,
                    "run_order": order,
                    "granularity": granularity,
                    "n_removed": len(set(removal_ids)),
                    "n_scenarios": len(scenarios),
                    "exposed_households": exposed_hh,
                    "sum_removed_degrees": sum_degrees,
                    "substitute_output_entries": sub_entries,
                    "runtime_seconds": round(elapsed, 6),
                }
            )

    idx_stats = summarize_timings(idx_times)
    base_stats = summarize_timings(base_times)
    speedup_median = (
        round(base_stats["median_s"] / idx_stats["median_s"], 2)
        if idx_stats["median_s"] > 0
        else None
    )

    print(
        f"  [{experiment_group}] {condition_id}: "
        f"E(R)={exposed_hh}, idx_med={idx_stats['median_s']:.5f}s, "
        f"base_med={base_stats['median_s']:.3f}s, speedup={speedup_median}x (0 diffs)"
    )

    return {
        "experiment_group": experiment_group,
        "condition_id": condition_id,
        "dataset_fraction": dataset_fraction,
        "n_transactions": n_transactions,
        "n_households": n_households,
        "removal_ids": removal_ids,
        "n_removed": len(set(removal_ids)),
        "granularity": granularity,
        "n_scenarios": len(scenarios),
        "exposed_households": exposed_hh,
        "unbuffered_households": unbuffered_hh,
        "sum_removed_degrees": sum_degrees,
        "substitute_output_entries": sub_entries,
        "equivalence_verified": True,
        "discrepancy_count": 0,
        "indexed": idx_stats,
        "baseline": base_stats,
        "median_speedup_x": speedup_median,
    }


def generate_benchmark_figures(summary: dict[str, Any]) -> None:
    """Generate three clean, accurately labeled benchmark charts under reports/figures/."""
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update(
        {
            "figure.dpi": 150,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "grid.alpha": 0.25,
            "font.size": 9.5,
        }
    )

    # ------------------------------------------------------------------
    # Figure 1: Dataset-Size Scaling & Product Popularity Tiers
    # ------------------------------------------------------------------
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 4.8))

    scaling_cheese = summary["experiments"]["dataset_scaling"]["scale_multi_cheese"]
    tx_millions = [row["n_transactions"] / 1e6 for row in scaling_cheese]
    idx_med_s = [row["indexed"]["median_s"] for row in scaling_cheese]
    base_med_s = [row["baseline"]["median_s"] for row in scaling_cheese]

    axes[0].plot(tx_millions, base_med_s, marker="o", linewidth=2, color="#C53030", label="FullScanAnalyzer (Baseline)")
    axes[0].plot(tx_millions, idx_med_s, marker="s", linewidth=2, color="#2B6CB0", label="IndexedAssortmentAnalyzer")
    axes[0].set_yscale("log")
    axes[0].set_title("Query Runtime vs. Dataset Size (Log Scale)\nR = [833598, 845975], sub_commodity (5 reps)")
    axes[0].set_xlabel("Cleaned Transactions (Millions; 10%, 25%, 50%, 100% Nested HH)")
    axes[0].set_ylabel("Median Query Runtime (seconds, log10)")
    axes[0].legend(loc="center right")

    pop_order = ["zero_degree", "low_degree", "medium_degree", "high_degree"]
    pop_labels = [
        f"Zero\n(d=0)",
        f"Low\n(d={summary['experiments']['popularity']['low_degree']['exposed_households']})",
        f"Medium\n(d={summary['experiments']['popularity']['medium_degree']['exposed_households']})",
        f"High\n(d={summary['experiments']['popularity']['high_degree']['exposed_households']})",
    ]
    x = np.arange(len(pop_order))
    w = 0.36
    pop_idx = [summary["experiments"]["popularity"][k]["indexed"]["median_s"] for k in pop_order]
    pop_base = [summary["experiments"]["popularity"][k]["baseline"]["median_s"] for k in pop_order]
    pop_spd = [summary["experiments"]["popularity"][k]["median_speedup_x"] for k in pop_order]

    axes[1].bar(x - w / 2, pop_base, width=w, color="#C53030", alpha=0.88, label="FullScanAnalyzer")
    axes[1].bar(x + w / 2, pop_idx, width=w, color="#2B6CB0", alpha=0.92, label="IndexedAssortmentAnalyzer")
    axes[1].set_yscale("log")
    for i, spd in enumerate(pop_spd):
        axes[1].text(x[i], max(pop_base[i], pop_idx[i]) * 1.35, f"{spd:.0f}x", ha="center", va="bottom", fontweight="bold", fontsize=9)
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(pop_labels)
    axes[1].set_ylim(1e-5, max(pop_base) * 18.0)
    axes[1].set_title("Median Query Runtime by Product Popularity Tier (Log Scale)\nFull 2.58M-Row Dataset (sub_commodity)")
    axes[1].set_xlabel("Product Popularity Tier (Distinct Purchasing Households d)")
    axes[1].set_ylabel("Median Query Runtime (seconds, log10)")
    axes[1].legend(loc="upper left")

    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "benchmark_scaling_and_popularity.png")
    plt.close(fig)

    # ------------------------------------------------------------------
    # Figure 2: Multi-Product Removal Scaling & Category Granularity
    # ------------------------------------------------------------------
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 4.8))

    multi_keys = ["R_1", "R_2_overlap", "R_5_overlap", "R_10_overlap", "R_10_dispersed", "R_25_mixed"]
    multi_lbls = ["|R|=1", "|R|=2\n(ovlp)", "|R|=5\n(ovlp)", "|R|=10\n(ovlp)", "|R|=10\n(disp)", "|R|=25\n(mixed)"]
    xm = np.arange(len(multi_keys))
    m_base = [summary["experiments"]["multi_removal"][k]["baseline"]["median_s"] for k in multi_keys]
    m_idx = [summary["experiments"]["multi_removal"][k]["indexed"]["median_s"] for k in multi_keys]
    m_spd = [summary["experiments"]["multi_removal"][k]["median_speedup_x"] for k in multi_keys]

    axes[0].bar(xm - w / 2, m_base, width=w, color="#C53030", alpha=0.88, label="FullScanAnalyzer")
    axes[0].bar(xm + w / 2, m_idx, width=w, color="#2B6CB0", alpha=0.92, label="IndexedAssortmentAnalyzer")
    axes[0].set_yscale("log")
    for i, spd in enumerate(m_spd):
        axes[0].text(xm[i], m_base[i] * 1.3, f"{spd:.0f}x", ha="center", va="bottom", fontweight="bold", fontsize=8.5)
    axes[0].set_xticks(xm)
    axes[0].set_xticklabels(multi_lbls)
    axes[0].set_ylim(1e-3, max(m_base) * 4.5)
    axes[0].set_title("Multi-Product Removal Scaling (Log Scale)\nFull 2.58M-Row Dataset (sub_commodity)")
    axes[0].set_xlabel("Removal Set Size & Pattern")
    axes[0].set_ylabel("Median Query Runtime (seconds, log10)")
    axes[0].legend(loc="upper left")

    gran_items = [
        ("R=2\nsub_comm", summary["experiments"]["granularity_and_scenarios"]["R2_sub_commodity"]),
        ("R=2\ncommodity", summary["experiments"]["granularity_and_scenarios"]["R2_commodity"]),
        ("R=10\nsub_comm", summary["experiments"]["granularity_and_scenarios"]["R10_sub_commodity"]),
        ("R=10\ncommodity", summary["experiments"]["granularity_and_scenarios"]["R10_commodity"]),
    ]
    xg = np.arange(len(gran_items))
    g_idx_ms = [item[1]["indexed"]["median_s"] * 1000.0 for item in gran_items]
    g_subs = [item[1]["substitute_output_entries"] for item in gran_items]

    bars = axes[1].bar(xg, g_idx_ms, width=0.5, color=["#2B6CB0", "#4C51BF", "#2B6CB0", "#4C51BF"], alpha=0.9)
    for bar, ms, subs in zip(bars, g_idx_ms, g_subs):
        axes[1].text(
            bar.get_x() + bar.get_width() / 2,
            ms + max(g_idx_ms) * 0.03,
            f"{ms:.1f} ms\n({subs:,} sub edges)",
            ha="center",
            va="bottom",
            fontsize=8.5,
        )
    axes[1].set_xticks(xg)
    axes[1].set_xticklabels([item[0] for item in gran_items])
    axes[1].set_ylim(0, max(g_idx_ms) * 1.28)
    axes[1].set_title("Indexed Query Cost vs. Category Granularity\nLarger Categories Increase Candidate Intersections & Output Size")
    axes[1].set_xlabel("Removal Set & Composite Category Granularity")
    axes[1].set_ylabel("Indexed Median Query Runtime (milliseconds)")

    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "benchmark_multi_removal_and_granularity.png")
    plt.close(fig)

    # ------------------------------------------------------------------
    # Figure 3: Amortized Break-Even Projection & Memory Diagnostics
    # ------------------------------------------------------------------
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 4.8))

    b_index = summary["amortized_breakeven"]["build_cost_indexed_s"]
    b_full = summary["amortized_breakeven"]["build_cost_baseline_s"]
    n_grid = np.arange(0, 21)

    for key, label, color, ls in (
        ("low_degree", "Low-Degree Query (d=4)", "#2F855A", "--"),
        ("mixed_interactive_workload", "Mixed Interactive Workload", "#2B6CB0", "-"),
        ("high_degree", "High-Degree Query (d=2,069)", "#C53030", "-."),
    ):
        wk = summary["amortized_breakeven"]["workloads"][key]
        c_full = b_full + n_grid * wk["t_full_median_s"]
        c_idx = b_index + n_grid * wk["t_index_median_s"]
        n_star = wk["breakeven"]["breakeven_n"]
        axes[0].plot(n_grid, c_full, color=color, linestyle=ls, linewidth=2, label=f"FullScan: {label}")
        if key == "mixed_interactive_workload":
            axes[0].plot(n_grid, c_idx, color="#1A202C", linestyle="-", linewidth=2.2, label=f"Indexed (Build {b_index:.1f}s + queries)")
            if n_star is not None and n_star <= 20:
                y_star = b_index + n_star * wk["t_index_median_s"]
                axes[0].scatter([n_star], [y_star], color="#D69E2E", s=70, zorder=5)
                axes[0].annotate(
                    f"Mixed break-even\nn* = {n_star} queries",
                    xy=(n_star, y_star),
                    xytext=(n_star + 2.2, y_star + 18),
                    arrowprops={"arrowstyle": "->", "color": "#4A5568"},
                    fontsize=8.5,
                    fontweight="bold",
                )

    axes[0].set_ylim(0, 95)
    axes[0].set_title("Analytical Projection: Total Cost C(n) = B + n * t\n(Excludes Common Data Ingestion Cost)")
    axes[0].set_xlabel("Number of Queries Executed (n)")
    axes[0].set_ylabel("Projected Cumulative Runtime (seconds)")
    axes[0].legend(loc="upper left", fontsize=8.0)

    mem = summary["memory_diagnostics_tracemalloc"]
    mem_labels = [
        "Graph Build\nPeak Heap",
        "Graph\nPersistent Heap",
        "Baseline Peak\n(Low d=4)",
        "Indexed Peak\n(Low d=4)",
        "Baseline Peak\n(High d=2069)",
        "Indexed Peak\n(High d=2069)",
    ]
    mem_vals = [
        mem["graph_build_peak_mb"],
        mem["graph_persistent_mb"],
        mem["queries"]["low_degree"]["baseline_query_peak_mb"],
        mem["queries"]["low_degree"]["indexed_query_peak_mb"],
        mem["queries"]["high_degree"]["baseline_query_peak_mb"],
        mem["queries"]["high_degree"]["indexed_query_peak_mb"],
    ]
    mem_colors = ["#805AD5", "#2B6CB0", "#E53E3E", "#38A169", "#C53030", "#2F855A"]
    xm2 = np.arange(len(mem_labels))
    mbars = axes[1].bar(xm2, mem_vals, width=0.58, color=mem_colors, alpha=0.9)
    for bar, val in zip(mbars, mem_vals):
        axes[1].text(
            bar.get_x() + bar.get_width() / 2,
            val + max(mem_vals) * 0.02,
            f"{val:.1f} MB",
            ha="center",
            va="bottom",
            fontsize=8.0,
        )
    axes[1].set_xticks(xm2)
    axes[1].set_xticklabels(mem_labels, fontsize=8.2)
    axes[1].set_ylim(0, max(mem_vals) * 1.18)
    axes[1].set_title("Python Heap Memory Diagnostics (tracemalloc, Separate Pass)\nNot Whole-Process RSS")
    axes[1].set_ylabel("Traced Python Heap (MB)")

    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "benchmark_breakeven_and_memory.png")
    plt.close(fig)


def main() -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    product_path = RAW_DIR / "product.csv"
    trans_path = RAW_DIR / "transaction_data.csv"

    raw_rows: list[dict[str, Any]] = []
    scenarios_default = default_scenarios()
    scenarios_single = (SubstitutionScenario.partial_substitution(0.50),)
    scenarios_11 = (
        SubstitutionScenario.conservative(),
        *(SubstitutionScenario.partial_substitution(i / 10.0) for i in range(1, 10)),
        SubstitutionScenario.binary_optimistic(),
    )

    rss_start = get_process_rss_mb()

    # ------------------------------------------------------------------
    # Experiment 1: Ingestion, Initialization & Graph Construction (100%)
    # ------------------------------------------------------------------
    print("=== Experiment 1: Initialization & Build Costs (100% dataset) ===")
    # 1 warm-up ingestion
    full_dataset = load_and_clean_data(product_path, trans_path)
    ingest_times: list[float] = []
    for _ in range(COSTLY_REPS):
        t0 = time.perf_counter()
        full_dataset = load_and_clean_data(product_path, trans_path)
        ingest_times.append(time.perf_counter() - t0)

    rss_after_ingest = get_process_rss_mb()

    # FullScanAnalyzer init (1 warm-up + 5 reps)
    baseline_full = FullScanAnalyzer(full_dataset)
    base_init_times: list[float] = []
    for _ in range(STANDARD_REPS):
        t0 = time.perf_counter()
        baseline_full = FullScanAnalyzer(full_dataset)
        base_init_times.append(time.perf_counter() - t0)

    # AssortmentGraph build (1 warm-up + 3 reps)
    graph_full = AssortmentGraph.from_cleaned_dataset(full_dataset)
    graph_build_times: list[float] = []
    for _ in range(COSTLY_REPS):
        t0 = time.perf_counter()
        graph_full = AssortmentGraph.from_cleaned_dataset(full_dataset)
        graph_build_times.append(time.perf_counter() - t0)

    rss_after_graph = get_process_rss_mb()

    # IndexedAssortmentAnalyzer init (1 warm-up + 5 reps)
    indexed_full = IndexedAssortmentAnalyzer(graph_full)
    idx_init_times: list[float] = []
    for _ in range(STANDARD_REPS):
        t0 = time.perf_counter()
        indexed_full = IndexedAssortmentAnalyzer(graph_full)
        idx_init_times.append(time.perf_counter() - t0)

    # Optional graph invariant audit (1 warm-up + 3 reps)
    graph_full.verify_invariants()
    audit_times: list[float] = []
    for _ in range(COSTLY_REPS):
        t0 = time.perf_counter()
        graph_full.verify_invariants()
        audit_times.append(time.perf_counter() - t0)

    init_summary = {
        "data_ingestion_and_cleaning": summarize_timings(ingest_times),
        "full_scan_init": summarize_timings(base_init_times),
        "assortment_graph_build": summarize_timings(graph_build_times),
        "indexed_analyzer_init": summarize_timings(idx_init_times),
        "optional_graph_invariant_audit": summarize_timings(audit_times),
    }
    print(
        f"  Ingestion med={init_summary['data_ingestion_and_cleaning']['median_s']:.3f}s | "
        f"Graph build med={init_summary['assortment_graph_build']['median_s']:.3f}s | "
        f"FullScan init med={init_summary['full_scan_init']['median_s']:.5f}s"
    )

    # Predefine all benchmark queries deterministically before timing
    selected = select_predefined_benchmark_queries(graph_full)

    # ------------------------------------------------------------------
    # Experiment 2: Nested Household Dataset-Size Scaling (10%, 25%, 50%, 100%)
    # ------------------------------------------------------------------
    print("=== Experiment 2: Nested Household Dataset-Size Scaling ===")
    rng = random.Random(BENCHMARK_SEED)
    shuffled_hh = sorted(graph_full.household_ids)
    rng.shuffle(shuffled_hh)

    subset_profiles: list[dict[str, Any]] = []
    scale_cheese_results: list[dict[str, Any]] = []
    scale_bread_results: list[dict[str, Any]] = []

    for frac in SUBSET_FRACTIONS:
        if frac == 1.0:
            sub_ds = full_dataset
            sub_graph = graph_full
            sub_build_stats = init_summary["assortment_graph_build"]
            sub_base = baseline_full
            sub_idx = indexed_full
        else:
            k_hh = int(round(len(shuffled_hh) * frac))
            sub_ds = make_nested_household_subset(full_dataset, set(shuffled_hh[:k_hh]))
            # Warm-up + 3 timed builds
            sub_graph = AssortmentGraph.from_cleaned_dataset(sub_ds)
            sb_times: list[float] = []
            for _ in range(COSTLY_REPS):
                t0 = time.perf_counter()
                sub_graph = AssortmentGraph.from_cleaned_dataset(sub_ds)
                sb_times.append(time.perf_counter() - t0)
            sub_build_stats = summarize_timings(sb_times)
            sub_base = FullScanAnalyzer(sub_ds)
            sub_idx = IndexedAssortmentAnalyzer(sub_graph)

        subset_profiles.append(
            {
                "fraction": frac,
                "n_households": sub_graph.household_count,
                "n_transactions": len(sub_ds.transactions),
                "catalog_products": sub_graph.catalog_product_count,
                "active_products": sub_graph.active_product_count,
                "n_edges": sub_graph.edge_count,
                "density_active": round(sub_graph.density_active, 6),
                "graph_build": sub_build_stats,
            }
        )

        scale_cheese_results.append(
            run_paired_query_benchmark(
                experiment_group="dataset_scaling",
                condition_id=f"scale_{int(frac * 100)}pct_cheese_R2",
                dataset_fraction=frac,
                n_transactions=len(sub_ds.transactions),
                n_households=sub_graph.household_count,
                indexed=sub_idx,
                baseline=sub_base,
                graph=sub_graph,
                removal_ids=[833598, 845975],
                granularity="sub_commodity",
                scenarios=scenarios_default,
                n_reps=STANDARD_REPS,
                raw_rows=raw_rows,
            )
        )
        scale_bread_results.append(
            run_paired_query_benchmark(
                experiment_group="dataset_scaling",
                condition_id=f"scale_{int(frac * 100)}pct_bread_R1",
                dataset_fraction=frac,
                n_transactions=len(sub_ds.transactions),
                n_households=sub_graph.household_count,
                indexed=sub_idx,
                baseline=sub_base,
                graph=sub_graph,
                removal_ids=[27479],
                granularity="sub_commodity",
                scenarios=scenarios_default,
                n_reps=STANDARD_REPS,
                raw_rows=raw_rows,
            )
        )

    # ------------------------------------------------------------------
    # Experiment 3: Product Popularity Tiers (100% dataset)
    # ------------------------------------------------------------------
    print("=== Experiment 3: Product Popularity Tiers (100% dataset) ===")
    pop_results: dict[str, Any] = {}
    for tier_name, pids in selected["popularity"].items():
        reps = COSTLY_REPS if tier_name == "high_degree" else STANDARD_REPS
        pop_results[tier_name] = run_paired_query_benchmark(
            experiment_group="popularity_tiers",
            condition_id=f"pop_{tier_name}_{pids[0]}",
            dataset_fraction=1.0,
            n_transactions=len(full_dataset.transactions),
            n_households=graph_full.household_count,
            indexed=indexed_full,
            baseline=baseline_full,
            graph=graph_full,
            removal_ids=pids,
            granularity="sub_commodity",
            scenarios=scenarios_default,
            n_reps=reps,
            raw_rows=raw_rows,
        )

    # ------------------------------------------------------------------
    # Experiment 4: Multiple-Product Removal Scaling (100% dataset)
    # ------------------------------------------------------------------
    print("=== Experiment 4: Multi-Product Removal Scaling (100% dataset) ===")
    multi_results: dict[str, Any] = {}
    for label, pids in selected["multi_removal"].items():
        reps = COSTLY_REPS if len(pids) >= 25 else STANDARD_REPS
        multi_results[label] = run_paired_query_benchmark(
            experiment_group="multi_product_removal",
            condition_id=f"multi_{label}",
            dataset_fraction=1.0,
            n_transactions=len(full_dataset.transactions),
            n_households=graph_full.household_count,
            indexed=indexed_full,
            baseline=baseline_full,
            graph=graph_full,
            removal_ids=pids,
            granularity="sub_commodity",
            scenarios=scenarios_default,
            n_reps=reps,
            raw_rows=raw_rows,
        )

    # ------------------------------------------------------------------
    # Experiment 5: Category Granularity & Scenario-Count Sensitivity
    # ------------------------------------------------------------------
    print("=== Experiment 5: Granularity & Scenario-Count Sensitivity ===")
    gran_scen_results: dict[str, Any] = {
        "R2_sub_commodity": multi_results["R_2_overlap"],
        "R2_commodity": run_paired_query_benchmark(
            experiment_group="granularity_sensitivity",
            condition_id="gran_R2_commodity",
            dataset_fraction=1.0,
            n_transactions=len(full_dataset.transactions),
            n_households=graph_full.household_count,
            indexed=indexed_full,
            baseline=baseline_full,
            graph=graph_full,
            removal_ids=selected["multi_removal"]["R_2_overlap"],
            granularity="commodity",
            scenarios=scenarios_default,
            n_reps=STANDARD_REPS,
            raw_rows=raw_rows,
        ),
        "R10_sub_commodity": multi_results["R_10_overlap"],
        "R10_commodity": run_paired_query_benchmark(
            experiment_group="granularity_sensitivity",
            condition_id="gran_R10_commodity",
            dataset_fraction=1.0,
            n_transactions=len(full_dataset.transactions),
            n_households=graph_full.household_count,
            indexed=indexed_full,
            baseline=baseline_full,
            graph=graph_full,
            removal_ids=selected["multi_removal"]["R_10_overlap"],
            granularity="commodity",
            scenarios=scenarios_default,
            n_reps=STANDARD_REPS,
            raw_rows=raw_rows,
        ),
        "R2_1_scenario": run_paired_query_benchmark(
            experiment_group="scenario_count_sensitivity",
            condition_id="scen_R2_1_scenario",
            dataset_fraction=1.0,
            n_transactions=len(full_dataset.transactions),
            n_households=graph_full.household_count,
            indexed=indexed_full,
            baseline=baseline_full,
            graph=graph_full,
            removal_ids=selected["multi_removal"]["R_2_overlap"],
            granularity="sub_commodity",
            scenarios=scenarios_single,
            n_reps=STANDARD_REPS,
            raw_rows=raw_rows,
        ),
        "R2_11_scenarios": run_paired_query_benchmark(
            experiment_group="scenario_count_sensitivity",
            condition_id="scen_R2_11_scenarios",
            dataset_fraction=1.0,
            n_transactions=len(full_dataset.transactions),
            n_households=graph_full.household_count,
            indexed=indexed_full,
            baseline=baseline_full,
            graph=graph_full,
            removal_ids=selected["multi_removal"]["R_2_overlap"],
            granularity="sub_commodity",
            scenarios=scenarios_11,
            n_reps=STANDARD_REPS,
            raw_rows=raw_rows,
        ),
    }

    # ------------------------------------------------------------------
    # Experiment 6: Separate Memory Diagnostics (tracemalloc + RSS)
    # ------------------------------------------------------------------
    print("=== Experiment 6: Separate Memory Diagnostics (tracemalloc + RSS) ===")
    gc.collect()
    tracemalloc.start()
    _traced_g = AssortmentGraph.from_cleaned_dataset(full_dataset)
    g_curr, g_peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    del _traced_g
    gc.collect()

    query_mem: dict[str, Any] = {}
    for q_label, pids in (
        ("low_degree", selected["popularity"]["low_degree"]),
        ("medium_multi_R2", selected["multi_removal"]["R_2_overlap"]),
        ("high_degree", selected["popularity"]["high_degree"]),
    ):
        gc.collect()
        tracemalloc.start()
        _idx_r = indexed_full.analyze_removal(pids, granularity="sub_commodity", scenarios=scenarios_default)
        idx_curr, idx_peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        del _idx_r
        gc.collect()

        tracemalloc.start()
        _base_r = baseline_full.analyze_removal(pids, granularity="sub_commodity", scenarios=scenarios_default)
        base_curr, base_peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        del _base_r
        gc.collect()

        query_mem[q_label] = {
            "removal_ids": pids,
            "indexed_result_retained_mb": round(idx_curr / (1024 * 1024), 4),
            "indexed_query_peak_mb": round(idx_peak / (1024 * 1024), 4),
            "baseline_result_retained_mb": round(base_curr / (1024 * 1024), 4),
            "baseline_query_peak_mb": round(base_peak / (1024 * 1024), 4),
        }

    rss_end = get_process_rss_mb()

    # ------------------------------------------------------------------
    # Experiment 7: Amortized Total Cost & Exact Break-Even Analysis
    # ------------------------------------------------------------------
    print("=== Experiment 7: Amortized Cost & Break-Even Analysis ===")
    b_full = init_summary["full_scan_init"]["median_s"]
    b_index = (
        init_summary["assortment_graph_build"]["median_s"]
        + init_summary["indexed_analyzer_init"]["median_s"]
    )

    # Representative mixed interactive workload (analytical projection):
    # 50% low-degree + 30% medium-degree + 15% multi-product overlap (R=5) + 5% high-degree
    mix_weights = (
        ("low_degree", 0.50, pop_results["low_degree"]),
        ("medium_degree", 0.30, pop_results["medium_degree"]),
        ("multi_R5_overlap", 0.15, multi_results["R_5_overlap"]),
        ("high_degree", 0.05, pop_results["high_degree"]),
    )
    t_full_mix = sum(w * r["baseline"]["median_s"] for _, w, r in mix_weights)
    t_idx_mix = sum(w * r["indexed"]["median_s"] for _, w, r in mix_weights)

    breakeven_workloads: dict[str, Any] = {}
    for w_label, rec in (
        ("zero_degree", pop_results["zero_degree"]),
        ("low_degree", pop_results["low_degree"]),
        ("medium_degree", pop_results["medium_degree"]),
        ("high_degree", pop_results["high_degree"]),
        ("multi_R2_overlap", multi_results["R_2_overlap"]),
        ("multi_R5_overlap", multi_results["R_5_overlap"]),
        ("multi_R25_mixed", multi_results["R_25_mixed"]),
    ):
        t_f = rec["baseline"]["median_s"]
        t_i = rec["indexed"]["median_s"]
        breakeven_workloads[w_label] = {
            "t_full_median_s": t_f,
            "t_index_median_s": t_i,
            "breakeven": compute_breakeven_queries(b_full, t_f, b_index, t_i),
        }

    breakeven_workloads["mixed_interactive_workload"] = {
        "composition": "50% low_degree + 30% medium_degree + 15% multi_R5_overlap + 5% high_degree (analytical projection)",
        "t_full_median_s": round(t_full_mix, 6),
        "t_index_median_s": round(t_idx_mix, 6),
        "breakeven": compute_breakeven_queries(b_full, t_full_mix, b_index, t_idx_mix),
    }

    summary: dict[str, Any] = {
        "environment": {
            "python_version": sys.version.split()[0],
            "pandas_version": pd.__version__,
            "numpy_version": np.__version__,
            "platform": platform.platform(),
            "processor": platform.processor(),
            "cpu_count_logical": os.cpu_count(),
            "timer": "time.perf_counter()",
            "benchmark_seed": BENCHMARK_SEED,
        },
        "methodology": {
            "warmup_runs_per_condition": 1,
            "standard_repetitions": STANDARD_REPS,
            "costly_repetitions": COSTLY_REPS,
            "run_order_strategy": "Interleaved alternating order (even reps: Indexed first; odd reps: Baseline first).",
            "equivalence_tolerance": {"rel_tol": FLOAT_REL_TOL, "abs_tol": FLOAT_ABS_TOL},
            "all_benchmark_conditions_equivalent": True,
        },
        "initialization_and_build": init_summary,
        "dataset_subset_profiles": subset_profiles,
        "experiments": {
            "dataset_scaling": {
                "scale_multi_cheese": scale_cheese_results,
                "scale_low_bread": scale_bread_results,
            },
            "popularity": pop_results,
            "multi_removal": multi_results,
            "granularity_and_scenarios": gran_scen_results,
        },
        "memory_diagnostics_tracemalloc": {
            "note": (
                "Measured via tracemalloc in a separate untraced pass (Python heap allocations only, "
                "NOT whole-process resident memory). Optional Windows GetProcessMemoryInfo RSS probe "
                "is recorded under process_rss_mb when available (null if unmeasured)."
            ),
            "graph_persistent_mb": round(g_curr / (1024 * 1024), 2),
            "graph_build_peak_mb": round(g_peak / (1024 * 1024), 2),
            "queries": query_mem,
            "process_rss_mb": {
                "start_of_script": rss_start,
                "after_data_ingestion": rss_after_ingest,
                "after_graph_build": rss_after_graph,
                "end_of_script": rss_end,
            },
        },
        "amortized_breakeven": {
            "note": (
                "Analytical projection C(n) = B + n * t using measured build/init costs and median query times. "
                "Common data_ingestion_and_cleaning cost is excluded symmetrically from both B_full and B_index."
            ),
            "build_cost_baseline_s": round(b_full, 6),
            "build_cost_indexed_s": round(b_index, 6),
            "workloads": breakeven_workloads,
        },
    }

    # Save raw CSV
    csv_path = REPORTS_DIR / "benchmark_results.csv"
    if raw_rows:
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(raw_rows[0].keys()))
            writer.writeheader()
            writer.writerows(raw_rows)

    # Save summary JSON
    json_path = REPORTS_DIR / "benchmark_summary.json"
    with json_path.open("w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print("Generating Stage 7 benchmark visualizations...")
    generate_benchmark_figures(summary)

    print(f"Saved raw CSV:     {csv_path} ({len(raw_rows)} measured rows)")
    print(f"Saved summary:     {json_path}")
    print(f"Saved figures to:  {FIGURES_DIR}")
    print(
        f"Mixed workload break-even: n* = "
        f"{breakeven_workloads['mixed_interactive_workload']['breakeven']['breakeven_n']} queries"
    )


if __name__ == "__main__":
    main()
