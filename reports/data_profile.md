# Stage 1 Data Profile and Exploratory Data Analysis Report

**Project:** Retail Assortment Risk Analysis under Consumer Substitution Uncertainty (SI 507 Capstone)  
**Stage:** Stage 1 — Requirements Analysis, Exploratory Data Analysis, and Project Planning  
**Date:** 2026-11-27  
**Reproducibility Script:** `scripts/stage1_eda.py`  
**Structured Output:** `reports/eda_summary.json`  
**Figures:** `reports/figures/`

> **Research Integrity Notice:** All numerical statistics reported in this document were computed directly from the unmodified raw files in `data/raw/` using `scripts/stage1_eda.py`. Verified empirical observations are separated from proposed cleaning decisions and modeling assumptions throughout.

---

## 1. Raw Dataset Inspection

Two CSV files are present in `data/raw/` from the publicly available dunnhumby *The Complete Journey* retail transaction dataset. Both files were inspected in read-only mode and preserved without modification.

### 1.1 File Inventory and Grain

| File Name | Size (Bytes) | Size (MB) | Rows | Columns | Exact Duplicate Rows | Observed Primary Key |
|---|---:|---:|---:|---:|---:|---|
| `product.csv` | 6,429,896 | 6.132 | 92,353 | 7 | 0 | `PRODUCT_ID` (92,353 unique; 0 duplicates) |
| `transaction_data.csv` | 141,742,346 | 135.176 | 2,595,732 | 12 | 0 | `(BASKET_ID, PRODUCT_ID)` (0 duplicates across all 2,595,732 rows) |

### 1.2 Schema and Column-Level Diagnostics

#### `data/raw/product.csv`

| Column | Inferred `dtype` | Pandas Nulls | Unique Values | Hidden Missing / Sentinel Values | Range / Domain Notes |
|---|---|---:|---:|---|---|
| `PRODUCT_ID` | `int64` | 0 | 92,353 | None | Min `25671`, Max `18316298`; all `> 0`; unique primary key |
| `MANUFACTURER` | `int64` | 0 | 6,476 | None | Min `1`, Max `6477` (anonymized manufacturer code) |
| `DEPARTMENT` | `object` | 0 | 44 | 15 whitespace-only (`" "`) | Coarse store department (e.g., `GROCERY`, `DRUG GM`, `PRODUCE`) |
| `BRAND` | `object` | 0 | 2 | None | `National` (78,537; 85.04%) and `Private` (13,816; 14.96%) |
| `COMMODITY_DESC` | `object` | 0 | 308 | 15 whitespace-only (`" "`), 490 `"NO COMMODITY DESCRIPTION"`, 52 `"UNKNOWN"` (557 total; 0.60%) | Mid-level product category |
| `SUB_COMMODITY_DESC` | `object` | 0 | 2,383 | 15 whitespace-only (`" "`), 429 `"NO SUBCOMMODITY DESCRIPTION"` (444 total; 0.48%) | Fine-grained product category |
| `CURR_SIZE_OF_PRODUCT` | `object` | 0 | 4,345 | 30,607 whitespace-only (`" "`; 33.14%) | Package size string (e.g., `14 OZ`, `22 LB`); sparsely populated |

#### `data/raw/transaction_data.csv`

