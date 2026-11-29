# Formal Comparative Performance Benchmark Report (`reports/benchmarks.md`)

**Project:** Retail Assortment Risk Analysis under Consumer Substitution Uncertainty (SI 507 Capstone)  
**Stage:** Stage 7 — Correctness Hardening and Formal Comparative Performance Benchmarking  
**Date:** 2026-11-27  
**Reproducibility Script:** [`scripts/run_benchmarks.py`](../scripts/run_benchmarks.py)  
**Raw Per-Repetition Timings:** [`reports/benchmark_results.csv`](benchmark_results.csv) (`212` measured rows)  
**Structured Summary:** [`reports/benchmark_summary.json`](benchmark_summary.json)

> **Experimental Integrity Notice:**  
> Every runtime, speedup, memory figure, and subset profile in this report was measured directly on the cleaned dunnhumby *The Complete Journey* dataset (`2,581,266` cleaned transactions, `2,500` households, `92,353` catalog SKUs, `1,395,171` unique edges) inside the project virtual environment (`.venv`). Both `IndexedAssortmentAnalyzer` and `FullScanAnalyzer` received identical validated inputs, ran without any persistent cross-query cache, produced identical full `RemovalAnalysisResult` objects verified to **0 discrepancies** (`rel_tol=1e-9, abs_tol=1e-9`), and are reported with full dispersion statistics (median, mean, std, IQR, min, max), including unfavorable break-even regimes and OS/thermal variance observed during the run.

---

## 1. Experimental Environment and Methodology

### 1.1 Hardware and Software Environment
| Component | Observed Value |
|---|---|
| Operating System | `Windows-11-10.0.26200-SP0` |
| Processor | `Intel64 Family 6 Model 197 Stepping 2, GenuineIntel` (`14` logical CPUs) |
| Python Interpreter | `3.13.15` (project-local `.venv`) |
| Core Libraries | `pandas 3.1.1`, `numpy 2.5.5`, `matplotlib 3.11.2`, `pytest 9.2.0` |
| High-Resolution Timer | `time.perf_counter()` (monotonic wall-clock) |
| Deterministic Seed | `BENCHMARK_SEED = 20260507` |

### 1.2 Benchmark Protocol and Fairness Controls
1. **Identical Inputs and Full Semantic Output Contract:** Both `IndexedAssortmentAnalyzer` (backed by `AssortmentGraph`) and the independent index-free `FullScanAnalyzer` execute against the exact same `CleanedDataset`, removal set $R$, hierarchical composite category granularity $\ell$, and `SubstitutionScenario` suite $\Sigma$, returning complete validated `RemovalAnalysisResult` instances.
2. **Zero Persistent Cross-Query Caching:** Neither analyzer caches query results across calls; every timed repetition computes the result from scratch.
3. **Warm-Up & Mandatory Differential Verification (Outside Timed Loop):** Each condition runs `1` untimed warm-up execution of both engines followed by `compare_analysis_results(..., rel_tol=1e-9, abs_tol=1e-9)`. Every single one of the **22 timed query conditions** passed with **`discrepancy_count == 0`** (`all_benchmark_conditions_equivalent: true`).
4. **Interleaved Alternating Order:** Repetitions alternate execution order (`even` reps: Indexed → Baseline; `odd` reps: Baseline → Indexed) to mitigate ordering bias and thermal drift.
5. **Repetition Policy:** `5` measured repetitions (`STANDARD_REPS`) for fast/moderate queries and analyzer initializations; `3` measured repetitions (`COSTLY_REPS`) for full-dataset ingestion, graph builds, invariant audits, `high_degree` (`1082185`), and `R_25_mixed`. All timings summarize **median and IQR** (primary robust estimators) alongside mean, std, min, and max.
6. **Isolated Memory Pass:** `tracemalloc` is **never** enabled during wall-clock timing runs; Python heap diagnostics are collected in a dedicated post-timing pass so allocation hooks do not distort wall-clock runtimes.
7. **Deterministic Predefined Queries:** All benchmark queries were selected programmatically from `AssortmentGraph` properties *before* running any timed comparisons.

