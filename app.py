"""Interactive Streamlit Decision-Support Application for Retail Assortment Risk Analysis.

SI 507 Fall 2026 Capstone Project:
    Retail Assortment Risk Analysis under Consumer Substitution Uncertainty.

Reuses the validated CleanedDataset, AssortmentGraph, IndexedAssortmentAnalyzer,
ProductScreener, and pure scenario modules in ``src/assortment_risk/`` without
duplicating core business logic.

Launch from repository root inside .venv:
    .venv\\Scripts\\streamlit.exe run app.py
"""

from __future__ import annotations

from pathlib import Path
import os
import sys
from typing import Any

# Ensure src-layout package is importable when launched via `streamlit run app.py`
_ROOT_DIR = Path(__file__).resolve().parent
_SRC_DIR = _ROOT_DIR / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from assortment_risk.graph import AssortmentGraph
from assortment_risk.indexed_analyzer import IndexedAssortmentAnalyzer
from assortment_risk.ingestion import CleanedDataset, load_and_clean_data
from assortment_risk.scenarios import default_scenarios
from assortment_risk.screening import ProductScreener
from assortment_risk.ui_helpers import (
    PRESET_CASE_STUDIES,
    UNCATEGORIZED_DISPLAY,
    UNCATEGORIZED_FILTER_TOKEN,
    build_catalog_taxonomy,
    build_household_substitute_detail,
    build_product_explorer_table,
    build_product_profile,
    build_screening_dataframe,
    filter_screening_entries_by_status,
    format_activity_status,
    load_benchmark_summary,
    parse_product_id_input,
    run_removal_view,
    run_sensitivity_view,
)


def _resolve_raw_data_dir() -> Path:
    override = os.environ.get("ASSORTMENT_RISK_DATA_DIR")
    return Path(override) if override else (_ROOT_DIR / "data" / "raw")


BENCHMARK_SUMMARY_PATH = _ROOT_DIR / "reports" / "benchmark_summary.json"


def _build_dataset_signature(
    product_path: Path,
    transactions_path: Path,
) -> tuple[str, int, int, str, int, int]:
    """Return lightweight (path, byte_size, mtime_ns) fingerprint for cache invalidation."""
    p_stat = product_path.stat()
    t_stat = transactions_path.stat()
    return (
        str(product_path.resolve()),
        p_stat.st_size,
        p_stat.st_mtime_ns,
        str(transactions_path.resolve()),
        t_stat.st_size,
        t_stat.st_mtime_ns,
    )


# ---------------------------------------------------------------------------
# Cached resource loaders (built ONCE per dataset signature, strictly read-only)
# ---------------------------------------------------------------------------

@st.cache_resource(show_spinner="Loading cleaned dataset and building bipartite AssortmentGraph...")
def load_app_resources(
    product_csv: str,
    transactions_csv: str,
    dataset_signature: tuple[str, int, int, str, int, int],
) -> dict[str, Any]:
    """Load CleanedDataset, build AssortmentGraph, and initialize read-only analyzers once per dataset signature."""
    dataset: CleanedDataset = load_and_clean_data(product_csv, transactions_csv)
    graph: AssortmentGraph = AssortmentGraph.from_cleaned_dataset(dataset)
    analyzer = IndexedAssortmentAnalyzer(graph)
    screener = ProductScreener(graph)
    taxonomy = build_catalog_taxonomy(graph)
    return {
        "dataset_signature": dataset_signature,
        "report": dataset.report,
        "graph": graph,
        "analyzer": analyzer,
        "screener": screener,
        "taxonomy": taxonomy,
    }


@st.cache_data(show_spinner="Running O(|E| + |P|) product screening across selected scope...")
def run_cached_screening(
    _screener: ProductScreener,
    *,
    dataset_signature: tuple[str, int, int, str, int, int],
    granularity: str,
    include_zero_degree: bool,
    department: str | None,
    commodity: str | None,
    low_sales_quantile: float | None,
    min_households: int,
    min_repeat_households: int,
    sort_by: str,
    descending: bool,
) -> tuple[list[Any], dict[str, Any]]:
    """Cache ProductScreener results keyed on dataset_signature and scalar filter parameters."""
    _ = dataset_signature  # Included in Streamlit cache key to prevent stale cross-dataset hits
    return _screener.screen_products(
        granularity=granularity,
        include_unbuffered=True,
        include_zero_degree=include_zero_degree,
        department=department,
        commodity=commodity,
        low_sales_quantile=low_sales_quantile,
        min_households=min_households,
        min_repeat_households=min_repeat_households,
        sort_by=sort_by,
        descending=descending,
        limit=None,
    )


# ---------------------------------------------------------------------------
# Shared UI helpers
# ---------------------------------------------------------------------------

def render_methodology_disclaimer() -> None:
    """Display concise economic interpretation boundaries and assumptions."""
    st.info(
        "**Analytical Interpretation & Non-Causal Scope:** "
        "Metrics strictly separate **(1) observed historical purchasing behavior**, "
        "**(2) historical exposure & same-category alternatives**, and "
        "**(3) assumption-driven scenario risk scores**. "
        "Repeated historical purchases do **not** prove consumer brand loyalty; "
        "historical co-purchases within a category do **not** prove willingness to substitute; "
        "and scenario risk totals are **not** predicted customer churn or identified causal effects.",
        icon="ℹ️",
    )


def render_missing_dataset_notice() -> None:
    """Gracefully handle missing local dunnhumby CSV files without raising raw tracebacks."""
    st.error("Required dunnhumby dataset files were not found in `data/raw/`.")
    st.markdown(
        """
        ### Dataset Setup Required
        Per project policy, raw datasets are excluded from Git. Place the unmodified
        dunnhumby *The Complete Journey* CSV files at:
        - `data/raw/product.csv`
        - `data/raw/transaction_data.csv`

        Then refresh this page. See `README.md` for acquisition and setup instructions.
        """
    )


