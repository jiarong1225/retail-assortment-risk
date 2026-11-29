"""Discriminating unit and contract tests for Stage 2 domain models.

Tests verify meaningful behavioral invariants, error handling, edge cases,
mathematical scenario properties, and rejection of plausible broken outputs
without relying on graph construction or data ingestion.
"""

from __future__ import annotations

import math

import pytest

from assortment_risk.models import (
    EdgeStats,
    HouseholdExposure,
    ProductRecord,
    RemovalAnalysisResult,
    SubstitutionScenario,
)


# ---------------------------------------------------------------------------
# ProductRecord Tests
# ---------------------------------------------------------------------------


class TestProductRecord:
    def test_valid_hierarchical_category_keys_prevent_cross_commodity_collision(self) -> None:
        """Two SKUs with identical sub_commodity under different commodities must get distinct keys."""
        p_toys = ProductRecord(
            product_id=101,
            department="DRUG GM",
            commodity="TOYS AND GAMES",
            sub_commodity="ACTIVITY",
            brand="National",
            size="1 CT",
        )
        p_easter = ProductRecord(
            product_id=102,
            department="DRUG GM",
            commodity="EASTER",
            sub_commodity="ACTIVITY",
        )
        assert p_toys.category_key("sub_commodity") == ("DRUG GM", "TOYS AND GAMES", "ACTIVITY")
        assert p_easter.category_key("sub_commodity") == ("DRUG GM", "EASTER", "ACTIVITY")
        assert p_toys.category_key("sub_commodity") != p_easter.category_key("sub_commodity")
        assert p_toys.category_key("commodity") == ("DRUG GM", "TOYS AND GAMES")

    def test_cross_department_commodity_collision_prevented(self) -> None:
        """Identical commodity labels across unrelated departments get distinct composite keys."""
        p_auto = ProductRecord(
            product_id=201,
            department="AUTOMOTIVE",
            commodity="COUPON",
            sub_commodity="MISC",
        )
        p_meat = ProductRecord(
            product_id=202,
            department="MEAT-WHSE",
            commodity="COUPON",
            sub_commodity="MISC",
        )
        assert p_auto.category_key("commodity") != p_meat.category_key("commodity")
        assert p_auto.category_key("sub_commodity") != p_meat.category_key("sub_commodity")

    def test_missing_parent_category_yields_none_composite_key(self) -> None:
        """If commodity is None, sub_commodity composite key must also be None."""
        p = ProductRecord(
            product_id=301,
            department="MISC. TRANS.",
            commodity=None,
            sub_commodity="*BOYS/GIRLS MISC TOYS",
        )
        assert p.category_key("sub_commodity") is None
        assert p.category_key("commodity") is None

    @pytest.mark.parametrize("bad_id", [0, -1, -999])
    def test_rejects_nonpositive_product_id(self, bad_id: int) -> None:
        with pytest.raises(ValueError, match="product_id"):
            ProductRecord(bad_id, "GROCERY", "FLUID MILK", "WHITE MILK")

    @pytest.mark.parametrize("bad_id", [True, False, "101", 101.0, None])
    def test_rejects_non_int_or_bool_product_id(self, bad_id: object) -> None:
        with pytest.raises(TypeError, match="product_id"):
            ProductRecord(bad_id, "GROCERY", "FLUID MILK", "WHITE MILK")  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "bad_label",
        ["", "   ", " GROCERY", "GROCERY ", "NO COMMODITY DESCRIPTION", "UNKNOWN", "NONE"],
    )
    def test_rejects_unnormalized_or_sentinel_category_labels(self, bad_label: str) -> None:
        with pytest.raises(ValueError):
            ProductRecord(1, "GROCERY", bad_label, "WHITE MILK")

    def test_rejects_invalid_granularity(self) -> None:
        p = ProductRecord(1, "GROCERY", "FLUID MILK", "WHITE MILK")
        with pytest.raises(ValueError, match="granularity"):
            p.category_key("department")


