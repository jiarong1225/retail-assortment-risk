"""Independent mathematical unit tests for Stage 5 shared scenario calculations.

Verifies hand-calculated exact fractions, zero-denominator rules, scenario bounds,
gamma monotonicity, and detection of broken risk aggregation.
"""

from __future__ import annotations

import math

import pytest

from assortment_risk.models import HouseholdExposure, SubstitutionScenario
from assortment_risk.scenarios import (
    FLOAT_ABS_TOL,
    FLOAT_REL_TOL,
    build_removal_analysis_result,
    compute_household_scenario_risks,
    default_scenarios,
    historical_alternative_weight_ratio,
    validate_scenarios,
    verify_scenario_monotonicity,
)


class TestScenarioMathFunctions:
    def test_hand_calculated_p1_p2_removed_with_p3_substitute_gamma_0_5(self) -> None:
        """Independently verified exact rational test case (Stage 5 Section 9):
        P1: w=2, sales=$10; P2: w=1, sales=$4; P3 (only substitute): w=2, sales=$6.
        Remove {P1, P2} under gamma=0.5:
            - r(P1) = 1 - 0.5 * (2 / (2 + 2)) = 0.75 = 3/4
            - r(P2) = 1 - 0.5 * (2 / (1 + 2)) = 2/3
            - frequency-weighted household risk = (2*(3/4) + 1*(2/3)) / 3 = 13/18
            - sales-weighted household risk = (10*(3/4) + 4*(2/3)) / 14 = 61/84
        """
        scen = SubstitutionScenario.partial_substitution(0.5, name="gamma_0.5")

        assert math.isclose(historical_alternative_weight_ratio(2, 2), 0.5, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)
        assert math.isclose(historical_alternative_weight_ratio(1, 2), 2.0 / 3.0, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)
        assert math.isclose(scen.product_risk(2, 2), 0.75, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)
        assert math.isclose(scen.product_risk(1, 2), 2.0 / 3.0, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)

        freq_risks, sales_risks = compute_household_scenario_risks(
            removed_product_weights={1: 2, 2: 1},
            removed_product_sales={1: 10.0, 2: 4.0},
            substitute_weights_by_product={1: 2, 2: 2},
            scenarios=(scen,),
        )
        assert math.isclose(freq_risks["gamma_0.5"], 13.0 / 18.0, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)
        assert math.isclose(sales_risks["gamma_0.5"], 61.0 / 84.0, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL)
        # Confirm frequency and sales risks are genuinely distinct here (13/18 != 61/84)
        assert not math.isclose(freq_risks["gamma_0.5"], sales_risks["gamma_0.5"], abs_tol=1e-4)

    def test_zero_sales_denominator_contract(self) -> None:
        """When removed sales sum to 0.0, sales-weighted risks must be 0.0 while freq risks stay positive."""
        scenarios = default_scenarios()
        freq_risks, sales_risks = compute_household_scenario_risks(
            removed_product_weights={101: 2},
            removed_product_sales={101: 0.0},
            substitute_weights_by_product={101: 0},
            scenarios=scenarios,
        )
        for scen in scenarios:
            assert freq_risks[scen.name] == 1.0
            assert sales_risks[scen.name] == 0.0

    def test_default_scenarios_satisfy_ordering_and_monotonicity(self) -> None:
        scenarios = default_scenarios()
        freq_risks, sales_risks = compute_household_scenario_risks(
            removed_product_weights={1: 2, 2: 1},
            removed_product_sales={1: 10.0, 2: 4.0},
            substitute_weights_by_product={1: 2, 2: 0},
            scenarios=scenarios,
        )
        exp = HouseholdExposure(
            household_key=1,
            removed_product_weights={1: 2, 2: 1},
            removed_product_sales={1: 10.0, 2: 4.0},
            total_purchase_incidences=5,
            total_sales_value=20.0,
            candidate_substitutes_by_product={1: {3: 2}, 2: {}},
            scenario_freq_risks=freq_risks,
            scenario_sales_risks=sales_risks,
        )
        result = build_removal_analysis_result(
            removed_product_ids=frozenset({1, 2}),
            granularity="sub_commodity",
            total_households_in_graph=10,
            scenarios=scenarios,
            household_exposures={1: exp},
        )
        verify_scenario_monotonicity(result)
        assert result.scenario_uncertainty_spread("households") > 0.0
        assert result.scenario_uncertainty_spread("incidences") > 0.0
        assert result.scenario_uncertainty_spread("sales") > 0.0

    def test_validate_scenarios_rejects_empty_and_duplicates(self) -> None:
        with pytest.raises(ValueError, match="non-empty"):
            validate_scenarios(())
        dup = (SubstitutionScenario.conservative("same"), SubstitutionScenario.binary_optimistic("same"))
        with pytest.raises(ValueError, match="Duplicate"):
            validate_scenarios(dup)

    def test_ratio_rejects_invalid_weights(self) -> None:
        with pytest.raises(ValueError, match="removed_weight"):
            historical_alternative_weight_ratio(0, 1)
        with pytest.raises(ValueError, match="substitute_weight"):
            historical_alternative_weight_ratio(1, -1)
        with pytest.raises(ValueError, match="removed_weight"):
            historical_alternative_weight_ratio(True, 1)  # type: ignore[arg-type]
