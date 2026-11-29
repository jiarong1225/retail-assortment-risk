"""Automated tests for Stage 8 Streamlit application and UI helper layer.

Verifies:
1. Pure UI helpers (`ui_helpers.py`) across all 4 interaction modes (A, B, C, D)
   strictly match `AssortmentGraph`, `IndexedAssortmentAnalyzer`, and `ProductScreener`
   outputs without duplicating core math.
2. Edge-case handling: empty selections, unknown/non-integer IDs, duplicate IDs,
   zero-degree catalog SKUs, missing/sentinel categories, colliding bare category
   labels, zero-dollar promotional SKUs, and unavailable raw dataset files.
3. Read-only graph contract preserved across all UI operations.
4. End-to-end headless Streamlit execution via `streamlit.testing.v1.AppTest`
   across all 4 modes and missing-dataset fallback with zero exceptions.
"""

from __future__ import annotations

import ast
import math
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from assortment_risk.graph import AssortmentGraph
from assortment_risk.indexed_analyzer import IndexedAssortmentAnalyzer
from assortment_risk.ingestion import clean_transactions, parse_product_catalog
from assortment_risk.scenarios import FLOAT_ABS_TOL, FLOAT_REL_TOL, default_scenarios
from assortment_risk.screening import ProductScreener
from assortment_risk.ui_helpers import (
    UNCATEGORIZED_DISPLAY,
    UNCATEGORIZED_FILTER_TOKEN,
    build_catalog_taxonomy,
    build_household_substitute_detail,
    build_product_explorer_table,
    build_product_profile,
    build_screening_dataframe,
    build_sensitivity_scenarios,
    filter_screening_entries_by_status,
    parse_product_id_input,
    run_removal_view,
    run_sensitivity_view,
)


ROOT_DIR = Path(__file__).resolve().parents[1]
APP_PATH = ROOT_DIR / "app.py"


