# Retail Assortment Risk Analysis under Consumer Substitution Uncertainty

## 1. Domain and Interest

I am interested in how retailers make product assortment decisions under uncertainty about consumer preferences and substitution behavior. I want to develop a decision-support system that identifies households potentially affected by removing low-selling products and assesses how customer-retention risks may vary under different substitution assumptions. The goal is to identify risks overlooked by product-level sales rankings without assuming that repeat purchases necessarily indicate loyalty.

## 2. Data Structure and Algorithm Decision

I plan to construct a weighted bipartite graph connecting households and products, with edge weights reflecting historical purchase frequency. Compared with repeatedly scanning transaction records, bidirectional adjacency indexes and set operations could more efficiently identify households exposed to single or multiple product removals and other products they have purchased within the same categories. I would compare this indexed approach with a naive full-scan method and conduct sensitivity analysis under different assumptions about consumer substitution behavior.

## 3. Data Sources and Accessibility

I plan to use the publicly available dunnhumby Complete Journey dataset, which contains anonymized household-level transactions, product categories, purchase quantities, sales values, and shopping basket information. These data allow me to construct customer-product relationships and identify households whose historical purchases include products selected for removal, together with their previously purchased alternatives in the same categories. Since actual consumer responses to product removal are not directly observed, the system would use explicitly defined substitution assumptions and sensitivity analysis rather than claim to predict actual customer churn.

