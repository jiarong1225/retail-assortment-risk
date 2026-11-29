# Empirical Assortment Risk Findings and Economic Interpretation

**Project:** Retail Assortment Risk Analysis under Consumer Substitution Uncertainty (SI 507 Capstone)  
**Stage:** Stage 6 Findings — Corrected and Strengthened in Stage 10.2 (AUD-04 & AUD-09)  
**Date:** 2026-11-28 (original Stage 6 findings: 2026-11-27)  
**Reproducibility Scripts:** `scripts/validate_indexed.py`, `scripts/analyze_screening_comparison.py`  
**Structured Outputs:** `reports/indexed_validation.json`, `reports/screening_comparison.json`, `reports/screening_comparison.csv`

> **Research Integrity & Non-Causal Interpretation Notice:**  
> Every numerical figure in this report is computed directly from the cleaned dunnhumby *The Complete Journey* dataset (`2,581,266` transactions, `2,500` households, `92,353` catalog SKUs, `1,395,171` unique edges). Observed purchase relationships, product-level exposure indicators, buyer-weighted unbuffered shares, and assumption-driven scenario risk scores are strictly separated. **Repeated purchases are NOT proof of consumer loyalty; historical co-purchases within a category are NOT proof of substitutability; household-equivalent risk sums are NOT predicted customer churn counts; and historical sales-at-risk figures are NOT identified forecasts of future revenue loss.**

---

## 1. Research Questions Addressed

1. **Descriptive Assortment Exposure & Heterogeneity:** How do historical dollar-sales rankings relate to household reach, repeat-purchase incidence, and lack of observed within-category alternatives — and how do unadjusted low-sales vs. high-sales comparisons change after controlling for purchasing-household-count composition, zero-dollar promotional lines, and category granularity?
2. **Single- and Multi-Product Removal Exposure:** When one or multiple products are hypothetically removed, how many unique households are exposed, how does simultaneous removal affect overlapping households, and how often do exposed households lack any remaining historically purchased alternative?
3. **Substitution and Granularity Sensitivity:** How sensitive are household-equivalent risk, incidence-at-risk, and historical sales-at-risk indicators to (a) the assumed substitution-willingness parameter $\gamma \in [0, 1]$, and (b) the hierarchical category boundary (`(department, commodity, sub_commodity)` vs. `(department, commodity)`)?

---

## 2. Full-Catalog Product Screening & Comparison-Group Analysis

Using `ProductScreener` (`O(|E| + |P| log |P|)` single-pass household-category membership screening across all `92,353` catalog SKUs; `6.559s` Stage 6 runtime) and the supplementary Stage 10.2 comparison script (`scripts/analyze_screening_comparison.py`), the catalog partitions into three mutually exclusive activity statuses:

| Activity Status | Catalog SKUs | Share of Catalog | Definition |
|---|---:|---:|---|
| `active_positive_sales` | 91,905 | 99.52% | $\ge 1$ cleaned purchase and `total_sales_value > $0.00` |
| `active_zero_sales` | 110 | 0.12% | $\ge 1$ cleaned purchase (`QUANTITY > 0`), `total_sales_value == $0.00` (promotional/coupon lines) |
| `zero_degree_catalog` | 338 | 0.37% | `0` cleaned purchases (excluded from active-product sales quantiles) |
| **Total Catalog** | **92,353** | **100.00%** | — |

### 2.1 Mutually Exclusive Sales-Group Comparison (`<= Median` vs. `> Median`, All Active SKUs)

For all `92,015` active SKUs, the empirical median sales cutoff is **`$10.98`** (`75` SKUs tied at `$10.98` within floating-point cent precision `1e-9`). Because ties at `$10.98` are included in the lower group (`<= $10.98`), the two mutually exclusive groups contain **`46,053` SKUs (`50.05%`)** at or below median and **`45,962` SKUs (`49.95%`)** strictly above median — not an exact 50/50 split.

