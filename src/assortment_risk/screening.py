"""Efficient product screening and ranking module using AssortmentGraph aggregates.

Supports low-selling product identification, department/category filtering,
exposure-vs-sales rank comparison, and exact single-product unbuffered household
counting via a single O(|E| + |P|) household-category membership pass rather
than executing 92,353 separate full removal queries.

No arbitrary composite ranking weights are used; all metrics are transparent,
reproducible descriptive statistics or explicitly labeled single-product
exposure indicators.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np

from assortment_risk.graph import AssortmentGraph
from assortment_risk.models import VALID_GRANULARITIES


VALID_ACTIVITY_STATUSES: tuple[str, str, str] = (
    "active_positive_sales",
    "active_zero_sales",
    "zero_degree_catalog",
)

VALID_SORT_FIELDS: tuple[str, ...] = (
    "total_sales_value",
    "total_purchase_incidences",
    "purchasing_household_count",
    "repeat_household_count",
    "repeat_household_share",
    "unbuffered_household_count",
    "unbuffered_household_share",
    "rank_gap_exposure_minus_sales",
    "product_id",
)


@dataclass(frozen=True, slots=True)
class ProductScreeningEntry:
    """Transparent product-level screening profile derived from AssortmentGraph.

    Invariants:
        - ``activity_status`` explicitly distinguishes active SKUs with positive
          sales (``"active_positive_sales"``), active promotional-only SKUs with
          zero sales (``"active_zero_sales"``), and unpurchased catalog SKUs
          (``"zero_degree_catalog"``).
        - ``repeat_household_share`` is in ``[0.0, 1.0]`` (``0.0`` if degree 0).
        - ``unbuffered_household_count`` (when computed) equals the exact count of
          purchasing households that have zero remaining same-category historical
          alternatives under single-product removal of ``product_id``.
        - ``sales_rank`` and ``exposure_rank`` use standard competition ranking
          (1 = highest; ties share rank) over active products in the screening scope;
          ``rank_gap_exposure_minus_sales = sales_rank - exposure_rank`` (positive
          values indicate higher household-exposure rank than dollar-sales rank).
    """

    product_id: int
    department: str | None
    commodity: str | None
    sub_commodity: str | None
    brand: str | None
    size: str | None
    activity_status: str
    purchasing_household_count: int
    repeat_household_count: int
    repeat_household_share: float
    total_purchase_incidences: int
    total_sales_value: float
    unbuffered_household_count: int | None
    unbuffered_household_share: float | None
    sales_rank: int | None
    exposure_rank: int | None
    rank_gap_exposure_minus_sales: int | None

    def __post_init__(self) -> None:
        if self.activity_status not in VALID_ACTIVITY_STATUSES:
            raise ValueError(
                f"activity_status must be one of {VALID_ACTIVITY_STATUSES}, "
                f"got {self.activity_status!r}."
            )
        if not (0.0 <= self.repeat_household_share <= 1.0):
            raise ValueError(
                f"repeat_household_share must be in [0, 1], got {self.repeat_household_share}."
            )
        if self.unbuffered_household_count is not None:
            if not (0 <= self.unbuffered_household_count <= self.purchasing_household_count):
                raise ValueError(
                    f"unbuffered_household_count ({self.unbuffered_household_count}) must be "
                    f"in [0, {self.purchasing_household_count}]."
                )


def _competition_ranks_desc(
    items: list[tuple[int, float | int]],
) -> dict[int, int]:
    """Compute standard competition ranks (1 = highest, ties share rank, next rank skips).

    Ties are broken deterministically only for iteration order; tied values receive
    the exact same integer rank.
    """
    ordered = sorted(items, key=lambda kv: (-kv[1], kv[0]))
    ranks: dict[int, int] = {}
    prev_val: float | int | None = None
    current_rank = 0
    for idx, (pid, val) in enumerate(ordered, start=1):
        if prev_val is None or val != prev_val:
            current_rank = idx
            prev_val = val
        ranks[pid] = current_rank
    return ranks


def compute_single_product_unbuffered_counts(
    graph: AssortmentGraph,
    granularity: str = "sub_commodity",
) -> dict[int, int]:
    """Compute exact single-product unbuffered household counts for all SKUs in O(|E| + |P|).

    For a single removed product ``p`` with composite category key ``c = c_L(p)``:
        - If ``c is None``, every purchasing household ``h in N_P(p)`` has no valid
          same-category peer and is unbuffered.
        - If ``c is not None``, household ``h in N_P(p)`` has no remaining same-category
          alternative iff ``h`` purchased **exactly 1** product in category ``c`` (namely ``p``).

    This single-pass household-category membership algorithm computes exact
    single-product unbuffered counts for all ``|P_cat|`` products simultaneously
    without executing ``|P_cat|`` separate removal queries.
    """
    if granularity not in VALID_GRANULARITIES:
        raise ValueError(
            f"granularity must be one of {VALID_GRANULARITIES}, got {granularity!r}."
        )

    prod_cat_key = {
        pid: graph.get_product_category_key(pid, granularity)
        for pid in graph.catalog_product_ids
    }
    unbuffered_counts: dict[int, int] = {pid: 0 for pid in graph.catalog_product_ids}

    for h in graph.household_ids:
        h_prods = graph.get_household_products(h)
        cat_counts: dict[tuple[str, ...], int] = {}
        for pid in h_prods:
            key = prod_cat_key[pid]
            if key is not None:
                cat_counts[key] = cat_counts.get(key, 0) + 1
        for pid in h_prods:
            key = prod_cat_key[pid]
            if key is None or cat_counts[key] == 1:
                unbuffered_counts[pid] += 1

    return unbuffered_counts


class ProductScreener:
    """Modular screening and ranking engine built over AssortmentGraph aggregates.

    Complexity:
        - Base screening (``include_unbuffered=False``): ``O(|P| log |P|)`` over
          precomputed ``ProductAggregateStats`` (no edge traversal).
        - Screening with single-product unbuffered counts (``include_unbuffered=True``):
          ``O(|E| + |P| log |P|)`` via a single household-category membership pass
          (replaces ``|P|`` separate removal queries).
    """

    __slots__ = ("_graph",)

    def __init__(self, graph: AssortmentGraph) -> None:
        if not isinstance(graph, AssortmentGraph):
            raise TypeError(
                f"graph must be an AssortmentGraph instance, got {type(graph).__name__}."
            )
        self._graph = graph

    def active_sales_quantile_threshold(
        self,
        quantile: float = 0.50,
        *,
        department: str | None = None,
        commodity: str | None = None,
        sub_commodity: str | None = None,
    ) -> float | None:
        """Return the empirical sales threshold at ``quantile`` over active SKUs in scope.

        Excludes zero-degree catalog products so unpurchased items do not distort
        the active-product sales distribution. Returns ``None`` if no active SKUs
        match the scope filters.
        """
        if isinstance(quantile, bool) or not isinstance(quantile, (int, float)):
            raise TypeError(f"quantile must be a float in (0, 1], got {type(quantile).__name__}.")
        q_val = float(quantile)
        if not math.isfinite(q_val) or not (0.0 < q_val <= 1.0):
            raise ValueError(f"quantile must be in (0.0, 1.0], got {quantile!r}.")

        sales_vals: list[float] = []
        for pid in self._graph.active_product_ids:
            rec = self._graph.get_product(pid)
            if department is not None and rec.department != department:
                continue
            if commodity is not None and rec.commodity != commodity:
                continue
            if sub_commodity is not None and rec.sub_commodity != sub_commodity:
                continue
            sales_vals.append(self._graph.get_product_stats(pid).total_sales_value)

        if not sales_vals:
            return None
        return float(np.quantile(np.asarray(sales_vals, dtype=np.float64), q_val))

    def screen_products(
        self,
        *,
        granularity: str = "sub_commodity",
        include_unbuffered: bool = True,
        include_zero_degree: bool = False,
        department: str | None = None,
        commodity: str | None = None,
        sub_commodity: str | None = None,
        low_sales_quantile: float | None = None,
        max_sales_value: float | None = None,
        min_households: int = 0,
        min_repeat_households: int = 0,
        sort_by: str = "purchasing_household_count",
        descending: bool = True,
        limit: int | None = None,
    ) -> tuple[list[ProductScreeningEntry], dict[str, Any]]:
        """Filter, rank, and return transparent product-level screening profiles.

        Ranks (``sales_rank`` and ``exposure_rank``) are always computed over all
        active products matching the taxonomic scope (``department``, ``commodity``,
        ``sub_commodity``) **before** applying low-sales/exposure thresholds, so
        exposure-vs-sales rank gaps reflect each SKU's standing in the broader
        active assortment. Ties in sort order are broken deterministically by
        ascending ``product_id``.

        Returns:
            Tuple ``(entries, metadata)`` where ``metadata`` documents the exact
            scope counts, active sales quantile threshold (if used), and tie rules.
        """
        if granularity not in VALID_GRANULARITIES:
            raise ValueError(
                f"granularity must be one of {VALID_GRANULARITIES}, got {granularity!r}."
            )
        if sort_by not in VALID_SORT_FIELDS:
            raise ValueError(
                f"sort_by must be one of {VALID_SORT_FIELDS}, got {sort_by!r}."
            )
        if not include_unbuffered and sort_by in (
            "unbuffered_household_count",
            "unbuffered_household_share",
        ):
            raise ValueError(
                f"sort_by={sort_by!r} requires include_unbuffered=True."
            )
        if min_households < 0 or min_repeat_households < 0:
            raise ValueError("min_households and min_repeat_households must be >= 0.")
        if limit is not None and limit < 0:
            raise ValueError(f"limit must be >= 0 or None, got {limit}.")

        unbuffered_map = (
            compute_single_product_unbuffered_counts(self._graph, granularity=granularity)
            if include_unbuffered
            else None
        )

        # 1. Gather scope-matching catalog products and separate active vs. zero-degree
        scope_active_pids: list[int] = []
        scope_zero_degree_pids: list[int] = []
        active_pos_sales_count = 0
        active_zero_sales_count = 0

        for pid in self._graph.catalog_product_ids:
            rec = self._graph.get_product(pid)
            if department is not None and rec.department != department:
                continue
            if commodity is not None and rec.commodity != commodity:
                continue
            if sub_commodity is not None and rec.sub_commodity != sub_commodity:
                continue
            stats = self._graph.get_product_stats(pid)
            if stats.purchasing_household_count == 0:
                scope_zero_degree_pids.append(pid)
            else:
                scope_active_pids.append(pid)
                if stats.total_sales_value > 0.0:
                    active_pos_sales_count += 1
                else:
                    active_zero_sales_count += 1

        # 2. Compute competition ranks over active SKUs in taxonomic scope
        sales_ranks = _competition_ranks_desc(
            [(pid, self._graph.get_product_stats(pid).total_sales_value) for pid in scope_active_pids]
        )
        exposure_ranks = _competition_ranks_desc(
            [
                (pid, self._graph.get_product_stats(pid).purchasing_household_count)
                for pid in scope_active_pids
            ]
        )

        # 3. Compute low-sales threshold if requested (on active SKUs only; ties <= cutoff included)
        quantile_cutoff_value: float | None = None
        if low_sales_quantile is not None:
            quantile_cutoff_value = self.active_sales_quantile_threshold(
                low_sales_quantile,
                department=department,
                commodity=commodity,
                sub_commodity=sub_commodity,
            )

        effective_max_sales: float | None = max_sales_value
        if quantile_cutoff_value is not None:
            effective_max_sales = (
                quantile_cutoff_value
                if effective_max_sales is None
                else min(effective_max_sales, quantile_cutoff_value)
            )

        # 4. Build filtered ProductScreeningEntry list
        candidate_pids = (
            scope_active_pids + scope_zero_degree_pids
            if include_zero_degree
            else scope_active_pids
        )
        entries: list[ProductScreeningEntry] = []

        for pid in candidate_pids:
            rec = self._graph.get_product(pid)
            stats = self._graph.get_product_stats(pid)
            d_p = stats.purchasing_household_count

            if d_p < min_households:
                continue
            if stats.repeat_household_count < min_repeat_households:
                continue
            if effective_max_sales is not None and stats.total_sales_value > effective_max_sales:
                continue

            if d_p == 0:
                status = "zero_degree_catalog"
                rep_share = 0.0
                s_rank = None
                e_rank = None
                rank_gap = None
            else:
                status = "active_positive_sales" if stats.total_sales_value > 0.0 else "active_zero_sales"
                rep_share = stats.repeat_household_count / d_p
                s_rank = sales_ranks[pid]
                e_rank = exposure_ranks[pid]
                rank_gap = s_rank - e_rank

            unbuf_cnt = unbuffered_map[pid] if unbuffered_map is not None else None
            unbuf_share = (
                (unbuf_cnt / d_p if d_p > 0 else 0.0) if unbuf_cnt is not None else None
            )

            entries.append(
                ProductScreeningEntry(
                    product_id=pid,
                    department=rec.department,
                    commodity=rec.commodity,
                    sub_commodity=rec.sub_commodity,
                    brand=rec.brand,
                    size=rec.size,
                    activity_status=status,
                    purchasing_household_count=d_p,
                    repeat_household_count=stats.repeat_household_count,
                    repeat_household_share=rep_share,
                    total_purchase_incidences=stats.total_purchase_incidences,
                    total_sales_value=stats.total_sales_value,
                    unbuffered_household_count=unbuf_cnt,
                    unbuffered_household_share=unbuf_share,
                    sales_rank=s_rank,
                    exposure_rank=e_rank,
                    rank_gap_exposure_minus_sales=rank_gap,
                )
            )

        # 5. Deterministic sorting (None values always placed last; ties broken by ascending product_id)
        def _sort_key(entry: ProductScreeningEntry) -> tuple[int, float | int, int]:
            val = getattr(entry, sort_by)
            if val is None:
                return (1, 0, entry.product_id)
            primary = -val if descending else val
            return (0, primary, entry.product_id)

        entries.sort(key=_sort_key)
        total_matched = len(entries)
        if limit is not None:
            entries = entries[:limit]

        metadata: dict[str, Any] = {
            "granularity": granularity,
            "scope_active_products": len(scope_active_pids),
            "scope_active_positive_sales_products": active_pos_sales_count,
            "scope_active_zero_sales_products": active_zero_sales_count,
            "scope_zero_degree_catalog_products": len(scope_zero_degree_pids),
            "include_zero_degree": include_zero_degree,
            "low_sales_quantile": low_sales_quantile,
            "quantile_sales_threshold": (
                round(quantile_cutoff_value, 4) if quantile_cutoff_value is not None else None
            ),
            "effective_max_sales": (
                round(effective_max_sales, 4) if effective_max_sales is not None else None
            ),
            "matched_products_before_limit": total_matched,
            "returned_products": len(entries),
            "sort_by": sort_by,
            "descending": descending,
            "tie_breaking_rule": "Standard competition ranking for ranks; ties in sort order broken by ascending product_id.",
        }
        return entries, metadata