def _taxonomy_selectboxes(
    taxonomy: dict[str, Any],
    *,
    key_prefix: str,
    include_sub_commodity: bool = True,
    include_uncategorized: bool = True,
) -> tuple[str | None, str | None, str | None]:
    """Render cascading Department / Commodity / Sub-Commodity selectors cleanly."""
    dept_options: list[tuple[str, str | None]] = [("All Departments", None)]
    dept_options.extend((d, d) for d in taxonomy["departments"])
    if include_uncategorized and taxonomy["has_uncategorized_department"]:
        dept_options.append((UNCATEGORIZED_DISPLAY, UNCATEGORIZED_FILTER_TOKEN))

    dept_labels = [lbl for lbl, _ in dept_options]
    dept_idx = st.selectbox(
        "Department",
        options=range(len(dept_labels)),
        format_func=lambda i: dept_labels[i],
        key=f"{key_prefix}_dept",
    )
    selected_dept = dept_options[dept_idx][1]

    # Commodity options conditioned on selected department
    comm_options: list[tuple[str, str | None]] = [("All Commodities", None)]
    if selected_dept is None:
        all_comms = sorted(
            {c for comms in taxonomy["dept_to_commodities"].values() for c in comms}
        )
        comm_options.extend((c, c) for c in all_comms)
        if include_uncategorized and any(taxonomy["has_uncategorized_commodity"].values()):
            comm_options.append((UNCATEGORIZED_DISPLAY, UNCATEGORIZED_FILTER_TOKEN))
    else:
        dept_key = None if selected_dept == UNCATEGORIZED_FILTER_TOKEN else selected_dept
        for c in taxonomy["dept_to_commodities"].get(dept_key, []):
            comm_options.append((c, c))
        if include_uncategorized and taxonomy["has_uncategorized_commodity"].get(dept_key, False):
            comm_options.append((UNCATEGORIZED_DISPLAY, UNCATEGORIZED_FILTER_TOKEN))

    comm_labels = [lbl for lbl, _ in comm_options]
    comm_idx = st.selectbox(
        "Commodity",
        options=range(len(comm_labels)),
        format_func=lambda i: comm_labels[i],
        key=f"{key_prefix}_comm",
    )
    selected_comm = comm_options[comm_idx][1]

    if not include_sub_commodity:
        return selected_dept, selected_comm, None

    # Sub-commodity options conditioned on (department, commodity)
    sub_options: list[tuple[str, str | None]] = [("All Sub-Commodities", None)]
    if selected_dept is not None and selected_comm is not None:
        d_k = None if selected_dept == UNCATEGORIZED_FILTER_TOKEN else selected_dept
        c_k = None if selected_comm == UNCATEGORIZED_FILTER_TOKEN else selected_comm
        for s in taxonomy["dept_comm_to_subs"].get((d_k, c_k), []):
            sub_options.append((s, s))
        if include_uncategorized and taxonomy["has_uncategorized_sub"].get((d_k, c_k), False):
            sub_options.append((UNCATEGORIZED_DISPLAY, UNCATEGORIZED_FILTER_TOKEN))
    elif selected_comm is not None:
        c_k = None if selected_comm == UNCATEGORIZED_FILTER_TOKEN else selected_comm
        matching_subs = sorted(
            {
                s
                for (_, ck), subs in taxonomy["dept_comm_to_subs"].items()
                if ck == c_k
                for s in subs
            }
        )
        sub_options.extend((s, s) for s in matching_subs)
    elif selected_dept is not None:
        d_k = None if selected_dept == UNCATEGORIZED_FILTER_TOKEN else selected_dept
        matching_subs = sorted(
            {
                s
                for (dk, _), subs in taxonomy["dept_comm_to_subs"].items()
                if dk == d_k
                for s in subs
            }
        )
        sub_options.extend((s, s) for s in matching_subs)
    else:
        # Avoid rendering 2,381 sub-commodities unconditionally unless filtered by dept/comm
        sub_options = [("Filter by Department or Commodity to narrow Sub-Commodity", None)]

    sub_labels = [lbl for lbl, _ in sub_options]
    sub_idx = st.selectbox(
        "Sub-Commodity",
        options=range(len(sub_labels)),
        format_func=lambda i: sub_labels[i],
        key=f"{key_prefix}_sub",
    )
    selected_sub = sub_options[sub_idx][1]
    return selected_dept, selected_comm, selected_sub