| Descriptive Metric (`sub_commodity` Composite Key) | At or Below Median (`<= $10.98`, `n = 46,053`) | Above Median (`> $10.98`, `n = 45,962`) | All Active SKUs (`n = 92,015`) |
|---|---:|---:|---:|
| Total household-product buyer relationships ($\sum d_P$) | 70,357 | 1,324,814 | 1,395,171 |
| Unbuffered buyer relationships | 23,975 | 329,676 | 353,651 |
| **SKUs with $\ge 1$ unbuffered buyer** | `18,595` (**40.38%**) | `36,053` (**78.44%**) | `54,648` (**59.39%**) |
| **SKUs with 100% of buyers unbuffered** | `13,353` (**28.99%**) | `4,072` (**8.86%**) | `17,425` (**18.94%**) |
| **Buyer-weighted unbuffered share** ($\sum \text{unbuf} / \sum d_P$) | **34.08%** | **24.88%** | **25.35%** |
| **Mean product-level unbuffered share** | **34.30%** | **31.56%** | **32.93%** |
| **Median purchasing households per SKU** | **1.0** *(mean 1.53)* | **10.0** *(mean 28.82)* | **2.0** *(mean 15.16)* |
| **SKUs with exactly 1 buyer** | `33,342` (**72.40%**) | `3,786` (**8.24%**) | `37,128` (**40.35%**) |
| **SKUs with $\ge 1$ repeat buyer ($w \ge 2$)** | `4,433` (**9.63%**) | `31,586` (**68.72%**) | `36,019` (**39.14%**) |

**Crucial Comparison-Group Finding (AUD-04 Correction):** Looking only at the lower-sales group in isolation can be misleading. Above-median sellers are *much more likely* to have at least one unbuffered buyer (**78.44%** vs. **40.38%**) and at least one repeat buyer (**68.72%** vs. **9.63%**), simply because above-median SKUs reach a median of `10` buyers versus `1` buyer for lower-sales SKUs. Conversely, the high **28.99%** "100% unbuffered" SKU share in the lower-sales group is heavily shaped by buyer-count composition: **72.40%** (`33,342 / 46,053`) of lower-sales SKUs have exactly **1 buyer**, so whenever that single buyer is unbuffered, the SKU is automatically `100%` unbuffered.

### 2.2 Buyer-Count Stratified & Standardized Comparisons (Composition Effect)

To separate sales level from purchasing-household count, `scripts/analyze_screening_comparison.py` stratifies both sales groups into four buyer-count strata (`1`, `2–4`, `5–19`, and `>=20` buyers) and conducts a sensitivity analysis excluding the `110` `active_zero_sales` coupon/promotional SKUs (`active_positive_sales` only: `n = 91,905`, median `$10.99`, `148` ties at `$10.99`; `46,090` `<= $10.99` vs. `45,815` `> $10.99`):

| Buyer-Count Stratum | `<= Median` SKUs (`rel`) | `<= Median` Buyer-Wtd Unbuf. | `> Median` SKUs (`rel`) | `> Median` Buyer-Wtd Unbuf. | Diff (`Low - High`) | Sparsity / Composition Note |
|---|---:|---:|---:|---:|---:|---|
| **All Active (`sub_commodity`, cutoff `$10.98`)** | | | | | | |
| `1` buyer | 33,342 (`33,342`) | **34.43%** | 3,786 (`3,786`) | **42.08%** | `-7.65 pp` | Low sellers *less* unbuffered |
| `2–4` buyers | 11,364 (`27,932`) | **34.06%** | 9,700 (`28,362`) | **39.23%** | `-5.16 pp` | Low sellers *less* unbuffered |
| `5–19` buyers | 1,339 (`8,732`) | **32.10%** | 17,364 (`173,673`) | **30.88%** | `+1.22 pp` | Nearly equal (`+1.2 pp`) |
| `>=20` buyers *(SPARSE)* | **8** (`351`) | **50.71%** | 15,112 (`1,118,993`) | **23.53%** | `+27.18 pp` | **Sparse (`n=8`); driven by 3 `$0` coupon SKUs** |
| **Positive-Sales Merchandise Only (`sub_commodity`, cutoff `$10.99`)** | | | | | | |
| `1` buyer | 33,379 (`33,379`) | **34.49%** | 3,657 (`3,657`) | **42.11%** | `-7.62 pp` | Consistent with full active |
| `2–4` buyers | 11,371 (`27,957`) | **34.03%** | 9,684 (`28,316`) | **39.26%** | `-5.23 pp` | Consistent with full active |
| `5–19` buyers | 1,335 (`8,703`) | **31.92%** | 17,362 (`173,652`) | **30.89%** | `+1.03 pp` | Nearly equal (`+1.0 pp`) |
| `>=20` buyers *(SPARSE)* | **5** (`130`) | **6.15%** | 15,112 (`1,118,993`) | **23.53%** | `-17.38 pp` | **Drops from `50.71%` to `6.15%` once `$0` coupons excluded!** |

