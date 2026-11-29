# Stage 10.2 Controlled Three-Method Benchmark Replication Report (`reports/benchmark_replication.md`)

**Project:** Retail Assortment Risk Analysis under Consumer Substitution Uncertainty (SI 507 Capstone)  
**Stage:** Stage 10.2 — Targeted Corrections, Empirical Strengthening, and Supplementary Verification  
**Date:** 2026-11-28 (UTC timestamp: `2026-11-29T04:27:23Z`)  
**Reproducibility Script:** [`scripts/run_benchmark_replication.py`](../scripts/run_benchmark_replication.py)  
**Raw Per-Repetition Timings:** [`reports/benchmark_replication_results.csv`](benchmark_replication_results.csv) (`144` measured rows)  
**Structured Summary:** [`reports/benchmark_replication_summary.json`](benchmark_replication_summary.json)

> **Preservation & Experimental Integrity Notice:**  
> Original Stage 7 benchmark artifacts (`reports/benchmark_results.csv`, `reports/benchmark_summary.json`, `reports/benchmarks.md`) are preserved **completely unmodified**. This supplementary replication was executed independently to resolve Stage 10.1 audit findings **AUD-02** (cross-block timing instability), **AUD-03** (sensitivity of speedups and break-even to a C-vectorized pandas baseline), and **AUD-08** (optional whole-process RSS measurement). All measurements were taken directly on the cleaned dunnhumby *The Complete Journey* dataset (`2,581,266` cleaned rows, `2,500` households, `92,353` catalog SKUs, `1,395,171` edges) with zero unfavorable samples discarded.

---

## 1. Investigation of Stage 7 `R2` Discrepancy (AUD-02)

In Stage 7 (`reports/benchmark_results.csv`), the identical `R2` query (`[833598, 845975]`, `100%` dataset, `sub_commodity`, `5` default scenarios, returning `88` exposed households, `94` summed removed degrees, and `161` substitute output entries) produced a `FullScanAnalyzer` median of **`1.017s`** in Experiment 2 (`scale_100pct_cheese_R2`, samples `[1.021, 1.015, 1.018, 1.013, 1.017]`) versus **`4.611s`** in Experiment 4 (`multi_R_2_overlap`, samples `[4.611, 5.761, 5.172, 2.442, 1.171]`).

Code inspection of `scripts/run_benchmarks.py` confirmed that both conditions received the **exact same** `CleanedDataset`, removal set, granularity, scenarios, and output validation contract (`0` discrepancies). The independent Stage 10.1 audit further ruled out Python garbage collection as the primary cause (`1.59–1.60s` with GC on vs. `1.45–1.47s` with GC off). Rather than assuming a single unverified environmental cause, this replication explicitly repeated the identical `R2` anchor query at the **start** (`block1_anchor_R2_sub`) and **end** (`block2_anchor_R2_sub`) of the experiment to measure cross-block drift directly.

---

## 2. Controlled Experimental Protocol

- **Environment:** Windows 11 (`Windows-11-10.0.26200-SP0`), `Intel64 Family 6 Model 197 Stepping 2, GenuineIntel` (`14` logical CPUs), Python `3.13.15` (`.venv`), `pandas 3.1.1`, `numpy 2.5.5`, `time.perf_counter()`, fixed seed `REPLICATION_SEED = 20260507`.
- **Machine-Load Disclosure:** Executed on a standard local Windows 11 workstation; background OS services and CPU boost/thermal states were **not** locked or artificially controlled.
- **Three Independent Methods Compared (Identical Full `RemovalAnalysisResult` Output Contract):**
  - **Method A — `FullScanAnalyzer` (Python-Loop Baseline):** Existing index-free two-pass baseline (`src/assortment_risk/baseline_analyzer.py`).
  - **Method B — `VectorizedPandasFullScanAnalyzer` (Supplementary Vectorized Baseline):** Independent index-free vectorized pandas full scan defined in `scripts/run_benchmark_replication.py` (`isin` + `groupby` + `drop_duplicates`), storing only `dataset.transactions` and a catalog copy with **zero** persistent adjacency or category-to-product inverted indexes, returning the exact same complete `RemovalAnalysisResult` object.
  - **Method C — `IndexedAssortmentAnalyzer` (Bipartite Graph Engine):** Existing `AssortmentGraph`-backed analyzer (`src/assortment_risk/indexed_analyzer.py`) with zero persistent cross-query cache.