def _shared_removal_selector(
    graph: AssortmentGraph,
    taxonomy: dict[str, Any],
    *,
    key_prefix: str,
) -> tuple[list[int], list[str]]:
    """Shared input widget for single- and multi-product removal sets (Modes C and D)."""
    preset_labels = ["Custom Product ID Input"] + [p.label for p in PRESET_CASE_STUDIES]
    preset_key = f"{key_prefix}_preset"
    custom_input_key = f"{key_prefix}_raw_ids_0"
    pending_modes: set[str] = set(st.session_state.get("handoff_pending_modes", set()))
    handoff_ids: str | None = st.session_state.get("handoff_removal_ids")

    # Apply Mode A handoff immediately without overriding later manual preset selection
    if handoff_ids and key_prefix in pending_modes:
        st.session_state[preset_key] = 0
        st.session_state[custom_input_key] = handoff_ids
        pending_modes.discard(key_prefix)
        st.session_state["handoff_pending_modes"] = pending_modes
    elif preset_key not in st.session_state:
        st.session_state[preset_key] = 0 if handoff_ids else 1

    preset_choice = st.selectbox(
        "Load a Reproducible Stage 6 Case Study (or choose Custom)",
        options=range(len(preset_labels)),
        format_func=lambda i: preset_labels[i],
        key=preset_key,
    )

    if preset_choice > 0:
        preset = PRESET_CASE_STUDIES[preset_choice - 1]
        default_id_text = ", ".join(str(pid) for pid in preset.product_ids)
        st.caption(f"**Preset Context:** {preset.summary}")
        raw_ids = st.text_input(
            "Product IDs to Hypothetically Remove (comma- or space-separated)",
            value=default_id_text,
            help="Enter one or more catalog PRODUCT_ID integers. Duplicates are deduplicated automatically.",
            key=f"{key_prefix}_raw_ids_{preset_choice}",
        )
    else:
        if custom_input_key not in st.session_state:
            st.session_state[custom_input_key] = handoff_ids or "833598, 845975"
        if handoff_ids and st.session_state.get(custom_input_key) == handoff_ids:
            st.caption(f"**Loaded from Product Explorer Handoff:** `PRODUCT_ID = {handoff_ids}`")
        raw_ids = st.text_input(
            "Product IDs to Hypothetically Remove (comma- or space-separated)",
            help="Enter one or more catalog PRODUCT_ID integers. Duplicates are deduplicated automatically.",
            key=custom_input_key,
        )

    # Optional category-scoped helper picker (never loads all 92k SKUs into a widget)
    with st.expander("Optional: Append SKUs from a Selected Department / Commodity"):
        c1, c2 = st.columns(2)
        with c1:
            picker_dept = st.selectbox(
                "Picker Department",
                options=["(None)"] + taxonomy["departments"],
                key=f"{key_prefix}_pick_dept",
            )
        picker_comm_opts = (
            ["(All)"] + taxonomy["dept_to_commodities"].get(picker_dept, [])
            if picker_dept != "(None)"
            else ["(Select Department first)"]
        )
        with c2:
            picker_comm = st.selectbox(
                "Picker Commodity",
                options=picker_comm_opts,
                key=f"{key_prefix}_pick_comm",
            )
        extra_ids: list[int] = []
        if picker_dept != "(None)":
            comm_filter = None if picker_comm in ("(All)", "(Select Department first)") else picker_comm
            df_pick, n_pick, _ = build_product_explorer_table(
                graph,
                department=picker_dept,
                commodity=comm_filter,
                sort_by="purchasing_household_count",
                descending=True,
                limit=50,
            )
            if not df_pick.empty:
                st.caption(
                    f"Showing top {len(df_pick)} of {n_pick:,} matching SKUs by household reach."
                )
                options_map = {
                    int(r["product_id"]): (
                        f"{int(r['product_id'])} | {r['sub_commodity']} | "
                        f"{int(r['purchasing_household_count'])} HH | ${float(r['total_sales_value']):,.2f}"
                    )
                    for _, r in df_pick.iterrows()
                }
                extra_ids = st.multiselect(
                    "Additional SKUs to include in removal set R",
                    options=list(options_map.keys()),
                    format_func=lambda pid: options_map[pid],
                    key=f"{key_prefix}_pick_multi",
                )

    parsed_ids, errors = parse_product_id_input(raw_ids, graph.product_catalog)
    combined_ids: list[int] = list(parsed_ids)
    for pid in extra_ids:
        if pid not in combined_ids:
            combined_ids.append(pid)
    return combined_ids, errors


# ---------------------------------------------------------------------------
# Mode A: Product Explorer
# ---------------------------------------------------------------------------