# ---------------------------------------------------------------------------
# EdgeStats Tests
# ---------------------------------------------------------------------------


class TestEdgeStats:
    def test_valid_edge_stats_including_zero_dollar_promotional_purchase(self) -> None:
        promo_edge = EdgeStats(basket_count=2, sales_value=0.0)
        assert promo_edge.basket_count == 2
        assert promo_edge.sales_value == 0.0
        assert promo_edge.average_sales_per_basket() == 0.0

        regular_edge = EdgeStats(basket_count=4, sales_value=10.0)
        assert math.isclose(regular_edge.average_sales_per_basket(), 2.5)

    @pytest.mark.parametrize("bad_baskets", [0, -1, -10])
    def test_rejects_nonpositive_basket_count(self, bad_baskets: int) -> None:
        with pytest.raises(ValueError, match="basket_count"):
            EdgeStats(basket_count=bad_baskets, sales_value=5.0)

    @pytest.mark.parametrize("bad_baskets", [True, 1.5, "2"])
    def test_rejects_bool_or_non_int_basket_count(self, bad_baskets: object) -> None:
        with pytest.raises(TypeError, match="basket_count"):
            EdgeStats(basket_count=bad_baskets, sales_value=5.0)  # type: ignore[arg-type]

    @pytest.mark.parametrize("bad_sales", [-0.01, -100.0, math.nan, math.inf, -math.inf])
    def test_rejects_negative_or_nonfinite_sales_value(self, bad_sales: float) -> None:
        with pytest.raises(ValueError, match="sales_value"):
            EdgeStats(basket_count=1, sales_value=bad_sales)

    def test_rejects_bool_sales_value(self) -> None:
        with pytest.raises(TypeError, match="sales_value"):
            EdgeStats(basket_count=1, sales_value=True)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# SubstitutionScenario Tests (Bounds & Monotonicity Proofs)
# ---------------------------------------------------------------------------


class TestSubstitutionScenario:
    def test_scenario_ordering_and_monotonicity_across_weights(self) -> None:
        """Discriminating contract check: binary_optimistic <= partial(g2) <= partial(g1) <= conservative."""
        cons = SubstitutionScenario.conservative()
        opt = SubstitutionScenario.binary_optimistic()
        p_zero = SubstitutionScenario.partial_substitution(0.0)
        p_low = SubstitutionScenario.partial_substitution(0.25)
        p_mid = SubstitutionScenario.partial_substitution(0.50)
        p_high = SubstitutionScenario.partial_substitution(0.75)
        p_one = SubstitutionScenario.partial_substitution(1.0)

        for w_rem in (1, 3, 10):
            # Unbuffered case: all scenarios must yield exactly 1.0
            for scen in (cons, opt, p_zero, p_low, p_mid, p_high, p_one):
                assert scen.product_risk(w_rem, 0) == 1.0

            # Buffered cases: strict lower bound and monotonic decrease in gamma
            for w_sub in (1, 5, 20):
                r_opt = opt.product_risk(w_rem, w_sub)
                r_one = p_one.product_risk(w_rem, w_sub)
                r_high = p_high.product_risk(w_rem, w_sub)
                r_mid = p_mid.product_risk(w_rem, w_sub)
                r_low = p_low.product_risk(w_rem, w_sub)
                r_zero = p_zero.product_risk(w_rem, w_sub)
                r_cons = cons.product_risk(w_rem, w_sub)

                assert r_opt == 0.0
                assert r_zero == r_cons == 1.0
                assert 0.0 == r_opt < r_one < r_high < r_mid < r_low < r_zero == r_cons == 1.0

    @pytest.mark.parametrize("bad_gamma", [-0.001, 1.001, math.nan, math.inf, -math.inf])
    def test_rejects_gamma_outside_unit_interval_or_nonfinite(self, bad_gamma: float) -> None:
        with pytest.raises(ValueError, match="gamma"):
            SubstitutionScenario.partial_substitution(bad_gamma)

    def test_rejects_gamma_for_non_parametric_mode_and_missing_gamma_for_parametric(self) -> None:
        with pytest.raises(ValueError, match="gamma"):
            SubstitutionScenario(name="Bad Cons", mode="conservative", gamma=0.5)
        with pytest.raises(ValueError, match="gamma"):
            SubstitutionScenario(name="Bad Partial", mode="partial_substitution", gamma=None)

    def test_rejects_unknown_mode_and_blank_name(self) -> None:
        with pytest.raises(ValueError, match="mode"):
            SubstitutionScenario(name="Unknown", mode="logit_churn", gamma=None)
        with pytest.raises(ValueError, match="name"):
            SubstitutionScenario(name="   ", mode="conservative")