![Pooled vs. Buyer-Count Stratified Screening Comparison](figures/screening_comparison_stratified.png)

- **Exact-Buyer-Count Common-Support & Standardized Check (`sub_commodity`, all active):**
  - Across well-supported exact buyer counts where **both** groups have `>=20` SKUs (`k = 1..11`, covering `99.87%` of lower-sales SKUs and `54.42%` of above-median SKUs), lower-sales SKUs have a **lower** buyer-weighted unbuffered share at `10` of `11` exact buyer counts (`k = 1..8, 10, 11`; only `k = 9` is higher, `34.59%` vs. `32.29%`).
  - Direct standardization using the pooled relationship-weighted buyer-count distribution on `k = 1..11` yields **`32.61%`** (lower-sales) vs. **`36.90%`** (above-median), a **`-4.29 pp`** difference (`-6.17 pp` SKU-weighted; and `-1.25 pp` relationship-weighted across all `27` common-support exact buyer counts `k = 1..174`).
  - Under **`commodity` granularity** (all active), pooled buyer-weighted unbuffered share drops to `11.24%` (`<= $10.98`) vs. `6.53%` (`> $10.98`), and across every well-populated stratum (`1`: `11.67% vs 18.41%`; `2–4`: `11.00% vs 14.49%`; `5–19`: `8.83% vs 9.37%`) lower-sales SKUs remain slightly *less* unbuffered — while positive-sales `>=20` (`n=5`) is `1.54% vs 5.84%`.
- **Evidence-Based Conclusion:** Within the same buyer-count strata, low-selling SKUs are **not** systematically more unbuffered than higher-selling SKUs; the unadjusted pooled difference (`34.08%` vs. `24.88%`) is strongly influenced by buyer-count composition (low-sales SKUs are concentrated at `1–4` buyers, while high-sales SKUs are concentrated at `>=20` buyers where buyer-weighted unbuffered shares are lower) and, in the sparse `>=20` low-sales cell (`n=8`), by three `$0.00` coupon SKUs (`1053460`, `5574954`, `1013587`). Note that buyer-count composition does not explain every single product-level difference — substantial SKU-to-SKU heterogeneity persists *within* the same sales and buyer-count ranges.

### 2.3 Critical Data-Hygiene Finding: Separating Zero-Dollar Promotional/Coupon Lines
Unfiltered screening by exposure-minus-sales rank gap surfaces **`active_zero_sales`** coupon and promotional lines at the very top—for example, `PRODUCT_ID = 1053460` (`COUP/STR & MFG / COUPONS/STORE & MFG`, `$0.00` sales, sales rank `#91,906`, `174` purchasing households, `44` repeat households, `139` unbuffered = `79.9%`), `5574954` (`26` HH, `17` unbuffered), and `1013587` (`21` HH, `14` unbuffered). As shown in Section 2.2, these three `$0.00` coupon SKUs alone account for `221` of `351` buyer relationships and `170` of `178` unbuffered relationships in the sparse `>=20`-buyer low-sales stratum! `ProductScreener` explicitly tags them as `active_zero_sales` so analysts can separate promotional/coupon artifacts from positive-sales retail merchandise.

### 2.4 Illustrative Low-Selling Merchandise Contrasts & Deterministic Reproducible Selection (AUD-09)