def render_mode_product_explorer(resources: dict[str, Any]) -> None:
    """Mode A: Catalog search, hierarchical filters, and SKU purchasing profiles."""
    graph: AssortmentGraph = resources["graph"]
    taxonomy: dict[str, Any] = resources["taxonomy"]

    st.header("Mode A — Product Explorer")
    st.caption(
        "Inspect individual catalog SKUs, hierarchical composite categories, observed purchasing "
        "footprints, and repeat-purchasing household counts directly from `AssortmentGraph`."
    )

    col_f1, col_f2, col_f3 = st.columns([1.2, 1.2, 1.0])
    with col_f1:
        pid_query = st.text_input(
            "Search by Product ID (exact or comma-separated)",
            value="",
            placeholder="e.g. 819089, 873026, 30937, 1082185",
            key="mode_a_pid_query",
        )
        brand_query = st.text_input(
            "Keyword Filter (Brand / Category / Size)",
            value="",
            placeholder="e.g. BANANA, CHEESE, Private",
            key="mode_a_keyword",
        )
    with col_f2:
        dept, comm, sub = _taxonomy_selectboxes(taxonomy, key_prefix="mode_a", include_sub_commodity=True)
    with col_f3:
        activity_filter = st.selectbox(
            "Activity Status",
            options=["all", "active_positive_sales", "active_zero_sales", "zero_degree_catalog"],
            format_func=lambda s: "All Catalog SKUs" if s == "all" else format_activity_status(s),
            key="mode_a_activity",
        )
        sort_by = st.selectbox(
            "Sort Matches By",
            options=[
                "purchasing_household_count",
                "repeat_household_count",
                "total_sales_value",
                "total_purchase_incidences",
                "repeat_household_share",
                "product_id",
            ],
            key="mode_a_sort",
        )
        max_rows = st.slider("Max Table Rows Displayed", min_value=20, max_value=250, value=100, step=10)

    df, total_matches, messages = build_product_explorer_table(
        graph,
        product_id_query=pid_query,
        department=dept,
        commodity=comm,
        sub_commodity=sub,
        brand_query=brand_query,
        activity_filter=activity_filter,
        sort_by=sort_by,
        descending=True,
        limit=max_rows,
    )

    for msg in messages:
        st.warning(msg)

    if df.empty:
        st.info("No catalog products matched the current filter criteria.")
        return

    st.subheader(f"Matching Catalog Products (Showing {len(df):,} of {total_matches:,})")
    st.dataframe(df, width="stretch", hide_index=True)

    # Single-SKU detailed profile inspector (bounded to currently displayed rows)
    displayed_pids = [int(x) for x in df["product_id"].tolist()]
    selected_pid = st.selectbox(
        "Inspect Detailed Product Profile",
        options=displayed_pids,
        format_func=lambda pid: (
            f"PRODUCT_ID {pid} — {graph.get_product(pid).sub_commodity or UNCATEGORIZED_DISPLAY}"
        ),
        key="mode_a_inspect_pid",
    )

    profile = build_product_profile(graph, selected_pid, top_households_limit=25)
    stats = profile["stats"]
    rec = profile["record"]

    st.markdown(f"### Detailed Profile: `PRODUCT_ID = {selected_pid}` ({profile['activity_label']})")
    if st.button(f"Send PRODUCT_ID {selected_pid} to Custom Removal Input (Modes C & D)", key="mode_a_handoff_btn"):
        st.session_state["handoff_removal_ids"] = str(selected_pid)
        st.session_state["handoff_pending_modes"] = {"mode_c", "mode_d"}
        st.success(
            f"Saved `PRODUCT_ID = {selected_pid}` for Custom input in Modes C and D. "
            "Switch to Mode C or Mode D to inspect it directly."
        )
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Purchasing Households (d_P)", f"{stats.purchasing_household_count:,}")
    k2.metric(
        "Repeat Households (w >= 2)",
        f"{stats.repeat_household_count:,}",
        delta=f"{profile['repeat_household_share'] * 100:.1f}% of buyers",
        delta_color="off",
    )
    k3.metric("Purchase Incidences", f"{stats.total_purchase_incidences:,}")
    k4.metric("Historical Sales", f"${stats.total_sales_value:,.2f}")
    k5.metric("Sub-Commodity Peers", f"{profile['sub_commodity_peer_count']:,}")

    meta_col1, meta_col2 = st.columns(2)
    with meta_col1:
        st.markdown(
            f"- **Composite `sub_commodity` Key:** `{profile['sub_commodity_key_label']}` "
            f"(`{profile['sub_commodity_peer_count']:,}` other catalog SKUs)\n"
            f"- **Composite `commodity` Key:** `{profile['commodity_key_label']}` "
            f"(`{profile['commodity_peer_count']:,}` other catalog SKUs)"
        )
    with meta_col2:
        st.markdown(
            f"- **Brand / Size:** `{rec.brand or UNCATEGORIZED_DISPLAY}` / `{rec.size or UNCATEGORIZED_DISPLAY}`\n"
            f"- **Avg Incidences per Buyer:** `{profile['avg_incidences_per_buyer']:.2f}` | "
            f"**Avg Sales / Incidence:** `${profile['avg_sales_per_incidence']:.2f}`"
        )

    if stats.purchasing_household_count == 0:
        st.info("This is a zero-degree catalog SKU with 0 cleaned transactions (`QUANTITY > 0`).")
    else:
        if profile["sub_commodity_key"] is None:
            st.warning(
                "This SKU has a missing/sentinel composite category key (`None`). Under `SPEC.md` Rule R4–R5, "
                "it has no eligible same-category candidate substitutes."
            )
        with st.expander(
            f"Top Purchasing Households (Showing {len(profile['top_households_df'])} of {profile['total_purchasing_households']:,})"
        ):
            st.caption(
                "Observed historical distinct-basket counts per household. Repeat purchasing is an "
                "observed descriptive count and must NOT be interpreted as proven consumer loyalty."
            )
            st.dataframe(profile["top_households_df"], width="stretch", hide_index=True)


# ---------------------------------------------------------------------------
# Mode B: Assortment Risk Screening
# ---------------------------------------------------------------------------

