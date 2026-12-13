# Retail Assortment Risk Analysis under Consumer Substitution Uncertainty

**SI 507 Capstone Project** — A reproducible, graph-backed decision-support system that identifies households historically exposed to hypothetical retail product removals and evaluates how customer-retention risk indicators vary across explicitly parameterized consumer substitution assumptions.

---

## 1. Research Motivation & Research Questions

Retail category managers routinely rationalize slow-moving SKUs using product-level dollar-sales rankings. However, dollar sales alone can obscure two operationally distinct long-tail profiles: low-revenue items whose buyers already purchase multiple peers in the same category versus low-revenue items whose buyers exhibit repeat purchasing and have zero recorded historical within-category alternatives. Moreover, historical transaction logs cannot reveal true causal substitution behavior if an item is discontinued.

This project addresses three research questions:
1. **Descriptive Assortment Exposure:** How strongly do product-level dollar-sales rankings diverge from household reach, repeat-purchase incidence, and lack of observed within-category alternatives among low-selling SKUs?
2. **Single- & Multi-Product Removal Exposure:** When one or multiple products are hypothetically removed simultaneously, how many unique households are exposed, how does overlap affect deduplicated exposure, and how often do exposed households lack any remaining historically purchased alternative?
3. **Substitution & Granularity Sensitivity:** How sensitive are household-equivalent risk, purchase-incidence risk, and historical sales-at-risk indicators to (a) the analyst-specified substitution-willingness parameter $\gamma \in [0, 1]$, and (b) the hierarchical category boundary (`(department, commodity, sub_commodity)` vs. `(department, commodity)`)?

**Intended Users & Practical Applications:**
- Retail category and assortment analysts evaluating candidate SKU delistings before making shelf-space decisions.
- Applied data science and quantitative marketing students examining bipartite purchase graphs, index vs. full-scan algorithmic trade-offs, and non-causal scenario sensitivity analysis.

---

## 2. Dataset Source, Acquisition, and Directory Structure

The empirical analysis uses **dunnhumby's *The Complete Journey*** public retail household panel dataset (two years of grocery/general-merchandise basket transactions across `2,500` frequent-shopper households).

### Official Dataset Sources
Per redistribution and repository hygiene rules, raw CSV files, downloaded `.zip` archives, and API credentials are **not** included in this repository (`data/raw/`, `data/processed/`, `*.zip`, `kaggle.json`, `.kaggle/`, `.env`, and `.streamlit/secrets.toml` are excluded via `.gitignore`).

Official and verified public sources for unmodified *The Complete Journey* files:
- **Official dunnhumby Source Files Portal:** https://www.dunnhumby.com/source-files/
- **Verified Public Kaggle Dataset Mirror:** https://www.kaggle.com/datasets/frtgnn/dunnhumby-the-complete-journey

### Automated Download & Verification (`scripts/download_data.py`)
[`scripts/download_data.py`](scripts/download_data.py) acquires only the two required files (`product.csv`, `~1.18 MiB` compressed; `transaction_data.csv`, `~24.25 MiB` compressed) from Kaggle's official dataset download API, extracts them into `data/raw/` (refusing to overwrite existing files unless `--force` is passed), cleans up temporary archives automatically, and verifies headers, row counts, byte sizes, and SHA-256 checksums. It uses the Python standard library (with optional `requests` support when installed in `.venv`) and requires **no additional packages** beyond [`requirements.txt`](requirements.txt).

**Windows (PowerShell — tested):**
```powershell
# Download product.csv and transaction_data.csv into data/raw/ and verify schema & checksums
.venv\Scripts\python.exe scripts\download_data.py --strict-checksum

# Verify already-downloaded local files without re-downloading
.venv\Scripts\python.exe scripts\download_data.py --verify-only --strict-checksum
```

**macOS / Linux (bash/zsh — standard equivalent):**
```bash
.venv/bin/python scripts/download_data.py --strict-checksum
.venv/bin/python scripts/download_data.py --verify-only --strict-checksum
```

### Optional Kaggle Authentication
Public downloads from Kaggle's dataset API currently work without credentials on most networks. If Kaggle returns HTTP `401`/`403` on your network, configure your personal Kaggle API credentials using **either** option (never commit credentials into the repository):
1. **Credential file (recommended):** Create a token in your Kaggle account settings and save `kaggle.json` at `~/.kaggle/kaggle.json` (Windows: `$env:USERPROFILE\.kaggle\kaggle.json`).
2. **Session environment variables:**

