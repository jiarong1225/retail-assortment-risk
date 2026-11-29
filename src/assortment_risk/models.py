"""Core immutable domain models and contract invariants for assortment risk analysis.

All classes in this module represent validated domain concepts with explicit
invariants enforced at construction time so downstream analyzers, tests, and
user interfaces share a single unambiguous contract (SI 507 Section 2.2).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Mapping


VALID_GRANULARITIES: tuple[str, str] = ("sub_commodity", "commodity")
VALID_SCENARIO_MODES: tuple[str, str, str] = (
    "conservative",
    "binary_optimistic",
    "partial_substitution",
)
SENTINEL_CATEGORY_LABELS: frozenset[str] = frozenset(
    {
        "",
        "NO COMMODITY DESCRIPTION",
        "NO SUBCOMMODITY DESCRIPTION",
        "UNKNOWN",
        "NONE",
    }
)
_FLOAT_TOL: float = 1e-6
_BOUND_TOL: float = 1e-9


def _validate_positive_int(value: object, field_name: str) -> int:
    """Validate that value is a strictly positive Python int (rejecting bool)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field_name} must be an int (not bool), got {type(value).__name__}.")
    if value <= 0:
        raise ValueError(f"{field_name} must be > 0, got {value}.")
    return value


def _validate_nonnegative_int(value: object, field_name: str) -> int:
    """Validate that value is a non-negative Python int (rejecting bool)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field_name} must be an int (not bool), got {type(value).__name__}.")
    if value < 0:
        raise ValueError(f"{field_name} must be >= 0, got {value}.")
    return value


def _validate_finite_float(
    value: object,
    field_name: str,
    *,
    min_value: float | None = None,
    max_value: float | None = None,
) -> float:
    """Validate that value is a finite real number (rejecting bool, NaN, inf)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(
            f"{field_name} must be a real number (not bool), got {type(value).__name__}."
        )
    fval = float(value)
    if not math.isfinite(fval):
        raise ValueError(f"{field_name} must be finite, got {value!r}.")
    if min_value is not None and fval < min_value:
        raise ValueError(f"{field_name} must be >= {min_value}, got {fval}.")
    if max_value is not None and fval > max_value:
        raise ValueError(f"{field_name} must be <= {max_value}, got {fval}.")
    return fval