def render_mode_risk_screening(resources: dict[str, Any]) -> None:
    """Mode B: Low-selling SKU screening, sales-vs-exposure rank gaps, and unbuffered exposure."""
    screener: ProductScreener = resources["screener"]
    taxonomy: dict[str, Any] = resources["taxonomy"]

    st.header("Mode B — Assortment Risk Screening")
    st.caption(
        "Screen catalog SKUs by historical dollar sales, household reach, repeat purchasing, "
        "and exact single-product unbuffered exposure (`ProductScreener`, `O(|E| + |P| log |P|)`). "
        "Low-selling SKUs exhibit heterogeneous exposure patterns; unbuffered comparisons depend on "
        "purchasing-household-count composition and category granularity rather than sales rank alone."
    )

    c1, c2, c3 = st.columns([1.2, 1.1, 1.1])
    with c1:
        dept, comm, _ = _taxonomy_selectboxes(
            taxonomy,
            key_prefix="mode_b",
            include_sub_commodity=False,
            include_uncategorized=False,
        )
        st.caption(
            "Named department/commodity scope (uncategorized SKUs remain included under "
            "'All Departments' / 'All Commodities' and can be filtered directly in Mode A)."
        )
        granularity = st.radio(
            "Candidate Substitute Category Granularity",
            options=["sub_commodity", "commodity"],
            horizontal=True,
            key="mode_b_gran",
        )
    with c2:
        use_low_sales = st.checkbox("Restrict to Low-Selling SKUs (Active Sales Quantile)", value=True)
        low_sales_q = (
            st.slider("Low-Sales Quantile Cutoff (Active SKUs)", 0.10, 1.00, 0.50, 0.05)
            if use_low_sales
            else None
        )
        min_hh = st.number_input("Minimum Purchasing Households", min_value=0, max_value=2500, value=5, step=1)
        min_rep = st.number_input("Minimum Repeat Households (w >= 2)", min_value=0, max_value=2500, value=0, step=1)
    with c3:
        selected_statuses = st.multiselect(
            "Include Activity Statuses (Explicit Separation)",
            options=["active_positive_sales", "active_zero_sales", "zero_degree_catalog"],
            default=["active_positive_sales"],
            format_func=format_activity_status,
            help=(
                "Separates positive-sales retail merchandise from zero-dollar promotional/coupon "
                "lines (`active_zero_sales`) and unpurchased catalog SKUs (`zero_degree_catalog`)."
            ),
        )
        sort_by = st.selectbox(
            "Sort Results By",
            options=[
                "rank_gap_exposure_minus_sales",
                "unbuffered_household_count",
                "unbuffered_household_share",
                "purchasing_household_count",
                "repeat_household_count",
                "total_sales_value",
            ],
            key="mode_b_sort",
        )
        display_limit = st.slider("Rows Displayed in Table", 20, 250, 75, 5, key="mode_b_limit")

    if not selected_statuses:
        st.warning("Select at least one Activity Status to screen products.")
        return

    include_zero_degree = "zero_degree_catalog" in selected_statuses

    entries, meta = run_cached_screening(
        screener,
        dataset_signature=resources["dataset_signature"],
        granularity=granularity,
        include_zero_degree=include_zero_degree,
        department=dept,
        commodity=comm,
        low_sales_quantile=low_sales_q,
        min_households=int(min_hh),
        min_repeat_households=int(min_rep),
        sort_by=sort_by,
        descending=True,
    )

    filtered_entries = filter_screening_entries_by_status(entries, selected_statuses)
    df_all = build_screening_dataframe(filtered_entries)

    # Scope KPI banner clearly separating the 3 activity statuses
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Active Positive-Sales SKUs", f"{meta['scope_active_positive_sales_products']:,}")
    k2.metric("Active Zero-Sales Promo SKUs", f"{meta['scope_active_zero_sales_products']:,}")
    k3.metric("Zero-Degree Catalog SKUs", f"{meta['scope_zero_degree_catalog_products']:,}")
    cutoff_txt = (
        f"${meta['quantile_sales_threshold']:,.2f}"
        if meta["quantile_sales_threshold"] is not None
        else "None"
    )
    k4.metric("Active Sales Cutoff", cutoff_txt)
    k5.metric("Matched SKUs (Selected Status)", f"{len(filtered_entries):,}")

    if df_all.empty:
        st.info("No products matched the selected screening thresholds and activity statuses.")
        return

    st.subheader(f"Top Screened Products (Showing {min(len(df_all), display_limit):,} of {len(df_all):,})")
    st.caption(
        "`rank_gap_exposure_minus_sales = sales_rank - exposure_rank` (positive values indicate "
        "substantially higher household-reach standing than dollar-sales standing within the active scope). "
        "`unbuffered_household_count` is exact single-product unbuffered exposure."
    )
    st.dataframe(df_all.head(display_limit), width="stretch", hide_index=True)

    # Diagnostic Scatter Plot: Sales Rank vs Exposure Rank colored by Unbuffered Share
    plot_df = df_all.dropna(subset=["sales_rank", "exposure_rank", "unbuffered_household_share"]).head(500)
    if not plot_df.empty:
        st.subheader("Visual Comparison: Sales Rank vs. Household Exposure Rank (Top 500 Matched SKUs)")
        fig, ax = plt.subplots(figsize=(9.5, 4.4), dpi=130)
        sc = ax.scatter(
            plot_df["sales_rank"],
            plot_df["exposure_rank"],
            c=plot_df["unbuffered_household_share"] * 100.0,
            cmap="viridis",
            alpha=0.78,
            s=28,
            edgecolors="none",
        )
        cbar = fig.colorbar(sc, ax=ax)
        cbar.set_label("Unbuffered Buyer Share (%)")
        ax.set_xlabel("Dollar-Sales Rank (1 = Highest Sales; Right = Lower Sales)")
        ax.set_ylabel("Household Exposure Rank (1 = Highest Reach; Top = Higher Reach)")
        ax.invert_yaxis()
        ax.set_title(
            f"Overlooked Low-Sales SKUs Appear Toward Upper-Right ({granularity} granularity)\n"
            "Descriptive Historical Exposure Only — Not Predicted Churn"
        )
        ax.grid(alpha=0.25)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        fig.tight_layout()
        st.pyplot(fig)
        plt.close(fig)


# ---------------------------------------------------------------------------
# Mode C: Product Removal Analysis
# ---------------------------------------------------------------------------