| Column | Inferred `dtype` | Pandas Nulls | Unique Values | Min | Max | Definition & Domain Notes |
|---|---|---:|---:|---:|---:|---|
| `household_key` | `int64` | 0 | 2,500 | 1 | 2,500 | Anonymized household identifier (all `> 0`) |
| `BASKET_ID` | `int64` | 0 | 276,484 | 26,984,851,472 | 42,305,362,535 | Shopping trip / basket identifier |
| `DAY` | `int64` | 0 | 711 | 1 | 711 | Day index over ~2 years |
| `PRODUCT_ID` | `int64` | 0 | 92,339 | 25,671 | 18,316,298 | Foreign key to `product.csv` |
| `QUANTITY` | `int64` | 0 | 11,746 | 0 | 89,638 | Units purchased (exception: fuel recorded in milligallons) |
| `SALES_VALUE` | `float64` | 0 | 5,502 | 0.00 | 840.00 | Net dollar amount paid by household (excluding retail discount) |
| `STORE_ID` | `int64` | 0 | 582 | 1 | 34,280 | Store location identifier |
| `RETAIL_DISC` | `float64` | 0 | 2,414 | -180.00 | 3.99 | Loyalty/retail discount (normally `<= 0`; 36 rows `> 0`) |
| `TRANS_TIME` | `int64` | 0 | 1,440 | 0 | 2,359 | Time of transaction in `HHMM` format (0 invalid timestamps) |
| `WEEK_NO` | `int64` | 0 | 102 | 1 | 102 | Week index (Week 1: days 1–5; Weeks 2–101: 7 days each; Week 102: days 706–711) |
| `COUPON_DISC` | `float64` | 0 | 415 | -55.93 | 0.00 | Manufacturer coupon discount (`<= 0`) |
| `COUPON_MATCH_DISC` | `float64` | 0 | 80 | -7.70 | 0.00 | Retailer coupon match discount (`<= 0`) |

### 1.3 Relational Integrity and Key Consistency

- **Transaction-to-Product Join (`PRODUCT_ID`):** Every `PRODUCT_ID` appearing in `transaction_data.csv` (92,339 unique IDs) exists in `product.csv` (**0 orphan transactions**).
- **Unpurchased Catalog Products:** **14 products** (0.02% of `product.csv`) never appear in `transaction_data.csv`. An additional **324 products** appear *only* on `QUANTITY == 0` lines, leaving **92,015 products** with at least one positive-quantity purchase (`338` catalog products with zero positive-quantity purchases).
- **Basket Integrity:** Every `BASKET_ID` maps uniquely to a single `household_key` (0 multi-household baskets), a single `DAY` (0 multi-day baskets), and a single `STORE_ID` (0 multi-store baskets).
- **Line-Item Uniqueness:** There are **0 duplicate `(BASKET_ID, PRODUCT_ID)` rows** and **0 duplicate `(household_key, BASKET_ID, PRODUCT_ID)` rows**. Consequently, counting transaction rows per `(household_key, PRODUCT_ID)` is empirically identical to counting distinct shopping baskets (`0` discrepancies across all 1,401,469 raw edges and all 1,395,171 positive-quantity edges).
- **Temporal Alignment:** Every row satisfies `WEEK_NO == ((DAY + 1) // 7) + 1` with **0 mismatches**. Week 1 contains 5 days (`DAY` 1–5), Weeks 2–101 contain 7 days each, and Week 102 contains 6 days (`DAY` 706–711). All `TRANS_TIME` values are valid `HHMM` integers (`0000`–`2359`, minutes `00`–`59`).

### 1.4 Data Quality Issues Identified

1. **Zero-Quantity Rows (`QUANTITY == 0`):** **14,466 rows** (0.56% of transactions) have `QUANTITY == 0` (and 0 rows have `QUANTITY < 0`). These likely represent voided scans, price adjustments, or coupon/placeholder lines rather than physical product acquisitions.
   - Notably, **7,839** of these rows belong to the **15 catalog products** whose `DEPARTMENT`, `COMMODITY_DESC`, and `SUB_COMMODITY_DESC` are whitespace-only (`" "`). In fact, **100% (7,839 / 7,839)** of transactions for those 15 blank-category products have `QUANTITY == 0`.
   - **67 rows** have `QUANTITY == 0` and `SALES_VALUE > 0`; of those, **29 rows** exhibit IEEE-754 floating-point residue (`0 < SALES_VALUE < 0.01`, e.g., `5.55e-17` to `1.78e-15`).
2. **Zero-Sales Rows (`SALES_VALUE == 0`):** **18,850 rows** (0.73%) have `SALES_VALUE == 0` (and 0 rows have `SALES_VALUE < 0`).
   - **14,399** of these also have `QUANTITY == 0`.
   - **4,451 rows** have `QUANTITY > 0` and `SALES_VALUE == 0` (top categories: `BAG SNACKS`, `COUPONS/STORE & MFG`, `COOKIES`, `LUNCHMEAT`, `SOFT DRINKS`), consistent with promotional/free items (e.g., buy-one-get-one or 100% coupon-covered purchases) where the household genuinely acquired the item.