- **Fairness & Verification Controls:**
  - `1` untimed warm-up per condition + mandatory **3-way semantic equivalence verification** (`compare_analysis_results(..., rel_tol=1e-9, abs_tol=1e-9)`) strictly **outside** timed loops. **All 10 conditions passed with `0` discrepancies across all three methods.**
  - Randomized 3-method execution order per repetition (`REPLICATION_SEED = 20260507`), recorded per row in `reports/benchmark_replication_results.csv`.
  - `5` measured repetitions for standard queries/inits; `3` measured repetitions for costly full-dataset graph construction and `high_degree_1082185` (`BANANAS`).
  - `tracemalloc` strictly **disabled** during all wall-clock timing loops; memory (Python heap + Windows whole-process RSS) measured in a separate post-timing block.

---

## 3. One-Time Initialization & Graph Build Costs (100% Dataset)

| Component | Reps | Median (s) | Mean (s) | Std (s) | IQR (s) | CV | Samples (s) |
|---|---:|---:|---:|---:|---:|---:|---|
| Common ingestion (`load_and_clean_data`, single load) | 1 | **2.379** | — | — | — | — | `[2.379]` *(excluded symmetrically)* |
| `FullScanAnalyzer` init ($B_{\text{py}}$) | 5 | **0.002585** | 0.002566 | 0.000226 | 0.000306 | 0.088 | `[0.002885, 0.002585, 0.002355, 0.002347, 0.002661]` |
| `VectorizedPandasFullScanAnalyzer` init ($B_{\text{pd}}$) | 5 | **0.002503** | 0.002520 | 0.000130 | 0.000122 | 0.052 | `[0.002716, 0.002442, 0.002375, 0.002503, 0.002564]` |
| `AssortmentGraph.from_cleaned_dataset` ($B_{\text{graph}}$) | 3 | **10.633** | 10.655 | 0.810 | 0.810 | 0.076 | `[9.857, 11.477, 10.633]` |
| `IndexedAssortmentAnalyzer` init | 5 | **0.000003** | 0.000004 | 0.000002 | 0.000002 | 0.463 | `[6e-6, 3e-6, 2e-6, 4e-6, 3e-6]` |

Graph build time (`10.633s` median, `CV = 0.076`, range `9.857–11.477s`) is highly consistent with Stage 4 (`10.942s`) and Stage 7's median (`11.033s`), without the `35.476s` single-run spike seen in Stage 7.

---

## 4. Three-Method Query Performance Comparison

All 10 conditions verified `0` discrepancies across all three methods (`rel_tol=1e-9, abs_tol=1e-9`).

| Condition | Scale | Granularity | $\|E(R)\|$ | Subs | Reps | Indexed Med (ms) [IQR / CV] | Vectorized Pandas Med (ms) [IQR / CV] | Python FullScan Med (ms) [IQR / CV] | Speedup vs. Pandas | Speedup vs. Python |
|---|---:|---|---:|---:|---:|---|---|---|---:|---:|
| `block1_anchor_R2_sub` (`833598, 845975`) | 100% | `sub_commodity` | 88 | 161 | 5 | **2.32** `[0.13 / 0.06]` | **89.34** `[6.85 / 0.07]` | **991.78** `[5.95 / 0.01]` | **38.5×** | **427.5×** |
| `zero_degree_30937` (`30937`) | 100% | `sub_commodity` | 0 | 0 | 5 | **0.037** `[0.045 / 0.63]` | **23.90** `[5.26 / 0.31]` | **804.32** `[76.32 / 0.07]` | **646.0×** | **21,738×** |
| `low_degree_27479` (`27479`) | 100% | `sub_commodity` | 4 | 26 | 5 | **0.68** `[0.29 / 0.41]` | **72.73** `[5.31 / 0.18]` | **1,044.23** `[9.35 / 0.10]` | **107.3×** | **1,540×** |
| `medium_degree_818980` (`818980`) | 100% | `sub_commodity` | 69 | 145 | 5 | **6.23** `[1.24 / 0.16]` | **133.00** `[18.24 / 0.10]` | **1,620.30** `[65.02 / 0.04]` | **21.4×** | **260.3×** |
| `high_degree_1082185` (`1082185`) | 100% | `sub_commodity` | 2,069 | 274 | 3 | **129.18** `[19.21 / 0.18]` | **1,167.57** `[78.82 / 0.07]` | **7,415.76** `[799.98 / 0.11]` | **9.0×** | **57.4×** |
| `multi_R5_overlap` (5 SKUs, measured) | 100% | `sub_commodity` | 180 | 578 | 5 | **19.59** `[1.38 / 0.08]` | **332.91** `[29.60 / 0.05]` | **2,606.36** `[86.36 / 0.04]` | **17.0×** | **133.0×** |
| `gran_R2_commodity` (`833598, 845975`) | 100% | `commodity` | 88 | 790 | 5 | **21.96** `[2.31 / 0.08]` | **225.17** `[18.60 / 0.05]` | **2,085.46** `[60.66 / 0.04]` | **10.3×** | **95.0×** |
| `block2_anchor_R2_sub` (`833598, 845975`) | 100% | `sub_commodity` | 88 | 161 | 5 | **7.37** `[2.01 / 0.33]` | **194.52** `[12.16 / 0.08]` | **2,067.96** `[61.21 / 0.04]` | **26.4×** | **280.6×** |
| `scale_10pct_R2_sub` (`260,440` rows) | 10% | `sub_commodity` | 11 | 24 | 5 | **1.02** `[0.21 / 0.42]` | **50.44** `[6.09 / 0.12]` | **235.84** `[10.50 / 0.05]` | **49.6×** | **231.9×** |
| `scale_50pct_R2_sub` (`1,272,144` rows) | 50% | `sub_commodity` | 45 | 70 | 5 | **1.31** `[0.40 / 0.20]` | **52.31** `[52.21 / 0.47]` | **628.44** `[78.37 / 0.30]` | **39.9×** | **479.7×** |

