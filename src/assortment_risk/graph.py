"""Weighted household-product bipartite graph with bidirectional adjacency indexes.

Implements the core Stage 4 data structure specified in SPEC.md using native
Python dictionaries, sets, frozensets, and read-only MappingProxyType views
without external graph libraries or dense adjacency matrices.
"""

from __future__ import annotations

from collections.abc import KeysView, Mapping
from dataclasses import dataclass
import math
from types import MappingProxyType

from assortment_risk.ingestion import CleanedDataset
from assortment_risk.models import (
    VALID_GRANULARITIES,
    EdgeStats,
    ProductRecord,
)


_EMPTY_EDGE_MAP: Mapping[int, EdgeStats] = MappingProxyType({})
_EMPTY_PRODUCT_SET: frozenset[int] = frozenset()
_RECONCILIATION_TOL: float = 1e-3


@dataclass(frozen=True, slots=True)
class ProductAggregateStats:
    """Precomputed product-level aggregate metrics derived from bipartite graph edges.

    Invariants:
        - ``product_id`` is a positive int (not bool).
        - ``purchasing_household_count`` >= 0 equals the product's vertex degree ``d_P(p)``.
        - ``0 <= repeat_household_count <= purchasing_household_count``.
        - ``total_purchase_incidences >= purchasing_household_count``.
        - ``total_sales_value`` is finite and >= 0.0.
        - When ``purchasing_household_count == 0`` (zero-degree catalog product),
          all other aggregate counts and sales equal 0 / 0.0.
    """

    product_id: int
    purchasing_household_count: int
    repeat_household_count: int
    total_purchase_incidences: int
    total_sales_value: float

    def __post_init__(self) -> None:
        if isinstance(self.product_id, bool) or not isinstance(self.product_id, int) or self.product_id <= 0:
            raise ValueError(f"product_id must be a positive int, got {self.product_id!r}.")
        for name in (
            "purchasing_household_count",
            "repeat_household_count",
            "total_purchase_incidences",
        ):
            val = getattr(self, name)
            if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                raise ValueError(f"{name} must be a non-negative int, got {val!r}.")
        if isinstance(self.total_sales_value, bool) or not isinstance(
            self.total_sales_value, (int, float)
        ):
            raise TypeError(
                f"total_sales_value must be a real number, got {type(self.total_sales_value).__name__}."
            )
        sales = float(self.total_sales_value)
        if not math.isfinite(sales) or sales < 0.0:
            raise ValueError(f"total_sales_value must be finite and >= 0.0, got {sales!r}.")
        object.__setattr__(self, "total_sales_value", sales)

        if self.repeat_household_count > self.purchasing_household_count:
            raise ValueError(
                f"repeat_household_count ({self.repeat_household_count}) cannot exceed "
                f"purchasing_household_count ({self.purchasing_household_count})."
            )
        if self.total_purchase_incidences < self.purchasing_household_count:
            raise ValueError(
                f"total_purchase_incidences ({self.total_purchase_incidences}) cannot be less than "
                f"purchasing_household_count ({self.purchasing_household_count})."
            )
        if self.purchasing_household_count == 0 and (
            self.total_purchase_incidences != 0 or self.total_sales_value != 0.0
        ):
            raise ValueError(
                "Zero-degree product must have 0 purchase incidences and 0.0 sales value."
            )