3. **Extreme `QUANTITY` Values from Fuel Unit Encoding:** **23,136 rows** have `QUANTITY > 100` (up to `89,638`), inflating raw mean quantity to `100.43` (std `1,153.44`) despite a median of `1.0` and P99 of `10.0`. Inspection confirms **23,135 of these 23,136 rows (99.996%)** are `GASOLINE-REG UNLEADED` under `KIOSK-GAS` (20,261 + 6 rows) and `MISC SALES TRAN` (2,868 rows), where quantity is recorded in thousandths of a gallon (milligallons). Only 1 non-fuel row (`PRODUCE / CORN WHITE`) exceeds 100 units.
4. **Hidden Missingness and Sentinel Strings in Product Taxonomy:** Although pandas reports 0 `NaN` values, stripping whitespace reveals:
   - `DEPARTMENT`: 15 blank products (`7,839` raw rows; `0` positive-quantity rows).
   - `COMMODITY_DESC`: 557 uninformative products (`15` blank, `490` `"NO COMMODITY DESCRIPTION"`, `52` `"UNKNOWN"`), covering `11,291` raw transaction rows.
   - `SUB_COMMODITY_DESC`: 444 uninformative products (`15` blank, `429` `"NO SUBCOMMODITY DESCRIPTION"`), covering `10,049` raw transaction rows.
   - `CURR_SIZE_OF_PRODUCT`: 30,607 blank products (33.14%).
5. **Non-Standard `RETAIL_DISC > 0`:** **36 rows** have positive `RETAIL_DISC` (mostly IEEE-754 residue near `1e-16` on `QUANTITY == 0` rows, up to `3.99`). `RETAIL_DISC` is not used in graph edge construction.
6. **Non-Merchandise / Miscellaneous Transaction Lines:** `COUPON/MISC ITEMS` accounts for `27,849` rows (predominantly `KIOSK-GAS` fuel plus misc transactions), and `MISC. TRANS.` accounts for `2,351` rows.

---

## 2. Exploratory Data Analysis (EDA)

### 2.1 Transaction Characteristics

| Metric | Observed Value |
|---|---:|
| Total raw transaction rows | 2,595,732 |
| Positive-quantity transaction rows (`QUANTITY > 0`) | 2,581,266 (99.44%) |
| Unique households (`household_key`) | 2,500 |
| Unique products in catalog (`product.csv`) | 92,353 |
| Unique products in raw transactions / positive-quantity transactions | 92,339 / 92,015 |
| Unique shopping baskets (`BASKET_ID`) | 276,484 |
| Unique stores (`STORE_ID`) | 582 |
| Total raw sales value | \$8,057,463.08 |
| Taxonomy cardinality (catalog & purchased) | 44 Departments, 308 Commodities, 2,383 Sub-Commodities |

#### Activity, Quantity, and Spending Distributions (Raw Transactions)

| Distribution | Mean | Std | Min | P25 | Median | P75 | P90 | P99 | Max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Household transaction rows | 1,038.3 | 999.1 | 4 | 325.0 | 734.0 | 1,454.5 | 2,357.2 | 4,588.4 | 6,851 |
| Household distinct baskets | 110.6 | 115.7 | 1 | 39.0 | 79.0 | 142.3 | 229.1 | 553.1 | 1,300 |
| Household total spend (\$) | 3,222.99 | 3,349.03 | 8.17 | 970.74 | 2,157.75 | 4,413.32 | 7,448.22 | 15,325.02 | 38,319.79 |
| Household active weeks | 49.6 | 25.5 | 1 | 28.0 | 50.0 | 71.0 | 84.0 | 97.0 | 102 |
| Product transaction/basket count | 28.1 | 192.0 | 1 | 1.0 | 3.0 | 13.0 | 57.0 | 365.6 | 29,778 |
| Product total sales (\$) | 87.26 | 1,722.82 | 0.00 | 3.50 | 10.89 | 47.13 | 167.88 | 1,023.34 | 503,867.11 |
| Row `QUANTITY` (positive only) | 100.99 | 1,156.64 | 1 | 1.0 | 1.0 | 1.0 | 2.0 | 10.0 | 89,638 |
| Row `SALES_VALUE` (raw, \$) | 3.10 | 4.18 | 0.00 | 1.29 | 2.00 | 3.49 | 5.82 | 20.00 | 840.00 |