> **Selection-Rule Transparency Note:** The six SKUs below are **illustrative case-study examples** chosen to highlight heterogeneity among `active_positive_sales` SKUs with sales `<= $10.98`; they do **not** establish a population-wide empirical claim that low-selling SKUs are generally more unbuffered. For fully deterministic reproducibility, `scripts/analyze_screening_comparison.py` also generates ranked extreme-contrast tables using explicit rules: among `active_positive_sales` SKUs with `sales <= $10.98` and `>= 10` buyers (`sub_commodity`), **`819089`** (`14` HH, `100%` unbuffered) ranks **#1** by buyer count among `100%`-unbuffered SKUs (followed by `878274`, `10` HH, `$6.27`), while **`873026`** (`33` HH, `0%` unbuffered) ranks **#1** by buyer count among `0%`-unbuffered SKUs (followed by `979399`, `19` HH; `1114766`, `16` HH; `1068093`, `15` HH; `15595741`, `14` HH).

| `PRODUCT_ID` | Department / Sub-Commodity | Sales (\$) | Sales Rank (of 92,015) | Exposed HH | Exposure Rank | Rank Gap | Repeat HH (%) | Unbuffered HH (`sub_comm`) | Unbuffered HH (`comm`) | Verified Analytical Pattern (Illustrative) |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `873026` | `GROCERY` / `SOFT DRINK POWDER POUCHES` | 9.57 | #48,859 | 33 | #10,043 | +38,816 | 6 (18.2%) | **0 (0.0%)** | 0 (0.0%) | #1 by buyers among `0%`-unbuffered low-sales positive SKUs (`>=10` HH) |
| `819089` | `DELI` / `PREP FD: PORTION PACKS` | 9.50 | #48,950 | 14 | #18,322 | +30,628 | 6 (42.9%) | **14 (100.0%)** | 3 (21.4%) | #1 by buyers among `100%`-unbuffered low-sales positive SKUs (`>=10` HH); nearly identical sales to `873026` |
| `9803383` | `DELI` / `DL SPEC: MUST/OILS/VINEGARS` | 10.43 | #46,805 | 17 | #16,219 | +30,586 | 2 (11.8%) | **14 (82.4%)** | 12 (70.6%) | High unbuffered share (`14/17`), modest repeat rate (`11.8%`); `3` buyers *do* have historical alternatives |
| `1060355` | `GROCERY` / `LITTER ACCESSORIES` | 10.79 | #46,236 | 19 | #15,121 | +31,115 | 2 (10.5%) | **9 (47.4%)** | 1 (5.3%) | Mixed buffering (`9/19` unbuffered in `sub_commodity`, dropping to `1/19` in `commodity`); modest repeat rate (`10.5%`) |
| `888560` | `DRUG GM` / `CHEWING GUM` | 9.90 | #48,446 | 28 | #11,490 | +36,956 | 5 (17.9%) | **3 (10.7%)** | 1 (3.6%) | Low-unit-price checkout gum, mostly buffered (`89.3%` have historical peers) |
| `10284850` | `DRUG GM` / `GUM (PACKAGED)` | 1.95 | #82,318 | 9 | #23,350 | +58,968 | 1 (11.1%) | **5 (55.6%)** | 0 (0.0%) | Extreme sales-vs-exposure rank divergence; `5/9` unbuffered in `sub_commodity`, `0/9` in `commodity` |

**Key Descriptive Insight:** Comparing `873026` (`$9.57`, `33` HH, `0%` unbuffered) against `819089` (`$9.50`, `14` HH, `100%` unbuffered under `sub_commodity`, `21.4%` under `commodity`, `42.9%` repeat) illustrates **heterogeneity within the low-sales tail**: dollar sales alone cannot distinguish a low-revenue item whose buyers all purchase same-category peers from a similarly low-revenue item whose buyers have no recorded within-sub-commodity peers.

---

## 3. Single-Product and Multi-Product Removal Findings

All eight reproducible validation queries in `scripts/validate_indexed.py` were executed with BOTH `IndexedAssortmentAnalyzer` and independent `FullScanAnalyzer`, achieving **0 discrepancies** across all discrete and continuous outputs (`rel_tol=1e-9, abs_tol=1e-9`), and were independently re-verified with `0` mismatches during the Stage 10.1 audit (`reports/independent_audit.md`).

### 3.1 Summary Across Representative Removal Queries (`sub_commodity` Unless Noted)

