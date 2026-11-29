# System Specification (`SPEC.md`)

**Project:** Retail Assortment Risk Analysis under Consumer Substitution Uncertainty  
**Course:** SI 507 Fall 2026 — Capstone Project  
**Status:** Stage 10.3 Final Verification & Documentation Closure Complete (Technical GitHub Upload Ready; Milestone 1 Formal Proposal Drafted, Pending Teaching-Team Approval — Formal Course Milestones Not Yet Submitted)  
**Authoritative Reference:** `references/final_project_spec.pdf`

---

## 1. What the System Claims to Do (and What It Does Not Claim)

### 1.1 System Purpose, Inputs, and Outputs
This system is a reproducible, data-driven decision-support tool that identifies households historically exposed to hypothetical product removals from a retail assortment and quantifies how household-level and aggregate exposure risks vary across explicitly parameterized consumer substitution assumptions.

- **Inputs:**
  1. Retail product catalog CSV (`data/raw/product.csv`) with product identifiers and category hierarchy (`DEPARTMENT`, `COMMODITY_DESC`, `SUB_COMMODITY_DESC`, `BRAND`, `CURR_SIZE_OF_PRODUCT`).
  2. Household transaction log CSV (`data/raw/transaction_data.csv`) with `household_key`, `BASKET_ID`, `PRODUCT_ID`, `QUANTITY`, `SALES_VALUE`, `DAY`, `WEEK_NO`, `STORE_ID`, and discount/time fields.
  3. Analysis query parameters: a removal set $R$ of catalog `PRODUCT_ID`s (single or multiple), a category granularity $\ell \in \{\texttt{sub\_commodity}, \texttt{commodity}\}$, and a non-empty sequence of `SubstitutionScenario` definitions $\Sigma$.
- **Outputs:**
  1. The exact deduplicated set of historically exposed households $E(R)$, together with each exposed household's removed product-basket purchase incidences, removed sales value, and shares of total household activity.
  2. For each exposed household $h \in E(R)$ and each removed item $p \in R_h$, the exact set of historically purchased remaining same-category candidate substitutes $S_\ell(h, p; R)$ and their historical basket frequencies.
  3. Household-level and aggregate scenario-based retention risk scores across alternative substitution assumptions (Conservative, Binary Optimistic, and Parametric Partial-Substitution with $\gamma \in [0, 1]$), reported separately for household count, product-basket purchase incidences, and sales value, plus the scenario uncertainty spread.
  4. Verified output equivalence between the indexed bipartite-graph engine and an independent naive full-scan baseline, accompanied by reproducible Stage 7 empirical build-time, query-time, scaling, memory, and break-even evidence.

### 1.2 Explicit Non-Claims and Analytical Boundaries
To preserve academic and economic integrity, this system explicitly **does not**:
- Claim causal identification of consumer responses to product delisting or treat hypothetical removal scenarios as identified causal counterfactuals.
- Interpret repeated historical purchases ($w(h, p) \ge 2$) as proven consumer brand or item loyalty.
- Interpret historical purchases of other within-category items ($S_\ell(h, p; R) \neq \emptyset$) as demonstrated willingness to substitute upon delisting.
- Estimate actual consumer substitution probabilities, demand elasticities, or real-world customer churn rates.
- Claim that the Conservative–Optimistic scenario interval bounds actual empirical churn; these bounds hold strictly **within the specified parametric modeling framework**.
- Model cross-category substitution, price changes, promotions, store-level stockouts, or shopping at competing retailers.

---

## 2. Falsification Line (Mandatory Contract Condition)

> **Falsification Line:** *If, for any valid cleaned dataset, category granularity $\ell \in \{\texttt{sub\_commodity}, \texttt{commodity}\}$, scenario set $\Sigma$, and valid catalog product removal set $R$, `IndexedAssortmentAnalyzer` returns an exposed household set, removed-product purchase incidence count, or eligible candidate substitute set that differs from either the independently implemented `FullScanAnalyzer` or the exact Section 4.1–4.3 definitions, or returns any household or aggregate floating-point scenario risk score or monetary aggregate outside `math.isclose(..., rel_tol=1e-9, abs_tol=1e-9)` of either `FullScanAnalyzer` or the exact Section 4.4–4.5 closed-form formulas, then the system violates its specification.*