#### Product Popularity and Sales Concentration

Purchasing is heavily right-skewed across the 92,339 purchased products:

| Product Rank Tier | Number of Products | Share of Total Sales (%) | Share of Total Transactions (%) |
|---|---:|---:|---:|
| Top 1% | 923 | 37.74% | 35.15% |
| Top 5% | 4,617 | 61.89% | 62.61% |
| Top 10% | 9,234 | 75.26% | 77.09% |
| Top 20% | 18,468 | 87.57% | 89.38% |
| Top 50% | 46,170 | 97.59% | 97.69% |

#### Temporal Purchasing Patterns

Across the 102-week observation window (`DAY` 1–711), weekly activity exhibits an initial panel ramp-up during Weeks 1–15 before stabilizing:
- **Week 1:** 88 active households (1,881 transactions).
- **Weeks 1–10 average:** 391.5 active households/week.
- **Weeks 20–90 steady-state average:** 1,323.3 active households/week (median across all 102 weeks: 1,313 active households, 27,202.5 transactions, \$84,936.74 sales).
- **Week 102:** 1,205 active households (6-day partial final week).

![Product Popularity Concentration and Weekly Temporal Patterns](figures/concentration_and_temporal_patterns.png)

---

### 2.2 Household Purchasing Behavior

| Metric | Mean | Std | Min | P25 | Median | P75 | P90 | Max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Distinct products per household (raw) | 560.6 | 436.0 | 4 | 230.8 | 455.0 | 788.0 | 1,147.1 | 3,159 |
| Distinct departments per household | 13.0 | 3.8 | 1 | 10.0 | 13.0 | 16.0 | 18.0 | 24 |
| Distinct commodities per household | 115.5 | 45.9 | 3 | 83.0 | 118.0 | 150.0 | 174.0 | 243 |
| Distinct sub-commodities per household | 246.4 | 142.0 | 4 | 138.0 | 230.0 | 338.0 | 439.1 | 904 |
| Share of a household's products repeated (`w >= 2`) | 22.6% | 9.5% | 0.0% | 16.1% | 22.9% | 29.5% | 34.6% | 55.3% |
| Top-1 product share of household baskets | 3.39% | 3.28% | 0.53% | 1.80% | 2.56% | 3.83% | 5.85% | 66.67% |