def _validate_optional_clean_label(
    value: object,
    field_name: str,
    *,
    forbid_sentinels: bool = False,
) -> str | None:
    """Validate that an optional string field is None or a stripped non-empty string."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be str or None, got {type(value).__name__}.")
    if value != value.strip() or value == "":
        raise ValueError(
            f"{field_name} must be None or a non-empty stripped string, got {value!r}."
        )
    if forbid_sentinels and value.upper() in SENTINEL_CATEGORY_LABELS:
        raise ValueError(
            f"{field_name} contains unnormalized sentinel label {value!r}; normalize to None."
        )
    return value


@dataclass(frozen=True, slots=True)
class ProductRecord:
    """Normalized product catalog entry.

    Invariants:
        - ``product_id`` is a positive int (not bool).
        - ``department``, ``commodity``, and ``sub_commodity`` are either ``None``
          or non-empty stripped strings that are not raw sentinel labels
          (``""``, ``"NO COMMODITY DESCRIPTION"``, ``"NO SUBCOMMODITY DESCRIPTION"``,
          ``"UNKNOWN"``, ``"NONE"``).
        - ``brand`` and ``size`` are either ``None`` or non-empty stripped strings.
        - ``category_key(granularity)`` returns a hierarchical composite tuple
          (``(department, commodity, sub_commodity)`` or ``(department, commodity)``)
          only when every required hierarchy level is non-``None``; otherwise ``None``.
    """

    product_id: int
    department: str | None
    commodity: str | None
    sub_commodity: str | None
    brand: str | None = None
    size: str | None = None

    def __post_init__(self) -> None:
        _validate_positive_int(self.product_id, "product_id")
        _validate_optional_clean_label(self.department, "department", forbid_sentinels=True)
        _validate_optional_clean_label(self.commodity, "commodity", forbid_sentinels=True)
        _validate_optional_clean_label(
            self.sub_commodity, "sub_commodity", forbid_sentinels=True
        )
        _validate_optional_clean_label(self.brand, "brand", forbid_sentinels=False)
        _validate_optional_clean_label(self.size, "size", forbid_sentinels=False)

    def category_key(self, granularity: str = "sub_commodity") -> tuple[str, ...] | None:
        """Return the hierarchical composite category key for candidate matching.

        Returns ``None`` if any required level in the hierarchy is missing so
        uncategorized products never form false substitute groups.
        """
        if granularity not in VALID_GRANULARITIES:
            raise ValueError(
                f"granularity must be one of {VALID_GRANULARITIES}, got {granularity!r}."
            )
        if granularity == "sub_commodity":
            if (
                self.department is None
                or self.commodity is None
                or self.sub_commodity is None
            ):
                return None
            return (self.department, self.commodity, self.sub_commodity)
        if self.department is None or self.commodity is None:
            return None
        return (self.department, self.commodity)


@dataclass(frozen=True, slots=True)
class EdgeStats:
    """Aggregated historical interaction weight on a household-product edge.

    Invariants:
        - ``basket_count`` is an int >= 1 representing distinct positive-quantity
          shopping baskets in which the household purchased the product.
        - ``sales_value`` is a finite float >= 0.0 representing summed net sales.
    """

    basket_count: int
    sales_value: float

    def __post_init__(self) -> None:
        _validate_positive_int(self.basket_count, "basket_count")
        sales = _validate_finite_float(self.sales_value, "sales_value", min_value=0.0)
        object.__setattr__(self, "sales_value", sales)

    def average_sales_per_basket(self) -> float:
        """Return average historical net sales value per purchasing basket."""
        return self.sales_value / self.basket_count


@dataclass(frozen=True, slots=True)
class SubstitutionScenario:
    """Explicit substitution modeling assumption for sensitivity analysis.

    Scenario scores represent assumption-driven sensitivity indicators within
    this modeling framework, not empirically identified churn probabilities.

    Invariants:
        - ``name`` is a non-empty stripped string.
        - ``mode`` is one of ``{"conservative", "binary_optimistic", "partial_substitution"}``.
        - ``gamma`` is a finite float in ``[0.0, 1.0]`` if and only if
          ``mode == "partial_substitution"``; for other modes ``gamma`` must be ``None``.
        - ``product_risk(w_rem, w_sub)`` always returns a value in ``[0.0, 1.0]``,
          returns ``1.0`` whenever ``w_sub == 0``, and satisfies
          ``binary_optimistic <= partial_substitution(gamma) <= conservative``.
    """

    name: str
    mode: str
    gamma: float | None = None
    description: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or self.name == "" or self.name != self.name.strip():
            raise ValueError(f"name must be a non-empty stripped string, got {self.name!r}.")
        if self.mode not in VALID_SCENARIO_MODES:
            raise ValueError(
                f"mode must be one of {VALID_SCENARIO_MODES}, got {self.mode!r}."
            )
        if not isinstance(self.description, str):
            raise TypeError(
                f"description must be a str, got {type(self.description).__name__}."
            )
        if self.mode == "partial_substitution":
            if self.gamma is None:
                raise ValueError("gamma must be provided when mode == 'partial_substitution'.")
            g = _validate_finite_float(self.gamma, "gamma", min_value=0.0, max_value=1.0)
            object.__setattr__(self, "gamma", g)
        else:
            if self.gamma is not None:
                raise ValueError(
                    f"gamma must be None when mode == {self.mode!r}, got {self.gamma!r}."
                )

    def product_risk(self, removed_weight: int, substitute_weight: int) -> float:
        """Compute assumed unmitigated risk in [0.0, 1.0] for one removed product.

        Args:
            removed_weight: Household's distinct-basket count w(h, p) >= 1.
            substitute_weight: Sum of distinct-basket counts across remaining
                same-category historical alternatives W_sub(h, p; R) >= 0.
        """
        w_rem = _validate_positive_int(removed_weight, "removed_weight")
        w_sub = _validate_nonnegative_int(substitute_weight, "substitute_weight")

        if self.mode == "conservative":
            return 1.0
        if self.mode == "binary_optimistic":
            return 1.0 if w_sub == 0 else 0.0
        # mode == "partial_substitution"
        assert self.gamma is not None
        alt_ratio = w_sub / (w_rem + w_sub)
        return 1.0 - self.gamma * alt_ratio

    @classmethod
    def conservative(cls, name: str = "Conservative (No Substitution)") -> SubstitutionScenario:
        """Create the upper-bound no-substitution scenario."""
        return cls(
            name=name,
            mode="conservative",
            gamma=None,
            description="Assumes no substitution away from removed products (risk = 1.0).",
        )

    @classmethod
    def binary_optimistic(
        cls, name: str = "Binary Optimistic (Any Historical Alternative)"
    ) -> SubstitutionScenario:
        """Create the lower-bound historical-alternative buffer scenario."""
        return cls(
            name=name,
            mode="binary_optimistic",
            gamma=None,
            description=(
                "Assumes zero risk for removed items with >=1 remaining historical "
                "same-category alternative and full risk otherwise."
            ),
        )

    @classmethod
    def partial_substitution(
        cls, gamma: float, name: str | None = None
    ) -> SubstitutionScenario:
        """Create a parametric partial-substitution scenario with gamma in [0, 1]."""
        g = _validate_finite_float(gamma, "gamma", min_value=0.0, max_value=1.0)
        label = name if name is not None else f"Partial Substitution (gamma={g:.2f})"
        return cls(
            name=label,
            mode="partial_substitution",
            gamma=g,
            description=(
                f"Assumes risk = 1 - {g:.2f} * b(h, p; R), weighted by historical "
                "alternative incidence share."
            ),
        )


@dataclass(frozen=True, slots=True)
class HouseholdExposure:
    """Observed exposure, historical candidate substitutes, and scenario risks for one household.

    Invariants:
        - ``household_key`` is a positive int.
        - ``removed_product_weights`` is non-empty; keys are positive product IDs and
          values are positive basket-incidence counts (>= 1).
        - ``removed_product_sales`` has the exact same product keys as
          ``removed_product_weights``, with finite non-negative sales values.
        - ``total_purchase_incidences`` >= ``sum(removed_product_weights.values())``.
        - ``total_sales_value`` is finite and >= ``sum(removed_product_sales.values()) - 1e-9``.
        - ``candidate_substitutes_by_product`` has the exact same outer keys as
          ``removed_product_weights``; every inner substitute ID is positive, maps
          to a positive basket count (>= 1), and is disjoint from
          ``removed_product_weights`` (removed items cannot be substitutes).
        - ``scenario_freq_risks`` and ``scenario_sales_risks`` are non-empty mappings
          with identical scenario-name keys and finite values in ``[0.0, 1.0]``.
        - When ``removed_sales_value == 0.0``, every entry in ``scenario_sales_risks``
          equals ``0.0`` (zero-denominator contract).
    """

    household_key: int
    removed_product_weights: Mapping[int, int]
    removed_product_sales: Mapping[int, float]
    total_purchase_incidences: int
    total_sales_value: float
    candidate_substitutes_by_product: Mapping[int, Mapping[int, int]]
    scenario_freq_risks: Mapping[str, float]
    scenario_sales_risks: Mapping[str, float]

    def __post_init__(self) -> None:
        _validate_positive_int(self.household_key, "household_key")

        if not self.removed_product_weights:
            raise ValueError("removed_product_weights must be non-empty for an exposed household.")

        clean_weights: dict[int, int] = {}
        for pid, weight in self.removed_product_weights.items():
            clean_weights[_validate_positive_int(pid, "removed product_id")] = (
                _validate_positive_int(weight, f"removed_product_weights[{pid}]")
            )

        removed_keys = set(clean_weights.keys())
        if set(self.removed_product_sales.keys()) != removed_keys:
            raise ValueError(
                "removed_product_sales keys must match removed_product_weights keys exactly."
            )
        clean_sales: dict[int, float] = {}
        for pid, val in self.removed_product_sales.items():
            clean_sales[pid] = _validate_finite_float(
                val, f"removed_product_sales[{pid}]", min_value=0.0
            )

        rem_inc_sum = sum(clean_weights.values())
        tot_inc = _validate_positive_int(
            self.total_purchase_incidences, "total_purchase_incidences"
        )
        if tot_inc < rem_inc_sum:
            raise ValueError(
                f"total_purchase_incidences ({tot_inc}) cannot be less than "
                f"removed_purchase_incidences ({rem_inc_sum})."
            )

        rem_sales_sum = sum(clean_sales.values())
        tot_sales = _validate_finite_float(
            self.total_sales_value, "total_sales_value", min_value=0.0
        )
        if tot_sales + _BOUND_TOL < rem_sales_sum:
            raise ValueError(
                f"total_sales_value ({tot_sales}) cannot be less than "
                f"removed_sales_value ({rem_sales_sum})."
            )

        if set(self.candidate_substitutes_by_product.keys()) != removed_keys:
            raise ValueError(
                "candidate_substitutes_by_product keys must match removed_product_weights keys."
            )
        clean_subs: dict[int, dict[int, int]] = {}
        for pid, sub_map in self.candidate_substitutes_by_product.items():
            inner: dict[int, int] = {}
            for sub_id, sub_w in sub_map.items():
                valid_sub_id = _validate_positive_int(sub_id, f"substitute_id for {pid}")
                if valid_sub_id in removed_keys:
                    raise ValueError(
                        f"Removed product {valid_sub_id} cannot appear in candidate substitutes."
                    )
                inner[valid_sub_id] = _validate_positive_int(
                    sub_w, f"substitute weight for ({pid}, {sub_id})"
                )
            clean_subs[pid] = inner

        if not self.scenario_freq_risks:
            raise ValueError("scenario_freq_risks must be non-empty.")
        if set(self.scenario_sales_risks.keys()) != set(self.scenario_freq_risks.keys()):
            raise ValueError(
                "scenario_sales_risks keys must match scenario_freq_risks keys exactly."
            )

        clean_freq_risks: dict[str, float] = {}
        clean_sales_risks: dict[str, float] = {}
        for s_name, f_risk in self.scenario_freq_risks.items():
            if not isinstance(s_name, str) or s_name == "":
                raise ValueError(f"Scenario key must be a non-empty string, got {s_name!r}.")
            clean_freq_risks[s_name] = _validate_finite_float(
                f_risk, f"scenario_freq_risks[{s_name!r}]", min_value=0.0, max_value=1.0
            )
            s_risk = _validate_finite_float(
                self.scenario_sales_risks[s_name],
                f"scenario_sales_risks[{s_name!r}]",
                min_value=0.0,
                max_value=1.0,
            )
            if rem_sales_sum == 0.0 and s_risk != 0.0:
                raise ValueError(
                    f"scenario_sales_risks[{s_name!r}] must be 0.0 when removed_sales_value == 0.0, "
                    f"got {s_risk}."
                )
            clean_sales_risks[s_name] = s_risk

        object.__setattr__(self, "removed_product_weights", clean_weights)
        object.__setattr__(self, "removed_product_sales", clean_sales)
        object.__setattr__(self, "total_sales_value", tot_sales)
        object.__setattr__(self, "candidate_substitutes_by_product", clean_subs)
        object.__setattr__(self, "scenario_freq_risks", clean_freq_risks)
        object.__setattr__(self, "scenario_sales_risks", clean_sales_risks)

    @property
    def removed_purchase_incidences(self) -> int:
        """Sum of product-basket purchase incidences across removed products bought by h."""
        return sum(self.removed_product_weights.values())

    @property
    def removed_sales_value(self) -> float:
        """Sum of historical sales value across removed products bought by h."""
        return sum(self.removed_product_sales.values())

    @property
    def removed_incidence_share(self) -> float:
        """Share of h's total product-basket purchase incidences attributable to R."""
        return self.removed_purchase_incidences / self.total_purchase_incidences

    @property
    def removed_sales_share(self) -> float:
        """Share of h's total historical sales attributable to R (0.0 if total sales == 0)."""
        if self.total_sales_value == 0.0:
            return 0.0
        return self.removed_sales_value / self.total_sales_value

    @property
    def all_candidate_substitutes(self) -> frozenset[int]:
        """Union of remaining historical same-category substitute product IDs for h."""
        subs: set[int] = set()
        for sub_map in self.candidate_substitutes_by_product.values():
            subs.update(sub_map.keys())
        return frozenset(subs)

    @property
    def has_unbuffered_removed_product(self) -> bool:
        """True iff at least one removed product bought by h has no historical substitute."""
        return any(len(sub_map) == 0 for sub_map in self.candidate_substitutes_by_product.values())

    @property
    def is_fully_buffered(self) -> bool:
        """True iff every removed product bought by h has >=1 historical substitute."""
        return not self.has_unbuffered_removed_product