| Query Case | `PRODUCT_ID`(s) | Exposed HH | Unbuffered HH | Removed Incidences | Removed Sales (\$) | Risk: Opt → $\gamma=0.50$ → Cons [HH-Eq] | Risk: Opt → $\gamma=0.50$ → Cons [Sales \$] | Spread $\Delta_{\text{hh}}$ |
|---|---|---:|---:|---:|---:|---|---|---:|
| Low-freq single | `27479` (`MAINSTREAM WHITE BREAD`) | 4 | 0 | 9 | 7.83 | 0.00 → 2.21 → 4.00 | 0.00 → 4.53 → 7.83 | 4.00 |
| High-freq single | `1082185` (`PRODUCE / BANANAS`) | 2,069 | 1,815 | 29,757 | 29,481.43 | 1,815.0 → 2,046.55 → 2,069.0 | 23,599.78 → 29,292.80 → 29,481.43 | 254.00 |
| Zero-degree single | `30937` (`CANDY BARS MULTI PACK`) | 0 | 0 | 0 | 0.00 | 0.00 → 0.00 → 0.00 | 0.00 → 0.00 → 0.00 | 0.00 |
| Missing-category single | `833349` (`MISC. TRANS.`, `None` key) | 17 | 17 | 49 | 25.00 | 17.00 → 17.00 → 17.00 | 25.00 → 25.00 → 25.00 | 0.00 |
| Colliding label multi | `[884547, 950653]` (`ADDITIVES/FLUIDS` in Auto vs. Hardware) | 25 | 24 | 26 | 58.43 | 24.00 → 24.75 → 25.00 | 56.14 → 57.86 → 58.43 | 1.00 |
| Low-sales GROCERY batch | `[971633, 1060355, 1023871, 1082152, 1111304]` | 61 | 39 | 80 | 50.44 | 38.50 → 54.17 → 61.00 | 29.72 → 43.86 → 50.44 | 22.50 |
| Multi-overlap (`sub_commodity`) | `[833598, 845975]` (`DELI / CHEESE: PROCESSED BULK`) | 88 | 13 | 292 | 1,142.82 | 13.00 → 62.29 → 88.00 | 79.10 → 836.75 → 1,142.82 | 75.00 |
| Multi-overlap (`commodity`) | `[833598, 845975]` (`DELI / CHEESES`) | 88 | 3 | 292 | 1,142.82 | 3.00 → 52.98 → 88.00 | 8.92 → 730.65 → 1,142.82 | 85.00 |

### 3.2 Key Analytical Observations
1. **Overlapping Multi-Product Removal & Mixed Buffered/Unbuffered Households:**
   - Removing the 5 bottom-50%-sales `GROCERY` SKUs (`$50.44` combined sales across `971633`, `1060355`, `1023871`, `1082152`, `1111304`, individual household counts summing to `13 + 19 + 7 + 10 + 13 = 62`) exposes `61` unique households (1 overlapping household deduplicated). Notice that **`unbuffered_household_count = 39`**, whereas **Binary Optimistic `aggregate_households_at_risk = 38.50`** — because one overlapping household purchased two removed SKUs, one with a historical alternative (`r = 0.0`) and one without (`r = 1.0`), contributing `0.50` under equal incidence weights.
2. **Category-Granularity Sensitivity (`[833598, 845975]` — Deli Processed Bulk Cheese):**
   - Individual SKU reach is `51` and `43` households (`6` overlapping → `88` unique exposed households).
   - Broadening the candidate-substitute boundary from `sub_commodity` (`CHEESE: PROCESSED BULK`) to `commodity` (`CHEESES`) reduces unbuffered households from **`13` to `3`** (a `76.9%` drop), reduces Binary Optimistic sales-at-risk from **`$79.10` to `$8.92`**, and shifts $\gamma = 0.50$ household-equivalent risk from **`62.29` to `52.98`** (while widening the Conservative–Optimistic uncertainty spread $\Delta_{\text{hh}}$ from `75.0` to `85.0`). Category boundary definitions materially shift scenario risk estimates — a pattern also visible in `819089` (`100% → 21.4%` unbuffered) and `1060355` (`47.4% → 5.3%` unbuffered).