![Three-Method Query Latency and Break-Even Comparison](figures/benchmark_replication_comparison.png)

---

## 5. Timing Variability & Cross-Block Stability Diagnostics (AUD-02)

Comparing the identical repeated anchor query (`[833598, 845975]`, `sub_commodity`, 100% dataset) between Block 1 (start of run) and Block 2 (end of run):

| Method | Block 1 Median (ms) | Block 1 CV | Block 2 Median (ms) | Block 2 CV | Block 2 / Block 1 Ratio |
|---|---:|---:|---:|---:|---:|
| `IndexedAssortmentAnalyzer` | 2.320 | 0.059 | 7.369 | 0.332 | **3.18×** |
| `VectorizedPandasFullScanAnalyzer` | 89.341 | 0.071 | 194.516 | 0.080 | **2.18×** |
| `FullScanAnalyzer` (Python-Loop) | 991.775 | 0.007 | 2,067.959 | 0.037 | **2.09×** |

**Key Diagnostic Finding:** Within each block, repetitions were tight (`CV = 0.01–0.08` for full scans), yet **all three methods** slowed down by **2.1×–3.2×** between Block 1 and Block 2 on the same unmodified inputs. Consequently, cross-block wall-clock ratios on an uncontrolled Windows laptop exhibit ~2×–3× absolute timing regime shifts even when within-block CVs are small. Because all three methods ran interleaved in randomized order inside each repetition, the **within-condition speedups** remain consistent in direction (`38.5×` in Block 1 vs. `26.4×` in Block 2 against vectorized pandas; `427.5×` vs. `280.6×` against Python full scan), but individual point speedups and break-even estimates must be interpreted as **approximate workload- and environment-dependent ranges**, not universal hardware constants.

---

## 6. Memory Diagnostics: Whole-Process RSS vs. Python Heap (AUD-08)

Measured in Block 3 (separate post-timing pass using Windows `GetProcessMemoryInfo` for whole-process Resident Set Size and `tracemalloc` for Python heap only):

- **Whole-Process RSS Trajectory (`GetProcessMemoryInfo`):**
  - Script start (imports loaded): **`108.79 MB`**
  - After `load_and_clean_data` (`2.58M`-row DataFrame + catalog): **`489.82 MB`** (`+381.03 MB`)
  - After `AssortmentGraph.from_cleaned_dataset`: **`1,425.37 MB`** (`+935.55 MB` RSS delta over post-ingestion — substantially larger than the `331.89 MB` persistent Python heap reported by `tracemalloc` in Stage 7, reflecting OS working-set retention of temporary build arenas and C/Python allocator overhead)
  - End of script (after memory pass): **`1,454.08 MB`**