def render_mode_removal_analysis(resources: dict[str, Any]) -> None:
    """Mode C: Single- and multi-product removal simulation via IndexedAssortmentAnalyzer."""
    graph: AssortmentGraph = resources["graph"]
    analyzer: IndexedAssortmentAnalyzer = resources["analyzer"]
    taxonomy: dict[str, Any] = resources["taxonomy"]

    st.header("Mode C — Single- & Multi-Product Removal Analysis")
    st.caption(
        "Simulate hypothetical removal of one or multiple SKUs simultaneously using "
        "`IndexedAssortmentAnalyzer`. Deduplicates exposed households, excludes all simultaneously "
        "removed items from candidate substitutes, and reports observed exposure alongside scenario risk."
    )

    col_in, col_opt = st.columns([2.2, 1.0])
    with col_in:
        removal_ids, errors = _shared_removal_selector(graph, taxonomy, key_prefix="mode_c")
    with col_opt:
        granularity = st.radio(
            "Category Granularity",
            options=["sub_commodity", "commodity"],
            key="mode_c_gran",
            help="Composite hierarchical key: (dept, comm, sub_comm) or (dept, comm).",
        )
        max_hh_rows = st.slider(
            "Max Exposed Households Displayed",
            min_value=10,
            max_value=200,
            value=50,
            step=10,
            key="mode_c_hh_limit",
        )

    for err in errors:
        st.error(err)

    if not removal_ids:
        st.warning("Enter or select at least one valid catalog `PRODUCT_ID` to run removal analysis.")
        return

    view = run_removal_view(
        analyzer,
        removal_ids,
        granularity=granularity,
        scenarios=default_scenarios(),
        max_household_rows=max_hh_rows,
    )
    res = view["result"]

    # Section 1: Strictly Observed Historical Exposure
    st.subheader("1. Observed Historical Exposure (Descriptive — No Substitution Assumptions)")
    o1, o2, o3, o4, o5 = st.columns(5)
    o1.metric("Removed SKUs (|R|)", f"{len(res.removed_product_ids):,}")
    o2.metric(
        "Exposed Households |E(R)|",
        f"{res.exposed_household_count:,}",
        delta=f"{res.exposed_household_rate * 100:.2f}% of {res.total_households_in_graph:,} HH",
        delta_color="off",
    )
    unbuf_pct = (
        (res.unbuffered_household_count / res.exposed_household_count * 100.0)
        if res.exposed_household_count > 0
        else 0.0
    )
    o3.metric(
        "Unbuffered Households",
        f"{res.unbuffered_household_count:,}",
        delta=f"{unbuf_pct:.1f}% of exposed",
        delta_color="off",
    )
    o4.metric("Removed Purchase Incidences", f"{res.total_removed_incidences:,}")
    o5.metric("Removed Historical Sales", f"${res.total_removed_sales:,.2f}")

    # Section 2: Assumption-Driven Scenario Risk Summary
    st.subheader("2. Assumption-Driven Scenario Risk Summary (Not Causal Churn)")
    cons_name = next(s.name for s in res.scenarios if s.mode == "conservative")
    mid_name = next(
        s.name
        for s in res.scenarios
        if s.mode == "partial_substitution" and s.gamma is not None and abs(s.gamma - 0.50) < 1e-9
    )
    opt_name = next(s.name for s in res.scenarios if s.mode == "binary_optimistic")
    cons = res.aggregate_households_at_risk[cons_name]
    mid = res.aggregate_households_at_risk[mid_name]
    opt = res.aggregate_households_at_risk[opt_name]
    s_cons = res.aggregate_sales_at_risk[cons_name]
    s_mid = res.aggregate_sales_at_risk[mid_name]
    s_opt = res.aggregate_sales_at_risk[opt_name]

    r1, r2, r3, r4 = st.columns(4)
    r1.metric("Household-Eq Risk (Opt → Cons)", f"{opt:,.2f} → {cons:,.2f}", delta=f"Spread: {res.scenario_uncertainty_spread('households'):,.2f}", delta_color="off")
    r2.metric("Household-Eq Risk (gamma = 0.50)", f"{mid:,.2f}")
    r3.metric("Historical Sales-at-Risk (Opt → Cons)", f"${s_opt:,.2f} → ${s_cons:,.2f}")
    r4.metric("Historical Sales-at-Risk (gamma = 0.50)", f"${s_mid:,.2f}")

    tab_skus, tab_scen, tab_hh = st.tabs(
        [
            f"Removed SKUs ({len(view['removed_skus_df'])})",
            "Scenario Breakdown Table",
            f"Exposed Households & Candidate Substitutes ({view['total_exposed_households']:,})",
        ]
    )

    with tab_skus:
        st.dataframe(view["removed_skus_df"], width="stretch", hide_index=True)

    with tab_scen:
        st.dataframe(view["scenario_summary_df"], width="stretch", hide_index=True)

    with tab_hh:
        if res.exposed_household_count == 0:
            st.info(
                "Zero households historically purchased any product in the selected removal set `R` "
                "(e.g., zero-degree catalog SKU). All exposure and scenario risk values are `0.0`."
            )
        else:
            st.caption(
                f"Displaying top {len(view['households_df']):,} of {view['total_exposed_households']:,} "
                "exposed households (ordered by unbuffered status, removed incidences, and removed sales)."
            )
            st.dataframe(view["households_df"], width="stretch", hide_index=True)

            # Single-household candidate substitute drill-down
            selected_h = st.selectbox(
                "Inspect Remaining Historical Same-Category Candidate Substitutes for Household",
                options=view["ordered_exposed_household_ids"],
                format_func=lambda h: (
                    f"Household {h} — {res.household_exposures[h].removed_purchase_incidences} removed incidences, "
                    f"{len(res.household_exposures[h].all_candidate_substitutes)} candidate substitutes"
                ),
                key="mode_c_inspect_hh",
            )
            sub_df = build_household_substitute_detail(graph, res, selected_h)
            st.caption(
                "All products in `R` are strictly excluded from candidate substitutes; missing "
                "composite category keys (`None`) yield zero candidate substitutes."
            )
            st.dataframe(sub_df, width="stretch", hide_index=True)


# ---------------------------------------------------------------------------
# Mode D: Scenario Sensitivity Analysis
# ---------------------------------------------------------------------------