---

## 2. Experiment 1: One-Time Initialization, Build, and Audit Costs (100% Dataset)

| Component | Reps | Median (s) | Mean (s) | Std (s) | IQR (s) | Min (s) | Max (s) | Role in Cost Comparison |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `load_and_clean_data` (CSV ingest & R1–R8) | 3 | **9.558** | 9.411 | 1.038 | 1.030 | 8.308 | 10.368 | Common prerequisite (excluded symmetrically from break-even) |
| `FullScanAnalyzer(dataset)` init ($B_{\text{full}}$) | 5 | **0.00832** | 0.00832 | 0.00016 | 0.00021 | 0.00809 | 0.00849 | Baseline one-time setup (`O(|P|)` catalog dict copy) |
| `AssortmentGraph.from_cleaned_dataset` ($B_{\text{graph}}$) | 3 | **11.033** | 18.899 | 14.362 | 12.644 | 10.189 | 35.476 | Indexed one-time build (`O(|T| + |P|)`) |
| `IndexedAssortmentAnalyzer(graph)` init | 5 | **0.00000** | 0.000001 | 0.000001 | 0.000001 | 0.00000 | 0.000002 | Negligible (`< 0.002 ms`) |
| `graph.verify_invariants()` (optional audit) | 3 | **2.918** | 2.947 | 0.080 | 0.076 | 2.885 | 3.037 | Optional validation audit (not executed during normal queries) |

**Build-Variance Transparency Note:** The three measured `AssortmentGraph` build samples were `[35.476s, 10.189s, 11.033s]`. The first timed repetition experienced a transient Windows OS/GC scheduling spike (`35.476s`), while the remaining two repetitions (`10.189s`, `11.033s`) matched Stage 4's independent untraced build (`10.942s`). Using the **median (`11.033s`)** prevents a single OS outlier from distorting break-even calculations, while reporting the full sample range transparently preserves the observed variance.

---

## 3. Experiment 2: Nested Household Dataset-Size Scaling (`10%`, `25%`, `50%`, `100%`)

Households were shuffled once with `BENCHMARK_SEED = 20260507` and nested (`10% ⊂ 25% ⊂ 50% ⊂ 100%`) while preserving the full `92,353`-SKU catalog so every household's complete 2-year basket history remained intact.

### 3.1 Subset Profiles and Graph Construction Scaling

| Fraction | Households ($|H|$) | Cleaned Rows ($|T|$) | Active SKUs ($|P_{\text{act}}|$) | Unique Edges ($|E|$) | Active Density | Graph Build Median (s) | Build Range (s) |
|---:|---:|---:|---:|---:|---:|---:|---|
| 10% | 250 | 260,440 | 34,752 | 137,075 | 0.015778 | **0.740** | `[0.718, 1.314]` |
| 25% | 625 | 661,530 | 51,704 | 351,495 | 0.010877 | **2.660** | `[1.954, 2.697]` |
| 50% | 1,250 | 1,272,144 | 67,178 | 684,678 | 0.008154 | **5.035** | `[4.894, 6.413]` |
| 100% | 2,500 | 2,581,266 | 92,015 | 1,395,171 | 0.006065 | **11.033** | `[10.189, 35.476]` |

From `10%` to `100%`, $|T|$ grows `9.91×` and $|E|$ grows `10.18×`, while median graph build time grows `14.91×` (`0.740s → 11.033s`), reflecting expected $O(|T| + |P|)$ scaling plus L3-cache/hash-table resize effects as the graph crosses hundreds of megabytes.

### 3.2 Query Runtime Scaling Across Dataset Sizes (`sub_commodity`, 5 reps, 0 diffs)