**Windows (PowerShell):**
```powershell
$env:KAGGLE_USERNAME = "your_kaggle_username"
$env:KAGGLE_KEY = "your_kaggle_api_key"
.venv\Scripts\python.exe scripts\download_data.py --strict-checksum
```

*(Alternatively, set `$env:KAGGLE_API_TOKEN = "your_bearer_token"` if using a Kaggle bearer token.)*

**macOS / Linux (bash/zsh):**
```bash
export KAGGLE_USERNAME="your_kaggle_username"
export KAGGLE_KEY="your_kaggle_api_key"
.venv/bin/python scripts/download_data.py --strict-checksum
```

### Manual Download Fallback
If automated download is unavailable (e.g., offline environment, institutional firewall, or downloading directly from dunnhumby's web form):
1. Download the dataset archive manually from https://www.dunnhumby.com/source-files/ or https://www.kaggle.com/datasets/frtgnn/dunnhumby-the-complete-journey.
2. Extract only the two required CSVs using `--from-zip`, **or** place them directly into `data/raw/` and run `--verify-only`:

**Windows (PowerShell):**
```powershell
.venv\Scripts\python.exe scripts\download_data.py --from-zip "$env:USERPROFILE\Downloads\archive.zip" --strict-checksum
```

**macOS / Linux (bash/zsh):**
```bash
.venv/bin/python scripts/download_data.py --from-zip "$HOME/Downloads/archive.zip" --strict-checksum
```

### Expected Files, Reference Checksums, and Required Columns
- `data/raw/product.csv` — `6,429,896` bytes (`6.13 MiB`), `92,353` rows × `7` columns, SHA-256 `7ecbcec41e0f1e5a51b43a359965cc50dc5586a2b900a378b64032750fedc949`
- `data/raw/transaction_data.csv` — `141,742,346` bytes (`135.18 MiB`), `2,595,732` rows × `12` columns, SHA-256 `3a685c0729cef664d634486189f774518b84f53cde7cbf701a5963238692b476`

Required columns:
- `product.csv`: `PRODUCT_ID`, `DEPARTMENT`, `COMMODITY_DESC`, `SUB_COMMODITY_DESC`, `BRAND`, `CURR_SIZE_OF_PRODUCT`
- `transaction_data.csv`: `household_key`, `BASKET_ID`, `PRODUCT_ID`, `QUANTITY`, `SALES_VALUE` (plus `DAY`, `WEEK_NO` for EDA context)

*(Optional: Set `$env:ASSORTMENT_RISK_DATA_DIR = "C:\path\to\csv_dir"` in PowerShell — or `export ASSORTMENT_RISK_DATA_DIR="/path/to/csv_dir"` in bash/zsh — to point `app.py` to an alternate directory containing `product.csv` and `transaction_data.csv`. If the CSV files are missing, `app.py` displays a clear setup notice without crashing.)*

---

## 3. Environment Setup & Installation

### Verified Environment
- **Tested OS / Python:** Windows 11 (`Intel64 Family 6 Model 197 Stepping 2`, 14 logical CPUs), Python `3.13.15` inside a project-local virtual environment (`.venv`).
- **Pinned Dependencies ([`requirements.txt`](requirements.txt)):** `pandas==3.1.1`, `numpy==2.5.5`, `matplotlib==3.11.2`, `pytest==9.2.0`, `streamlit==1.67.0` *(unused `scipy` removed in Stage 10.2)*.
- **Fresh-Environment Reproduction (Verified on Windows 11):** Verified end-to-end in an isolated temporary project snapshot and brand-new temporary virtual environment outside this repository (`pip install -r requirements.txt` with `pip check` passing and `scipy` absent, `114/114` `pytest` passing in `3.70s` without `data/raw/`, real-data `validate_ingestion.py` and `validate_app.py` passing with `0` discrepancies, and live `streamlit run app.py` responding HTTP `200 ok` on `/_stcore/health` and `/`). *(Portability Note: Equivalent macOS/Linux shell commands are provided below for convenience and have NOT been directly executed on macOS/Linux.)*

### Virtual Environment & Package Installation

**Windows (PowerShell — tested):**
```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**macOS / Linux (standard equivalent):**
```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

---

## 4. Running the Streamlit Application

### Launch Commands

**Windows (PowerShell — tested):**
```powershell
.venv\Scripts\streamlit.exe run app.py
```

**macOS / Linux (standard equivalent):**
```bash
.venv/bin/streamlit run app.py
```

Open the local URL printed by Streamlit (default `http://localhost:8501`).

### Caching, Resource Sharing, and Invalidation Behavior
- **Graph & Analyzer Caching (`@st.cache_resource`):** `load_app_resources()` runs `load_and_clean_data()` and constructs the read-only `AssortmentGraph`, `IndexedAssortmentAnalyzer`, `ProductScreener`, and cascading taxonomy **once per dataset signature** (`(resolved_path, byte_size, mtime_ns)` for both CSV files). Cold startup takes `~15–20s` on an idle CPU (more under heavy concurrent load), after which interactive queries run in milliseconds using `IndexedAssortmentAnalyzer` (never importing `FullScanAnalyzer`).
- **Screening Cache (`@st.cache_data`):** `run_cached_screening()` caches `ProductScreener.screen_products(..., include_unbuffered=True)` keyed on **both** `dataset_signature` and the scalar filter parameters (skipping graph serialization via `_screener`). If `ASSORTMENT_RISK_DATA_DIR` changes or either CSV file is modified on disk, both caches automatically invalidate so stale screening results cannot be served.

### Four User Interaction Modes
1. **Mode A — Product Explorer:** Search by exact/multi `PRODUCT_ID` or keyword; apply cascading `Department / Commodity / Sub-Commodity` (including `Uncategorized (None)`) and `activity_status` filters; inspect purchasing/repeat households, incidences, sales, composite category peer counts, and top purchasing households; hand off any inspected SKU directly to Custom input in Modes C and D without preset override.
2. **Mode B — Assortment Risk Screening:** Screen catalog SKUs using active-product sales quantiles and named department/commodity scopes (uncategorized SKUs remain included under `All`, while the unsupported standalone `Uncategorized` scope option is disabled to prevent silent scope expansion); compare dollar-sales rank vs. household-exposure rank gaps; view exact single-product unbuffered household counts/shares (`O(|E| + |P| log |P|)`); explicitly separate `active_positive_sales`, `active_zero_sales` promo/coupon lines, and `zero_degree_catalog` SKUs; inspect the Sales Rank vs. Exposure Rank scatter plot.
3. **Mode C — Product Removal Analysis:** Simulate single- or multi-product removals via 8 curated presets, validated `PRODUCT_ID` input (including immediate Mode A handoff), or a category-scoped top-50 SKU picker. Strictly separates observed historical exposure KPIs from assumption-driven scenario risk KPIs, with capped household drill-downs and a per-household candidate substitute inspector $S_\ell(h, p; R)$.
4. **Mode D — Scenario Sensitivity Analysis:** Compare Conservative (within-model upper bound), Binary Optimistic (within-model lower bound), and an interactive $\gamma \in [0, 1]$ slider alongside a 12-point $\gamma$ sweep across **both** `sub_commodity` and `commodity` granularities, with dual-panel risk-vs-$\gamma$ curves, comparison tables, explicit limitations, and benchmark context.

### Reproducible Example Queries (Real `PRODUCT_ID`s)
| Example Query | `PRODUCT_ID`(s) | Granularity | Highlighted Pattern |
|---|---|---|---|
| Deli Cheese Pair (Overlap & Granularity) | `833598, 845975` | `sub_commodity` vs. `commodity` | `88` unique exposed HH (`6` overlapping); unbuffered HH drop `13 → 3` (`76.9%`) under `commodity`. |
| Low-Sales GROCERY Batch (5 SKUs, `\$50.44`) | `971633, 1060355, 1023871, 1082152, 1111304` | `sub_commodity` | `61` exposed HH, `39` unbuffered, Binary Optimistic risk `38.50` (one mixed buffered/unbuffered HH). |
| Low-Sales Unbuffered vs. Buffered Contrast | `819089` (`\$9.50`) vs. `873026` (`\$9.57`) | `sub_commodity` | Nearly identical sales, yet `819089` is `100%` unbuffered (`14/14`, `42.9%` repeat) vs. `873026` `0%` unbuffered (`0/33`). |
| High-Reach Staple (`BANANAS`) | `1082185` | `sub_commodity` | `2,069` exposed HH (`82.76%` of panel), `1,815` (`87.7%`) unbuffered, `\$29,481.43` sales. |
| Edge Case: Colliding Bare Label | `884547, 950653` | `sub_commodity` | Both labeled `ADDITIVES/FLUIDS` in `DRUG GM`, but in `AUTOMOTIVE` vs. `HARDWARE`; composite keys prevent false matches (`24/25` unbuffered). |
| Edge Case: Missing Category / Zero-Degree | `833349` / `30937` | `sub_commodity` | `833349` (`None` key → `17/17` unbuffered, `0.0` spread); `30937` (`0` purchases → `0` exposure). |

---

## 5. Testing, Validation, and Benchmark Reproduction

All scripts resolve paths relative to the repository root (`Path(__file__).resolve().parents[1]`) and require zero machine-specific paths. Fixed seeds (`RANDOM_DIFFERENTIAL_SEED = 20260507`, `BENCHMARK_SEED = 20260507`) make all randomized tests and nested benchmark subsets deterministic.

### Automated Test Suite (`pytest`)
Configured via [`pytest.ini`](pytest.ini) (`pythonpath = src`, `testpaths = tests`). Does **not** require `data/raw/*.csv` (uses deterministic synthetic fixtures and temporary CSVs for `AppTest`):

**Windows (PowerShell — tested):**
```powershell
.venv\Scripts\pytest.exe -v
```

**macOS / Linux (bash/zsh — standard equivalent):**
```bash
.venv/bin/pytest -v
```

### Real-Dataset Validation & Supplementary Analysis Scripts (Require `data/raw/*.csv`)

**Windows (PowerShell — tested):**
```powershell
$env:PYTHONPATH = 'src'
.venv\Scripts\python.exe scripts\stage1_eda.py
.venv\Scripts\python.exe scripts\validate_ingestion.py
.venv\Scripts\python.exe scripts\validate_graph.py
.venv\Scripts\python.exe scripts\validate_baseline.py
.venv\Scripts\python.exe scripts\validate_indexed.py
.venv\Scripts\python.exe scripts\validate_app.py
.venv\Scripts\python.exe scripts\analyze_screening_comparison.py
```

**macOS / Linux (bash/zsh — standard equivalent):**
```bash
PYTHONPATH=src .venv/bin/python scripts/stage1_eda.py
PYTHONPATH=src .venv/bin/python scripts/validate_ingestion.py
PYTHONPATH=src .venv/bin/python scripts/validate_graph.py
PYTHONPATH=src .venv/bin/python scripts/validate_baseline.py
PYTHONPATH=src .venv/bin/python scripts/validate_indexed.py
PYTHONPATH=src .venv/bin/python scripts/validate_app.py
PYTHONPATH=src .venv/bin/python scripts/analyze_screening_comparison.py
```

### Reproducing Formal Stage 7 & Stage 10.2 Comparative Benchmarks

**Windows (PowerShell — tested):**
```powershell
$env:PYTHONPATH = 'src'
# Stage 7 original two-method benchmark (~10–15 min across 7 experiment groups)
.venv\Scripts\python.exe scripts\run_benchmarks.py

# Stage 10.2 controlled three-method replication (Python FullScan, Vectorized Pandas, Indexed + RSS)
.venv\Scripts\python.exe scripts\run_benchmark_replication.py
```

**macOS / Linux (bash/zsh — standard equivalent):**
```bash
PYTHONPATH=src .venv/bin/python scripts/run_benchmarks.py
PYTHONPATH=src .venv/bin/python scripts/run_benchmark_replication.py
```
Outputs: [`reports/benchmark_results.csv`](reports/benchmark_results.csv) (`212` rows, preserved unchanged), [`reports/benchmark_summary.json`](reports/benchmark_summary.json), [`reports/benchmark_replication_results.csv`](reports/benchmark_replication_results.csv) (`144` rows), [`reports/benchmark_replication_summary.json`](reports/benchmark_replication_summary.json), [`reports/benchmark_replication.md`](reports/benchmark_replication.md), and diagnostic figures in `reports/figures/`.

---

## 6. Repository Structure

```text
retail-assortment-risk/
├── app.py                          # Stage 8 interactive Streamlit application (4 modes)
├── SPEC.md                         # Authoritative system contract, DS&A, & Falsification Line
├── AI_LOG.md                       # Chronological LLM collaboration & verification log
├── PROJECT_PLAN.md                 # Course requirements mapping, roadmap, & risk tracking
├── README.md                       # Setup, dataset acquisition, usage, & findings overview
├── AGENTS.md                       # Project workflow and academic-integrity guidelines
├── requirements.txt                # Pinned Python dependencies (5 packages; no scipy)
├── pytest.ini                      # Pytest discovery configuration (pythonpath = src)
├── data/                           # Local raw/processed data (git-ignored)
├── references/                     # Proposal drafts (official course PDF git-ignored)
├── src/assortment_risk/
│   ├── __init__.py                 # Public package exports
│   ├── models.py                   # 5 validated frozen dataclasses with docstring invariants
│   ├── ingestion.py                # Cleaning Rules R1–R8, DataIngestionReport, CleanedDataset
│   ├── graph.py                    # Weighted bipartite AssortmentGraph & bidirectional indexes
│   ├── scenarios.py                # Pure scenario math (math.fsum), monotonicity, & comparator
│   ├── baseline_analyzer.py        # Independent two-pass FullScanAnalyzer (zero graph imports)
│   ├── indexed_analyzer.py         # Bidirectional-index removal analyzer over AssortmentGraph
│   ├── screening.py                # O(|E|+|P| log |P|) ProductScreener & unbuffered counting
│   └── ui_helpers.py               # Pure-Python UI view-models, ID parsing, & Mode A–D helpers
├── tests/                          # Automated pytest suite (10 test modules, 114 tests)
├── scripts/                        # Reproducible data acquisition, EDA, validation, & benchmark scripts
└── reports/                        # EDA profile, findings, benchmarks, audit, & resolution matrix
```

---

## 7. Main Empirical & Algorithm Performance Findings

### Empirical Assortment Exposure Findings ([`reports/assortment_risk_findings.md`](reports/assortment_risk_findings.md), [`reports/screening_comparison.json`](reports/screening_comparison.json))
- **Cleaned Dataset Scale:** `2,581,266` cleaned transactions (`QUANTITY > 0`, `\$8,057,443.80` sales), `2,500` households, `92,353` catalog SKUs (`91,905` `active_positive_sales`, `110` `active_zero_sales` promo/coupon lines, `338` `zero_degree_catalog`), `1,395,171` unique edges (`density_active = 0.006065`, `99.39%` sparse).
- **Hierarchical Composite Keys Matter:** **805 of 2,381** valid `SUB_COMMODITY_DESC` labels collide across multiple commodities (and **35 of 305** valid `COMMODITY_DESC` labels collide across departments). Enforcing `(department, commodity, sub_commodity)` (`3,842` keys) and `(department, commodity)` (`351` keys) prevents false cross-category matches (`74.77%` of valid-key edges / `74.65%` of all edges have ≥1 historical alternative under `sub_commodity`, and `93.38%` / `93.24%` under `commodity`).
- **Low-Sales vs. High-Sales Comparison & Buyer-Count Composition (`<= \$10.98`, `46,053` SKUs vs. `> \$10.98`, `45,962` SKUs; `75` ties at `\$10.98`):** Low-selling SKUs are **not** universally more vulnerable than higher-selling SKUs. While `28.99%` of lower-sales SKUs are `100%` unbuffered (vs. `8.86%` above median) and pooled buyer-weighted unbuffered share is `34.08%` vs. `24.88%`, above-median SKUs are *more* likely to have `>=1` unbuffered buyer (`78.44%` vs. `40.38%`) because `72.40%` of lower-sales SKUs have exactly `1` buyer (median `1` vs. `10`). Within buyer-count strata (`sub_commodity`), lower-sales SKUs have *lower* or comparable buyer-weighted unbuffered shares (`1` buyer: `34.43%` vs. `42.08%`; `2–4`: `34.06%` vs. `39.23%`; `5–19`: `32.10%` vs. `30.88%`), and the sparse `>=20` low-sales cell (`n=8`, `50.71%`) drops to **`6.15%`** (`n=5`) once three `\$0.00` coupon SKUs are excluded. Historical dollar sales alone miss substantial **SKU-level heterogeneity** (illustrated by `819089` at `\$9.50` with `100%` unbuffered buyers vs. `873026` at `\$9.57` with `0%` unbuffered buyers).
- **Scenario & Granularity Sensitivity:** Broadening `[833598, 845975]` from `sub_commodity` to `commodity` reduces unbuffered households from `13` to `3`, Binary Optimistic sales-at-risk from `\$79.10` to `\$8.92`, and $\gamma=0.50$ household-equivalent risk from `62.29` to `52.98`.

### Algorithm Performance Findings ([`reports/benchmarks.md`](reports/benchmarks.md), [`reports/benchmark_replication.md`](reports/benchmark_replication.md))
- **Correctness:** **`0` discrepancies** across all `8` Stage 6 real-dataset queries, `72` synthetic comparisons (`60` randomized + `12` deterministic edge cases), `22` Stage 7 benchmark conditions, and `10` three-way Stage 10.2 replication conditions (`rel_tol=1e-9, abs_tol=1e-9`). Separately, the independent Stage 10.1 audit (`reports/independent_audit.md`) verified `0` mismatches across `32` real-data queries against a standalone pandas re-implementation, `0` mismatches across `92,015` active SKU screening counts, and `24/24` planted implementation mutants killed.
- **Measured Query Latency & Baseline Sensitivity (Stage 10.2 Three-Method Replication, 100% Dataset):** `IndexedAssortmentAnalyzer` runs in **`0.037 ms`–`129.18 ms`** median query time across tested 100%-dataset queries — **`9.0×`–`646.0×` faster** than an independent index-free vectorized pandas full scan (`23.90 ms`–`1,167.57 ms`) and **`57.4×`–`21,738×` faster** than pure-Python `FullScanAnalyzer` (`0.804s`–`7.416s`). Repeating the identical `R2` anchor at start and end of the run showed a `2.1×–3.2×` cross-block shift across all three methods on an uncontrolled Windows laptop (`Indexed 2.32→7.37 ms`, `PandasVec 89.3→194.5 ms`, `PyFullScan 991.8→2,068.0 ms`), documenting real hardware/load timing uncertainty alongside Stage 7's `1.017s` vs. `4.611s` `R2` variance.
- **Memory Trade-off (Python Heap vs. Whole-Process RSS):** `AssortmentGraph` retains `331.89 MB` persistent Python heap (`tracemalloc`, `868.96 MB` temporary build peak), while Stage 10.2 whole-process Windows RSS (`GetProcessMemoryInfo`) rose from `108.79 MB` (start) → `489.82 MB` (after ingestion) → **`1,425.37 MB`** (after graph build, `+935.55 MB` OS working-set delta). Per-query `tracemalloc` peak is `0.015–3.09 MB` (Indexed) vs. `32.3–386.8 MB` (Vectorized Pandas) and `366.9–565.4 MB` (Python FullScan).
- **Amortized Break-Even (Analytical Projection $C(n) = B + n \cdot t$, excluding common ingestion; mixed workload with measured `R5`):** One-time graph build (`10.633s` replication median; `11.033s` Stage 7 median) breaks even at **`n* = 7` queries** (observed sample range `6–7`; Stage 7: `n* = 6`) against pure-Python `FullScanAnalyzer`, and **`n* = 62` queries** (observed sample range `50–76`; `11–53` for high-reach/multi-SKU queries) against `VectorizedPandasFullScanAnalyzer`. Neither single point estimate is universal; `AssortmentGraph` excels for interactive multi-query applications while vectorized full scans remain strong for one-off batch queries.

---

## 8. Economic Assumptions and Explicit Limitations

1. **Observed Behavior vs. Behavioral Inference:** Repeated historical purchases ($w(h, p) \ge 2$) are descriptive counts and do **not** prove consumer brand loyalty; historical purchases of other same-category items do **not** prove willingness to substitute upon delisting.
2. **Non-Causal Scenario Scores:** The substitution-willingness parameter $\gamma \in [0, 1]$ is an analyst-specified sensitivity parameter, **not** an empirically estimated choice probability or cross-price elasticity. Household-equivalent risk sums and historical sales-at-risk are **not** predicted churn counts or identified causal counterfactuals.
3. **Unmodeled Mechanisms:** The framework does not model cross-category substitution, substitution capacity constraints or multi-SKU competition for a shared substitute, pricing/promotional changes, store-level stockouts, competitor store switching, or household panel entry ramp-up (Weeks 1–15).
4. **Static Historical Scope:** All metrics summarize observed two-year historical transactions (`DAY` 1–711, `WEEK_NO` 1–102) without forecasting future demand.