@dataclass(frozen=True, slots=True)
class RemovalAnalysisResult:
    """Validated aggregate and household-level output of a product-removal query.

    Invariants:
        - ``removed_product_ids`` is a frozenset of positive ints (empty set allowed).
        - ``granularity`` is in ``{"sub_commodity", "commodity"}``.
        - ``total_households_in_graph`` >= ``len(household_exposures)`` >= 0.
        - ``scenarios`` is a non-empty tuple of ``SubstitutionScenario`` with unique names.
        - If ``removed_product_ids`` is empty, ``household_exposures`` must be empty.
        - Every key ``h`` in ``household_exposures`` equals ``exp.household_key``; every
          ``exp.removed_product_weights`` key is in ``removed_product_ids``; every
          ``exp.all_candidate_substitutes`` is disjoint from ``removed_product_ids``;
          every ``exp`` contains the exact scenario names in ``scenarios``.
        - Aggregate risk dictionaries contain exact scenario-name keys, finite
          non-negative values, and are numerically consistent with household sums
          within ``1e-6`` tolerance.
    """

    removed_product_ids: frozenset[int]
    granularity: str
    total_households_in_graph: int
    scenarios: tuple[SubstitutionScenario, ...]
    household_exposures: Mapping[int, HouseholdExposure]
    aggregate_households_at_risk: Mapping[str, float]
    aggregate_incidences_at_risk: Mapping[str, float]
    aggregate_sales_at_risk: Mapping[str, float]

    def __post_init__(self) -> None:
        if not isinstance(self.removed_product_ids, frozenset):
            raise TypeError("removed_product_ids must be a frozenset of positive ints.")
        for pid in self.removed_product_ids:
            _validate_positive_int(pid, "removed_product_ids element")

        if self.granularity not in VALID_GRANULARITIES:
            raise ValueError(
                f"granularity must be one of {VALID_GRANULARITIES}, got {self.granularity!r}."
            )

        tot_hh = _validate_nonnegative_int(
            self.total_households_in_graph, "total_households_in_graph"
        )

        if not isinstance(self.scenarios, tuple) or len(self.scenarios) == 0:
            raise ValueError("scenarios must be a non-empty tuple of SubstitutionScenario.")
        scenario_names: list[str] = []
        for s in self.scenarios:
            if not isinstance(s, SubstitutionScenario):
                raise TypeError(
                    f"scenarios elements must be SubstitutionScenario, got {type(s).__name__}."
                )
            scenario_names.append(s.name)
        scenario_name_set = set(scenario_names)
        if len(scenario_name_set) != len(scenario_names):
            raise ValueError("scenarios must have unique names.")

        if len(self.removed_product_ids) == 0 and len(self.household_exposures) > 0:
            raise ValueError(
                "household_exposures must be empty when removed_product_ids is empty."
            )
        if len(self.household_exposures) > tot_hh:
            raise ValueError(
                f"Exposed households ({len(self.household_exposures)}) cannot exceed "
                f"total_households_in_graph ({tot_hh})."
            )

        clean_exposures: dict[int, HouseholdExposure] = {}
        for h_key, exp in self.household_exposures.items():
            _validate_positive_int(h_key, "household_exposures key")
            if not isinstance(exp, HouseholdExposure):
                raise TypeError(
                    f"household_exposures[{h_key}] must be HouseholdExposure, "
                    f"got {type(exp).__name__}."
                )
            if exp.household_key != h_key:
                raise ValueError(
                    f"Key {h_key} does not match HouseholdExposure.household_key ({exp.household_key})."
                )
            if not set(exp.removed_product_weights.keys()).issubset(self.removed_product_ids):
                raise ValueError(
                    f"Household {h_key} references removed products outside removed_product_ids."
                )
            leaked = exp.all_candidate_substitutes & self.removed_product_ids
            if leaked:
                raise ValueError(
                    f"Household {h_key} has removed product(s) {sorted(leaked)} in candidate substitutes."
                )
            if set(exp.scenario_freq_risks.keys()) != scenario_name_set:
                raise ValueError(
                    f"Household {h_key} scenario keys do not match RemovalAnalysisResult.scenarios."
                )
            clean_exposures[h_key] = exp

        tot_rem_inc = sum(e.removed_purchase_incidences for e in clean_exposures.values())
        tot_rem_sales = sum(e.removed_sales_value for e in clean_exposures.values())

        def _validate_agg_map(
            raw_map: Mapping[str, float],
            field_name: str,
            upper_bound: float,
            expected_sums: dict[str, float],
        ) -> dict[str, float]:
            if set(raw_map.keys()) != scenario_name_set:
                raise ValueError(f"{field_name} keys must match scenario names exactly.")
            cleaned: dict[str, float] = {}
            for s_name, val in raw_map.items():
                fval = _validate_finite_float(
                    val, f"{field_name}[{s_name!r}]", min_value=0.0
                )
                if fval > upper_bound + _BOUND_TOL:
                    raise ValueError(
                        f"{field_name}[{s_name!r}] ({fval}) exceeds upper bound ({upper_bound})."
                    )
                if abs(fval - expected_sums[s_name]) > _FLOAT_TOL:
                    raise ValueError(
                        f"{field_name}[{s_name!r}] ({fval}) is inconsistent with "
                        f"household-level sum ({expected_sums[s_name]})."
                    )
                cleaned[s_name] = fval
            return cleaned

        expected_hh = {
            s: sum(e.scenario_freq_risks[s] for e in clean_exposures.values())
            for s in scenario_name_set
        }
        expected_inc = {
            s: sum(
                e.removed_purchase_incidences * e.scenario_freq_risks[s]
                for e in clean_exposures.values()
            )
            for s in scenario_name_set
        }
        expected_sales = {
            s: sum(
                e.removed_sales_value * e.scenario_sales_risks[s]
                for e in clean_exposures.values()
            )
            for s in scenario_name_set
        }

        clean_agg_hh = _validate_agg_map(
            self.aggregate_households_at_risk,
            "aggregate_households_at_risk",
            float(len(clean_exposures)),
            expected_hh,
        )
        clean_agg_inc = _validate_agg_map(
            self.aggregate_incidences_at_risk,
            "aggregate_incidences_at_risk",
            float(tot_rem_inc),
            expected_inc,
        )
        clean_agg_sales = _validate_agg_map(
            self.aggregate_sales_at_risk,
            "aggregate_sales_at_risk",
            tot_rem_sales,
            expected_sales,
        )

        object.__setattr__(self, "household_exposures", clean_exposures)
        object.__setattr__(self, "aggregate_households_at_risk", clean_agg_hh)
        object.__setattr__(self, "aggregate_incidences_at_risk", clean_agg_inc)
        object.__setattr__(self, "aggregate_sales_at_risk", clean_agg_sales)

    @property
    def exposed_household_count(self) -> int:
        """Number of unique households exposed to the removal set."""
        return len(self.household_exposures)

    @property
    def exposed_household_rate(self) -> float:
        """Fraction of graph households exposed (0.0 when graph has 0 households)."""
        if self.total_households_in_graph == 0:
            return 0.0
        return self.exposed_household_count / self.total_households_in_graph

    @property
    def unbuffered_household_count(self) -> int:
        """Exposed households with at least one removed item lacking any historical substitute."""
        return sum(
            1 for exp in self.household_exposures.values() if exp.has_unbuffered_removed_product
        )

    @property
    def total_removed_incidences(self) -> int:
        """Total removed product-basket purchase incidences across all exposed households."""
        return sum(exp.removed_purchase_incidences for exp in self.household_exposures.values())

    @property
    def total_removed_sales(self) -> float:
        """Total removed historical sales value across all exposed households."""
        return sum(exp.removed_sales_value for exp in self.household_exposures.values())

    def scenario_uncertainty_spread(self, metric: str = "households") -> float:
        """Return max - min aggregate risk across evaluated scenarios for a chosen metric."""
        metric_maps = {
            "households": self.aggregate_households_at_risk,
            "incidences": self.aggregate_incidences_at_risk,
            "sales": self.aggregate_sales_at_risk,
        }
        if metric not in metric_maps:
            raise ValueError(
                f"metric must be one of {tuple(metric_maps.keys())}, got {metric!r}."
            )
        values = metric_maps[metric].values()
        return max(values) - min(values)