| Query | Fraction | $|T|$ | $|E(R)|$ | Indexed Median (ms) | Indexed IQR (ms) | Baseline Median (ms) | Baseline IQR (ms) | Median Speedup |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `R=[833598, 845975]` | 10% | 260,440 | 11 | **0.393** | 0.150 | **126.77** | 2.25 | **322.6×** |
| `R=[833598, 845975]` | 25% | 661,530 | 25 | **0.748** | 0.271 | **332.34** | 3.22 | **444.3×** |
| `R=[833598, 845975]` | 50% | 1,272,144 | 45 | **1.329** | 0.416 | **567.47** | 23.64 | **427.0×** |
| `R=[833598, 845975]` | 100% | 2,581,266 | 88 | **2.281** | 0.625 | **1,017.01** | 3.21 | **445.9×** |
| `R=[27479]` (Bread) | 10% | 260,440 | 0 | **0.046** | 0.034 | **69.69** | 2.12 | **1,515.0×** |
| `R=[27479]` (Bread) | 25% | 661,530 | 0 | **0.057** | 0.059 | **179.63** | 1.47 | **3,151.5×** |
| `R=[27479]` (Bread) | 50% | 1,272,144 | 2 | **0.180** | 0.124 | **439.19** | 9.18 | **2,439.9×** |
| `R=[27479]` (Bread) | 100% | 2,581,266 | 4 | **0.255** | 0.127 | **689.65** | 6.81 | **2,704.5×** |

**Scaling Interpretation:**
- For `R=[27479]`, $|E(R)|$ remains tiny (`0 → 4` households), yet `FullScanAnalyzer` still grows `9.90×` (`69.7 ms → 689.7 ms`) almost identically to the `9.91×` growth in $|T|$, confirming its $\Theta(|T|)$ Pass 1 floor even when exposure is near zero.
- For `R=[833598, 845975]`, $|E(R)|$ grows `8.0×` (`11 → 88`) as more households enter the nested sample, so `IndexedAssortmentAnalyzer` grows `5.8×` (`0.393 ms → 2.281 ms`) while remaining ~`446×` faster than the baseline at full scale.

---

## 4. Experiment 3: Product Popularity Tiers (100% Dataset, `sub_commodity`)

| Popularity Tier | `PRODUCT_ID` | $|E(R)|$ (`d_P`) | Sub Output Entries | Reps | Indexed Median (ms) | Indexed IQR (ms) | Baseline Median (s) | Baseline Range (s) | Median Speedup |
|---|---|---:|---:|---:|---:|---:|---:|---|---:|
| Zero-degree | `30937` | 0 | 0 | 5 | **0.066** | 0.029 | **0.497** | `[0.487, 1.658]` | **7,526.3×** |
| Low-degree | `27479` | 4 | 26 | 5 | **0.759** | 1.043 | **1.542** | `[0.987, 2.306]` | **2,031.5×** |
| Medium-degree (~P95) | `818980` | 69 | 145 | 5 | **5.799** | 0.203 | **2.727** | `[1.020, 3.064]` | **470.2×** |
| High-degree (Max) | `1082185` (`BANANAS`) | 2,069 | 274 | 3 | **46.846** | 2.749 | **5.512** | `[3.739, 16.911]` | **117.7×** |

![Dataset-Size Scaling and Product Popularity Tiers](figures/benchmark_scaling_and_popularity.png)

**Complexity Reconciliation:** Indexed runtime scales strictly with product reach $|E(R)|$: `0.066 ms` (`0` HH) → `0.759 ms` (`4` HH) → `5.799 ms` (`69` HH) → `46.85 ms` (`2,069` HH). As $|E(R)|$ rises to `82.76%` of all households (`1082185`), the speedup compresses from `7,526×` down to `117.7×`—proving empirically why structural sparsity ($|T| / \bar{d}_P \approx 170,241\times$) must **never** be confused with actual wall-clock query speedup.

---

## 5. Experiment 4: Multiple-Product Removal Scaling (100% Dataset, `sub_commodity`)