- **Repeat Purchase Patterns:** Across all 1,395,171 positive-quantity `(household, product)` pairs, **26.85%** involve repeat purchases (`w >= 2` distinct baskets), while **73.15%** are single-basket purchases (`w = 1`). *(Observed frequency only; repeat purchase is NOT interpreted as proven consumer loyalty.)*
- **Within-Category Multi-Product Purchasing History (Positive-Quantity Edges, Valid Categories):**
  - *Stage 1 Exploratory Flat-Label Baseline (Superseded by Stage 3 Hierarchical Keys Below):*
    - Flat `COMMODITY_DESC`: `68.83%` of `(household, commodity)` pairs (`285,628` pairs) had ≥2 products; `93.61%` of valid-category edges had ≥1 alternative.
    - Flat `SUB_COMMODITY_DESC`: `45.33%` of `(household, sub-commodity)` pairs (`611,791` pairs) had ≥2 products; `76.00%` of valid-category edges had ≥1 alternative.
  - **Stage 3 Validated Hierarchical Composite-Key Coverage (`reports/ingestion_validation.json`, pandas `3.1.1`):**
    Because Stage 2 verified that **805 of 2,381** valid `SUB_COMMODITY_DESC` labels collide across multiple `COMMODITY_DESC`s and **35 of 305** valid `COMMODITY_DESC` labels collide across multiple `DEPARTMENT`s, candidate-alternative coverage was recomputed using the approved composite keys across all `1,395,171` unique positive-quantity edges (`1,392,950` valid-key edges + `2,221` missing-key edges):
    - **Hierarchical `sub_commodity` `(department, commodity, sub_commodity)` (`3,842` valid keys):** `1,041,520` edges (**74.77%** of `1,392,950` valid-key edges; **74.65%** of all `1,395,171` edges) have ≥1 historical alternative, while `353,651` edges (**25.35%** of all edges: `351,430` valid-key singletons + `2,221` missing-key edges) have **no** observed alternative. Across **`626,702` total `(household, composite_sub_commodity)` pairs (all pairs with ≥1 purchased product)**, **`275,272` pairs (43.92%)** contain ≥2 distinct products and `351,430` pairs contain exactly 1 product (median `1.0`, mean `2.223`). Flat labels had overstated sub-commodity alternative coverage by **1.23 percentage points** due to cross-commodity name collisions.
    - **Hierarchical `commodity` `(department, commodity)` (`351` valid keys):** `1,300,800` edges (**93.38%** of `1,392,950` valid-key edges; **93.24%** of all `1,395,171` edges) have ≥1 historical alternative, while `94,371` edges (**6.76%** of all edges: `92,150` valid-key singletons + `2,221` missing-key edges) have **no** observed alternative. Across **`288,296` total `(household, composite_commodity)` pairs (all pairs with ≥1 purchased product)**, **`196,146` pairs (68.04%)** contain ≥2 distinct products and `92,150` pairs contain exactly 1 product (median `3.0`, mean `4.832`). Flat labels had overstated commodity coverage by **0.23 percentage points**.
    - *Why both granularities have identical valid-key edge counts (`1,392,950`) on this dataset:* All `444` catalog SKUs missing `SUB_COMMODITY_DESC` also lack `COMMODITY_DESC`, and the `113` SKUs that have a valid `SUB_COMMODITY_DESC` while missing `COMMODITY_DESC` evaluate to `None` under both composite keys (`557` total `None`-key catalog SKUs, accounting for `2,221` active edges). Verified independently via `AssortmentGraph` in `reports/graph_validation.json`.
  - **Analytical Implication:** Comparing both hierarchical granularities (`(department, commodity, sub_commodity)` as default vs. `(department, commodity)` as broader sensitivity check) cleanly separates buffered from unbuffered household exposure without false cross-category matches. *(Historical purchases of other category items are NOT interpreted as demonstrated substitution behavior.)*

---

### 2.3 Product Characteristics and Long-Tail Exposure

- **Top Departments by Transactions:** `GROCERY` (1,646,076 rows; 39,019 products; \$4.09M), `DRUG GM` (277,232 rows; 31,523 products; \$1.06M), `PRODUCE` (257,290 rows; 3,117 products; \$0.56M), `MEAT-PCKGD` (111,957 rows), `MEAT` (88,416 rows), `DELI` (62,787 rows).
- **Category Breadth:**
  - `COMMODITY_DESC` (308 categories): median **177.5** catalog products/category (mean 299.8, max 2,785); **6 singleton commodities** (1 product only).
  - `SUB_COMMODITY_DESC` (2,383 categories): median **15.0** catalog products/category (mean 38.8, max 1,005); **241 singleton sub-commodities** in catalog (**236** among purchased products).
- **Long-Tail Distribution (Positive-Quantity Products, $N = 92,015$):**
  - **40.35%** (37,128 products) were purchased by only **1 household**.
  - **66.54%** were purchased by **≤5 households**; **75.98%** by **≤10 households**.
  - **36.45%** appear in only a single transaction.
- **Why Sales Rankings Alone Can Overlook Household Exposure:**
  - Among the bottom 50% of purchased products by total sales (`total_sales <= $10.98`, 46,053 products), **4,433 products (9.63%)** have at least one repeat-purchasing household (`w >= 2`), and **201 products** have at least one household buying them across **≥5 distinct baskets**.
  - Even within the lowest sales decile (`total_sales <= $1.85`, 9,230 products), product-level exposure reaches up to **174 distinct households** (mean 1.09, median 1.0).

![Observed Within-Category Alternatives and Household Exposure by Sales Decile](figures/category_alternatives_and_exposure.png)

---

### 2.4 Graph-Oriented Exploratory Analysis

Constructing a weighted bipartite graph $G = (H, P, E, w)$ where $H$ is households, $P$ is products, and edges $E \subseteq H \times P$ are weighted by historical purchase frequency (distinct baskets):

