"""Independent naive full-scan baseline for assortment removal risk analysis.

Operates directly on the validated transaction table and product catalog inside
CleanedDataset without constructing, importing, or accessing AssortmentGraph or
any persistent household-product or category-product inverted indexes.

Serves both as:
    1. An independent correctness reference for the Stage 6 indexed analyzer.
    2. A straightforward, reasonably efficient baseline for Stage 7 benchmarks.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import math
from types import MappingProxyType

from assortment_risk.ingestion import CleanedDataset
from assortment_risk.models import (
    VALID_GRANULARITIES,
    HouseholdExposure,
    ProductRecord,
    RemovalAnalysisResult,
    SubstitutionScenario,
)
from assortment_risk.scenarios import (
    build_removal_analysis_result,
    compute_household_scenario_risks,
    validate_scenarios,
)


def _update_distinct_basket(
    container: dict[int, int | set[int]],
    product_id: int,
    basket_id: int,
) -> None:
    """Track distinct basket IDs per product using int-then-set query-local state."""
    prev = container.get(product_id)
    if prev is None:
        container[product_id] = basket_id
    elif isinstance(prev, int):
        if basket_id != prev:
            container[product_id] = {prev, basket_id}
    else:
        prev.add(basket_id)


def _basket_count(holder: int | set[int]) -> int:
    """Return distinct basket count from an int-or-set basket holder."""
    return 1 if isinstance(holder, int) else len(holder)


class FullScanAnalyzer:
    """Independent two-pass full-scan product-removal analyzer over CleanedDataset.

    Architectural Independence Invariant:
        - Holds ONLY a read-only reference to ``dataset.transactions`` (flat cleaned
          transaction log) and ``dataset.product_catalog`` (SKU metadata dictionary).
        - Does NOT import, build, cache, or access ``AssortmentGraph``, adjacency
          indexes, or category-to-product inverted indexes across queries.
        - All household, edge, and substitute aggregations are built in query-local
          temporary containers and discarded when ``analyze_removal()`` returns.

    Expected Complexity (standard Python dict/set hashing):
        - Initialization: ``O(|P|)`` to copy the catalog dictionary; ``O(1)`` for the
          transaction table reference (zero graph or category index construction).
        - Persistent memory: ``O(|T| + |P|)`` (the underlying flat transaction table
          and product catalog only; no persistent adjacency indexes).
        - Query time for removal set ``R`` (``|R| >= 1``) and ``|Sigma|`` scenarios:
          ``O(|T| + |R| + sum_{h in E(R)} (|R_h| * |Sigma| + sum_{p in R_h} |S_L(h, p; R)|))``
          via two complete linear passes over all ``|T|`` cleaned rows (Pass 1 finds
          exposed households and removed-item purchases; Pass 2 recovers exposed
          households' total incidences, total sales, and remaining same-category
          substitutes; Pass 2 is skipped when ``E(R)`` is empty).
        - Temporary query memory: ``O(|H| + T_{E(R)}) <= O(|T|)`` for Pass 1/Pass 2
          query-local distinct-basket tracking plus output materialization size.
    """

    __slots__ = ("_transactions", "_product_catalog", "_product_catalog_view")

    def __init__(self, dataset: CleanedDataset) -> None:
        self._transactions = dataset.transactions
        self._product_catalog: dict[int, ProductRecord] = dict(dataset.product_catalog)
        self._product_catalog_view: Mapping[int, ProductRecord] = MappingProxyType(
            self._product_catalog
        )

    @property
    def product_catalog(self) -> Mapping[int, ProductRecord]:
        """Read-only view of the catalog metadata used by the baseline."""
        return self._product_catalog_view

    @property
    def transaction_count(self) -> int:
        """Number of cleaned transaction rows scanned on each query."""
        return len(self._transactions)

    def _validate_removal_ids(self, removal_ids: Iterable[int]) -> frozenset[int]:
        """Validate all product IDs against product_catalog and deduplicate into frozenset."""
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
        """Evaluate product removal via two independent full scans of cleaned transactions.

        Args:
            removal_ids: Iterable of catalog product IDs (single or multiple; duplicates
                are deduplicated; empty iterable returns a valid empty result).
            granularity: Hierarchical category granularity (``"sub_commodity"`` or
                ``"commodity"``).
            scenarios: Non-empty sequence of ``SubstitutionScenario`` objects (defaults
                to ``default_scenarios()`` when ``None``).

        Raises:
            ValueError: If ``granularity`` or ``scenarios`` is invalid.
            KeyError: If any ID in ``removal_ids`` does not exist in ``product_catalog``.
            TypeError: If any ID in ``removal_ids`` is not a Python ``int`` (or is ``bool``).
        """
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

        # Extract flat column lists locally for this query (not cached across queries)
        hh_col = tx["household_key"].tolist()
        basket_col = tx["BASKET_ID"].tolist()
        prod_col = tx["PRODUCT_ID"].tolist()
        sales_col = tx["SALES_VALUE"].tolist()

        if len(removed_set) == 0:
            seen_hh_empty = set(hh_col)
            return build_removal_analysis_result(
                removed_product_ids=removed_set,
                granularity=granularity,
                total_households_in_graph=len(seen_hh_empty),
                scenarios=scen_tuple,
                household_exposures={},
            )

        # Precompute composite category keys ONLY for the small removal set R: O(|R|)
        cat_of_removed: dict[int, tuple[str, ...] | None] = {
            pid: self._product_catalog[pid].category_key(granularity) for pid in removed_set
        }
        affected_categories: set[tuple[str, ...]] = {
            c for c in cat_of_removed.values() if c is not None
        }

        # ------------------------------------------------------------------
        # Pass 1: Scan all |T| rows to identify exposed households & R_h
        # ------------------------------------------------------------------
        seen_households: set[int] = set()
        removed_baskets: dict[int, dict[int, int | set[int]]] = {}
        removed_sales_terms: dict[int, dict[int, list[float]]] = {}

        for h, b, p, s in zip(hh_col, basket_col, prod_col, sales_col):
            seen_households.add(h)
            if p in removed_set:
                h_rem_baskets = removed_baskets.get(h)
                if h_rem_baskets is None:
                    removed_baskets[h] = {p: b}
                    removed_sales_terms[h] = {p: [s]}
                else:
                    _update_distinct_basket(h_rem_baskets, p, b)
                    p_terms = removed_sales_terms[h].get(p)
                    if p_terms is None:
                        removed_sales_terms[h][p] = [s]
                    else:
                        p_terms.append(s)

        total_households = len(seen_households)
        if not removed_baskets:
            return build_removal_analysis_result(
                removed_product_ids=removed_set,
                granularity=granularity,
                total_households_in_graph=total_households,
                scenarios=scen_tuple,
                household_exposures={},
            )

        exposed_hh = set(removed_baskets.keys())

        # ------------------------------------------------------------------
        # Pass 2: Scan all |T| rows for exposed households' totals & substitutes
        # ------------------------------------------------------------------
        hh_all_baskets: dict[int, dict[int, int | set[int]]] = {h: {} for h in exposed_hh}
        hh_sales_terms: dict[int, list[float]] = {h: [] for h in exposed_hh}
        sub_baskets: dict[int, dict[tuple[str, ...], dict[int, int | set[int]]]] = {
            h: {} for h in exposed_hh
        }

        catalog = self._product_catalog
        has_affected_cats = len(affected_categories) > 0

        for h, b, p, s in zip(hh_col, basket_col, prod_col, sales_col):
            if h in exposed_hh:
                _update_distinct_basket(hh_all_baskets[h], p, b)
                hh_sales_terms[h].append(s)
                if has_affected_cats and p not in removed_set:
                    cat_key = catalog[p].category_key(granularity)
                    if cat_key is not None and cat_key in affected_categories:
                        h_cats = sub_baskets[h]
                        cat_prods = h_cats.get(cat_key)
                        if cat_prods is None:
                            h_cats[cat_key] = {p: b}
                        else:
                            _update_distinct_basket(cat_prods, p, b)

        # ------------------------------------------------------------------
        # Step 3: Materialize HouseholdExposure objects and aggregate risks
        # ------------------------------------------------------------------
        household_exposures: dict[int, HouseholdExposure] = {}

        for h in sorted(exposed_hh):
            h_rem_weights: dict[int, int] = {
                p: _basket_count(holder) for p, holder in removed_baskets[h].items()
            }
            h_rem_sales: dict[int, float] = {
                p: math.fsum(terms) for p, terms in removed_sales_terms[h].items()
            }
            h_tot_inc = sum(_basket_count(holder) for holder in hh_all_baskets[h].values())
            h_tot_sales = math.fsum(hh_sales_terms[h])

            # Pre-count substitute weights per affected category once for household h
            cat_sub_counts: dict[tuple[str, ...], dict[int, int]] = {
                cat_key: {q: _basket_count(holder) for q, holder in q_map.items()}
                for cat_key, q_map in sub_baskets[h].items()
            }

            cand_by_prod: dict[int, dict[int, int]] = {}
            sub_weight_by_prod: dict[int, int] = {}
            for p in h_rem_weights:
                c_key = cat_of_removed[p]
                if c_key is None or c_key not in cat_sub_counts:
                    cand_by_prod[p] = {}
                    sub_weight_by_prod[p] = 0
                else:
                    subs_p = dict(cat_sub_counts[c_key])
                    cand_by_prod[p] = subs_p
                    sub_weight_by_prod[p] = sum(subs_p.values())

            freq_risks, sales_risks = compute_household_scenario_risks(
                removed_product_weights=h_rem_weights,
                removed_product_sales=h_rem_sales,
                substitute_weights_by_product=sub_weight_by_prod,
                scenarios=scen_tuple,
            )

            household_exposures[h] = HouseholdExposure(
                household_key=h,
                removed_product_weights=h_rem_weights,
                removed_product_sales=h_rem_sales,
                total_purchase_incidences=h_tot_inc,
                total_sales_value=h_tot_sales,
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