class AssortmentGraph:
    """Weighted household-product bipartite graph with bidirectional adjacency indexes.

    Represents historical retail purchases as a sparse weighted bipartite graph
    ``G = (H, P_cat, E, w, v)`` where:
        - ``H`` is the set of households with >= 1 valid purchase.
        - ``P_cat`` is the complete normalized product catalog (including zero-degree SKUs).
        - ``E`` is the set of unique ``(household_key, product_id)`` purchase edges.
        - Each edge stores an immutable ``EdgeStats(basket_count, sales_value)`` shared
          by reference across both adjacency indexes to avoid duplicate edge objects.

    Class Invariants:
        1. Every edge connects a valid household ``h in H`` and catalog product ``p in P_cat``.
        2. Every edge has ``basket_count >= 1`` (distinct baskets) and finite ``sales_value >= 0.0``.
        3. Bidirectional symmetry: ``(h, p)`` is in ``_household_to_products`` iff ``(p, h)``
           is in ``_product_to_households``, referencing identical ``EdgeStats``.
        4. Every catalog product ``p in P_cat`` is queryable, including zero-degree products.
        5. Household incidence/sales totals and ``ProductAggregateStats`` reconcile exactly
           with the underlying edge set ``E``.
        6. Hierarchical category inverted indexes agree exactly with
           ``ProductRecord.category_key(granularity)``; ``None`` keys are never indexed.
        7. Public query methods return read-only views (``MappingProxyType``, ``KeysView``,
           ``frozenset``) in O(1) time without copying large dictionaries or exposing mutable
           internal state.

    Expected Complexity (standard Python dict/set hashing):
        - Construction from ``CleanedDataset``: expected ``O(|T| + |P|)`` time with no sorting;
          temporary aggregation memory ``O(|E| + |T_repeat|) <= O(|T|)`` (released after build).
        - Persistent memory: ``O(|H| + |P| + |E|)`` (no transaction-level copy retained).
        - Point/neighborhood index lookups: expected ``O(1)`` to obtain read-only views;
          enumerating neighbors costs ``O(d_H(h))`` or ``O(d_P(p))`` respectively.
    """

    __slots__ = (
        "_product_catalog",
        "_product_catalog_view",
        "_household_to_products",
        "_household_to_products_views",
        "_product_to_households",
        "_product_to_households_views",
        "_category_to_products",
        "_household_incidence_totals",
        "_household_sales_totals",
        "_product_stats",
        "_edge_count",
        "_total_purchase_incidences",
        "_total_sales_value",
    )

    def __init__(
        self,
        *,
        product_catalog: Mapping[int, ProductRecord],
        household_to_products: dict[int, dict[int, EdgeStats]],
        product_to_households: dict[int, dict[int, EdgeStats]],
        category_to_products: dict[str, dict[tuple[str, ...], frozenset[int]]],
        household_incidence_totals: dict[int, int],
        household_sales_totals: dict[int, float],
        product_stats: dict[int, ProductAggregateStats],
        edge_count: int,
        total_purchase_incidences: int,
        total_sales_value: float,
    ) -> None:
        self._product_catalog: dict[int, ProductRecord] = dict(product_catalog)
        self._product_catalog_view: Mapping[int, ProductRecord] = MappingProxyType(
            self._product_catalog
        )
        self._household_to_products = household_to_products
        self._household_to_products_views: dict[int, Mapping[int, EdgeStats]] = {
            h: MappingProxyType(edges) for h, edges in household_to_products.items()
        }
        self._product_to_households = product_to_households
        self._product_to_households_views: dict[int, Mapping[int, EdgeStats]] = {
            p: MappingProxyType(edges) for p, edges in product_to_households.items()
        }
        self._category_to_products = category_to_products
        self._household_incidence_totals = household_incidence_totals
        self._household_sales_totals = household_sales_totals
        self._product_stats = product_stats
        self._edge_count = edge_count
        self._total_purchase_incidences = total_purchase_incidences
        self._total_sales_value = total_sales_value

    @classmethod
    def from_cleaned_dataset(cls, dataset: CleanedDataset) -> AssortmentGraph:
        """Build an AssortmentGraph in expected O(|T| + |P|) time from a CleanedDataset.

        Edge weights count distinct ``BASKET_ID`` values per ``(household_key, PRODUCT_ID)``
        and sum ``SALES_VALUE`` across all cleaned rows for that pair. To reduce temporary
        allocation overhead on sparse graphs, single-basket edges store a scalar ``int``
        basket ID during aggregation and only promote to a ``set[int]`` when a second
        distinct basket is observed.
        """
        catalog = dict(dataset.product_catalog)
        tx = dataset.transactions

        # ------------------------------------------------------------------
        # 1. Single linear pass over cleaned transactions: O(|T|) expected
        # ------------------------------------------------------------------
        edge_baskets: dict[tuple[int, int], int | set[int]] = {}
        edge_sales: dict[tuple[int, int], float] = {}

        if len(tx) > 0:
            hh_col = tx["household_key"].tolist()
            basket_col = tx["BASKET_ID"].tolist()
            prod_col = tx["PRODUCT_ID"].tolist()
            sales_col = tx["SALES_VALUE"].tolist()

            for h, b, p, s in zip(hh_col, basket_col, prod_col, sales_col):
                if p not in catalog:
                    raise ValueError(
                        f"Transaction references PRODUCT_ID {p} missing from product_catalog."
                    )
                key = (h, p)
                prev = edge_baskets.get(key)
                if prev is None:
                    edge_baskets[key] = b
                    edge_sales[key] = s
                else:
                    edge_sales[key] += s
                    if isinstance(prev, int):
                        if b != prev:
                            edge_baskets[key] = {prev, b}
                    else:
                        prev.add(b)

        # ------------------------------------------------------------------
        # 2. Populate symmetric bidirectional adjacency indexes: O(|E|)
        # ------------------------------------------------------------------
        household_to_products: dict[int, dict[int, EdgeStats]] = {}
        product_to_households: dict[int, dict[int, EdgeStats]] = {}
        household_incidence_totals: dict[int, int] = {}
        household_sales_totals: dict[int, float] = {}

        prod_hh_counts: dict[int, int] = {}
        prod_repeat_counts: dict[int, int] = {}
        prod_inc_totals: dict[int, int] = {}
        prod_sales_totals: dict[int, float] = {}

        total_incidences = 0
        total_sales = 0.0

        for (h, p), basket_holder in edge_baskets.items():
            b_count = 1 if isinstance(basket_holder, int) else len(basket_holder)
            s_val = edge_sales[(h, p)]
            edge = EdgeStats(basket_count=b_count, sales_value=s_val)

            h_map = household_to_products.get(h)
            if h_map is None:
                household_to_products[h] = {p: edge}
                household_incidence_totals[h] = b_count
                household_sales_totals[h] = s_val
            else:
                h_map[p] = edge
                household_incidence_totals[h] += b_count
                household_sales_totals[h] += s_val

            p_map = product_to_households.get(p)
            if p_map is None:
                product_to_households[p] = {h: edge}
                prod_hh_counts[p] = 1
                prod_repeat_counts[p] = 1 if b_count >= 2 else 0
                prod_inc_totals[p] = b_count
                prod_sales_totals[p] = s_val
            else:
                p_map[h] = edge
                prod_hh_counts[p] += 1
                if b_count >= 2:
                    prod_repeat_counts[p] += 1
                prod_inc_totals[p] += b_count
                prod_sales_totals[p] += s_val

            total_incidences += b_count
            total_sales += s_val

        edge_count = len(edge_baskets)
        # Explicitly release temporary aggregation containers before building catalog indexes
        del edge_baskets
        del edge_sales

        # ------------------------------------------------------------------
        # 3. Build product aggregates & hierarchical category indexes: O(|P|)
        # ------------------------------------------------------------------
        category_builders: dict[str, dict[tuple[str, ...], set[int]]] = {
            granularity: {} for granularity in VALID_GRANULARITIES
        }
        product_stats: dict[int, ProductAggregateStats] = {}

        for pid, record in catalog.items():
            product_stats[pid] = ProductAggregateStats(
                product_id=pid,
                purchasing_household_count=prod_hh_counts.get(pid, 0),
                repeat_household_count=prod_repeat_counts.get(pid, 0),
                total_purchase_incidences=prod_inc_totals.get(pid, 0),
                total_sales_value=prod_sales_totals.get(pid, 0.0),
            )
            for granularity in VALID_GRANULARITIES:
                cat_key = record.category_key(granularity)
                if cat_key is not None:
                    bucket = category_builders[granularity].get(cat_key)
                    if bucket is None:
                        category_builders[granularity][cat_key] = {pid}
                    else:
                        bucket.add(pid)

        category_to_products: dict[str, dict[tuple[str, ...], frozenset[int]]] = {
            granularity: {k: frozenset(pids) for k, pids in mapping.items()}
            for granularity, mapping in category_builders.items()
        }

        return cls(
            product_catalog=catalog,
            household_to_products=household_to_products,
            product_to_households=product_to_households,
            category_to_products=category_to_products,
            household_incidence_totals=household_incidence_totals,
            household_sales_totals=household_sales_totals,
            product_stats=product_stats,
            edge_count=edge_count,
            total_purchase_incidences=total_incidences,
            total_sales_value=total_sales,
        )

    # ------------------------------------------------------------------
    # Graph-level summary properties (all O(1))
    # ------------------------------------------------------------------

    @property
    def product_catalog(self) -> Mapping[int, ProductRecord]:
        """Read-only view of the complete normalized product catalog."""
        return self._product_catalog_view

    @property
    def household_ids(self) -> KeysView[int]:
        """Read-only set-like view of all household vertex IDs."""
        return self._household_to_products.keys()

    @property
    def catalog_product_ids(self) -> KeysView[int]:
        """Read-only set-like view of all catalog product vertex IDs (including degree 0)."""
        return self._product_catalog.keys()

    @property
    def active_product_ids(self) -> KeysView[int]:
        """Read-only set-like view of product vertex IDs with >= 1 purchasing household."""
        return self._product_to_households.keys()

    @property
    def household_count(self) -> int:
        """Number of household vertices |H|."""
        return len(self._household_to_products)

    @property
    def catalog_product_count(self) -> int:
        """Number of catalog product vertices |P_cat|."""
        return len(self._product_catalog)

    @property
    def active_product_count(self) -> int:
        """Number of purchased product vertices |P_act| (degree >= 1)."""
        return len(self._product_to_households)

    @property
    def zero_degree_product_count(self) -> int:
        """Number of catalog products with zero purchasing households."""
        return len(self._product_catalog) - len(self._product_to_households)

    @property
    def edge_count(self) -> int:
        """Number of unique household-product edges |E|."""
        return self._edge_count

    @property
    def total_purchase_incidences(self) -> int:
        """Sum of distinct-basket edge weights w(h, p) across all edges in E."""
        return self._total_purchase_incidences

    @property
    def total_sales_value(self) -> float:
        """Sum of historical sales values v(h, p) across all edges in E."""
        return self._total_sales_value

    @property
    def density_active(self) -> float:
        """Bipartite edge density |E| / (|H| * |P_act|), or 0.0 if empty."""
        denom = self.household_count * self.active_product_count
        return self._edge_count / denom if denom > 0 else 0.0

    @property
    def density_catalog(self) -> float:
        """Bipartite edge density |E| / (|H| * |P_cat|), or 0.0 if empty."""
        denom = self.household_count * self.catalog_product_count
        return self._edge_count / denom if denom > 0 else 0.0

    # ------------------------------------------------------------------
    # Vertex, edge, and category query primitives (O(1) expected lookup)
    # ------------------------------------------------------------------

    def has_household(self, household_key: int) -> bool:
        """Return True iff household_key is a vertex in H."""
        if isinstance(household_key, bool) or not isinstance(household_key, int):
            return False
        return household_key in self._household_to_products

    def has_product(self, product_id: int) -> bool:
        """Return True iff product_id exists in the complete product catalog P_cat."""
        if isinstance(product_id, bool) or not isinstance(product_id, int):
            return False
        return product_id in self._product_catalog

    def _require_household(self, household_key: int) -> int:
        if isinstance(household_key, bool) or not isinstance(household_key, int):
            raise KeyError(f"Unknown household_key: {household_key!r}")
        if household_key not in self._household_to_products:
            raise KeyError(f"Unknown household_key: {household_key}")
        return household_key

    def _require_product(self, product_id: int) -> int:
        if isinstance(product_id, bool) or not isinstance(product_id, int):
            raise KeyError(f"Unknown product_id: {product_id!r}")
        if product_id not in self._product_catalog:
            raise KeyError(f"Unknown product_id: {product_id}")
        return product_id

    @staticmethod
    def _validate_granularity(granularity: str) -> str:
        if granularity not in VALID_GRANULARITIES:
            raise ValueError(
                f"granularity must be one of {VALID_GRANULARITIES}, got {granularity!r}."
            )
        return granularity

    def get_product(self, product_id: int) -> ProductRecord:
        """Return the catalog ProductRecord for product_id (raises KeyError if unknown)."""
        pid = self._require_product(product_id)
        return self._product_catalog[pid]

    def get_household_products(self, household_key: int) -> Mapping[int, EdgeStats]:
        """Return a read-only mapping {product_id: EdgeStats} for household_key in O(1)."""
        hh = self._require_household(household_key)
        return self._household_to_products_views[hh]

    def get_product_households(self, product_id: int) -> Mapping[int, EdgeStats]:
        """Return a read-only mapping {household_key: EdgeStats} for product_id in O(1).

        Valid zero-degree catalog products return an empty read-only mapping.
        Unknown product IDs raise ``KeyError``.
        """
        pid = self._require_product(product_id)
        return self._product_to_households_views.get(pid, _EMPTY_EDGE_MAP)

    def get_edge(self, household_key: int, product_id: int) -> EdgeStats | None:
        """Return EdgeStats for (household_key, product_id), or None if no edge exists.

        Raises ``KeyError`` if ``household_key`` is not in H or ``product_id`` is not in P_cat.
        """
        hh = self._require_household(household_key)
        pid = self._require_product(product_id)
        return self._household_to_products[hh].get(pid)

    def household_degree(self, household_key: int) -> int:
        """Return number of distinct products purchased by household_key (raises KeyError if unknown)."""
        hh = self._require_household(household_key)
        return len(self._household_to_products[hh])

    def product_degree(self, product_id: int) -> int:
        """Return number of distinct households purchasing product_id (0 for zero-degree SKUs)."""
        pid = self._require_product(product_id)
        p_map = self._product_to_households.get(pid)
        return len(p_map) if p_map is not None else 0

    def household_purchase_incidences(self, household_key: int) -> int:
        """Return precomputed total product-basket purchase incidences W_tot(h)."""
        hh = self._require_household(household_key)
        return self._household_incidence_totals[hh]

    def household_sales_total(self, household_key: int) -> float:
        """Return precomputed total historical sales value V_tot(h)."""
        hh = self._require_household(household_key)
        return self._household_sales_totals[hh]

    def get_product_stats(self, product_id: int) -> ProductAggregateStats:
        """Return precomputed ProductAggregateStats for product_id (all zeros if degree 0)."""
        pid = self._require_product(product_id)
        return self._product_stats[pid]

    def get_product_category_key(
        self, product_id: int, granularity: str = "sub_commodity"
    ) -> tuple[str, ...] | None:
        """Return the hierarchical composite category key for product_id, or None if missing."""
        pid = self._require_product(product_id)
        gran = self._validate_granularity(granularity)
        return self._product_catalog[pid].category_key(gran)

    def get_category_products(
        self,
        category_key: tuple[str, ...] | None,
        granularity: str = "sub_commodity",
    ) -> frozenset[int]:
        """Return immutable frozenset of catalog product IDs in category_key in O(1).

        Returns an empty ``frozenset`` when ``category_key is None`` (uncategorized
        items never match each other) or when ``category_key`` is absent from the index.
        Raises ``ValueError`` if ``granularity`` is invalid.
        """
        gran = self._validate_granularity(granularity)
        if category_key is None:
            return _EMPTY_PRODUCT_SET
        return self._category_to_products[gran].get(category_key, _EMPTY_PRODUCT_SET)

    def category_keys(self, granularity: str = "sub_commodity") -> KeysView[tuple[str, ...]]:
        """Return read-only view of all valid hierarchical composite category keys."""
        gran = self._validate_granularity(granularity)
        return self._category_to_products[gran].keys()

    def category_count(self, granularity: str = "sub_commodity") -> int:
        """Return number of distinct valid composite category keys at granularity."""
        gran = self._validate_granularity(granularity)
        return len(self._category_to_products[gran])

    # ------------------------------------------------------------------
    # Explicit invariant verification (O(|H| + |P| + |E|))
    # ------------------------------------------------------------------

    def verify_invariants(self) -> None:
        """Audit all structural, bidirectional, aggregate, and category invariants.

        Raises:
            AssertionError: If any documented graph invariant is violated.
        """
        # 1. Forward -> Reverse symmetry, shared EdgeStats agreement, and household totals
        forward_edges = 0
        forward_incidences = 0
        forward_sales = 0.0

        for h, p_map in self._household_to_products.items():
            assert len(p_map) > 0, f"Household {h} has empty adjacency dict."
            hh_inc = 0
            hh_sales = 0.0
            for p, edge in p_map.items():
                assert p in self._product_catalog, f"Edge product {p} not in catalog."
                rev_map = self._product_to_households.get(p)
                assert rev_map is not None and h in rev_map, (
                    f"Missing reverse adjacency entry for ({h}, {p})."
                )
                assert rev_map[h] == edge, (
                    f"EdgeStats mismatch across indexes for ({h}, {p}): "
                    f"{edge} != {rev_map[h]}."
                )
                hh_inc += edge.basket_count
                hh_sales += edge.sales_value
                forward_edges += 1
            assert self._household_incidence_totals[h] == hh_inc, (
                f"Household {h} incidence total mismatch: "
                f"{self._household_incidence_totals[h]} != {hh_inc}."
            )
            assert abs(self._household_sales_totals[h] - hh_sales) <= _RECONCILIATION_TOL, (
                f"Household {h} sales total mismatch: "
                f"{self._household_sales_totals[h]} != {hh_sales}."
            )
            forward_incidences += hh_inc
            forward_sales += hh_sales

        # 2. Reverse -> Forward completeness & product aggregate reconciliation
        reverse_edges = 0
        for p, h_map in self._product_to_households.items():
            assert p in self._product_catalog, f"Reverse product {p} not in catalog."
            assert len(h_map) > 0, f"Active product {p} has empty reverse adjacency dict."
            p_inc = 0
            p_rep = 0
            p_sales = 0.0
            for h, edge in h_map.items():
                assert h in self._household_to_products and p in self._household_to_products[h], (
                    f"Missing forward adjacency entry for ({h}, {p})."
                )
                p_inc += edge.basket_count
                if edge.basket_count >= 2:
                    p_rep += 1
                p_sales += edge.sales_value
                reverse_edges += 1
            stats = self._product_stats[p]
            assert stats.purchasing_household_count == len(h_map)
            assert stats.repeat_household_count == p_rep
            assert stats.total_purchase_incidences == p_inc
            assert abs(stats.total_sales_value - p_sales) <= _RECONCILIATION_TOL

        # Zero-degree catalog products must still have valid ProductAggregateStats
        assert len(self._product_stats) == len(self._product_catalog)
        for pid in self._product_catalog:
            if pid not in self._product_to_households:
                z_stats = self._product_stats[pid]
                assert z_stats.purchasing_household_count == 0
                assert z_stats.repeat_household_count == 0
                assert z_stats.total_purchase_incidences == 0
                assert z_stats.total_sales_value == 0.0

        assert forward_edges == reverse_edges == self._edge_count
        assert forward_incidences == self._total_purchase_incidences
        assert abs(forward_sales - self._total_sales_value) <= _RECONCILIATION_TOL

        # 3. Category inverted index exact consistency & absence of None keys
        for granularity in VALID_GRANULARITIES:
            expected_buckets: dict[tuple[str, ...], set[int]] = {}
            for pid, rec in self._product_catalog.items():
                key = rec.category_key(granularity)
                if key is not None:
                    expected_buckets.setdefault(key, set()).add(pid)
            actual_index = self._category_to_products[granularity]
            assert None not in actual_index, f"None key found in {granularity} index."
            assert set(actual_index.keys()) == set(expected_buckets.keys())
            for k, expected_pids in expected_buckets.items():
                assert actual_index[k] == frozenset(expected_pids)