def render_mode_sensitivity_analysis(resources: dict[str, Any]) -> None:
    """Mode D: Adjustable gamma sensitivity, granularity comparison, and visual curves."""
    graph: AssortmentGraph = resources["graph"]
    analyzer: IndexedAssortmentAnalyzer = resources["analyzer"]
    taxonomy: dict[str, Any] = resources["taxonomy"]

    st.header("Mode D — Scenario & Category Granularity Sensitivity Analysis")
    st.caption(
        "Compare Conservative, Binary Optimistic, and Parametric Partial-Substitution scenarios "
        "across `gamma in [0, 1]` and side-by-side hierarchical granularities (`sub_commodity` vs. `commodity`)."
    )

    col_in, col_g = st.columns([2.2, 1.0])
    with col_in:
        removal_ids, errors = _shared_removal_selector(graph, taxonomy, key_prefix="mode_d")
    with col_g:
        selected_gamma = st.slider(
            "Assumed Substitution-Willingness Parameter (gamma)",
            min_value=0.00,
            max_value=1.00,
            value=0.50,
            step=0.05,
            help=(
                "Analyst-specified modeling sensitivity parameter in [0, 1]: "
                "r_gamma(h, p) = 1 - gamma * b(h, p; R). Not an empirically estimated probability."
            ),
            key="mode_d_gamma",
        )

    for err in errors:
        st.error(err)

    if not removal_ids:
        st.warning("Enter or select at least one valid catalog `PRODUCT_ID` to run sensitivity analysis.")
        return

    sens = run_sensitivity_view(analyzer, removal_ids, selected_gamma=selected_gamma)
    res_sub = sens["result_sub_commodity"]
    res_comm = sens["result_commodity"]
    sel_name = sens["selected_scenario_name"]
    opt_name = sens["optimistic_name"]
    cons_name = sens["conservative_name"]
    curve_df = sens["curve_df"]

    # KPI Comparison Strip
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Exposed Households |E(R)|", f"{res_sub.exposed_household_count:,}")
    k2.metric(
        "Unbuffered HH (sub → comm)",
        f"{res_sub.unbuffered_household_count:,} → {res_comm.unbuffered_household_count:,}",
        delta=f"{res_comm.unbuffered_household_count - res_sub.unbuffered_household_count:+,} under commodity",
        delta_color="off",
    )
    k3.metric(
        f"HH-Eq Risk at gamma={selected_gamma:.2f} (sub / comm)",
        f"{res_sub.aggregate_households_at_risk[sel_name]:,.2f} / {res_comm.aggregate_households_at_risk[sel_name]:,.2f}",
    )
    k4.metric(
        f"Sales-at-Risk at gamma={selected_gamma:.2f} (sub / comm)",
        f"${res_sub.aggregate_sales_at_risk[sel_name]:,.2f} / ${res_comm.aggregate_sales_at_risk[sel_name]:,.2f}",
    )

    if res_sub.exposed_household_count == 0:
        st.info("Zero exposed households for the selected removal set `R`. Sensitivity curves are identically `0.0`.")
    else:
        fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.4), dpi=130)

        # Panel 1: Household-Equivalent Risk vs gamma
        axes[0].plot(
            curve_df["gamma"], curve_df["sub_hh_risk"],
            marker="o", linewidth=2, color="#2B6CB0", label="Parametric (sub_commodity)",
        )
        axes[0].plot(
            curve_df["gamma"], curve_df["comm_hh_risk"],
            marker="s", linewidth=2, color="#2F855A", label="Parametric (commodity)",
        )
        axes[0].axhline(
            res_sub.aggregate_households_at_risk[cons_name],
            color="#C53030", linestyle="--", linewidth=1.4, label="Conservative (Within-Model Upper Bound)",
        )
        axes[0].axhline(
            res_sub.aggregate_households_at_risk[opt_name],
            color="#2B6CB0", linestyle=":", linewidth=1.4, label="Binary Optimistic (sub_commodity, Within-Model Lower)",
        )
        axes[0].axhline(
            res_comm.aggregate_households_at_risk[opt_name],
            color="#2F855A", linestyle=":", linewidth=1.4, label="Binary Optimistic (commodity, Within-Model Lower)",
        )
        axes[0].axvline(selected_gamma, color="#D69E2E", linestyle="-.", linewidth=1.3, label=f"Selected gamma = {selected_gamma:.2f}")
        axes[0].set_title("Household-Equivalent Risk vs. gamma\n(Within-Model Sensitivity, Not Causal Churn)")
        axes[0].set_xlabel("Assumed Substitution-Willingness Parameter (gamma)")
        axes[0].set_ylabel("Scenario-Weighted Households at Risk")
        axes[0].set_xlim(-0.02, 1.02)
        axes[0].set_ylim(0, max(res_sub.exposed_household_count * 1.12, 1.0))
        axes[0].grid(alpha=0.25)
        axes[0].spines["top"].set_visible(False)
        axes[0].spines["right"].set_visible(False)
        axes[0].legend(loc="lower left", fontsize=7.8)

        # Panel 2: Historical Sales-at-Risk vs gamma
        axes[1].plot(
            curve_df["gamma"], curve_df["sub_sales_risk"],
            marker="o", linewidth=2, color="#2B6CB0", label="Parametric (sub_commodity)",
        )
        axes[1].plot(
            curve_df["gamma"], curve_df["comm_sales_risk"],
            marker="s", linewidth=2, color="#2F855A", label="Parametric (commodity)",
        )
        axes[1].axhline(
            res_sub.aggregate_sales_at_risk[cons_name],
            color="#C53030", linestyle="--", linewidth=1.4, label="Conservative (Within-Model Upper Bound)",
        )
        axes[1].axhline(
            res_sub.aggregate_sales_at_risk[opt_name],
            color="#2B6CB0", linestyle=":", linewidth=1.4, label="Binary Optimistic (sub_commodity, Within-Model Lower)",
        )
        axes[1].axhline(
            res_comm.aggregate_sales_at_risk[opt_name],
            color="#2F855A", linestyle=":", linewidth=1.4, label="Binary Optimistic (commodity, Within-Model Lower)",
        )
        axes[1].axvline(selected_gamma, color="#D69E2E", linestyle="-.", linewidth=1.3, label=f"Selected gamma = {selected_gamma:.2f}")
        axes[1].set_title("Historical Sales-at-Risk ($) vs. gamma\n(Separately Sales-Weighted per SPEC.md)")
        axes[1].set_xlabel("Assumed Substitution-Willingness Parameter (gamma)")
        axes[1].set_ylabel("Scenario-Weighted Historical Sales ($)")
        axes[1].set_xlim(-0.02, 1.02)
        axes[1].set_ylim(0, max(res_sub.total_removed_sales * 1.12, 1.0))
        axes[1].grid(alpha=0.25)
        axes[1].spines["top"].set_visible(False)
        axes[1].spines["right"].set_visible(False)
        axes[1].legend(loc="lower left", fontsize=7.8)

        fig.tight_layout()
        st.pyplot(fig)
        plt.close(fig)

    st.subheader("Side-by-Side Scenario & Granularity Comparison Table")
    st.dataframe(sens["comparison_df"], width="stretch", hide_index=True)

    with st.expander("Modeling Assumptions, Limitations, and Verified Stage 7 Engine Performance"):
        st.markdown(
            """
            **Explicit Modeling Limitations (`SPEC.md` Section 1.2 & Section 4.4):**
            1. `gamma` is an analyst-specified sensitivity parameter, **not** an estimated discrete-choice or cross-price-elasticity parameter.
            2. Multi-SKU removals treat each removed item's historical alternative ratio independently without shelf-capacity or budget-reallocation competition.
            3. Only within-composite-category historical purchases at the observed retailer are considered; cross-category switching, pricing, promotions, stockouts, and store switching are unobserved.
            4. The Conservative–Optimistic interval bounds risk strictly **within this parametric modeling framework**, not real-world empirical customer churn.
            """
        )
        bench = load_benchmark_summary(BENCHMARK_SUMMARY_PATH)
        if bench is not None:
            be = bench["amortized_breakeven"]
            mix = be["workloads"]["mixed_interactive_workload"]
            st.markdown(
                f"**Verified Stage 7 Engine Evidence (`reports/benchmark_summary.json`):** "
                f"One-time `AssortmentGraph` build median = **`{be['build_cost_indexed_s']:.2f}s`** "
                f"(cached once per app session via `@st.cache_resource`), vs. `FullScanAnalyzer` init = "
                f"`{be['build_cost_baseline_s']:.5f}s`. Analytical mixed interactive workload median query time: "
                f"**`{mix['t_index_median_s'] * 1000:.2f} ms`** (Indexed) vs. **`{mix['t_full_median_s']:.2f}s`** (FullScan), "
                f"breaking even at **`n* = {mix['breakeven']['breakeven_n']}` queries** with **0 discrepancies** "
                "across all 22 benchmarked conditions."
            )