# ---------------------------------------------------------------------------
# HouseholdExposure & RemovalAnalysisResult Discriminating Contract Tests
# ---------------------------------------------------------------------------


def _make_scenarios() -> tuple[SubstitutionScenario, ...]:
    return (
        SubstitutionScenario.conservative("cons"),
        SubstitutionScenario.partial_substitution(0.5, "mid"),
        SubstitutionScenario.binary_optimistic("opt"),
    )


def _make_valid_exposure(household_key: int = 10) -> HouseholdExposure:
    # Removed products: 101 (w=2, sales=10.0, sub_w=6 -> b=0.75)
    #                   102 (w=3, sales=5.0,  sub_w=0 -> b=0.00)
    # cons: freq=1.0, sales=1.0
    # mid (gamma=0.5): r(101)=1-0.375=0.625, r(102)=1.0
    #   freq = (2*0.625 + 3*1.0)/5 = 4.25/5 = 0.85
    #   sales = (10*0.625 + 5*1.0)/15 = 11.25/15 = 0.75
    # opt: r(101)=0.0, r(102)=1.0
    #   freq = 3/5 = 0.60, sales = 5/15 = 1/3
    return HouseholdExposure(
        household_key=household_key,
        removed_product_weights={101: 2, 102: 3},
        removed_product_sales={101: 10.0, 102: 5.0},
        total_purchase_incidences=20,
        total_sales_value=60.0,
        candidate_substitutes_by_product={101: {201: 4, 202: 2}, 102: {}},
        scenario_freq_risks={"cons": 1.0, "mid": 0.85, "opt": 0.60},
        scenario_sales_risks={"cons": 1.0, "mid": 0.75, "opt": 5.0 / 15.0},
    )