- **Per-Query Traced Python Heap Peak (`tracemalloc`):**
  - `low_degree_27479` (`4` HH): Indexed **`0.0147 MB`** vs. Vectorized Pandas **`32.33 MB`** vs. Python FullScan **`366.93 MB`**
  - `R2_overlap` (`88` HH): Indexed **`0.1599 MB`** vs. Vectorized Pandas **`32.33 MB`** vs. Python FullScan **`379.96 MB`**
  - `high_degree_1082185` (`2,069` HH): Indexed **`3.0943 MB`** vs. Vectorized Pandas **`386.77 MB`** vs. Python FullScan **`565.42 MB`**

---

## 7. Revised Amortized Break-Even Analysis (AUD-03)

Using $C_{\text{base}}(n) = B_{\text{base}} + n \cdot t_{\text{base}}$ and $C_{\text{index}}(n) = B_{\text{index}} + n \cdot t_{\text{index}}$ (excluding common ingestion symmetrically), with $B_{\text{index}} = 10.6328\text{ s}$ (samples `[9.857, 11.477, 10.633]`), $B_{\text{py}} = 0.002585\text{ s}$, and $B_{\text{pd}} = 0.002503\text{ s}$. The mixed interactive workload uses **measured** `multi_R5_overlap` (`50%` low + `30%` medium + `15%` measured `R5` + `5%` high; never approximated by `R2`):

| Workload (100% Dataset) | Indexed Med (ms) | vs. Python FullScan: $t_{\text{py}}$ (s) → **$n^*$** | vs. Vectorized Pandas: $t_{\text{pd}}$ (s) → **$n^*$** |
|---|---:|---:|---:|
| Zero-degree (`30937`) | 0.037 | `0.804s` → **`14`** | `0.024s` → **`446`** |
| Low-degree (`27479`) | 0.68 | `1.044s` → **`11`** | `0.073s` → **`148`** |
| Medium-degree (`818980`) | 6.23 | `1.620s` → **`7`** | `0.133s` → **`84`** |
| Multi `R2` (`sub_commodity`, Block 1 / Block 2) | 2.32 / 7.37 | `0.992s` → **`11`** / `2.068s` → **`6`** | `0.089s` → **`123`** / `0.195s` → **`57`** |
| Multi `R2` (`commodity`) | 21.96 | `2.085s` → **`6`** | `0.225s` → **`53`** |
| Multi `R5` (`sub_commodity`, measured) | 19.59 | `2.606s` → **`5`** | `0.333s` → **`34`** |
| High-degree (`1082185`, `BANANAS`) | 129.18 | `7.416s` → **`2`** | `1.168s` → **`11`** |
| **Mixed Interactive Workload** *(analytical projection)* | **11.60** | **`1.770s` → `n* = 7`** *(obs. sample range `6–7`)* | **`0.185s` → `n* = 62`** *(obs. sample range `50–76`)* |

### Balanced Engineering Takeaways
1. **Substantial True Algorithmic Gain Remains:** Even against a C-vectorized pandas full scan producing identical outputs, `AssortmentGraph` + `IndexedAssortmentAnalyzer` delivers **`9.0×` to `646.0×` lower query latency** (`0.04–129.2 ms` vs. `23.9–1,167.6 ms`) and `100×–2,200×` smaller per-query Python-heap allocations (`0.015–3.09 MB` vs. `32.3–386.8 MB`).
2. **Baseline Implementation Strongly Affects Reported Speedups & Break-Even:** Roughly `6×–34×` of the original Stage 7 speedup against `FullScanAnalyzer` reflects native Python loops vs. C/NumPy vectorization, shifting the mixed interactive workload break-even from **`n* = 7` queries** (range `6–7`, consistent with Stage 7's `n* = 6`) against `FullScanAnalyzer` to **`n* = 62` queries** (range `50–76`) against `VectorizedPandasFullScanAnalyzer` (compared to the Stage 10.1 auditor's single-run `~28` approximation). Neither `n* = 6`, `n* = 28`, nor `n* = 62` is a universal constant — the crossover depends on baseline implementation, query mix, and machine load.
3. **Where Each Engine Fits Best:** For **interactive multi-query applications** (like `app.py`, where users explore many products, toggle granularities, and sweep $\gamma$ values after a one-time `@st.cache_resource` load) and **high-reach or multi-SKU queries** (`11–53` queries to break even even against vectorized pandas), `AssortmentGraph` provides immediate sub-25ms–130ms responsiveness. For **one-off batch queries** ($n \ll n^*$) or **memory-constrained environments** avoiding the `~936 MB` whole-process RSS jump of building and retaining `AssortmentGraph`, a vectorized pandas full scan is a strong index-free alternative, while `FullScanAnalyzer` remains the pure-Python independent correctness oracle.