| Condition | $|R|$ | Pattern | $|E(R)|$ | $\sum_{p \in R} d_P(p)$ | Sub Entries | Reps | Indexed Median (ms) | Indexed Range (ms) | Baseline Median (s) | Baseline Range (s) | Median Speedup |
|---|---:|---|---:|---:|---:|---:|---:|---|---:|---|---:|
| `R_1` | 1 | Single cheese SKU | 51 | 51 | 95 | 5 | **5.250** | `[3.83, 8.74]` | **4.405** | `[3.269, 5.252]` | **839.0×** |
| `R_2_overlap` | 2 | Same sub-commodity | 88 | 94 | 161 | 5 | **6.517** | `[2.17, 8.66]` | **4.611** | `[1.171, 5.761]` | **707.5×** |
| `R_5_overlap` | 5 | Same commodity | 180 | 203 | 578 | 5 | **6.838** | `[6.08, 38.13]` | **1.372** | `[1.262, 5.890]` | **200.7×** |
| `R_10_overlap` | 10 | Overlapping deli | 319 | 404 | 1,240 | 5 | **71.414** | `[11.32, 76.94]` | **7.558** | `[2.277, 8.490]` | **105.8×** |
| `R_10_dispersed` | 10 | 10 distinct sub-comm | 345 | 370 | 1,574 | 5 | **59.468** | `[14.35, 85.13]` | **7.545** | `[2.175, 8.418]` | **126.9×** |
| `R_25_mixed` | 25 | Mixed moderate pool | 588 | 942 | 2,515 | 3 | **154.790** | `[145.26, 160.29]` | **10.244** | `[10.126, 15.027]` | **66.2×** |

**Key Observations:**
1. As $|R|$ expands from `1 → 25`, $|E(R)|$ expands from `51 → 588` and materialized substitute entries grow `26.5×` (`95 → 2,515`). Indexed runtime grows from `5.25 ms` to `154.79 ms` (remaining well within interactive sub-second responsiveness), while Baseline runtime rises from `4.41s` to `10.24s` as Pass 2 tracks distinct-basket sets for `588` exposed households.
2. **Honest Variance Disclosure:** On a Windows laptop under a continuous 14-minute workload, CPU power/thermal states shifted noticeably between early and mid-run blocks—for example, `R=[833598, 845975]` recorded `2.28 ms` (Indexed) / `1.017s` (Baseline) in Experiment 2 (`scale_100pct_cheese_R2`) vs. `6.52 ms` (Indexed) / `4.611s` (Baseline) later in Experiment 4 (`R_2_overlap`), and `R_5_overlap` recorded a `1.372s` baseline median (`mean = 2.722s`) when three reps ran at peak boost. Because every repetition interleaved Indexed and Baseline back-to-back, relative comparisons remain fair and every raw timing is preserved in `reports/benchmark_results.csv`.

---

## 6. Experiment 5: Category Granularity & Scenario-Count Sensitivity (100% Dataset)

| Experiment | Condition | Granularity | $|\Sigma|$ | $|E(R)|$ | Sub Output Entries | Indexed Median (ms) | Baseline Median (s) | Median Speedup |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Granularity | `R_2_overlap` | `sub_commodity` | 5 | 88 | 161 | **6.517** | 4.611 | **707.5×** |
| Granularity | `R2_commodity` | `commodity` | 5 | 88 | **790** (`4.91×`) | **20.463** (`3.14×`) | 3.466 | **169.4×** |
| Granularity | `R_10_overlap` | `sub_commodity` | 5 | 319 | 1,240 | **71.414** | 7.558 | **105.8×** |
| Granularity | `R10_commodity` | `commodity` | 5 | 319 | **3,794** (`3.06×`) | **158.495** (`2.22×`) | 7.720 | **48.7×** |
| Scenarios | `R2_1_scenario` | `sub_commodity` | 1 | 88 | 161 | **7.857** | 5.800 | **738.2×** |
| Scenarios | `R_2_overlap` | `sub_commodity` | 5 | 88 | 161 | **6.517** | 4.611 | **707.5×** |
| Scenarios | `R2_11_scenarios` | `sub_commodity` | 11 | 88 | 161 | **20.790** | 5.484 | **263.8×** |

![Multi-Product Removal Scaling and Category Granularity](figures/benchmark_multi_removal_and_granularity.png)