class TestHouseholdExposure:
    def test_valid_exposure_properties_and_separate_weighting(self) -> None:
        exp = _make_valid_exposure()
        assert exp.removed_purchase_incidences == 5
        assert math.isclose(exp.removed_sales_value, 15.0)
        assert math.isclose(exp.removed_incidence_share, 0.25)
        assert math.isclose(exp.removed_sales_share, 0.25)
        assert exp.all_candidate_substitutes == frozenset({201, 202})
        assert exp.has_unbuffered_removed_product is True
        assert exp.is_fully_buffered is False
        # Distinct frequency-weighted vs sales-weighted scores are preserved separately
        assert not math.isclose(exp.scenario_freq_risks["mid"], exp.scenario_sales_risks["mid"])

    def test_zero_dollar_promotional_exposure_zero_denominator_contract(self) -> None:
        exp = HouseholdExposure(
            household_key=7,
            removed_product_weights={101: 2},
            removed_product_sales={101: 0.0},
            total_purchase_incidences=2,
            total_sales_value=0.0,
            candidate_substitutes_by_product={101: {}},
            scenario_freq_risks={"cons": 1.0},
            scenario_sales_risks={"cons": 0.0},
        )
        assert exp.removed_sales_share == 0.0
        assert exp.removed_incidence_share == 1.0

    def test_catches_broken_nonzero_sales_risk_when_removed_sales_is_zero(self) -> None:
        with pytest.raises(ValueError, match="removed_sales_value == 0.0"):
            HouseholdExposure(
                household_key=7,
                removed_product_weights={101: 2},
                removed_product_sales={101: 0.0},
                total_purchase_incidences=2,
                total_sales_value=0.0,
                candidate_substitutes_by_product={101: {}},
                scenario_freq_risks={"cons": 1.0},
                scenario_sales_risks={"cons": 1.0},
            )

    def test_catches_broken_implementation_leaking_removed_item_into_substitutes(self) -> None:
        """Plausible bug: forgetting set difference (N_H(h) \\ R) during multi-product removal."""
        with pytest.raises(ValueError, match="cannot appear in candidate substitutes"):
            HouseholdExposure(
                household_key=10,
                removed_product_weights={101: 2, 102: 3},
                removed_product_sales={101: 10.0, 102: 5.0},
                total_purchase_incidences=20,
                total_sales_value=60.0,
                candidate_substitutes_by_product={101: {102: 3}, 102: {}},
                scenario_freq_risks={"cons": 1.0},
                scenario_sales_risks={"cons": 1.0},
            )

    def test_catches_inconsistent_totals_and_out_of_range_risks(self) -> None:
        with pytest.raises(ValueError, match="total_purchase_incidences"):
            HouseholdExposure(
                household_key=10,
                removed_product_weights={101: 5},
                removed_product_sales={101: 10.0},
                total_purchase_incidences=4,
                total_sales_value=10.0,
                candidate_substitutes_by_product={101: {}},
                scenario_freq_risks={"cons": 1.0},
                scenario_sales_risks={"cons": 1.0},
            )

        with pytest.raises(ValueError, match="scenario_freq_risks"):
            HouseholdExposure(
                household_key=10,
                removed_product_weights={101: 2},
                removed_product_sales={101: 10.0},
                total_purchase_incidences=5,
                total_sales_value=20.0,
                candidate_substitutes_by_product={101: {}},
                scenario_freq_risks={"cons": 1.2},
                scenario_sales_risks={"cons": 1.0},
            )

    def test_rejects_empty_removed_products(self) -> None:
        with pytest.raises(ValueError, match="removed_product_weights"):
            HouseholdExposure(
                household_key=10,
                removed_product_weights={},
                removed_product_sales={},
                total_purchase_incidences=5,
                total_sales_value=20.0,
                candidate_substitutes_by_product={},
                scenario_freq_risks={"cons": 0.0},
                scenario_sales_risks={"cons": 0.0},
            )