| Graph Property | Raw Transactions | Positive-Quantity Cleaned (`QUANTITY > 0`) |
|---|---:|---:|
| Transaction rows $|T|$ | 2,595,732 | 2,581,266 |
| Household vertices $|H|$ | 2,500 | 2,500 |
| Purchased product vertices $|P_{\text{act}}|$ | 92,339 | 92,015 (Catalog $|P_{\text{cat}}| = 92,353$) |
| Unique household-product edges $|E|$ | 1,401,469 | 1,395,171 |
| Transaction-to-edge compression ratio $|T|/|E|$ | 1.852× | 1.850× |
| Edge density $|E| / (|H| \cdot |P_{\text{act}}|)$ | 0.006071 (0.607%) | 0.006065 (0.607%) |
| Graph sparsity $1 - \text{density}$ | 99.3929% | 99.3935% |
| Edges where `tx_count != basket_count` | 0 | 0 |
| Household degree $d(h)$ (min / median / mean / P95 / max) | 4 / 455 / 560.6 / 1,405 / 3,159 | 4 / 453 / 558.1 / 1,402 / 3,144 |
| Product degree $d(p)$ (min / median / mean / P95 / max) | 1 / 2 / 15.18 / 69 / 2,069 | 1 / 2 / 15.16 / 69 / 2,069 |
| Edge weight $w(h,p)$ (min / median / mean / P95 / P99 / max) | 1 / 1 / 1.85 / 5 / 14 / 246 | 1 / 1 / 1.85 / 5 / 13 / 246 |

#### Edge-Weight Frequency Buckets (Positive-Quantity Graph)

| Edge Weight (`basket_count`) | Edge Count | Share of Edges (%) |
|---|---:|---:|
| $w = 1$ | 1,020,623 | 73.15% |
| $2 \le w \le 4$ | 292,597 | 20.97% |
| $5 \le w \le 9$ | 56,476 | 4.05% |
| $w \ge 10$ | 25,475 | 1.83% |

#### Product Household Exposure Across Sales Deciles (Positive-Quantity Graph)

| Sales Decile | Products | Sales Range (\$) | Mean Households | Median Households | Max Households | Mean Baskets |
|---:|---:|---|---:|---:|---:|---:|
| 1 (Lowest) | 9,230 | 0.00 – 1.85 | 1.09 | 1.0 | 174 | 1.14 |
| 2 | 10,595 | 1.86 – 2.99 | 1.17 | 1.0 | 9 | 1.22 |
| 3 | 7,784 | 3.00 – 4.47 | 1.39 | 1.0 | 15 | 1.52 |
| 4 | 9,361 | 4.47 – 6.98 | 1.71 | 1.0 | 22 | 1.91 |
| 5 | 9,083 | 6.99 – 10.98 | 2.32 | 2.0 | 33 | 2.67 |
| 6 | 9,159 | 10.99 – 18.68 | 3.78 | 3.0 | 40 | 4.45 |
| 7 | 9,199 | 18.69 – 33.84 | 6.30 | 5.0 | 72 | 7.85 |
| 8 | 9,201 | 33.85 – 68.13 | 12.29 | 10.0 | 136 | 16.43 |
| 9 | 9,201 | 68.17 – 168.74 | 26.53 | 22.0 | 247 | 39.70 |
| 10 (Highest) | 9,202 | 168.75 – 503,867.11 | 95.09 | 64.0 | 2,069 | 203.70 |

![Bipartite Graph Degree and Edge-Weight Distributions](figures/bipartite_graph_distributions.png)

#### Algorithmic Design Implications of Graph Sparsity

- The graph is **99.39% sparse** with highly asymmetric degrees: the median product is bought by only **2 households** (mean **15.16**), whereas the raw transaction log contains **2,581,266** positive-quantity rows.
- The ratio of transaction rows to mean product degree is $|T| / \bar{d}(p) \approx \mathbf{170,241\times}$ (and over **1,290,000×** relative to the median product degree of 2).
- Therefore, an independent full-scan algorithm must scan all $O(|T|)$ rows on every query regardless of how few households actually bought the removed product(s), whereas a bidirectional adjacency index (`product_to_households` + `household_to_products` + `category_to_products`) accesses only the exposed neighborhood $E(R)$ and their relevant category intersections. Formal runtime tradeoffs (including one-time index construction cost) will be empirically measured in Stage 7.