# ---------------------------------------------------------------------------
# Application Entry Point
# ---------------------------------------------------------------------------

def main() -> None:
    st.set_page_config(
        page_title="Retail Assortment Risk Analysis",
        page_icon="📊",
        layout="wide",
    )

    st.title("Retail Assortment Risk Analysis under Consumer Substitution Uncertainty")
    st.caption(
        "SI 507 Capstone Decision-Support Application — Weighted Bipartite Graph (`AssortmentGraph`) "
        "and Scenario-Based Exposure Sensitivity Analysis"
    )

    raw_dir = _resolve_raw_data_dir()
    raw_product_path = raw_dir / "product.csv"
    raw_transactions_path = raw_dir / "transaction_data.csv"

    if not raw_product_path.is_file() or not raw_transactions_path.is_file():
        render_missing_dataset_notice()
        return

    dataset_signature = _build_dataset_signature(raw_product_path, raw_transactions_path)
    resources = load_app_resources(
        str(raw_product_path),
        str(raw_transactions_path),
        dataset_signature,
    )
    graph: AssortmentGraph = resources["graph"]

    with st.sidebar:
        st.header("Navigation")
        mode = st.radio(
            "Select Interaction Mode",
            options=[
                "A. Product Explorer",
                "B. Assortment Risk Screening",
                "C. Product Removal Analysis",
                "D. Scenario Sensitivity Analysis",
            ],
            key="nav_mode",
        )
        st.divider()
        st.subheader("Loaded Dataset Summary")
        st.markdown(
            f"- **Households (`|H|`):** `{graph.household_count:,}`\n"
            f"- **Catalog SKUs (`|P_cat|`):** `{graph.catalog_product_count:,}`\n"
            f"- **Active SKUs (`|P_act|`):** `{graph.active_product_count:,}`\n"
            f"- **Zero-Degree SKUs:** `{graph.zero_degree_product_count:,}`\n"
            f"- **Unique Edges (`|E|`):** `{graph.edge_count:,}`\n"
            f"- **Cleaned Incidences:** `{graph.total_purchase_incidences:,}`\n"
            f"- **Historical Sales:** `${graph.total_sales_value:,.2f}`\n"
            f"- **Active Density:** `{graph.density_active:.6f}` (`{(1 - graph.density_active) * 100:.2f}%` sparse)"
        )
        st.divider()
        st.caption(
            "Backed by cached read-only `AssortmentGraph` + `IndexedAssortmentAnalyzer` "
            "(no transaction scans on interactive queries)."
        )

    render_methodology_disclaimer()

    if mode == "A. Product Explorer":
        render_mode_product_explorer(resources)
    elif mode == "B. Assortment Risk Screening":
        render_mode_risk_screening(resources)
    elif mode == "C. Product Removal Analysis":
        render_mode_removal_analysis(resources)
    else:
        render_mode_sensitivity_analysis(resources)


if __name__ == "__main__":
    main()
