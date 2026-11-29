"""Pure mathematical substitution-scenario risk calculations.

Implements the Stage 2–5 finalized scenario risk formulas specified in SPEC.md
using SubstitutionScenario, HouseholdExposure, and RemovalAnalysisResult.

All risk indicators computed here represent assumption-driven sensitivity scores
within the specified modeling framework, NOT empirically identified consumer
substitution probabilities, proven loyalty, or causal churn forecasts.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import math

from assortment_risk.models import (
    HouseholdExposure,
    RemovalAnalysisResult,
    SubstitutionScenario,
)


FLOAT_REL_TOL: float = 1e-9
FLOAT_ABS_TOL: float = 1e-9
_UNIT_CLAMP_TOL: float = 1e-12


def default_scenarios() -> tuple[SubstitutionScenario, ...]:
    """Return the standard five-scenario sensitivity suite defined in SPEC.md."""
    return (
        SubstitutionScenario.conservative(),
        SubstitutionScenario.partial_substitution(0.25),
        SubstitutionScenario.partial_substitution(0.50),
        SubstitutionScenario.partial_substitution(0.75),
        SubstitutionScenario.binary_optimistic(),
    )


def validate_scenarios(
    scenarios: Sequence[SubstitutionScenario] | None,
) -> tuple[SubstitutionScenario, ...]:
    """Validate a scenario sequence (non-empty, unique names) or return defaults."""
    if scenarios is None:
        return default_scenarios()
    scen_tuple = tuple(scenarios)
    if len(scen_tuple) == 0:
        raise ValueError("scenarios must be a non-empty sequence of SubstitutionScenario.")
    seen_names: set[str] = set()
    for scen in scen_tuple:
        if not isinstance(scen, SubstitutionScenario):
            raise TypeError(
                f"scenarios elements must be SubstitutionScenario, got {type(scen).__name__}."
            )
        if scen.name in seen_names:
            raise ValueError(f"Duplicate scenario name: {scen.name!r}.")
        seen_names.add(scen.name)
    return scen_tuple


def historical_alternative_weight_ratio(removed_weight: int, substitute_weight: int) -> float:
    """Compute b(h, p; R) = W_sub / (w_rem + W_sub) in [0.0, 1.0).

    Args:
        removed_weight: Distinct-basket purchase count w(h, p) >= 1.
        substitute_weight: Sum of distinct-basket counts across remaining
            historical same-category alternatives W_sub(h, p; R) >= 0.
    """
    if isinstance(removed_weight, bool) or not isinstance(removed_weight, int) or removed_weight <= 0:
        raise ValueError(f"removed_weight must be a positive int, got {removed_weight!r}.")
    if (
        isinstance(substitute_weight, bool)
        or not isinstance(substitute_weight, int)
        or substitute_weight < 0
    ):
        raise ValueError(
            f"substitute_weight must be a non-negative int, got {substitute_weight!r}."
        )
    return substitute_weight / (removed_weight + substitute_weight)


def _clamp_unit_rounding(value: float) -> float:
    """Clamp tiny IEEE-754 rounding drift at 0.0/1.0 without masking real contract errors."""
    if -_UNIT_CLAMP_TOL <= value < 0.0:
        return 0.0
    if 1.0 < value <= 1.0 + _UNIT_CLAMP_TOL:
        return 1.0
    return value


def compute_household_scenario_risks(
    removed_product_weights: Mapping[int, int],
    removed_product_sales: Mapping[int, float],
    substitute_weights_by_product: Mapping[int, int],
    scenarios: Sequence[SubstitutionScenario],
) -> tuple[dict[str, float], dict[str, float]]:
    """Compute separate incidence-weighted and sales-weighted household scenario risks.

    Uses ``math.fsum`` for stable compensated summation across multiple removed
    products and enforces the zero-denominator rule (all sales-weighted risks
    equal ``0.0`` when summed removed sales value is ``0.0``).

    Returns:
        Tuple ``(scenario_freq_risks, scenario_sales_risks)`` keyed by scenario name.
    """
    if not removed_product_weights:
        raise ValueError("removed_product_weights must be non-empty.")

    removed_keys = set(removed_product_weights.keys())
    if set(removed_product_sales.keys()) != removed_keys:
        raise ValueError("removed_product_sales keys must match removed_product_weights.")
    if set(substitute_weights_by_product.keys()) != removed_keys:
        raise ValueError(
            "substitute_weights_by_product keys must match removed_product_weights."
        )

    scen_tuple = validate_scenarios(scenarios)
    ordered_pids = sorted(removed_keys)

    total_rem_inc = sum(removed_product_weights[p] for p in ordered_pids)
    if total_rem_inc <= 0:
        raise ValueError("Total removed purchase incidences must be strictly positive.")
    total_rem_sales = math.fsum(removed_product_sales[p] for p in ordered_pids)

    freq_risks: dict[str, float] = {}
    sales_risks: dict[str, float] = {}

    for scen in scen_tuple:
        freq_terms: list[float] = []
        sales_terms: list[float] = []
        for p in ordered_pids:
            w_p = removed_product_weights[p]
            v_p = removed_product_sales[p]
            w_sub_p = substitute_weights_by_product[p]
            r_p = scen.product_risk(w_p, w_sub_p)
            freq_terms.append(w_p * r_p)
            sales_terms.append(v_p * r_p)

        freq_risks[scen.name] = _clamp_unit_rounding(math.fsum(freq_terms) / total_rem_inc)
        if total_rem_sales == 0.0:
            sales_risks[scen.name] = 0.0
        else:
            sales_risks[scen.name] = _clamp_unit_rounding(
                math.fsum(sales_terms) / total_rem_sales
            )

    return freq_risks, sales_risks


def build_removal_analysis_result(
    *,
    removed_product_ids: frozenset[int],
    granularity: str,
    total_households_in_graph: int,
    scenarios: Sequence[SubstitutionScenario],
    household_exposures: Mapping[int, HouseholdExposure],
) -> RemovalAnalysisResult:
    """Aggregate household exposures into a validated RemovalAnalysisResult using math.fsum."""
    scen_tuple = validate_scenarios(scenarios)
    ordered_exposures = [household_exposures[h] for h in sorted(household_exposures.keys())]

    agg_hh: dict[str, float] = {}
    agg_inc: dict[str, float] = {}
    agg_sales: dict[str, float] = {}

    for scen in scen_tuple:
        name = scen.name
        agg_hh[name] = math.fsum(exp.scenario_freq_risks[name] for exp in ordered_exposures)
        agg_inc[name] = math.fsum(
            exp.removed_purchase_incidences * exp.scenario_freq_risks[name]
            for exp in ordered_exposures
        )
        agg_sales[name] = math.fsum(
            exp.removed_sales_value * exp.scenario_sales_risks[name]
            for exp in ordered_exposures
        )

    return RemovalAnalysisResult(
        removed_product_ids=removed_product_ids,
        granularity=granularity,
        total_households_in_graph=total_households_in_graph,
        scenarios=scen_tuple,
        household_exposures=household_exposures,
        aggregate_households_at_risk=agg_hh,
        aggregate_incidences_at_risk=agg_inc,
        aggregate_sales_at_risk=agg_sales,
    )


def verify_scenario_monotonicity(
    result: RemovalAnalysisResult,
    *,
    rel_tol: float = FLOAT_REL_TOL,
    abs_tol: float = FLOAT_ABS_TOL,
) -> None:
    """Verify within-model scenario bounds and gamma monotonicity on a RemovalAnalysisResult.

    Checks that across all three aggregate risk metrics (households, incidences,
    sales):
        binary_optimistic <= partial(gamma_high) <= partial(gamma_low) <= conservative
    within the specified floating-point tolerances.

    Raises:
        AssertionError: If any scenario bound or monotonicity ordering is violated.
    """
    cons_names = [s.name for s in result.scenarios if s.mode == "conservative"]
    opt_names = [s.name for s in result.scenarios if s.mode == "binary_optimistic"]
    partial_sorted = sorted(
        (s for s in result.scenarios if s.mode == "partial_substitution"),
        key=lambda s: float(s.gamma) if s.gamma is not None else 0.0,
    )

    metric_maps = (
        ("households", result.aggregate_households_at_risk),
        ("incidences", result.aggregate_incidences_at_risk),
        ("sales", result.aggregate_sales_at_risk),
    )

    def _le(a: float, b: float) -> bool:
        return a <= b or math.isclose(a, b, rel_tol=rel_tol, abs_tol=abs_tol)

    for metric_name, values in metric_maps:
        # Monotonicity across partial scenarios: gamma_1 <= gamma_2 => risk(gamma_2) <= risk(gamma_1)
        for idx in range(len(partial_sorted) - 1):
            low_g = partial_sorted[idx]
            high_g = partial_sorted[idx + 1]
            assert _le(values[high_g.name], values[low_g.name]), (
                f"Monotonicity violated for {metric_name}: "
                f"{high_g.name} ({values[high_g.name]}) > {low_g.name} ({values[low_g.name]})."
            )

        for opt_name in opt_names:
            for p_scen in partial_sorted:
                assert _le(values[opt_name], values[p_scen.name]), (
                    f"Lower bound violated for {metric_name}: "
                    f"{opt_name} ({values[opt_name]}) > {p_scen.name} ({values[p_scen.name]})."
                )
            for cons_name in cons_names:
                assert _le(values[opt_name], values[cons_name]), (
                    f"Opt <= Cons violated for {metric_name}: "
                    f"{opt_name} ({values[opt_name]}) > {cons_name} ({values[cons_name]})."
                )

        for cons_name in cons_names:
            for p_scen in partial_sorted:
                assert _le(values[p_scen.name], values[cons_name]), (
                    f"Upper bound violated for {metric_name}: "
                    f"{p_scen.name} ({values[p_scen.name]}) > {cons_name} ({values[cons_name]})."
                )


def compare_analysis_results(
    actual: RemovalAnalysisResult,
    expected: RemovalAnalysisResult,
    *,
    rel_tol: float = FLOAT_REL_TOL,
    abs_tol: float = FLOAT_ABS_TOL,
) -> list[str]:
    """Semantically compare two RemovalAnalysisResult objects against SPEC.md tolerances.

    Enforces exact equality for all discrete outputs (removal sets, household IDs,
    product IDs, distinct-basket weights, incidence counts, candidate substitute
    maps) and combined ``math.isclose(rel_tol, abs_tol)`` for continuous monetary
    values, exposure shares, risk scores, and spreads.

    Returns:
        List of discrepancy messages (empty list indicates full equivalence).
    """
    diffs: list[str] = []

    def _close(a: float, b: float) -> bool:
        return math.isclose(a, b, rel_tol=rel_tol, abs_tol=abs_tol)

    if actual.removed_product_ids != expected.removed_product_ids:
        diffs.append(
            f"removed_product_ids mismatch: {actual.removed_product_ids} != {expected.removed_product_ids}"
        )
    if actual.granularity != expected.granularity:
        diffs.append(f"granularity mismatch: {actual.granularity!r} != {expected.granularity!r}")
    if actual.total_households_in_graph != expected.total_households_in_graph:
        diffs.append(
            f"total_households_in_graph mismatch: {actual.total_households_in_graph} != "
            f"{expected.total_households_in_graph}"
        )
    if actual.scenarios != expected.scenarios:
        diffs.append(f"scenarios mismatch: {actual.scenarios} != {expected.scenarios}")
    if actual.exposed_household_count != expected.exposed_household_count:
        diffs.append(
            f"exposed_household_count mismatch: {actual.exposed_household_count} != "
            f"{expected.exposed_household_count}"
        )
    if actual.unbuffered_household_count != expected.unbuffered_household_count:
        diffs.append(
            f"unbuffered_household_count mismatch: {actual.unbuffered_household_count} != "
            f"{expected.unbuffered_household_count}"
        )
    if actual.total_removed_incidences != expected.total_removed_incidences:
        diffs.append(
            f"total_removed_incidences mismatch: {actual.total_removed_incidences} != "
            f"{expected.total_removed_incidences}"
        )
    if not _close(actual.total_removed_sales, expected.total_removed_sales):
        diffs.append(
            f"total_removed_sales mismatch: {actual.total_removed_sales} != "
            f"{expected.total_removed_sales}"
        )
    if not _close(actual.exposed_household_rate, expected.exposed_household_rate):
        diffs.append(
            f"exposed_household_rate mismatch: {actual.exposed_household_rate} != "
            f"{expected.exposed_household_rate}"
        )

    actual_hh = set(actual.household_exposures.keys())
    expected_hh = set(expected.household_exposures.keys())
    if actual_hh != expected_hh:
        diffs.append(
            f"exposed household ID set mismatch: only_in_actual={sorted(actual_hh - expected_hh)[:5]}, "
            f"only_in_expected={sorted(expected_hh - actual_hh)[:5]}"
        )
    else:
        for h in sorted(actual_hh):
            a_exp = actual.household_exposures[h]
            e_exp = expected.household_exposures[h]
            if dict(a_exp.removed_product_weights) != dict(e_exp.removed_product_weights):
                diffs.append(
                    f"household {h} removed_product_weights mismatch: "
                    f"{dict(a_exp.removed_product_weights)} != {dict(e_exp.removed_product_weights)}"
                )
            if set(a_exp.removed_product_sales.keys()) != set(e_exp.removed_product_sales.keys()):
                diffs.append(f"household {h} removed_product_sales keys mismatch")
            else:
                for pid in a_exp.removed_product_sales:
                    if not _close(a_exp.removed_product_sales[pid], e_exp.removed_product_sales[pid]):
                        diffs.append(
                            f"household {h} product {pid} sales mismatch: "
                            f"{a_exp.removed_product_sales[pid]} != {e_exp.removed_product_sales[pid]}"
                        )
            if a_exp.total_purchase_incidences != e_exp.total_purchase_incidences:
                diffs.append(
                    f"household {h} total_purchase_incidences mismatch: "
                    f"{a_exp.total_purchase_incidences} != {e_exp.total_purchase_incidences}"
                )
            if not _close(a_exp.total_sales_value, e_exp.total_sales_value):
                diffs.append(
                    f"household {h} total_sales_value mismatch: "
                    f"{a_exp.total_sales_value} != {e_exp.total_sales_value}"
                )
            if not _close(a_exp.removed_incidence_share, e_exp.removed_incidence_share):
                diffs.append(f"household {h} removed_incidence_share mismatch")
            if not _close(a_exp.removed_sales_share, e_exp.removed_sales_share):
                diffs.append(f"household {h} removed_sales_share mismatch")

            a_subs = {p: dict(m) for p, m in a_exp.candidate_substitutes_by_product.items()}
            e_subs = {p: dict(m) for p, m in e_exp.candidate_substitutes_by_product.items()}
            if a_subs != e_subs:
                diffs.append(
                    f"household {h} candidate_substitutes_by_product mismatch: {a_subs} != {e_subs}"
                )

            if set(a_exp.scenario_freq_risks.keys()) != set(e_exp.scenario_freq_risks.keys()):
                diffs.append(f"household {h} scenario_freq_risks keys mismatch")
            else:
                for s_name in a_exp.scenario_freq_risks:
                    if not _close(a_exp.scenario_freq_risks[s_name], e_exp.scenario_freq_risks[s_name]):
                        diffs.append(
                            f"household {h} scenario {s_name!r} freq_risk mismatch: "
                            f"{a_exp.scenario_freq_risks[s_name]} != {e_exp.scenario_freq_risks[s_name]}"
                        )
                    if not _close(a_exp.scenario_sales_risks[s_name], e_exp.scenario_sales_risks[s_name]):
                        diffs.append(
                            f"household {h} scenario {s_name!r} sales_risk mismatch: "
                            f"{a_exp.scenario_sales_risks[s_name]} != {e_exp.scenario_sales_risks[s_name]}"
                        )

    for label, a_map, e_map in (
        ("aggregate_households_at_risk", actual.aggregate_households_at_risk, expected.aggregate_households_at_risk),
        ("aggregate_incidences_at_risk", actual.aggregate_incidences_at_risk, expected.aggregate_incidences_at_risk),
        ("aggregate_sales_at_risk", actual.aggregate_sales_at_risk, expected.aggregate_sales_at_risk),
    ):
        if set(a_map.keys()) != set(e_map.keys()):
            diffs.append(f"{label} keys mismatch")
        else:
            for s_name in a_map:
                if not _close(a_map[s_name], e_map[s_name]):
                    diffs.append(f"{label}[{s_name!r}] mismatch: {a_map[s_name]} != {e_map[s_name]}")

    for metric in ("households", "incidences", "sales"):
        a_sp = actual.scenario_uncertainty_spread(metric)
        e_sp = expected.scenario_uncertainty_spread(metric)
        if not _close(a_sp, e_sp):
            diffs.append(f"scenario_uncertainty_spread({metric!r}) mismatch: {a_sp} != {e_sp}")

    return diffs