---

## 3. Proposed Data Cleaning and Preprocessing Plan

All cleaning rules operate in memory or output to `data/processed/` (git-ignored) and **never modify** `data/raw/`.

| # | Data Quality Problem | Proposed Treatment | Justification | Potential Information Loss | Potential Effect on Research Results |
|---|---|---|---|---|---|
| 1 | **Zero-quantity rows** (`QUANTITY == 0`: 14,466 rows; 0.56%), including 7,839 blank-category lines and 29 floating-point residue rows | Exclude rows with `QUANTITY <= 0` (also guard against `SALES_VALUE < 0` for general inputs). | Zero-quantity entries represent voids, adjustments, or non-item placeholders rather than realized product acquisitions; removing them also eliminates all 7,839 blank-department lines. | Removes 324 products that *only* appeared on zero-quantity lines and 67 rows with `QUANTITY == 0, SALES_VALUE > 0`. | Prevents phantom household-product edges and spurious blank-category exposure without distorting genuine purchases. |
| 2 | **Zero-sales positive-quantity rows** (`QUANTITY > 0, SALES_VALUE == 0`: 4,451 rows; 0.17%) | **Retain** these rows in the graph; keep `SALES_VALUE = 0.0` (clamp IEEE-754 residue `< 0.005` on retained rows only if non-zero—none exist for `QUANTITY > 0`). | Households physically obtained these items (e.g., BOGO or 100% coupon-covered snacks/cookies). Discarding them would undercount exposure to promoted products. | None for edge membership/frequency; zero contribution to dollar sales metrics. | Preserves behavioral exposure for heavily promoted items; spend-weighted risk metrics reflect net dollars paid (`$0`). |
| 3 | **Hidden whitespace & sentinel category labels** (`" "`, `"NO COMMODITY DESCRIPTION"`, `"NO SUBCOMMODITY DESCRIPTION"`, `"UNKNOWN"`) | Strip leading/trailing whitespace from all product string columns; normalize sentinel labels to `None` (invalid/unknown category) rather than treating `"UNKNOWN"` as a real shared category. | Prevents unrelated uncategorized products from being falsely treated as within-category substitutes for each other. | 557 catalog products lack a valid `COMMODITY_DESC` (444 lack a valid `SUB_COMMODITY_DESC`). | Households purchasing uncategorized removed items will have empty candidate substitute sets (`S = ∅`), conservatively avoiding false substitute matches; flagged explicitly in UI/outputs. |
| 4 | **Duplicate `(BASKET_ID, PRODUCT_ID)` records** (0 in raw dataset, possible in general inputs) | Validate and aggregate transactions by `(household_key, PRODUCT_ID)` using `nunique(BASKET_ID)` for edge weight `w(h,p)` and `sum(SALES_VALUE)` for `total_sales(h,p)`. | Guarantees deterministic, duplicate-safe edge weights even on synthetic or future datasets where a basket line is split across multiple rows. | Collapses within-basket line splits (0 in current dataset). | Guarantees identical results on current data (`tx_count == basket_count`) and protects correctness on edge-case tests. |
| 5 | **Invalid or missing identifiers** (0 in raw dataset, required for robustness) | Drop/reject rows with null or non-positive `household_key`, `PRODUCT_ID`, or `BASKET_ID`, and log counts; cast IDs to Python `int` and `SALES_VALUE` to `float`. | Enforces graph vertex integrity and prevents type-mismatch lookup failures (e.g., `int` vs `str`). | None on current dataset (0 invalid IDs). | Ensures deterministic behavior and clean error handling on malformed inputs. |
| 6 | **Transaction-product join & unpurchased catalog products** (0 orphan transactions; 14 unpurchased catalog products + 324 zero-qty-only products) | Perform an inner-verified left join of cleaned transactions to `product.csv` (asserting 0 orphan `PRODUCT_ID`s, or logging/handling if encountered in tests); retain all 92,353 `product.csv` entries in the catalog index with degree `0` for unpurchased items. | Allows users to query any catalog product cleanly (returning 0 exposed households if unpurchased) instead of throwing KeyError. | None. | Explicitly supports the required edge case of products with zero recorded purchases. |
| 7 | **Fuel milligallon `QUANTITY` outliers** (23,135 gasoline rows with `QUANTITY > 100`, max 89,638) | Use **distinct shopping basket frequency** (`w(h,p) = nunique(BASKET_ID)`) as the primary edge weight rather than raw `QUANTITY`. Optionally expose a UI filter to exclude non-grocery/fuel/misc departments (`KIOSK-GAS`, `MISC. TRANS.`, `MISC SALES TRAN`) while keeping full cleaned data as default. | Distinct shopping trips are unit-invariant across count items, weighed produce, and milligallon gasoline. Excluding departments arbitrarily would violate non-arbitrary data removal rules. | Does not distinguish buying 1 vs. 5 cans in a single shopping trip. | Eliminates distortion from fuel milligallons while preserving full transaction coverage; trip-vs-unit limitation is documented transparently. |
| 8 | **Category granularity definition** (`SUB_COMMODITY_DESC` vs. `COMMODITY_DESC`) | Support both `SUB_COMMODITY_DESC` (default, 2,383 fine-grained peer groups) and `COMMODITY_DESC` (308 broader categories) as a user-selectable configuration parameter. | `SUB_COMMODITY_DESC` better approximates functional peers (e.g., white milk vs. flavored milk), whereas `COMMODITY_DESC` tests broader within-category substitution sensitivity. | None; both indices are retained. | Directly enables sensitivity analysis over category boundary definitions. |