class TestRemovalAnalysisResult:
    def test_valid_empty_removal_and_empty_graph(self) -> None:
        scenarios = _make_scenarios()
        zeros = {s.name: 0.0 for s in scenarios}
        res = RemovalAnalysisResult(
            removed_product_ids=frozenset(),
            granularity="sub_commodity",
            total_households_in_graph=0,
            scenarios=scenarios,
            household_exposures={},
            aggregate_households_at_risk=zeros,
            aggregate_incidences_at_risk=zeros,
            aggregate_sales_at_risk=zeros,
        )
        assert res.exposed_household_count == 0
        assert res.exposed_household_rate == 0.0
        assert res.unbuffered_household_count == 0
        assert res.scenario_uncertainty_spread("households") == 0.0
        assert res.scenario_uncertainty_spread("sales") == 0.0

    def test_valid_populated_result_and_spread(self) -> None:
        scenarios = _make_scenarios()
        exp = _make_valid_exposure(10)
        res = RemovalAnalysisResult(
            removed_product_ids=frozenset({101, 102, 103}),
            granularity="sub_commodity",
            total_households_in_graph=100,
            scenarios=scenarios,
            household_exposures={10: exp},
            aggregate_households_at_risk={"cons": 1.0, "mid": 0.85, "opt": 0.60},
            aggregate_incidences_at_risk={"cons": 5.0, "mid": 4.25, "opt": 3.0},
            aggregate_sales_at_risk={"cons": 15.0, "mid": 11.25, "opt": 5.0},
        )
        assert res.exposed_household_count == 1
        assert math.isclose(res.exposed_household_rate, 0.01)
        assert res.unbuffered_household_count == 1
        assert math.isclose(res.scenario_uncertainty_spread("households"), 0.40)
        assert math.isclose(res.scenario_uncertainty_spread("incidences"), 2.0)
        assert math.isclose(res.scenario_uncertainty_spread("sales"), 10.0)

    def test_catches_broken_aggregate_sales_using_frequency_weights(self) -> None:
        """Plausible bug: computing sales-at-risk as V_rem * rho_freq instead of V_rem * rho_sales."""
        scenarios = _make_scenarios()
        exp = _make_valid_exposure(10)
        # Buggy sales-at-risk for 'mid': 15.0 * 0.85 = 12.75 instead of true 11.25!
        with pytest.raises(ValueError, match="aggregate_sales_at_risk"):
            RemovalAnalysisResult(
                removed_product_ids=frozenset({101, 102}),
                granularity="sub_commodity",
                total_households_in_graph=100,
                scenarios=scenarios,
                household_exposures={10: exp},
                aggregate_households_at_risk={"cons": 1.0, "mid": 0.85, "opt": 0.60},
                aggregate_incidences_at_risk={"cons": 5.0, "mid": 4.25, "opt": 3.0},
                aggregate_sales_at_risk={"cons": 15.0, "mid": 12.75, "opt": 5.0},
            )

    def test_catches_broken_double_counted_aggregate_households(self) -> None:
        """Plausible bug: summing household exposure once per removed product (2.0 instead of 1.0)."""
        scenarios = _make_scenarios()
        exp = _make_valid_exposure(10)
        with pytest.raises(ValueError, match="aggregate_households_at_risk"):
            RemovalAnalysisResult(
                removed_product_ids=frozenset({101, 102}),
                granularity="sub_commodity",
                total_households_in_graph=100,
                scenarios=scenarios,
                household_exposures={10: exp},
                aggregate_households_at_risk={"cons": 2.0, "mid": 0.85, "opt": 0.60},
                aggregate_incidences_at_risk={"cons": 5.0, "mid": 4.25, "opt": 3.0},
                aggregate_sales_at_risk={"cons": 15.0, "mid": 11.25, "opt": 5.0},
            )

    def test_catches_substitute_removed_by_another_item_in_R(self) -> None:
        """Plausible bug: h only bought 101, but 201 (also in R) leaked into h's substitutes."""
        scenarios = (SubstitutionScenario.conservative("cons"),)
        exp = HouseholdExposure(
            household_key=10,
            removed_product_weights={101: 2},
            removed_product_sales={101: 8.0},
            total_purchase_incidences=10,
            total_sales_value=40.0,
            candidate_substitutes_by_product={101: {201: 3}},
            scenario_freq_risks={"cons": 1.0},
            scenario_sales_risks={"cons": 1.0},
        )
        with pytest.raises(ValueError, match="candidate substitutes"):
            RemovalAnalysisResult(
                removed_product_ids=frozenset({101, 201}),
                granularity="sub_commodity",
                total_households_in_graph=50,
                scenarios=scenarios,
                household_exposures={10: exp},
                aggregate_households_at_risk={"cons": 1.0},
                aggregate_incidences_at_risk={"cons": 2.0},
                aggregate_sales_at_risk={"cons": 8.0},
            )

    def test_catches_exposed_households_on_empty_removal_set(self) -> None:
        scenarios = (SubstitutionScenario.conservative("cons"),)
        exp = _make_valid_exposure(10)
        with pytest.raises(ValueError, match="household_exposures must be empty"):
            RemovalAnalysisResult(
                removed_product_ids=frozenset(),
                granularity="sub_commodity",
                total_households_in_graph=100,
                scenarios=scenarios,
                household_exposures={10: exp},
                aggregate_households_at_risk={"cons": 1.0},
                aggregate_incidences_at_risk={"cons": 5.0},
                aggregate_sales_at_risk={"cons": 15.0},
            )