3. **Sensitivity to $\gamma \in [0, 1]$ (Parametric Partial Substitution):**
   - Across `[833598, 845975]` (`sub_commodity`), household-equivalent risk decreases linearly and monotonically with $\gamma$: `88.00` ($\gamma=0.00$, identical to Conservative) → `75.14` ($\gamma=0.25$) → `62.29` ($\gamma=0.50$) → `49.43` ($\gamma=0.75$) → `36.58` ($\gamma=1.00$), staying strictly above Binary Optimistic (`13.00`) because $b_\ell(h, p; R) < 1$ whenever $w(h, p) \ge 1$.
   - Conversely, on `833349` (missing category key `None`) and `1082185` (`BANANAS`, where `87.7%` of exposed households have no other banana SKU), risk varies little across $\gamma$ (`0.0` spread for `833349`; `2,069.0` to `2,024.1` for `1082185` across $\gamma \in [0, 1]$).
4. **Effect of Hierarchical Composite Keys (`[884547, 950653]`):**
   - Both SKUs share the bare string `ADDITIVES/FLUIDS` under `DRUG GM`, but belong to distinct commodities (`AUTOMOTIVE PRODUCTS` vs. `HARDWARE SUPPLIES`). Hierarchical composite keys prevent cross-commodity false matches, yielding `24/25` unbuffered households.

---

## 4. Revised Economic & Managerial Interpretation and Explicit Limitations

### 4.1 Evidence-Based Managerial Decision-Support Value
- **Historical Sales Alone Are Incomplete — Low-Selling Products Are Heterogeneous:** Historical dollar-sales cutoffs do **not** show that low-selling SKUs are universally more vulnerable than top-selling SKUs (within the same buyer-count strata, lower-sales SKUs actually have similar or slightly lower buyer-weighted unbuffered shares). Rather, historical sales alone provide incomplete information about **product-level heterogeneity** in household exposure and historical alternative availability. Within the same `~$9.50` sales band, `819089` (`14` buyers, `42.9%` repeat, `100%` unbuffered under `sub_commodity`) and `873026` (`33` buyers, `18.2%` repeat, `0%` unbuffered) represent starkly different exposure profiles, while `9803383` (`82.4%` unbuffered, `11.8%` repeat) and `1060355` (`47.4%` unbuffered, `10.5%` repeat) illustrate intermediate cases rather than zero-alternative extremes.
- **Sensitivity to Buyer-Count Composition & Category Granularity:** Any retail screening rule comparing unbuffered exposure across sales tiers must account for (1) **purchasing-household-count composition** (`72.4%` of `<= $10.98` SKUs have a single buyer), (2) **zero-dollar coupon/promotional lines** (`110` `active_zero_sales` SKUs that heavily distort the sparse `>=20`-buyer low-sales cell), and (3) **category boundary granularity** (`sub_commodity` vs. `commodity`).
- **Explicit Uncertainty Quantification:** Reporting the within-model Conservative–Optimistic interval alongside parametric $\gamma$ sweeps forces assortment reviews to treat substitution behavior as explicit uncertainty rather than an unjustified point forecast.

### 4.2 Modeling Assumptions and Unmodeled Economic Mechanisms
The current scenario framework explicitly **does not** model:
1. **Consumer Choice Probabilities or Structural Demand:** $\gamma$ is an analyst-specified sensitivity parameter, not an estimated discrete-choice or cross-price-elasticity parameter.
2. **Substitution Capacity Constraints or Multi-SKU Competition:** If multiple removed items map to the same remaining candidate substitute, the model treats each removed item's historical alternative ratio independently without shelf-capacity or budget-reallocation competition.
3. **Cross-Category Substitution & Store Switching:** Only within-composite-category historical purchases at the observed retailer are considered; cross-category switching (e.g., butter to margarine) and competitor-store substitution are unobserved.
4. **Market Equilibrium & Causal Effects:** Pricing, promotions, stockouts, vendor responses, and true causal effects of real product discontinuation cannot be identified from historical observational baskets alone.
5. **Observation-Window Heterogeneity:** Households observed during the early panel ramp-up (Weeks 1–15) have varying active durations; results summarize aggregate 2-year historical exposure.