def _make_synthetic_frames() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build deterministic synthetic product and transaction DataFrames covering all UI edge cases."""
    products_df = pd.DataFrame(
        [
            {"PRODUCT_ID": 101, "DEPARTMENT": "DELI", "COMMODITY_DESC": "CHEESES", "SUB_COMMODITY_DESC": "BULK", "BRAND": "Private", "CURR_SIZE_OF_PRODUCT": "1 LB"},
            {"PRODUCT_ID": 102, "DEPARTMENT": "DELI", "COMMODITY_DESC": "CHEESES", "SUB_COMMODITY_DESC": "BULK", "BRAND": "National", "CURR_SIZE_OF_PRODUCT": "1 LB"},
            {"PRODUCT_ID": 103, "DEPARTMENT": "DELI", "COMMODITY_DESC": "CHEESES", "SUB_COMMODITY_DESC": "SLICED", "BRAND": "National", "CURR_SIZE_OF_PRODUCT": "8 OZ"},
            {"PRODUCT_ID": 201, "DEPARTMENT": "DRUG GM", "COMMODITY_DESC": "AUTO", "SUB_COMMODITY_DESC": "MISC", "BRAND": "BrandA", "CURR_SIZE_OF_PRODUCT": "16 OZ"},
            {"PRODUCT_ID": 202, "DEPARTMENT": "DRUG GM", "COMMODITY_DESC": "HARDWARE", "SUB_COMMODITY_DESC": "MISC", "BRAND": "BrandB", "CURR_SIZE_OF_PRODUCT": "16 OZ"},
            {"PRODUCT_ID": 301, "DEPARTMENT": "MISC. TRANS.", "COMMODITY_DESC": "UNKNOWN", "SUB_COMMODITY_DESC": "NONE", "BRAND": " ", "CURR_SIZE_OF_PRODUCT": " "},
            {"PRODUCT_ID": 401, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "COUPON", "SUB_COMMODITY_DESC": "PROMO", "BRAND": "Store", "CURR_SIZE_OF_PRODUCT": "1 CT"},
            {"PRODUCT_ID": 501, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "CANDY", "SUB_COMMODITY_DESC": "BARS", "BRAND": "Sweet", "CURR_SIZE_OF_PRODUCT": "2 OZ"},
        ]
    )
    tx_df = pd.DataFrame(
        [
            # H1 buys 101 (2 baskets, $8) and 103 (1 basket, $5) -> unbuffered in sub_commodity, buffered in commodity!
            {"household_key": 1, "BASKET_ID": 10, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 4.0},
            {"household_key": 1, "BASKET_ID": 11, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 4.0},
            {"household_key": 1, "BASKET_ID": 12, "PRODUCT_ID": 103, "QUANTITY": 1, "SALES_VALUE": 5.0},
            # H2 buys 101 (1 basket, $4) and 102 (1 basket, $6) -> buffered when removing [101], unbuffered when removing [101, 102]
            {"household_key": 2, "BASKET_ID": 20, "PRODUCT_ID": 101, "QUANTITY": 1, "SALES_VALUE": 4.0},
            {"household_key": 2, "BASKET_ID": 21, "PRODUCT_ID": 102, "QUANTITY": 1, "SALES_VALUE": 6.0},
            # H3 buys colliding MISC 201 and 202 + missing-category 301 + zero-dollar promo 401
            {"household_key": 3, "BASKET_ID": 30, "PRODUCT_ID": 201, "QUANTITY": 1, "SALES_VALUE": 10.0},
            {"household_key": 3, "BASKET_ID": 31, "PRODUCT_ID": 202, "QUANTITY": 1, "SALES_VALUE": 10.0},
            {"household_key": 3, "BASKET_ID": 32, "PRODUCT_ID": 301, "QUANTITY": 1, "SALES_VALUE": 3.0},
            {"household_key": 3, "BASKET_ID": 33, "PRODUCT_ID": 401, "QUANTITY": 1, "SALES_VALUE": 0.0},
            # Product 501 has 0 purchases (zero-degree catalog SKU)
        ]
    )
    return products_df, tx_df


def _make_synthetic_app_resources():
    """Build deterministic synthetic resources exercising every UI edge case."""
    products_df, tx_df = _make_synthetic_frames()
    dataset = clean_transactions(tx_df, parse_product_catalog(products_df))
    graph = AssortmentGraph.from_cleaned_dataset(dataset)
    return {
        "report": dataset.report,
        "graph": graph,
        "analyzer": IndexedAssortmentAnalyzer(graph),
        "screener": ProductScreener(graph),
        "taxonomy": build_catalog_taxonomy(graph),
    }


class TestAppArchitectureAndHelpers:
    def test_app_does_not_import_full_scan_baseline(self) -> None:
        """Interactive Streamlit app must rely on IndexedAssortmentAnalyzer, never FullScanAnalyzer."""
        tree = ast.parse(APP_PATH.read_text(encoding="utf-8"))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imported.add(node.module)
                for alias in node.names:
                    imported.add(alias.name)
        assert "FullScanAnalyzer" not in imported
        assert "assortment_risk.baseline_analyzer" not in imported

    def test_parse_product_id_input_deduplication_and_validation(self) -> None:
        res = _make_synthetic_app_resources()
        catalog = res["graph"].product_catalog

        assert parse_product_id_input("   ", catalog) == ([], [])

        ids, errs = parse_product_id_input("101, 102 101; 999999, abc, -5", catalog)
        assert ids == [101, 102]
        assert len(errs) == 2
        assert any("Non-integer" in e for e in errs)
        assert any("Unknown product ID" in e for e in errs)

    def test_mode_a_product_explorer_and_profile_edge_cases(self) -> None:
        res = _make_synthetic_app_resources()
        graph: AssortmentGraph = res["graph"]

        # Exact search including zero-degree SKU 501 and uncategorized SKU 301
        df, total, msgs = build_product_explorer_table(graph, product_id_query="101, 301, 501")
        assert msgs == []
        assert total == 3
        assert set(df["product_id"].tolist()) == {101, 301, 501}

        # Filter strictly by uncategorized commodity
        df_uncat, total_uncat, _ = build_product_explorer_table(
            graph, commodity=UNCATEGORIZED_FILTER_TOKEN
        )
        assert total_uncat == 1
        assert df_uncat.iloc[0]["product_id"] == 301
        assert df_uncat.iloc[0]["commodity"] == UNCATEGORIZED_DISPLAY

        # Detailed profiles for active, missing-category, and zero-degree SKUs
        prof_101 = build_product_profile(graph, 101)
        assert prof_101["stats"].purchasing_household_count == 2
        assert prof_101["stats"].repeat_household_count == 1
        assert prof_101["sub_commodity_peer_count"] == 1
        assert prof_101["commodity_peer_count"] == 2

        prof_301 = build_product_profile(graph, 301)
        assert prof_301["sub_commodity_key"] is None
        assert prof_301["sub_commodity_peer_count"] == 0

        prof_501 = build_product_profile(graph, 501)
        assert prof_501["activity_status"] == "zero_degree_catalog"
        assert prof_501["top_households_df"].empty

        graph.verify_invariants()

    def test_mode_b_screening_separates_activity_statuses(self) -> None:
        res = _make_synthetic_app_resources()
        screener: ProductScreener = res["screener"]

        entries, meta = screener.screen_products(
            granularity="sub_commodity",
            include_unbuffered=True,
            include_zero_degree=True,
            sort_by="rank_gap_exposure_minus_sales",
        )
        assert meta["scope_active_positive_sales_products"] == 6
        assert meta["scope_active_zero_sales_products"] == 1
        assert meta["scope_zero_degree_catalog_products"] == 1

        # Filter to positive sales only excludes promo SKU 401 and zero-degree 501
        pos_only = filter_screening_entries_by_status(entries, ["active_positive_sales"])
        df_pos = build_screening_dataframe(pos_only)
        assert 401 not in set(df_pos["product_id"].tolist())
        assert 501 not in set(df_pos["product_id"].tolist())

        # Filter to active_zero_sales isolates promo SKU 401 cleanly
        zero_sales_only = filter_screening_entries_by_status(entries, ["active_zero_sales"])
        assert [e.product_id for e in zero_sales_only] == [401]

    def test_mode_c_removal_view_matches_indexed_analyzer_and_excludes_removed_subs(self) -> None:
        res = _make_synthetic_app_resources()
        graph: AssortmentGraph = res["graph"]
        analyzer: IndexedAssortmentAnalyzer = res["analyzer"]
        scens = default_scenarios()

        # Multi-product removal [101, 102]: H1 and H2 exposed; neither 101 nor 102 may appear in subs
        view = run_removal_view(analyzer, [101, 102], granularity="sub_commodity", scenarios=scens)
        direct = analyzer.analyze_removal([101, 102], granularity="sub_commodity", scenarios=scens)
        assert view["result"] == direct
        assert view["result"].exposed_household_count == 2
        assert view["result"].unbuffered_household_count == 2  # both unbuffered in sub_commodity

        # Household 2 substitute detail must show None (102 was removed alongside 101)
        sub_h2 = build_household_substitute_detail(graph, view["result"], 2)
        assert all(pd.isna(sub_h2["candidate_substitute_id"]))

        # Under commodity granularity, H1 has substitute 103 (SLICED cheese)
        view_comm = run_removal_view(analyzer, [101, 102], granularity="commodity", scenarios=scens)
        assert view_comm["result"].unbuffered_household_count == 1
        sub_h1_comm = build_household_substitute_detail(graph, view_comm["result"], 1)
        assert sub_h1_comm["candidate_substitute_id"].tolist() == [103]

        # Zero-degree SKU 501 returns 0 exposed households cleanly
        view_zero = run_removal_view(analyzer, [501], granularity="sub_commodity", scenarios=scens)
        assert view_zero["result"].exposed_household_count == 0
        assert view_zero["households_df"].empty

        # Missing-category SKU 301 returns 1 unbuffered household with 0 spread
        view_missing = run_removal_view(analyzer, [301], granularity="sub_commodity", scenarios=scens)
        assert view_missing["result"].exposed_household_count == 1
        assert view_missing["result"].unbuffered_household_count == 1
        assert view_missing["result"].scenario_uncertainty_spread("households") == 0.0

    def test_mode_d_sensitivity_view_monotonicity_and_custom_gamma(self) -> None:
        res = _make_synthetic_app_resources()
        analyzer: IndexedAssortmentAnalyzer = res["analyzer"]

        scenarios, sel_name = build_sensitivity_scenarios(0.35)
        assert sel_name == "partial_gamma_0.35"
        assert any(s.mode == "conservative" for s in scenarios)
        assert any(s.mode == "binary_optimistic" for s in scenarios)

        sens = run_sensitivity_view(analyzer, [101], selected_gamma=0.35)
        curve = sens["curve_df"]
        assert len(curve) == 12  # 11 default grid points + 0.35

        # Commodity risk <= sub_commodity risk at every gamma for SKU 101
        for _, row in curve.iterrows():
            assert row["comm_hh_risk"] <= row["sub_hh_risk"] + FLOAT_ABS_TOL
            assert row["comm_sales_risk"] <= row["sub_sales_risk"] + FLOAT_ABS_TOL

        # Exact match against direct analyzer at selected gamma = 0.35
        direct_sub = analyzer.analyze_removal([101], granularity="sub_commodity", scenarios=sens["scenarios"])
        assert math.isclose(
            sens["result_sub_commodity"].aggregate_households_at_risk[sel_name],
            direct_sub.aggregate_households_at_risk[sel_name],
            rel_tol=FLOAT_REL_TOL,
            abs_tol=FLOAT_ABS_TOL,
        )


class TestStreamlitAppHeadlessExecution:
    """Headless end-to-end tests running app.py through Streamlit's official AppTest runner."""

    def test_app_handles_missing_dataset_files_gracefully(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        empty_dir = tmp_path / "empty_raw"
        empty_dir.mkdir()
        monkeypatch.setenv("ASSORTMENT_RISK_DATA_DIR", str(empty_dir))

        at = AppTest.from_file(str(APP_PATH), default_timeout=15)
        at.run()
        assert not at.exception
        assert len(at.error) >= 1
        assert "data/raw" in at.error[0].value

    def test_app_renders_all_four_interaction_modes_without_exceptions(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        products_df, tx_df = _make_synthetic_frames()
        products_df.to_csv(tmp_path / "product.csv", index=False)
        tx_df.to_csv(tmp_path / "transaction_data.csv", index=False)
        monkeypatch.setenv("ASSORTMENT_RISK_DATA_DIR", str(tmp_path))

        at = AppTest.from_file(str(APP_PATH), default_timeout=20)
        at.run()
        assert not at.exception

        # Mode A (default): Product Explorer + zero-degree SKU search
        assert any("Mode A" in h.value for h in at.header)
        assert len(at.info) >= 1  # methodology disclaimer shown
        at.text_input(key="mode_a_pid_query").set_value("501").run()
        assert not at.exception

        # Switch to Mode B (Assortment Risk Screening)
        at.sidebar.radio[0].set_value("B. Assortment Risk Screening").run()
        assert not at.exception
        assert any("Mode B" in h.value for h in at.header)

        # Switch to Mode C (Product Removal Analysis) with Custom input = "101, 102"
        at.sidebar.radio[0].set_value("C. Product Removal Analysis").run()
        assert not at.exception
        assert any("Mode C" in h.value for h in at.header)
        at.selectbox(key="mode_c_preset").set_value(0).run()
        at.text_input(key="mode_c_raw_ids_0").set_value("101, 102").run()
        assert not at.exception

        # Empty input handled gracefully in Mode C
        at.text_input(key="mode_c_raw_ids_0").set_value("").run()
        assert not at.exception
        assert any("at least one valid" in w.value for w in at.warning)

        # Switch to Mode D (Scenario Sensitivity Analysis) with Custom input = "101" and gamma = 0.35
        at.sidebar.radio[0].set_value("D. Scenario Sensitivity Analysis").run()
        assert not at.exception
        assert any("Mode D" in h.value for h in at.header)
        at.selectbox(key="mode_d_preset").set_value(0).run()
        at.text_input(key="mode_d_raw_ids_0").set_value("101").run()
        at.slider(key="mode_d_gamma").set_value(0.35).run()
        assert not at.exception

    def test_cached_screening_invalidates_when_dataset_changes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verifies Mode B @st.cache_data screening cannot serve stale results across different datasets."""
        dir_a = tmp_path / "dataset_a"
        dir_b = tmp_path / "dataset_b"
        dir_a.mkdir()
        dir_b.mkdir()

        prod_a, tx_a = _make_synthetic_frames()
        prod_a.to_csv(dir_a / "product.csv", index=False)
        tx_a.to_csv(dir_a / "transaction_data.csv", index=False)

        # Second dataset with a completely different active positive-sales SKU count (2 SKUs vs 6 SKUs)
        prod_b = pd.DataFrame(
            [
                {"PRODUCT_ID": 901, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "WHOLE", "BRAND": "B1", "CURR_SIZE_OF_PRODUCT": "1 GAL"},
                {"PRODUCT_ID": 902, "DEPARTMENT": "GROCERY", "COMMODITY_DESC": "MILK", "SUB_COMMODITY_DESC": "SKIM", "BRAND": "B2", "CURR_SIZE_OF_PRODUCT": "1 GAL"},
            ]
        )
        tx_b = pd.DataFrame(
            [
                {"household_key": 1, "BASKET_ID": 100, "PRODUCT_ID": 901, "QUANTITY": 1, "SALES_VALUE": 3.50},
                {"household_key": 2, "BASKET_ID": 101, "PRODUCT_ID": 902, "QUANTITY": 1, "SALES_VALUE": 4.25},
            ]
        )
        prod_b.to_csv(dir_b / "product.csv", index=False)
        tx_b.to_csv(dir_b / "transaction_data.csv", index=False)

        # Run Mode B on Dataset A -> expects 6 active positive-sales SKUs
        monkeypatch.setenv("ASSORTMENT_RISK_DATA_DIR", str(dir_a))
        at_a = AppTest.from_file(str(APP_PATH), default_timeout=20)
        at_a.run()
        at_a.sidebar.radio[0].set_value("B. Assortment Risk Screening").run()
        assert not at_a.exception
        assert at_a.metric[0].value == "6"

        # Switch to Dataset B with identical Mode B filter parameters -> must reflect 2, NOT stale 6
        monkeypatch.setenv("ASSORTMENT_RISK_DATA_DIR", str(dir_b))
        at_b = AppTest.from_file(str(APP_PATH), default_timeout=20)
        at_b.run()
        at_b.sidebar.radio[0].set_value("B. Assortment Risk Screening").run()
        assert not at_b.exception
        assert at_b.metric[0].value == "2"

    def test_mode_a_handoff_propagates_to_modes_c_and_d_without_preset_override(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """AUD-13 regression: Mode A handoff must immediately load in Mode C & D without preset override."""
        products_df, tx_df = _make_synthetic_frames()
        products_df.to_csv(tmp_path / "product.csv", index=False)
        tx_df.to_csv(tmp_path / "transaction_data.csv", index=False)
        monkeypatch.setenv("ASSORTMENT_RISK_DATA_DIR", str(tmp_path))

        at = AppTest.from_file(str(APP_PATH), default_timeout=20)
        at.run()
        assert not at.exception

        # Search for SKU 101 in Mode A and click the handoff button
        at.text_input(key="mode_a_pid_query").set_value("101").run()
        assert not at.exception
        at.button(key="mode_a_handoff_btn").click().run()
        assert not at.exception
        assert at.session_state["handoff_removal_ids"] == "101"

        # Navigate directly to Mode C: must default to Custom (0) and display "101" immediately
        at.sidebar.radio[0].set_value("C. Product Removal Analysis").run()
        assert not at.exception
        assert at.selectbox(key="mode_c_preset").value == 0
        assert at.text_input(key="mode_c_raw_ids_0").value == "101"
        # SKU 101 exposes 2 households (H1 and H2) in _make_synthetic_frames
        assert at.metric[0].value == "1"
        assert at.metric[1].value == "2"

        # Navigate directly to Mode D: must also default to Custom (0) with "101"
        at.sidebar.radio[0].set_value("D. Scenario Sensitivity Analysis").run()
        assert not at.exception
        assert at.selectbox(key="mode_d_preset").value == 0
        assert at.text_input(key="mode_d_raw_ids_0").value == "101"
        assert at.metric[0].value == "2"

    def test_mode_b_disables_unsupported_uncategorized_scope_option(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """AUD-14 regression: Mode B must not expose an Uncategorized option that silently broadens scope."""
        products_df, tx_df = _make_synthetic_frames()
        products_df.to_csv(tmp_path / "product.csv", index=False)
        tx_df.to_csv(tmp_path / "transaction_data.csv", index=False)
        monkeypatch.setenv("ASSORTMENT_RISK_DATA_DIR", str(tmp_path))

        at = AppTest.from_file(str(APP_PATH), default_timeout=20)
        at.run()
        assert not at.exception

        # Mode A supports Uncategorized (None) filtering for SKU 301's normalized None commodity
        assert UNCATEGORIZED_DISPLAY in at.selectbox(key="mode_a_comm").options

        # Mode B must NOT list Uncategorized (None) as a selectable department or commodity scope
        at.sidebar.radio[0].set_value("B. Assortment Risk Screening").run()
        assert not at.exception
        assert UNCATEGORIZED_DISPLAY not in at.selectbox(key="mode_b_dept").options
        assert UNCATEGORIZED_DISPLAY not in at.selectbox(key="mode_b_comm").options
