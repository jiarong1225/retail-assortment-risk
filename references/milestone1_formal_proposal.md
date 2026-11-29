# SI 507 Fall 2026 — Milestone 1: Formal Proposal

**Project:** Retail Assortment Risk Analysis under Consumer Substitution Uncertainty  
**Status:** Draft for student review and teaching-team approval; not yet submitted.

## 1. Target Grade

I am targeting an **A**. I aim to meet Minimum in all five rubric categories and Strong or Exceptional in at least four through justified algorithms, precise contracts, discriminating tests, performance evidence, and a useful interface.

## 2. Domain and Dataset

I am interested in retail assortment decisions under uncertainty about consumer preferences and substitution behavior. Removing low-selling products may expose households in ways that aggregate sales rankings conceal. I propose a decision-support system that identifies affected households, examines historically purchased alternatives, and compares potential customer-retention risks under alternative substitution assumptions.

I will use dunnhumby's *The Complete Journey*, a real retail dataset covering approximately two years of purchases by 2,500 frequent-shopping households, according to the [official dataset portal](https://www.dunnhumby.com/source-files/). The published [CSV schema and file inventory](https://github.com/dataseer-carl/data-lake/tree/master/dunnhumby_The-Complete-Journey) describe `transaction_data.csv` (approximately 2.6 million transaction lines) and `product.csv` (approximately 92,000 product records), including household, product and basket identifiers, quantities, sales values, and product categories. These published figures establish the expected format and scale, not local EDA results. I will confirm the local files against the data profile and document authorized acquisition instructions without redistributing raw data.

## 3. DS&A Decision

I will represent historical purchases as a weighted bipartite graph with household and product vertices. Each edge represents an observed purchase relationship, weighted by historical purchase frequency. Two dictionary-based adjacency indexes will map households to purchased products and products to purchasing households. A product-category mapping will support candidate substitute identification.

The straightforward alternative is an independent full scan of cleaned transaction records for every removal query. The indexed approach retrieves only the neighborhoods of removed products and affected households. Set union prevents double-counting households exposed to multiple removals, while set difference excludes all removed products from candidate substitutes. Repeated queries against the same dataset motivate the index. I will test whether its query-time savings justify its construction and memory costs.

## 4. Draft Contracts

**Data contract.** The expected transaction fields are `household_key`, `PRODUCT_ID`, `BASKET_ID`, `QUANTITY`, and `SALES_VALUE`; the expected product fields are `PRODUCT_ID`, `COMMODITY_DESC`, and `SUB_COMMODITY_DESC`. The tables will be linked by `PRODUCT_ID`. I will validate identifiers and category mappings, check metadata-key uniqueness, and document missing values, unmatched records, and nonpositive quantities. The proposed edge weight is the number of distinct valid purchase baskets for each household–product pair. Candidate alternatives will be products in the same defined category that the household previously purchased and that are not in the removal set. The exact category granularity and cleaning rules will be finalized using the observed data and recorded in `SPEC.md`. Neither past repeat purchases nor prior purchases of alternatives establish loyalty or actual substitution.

**DS&A contract and rationale.** A proposed `PurchaseGraph` class will maintain matching positive edge weights in both adjacency indexes; an `AssortmentAnalyzer` class will use the graph and product metadata to return affected households, removed-product purchase frequencies, remaining candidate alternatives, and scenario-based risk summaries. For a removal set R, affected households are exactly the union of its products' household neighborhoods. A draft risk indicator is the weighted fraction of removed-product purchase-basket occurrences assumed not to be replaced, using scenario rates that can differ according to the availability of observed alternatives. This is a sensitivity measure, not an estimated churn probability or a causal effect.

Let T be the number of cleaned transaction lines, E the number of distinct household–product edges, H and P the numbers of household and product vertices, A the affected households, and d(v) a vertex's degree. With average-case hash operations, index construction takes expected O(T + P) time, and the retained graph and category indexes require O(H + P + E) space; distinct-basket aggregation may require O(T) temporary space. Finding affected households takes O(|R| + sum of d(p) for p in R), compared with O(T + |R|) for a full scan. With category grouping by hash, candidate retrieval additionally costs O(sum of d(h) for h in A), plus output costs. The baseline can use two full scans with temporary aggregation, costing expected O(T + P + |R|) plus output costs, without reusing the graph. I will measure build and query times separately on equivalent inputs and outputs.

## 5. Draft Falsification Line

If, for any valid removal set and identical cleaned input, the indexed algorithm returns an affected household set, removed-product purchase frequency, or eligible historical substitute set that differs from an independently computed full-scan result under the same contract, the system fails its specification.

## 6. Scope

By the final submission, I plan to deliver reproducible data ingestion, the graph and independent baseline, scenario analysis, and a Streamlit interface with three distinct interaction modes: (1) product/category search and sales rankings; (2) household exposure and historical substitute exploration for single or multiple product removals; and (3) comparisons of risk indicators under different removal sets and substitution assumptions. Modes 2 and 3 will exercise the graph.

Deliverables include modular source code, `SPEC.md`, pytest tests, `AI_LOG.md`, dependency and data-access instructions, and reproducible benchmarks. Synthetic fixtures will serve only known-answer and scaling tests; empirical findings will use real data. Tests will cover overlapping household neighborhoods, repeated purchases, removed substitutes, empty inputs, and independent expected outputs. I will document actual AI sessions, including what I kept, changed, and why, and be prepared to defend the system.

With additional time, I would investigate temporal validation, cross-category alternatives, and richer demand models. Estimating actual consumer substitution or causal effects of delisting would require additional evidence and is outside the committed scope.
