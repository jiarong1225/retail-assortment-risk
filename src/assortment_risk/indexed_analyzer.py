"""Optimized indexed assortment-removal analyzer operating on AssortmentGraph.

Uses bidirectional adjacency indexes, hierarchical composite category inverted
indexes, and precomputed household totals inside AssortmentGraph to answer
single- and multi-product removal queries without scanning transaction rows
and without persistent cross-query result caching.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from assortment_risk.graph import AssortmentGraph
from assortment_risk.models import (
    VALID_GRANULARITIES,
    HouseholdExposure,
    RemovalAnalysisResult,
    SubstitutionScenario,
)
from assortment_risk.scenarios import (
    build_removal_analysis_result,
    compute_household_scenario_risks,
    validate_scenarios,
)


class IndexedAssortmentAnalyzer:
    """Bidirectional-index assortment removal analyzer backed by AssortmentGraph.

    Design & Independence Invariants:
        - Operates strictly on ``AssortmentGraph`` read-only views and precomputed
          household totals; never scans raw or cleaned transaction tables.
        - Never imports, constructs, or delegates to ``FullScanAnalyzer``.
        - Maintains **no persistent cross-query caches** so Stage 7 comparative
          benchmarks reflect true per-query index-traversal costs.
        - Reuses shared pure scenario calculations from ``scenarios.py``.

    Expected Complexity (standard Python dict/set hashing):
        - Initialization: ``O(1)`` time and ``O(1)`` extra persistent space
          (stores only a reference to the prebuilt ``AssortmentGraph``).
        - Exposed household discovery for removal set ``R``:
          expected ``O(|R| + sum_{p in R} d_P(p))`` via product-to-household union.
        - Per-household removed-product identification:
          expected ``O(min(|R|, d_H(h)))`` per exposed household ``h in E(R)``.
        - Candidate substitute identification (grouped once per distinct valid
          affected category ``c in C_L(R_h)``, iterating the smaller set):
          expected ``O(sum_{h in E(R)} sum_{c in C_L(R_h)} min(d_H(h), |C_L(c)|))``
          plus ``O(sum_{h in E(R)} sum_{p in R_h} |S_L(h, p; R)|)`` output dict
          materialization.
        - Scenario risk calculation & aggregation:
          ``O(sum_{h in E(R)} (|R_h| * |Sigma|))`` plus ``O(|E(R)| log |E(R)|)``
          deterministic household sorting for output construction.
        - Temporary query memory: output-proportional
          ``O(|R| + |E(R)| + sum_{h in E(R)} (|R_h| + sum_{p in R_h} |S_L(h, p; R)| + |Sigma|))``.
    """

    __slots__ = ("_graph",)

    def __init__(self, graph: AssortmentGraph) -> None:
        if not isinstance(graph, AssortmentGraph):
            raise TypeError(
                f"graph must be an AssortmentGraph instance, got {type(graph).__name__}."
            )
        self._graph = graph

    @property
    def graph(self) -> AssortmentGraph:
        """Underlying weighted bipartite graph."""
        return self._graph

    def _validate_removal_ids(self, removal_ids: Iterable[int]) -> frozenset[int]:
        """Validate all product IDs against graph catalog and deduplicate into frozenset."""
        dedup: set[int] = set()
        unknown: list[int] = []
        for raw_pid in removal_ids:
            if isinstance(raw_pid, bool) or not isinstance(raw_pid, int):
                raise TypeError(
                    f"removal_ids must contain int product IDs (not bool), got {type(raw_pid).__name__}."
                )
            if not self._graph.has_product(raw_pid):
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
        """Evaluate single- or multi-product removal using graph adjacency & category indexes.

        Args:
            removal_ids: Iterable of catalog product IDs (duplicates deduplicated;
                empty iterable returns a valid empty ``RemovalAnalysisResult``).
            granularity: Hierarchical category granularity (``"sub_commodity"`` or
                ``"commodity"``).
            scenarios: Non-empty sequence of ``SubstitutionScenario`` definitions
                (defaults to ``default_scenarios()`` when ``None``).

        Raises:
            ValueError: If ``granularity`` or ``scenarios`` is invalid.
            KeyError: If any ID in ``removal_ids`` is absent from the product catalog.
            TypeError: If any ID in ``removal_ids`` is not a Python ``int`` (or is ``bool``).
        """
        if granularity not in VALID_GRANULARITIES:
            raise ValueError(
                f"granularity must be one of {VALID_GRANULARITIES}, got {granularity!r}."
            )
        scen_tuple = validate_scenarios(scenarios)
        removed_set = self._validate_removal_ids(removal_ids)

        graph = self._graph
        total_households = graph.household_count

        if len(removed_set) == 0 or total_households == 0:
            return build_removal_analysis_result(
                removed_product_ids=removed_set,
                granularity=granularity,
                total_households_in_graph=total_households,
                scenarios=scen_tuple,
                household_exposures={},
            )

        # ------------------------------------------------------------------
        # 1. Identify deduplicated exposed households via product-to-household index
        # ------------------------------------------------------------------
        if len(removed_set) == 1:
            single_pid = next(iter(removed_set))
            exposed_hh_iter = graph.get_product_households(single_pid).keys()
            if len(exposed_hh_iter) == 0:
                return build_removal_analysis_result(
                    removed_product_ids=removed_set,
                    granularity=granularity,
                    total_households_in_graph=total_households,
                    scenarios=scen_tuple,
                    household_exposures={},
                )
            sorted_exposed_hh = sorted(exposed_hh_iter)
        else:
            exposed_hh: set[int] = set()
            for pid in removed_set:
                exposed_hh.update(graph.get_product_households(pid).keys())
            if not exposed_hh:
                return build_removal_analysis_result(
                    removed_product_ids=removed_set,
                    granularity=granularity,
                    total_households_in_graph=total_households,
                    scenarios=scen_tuple,
                    household_exposures={},
                )
            sorted_exposed_hh = sorted(exposed_hh)

        # ------------------------------------------------------------------
        # 2. Query-local category lookup for removed products: O(|R|)
        # ------------------------------------------------------------------
        cat_of_removed: dict[int, tuple[str, ...] | None] = {
            pid: graph.get_product_category_key(pid, granularity) for pid in removed_set
        }
        cat_products_local: dict[tuple[str, ...], frozenset[int]] = {}
        for cat_key in cat_of_removed.values():
            if cat_key is not None and cat_key not in cat_products_local:
                cat_products_local[cat_key] = graph.get_category_products(cat_key, granularity)

        # ------------------------------------------------------------------
        # 3. Per-exposed-household substitute intersection & scenario scoring
        # ------------------------------------------------------------------
        household_exposures: dict[int, HouseholdExposure] = {}
        n_removed = len(removed_set)

        for h in sorted_exposed_hh:
            h_edges = graph.get_household_products(h)
            n_h_edges = len(h_edges)

            # Identify R_h = R ∩ N_H(h) by iterating over the smaller collection
            if n_removed <= n_h_edges:
                h_removed_pids = [pid for pid in removed_set if pid in h_edges]
            else:
                h_removed_pids = [pid for pid in h_edges if pid in removed_set]

            h_rem_weights: dict[int, int] = {}
            h_rem_sales: dict[int, float] = {}
            distinct_valid_cats: set[tuple[str, ...]] = set()
            for pid in h_removed_pids:
                edge = h_edges[pid]
                h_rem_weights[pid] = edge.basket_count
                h_rem_sales[pid] = edge.sales_value
                cat_key = cat_of_removed[pid]
                if cat_key is not None:
                    distinct_valid_cats.add(cat_key)

            # Intersect each distinct valid affected category ONCE per household,
            # iterating over min(|C_L(c)|, d_H(h)) and excluding all items in R.
            subs_by_cat: dict[tuple[str, ...], dict[int, int]] = {}
            sub_sum_by_cat: dict[tuple[str, ...], int] = {}

            for cat_key in distinct_valid_cats:
                cat_prods = cat_products_local[cat_key]
                subs_c: dict[int, int] = {}
                if len(cat_prods) <= n_h_edges:
                    for q in cat_prods:
                        if q not in removed_set:
                            q_edge = h_edges.get(q)
                            if q_edge is not None:
                                subs_c[q] = q_edge.basket_count
                else:
                    for q, q_edge in h_edges.items():
                        if q not in removed_set and q in cat_prods:
                            subs_c[q] = q_edge.basket_count
                subs_by_cat[cat_key] = subs_c
                sub_sum_by_cat[cat_key] = sum(subs_c.values())

            cand_by_prod: dict[int, dict[int, int]] = {}
            sub_weight_by_prod: dict[int, int] = {}
            for pid in h_removed_pids:
                cat_key = cat_of_removed[pid]
                if cat_key is None:
                    cand_by_prod[pid] = {}
                    sub_weight_by_prod[pid] = 0
                else:
                    cand_by_prod[pid] = dict(subs_by_cat[cat_key])
                    sub_weight_by_prod[pid] = sub_sum_by_cat[cat_key]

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
                total_purchase_incidences=graph.household_purchase_incidences(h),
                total_sales_value=graph.household_sales_total(h),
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