**Complexity Confirmation:**
- Broadening from `sub_commodity` to `commodity` multiplies candidate category sizes $|C_\ell(c)|$ and materialized substitute entries (`161 → 790` for $|R|=2$; `1,240 → 3,794` for $|R|=10$), directly increasing Indexed runtime by `3.14×` and `2.22×` respectively—confirming the $\sum_{h \in E(R)} \sum_{c} \min(d_H(h), |C_\ell(c)|) + \sum |S_\ell(h, p; R)|$ complexity term in `SPEC.md`.
- Varying $|\Sigma| \in \{1, 5, 11\}$ barely changes `FullScanAnalyzer` (dominated by the `O(|T|)` scan), while adding ~`14 ms` to `IndexedAssortmentAnalyzer` at `11` scenarios (still `20.8 ms` total).

---

## 7. Experiment 6: Separate Memory Diagnostics (`tracemalloc` Python Heap)

> **Metric Scope Clarification:** The figures below were collected in a dedicated `tracemalloc` pass measuring **Python heap allocations only** (NOT whole-process resident set size / RSS). In this run, the optional Windows `ctypes` `GetProcessMemoryInfo` RSS probe returned `null` (fixed in `scripts/run_benchmarks.py` by setting explicit `restype = wintypes.HANDLE` for future runs); therefore whole-process RSS is honestly reported as unmeasured in this run rather than estimated.

| Component / Query (100% Dataset) | Retained Python Heap (MB) | Peak Python Heap (MB) | Interpretation |
|---|---:|---:|---|
| `AssortmentGraph` build & persistent index | **331.89** | **868.96** | Persistent space $O(\|H\|+\|P\|+\|E\|)$; temporary peak from `.tolist()` & basket aggregation freed on return |
| Indexed query — `low_degree` (`27479`, 4 HH) | **0.0112** | **0.0154** | Output-proportional temporary space |
| Baseline query — `low_degree` (`27479`, 4 HH) | **0.0186** | **366.93** | Temporary `O(\|T\|)` column lists allocated on every query |
| Indexed query — `medium_multi_R2` (`88` HH) | **0.1429** | **0.1606** | Output-proportional temporary space |
| Baseline query — `medium_multi_R2` (`88` HH) | **0.1740** | **379.97** | `O(\|T\|)` scan buffers + Pass 2 dicts for 88 HH |
| Indexed query — `high_degree` (`1082185`, 2,069 HH) | **2.9550** | **3.0950** | Output-proportional (`2,069` `HouseholdExposure` objects) |
| Baseline query — `high_degree` (`1082185`, 2,069 HH) | **3.2524** | **565.42** | `O(\|T\|)` buffers + Pass 2 basket tracking across 82.8% of HH |

**Memory Trade-off Summary:** `AssortmentGraph` pays a **persistent** Python-heap cost of **`331.89 MB`** (`868.96 MB` temporary build peak), whereas `FullScanAnalyzer` stores **zero** persistent indexes. However, `FullScanAnalyzer` incurs a **`366.9–565.4 MB` transient Python-heap spike on every single query** (vs. `0.015–3.10 MB` for `IndexedAssortmentAnalyzer`).

---

## 8. Experiment 7: Amortized Total Cost & Exact Break-Even Analysis

Using the analytical linear cost projection $C(n) = B + n \cdot t$ (excluding the common `9.558s` `load_and_clean_data` prerequisite symmetrically from both engines), where $B_{\text{full}} = 0.00832\text{ s}$ and $B_{\text{index}} = 11.03300\text{ s}$ ($\Delta B = 11.0247\text{ s}$):

$$n^* = \left\lceil \frac{B_{\text{index}} - B_{\text{full}}}{t_{\text{full}} - t_{\text{index}}} \right\rceil$$

