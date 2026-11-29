"""Differential equivalence tests and discriminating evals for the SPEC.md Falsification Line.

Directly evaluates the mandatory Falsification Line in SPEC.md Section 2:
    IndexedAssortmentAnalyzer and independently implemented FullScanAnalyzer
    must return identical discrete outputs and continuous numerical outputs
    within rel_tol=1e-9, abs_tol=1e-9 across deterministic fixtures and
    reproducible seeded randomized workloads.

Also includes discriminating anti-bug tests proving the comparator catches
plausible broken implementations rather than merely checking execution.
"""

from __future__ import annotations

import random

import pandas as pd
import pytest

from assortment_risk.baseline_analyzer import FullScanAnalyzer
from assortment_risk.graph import AssortmentGraph
from assortment_risk.indexed_analyzer import IndexedAssortmentAnalyzer
from assortment_risk.ingestion import clean_transactions, parse_product_catalog
from assortment_risk.models import (
    HouseholdExposure,
    RemovalAnalysisResult,
    SubstitutionScenario,
)
from assortment_risk.scenarios import (
    FLOAT_ABS_TOL,
    FLOAT_REL_TOL,
    compare_analysis_results,
    default_scenarios,
    verify_scenario_monotonicity,
)


RANDOM_DIFFERENTIAL_SEED: int = 20260507


def _build_randomized_synthetic_dataset(seed: int = RANDOM_DIFFERENTIAL_SEED):
    """Build a reproducible randomized synthetic dataset exercising all edge cases.

    Includes:
        - Hierarchical sub-commodity label collisions across commodities/departments
        - Missing / sentinel category labels (None composite keys)
        - Zero-degree unpurchased catalog products
        - Zero-dollar promotional purchases (QUANTITY > 0, SALES_VALUE == 0.0)
        - Duplicate (household_key, BASKET_ID, PRODUCT_ID) split basket lines
        - Multi-product baskets and repeat purchases
    """
    rng = random.Random(seed)

    dept_comm_sub_pool = [
        ("GROCERY", "FLUID MILK", "WHITE MILK"),
        ("GROCERY", "FLUID MILK", "CHOC MILK"),
        ("GROCERY", "BREAD", "WHITE"),
        ("GROCERY", "BREAD", "WHEAT"),
        ("DRUG GM", "TOYS", "MISC"),
        ("DRUG GM", "HARDWARE", "MISC"),        # intentional sub_commodity collision
        ("AUTOMOTIVE", "COUPON", "MISC"),       # intentional cross-department collision
        ("MEAT-WHSE", "COUPON", "MISC"),        # intentional commodity collision
        ("MISC. TRANS.", "NO COMMODITY DESCRIPTION", "SPECIAL"),  # missing parent commodity
        (" ", " ", " "),                        # completely blank category
    ]

    product_rows = []
    n_products = 45
    for pid in range(1, n_products + 1):
        dept, comm, sub = dept_comm_sub_pool[(pid - 1) % len(dept_comm_sub_pool)]
        product_rows.append(
            {
                "PRODUCT_ID": pid,
                "DEPARTMENT": dept,
                "COMMODITY_DESC": comm,
                "SUB_COMMODITY_DESC": sub,
                "BRAND": "Private" if pid % 3 == 0 else "National",
                "CURR_SIZE_OF_PRODUCT": " " if pid % 4 == 0 else "16 OZ",
            }
        )
    products_df = pd.DataFrame(product_rows)

    # Leave products 41..45 unpurchased (zero-degree catalog products)
    active_pool = list(range(1, 41))
    tx_rows = []
    basket_id = 10_000
    n_households = 30
    for hh in range(1, n_households + 1):
        n_baskets = rng.randint(2, 12)
        for _ in range(n_baskets):
            basket_id += 1
            n_items = rng.randint(1, 5)
            chosen_pids = rng.choices(active_pool, k=n_items)  # allows intentional duplicate (h, b, p)!
            for pid in chosen_pids:
                qty = rng.randint(1, 4)
                sales = 0.0 if rng.random() < 0.08 else round(rng.uniform(0.50, 18.00), 2)
                tx_rows.append(
                    {
                        "household_key": hh,
                        "BASKET_ID": basket_id,
                        "PRODUCT_ID": pid,
                        "QUANTITY": qty,
                        "SALES_VALUE": sales,
                    }
                )
    tx_df = pd.DataFrame(tx_rows)
    return clean_transactions(tx_df, parse_product_catalog(products_df))