*(Clarification updated in Stages 5 & 10.2: Discrete outputs — identifiers, sets, counts, and distinct-basket frequencies — require exact equality. Floating-point risk scores and monetary aggregates use combined `rel_tol=1e-9, abs_tol=1e-9` rather than a pure absolute `1e-9` bound because IEEE-754 summation across millions of rows totaling millions of dollars can vary by ~$10^{-5}$ in absolute terms — ~`$7 \times 10^{-12}`$ relative, as observed in Stage 4's `$0.00006` sales reconciliation difference — while risk scores in `[0, 1]` retain strict `1e-9` precision. Including agreement with Section 4.1–4.5 closed-form definitions directly guards against shared-code bugs, enforced via independently hand-calculated rational tests in `tests/test_scenarios.py`, `tests/test_baseline_analyzer.py`, and `tests/test_indexed_analyzer.py` and independently cross-checked against a standalone pandas re-implementation during the Stage 10.1 audit.)*

This condition is concrete, deterministic, and directly checkable via automated differential tests in `pytest` without inspecting implementation internals. Performance expectations are verified separately via Stage 7 benchmarks (Section 10).

---

## 3. Data Contract

### 3.1 Data Sources and Immutability
The system uses two unmodified CSV files from dunnhumby's publicly available *The Complete Journey* dataset stored locally under `data/raw/` (excluded from Git via `.gitignore`; acquisition steps documented in `README.md`):

| Source File | Verified Local Size | Verified Rows | Required Fields | Grain / Primary Key |
|---|---:|---:|---|---|
| `data/raw/product.csv` | 6.13 MiB (`6,429,896` bytes) | 92,353 | `PRODUCT_ID`, `DEPARTMENT`, `COMMODITY_DESC`, `SUB_COMMODITY_DESC`, `BRAND`, `CURR_SIZE_OF_PRODUCT` | 1 row per `PRODUCT_ID` (0 duplicates) |
| `data/raw/transaction_data.csv` | 135.18 MiB (`141,742,346` bytes) | 2,595,732 | `household_key`, `BASKET_ID`, `PRODUCT_ID`, `QUANTITY`, `SALES_VALUE` (plus `DAY`, `WEEK_NO` for EDA/context) | 1 row per `(BASKET_ID, PRODUCT_ID)` (0 duplicates) |

Original files in `data/raw/` are strictly read-only and are never modified or overwritten.

### 3.2 Approved Cleaning and Transformation Rules
All rules below were approved following Stage 1 EDA (`reports/data_profile.md`) and apply identically to both `IndexedAssortmentAnalyzer` and `FullScanAnalyzer`:

| Rule | Exact Specification | Rationale | Documented Limitation / Information Loss |
|---|---|---|---|
| **R1. Identifier validation** | Cast `household_key`, `PRODUCT_ID`, `BASKET_ID` to positive Python `int`. Reject/drop transaction rows with null or non-positive IDs (logged in `DataIngestionReport`). Duplicate `PRODUCT_ID` in `product.csv` raises `ValueError`. | Enforces graph vertex integrity and prevents `int`/`str` lookup mismatches. | 0 rows dropped on Complete Journey data. |
| **R2. Realized purchase filter (`QUANTITY > 0`)** | Retain transaction rows with `QUANTITY > 0` and finite `SALES_VALUE >= 0.0`. Exclude rows with `QUANTITY <= 0` or `SALES_VALUE < 0.0`. | Excludes `14,466` zero-quantity rows (`0.56%`), which represent voids/adjustments and account for 100% (`7,839/7,839`) of blank-department placeholder lines plus 29 IEEE-754 residue rows (`< $0.01`). | Drops 324 products appearing only with `QUANTITY == 0` and 67 rows with `QUANTITY == 0, SALES_VALUE > 0`; `2,581,266` rows retained (`99.44%`). |
| **R3. Retain promotional zero-dollar purchases** | Keep all rows with `QUANTITY > 0` and `SALES_VALUE == 0.0`. | Preserves `4,451` genuine physical acquisitions (e.g., BOGO or 100% coupon-covered items in `BAG SNACKS`, `COOKIES`, `LUNCHMEAT`). | Contributes `1` basket incidence to `w(h, p)` and `$0.00` to `v(h, p)`. |
| **R4. Sentinel category normalization** | Strip leading/trailing whitespace from all product text columns. Map empty string `""` and case-insensitive sentinels `{"NO COMMODITY DESCRIPTION", "NO SUBCOMMODITY DESCRIPTION", "UNKNOWN", "NONE"}` to `None`. | Prevents uncategorized SKUs (`557` commodities, `444` sub-commodities, `15` departments) from falsely matching each other as substitutes. | Uncategorized removed products yield empty candidate substitute sets (`S = ∅`). |
| **R5. Hierarchical composite category keys** | Key categories hierarchically: `sub_commodity` mode uses `(department, commodity, sub_commodity)` (valid iff all 3 are non-`None`); `commodity` mode uses `(department, commodity)` (valid iff both are non-`None`). | Stage 2 inspection proved **805 of 2,381** valid `SUB_COMMODITY_DESC` labels collide across multiple `COMMODITY_DESC`s (e.g., `"SEASONAL"` spans 20 commodities, `"MISC"` spans 14), and **35 of 305** `COMMODITY_DESC` labels span multiple `DEPARTMENT`s (e.g., `"COUPON"` across `AUTOMOTIVE` and `MEAT-WHSE`). Composite keys yield `3,842` unambiguous sub-commodity keys and `351` unambiguous commodity keys. | Splits 36 `(commodity, sub_commodity)` pairs placed across two store departments (e.g., `BACON` in `MEAT` vs. `MEAT-PCKGD`) and treats 113 products with valid sub-commodity but missing commodity as `None`. |
| **R6. Complete catalog retention** | Retain all `92,353` rows from `product.csv` in `product_catalog`, including products with zero valid purchases (`338` after R2: 14 absent from raw transactions + 324 zero-quantity-only). | Supports zero-degree product queries cleanly without `KeyError`. | Zero-degree catalog products return empty exposure results. |
| **R7. Default department inclusion** | Retain fuel (`KIOSK-GAS`) and miscellaneous (`MISC. TRANS.`, `MISC SALES TRAN`) departments in the default dataset; expose optional department filtering in the UI. | Avoids arbitrary observation removal; distinct-basket weighting is invariant to fuel milligallon `QUANTITY` outliers (`max = 89,638`). | Analysts wishing to inspect grocery-only assortments should apply the optional UI department filter. |
| **R8. Duplicate-safe edge aggregation** | Aggregate cleaned rows by `(household_key, PRODUCT_ID)`: `basket_count = nunique(BASKET_ID)` and `sales_value = sum(SALES_VALUE)`. | Guarantees deterministic, duplicate-safe edge weights on both Complete Journey (`0` duplicate `(BASKET_ID, PRODUCT_ID)` rows) and synthetic/malformed inputs. | Multiple units purchased in the same basket count as `1` shopping-occasion incidence. |

### 3.3 Format, Referential Integrity, and Stage 3 Ingestion Reconciliation
- Every `BASKET_ID` belongs to a single `household_key` (verified: `0` multi-household baskets; enforced by `strict_basket_identity=True`).
- Every `PRODUCT_ID` in `transaction_data.csv` exists in `product.csv` (verified: `0` orphans; enforced by `strict_referential_integrity=True`, or dropped and counted when `False`).
- Observed temporal coverage spans `DAY` 1–711 (`WEEK_NO` 1–102, satisfying `WEEK_NO == ((DAY + 1) // 7) + 1`), including an initial panel ramp-up during Weeks 1–15 (documented limitation; no weeks dropped).
- **Stage 3 Verified Reconciliation (`scripts/validate_ingestion.py` → `reports/ingestion_validation.json`, pandas `3.1.1`):**
  - `2,595,732` raw rows = `2,581,266` cleaned rows + `0` invalid rows + `14,466` rule-excluded rows (`QUANTITY <= 0`).
  - `raw_valid_sales_value` (\$8,057,463.08) = `retained_sales_value` (\$8,057,443.80) + `excluded_sales_value` (\$19.28).
  - `92,353` catalog products = `92,015` active products + `338` zero-degree products; `2,500` households; `275,889` cleaned unique baskets; `4,451` retained zero-dollar promotional rows.
  - Composite category keys verified: `3,842` valid `(department, commodity, sub_commodity)` keys and `351` valid `(department, commodity)` keys (`557` catalog products map to `None` under both granularities).
  - Validated hierarchical candidate-alternative coverage (`1,395,171` unique edges): **74.77%** of valid-key edges (**74.65%** of all edges) have ≥1 historical alternative under `sub_commodity`, and **93.38%** of valid-key edges (**93.24%** of all edges) under `commodity`.

### 3.4 Ingestion Output Contracts (`src/assortment_risk/ingestion.py`)
- **`DataIngestionReport`** (frozen slotted dataclass): records raw/cleaned row counts, disjoint invalid vs. rule-excluded counts, sales reconciliation (`raw_valid_sales_value == retained + excluded` within `1e-3`), household/basket/catalog/active/zero-degree counts, category missingness, composite-key cardinalities, duplicate diagnostics, and referential-integrity diagnostics — enforcing exact row-count, product-count, and sales-value reconciliation invariants at construction.
- **`CleanedDataset`** (frozen slotted dataclass): bundles the cleaned transaction-level `pd.DataFrame` (positive `int64` IDs, `QUANTITY > 0`, finite `SALES_VALUE >= 0.0`, preserving records for both Stage 4 graph construction and Stage 5 independent full-scan analysis), the complete `dict[int, ProductRecord]` catalog, and the reconciled `DataIngestionReport`.

---

## 4. Formal Mathematical Contract

### 4.1 Graph Vertices, Edges, and Weights
- **Household vertices:** $H \subset \mathbb{Z}_{>0}$, set of unique households with $\ge 1$ cleaned transaction (observed $|H| = 2,500$).
- **Catalog product vertices:** $P_{\text{cat}} \subset \mathbb{Z}_{>0}$, set of all products in `product.csv` ($|P_{\text{cat}}| = 92,353$). Active (purchased) products: $P_{\text{act}} \subseteq P_{\text{cat}}$ ($|P_{\text{act}}| = 92,015$).
- **Edges:** $E = \{(h, p) \in H \times P_{\text{act}} : h \text{ has } \ge 1 \text{ cleaned purchase of } p\}$ ($|E| = 1,395,171$).
- **Edge weight (product-basket purchase incidences):**
  $$w(h, p) = \bigl|\{b : (h, b, p) \text{ appears in cleaned transactions}\}\bigr| \in \mathbb{Z}_{>0}$$
- **Edge historical sales value:**
  $$v(h, p) = \sum_{(h, b, p) \in T_{\text{clean}}} \texttt{SALES\_VALUE}(h, b, p) \in \mathbb{R}_{\ge 0}$$
- **Neighborhoods:**
  - Product neighborhood: $N_P(p) = \{h \in H : (h, p) \in E\}$ (empty set if $p \in P_{\text{cat}} \setminus P_{\text{act}}$).
  - Household neighborhood: $N_H(h) = \{p \in P_{\text{act}} : (h, p) \in E\}$.
- **Hierarchical category key function:** For $\ell \in \{\texttt{sub\_commodity}, \texttt{commodity}\}$,
  $$c_\ell(p) = \begin{cases} (\text{dept}(p),\, \text{comm}(p),\, \text{subcomm}(p)) & \text{if } \ell = \texttt{sub\_commodity} \text{ and all 3 are non-\texttt{None}} \\ (\text{dept}(p),\, \text{comm}(p)) & \text{if } \ell = \texttt{commodity} \text{ and both are non-\texttt{None}} \\ \texttt{None} & \text{otherwise} \end{cases}$$

### 4.2 Product Removal Set, Exposed Households, and Candidate Substitutes
- **Product removal set:** Any input iterable of product IDs is validated against $P_{\text{cat}}$ (unknown IDs raise `KeyError`) and deduplicated into $R \subseteq P_{\text{cat}}$. Duplicate IDs in input do not double-count exposure.
- **Exposed household set:**
  $$E(R) = \bigcup_{p \in R} N_P(p)$$
  Unexposed households $h \in H \setminus E(R)$ have $R_h = \emptyset$, zero exposure, and are excluded from `household_exposures`.
- **Household-specific removed products:** For $h \in E(R)$,
  $$R_h = R \cap N_H(h) \neq \emptyset$$
- **Per-product historical candidate substitute set:** For $h \in E(R)$ and $p \in R_h$,
  $$S_\ell(h, p; R) = \begin{cases} \emptyset & \text{if } c_\ell(p) = \texttt{None} \\ \bigl\{q \in N_H(h) \setminus R \;:\; c_\ell(q) = c_\ell(p)\bigr\} & \text{otherwise} \end{cases}$$
  Every product in $R$ is excluded from $S_\ell(h, p; R)$, preventing a simultaneously removed item from acting as a substitute. Missing categories ($c_\ell(p) = \texttt{None}$) always yield $\emptyset$.
- **Household-level union of candidate substitutes:** $S_\ell(h; R) = \bigcup_{p \in R_h} S_\ell(h, p; R)$.
- **Substitute purchase-incidence total for $(h, p)$:**
  $$W_{\text{sub}}(h, p; R) = \sum_{q \in S_\ell(h, p; R)} w(h, q) \in \mathbb{Z}_{\ge 0}$$
- **Historical alternative weight ratio for $(h, p)$:**
  $$b_\ell(h, p; R) = \frac{W_{\text{sub}}(h, p; R)}{w(h, p) + W_{\text{sub}}(h, p; R)} \in [0, 1)$$
  Because $w(h, p) \ge 1$ for every $p \in R_h$, the denominator $w(h, p) + W_{\text{sub}}(h, p; R) \ge 1$ is strictly positive (no zero-denominator case). Moreover, $b_\ell(h, p; R) = 0 \iff S_\ell(h, p; R) = \emptyset$.

### 4.3 Household-Level Exposure Measures (Incidences vs. Unique Baskets)
To prevent misleading aggregation across multi-item baskets, edge-summed quantities are defined explicitly as **product-basket purchase incidences** (item-trip occurrences), distinct from unique household shopping trips (`nunique(BASKET_ID)`):

- **Removed product-basket purchase incidences:** $W_{\text{rem}}(h; R) = \sum_{p \in R_h} w(h, p) \ge 1$.
- **Total household product-basket purchase incidences:** $W_{\text{tot}}(h) = \sum_{q \in N_H(h)} w(h, q) \ge W_{\text{rem}}(h; R)$.
- **Removed incidence share:** $\text{Share}_{\text{inc}}(h; R) = \frac{W_{\text{rem}}(h; R)}{W_{\text{tot}}(h)} \in (0, 1]$ (strictly positive denominator since $W_{\text{tot}}(h) \ge 1$).
- **Removed historical sales value:** $V_{\text{rem}}(h; R) = \sum_{p \in R_h} v(h, p) \ge 0$.
- **Total household historical sales value:** $V_{\text{tot}}(h) = \sum_{q \in N_H(h)} v(h, q) \ge V_{\text{rem}}(h; R)$.
- **Removed sales share (zero-denominator safe):**
  $$\text{Share}_{\text{sales}}(h; R) = \begin{cases} V_{\text{rem}}(h; R) / V_{\text{tot}}(h) & \text{if } V_{\text{tot}}(h) > 0 \\ 0.0 & \text{if } V_{\text{tot}}(h) = 0 \end{cases}$$
- **Unbuffered indicator:** $\text{Unbuffered}(h; R) = \mathbb{I}\bigl[\exists\, p \in R_h : S_\ell(h, p; R) = \emptyset\bigr]$.

### 4.4 Substitution Scenario Contract and Verified Properties
For each exposed pair $(h, p)$ with $p \in R_h$, a scenario $\sigma \in \Sigma$ assigns a dimensionless **assumed product-level unmitigated risk** $r_\sigma(h, p; R) \in [0, 1]$:

1. **Conservative Scenario (`mode="conservative"`, `gamma=None`):**
   $$r_{\text{cons}}(h, p; R) = 1.0$$
2. **Binary Optimistic Scenario (`mode="binary_optimistic"`, `gamma=None`):**
   $$r_{\text{opt}}(h, p; R) = \begin{cases} 1.0 & \text{if } S_\ell(h, p; R) = \emptyset \\ 0.0 & \text{if } S_\ell(h, p; R) \neq \emptyset \end{cases}$$
3. **Parametric Partial-Substitution Scenario (`mode="partial_substitution"`, $\gamma \in [0, 1]$):**
   $$r_\gamma(h, p; R) = 1.0 - \gamma \cdot b_\ell(h, p; R)$$
   Default comparison values: $\gamma \in \{0.25, 0.50, 0.75\}$ (plus user-selectable $\gamma \in [0, 1]$).

#### Consistent Separation of Incidence-Weighted and Sales-Weighted Household Scores
To prevent inconsistent cross-dimension weighting when a household buys multiple removed items with different unit prices and frequencies, household risk scores are defined separately for incidence weighting and sales weighting:

- **Household incidence-weighted risk score:**
  $$\rho^{\text{freq}}_\sigma(h; R) = \frac{\sum_{p \in R_h} w(h, p) \cdot r_\sigma(h, p; R)}{W_{\text{rem}}(h; R)} \in [0, 1]$$
- **Household sales-weighted risk score (zero-denominator safe):**
  $$\rho^{\text{sales}}_\sigma(h; R) = \begin{cases} \dfrac{\sum_{p \in R_h} v(h, p) \cdot r_\sigma(h, p; R)}{V_{\text{rem}}(h; R)} & \text{if } V_{\text{rem}}(h; R) > 0 \\[8pt] 0.0 & \text{if } V_{\text{rem}}(h; R) = 0 \end{cases}$$

#### Mathematical Verification of Bounds and Monotonicity
For any $(h, p)$ with $w(h, p) \ge 1$ and $W_{\text{sub}} \ge 0$:
- Case 1 ($S_\ell(h, p; R) = \emptyset$): $b_\ell = 0 \implies r_{\text{opt}} = r_\gamma = r_{\text{cons}} = 1.0$ for all $\gamma \in [0, 1]$.
- Case 2 ($S_\ell(h, p; R) \neq \emptyset$): $W_{\text{sub}} \ge 1 \implies 0 < b_\ell < 1$. Thus $0 = r_{\text{opt}} < 1 - \gamma b_\ell \le 1 = r_{\text{cons}}$, and for $0 \le \gamma_1 \le \gamma_2 \le 1$, $r_{\gamma_2} \le r_{\gamma_1}$ with $r_{\gamma=0} = 1 = r_{\text{cons}}$.
- Because $w(h, p) > 0$ and $v(h, p) \ge 0$ are non-negative, convex combinations over $R_h$ and sums over $E(R)$ preserve these exact inequalities:
  $$0 \le \rho^{\text{freq}}_{\text{opt}}(h; R) \le \rho^{\text{freq}}_{\gamma_2}(h; R) \le \rho^{\text{freq}}_{\gamma_1}(h; R) \le \rho^{\text{freq}}_{\gamma=0}(h; R) = \rho^{\text{freq}}_{\text{cons}}(h; R) = 1$$
  (and analogously for $\rho^{\text{sales}}_\sigma(h; R)$, which equals $0$ for all scenarios when $V_{\text{rem}}(h; R) = 0$).

### 4.5 Aggregate Assortment Risk Measures (No Double Counting)
For removal set $R$, granularity $\ell$, and scenario $\sigma$:
- **Exposed household count & rate:** $|E(R)|$, and $|E(R)| / |H|$ (defined as `0.0` if $|H| = 0$).
- **Unbuffered exposed household count:** $|\{h \in E(R) : \text{Unbuffered}(h; R) = 1\}|$.
- **Scenario-weighted households at risk:** $A_{\text{hh}}(\sigma; R) = \sum_{h \in E(R)} \rho^{\text{freq}}_\sigma(h; R) \in [0, |E(R)|]$. (Each exposed household contributes at most `1.0`, eliminating double counting under multi-product removal.)
- **Scenario-weighted purchase incidences at risk:**
  $$A_{\text{inc}}(\sigma; R) = \sum_{h \in E(R)} \sum_{p \in R_h} w(h, p) \cdot r_\sigma(h, p; R) = \sum_{h \in E(R)} W_{\text{rem}}(h; R) \cdot \rho^{\text{freq}}_\sigma(h; R)$$
- **Scenario-weighted sales value at risk:**
  $$A_{\text{sales}}(\sigma; R) = \sum_{h \in E(R)} \sum_{p \in R_h} v(h, p) \cdot r_\sigma(h, p; R) = \sum_{h \in E(R)} V_{\text{rem}}(h; R) \cdot \rho^{\text{sales}}_\sigma(h; R)$$
- **Scenario uncertainty spread:** $\Delta_m(\Sigma; R) = \max_{\sigma \in \Sigma} A_m(\sigma; R) - \min_{\sigma \in \Sigma} A_m(\sigma; R)$ for $m \in \{\text{hh}, \text{inc}, \text{sales}\}$ (`0.0` when $E(R) = \emptyset$).

### 4.6 Numerical Comparison and Summation Contract (`src/assortment_risk/scenarios.py`)
- **Exact Equality Required:** Household IDs, product IDs, deduplicated removal sets $R$, exposed household sets $E(R)$, candidate substitute sets $S_\ell(h, p; R)$, distinct-basket frequencies $w(h, p)$, and purchase incidence totals must match **exactly** across `FullScanAnalyzer`, `IndexedAssortmentAnalyzer`, and independent test fixtures.
- **Stable Floating-Point Summation:** Shared scenario scoring (`compute_household_scenario_risks`), aggregate risk rollups (`build_removal_analysis_result`), and baseline monetary sums use `math.fsum` (compensated summation) to minimize summation-order drift.
- **Consistent Tolerances:**
  - Differential agreement and unit tests: `math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)` (`FLOAT_REL_TOL = 1e-9`, `FLOAT_ABS_TOL = 1e-9`).
  - Domain-model internal reconciliation (`RemovalAnalysisResult.__post_init__`): `_FLOAT_TOL = 1e-6`, `_BOUND_TOL = 1e-9`.
  - Large dataset-wide sales rollups (`DataIngestionReport`, `AssortmentGraph.verify_invariants`): `1e-3` absolute (`< 1.3e-10` relative on `~$8.06M` sales; Stage 4 observed `$0.00006` drift between pandas vectorized sum and hash-ordered edge accumulation).
  - Unit-interval rounding guard: `_UNIT_CLAMP_TOL = 1e-12` in `scenarios.py` clamps IEEE-754 division residue at `0.0`/`1.0` without masking real out-of-range contract violations.

---

## 5. DS&A Decision, Algorithms, and Complexity Analysis

### 5.1 Core DS&A Choice vs. Independent Alternative
- **Chosen Structure (`AssortmentGraph` + `IndexedAssortmentAnalyzer`):** Weighted bipartite graph stored as hash-based bidirectional adjacency maps (`product_to_households`, `household_to_products`), hierarchical category inverted indexes (`category_to_products[granularity][cat_key] -> frozenset[int]`), `product_catalog`, and precomputed `household_totals`.
- **Independent Baseline (`FullScanAnalyzer`):** Stores only the cleaned transaction records (flat columnar/record sequence of `(household_key, basket_id, product_id, sales_value)`) and `product_catalog` dictionary, with **zero** adjacency or category-to-product indexes. Every query scans the cleaned transactions directly to compute identical results.

### 5.2 Graph Invariants and Query Interface (`src/assortment_risk/graph.py`)
`AssortmentGraph` encapsulates the weighted bipartite graph using native Python dictionaries, sets, frozensets, and read-only `MappingProxyType` views (no external graph library, no dense matrix, no retained transaction-level copy). For every edge `(h, p)`, both adjacency maps reference the **same immutable `EdgeStats`** instance.

**Enforced Invariants (audited via `AssortmentGraph.verify_invariants()`):**
1. **Vertex & Catalog Completeness:** Every edge connects a valid household `h in H` and catalog product `p in P_cat`. All `92,353` catalog products (including `338` zero-degree products) remain queryable.
2. **Bidirectional Symmetry:** `(h, p)` is in `_household_to_products` if and only if `(p, h)` is in `_product_to_households`, referencing identical `EdgeStats(basket_count >= 1, sales_value >= 0.0)`.
3. **Aggregate Reconciliation:** Precomputed household totals (`_household_incidence_totals`, `_household_sales_totals`), `ProductAggregateStats` (for every catalog product, all zeros if degree 0), and graph-level totals reconcile with the underlying edge set `E`.
4. **Hierarchical Category Consistency:** `_category_to_products[granularity]` agrees exactly with `ProductRecord.category_key(granularity)` for both `"sub_commodity"` and `"commodity"`; `None` keys are never inserted and never create false matches.
5. **Read-Only Query Views:** Public lookup methods (`get_household_products`, `get_product_households`, `product_catalog`, `household_ids`, `catalog_product_ids`, `active_product_ids`, `get_category_products`) return `MappingProxyType`, `KeysView`, or `frozenset` in expected $O(1)$ time without copying large structures and block external mutation (`TypeError`). Unknown household/product IDs raise `KeyError`; valid zero-degree catalog products return empty mappings / `0` degree / zero `ProductAggregateStats`; invalid `granularity` raises `ValueError`; `category_key=None` or absent category keys return empty `frozenset()`.

**Stage 4 Real-Dataset Verification & Preliminary Build Diagnostics (`scripts/validate_graph.py` → `reports/graph_validation.json`):**
- Verified all `11/11` reference metrics (`|H| = 2,500`, `|P_cat| = 92,353`, `|P_act| = 92,015`, zero-degree `= 338`, `|E| = 1,395,171`, `total_purchase_incidences = 2,581,266`, `total_sales_value = $8,057,443.80`, `density_active = 0.006065`, `sub_commodity` keys `= 3,842`, `commodity` keys `= 351`) and `verify_invariants() == True`.
- *Preliminary single-run diagnostics (Windows 11, Python `3.13.15`, pandas `3.1.1`; NOT the formal Stage 7 comparative benchmark):* ingestion `3.182s`; untraced `AssortmentGraph.from_cleaned_dataset()` build `10.942s` (no sorting; expected $O(|T| + |P|)$); persistent Python heap (`tracemalloc`) `331.80 MB`; temporary build peak Python heap `868.87 MB` (includes temporary column lists and single-int/set basket aggregation released upon return). Distinguishes $O(1)$ read-only view lookup from $O(d_H(h))$ / $O(d_P(p))$ neighbor enumeration.

### 5.3 Algorithm Specifications and Pseudocode

#### Indexed Algorithm (`IndexedAssortmentAnalyzer.analyze_removal`)
```text
INPUT:  graph: AssortmentGraph, removal_ids: Iterable[int],
        granularity: str, scenarios: Sequence[SubstitutionScenario]
OUTPUT: RemovalAnalysisResult

1. Validate granularity and scenarios (non-empty, unique names).
   Deduplicate R = frozenset(removal_ids); verify every p in R exists in graph.product_catalog (else KeyError).
   If R is empty: return empty RemovalAnalysisResult(R, granularity, |H|, scenarios, ...).
2. Exposed households via product-to-household set union:
     exposed_hh = set()
     for p in R:
         exposed_hh.update(graph.product_to_households.get(p, ()))
   If exposed_hh is empty: return empty RemovalAnalysisResult(...).
3. Precompute affected category key cat_of[p] = graph.product_catalog[p].category_key(granularity) for p in R.
4. For each h in exposed_hh:
     h_edges = graph.household_to_products[h]
     R_h = [p for p in R if p in h_edges]
     removed_weights = {p: h_edges[p].basket_count for p in R_h}
     removed_sales   = {p: h_edges[p].sales_value  for p in R_h}
     W_tot, V_tot    = graph.household_totals[h]

     # Group R_h by valid category key so each distinct category is intersected ONCE per household
     subs_by_cat = {}
     for c in {cat_of[p] for p in R_h if cat_of[p] is not None}:
         cat_prods = graph.category_to_products[granularity].get(c, EMPTY_SET)
         subs_c = {}
         if len(cat_prods) <= len(h_edges):
             for q in cat_prods:
                 if q not in R and q in h_edges:
                     subs_c[q] = h_edges[q].basket_count
         else:
             for q, edge in h_edges.items():
                 if q not in R and q in cat_prods:
                     subs_c[q] = edge.basket_count
         subs_by_cat[c] = subs_c

     cand_by_prod = {p: (dict(subs_by_cat[cat_of[p]]) if cat_of[p] is not None else {}) for p in R_h}
     sub_weight_by_prod = {p: sum(cand_by_prod[p].values()) for p in R_h}

     Compute scenario_freq_risks[s.name] and scenario_sales_risks[s.name] for each s in scenarios
     using s.product_risk(removed_weights[p], sub_weight_by_prod[p]), and accumulate exact
     aggregate_households_at_risk, aggregate_incidences_at_risk, and aggregate_sales_at_risk.
5. Return validated RemovalAnalysisResult.
```

#### Independent Full-Scan Baseline (`FullScanAnalyzer.analyze_removal`)
```text
INPUT:  cleaned_records: Sequence[TransactionRow], product_catalog: Mapping[int, ProductRecord],
        removal_ids: Iterable[int], granularity: str, scenarios: Sequence[SubstitutionScenario]
OUTPUT: RemovalAnalysisResult

1. Validate granularity and scenarios. Deduplicate R = frozenset(removal_ids);
   verify every p in R exists in product_catalog (else KeyError).
   If R is empty: return empty RemovalAnalysisResult(...).
   Precompute cat_of[p] = product_catalog[p].category_key(granularity) for p in R,
   and affected_cats = {c for c in cat_of.values() if c is not None}.
2. Pass 1 (full scan of all |T| cleaned records):
     seen_households = set()
     removed_baskets = defaultdict(lambda: defaultdict(set))   # h -> p -> set(basket_id)
     removed_sales   = defaultdict(lambda: defaultdict(float)) # h -> p -> float
     for (h, b, p, s) in cleaned_records:
         seen_households.add(h)
         if p in R:
             removed_baskets[h][p].add(b)
             removed_sales[h][p] += s
   exposed_hh = set(removed_baskets.keys())
   If exposed_hh is empty: return empty RemovalAnalysisResult(..., total_households=len(seen_households)).
3. Pass 2 (full scan of all |T| cleaned records for duplicate-safe totals & substitutes):
     hh_prod_baskets = defaultdict(lambda: defaultdict(set))   # h -> p -> set(basket_id)
     hh_total_sales  = defaultdict(float)
     sub_baskets     = defaultdict(lambda: defaultdict(lambda: defaultdict(set))) # h -> cat -> q -> set(b)
     for (h, b, p, s) in cleaned_records:
         if h in exposed_hh:
             hh_prod_baskets[h][p].add(b)
             hh_total_sales[h] += s
             if p not in R:
                 c = product_catalog[p].category_key(granularity)
                 if c is not None and c in affected_cats:
                     sub_baskets[h][c][p].add(b)
4. For each h in exposed_hh:
     Derive removed_weights[p] = len(removed_baskets[h][p]),
     W_tot = sum(len(bs) for bs in hh_prod_baskets[h].values()),
     V_tot = hh_total_sales[h],
     cand_by_prod[p] = {q: len(bs) for q, bs in sub_baskets[h][cat_of[p]].items()} if cat_of[p] else {},
     and compute identical scenario scores and aggregate metrics via s.product_risk(...).
5. Return validated RemovalAnalysisResult.
```

### 5.4 Expected Complexity and Memory Analysis

Let $|T|$ = cleaned transaction rows (`2,581,266`), $|H|$ = households (`2,500`), $|P|$ = catalog products (`92,353`), $|E|$ = unique `(h, p)` edges (`1,395,171`), $|R|$ = deduplicated removed products, $|E(R)|$ = exposed households, $d_P(p) = |N_P(p)|$, $d_H(h) = |N_H(h)|$, $\mathcal{C}_\ell(R_h)$ = distinct non-`None` categories of $R_h$, $C_\ell(c)$ = catalog products in composite category $c$, $T_{E(R)} \le |T|$ = transaction rows belonging to exposed households, $E_{E(R)} \le |E|$ = edges incident to exposed households, and $|\Sigma|$ = number of scenarios. All hash-table operations are **expected $O(1)$** (standard Python `dict`/`set` assumption; worst-case hash degradation is pathological and non-representative).

| Dimension | Indexed Bipartite Graph (`IndexedAssortmentAnalyzer`) | Independent Full-Scan Baseline (`FullScanAnalyzer`) |
|---|---|---|
| **One-Time Index Construction / Initialization Time** | Expected $O(|T| + |P|)$ (single pass over transactions to group `(h, p)` unique baskets + single pass over catalog to build category index; `11.033s` median across 3 Stage 7 reps). | Expected $O(|P|)$ to copy `product_catalog` dict (`0.00832s` median across 5 Stage 7 reps) + $O(1)$ reference to `dataset.transactions`; **zero** persistent adjacency or category-to-product indexes built. |
| **Temporary Construction / Init Space** | $O(|T|)$ while tracking distinct `basket_id`s per `(h, p)` during aggregation (freed after build). | $O(|P|)$ at initialization to copy `product_catalog` dictionary (zero transaction-side index allocation). |
| **Persistent Space** | $O(|H| + |P| + |E|)$ (two adjacency dicts of $|E|$ entries + catalog + category index of $\le 2|P|$ entries + `household_totals` + `product_stats`). | $O(|T| + |P|)$ (retains flat cleaned transaction table + catalog dict only; no persistent household-product indexes across queries). |
| **Single-Product Removal ($|R|=1$, product $p$)** | Expected $O\!\bigl(d_P(p) \log d_P(p) + \sum_{h \in N_P(p)} (\min(d_H(h), |C_\ell(c)|) + |S_\ell(h, p; R)| + |\Sigma|)\bigr)$ (zero persistent cross-query cache; includes deterministic household sorting and output dict materialization). | Expected $O(|T| + |N_P(p)| \cdot |\Sigma| + \sum_{h \in N_P(p)} |S_\ell(h, p; R)| + |N_P(p)| \log |N_P(p)|)$ (Pass 1 scans all $|T|$ rows; Pass 2 scans all $|T|$ rows when $E(R) \neq \emptyset$, skipped when $E(R) = \emptyset$). |
| **Multi-Product Removal ($|R| > 1$)** | Expected $O\!\bigl(|R| + \sum_{p \in R} d_P(p) + |E(R)| \log |E(R)| + \sum_{h \in E(R)} (\min(|R|, d_H(h)) + \sum_{c \in \mathcal{C}_\ell(R_h)} \min(d_H(h), |C_\ell(c)|) + \sum_{p \in R_h} |S_\ell(h, p; R)| + |R_h|\cdot|\Sigma|)\bigr)$. | Expected $O\!\bigl(|T| + |R| + |E(R)| \log |E(R)| + \sum_{h \in E(R)} (|R_h|\cdot|\Sigma| + \sum_{p \in R_h} |S_\ell(h, p; R)|)\bigr)$. |
| **Candidate Substitute Retrieval Sub-Step** | Expected $O\!\bigl(\sum_{h \in E(R)} \sum_{c \in \mathcal{C}_\ell(R_h)} \min(d_H(h), |C_\ell(c)|)\bigr)$ (reused query-locally across removed items sharing the same category for $h$) + $O(\sum_{h \in E(R)} \sum_{p \in R_h} |S_\ell(h, p; R)|)$ output materialization. | Embedded in Pass 2 ($O(|T|)$ scan checking `catalog[p].category_key(granularity)` for non-removed rows of exposed households) plus $O(\sum_{h \in E(R)} \sum_{p \in R_h} |S_\ell(h, p; R)|)$ output assembly. |
| **Scenario Risk Aggregation Sub-Step** | $O\!\bigl(\sum_{h \in E(R)} |R_h| \cdot |\Sigma|\bigr)$. | $O\!\bigl(\sum_{h \in E(R)} |R_h| \cdot |\Sigma|\bigr)$ (identical via `scenarios.py`). |
| **Temporary Query Space** | $O\!\bigl(|R| + |E(R)| + \sum_{h \in E(R)} (|R_h| + \sum_{p \in R_h} |S_\ell(h, p; R)| + |\Sigma|)\bigr)$ (output-proportional; no persistent cross-query cache). | $O(|T|)$ for query-local column extraction + $O(|H| + T_{E(R)})$ query-local distinct-basket & sales tracking during Pass 1/Pass 2 (discarded on return) + output materialization size. |
| **Full-Catalog Screening (`ProductScreener`)** | Base screening: $O(|P| \log |P|)$ over precomputed `ProductAggregateStats`. With exact single-product unbuffered household counts: $O(|E| + |P| \log |P|)$ via single household-category membership pass (avoids $|P|$ separate removal queries; `6.559s` observed across `92,353` SKUs). | Not applicable (running $|P| = 92,353$ separate full-scan queries would cost $O(|P| \cdot |T|)$). |

**Stage 6–10.2 Differential Falsification & Empirical Benchmark Validation (`scripts/validate_indexed.py`, `scripts/run_benchmarks.py`, `scripts/run_benchmark_replication.py`):**
- Verified **0 discrepancies** (`all_queries_equivalent: true`, `all_benchmark_conditions_equivalent: true`, `all_conditions_three_way_equivalent: true`) via `compare_analysis_results(..., rel_tol=1e-9, abs_tol=1e-9)` across: (a) all **8 Stage 6 real-dataset validation queries**, (b) **72 synthetic differential comparisons** (`60` randomized + `12` deterministic edge cases; `36` removal sets × `2` granularities, `SEED = 20260507`, `tests/test_equivalence_and_evals.py`), (c) all **22 timed Stage 7 comparative benchmark conditions**, and (d) all **10 three-way Stage 10.2 replication conditions** comparing `IndexedAssortmentAnalyzer`, `FullScanAnalyzer`, and an independent `VectorizedPandasFullScanAnalyzer`. Separately, the independent Stage 10.1 audit (`reports/independent_audit.md`) verified **0 mismatches** across **32 real-data queries** against a standalone pandas re-implementation and **0 mismatches** across **92,015 active SKUs** for `ProductScreener`.
- *Explicit Scenario Modeling Scope Notice:* Scenario scores do not model substitution capacity constraints, competition among multiple removed items for the same candidate substitute, structural choice probabilities, equilibrium responses, or causal delisting effects. Absence of observed disagreement on tested inputs validates the Falsification Line on those inputs without claiming universal formal proof over all possible inputs.

**Theoretical Operations vs. Empirical Speedup Notice:** While Stage 1 EDA shows $|T| / \bar{d}_P \approx 170,241\times$ on Complete Journey data, that ratio is a **structural sparsity descriptive statistic**, NOT an empirical speedup. Measured speedups depend on both query reach and baseline implementation: in the Stage 10.2 three-method replication (`reports/benchmark_replication.md`), `IndexedAssortmentAnalyzer` achieves **`9.0×`–`646.0×`** query speedup against a C-vectorized pandas full scan (`0.04–129.2 ms` vs. `23.9–1,167.6 ms`) and **`57.4×`–`21,738×`** against pure-Python `FullScanAnalyzer` (`0.80–7.42s`), with mixed-workload break-even projections of **`n* = 7` queries** (observed sample range `6–7`) against `FullScanAnalyzer` and **`n* = 62` queries** (observed sample range `50–76`) against the vectorized pandas full scan.

---

## 6. Object-Oriented Domain Model Contracts

All domain models reside in `src/assortment_risk/models.py` as validated, immutable (`@dataclass(frozen=True, slots=True)`) classes with invariants stated explicitly in docstrings (SI 507 Section 2.2):

| Class | Purpose & Relationships | Attributes & Types | Key Methods | Invariants & Error Behavior |
|---|---|---|---|---|
| `ProductRecord` | Normalized catalog SKU entity stored in `AssortmentGraph.product_catalog`. | `product_id: int`, `department: str \| None`, `commodity: str \| None`, `sub_commodity: str \| None`, `brand: str \| None`, `size: str \| None` | `category_key(granularity) -> tuple[str, ...] \| None` | `product_id > 0` (`int`, not `bool`); every non-`None` text field is non-empty, stripped, and not a raw sentinel string. Violations raise `ValueError`/`TypeError`. |
| `EdgeStats` | Weighted bipartite edge payload stored symmetrically in both adjacency maps. | `basket_count: int`, `sales_value: float` | `average_sales_per_basket() -> float` | `basket_count >= 1` (`int`, not `bool`); `sales_value` finite and `>= 0.0`. Violations raise `ValueError`/`TypeError`. |
| `SubstitutionScenario` | Explicit, immutable substitution assumption parameterized by mode and $\gamma$. | `name: str`, `mode: str`, `gamma: float \| None`, `description: str` | `product_risk(removed_weight, substitute_weight) -> float`; factory classmethods `conservative()`, `binary_optimistic()`, `partial_substitution(gamma)` | `name` non-empty stripped; `mode in {"conservative", "binary_optimistic", "partial_substitution"}`; `gamma` required in `[0.0, 1.0]` (finite) iff `mode == "partial_substitution"`, else must be `None`. Violations raise `ValueError`/`TypeError`. |
| `HouseholdExposure` | Exposed household $h \in E(R)$ record inside `RemovalAnalysisResult.household_exposures`. | `household_key: int`, `removed_product_weights: dict[int, int]`, `removed_product_sales: dict[int, float]`, `total_purchase_incidences: int`, `total_sales_value: float`, `candidate_substitutes_by_product: dict[int, dict[int, int]]`, `scenario_freq_risks: dict[str, float]`, `scenario_sales_risks: dict[str, float]` | Properties: `removed_purchase_incidences`, `removed_sales_value`, `removed_incidence_share`, `removed_sales_share`, `all_candidate_substitutes`, `has_unbuffered_removed_product`, `is_fully_buffered` | `household_key > 0`; non-empty `removed_product_weights` with matching keys in `removed_product_sales` and `candidate_substitutes_by_product`; all weights `>= 1`; all sales finite `>= 0.0`; `total_purchase_incidences >= removed_purchase_incidences`; `total_sales_value >= removed_sales_value - 1e-9`; no substitute `q` may appear in `removed_product_weights`; risk scores in `[0.0, 1.0]` with identical scenario keys; if `removed_sales_value == 0.0`, every sales risk score must be `0.0`. |
| `RemovalAnalysisResult` | Complete validated output returned identically by `IndexedAssortmentAnalyzer` and `FullScanAnalyzer`. | `removed_product_ids: frozenset[int]`, `granularity: str`, `total_households_in_graph: int`, `scenarios: tuple[SubstitutionScenario, ...]`, `household_exposures: dict[int, HouseholdExposure]`, `aggregate_households_at_risk: dict[str, float]`, `aggregate_incidences_at_risk: dict[str, float]`, `aggregate_sales_at_risk: dict[str, float]` | Properties: `exposed_household_count`, `exposed_household_rate`, `unbuffered_household_count`, `total_removed_incidences`, `total_removed_sales`; method `scenario_uncertainty_spread(metric)` | All `removed_product_ids > 0`; `granularity` valid; `total_households_in_graph >= len(household_exposures)`; non-empty `scenarios` with unique names; if `R` is empty, `household_exposures` must be empty; every `exp.removed_product_weights` key $\subseteq R$; every `exp.all_candidate_substitutes` disjoint from $R$; aggregate scenario dicts match scenario names and stay consistent with household sums (`abs(agg_hh - sum_hh_freq_risk) <= 1e-6`, `0 <= agg_inc <= total_removed_incidences`, `0 <= agg_sales <= total_removed_sales`). |

---

## 7. Functional Requirements and Implemented User Interaction Modes (Stage 8)

Four distinct Streamlit interaction modes are implemented in `app.py` (backed by pure-Python helpers in `src/assortment_risk/ui_helpers.py`, exceeding the minimum of 3 required by `final_project_spec.pdf` Section 2.8). `app.py` keys both `@st.cache_resource` (`load_app_resources`) and `@st.cache_data` (`run_cached_screening`) on a `(path, byte_size, mtime_ns)` `dataset_signature` for both CSV files so cached read-only `AssortmentGraph` resources and `ProductScreener` outputs invalidate automatically if the dataset path or CSV files change, and uses `IndexedAssortmentAnalyzer` for all interactive queries (never importing `FullScanAnalyzer`):

| Mode | User Objective | Required Inputs | Expected Outputs | DS&A Used | Validation Criteria |
|---|---|---|---|---|---|
| **Mode A (Mode 1): Product Explorer** | Locate individual SKUs and inspect their purchasing footprint and category context. | Product ID search, keyword filter, cascading `DEPARTMENT` / `COMMODITY` / `SUB_COMMODITY` (including `Uncategorized (None)`) and activity-status filters; one-click handoff to Modes C & D. | Capped matching product table (`<= 250` rows), detailed profile (`ProductRecord`, purchasing households $d_P(p)$, total incidences, total sales, repeat-household count, composite category peer counts, top 25 purchasing households). | `product_catalog`, `product_to_households`, `category_to_products`, `ProductAggregateStats`. | Handles zero-degree catalog SKUs (`30937`), missing/sentinel categories (`833349`) shown as `"Uncategorized (None)"`; handoff loads directly into Mode C & D Custom input without preset override (`AUD-13`). |
| **Mode B (Mode 2): Assortment Risk Screening** | Screen low-selling and broader catalog SKUs to examine heterogeneous household reach, repeat purchasing, and unbuffered exposure. | Optional named department/commodity scope (unsupported `Uncategorized` scope option disabled to prevent silent scope broadening; uncategorized SKUs remain included under `All`), active low-sales quantile cutoff, granularity $\ell$, explicit activity-status selector (`active_positive_sales`, `active_zero_sales`, `zero_degree_catalog`), sort criterion. | Ranked screening table + Sales Rank vs. Exposure Rank scatter plot colored by unbuffered buyer share. | `ProductScreener` (`O(|E| + |P| log |P|)` single-pass unbuffered counts cached via `@st.cache_data`). | Separates `91,905` positive-sales, `110` zero-dollar promo (`1053460`), and `338` zero-degree SKUs; surfaces illustrative contrasts such as `819089` (`100%` unbuffered) vs. `873026` (`0%` unbuffered); verified no silent scope expansion (`AUD-14`). |
| **Mode C (Mode 3): Product Removal Analysis** | Simulate removing one or multiple SKUs simultaneously and examine exposed households and historical candidate substitutes. | Reproducible Stage 6 preset selector, validated `PRODUCT_ID` text input, optional category-scoped SKU picker, granularity $\ell$, max household rows slider. | Observed exposure KPIs strictly separated from scenario risk KPIs, removed-SKU table, scenario summary table, capped exposed-household drill-down, and single-household candidate substitute inspector $S_\ell(h, p; R)$. | `IndexedAssortmentAnalyzer` (set union for $E(R)$, set difference excluding $R$ from substitutes). | All 8 Stage 6 real-dataset cases match `IndexedAssortmentAnalyzer` with `0` discrepancies (`5.47–239.33 ms`); handles empty inputs, unknown IDs, zero-degree SKUs, and missing categories cleanly. |
| **Mode D (Mode 4): Scenario Sensitivity Analysis** | Quantify how retention-risk indicators shift across substitution assumptions ($\gamma \in [0, 1]$) and category granularities (`sub_commodity` vs. `commodity`). | Removal set $R$, interactive $\gamma \in [0, 1]$ slider (`step = 0.05`). | Side-by-side KPI metrics, dual-panel matplotlib risk-vs-$\gamma$ curves (Household-Equivalent Risk & Historical Sales-at-Risk across both granularities with Conservative/Optimistic bounds), comparison table, explicit non-causal limitations, and Stage 7 benchmark reference panel. | `IndexedAssortmentAnalyzer` + `SubstitutionScenario` sweeps across both granularities. | Verified monotonicity across all $\gamma$ points (`78.43 ms` on `[833598, 845975]` across both granularities); `tests/test_app.py` headless `AppTest` passes with `0` exceptions; live Streamlit server verified `HTTP 200 ok`. |

---

## 8. Error Handling and Edge-Case Contract

| Case | Specified Contract Behavior |
|---|---|
| Empty transaction dataset ($|T| = 0$) | Valid empty graph ($|H| = 0, |E| = 0$); any valid catalog query returns `exposed_household_count == 0`, `exposed_household_rate == 0.0`, and `0.0` for all aggregate risk totals. |
| Empty removal set ($R = \emptyset$) | Returns valid `RemovalAnalysisResult` with `exposed_household_count == 0`, empty `household_exposures`, and `0.0` aggregate totals for all scenarios. |
| Duplicate product IDs in removal query (e.g., `[101, 101]`) | Deduplicated into `frozenset({101})` before querying; produces identical output to `[101]`. |
| Unknown `PRODUCT_ID` not in catalog | Raises `KeyError` identifying the unknown product ID(s); never silently ignored. |
| Zero-degree catalog product (e.g., `338` zero-degree SKUs after Rule R2: `14` raw-absent + `324` zero-quantity-only) | Valid query; returns `exposed_household_count == 0` and `0.0` aggregate risks cleanly. |
| Household purchasing multiple removed items ($|R_h| \ge 2$) | Counted **once** in `exposed_household_count`; **all** items in $R$ excluded from every $S_\ell(h, p; R)$; incidence and sales risks weighted separately and consistently. |
| Household with $V_{\text{rem}}(h; R) = 0$ (all removed items were free/promotional) | `removed_sales_value == 0.0`, `scenario_sales_risks[s] == 0.0` for all $s$, while `scenario_freq_risks[s]` still reflects incidence-weighted exposure. |
| Missing/sentinel category ($c_\ell(p) = \texttt{None}$) | Treated as having zero category peers ($S_\ell(h, p; R) = \emptyset$, $b_\ell = 0.0$, $r_\sigma = 1.0$ under all scenarios). |
| Non-finite numbers (`NaN`, `inf`, `-inf`), `bool` passed as `int`/`float`, or $\gamma \notin [0, 1]$ | Rejected immediately with `ValueError` or `TypeError` in domain model constructors. |

---

## 9. Testing Strategy (Discriminating Evals)

All automated tests use `pytest` inside `.venv` (`tests/`). Tests are designed as **discriminating evaluations** (SI 507 Sections 2.5 & 6.1) that fail on plausible broken implementations:
- **Stage 2 (`tests/test_models.py`):** Domain-model invariants, invalid IDs/booleans, non-positive edge weights, negative/NaN/Inf sales values, out-of-range $\gamma$, composite category collision prevention, substitute-overlap rejection, inconsistent aggregate totals, and scenario bound/monotonicity proofs.
- **Stage 3 (`tests/test_ingestion.py`):** Cleaning rules R1–R8, zero-quantity removal, zero-dollar positive-quantity retention, sentinel normalization, duplicate `(BASKET_ID, PRODUCT_ID)` aggregation, orphan handling.
- **Stage 4 (`tests/test_graph.py`):** Bidirectional symmetry, exact edge count, composite category index integrity, zero-degree catalog retention, empty-dataset construction.
- **Stages 5–7 (`tests/test_scenarios.py`, `tests/test_baseline_analyzer.py`, `tests/test_indexed_analyzer.py`, `tests/test_screening.py`, `tests/test_equivalence_and_evals.py`):** Hand-calculated rational scenario proofs (`13/18`, `61/84`), independent baseline checks, `O(|E|+|P|)` screening equivalence, differential tests enforcing the Falsification Line (`IndexedAssortmentAnalyzer` vs. `FullScanAnalyzer`) across **72 synthetic comparisons** (`60` randomized + `12` deterministic edge cases; `36` removal sets × `2` granularities, `SEED = 20260507`) and empty datasets, tolerance-boundary checks (`1e-11` accepted vs. `1e-7` rejected), and targeted anti-bug evals catching 8 plausible failure modes.
- **Stages 8–10.2 (`tests/test_app.py`, `tests/test_stage10_2_supplements.py`):** AST import-independence check (`app.py` never imports `FullScanAnalyzer`), input parsing/validation, Mode A–D equivalence with underlying analyzers, headless `streamlit.testing.v1.AppTest` execution across all 4 modes, missing-dataset fallback, cross-dataset `@st.cache_data` invalidation regression test, Mode A→C/D handoff regression test (`AUD-13`), Mode B named-taxonomy scope regression test (`AUD-14`), 3-way equivalence test for the supplementary vectorized pandas benchmark baseline, and unit verification of the screening comparison group split/stratification math.
- **Independent Stage 10.1 Audit Verification (`reports/independent_audit.md`, Claude Opus 5.5 High, 2026-11-28 — preserved as audit evidence, not rerun in Stage 10.2):** Independently executed 24 in-memory implementation mutations (24/24 killed by the test suite, including 7 in shared code), 32 real-data queries against a standalone pandas re-implementation (0 mismatches), full 92,015-SKU screening verification (0 mismatches), and large-scale removal stress tests up to all 92,015 active SKUs.

---

## 10. Empirical Performance Benchmarking & Complexity Budget Evidence (Stages 7 & 10.2)

### 10.1 Original Stage 7 Two-Method Benchmark (`scripts/run_benchmarks.py` — Preserved Unchanged)
Formal Stage 7 comparative benchmarking was executed reproducibly via `scripts/run_benchmarks.py` (`BENCHMARK_SEED = 20260507`, `time.perf_counter()`, `1` untimed warm-up + full differential equivalence verification per condition, alternating interleaved execution order, `5` timed repetitions for standard queries / `3` for costly full-dataset builds and large queries, `212` measured rows in `reports/benchmark_results.csv`, full analysis and charts in `reports/benchmarks.md`).

- **Environment:** Windows 11 (`Intel64 Family 6 Model 197 Stepping 2`, `14` logical CPUs), Python `3.13.15` (`.venv`), `pandas 3.1.1`, `numpy 2.5.5`.
- **Correctness Audit:** **`0` discrepancies** between `IndexedAssortmentAnalyzer` and `FullScanAnalyzer` across all `22` timed benchmark conditions (`rel_tol=1e-9, abs_tol=1e-9`).
- **One-Time Setup Costs (100% Dataset, `2,581,266` cleaned rows, `1,395,171` edges):**
  - Common data ingestion (`load_and_clean_data`, excluded symmetrically from break-even): median **`9.558s`** (range `[8.308s, 10.368s]`).
  - `FullScanAnalyzer` initialization ($B_{\text{full}}$): median **`0.00832s`** (`O(|P|)` catalog dict copy).
  - `AssortmentGraph` build ($B_{\text{index}}$): median **`11.033s`** (samples `[35.476s, 10.189s, 11.033s]`; build overhead $\Delta B = 11.0247\text{ s}$); `IndexedAssortmentAnalyzer` init `< 0.002 ms`; optional `verify_invariants()` median `2.918s`.
- **Summary of Original Stage 7 Measured Query Runtimes (100% Dataset Unless Noted):**

| Benchmark Dimension | Condition | $|E(R)|$ | Sub Entries | Indexed Median | Baseline Median | Median Speedup |
|---|---|---:|---:|---:|---:|---:|
| Dataset Scaling (`R=[833598,845975]`) | `10%` (`260k` rows) → `100%` (`2.58M` rows) | `11` → `88` | `24` → `161` | `0.393 ms` → `2.281 ms` | `0.127s` → `1.017s` | `322.6×` → `445.9×` |
| Dataset Scaling (`R=[27479]`) | `10%` (`260k` rows) → `100%` (`2.58M` rows) | `0` → `4` | `0` → `26` | `0.046 ms` → `0.255 ms` | `0.070s` → `0.690s` | `1,515.0×` → `2,704.5×` |
| Popularity Tiers | Zero (`30937`) / Low (`27479`) / Med (`818980`) / High (`1082185`) | `0` / `4` / `69` / `2,069` | `0` / `26` / `145` / `274` | `0.066` / `0.759` / `5.80` / `46.85 ms` | `0.497` / `1.542` / `2.727` / `5.512s` | `7,526×` / `2,032×` / `470×` / `118×` |
| Multi-Product Removal | `|R|=1` → `|R|=10` (`ovlp`/`disp`) → `|R|=25` | `51` → `319`/`345` → `588` | `95` → `1,240`/`1,574` → `2,515` | `5.25` → `71.4`/`59.5` → `154.8 ms` | `4.405` → `7.558`/`7.545` → `10.244s` | `839×` → `106×`/`127×` → `66×` |
| Granularity (`|R|=2`, `|R|=10`) | `sub_commodity` → `commodity` | `88`, `319` | `161→790`, `1,240→3,794` | `6.52→20.46 ms`, `71.4→158.5 ms` | `4.61→3.47s`, `7.56→7.72s` | `707×→169×`, `106×→49×` |
| Scenario Count (`|R|=2`) | `|Σ|=1` / `5` / `11` | `88` | `161` | `7.86` / `6.52` / `20.79 ms` | `5.800` / `4.611` / `5.484s` | `738×` / `707×` / `264×` |

- **Stage 7 Memory Diagnostics (Separate `tracemalloc` Python Heap Pass — Whole-Process RSS `null` in Stage 7):** `AssortmentGraph` persistent Python heap = **`331.89 MB`** (`868.96 MB` temporary build peak, released after build). Query-time peak Python heap: **`0.0154–3.095 MB`** for `IndexedAssortmentAnalyzer` vs. **`366.93–565.42 MB`** transient peak per query for `FullScanAnalyzer`.
- **Stage 7 Cross-Block Variance Disclosure (AUD-02):** In Stage 7, the identical `R2` query (`[833598, 845975]`, `sub_commodity`, `100%`) recorded a `FullScanAnalyzer` median of `1.017s` in Experiment 2 (`scale_100pct_cheese_R2`) vs. `4.611s` in Experiment 4 (`multi_R_2_overlap`), indicating substantial environmental/thermal timing drift across sustained blocks on an uncontrolled Windows laptop.

### 10.2 Stage 10.2 Controlled Three-Method Replication & Whole-Process RSS (`scripts/run_benchmark_replication.py`)
To quantify both cross-block timing sensitivity (**AUD-02**) and baseline implementation sensitivity (**AUD-03**), Stage 10.2 executed a controlled replication (`144` rows in `reports/benchmark_replication_results.csv`, full analysis in `reports/benchmark_replication.md`) comparing: (A) existing pure-Python `FullScanAnalyzer`, (B) an independent index-free `VectorizedPandasFullScanAnalyzer`, and (C) existing `IndexedAssortmentAnalyzer`, all verified to **0 discrepancies** across all 10 conditions (`REPLICATION_SEED = 20260507`, randomized 3-method execution order per repetition):

- **One-Time Setup Costs (100% Dataset):** `AssortmentGraph` build median = **`10.633s`** (`samples = [9.857, 11.477, 10.633]`, `CV = 0.076`); `FullScanAnalyzer` init = `2.59 ms`; `VectorizedPandasFullScanAnalyzer` init = `2.50 ms`; `IndexedAssortmentAnalyzer` init = `0.003 ms`.
- **Three-Method 100%-Dataset Query Medians (`sub_commodity` unless noted):**
  - Zero-degree (`30937`): Indexed **`0.037 ms`** vs. Vectorized Pandas **`23.90 ms`** (`646.0×`) vs. Python FullScan **`804.3 ms`** (`21,738×`).
  - Low-degree (`27479`): Indexed **`0.68 ms`** vs. Vectorized Pandas **`72.73 ms`** (`107.3×`) vs. Python FullScan **`1,044.2 ms`** (`1,540×`).
  - Medium-degree (`818980`): Indexed **`6.23 ms`** vs. Vectorized Pandas **`133.00 ms`** (`21.4×`) vs. Python FullScan **`1,620.3 ms`** (`260.3×`).
  - High-degree (`1082185`, `BANANAS`): Indexed **`129.18 ms`** vs. Vectorized Pandas **`1,167.6 ms`** (`9.0×`) vs. Python FullScan **`7,415.8 ms`** (`57.4×`).
  - Multi `R5` (`multi_R5_overlap`, measured): Indexed **`19.59 ms`** vs. Vectorized Pandas **`332.91 ms`** (`17.0×`) vs. Python FullScan **`2,606.4 ms`** (`133.0×`).
  - Multi `R2` (`commodity`): Indexed **`21.96 ms`** vs. Vectorized Pandas **`225.17 ms`** (`10.3×`) vs. Python FullScan **`2,085.5 ms`** (`95.0×`).
  - **Repeated `R2` Anchor Stability (`sub_commodity`, Block 1 → Block 2):** All three methods slowed by **`2.1×–3.2×`** between start and end of run (Indexed `2.32 → 7.37 ms`, Vectorized Pandas `89.3 → 194.5 ms`, Python FullScan `991.8 → 2,068.0 ms`) despite low within-block CVs (`0.01–0.08` for full scans), confirming that wall-clock speedups (`38.5× / 26.4×` vs. pandas; `427.5× / 280.6×` vs. Python) and break-even counts carry meaningful workstation-load uncertainty.
- **Whole-Process RSS vs. Python Heap (Separate Block 3 Pass, AUD-08):** Windows `GetProcessMemoryInfo` whole-process RSS rose from `108.79 MB` (start) → `489.82 MB` (after ingestion) → **`1,425.37 MB`** (after graph build, `+935.55 MB` OS working-set delta vs. `331.89 MB` persistent `tracemalloc` Python heap) → `1,454.08 MB` (end). Per-query `tracemalloc` peak: `0.015–3.09 MB` (Indexed) vs. `32.3–386.8 MB` (Vectorized Pandas) vs. `366.9–565.4 MB` (Python FullScan).
- **Updated Amortized Break-Even Projections ($C(n) = B + n \cdot t$, excluding common ingestion; mixed workload = `50%` low + `30%` med + `15%` measured `R5` + `5%` high):**
  - vs. **Python-loop `FullScanAnalyzer`:** **`n* = 7` queries** (observed sample range **`6–7`**; individual workloads `2–14` queries; closely consistent with Stage 7's `n* = 6`).
  - vs. **Vectorized Pandas full scan:** **`n* = 62` queries** (observed sample range **`50–76`**; individual workloads `11` for high-degree, `34` for `R5`, `53` for `R2` commodity, `57–123` for `R2` sub-commodity, `84` for medium, `148` for low, `446` for zero-degree).
  - Neither `n* = 6` (Stage 7), `n* = 28` (Stage 10.1 single-run estimate), nor `n* = 62` (Stage 10.2 replication) is a universal constant; the crossover depends strongly on baseline implementation, query mix, and machine load. `AssortmentGraph` remains clearly advantageous for interactive multi-query sessions (e.g., Streamlit) and high-reach/multi-SKU queries, whereas a vectorized pandas full scan is a strong index-free option for one-off batch queries or memory-constrained runs.

---

## 11. Acceptance Criteria

1. All mandatory deliverables in `references/final_project_spec.pdf` Section 7 exist, run cleanly inside `.venv`, and remain consistent with `SPEC.md`.
2. Every domain-model invariant and differential test in `pytest` passes with `0` failures, and discriminating evals demonstrably catch plausible broken implementations.
3. The Falsification Line holds across all tested real and synthetic inputs, and Stage 7 benchmarks document empirical runtime/memory behavior honestly.
4. The Streamlit application provides all four documented interaction modes without fabricated findings or unsupported causal claims.
5. `AI_LOG.md` truthfully logs all AI sessions, decisions, errors, and student approvals.