### 3.1 Automated Data Validation Checklist (for Stage 3 Implementation)

Every ingestion run will verify and report:
1. Required columns present in both CSV files with expected convertible dtypes.
2. Row counts before/after filtering (`raw_rows`, `dropped_invalid_id_rows`, `dropped_nonpositive_qty_rows`, `retained_rows`).
3. Referential integrity (`orphan_product_ids == 0` on Complete Journey data; configurable strict vs. drop policy for malformed test inputs).
4. Uniqueness of `PRODUCT_ID` in `product.csv`.
5. Non-negativity of edge weights (`w(h,p) >= 1` for every edge in $E$) and sales values (`total_sales >= 0.0`).

---

## 4. Data Limitations and Research Implications

1. **No Direct Observation of Counterfactual Substitution:** Historical transaction data show what households bought under the *existing* assortment, not what they *would* do if a product were removed. Therefore:
   - Repeated purchases (`w >= 2`) indicate historical purchase frequency, **not** proven consumer loyalty or inability to switch.
   - Historical purchases of other products in the same category indicate observed co-experience with potential alternatives, **not** demonstrated substitution under delisting.
   - All scenario risk indicators represent **assumption-driven sensitivity bounds**, not causal churn forecasts.
2. **No Stockout, Assortment Availability, or Competitor Data:** A household purchasing only one SKU in a category may never have seen alternatives in stock, or may buy alternatives at competing retailers not covered by dunnhumby.
3. **Panel Ramp-Up Period (Weeks 1–15):** Active household participation ramps up from 88 in Week 1 to ~1,320 by Week 18. Because our baseline graph aggregates across the full 2-year observation window, households entering earlier have longer exposure windows. (Documented as a known limitation; temporal window filtering can be noted as future work.)
4. **Absence of Demographics / Price Elasticity Files in `data/raw/`:** Only `product.csv` and `transaction_data.csv` are present in `data/raw/`. Risk metrics therefore focus on household purchasing history, product exposure, sales value, and category structure rather than demographic segmentation or structural demand estimation.
5. **Product Taxonomy Limitations:** Category labels (`COMMODITY_DESC`, `SUB_COMMODITY_DESC`) are retailer-defined accounting taxonomies, not economic cross-price-elasticity clusters; two items in the same sub-commodity may differ in dietary/size attributes (`CURR_SIZE_OF_PRODUCT` is blank for 33.14% of SKUs), and cross-category substitutes (e.g., butter vs. margarine) are outside single-category definitions.