class TestFalsificationLineDifferentialEquivalence:
    def test_randomized_seeded_differential_equivalence_across_30_queries(self) -> None:
        """Directly evaluates SPEC.md Falsification Line across 30 seeded queries and both granularities."""
        dataset = _build_randomized_synthetic_dataset(RANDOM_DIFFERENTIAL_SEED)
        tx_snapshot = dataset.transactions.copy(deep=True)

        graph = AssortmentGraph.from_cleaned_dataset(dataset)
        indexed = IndexedAssortmentAnalyzer(graph)
        baseline = FullScanAnalyzer(dataset)

        rng = random.Random(RANDOM_DIFFERENTIAL_SEED + 1)
        all_pids = sorted(dataset.product_catalog.keys())
        scenarios = (
            SubstitutionScenario.conservative("cons"),
            SubstitutionScenario.partial_substitution(0.0, "g0"),
            SubstitutionScenario.partial_substitution(0.25, "g25"),
            SubstitutionScenario.partial_substitution(0.50, "g50"),
            SubstitutionScenario.partial_substitution(0.75, "g75"),
            SubstitutionScenario.partial_substitution(1.0, "g100"),
            SubstitutionScenario.binary_optimistic("opt"),
        )

        # Deterministic edge queries + 30 randomized single/multi-product queries
        removal_sets: list[list[int]] = [
            [],                        # empty removal set
            [45],                      # zero-degree catalog SKU
            [9],                       # missing parent commodity SKU
            [10],                      # blank category SKU
            [5, 6, 7],                 # colliding 'MISC' across different parents
            [1, 1, 11, 21],            # duplicate selection + same category multi-removal
        ]
        for _ in range(30):
            k = rng.choice([1, 1, 2, 3, 5, 10])
            removal_sets.append(rng.sample(all_pids, k=k))

        for granularity in ("sub_commodity", "commodity"):
            for r_ids in removal_sets:
                idx_res = indexed.analyze_removal(r_ids, granularity=granularity, scenarios=scenarios)
                base_res = baseline.analyze_removal(r_ids, granularity=granularity, scenarios=scenarios)

                diffs = compare_analysis_results(
                    idx_res, base_res, rel_tol=FLOAT_REL_TOL, abs_tol=FLOAT_ABS_TOL
                )
                assert diffs == [], (
                    f"Falsification Line violated for R={r_ids}, granularity={granularity}: {diffs}"
                )
                verify_scenario_monotonicity(idx_res)

        # Verify neither analyzer mutated the cleaned transaction table or graph invariants
        pd.testing.assert_frame_equal(dataset.transactions, tx_snapshot)
        graph.verify_invariants()

    def test_differential_equivalence_on_empty_transactions(self) -> None:
        products_df = pd.DataFrame(
            [{"PRODUCT_ID": 1, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"}]
        )
        empty_tx = pd.DataFrame(
            columns=["household_key", "BASKET_ID", "PRODUCT_ID", "QUANTITY", "SALES_VALUE"]
        )
        dataset = clean_transactions(empty_tx, parse_product_catalog(products_df))
        indexed = IndexedAssortmentAnalyzer(AssortmentGraph.from_cleaned_dataset(dataset))
        baseline = FullScanAnalyzer(dataset)

        idx_res = indexed.analyze_removal([1], scenarios=default_scenarios())
        base_res = baseline.analyze_removal([1], scenarios=default_scenarios())
        assert compare_analysis_results(idx_res, base_res) == []


class TestDiscriminatingComparatorEvals:
    """Proves compare_analysis_results catches plausible broken implementations."""

    def test_comparator_catches_missed_substitute_and_tiny_risk_error(self) -> None:
        dataset = _build_randomized_synthetic_dataset(RANDOM_DIFFERENTIAL_SEED)
        graph = AssortmentGraph.from_cleaned_dataset(dataset)
        indexed = IndexedAssortmentAnalyzer(graph)
        scen = (SubstitutionScenario.partial_substitution(0.5, "g50"),)

        true_res = indexed.analyze_removal([1], granularity="sub_commodity", scenarios=scen)
        assert true_res.exposed_household_count > 0
        target_h = next(iter(true_res.household_exposures.keys()))
        orig_exp = true_res.household_exposures[target_h]

        # Simulate a plausible broken implementation with a 1e-5 risk drift
        drifted_risk = min(1.0, max(0.0, orig_exp.scenario_freq_risks["g50"] + 1e-5))
        if drifted_risk == orig_exp.scenario_freq_risks["g50"]:
            drifted_risk = orig_exp.scenario_freq_risks["g50"] - 1e-5
        broken_exp = HouseholdExposure(
            household_key=orig_exp.household_key,
            removed_product_weights=orig_exp.removed_product_weights,
            removed_product_sales=orig_exp.removed_product_sales,
            total_purchase_incidences=orig_exp.total_purchase_incidences,
            total_sales_value=orig_exp.total_sales_value,
            candidate_substitutes_by_product=orig_exp.candidate_substitutes_by_product,
            scenario_freq_risks={"g50": drifted_risk},
            scenario_sales_risks=orig_exp.scenario_sales_risks,
        )
        broken_exposures = dict(true_res.household_exposures)
        broken_exposures[target_h] = broken_exp
        broken_res = RemovalAnalysisResult(
            removed_product_ids=true_res.removed_product_ids,
            granularity=true_res.granularity,
            total_households_in_graph=true_res.total_households_in_graph,
            scenarios=true_res.scenarios,
            household_exposures=broken_exposures,
            aggregate_households_at_risk={
                "g50": sum(e.scenario_freq_risks["g50"] for e in broken_exposures.values())
            },
            aggregate_incidences_at_risk={
                "g50": sum(
                    e.removed_purchase_incidences * e.scenario_freq_risks["g50"]
                    for e in broken_exposures.values()
                )
            },
            aggregate_sales_at_risk=true_res.aggregate_sales_at_risk,
        )

        diffs = compare_analysis_results(broken_res, true_res)
        assert len(diffs) > 0
        assert any("freq_risk mismatch" in d for d in diffs)

    def test_tolerance_boundary_accepts_1e_11_and_rejects_1e_7_drift(self) -> None:
        """Verifies SPEC.md tolerances (rel_tol=1e-9, abs_tol=1e-9) neither over-reject nor under-reject."""
        dataset = _build_randomized_synthetic_dataset(RANDOM_DIFFERENTIAL_SEED)
        graph = AssortmentGraph.from_cleaned_dataset(dataset)
        indexed = IndexedAssortmentAnalyzer(graph)
        scen = (SubstitutionScenario.partial_substitution(0.5, "g50"),)
        true_res = indexed.analyze_removal([1], granularity="sub_commodity", scenarios=scen)
        target_h = next(iter(true_res.household_exposures.keys()))
        orig_exp = true_res.household_exposures[target_h]

        def _with_freq_delta(delta: float) -> RemovalAnalysisResult:
            base_val = orig_exp.scenario_freq_risks["g50"]
            new_val = base_val - delta if base_val + delta > 1.0 else base_val + delta
            mod_exp = HouseholdExposure(
                household_key=orig_exp.household_key,
                removed_product_weights=orig_exp.removed_product_weights,
                removed_product_sales=orig_exp.removed_product_sales,
                total_purchase_incidences=orig_exp.total_purchase_incidences,
                total_sales_value=orig_exp.total_sales_value,
                candidate_substitutes_by_product=orig_exp.candidate_substitutes_by_product,
                scenario_freq_risks={"g50": new_val},
                scenario_sales_risks=orig_exp.scenario_sales_risks,
            )
            exps = dict(true_res.household_exposures)
            exps[target_h] = mod_exp
            return RemovalAnalysisResult(
                removed_product_ids=true_res.removed_product_ids,
                granularity=true_res.granularity,
                total_households_in_graph=true_res.total_households_in_graph,
                scenarios=true_res.scenarios,
                household_exposures=exps,
                aggregate_households_at_risk={
                    "g50": sum(e.scenario_freq_risks["g50"] for e in exps.values())
                },
                aggregate_incidences_at_risk={
                    "g50": sum(
                        e.removed_purchase_incidences * e.scenario_freq_risks["g50"]
                        for e in exps.values()
                    )
                },
                aggregate_sales_at_risk=true_res.aggregate_sales_at_risk,
            )

        assert compare_analysis_results(_with_freq_delta(1e-11), true_res) == []
        assert len(compare_analysis_results(_with_freq_delta(1e-7), true_res)) > 0

    def test_catches_all_eight_plausible_broken_implementation_failure_modes(self) -> None:
        """Controlled mutation-style eval covering all 8 Stage 7 Section 4 failure modes:
        1. Counting the same household twice -> caught by RemovalAnalysisResult invariant.
        2. Counting transaction rows instead of distinct baskets -> caught by compare_analysis_results.
        3. Including removed products as candidate substitutes -> caught by HouseholdExposure/Result invariant.
        4. Matching categories using bare labels -> caught by compare_analysis_results.
        5. Treating missing categories as matching -> caught by compare_analysis_results.
        6. Using frequency weights for sales-weighted risk -> caught by RemovalAnalysisResult invariant.
        7. Incorrectly aggregating household-equivalent risk -> caught by RemovalAnalysisResult invariant.
        8. Numerical risk-score drift -> caught by compare_analysis_results.
        """
        products_df = pd.DataFrame(
            [
                {"PRODUCT_ID": 1, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
                {"PRODUCT_ID": 2, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
                {"PRODUCT_ID": 3, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHITE"},
                {"PRODUCT_ID": 4, "DEPARTMENT": "DRUG GM", "COMMODITY_DESC": "TOYS", "SUB_COMMODITY_DESC": "MISC"},
                {"PRODUCT_ID": 5, "DEPARTMENT": "DRUG GM", "COMMODITY_DESC": "HARDWARE", "SUB_COMMODITY_DESC": "MISC"},
                {"PRODUCT_ID": 6, "DEPARTMENT": "MISC. TRANS.", "COMMODITY_DESC": "UNKNOWN", "SUB_COMMODITY_DESC": "X"},
                {"PRODUCT_ID": 7, "DEPARTMENT": "MISC. TRANS.", "COMMODITY_DESC": "UNKNOWN", "SUB_COMMODITY_DESC": "X"},
            ]
        )
        tx_df = pd.DataFrame(
            [
                # P1 has 2 split rows in basket 100 + 1 row in basket 101 => 2 distinct baskets, 3 rows, $10
                {"household_key": 10, "BASKET_ID": 100, "PRODUCT_ID": 1, "QUANTITY": 1, "SALES_VALUE": 2.0},
                {"household_key": 10, "BASKET_ID": 100, "PRODUCT_ID": 1, "QUANTITY": 1, "SALES_VALUE": 3.0},
                {"household_key": 10, "BASKET_ID": 101, "PRODUCT_ID": 1, "QUANTITY": 1, "SALES_VALUE": 5.0},
                {"household_key": 10, "BASKET_ID": 102, "PRODUCT_ID": 2, "QUANTITY": 1, "SALES_VALUE": 4.0},
                {"household_key": 10, "BASKET_ID": 103, "PRODUCT_ID": 3, "QUANTITY": 1, "SALES_VALUE": 6.0},
                {"household_key": 10, "BASKET_ID": 104, "PRODUCT_ID": 4, "QUANTITY": 1, "SALES_VALUE": 5.0},
                {"household_key": 10, "BASKET_ID": 105, "PRODUCT_ID": 5, "QUANTITY": 1, "SALES_VALUE": 5.0},
                {"household_key": 10, "BASKET_ID": 106, "PRODUCT_ID": 6, "QUANTITY": 1, "SALES_VALUE": 3.0},
                {"household_key": 10, "BASKET_ID": 107, "PRODUCT_ID": 7, "QUANTITY": 1, "SALES_VALUE": 3.0},
            ]
        )
        dataset = clean_transactions(tx_df, parse_product_catalog(products_df))
        graph = AssortmentGraph.from_cleaned_dataset(dataset)
        indexed = IndexedAssortmentAnalyzer(graph)
        scen = (SubstitutionScenario.partial_substitution(0.5, "g50"),)

        # Ground-truth reference for removing {1, 2}
        ref_12 = indexed.analyze_removal([1, 2], granularity="sub_commodity", scenarios=scen)
        exp_12 = ref_12.household_exposures[10]

        # Mode 1 & Mode 7: Double-counting household 10 (aggregate_households_at_risk = 2 * freq_risk)
        with pytest.raises(ValueError, match="aggregate_households_at_risk"):
            RemovalAnalysisResult(
                removed_product_ids=frozenset({1, 2}),
                granularity="sub_commodity",
                total_households_in_graph=1,
                scenarios=scen,
                household_exposures={10: exp_12},
                aggregate_households_at_risk={"g50": 2.0 * exp_12.scenario_freq_risks["g50"]},
                aggregate_incidences_at_risk=ref_12.aggregate_incidences_at_risk,
                aggregate_sales_at_risk=ref_12.aggregate_sales_at_risk,
            )

        # Mode 2: Counting transaction rows (w(10,1)=3 instead of 2 distinct baskets)
        broken_row_count_exp = HouseholdExposure(
            household_key=10,
            removed_product_weights={1: 3, 2: 1},  # buggy: row count 3 instead of 2 baskets
            removed_product_sales={1: 10.0, 2: 4.0},
            total_purchase_incidences=9,
            total_sales_value=36.0,
            candidate_substitutes_by_product={1: {3: 1}, 2: {3: 1}},
            scenario_freq_risks={"g50": (3 * (1 - 0.5 * 0.25) + 1 * (1 - 0.5 * 0.5)) / 4},
            scenario_sales_risks={"g50": (10 * (1 - 0.5 * 0.25) + 4 * (1 - 0.5 * 0.5)) / 14},
        )
        broken_row_res = RemovalAnalysisResult(
            removed_product_ids=frozenset({1, 2}),
            granularity="sub_commodity",
            total_households_in_graph=1,
            scenarios=scen,
            household_exposures={10: broken_row_count_exp},
            aggregate_households_at_risk={"g50": broken_row_count_exp.scenario_freq_risks["g50"]},
            aggregate_incidences_at_risk={
                "g50": 4 * broken_row_count_exp.scenario_freq_risks["g50"]
            },
            aggregate_sales_at_risk={"g50": 14 * broken_row_count_exp.scenario_sales_risks["g50"]},
        )
        row_diffs = compare_analysis_results(broken_row_res, ref_12)
        assert any("removed_product_weights mismatch" in d for d in row_diffs)

        # Mode 3: Including simultaneously removed product 2 as substitute for product 1
        with pytest.raises(ValueError, match="cannot appear in candidate substitutes"):
            HouseholdExposure(
                household_key=10,
                removed_product_weights={1: 2, 2: 1},
                removed_product_sales={1: 10.0, 2: 4.0},
                total_purchase_incidences=8,
                total_sales_value=36.0,
                candidate_substitutes_by_product={1: {2: 1, 3: 1}, 2: {3: 1}},
                scenario_freq_risks=exp_12.scenario_freq_risks,
                scenario_sales_risks=exp_12.scenario_sales_risks,
            )

        # Mode 4: Matching bare sub_commodity "MISC" across TOYS (4) and HARDWARE (5)
        ref_4 = indexed.analyze_removal([4], granularity="sub_commodity", scenarios=scen)
        broken_bare_exp = HouseholdExposure(
            household_key=10,
            removed_product_weights={4: 1},
            removed_product_sales={4: 5.0},
            total_purchase_incidences=8,
            total_sales_value=36.0,
            candidate_substitutes_by_product={4: {5: 1}},  # false bare-label match!
            scenario_freq_risks={"g50": 0.75},
            scenario_sales_risks={"g50": 0.75},
        )
        broken_bare_res = RemovalAnalysisResult(
            removed_product_ids=frozenset({4}),
            granularity="sub_commodity",
            total_households_in_graph=1,
            scenarios=scen,
            household_exposures={10: broken_bare_exp},
            aggregate_households_at_risk={"g50": 0.75},
            aggregate_incidences_at_risk={"g50": 0.75},
            aggregate_sales_at_risk={"g50": 3.75},
        )
        bare_diffs = compare_analysis_results(broken_bare_res, ref_4)
        assert any("candidate_substitutes_by_product mismatch" in d for d in bare_diffs)

        # Mode 5: Treating missing category None (6) as matching missing category None (7)
        ref_6 = indexed.analyze_removal([6], granularity="sub_commodity", scenarios=scen)
        broken_none_exp = HouseholdExposure(
            household_key=10,
            removed_product_weights={6: 1},
            removed_product_sales={6: 3.0},
            total_purchase_incidences=8,
            total_sales_value=36.0,
            candidate_substitutes_by_product={6: {7: 1}},  # false None==None match!
            scenario_freq_risks={"g50": 0.75},
            scenario_sales_risks={"g50": 0.75},
        )
        broken_none_res = RemovalAnalysisResult(
            removed_product_ids=frozenset({6}),
            granularity="sub_commodity",
            total_households_in_graph=1,
            scenarios=scen,
            household_exposures={10: broken_none_exp},
            aggregate_households_at_risk={"g50": 0.75},
            aggregate_incidences_at_risk={"g50": 0.75},
            aggregate_sales_at_risk={"g50": 2.25},
        )
        none_diffs = compare_analysis_results(broken_none_res, ref_6)
        assert any("candidate_substitutes_by_product mismatch" in d for d in none_diffs)

        # Mode 6: Using frequency-weighted risk (14 * rho_freq) instead of sales-weighted risk for sales
        with pytest.raises(ValueError, match="aggregate_sales_at_risk"):
            RemovalAnalysisResult(
                removed_product_ids=frozenset({1, 2}),
                granularity="sub_commodity",
                total_households_in_graph=1,
                scenarios=scen,
                household_exposures={10: exp_12},
                aggregate_households_at_risk=ref_12.aggregate_households_at_risk,
                aggregate_incidences_at_risk=ref_12.aggregate_incidences_at_risk,
                aggregate_sales_at_risk={"g50": 14.0 * exp_12.scenario_freq_risks["g50"]},
            )