| Workload (100% Dataset, `sub_commodity`) | $t_{\text{full}}$ Median (s) | $t_{\text{index}}$ Median (s) | Savings / Query (s) | Exact Crossover | Break-Even $n^*$ (queries) |
|---|---:|---:|---:|---:|---:|
| Zero-degree (`30937`, `0` HH) | 0.4967 | 0.000066 | 0.4967 | 22.20 | **23** |
| Low-degree (`27479`, `4` HH) | 1.5419 | 0.000759 | 1.5411 | 7.15 | **8** |
| Medium-degree (`818980`, `69` HH) | 2.7269 | 0.005799 | 2.7211 | 4.05 | **5** |
| High-degree (`1082185`, `2,069` HH) | 5.5122 | 0.046846 | 5.4654 | 2.02 | **3** |
| Multi-product `R_2_overlap` (`88` HH) | 4.6107 | 0.006517 | 4.6042 | 2.39 | **3** |
| Multi-product `R_5_overlap` (`180` HH) | 1.3720 | 0.006838 | 1.3652 | 8.08 | **9** |
| Multi-product `R_25_mixed` (`588` HH) | 10.2445 | 0.154790 | 10.0897 | 1.09 | **2** |
| **Mixed Interactive Workload** *(analytical projection: 50% low + 30% med + 15% R5 + 5% high)* | **2.0705** | **0.005487** | **2.0650** | **5.34** | **6** |

![Amortized Break-Even Projection and Memory Diagnostics](figures/benchmark_breakeven_and_memory.png)

*(Note: All multi-query cumulative curves $C(n)$ and the Mixed Interactive Workload row are explicitly labeled as **analytical projections** derived from measured build costs and measured median per-query runtimes, not separately timed 20-query end-to-end loops.)*

---

## 9. Balanced Engineering Conclusions and Limitations

1. **Where `AssortmentGraph` + `IndexedAssortmentAnalyzer` Is Strongly Justified:**
   - Interactive decision-support workloads (such as the planned Stage 8 Streamlit app, where `@st.cache_resource` builds the graph once per session and users run dozens of product-removal, granularity, and $\gamma$-sensitivity explorations) cross the break-even threshold after just **`n* = 6` mixed queries** (or `2–9` queries across active removal types) while keeping per-query latency between **`0.07 ms` and `158.5 ms`** (`49×` to `7,526×` faster than `FullScanAnalyzer`).
   - Full-catalog product screening across all `92,353` SKUs (`ProductScreener`, `6.559s` in Stage 6 via $O(|E| + |P| \log |P|)$) is practically infeasible via repeated full-scan queries ($O(|P| \cdot |T|)$).
2. **Where `FullScanAnalyzer` Remains Reasonable or Preferable:**
   - **One-off batch queries ($n < n^*$):** For a single ad-hoc query on a low- or medium-degree SKU (e.g., `n = 1` on `27479`), `FullScanAnalyzer` finishes in `1.55s` total vs. `11.03s` for building the index first.
   - **Small datasets (`<= 10%` / `260k` rows):** Full-scan queries complete in `70–127 ms`, making indexing unnecessary for lightweight exploratory scripts.
   - **Zero persistent index memory:** When retaining a `331.89 MB` persistent Python graph is unacceptable between infrequent queries (subject to the `367–565 MB` transient query spike).
   - **Independent correctness oracle:** `FullScanAnalyzer` serves as an essential independent reference implementation for auditing the `SPEC.md` Falsification Line.
3. **Methodological Limitations & Alternative Baselines:**
   - *Native-Python vs. C-Vectorized Full Scan:* `FullScanAnalyzer` uses pure-Python scans over `.tolist()` columns so that both algorithms operate in the same native-Python runtime layer without confounding algorithmic indexing with Cython/C vectorization. A pandas vectorized full scan (`isin` + `groupby`) could reduce baseline constant factors while retaining $O(|T|)$ asymptotic scaling.
   - *OS / Thermal Variance on Shared Workstation:* Sustained 14-minute execution on Windows 11 exhibited noticeable clock/GC variability across repetitions (documented in full via IQR, std, min, and max rather than omitted).
   - *Whole-Process RSS Probe:* Returned `null` in this run due to missing 64-bit `HANDLE` `restype` (subsequently patched in `scripts/run_benchmarks.py`), so memory evidence relies on `tracemalloc` Python heap measurements.
