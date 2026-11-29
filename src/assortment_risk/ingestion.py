"""Reproducible data ingestion, validation, and cleaning pipeline.

Implements the Stage 2 finalized Data Contract (Rules R1-R8 in SPEC.md) for
loading dunnhumby Complete Journey CSV files (or synthetic test fixtures),
normalizing product taxonomy labels, validating identifiers and basket
integrity, and returning graph- and baseline-compatible cleaned datasets
together with a reconciled DataIngestionReport.

Original raw CSV files are strictly read-only and never modified.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from assortment_risk.models import SENTINEL_CATEGORY_LABELS, ProductRecord


REQUIRED_PRODUCT_COLUMNS: tuple[str, ...] = (
    "PRODUCT_ID",
    "DEPARTMENT",
    "COMMODITY_DESC",
    "SUB_COMMODITY_DESC",
)
OPTIONAL_PRODUCT_COLUMNS: tuple[str, ...] = (
    "BRAND",
    "CURR_SIZE_OF_PRODUCT",
)
REQUIRED_TRANSACTION_COLUMNS: tuple[str, ...] = (
    "household_key",
    "BASKET_ID",
    "PRODUCT_ID",
    "QUANTITY",
    "SALES_VALUE",
)
_SALES_RECONCILIATION_TOL: float = 1e-3


def normalize_optional_label(value: object, *, normalize_sentinels: bool = True) -> str | None:
    """Strip whitespace and normalize missing or sentinel taxonomy labels to None.

    Works consistently across pandas 2.x ``object`` dtypes, pandas 3.x string
    dtypes, Python ``None``, and ``NaN``/``pd.NA`` scalars.
    """
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    if text == "":
        return None
    if normalize_sentinels and text.upper() in SENTINEL_CATEGORY_LABELS:
        return None
    return text


def _validate_positive_id_series(series: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Return (valid_mask, int64_values_for_valid_rows) for a positive integer ID column.

    Rejects booleans, nulls, non-numeric strings, non-integers (e.g. 12.5),
    non-finite values, and values <= 0.
    """
    if pd.api.types.is_bool_dtype(series):
        return pd.Series(False, index=series.index), pd.Series(dtype="int64")

    if pd.api.types.is_integer_dtype(series):
        # Preserve full 64-bit integer precision without float coercion
        valid = series.notna() & (series > 0)
        return valid, series.loc[valid].astype("int64")

    # Reject any embedded Python bools in object columns before numeric coercion
    if series.dtype == object:
        is_bool_elem = series.map(lambda x: isinstance(x, bool))
    else:
        is_bool_elem = pd.Series(False, index=series.index)

    numeric = pd.to_numeric(series.mask(is_bool_elem), errors="coerce")
    valid = (
        ~is_bool_elem
        & numeric.notna()
        & np.isfinite(numeric.to_numpy(dtype="float64", na_value=np.nan))
        & (numeric > 0)
        & (numeric == np.floor(numeric))
    )
    return valid, numeric.loc[valid].astype("int64")


def _validate_finite_numeric_series(series: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Return (valid_mask, float64_series) for a numeric column, rejecting booleans/NaN/inf."""
    if pd.api.types.is_bool_dtype(series):
        return pd.Series(False, index=series.index), pd.Series(
            np.nan, index=series.index, dtype="float64"
        )
    if series.dtype == object:
        is_bool_elem = series.map(lambda x: isinstance(x, bool))
    else:
        is_bool_elem = pd.Series(False, index=series.index)

    numeric = pd.to_numeric(series.mask(is_bool_elem), errors="coerce").astype("float64")
    valid = ~is_bool_elem & numeric.notna() & np.isfinite(numeric.to_numpy(dtype="float64"))
    return valid, numeric


@dataclass(frozen=True, slots=True)
class DataIngestionReport:
    """Reconciled audit summary of a product and transaction ingestion run.

    Explicitly separates malformed/invalid records from records excluded under
    approved cleaning rules (R2: non-positive quantity or negative sales).

    Invariants:
        - All count fields are non-negative integers.
        - ``raw_transaction_rows == cleaned_transaction_rows + total_excluded_rows``,
          where ``total_excluded_rows == total_invalid_rows + total_rule_excluded_rows``.
        - ``active_product_count + zero_degree_product_count == catalog_product_count``.
        - ``retained_zero_dollar_rows <= cleaned_transaction_rows``.
        - ``retained_sales_value >= 0.0`` and
          ``abs((retained_sales_value + excluded_sales_value) - raw_valid_sales_value) <= 1e-3``.
        - ``catalog_valid_sub_commodity_keys >= 0`` and ``catalog_valid_commodity_keys >= 0``.
    """

    raw_transaction_rows: int
    cleaned_transaction_rows: int
    dropped_invalid_id_rows: int
    dropped_invalid_numeric_rows: int
    dropped_orphan_product_rows: int
    dropped_nonpositive_quantity_rows: int
    dropped_negative_sales_rows: int
    raw_valid_sales_value: float
    retained_sales_value: float
    excluded_sales_value: float
    unique_households: int
    unique_baskets: int
    catalog_product_count: int
    active_product_count: int
    zero_degree_product_count: int
    retained_zero_dollar_rows: int
    catalog_missing_department_count: int
    catalog_missing_commodity_count: int
    catalog_missing_sub_commodity_count: int
    catalog_valid_sub_commodity_keys: int
    catalog_valid_commodity_keys: int
    catalog_missing_sub_commodity_key_count: int
    catalog_missing_commodity_key_count: int
    exact_duplicate_raw_rows: int
    duplicate_basket_product_rows: int
    multi_household_baskets: int
    orphan_product_id_count: int
    strict_referential_integrity: bool

    def __post_init__(self) -> None:
        int_fields = (
            "raw_transaction_rows",
            "cleaned_transaction_rows",
            "dropped_invalid_id_rows",
            "dropped_invalid_numeric_rows",
            "dropped_orphan_product_rows",
            "dropped_nonpositive_quantity_rows",
            "dropped_negative_sales_rows",
            "unique_households",
            "unique_baskets",
            "catalog_product_count",
            "active_product_count",
            "zero_degree_product_count",
            "retained_zero_dollar_rows",
            "catalog_missing_department_count",
            "catalog_missing_commodity_count",
            "catalog_missing_sub_commodity_count",
            "catalog_valid_sub_commodity_keys",
            "catalog_valid_commodity_keys",
            "catalog_missing_sub_commodity_key_count",
            "catalog_missing_commodity_key_count",
            "exact_duplicate_raw_rows",
            "duplicate_basket_product_rows",
            "multi_household_baskets",
            "orphan_product_id_count",
        )
        for field_name in int_fields:
            val = getattr(self, field_name)
            if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                raise ValueError(f"{field_name} must be a non-negative int, got {val!r}.")

        for field_name in ("raw_valid_sales_value", "retained_sales_value", "excluded_sales_value"):
            val = getattr(self, field_name)
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
                raise ValueError(f"{field_name} must be a finite float, got {val!r}.")

        if self.retained_sales_value < 0.0:
            raise ValueError(
                f"retained_sales_value must be >= 0.0, got {self.retained_sales_value}."
            )

        if self.raw_transaction_rows != self.cleaned_transaction_rows + self.total_excluded_rows:
            raise ValueError(
                f"Row counts do not reconcile: raw ({self.raw_transaction_rows}) != "
                f"cleaned ({self.cleaned_transaction_rows}) + excluded ({self.total_excluded_rows})."
            )

        if self.active_product_count + self.zero_degree_product_count != self.catalog_product_count:
            raise ValueError(
                f"Product counts do not reconcile: active ({self.active_product_count}) + "
                f"zero_degree ({self.zero_degree_product_count}) != "
                f"catalog ({self.catalog_product_count})."
            )

        if self.retained_zero_dollar_rows > self.cleaned_transaction_rows:
            raise ValueError(
                f"retained_zero_dollar_rows ({self.retained_zero_dollar_rows}) cannot exceed "
                f"cleaned_transaction_rows ({self.cleaned_transaction_rows})."
            )

        sales_diff = abs(
            (self.retained_sales_value + self.excluded_sales_value) - self.raw_valid_sales_value
        )
        if sales_diff > _SALES_RECONCILIATION_TOL:
            raise ValueError(
                f"Sales values do not reconcile: retained ({self.retained_sales_value}) + "
                f"excluded ({self.excluded_sales_value}) != raw_valid ({self.raw_valid_sales_value})."
            )

    @property
    def total_invalid_rows(self) -> int:
        """Total raw rows rejected due to invalid IDs, invalid numerics, or orphan products."""
        return (
            self.dropped_invalid_id_rows
            + self.dropped_invalid_numeric_rows
            + self.dropped_orphan_product_rows
        )

    @property
    def total_rule_excluded_rows(self) -> int:
        """Total valid-format rows excluded under approved cleaning rules (R2)."""
        return self.dropped_nonpositive_quantity_rows + self.dropped_negative_sales_rows

    @property
    def total_excluded_rows(self) -> int:
        """Total raw rows not retained in the cleaned transaction table."""
        return self.total_invalid_rows + self.total_rule_excluded_rows

    def to_dict(self) -> dict[str, Any]:
        """Serialize report fields and derived totals to a JSON-friendly dictionary."""
        data = asdict(self)
        data["total_invalid_rows"] = self.total_invalid_rows
        data["total_rule_excluded_rows"] = self.total_rule_excluded_rows
        data["total_excluded_rows"] = self.total_excluded_rows
        return data


@dataclass(frozen=True, slots=True)
class CleanedDataset:
    """Validated transaction-level DataFrame, product catalog, and audit report.

    Preserves cleaned transaction-level records (for both Stage 4 bipartite graph
    construction and Stage 5 independent full-scan analysis) together with the
    complete normalized product catalog (including zero-degree products).

    Invariants:
        - ``transactions`` contains all required columns with positive int64 IDs,
          ``QUANTITY > 0``, and finite ``SALES_VALUE >= 0.0``.
        - Every ``PRODUCT_ID`` in ``transactions`` exists in ``product_catalog``.
        - ``len(transactions) == report.cleaned_transaction_rows`` and
          ``len(product_catalog) == report.catalog_product_count``.
    """

    transactions: pd.DataFrame
    product_catalog: dict[int, ProductRecord]
    report: DataIngestionReport

    def __post_init__(self) -> None:
        if len(self.transactions) != self.report.cleaned_transaction_rows:
            raise ValueError(
                f"transactions length ({len(self.transactions)}) does not match "
                f"report.cleaned_transaction_rows ({self.report.cleaned_transaction_rows})."
            )
        if len(self.product_catalog) != self.report.catalog_product_count:
            raise ValueError(
                f"product_catalog length ({len(self.product_catalog)}) does not match "
                f"report.catalog_product_count ({self.report.catalog_product_count})."
            )


def _check_required_columns(df: pd.DataFrame, required: tuple[str, ...], source_name: str) -> None:
    missing = [col for col in required if col not in df.columns]
    if missing:
        raise ValueError(
            f"{source_name} is missing required column(s): {missing}. "
            f"Found columns: {list(df.columns)}."
        )


def parse_product_catalog(products_df: pd.DataFrame) -> dict[int, ProductRecord]:
    """Validate and normalize a product catalog DataFrame into ProductRecord objects.

    Raises:
        ValueError: If required columns are missing, any ``PRODUCT_ID`` is invalid
            or non-positive, or duplicate ``PRODUCT_ID`` entries exist.
    """
    _check_required_columns(products_df, REQUIRED_PRODUCT_COLUMNS, "product catalog")

    if len(products_df) == 0:
        return {}

    valid_id_mask, valid_ids = _validate_positive_id_series(products_df["PRODUCT_ID"])
    invalid_count = int((~valid_id_mask).sum())
    if invalid_count > 0:
        bad_examples = products_df.loc[~valid_id_mask, "PRODUCT_ID"].head(5).tolist()
        raise ValueError(
            f"product catalog contains {invalid_count} invalid/non-positive PRODUCT_ID value(s); "
            f"examples: {bad_examples}."
        )

    dup_mask = valid_ids.duplicated(keep=False)
    if dup_mask.any():
        dup_examples = valid_ids.loc[dup_mask].unique()[:5].tolist()
        raise ValueError(
            f"product catalog contains {int(valid_ids.duplicated().sum())} duplicate PRODUCT_ID "
            f"row(s); examples: {dup_examples}."
        )

    has_brand = "BRAND" in products_df.columns
    has_size = "CURR_SIZE_OF_PRODUCT" in products_df.columns

    pid_list = valid_ids.tolist()
    dept_list = products_df["DEPARTMENT"].tolist()
    comm_list = products_df["COMMODITY_DESC"].tolist()
    sub_list = products_df["SUB_COMMODITY_DESC"].tolist()
    brand_list = products_df["BRAND"].tolist() if has_brand else [None] * len(products_df)
    size_list = (
        products_df["CURR_SIZE_OF_PRODUCT"].tolist() if has_size else [None] * len(products_df)
    )

    catalog: dict[int, ProductRecord] = {}
    for pid, dept, comm, sub, brand, size in zip(
        pid_list, dept_list, comm_list, sub_list, brand_list, size_list
    ):
        catalog[int(pid)] = ProductRecord(
            product_id=int(pid),
            department=normalize_optional_label(dept, normalize_sentinels=True),
            commodity=normalize_optional_label(comm, normalize_sentinels=True),
            sub_commodity=normalize_optional_label(sub, normalize_sentinels=True),
            brand=normalize_optional_label(brand, normalize_sentinels=False),
            size=normalize_optional_label(size, normalize_sentinels=False),
        )
    return catalog


def clean_transactions(
    transactions_df: pd.DataFrame,
    product_catalog: dict[int, ProductRecord],
    *,
    strict_referential_integrity: bool = True,
    strict_basket_identity: bool = True,
) -> CleanedDataset:
    """Validate and clean a transaction DataFrame against the finalized Data Contract.

    Applies Rules R1-R8 from ``SPEC.md`` in a disjoint, fully reconciled waterfall:
        1. Invalid identifiers (null, non-integer, boolean, or <= 0 in
           ``household_key``, ``BASKET_ID``, or ``PRODUCT_ID``) -> dropped as invalid.
        2. Invalid numeric fields (null, boolean, or non-finite in ``QUANTITY`` or
           ``SALES_VALUE``) -> dropped as invalid.
        3. ``QUANTITY <= 0`` -> excluded under cleaning rule R2.
        4. ``QUANTITY > 0`` and ``SALES_VALUE < 0.0`` -> excluded under cleaning rule R2.
        5. Orphan ``PRODUCT_ID`` absent from ``product_catalog`` -> raises ``ValueError``
           when ``strict_referential_integrity=True``, else dropped and counted as invalid.
        6. Basket identity check -> verifies every ``BASKET_ID`` maps to a single
           ``household_key`` (raises ``ValueError`` when ``strict_basket_identity=True``).

    Duplicate ``(household_key, BASKET_ID, PRODUCT_ID)`` rows are diagnosed in
    ``DataIngestionReport`` and retained cleanly so downstream aggregation using
    ``nunique(BASKET_ID)`` and ``sum(SALES_VALUE)`` obeys Rule R8 consistently.
    """
    _check_required_columns(transactions_df, REQUIRED_TRANSACTION_COLUMNS, "transaction_data")

    raw_rows = int(len(transactions_df))
    exact_dup_raw = int(transactions_df.duplicated().sum()) if raw_rows > 0 else 0

    # Catalog-level diagnostics (always computed even if transactions are empty)
    catalog_count = len(product_catalog)
    missing_dept = sum(1 for r in product_catalog.values() if r.department is None)
    missing_comm = sum(1 for r in product_catalog.values() if r.commodity is None)
    missing_sub = sum(1 for r in product_catalog.values() if r.sub_commodity is None)

    sub_keys = {
        k
        for r in product_catalog.values()
        if (k := r.category_key("sub_commodity")) is not None
    }
    comm_keys = {
        k
        for r in product_catalog.values()
        if (k := r.category_key("commodity")) is not None
    }
    missing_sub_key = sum(
        1 for r in product_catalog.values() if r.category_key("sub_commodity") is None
    )
    missing_comm_key = sum(
        1 for r in product_catalog.values() if r.category_key("commodity") is None
    )

    if raw_rows == 0:
        empty_df = transactions_df.copy()
        for col in ("household_key", "BASKET_ID", "PRODUCT_ID"):
            empty_df[col] = pd.Series(dtype="int64")
        empty_df["QUANTITY"] = pd.Series(dtype="float64")
        empty_df["SALES_VALUE"] = pd.Series(dtype="float64")
        report = DataIngestionReport(
            raw_transaction_rows=0,
            cleaned_transaction_rows=0,
            dropped_invalid_id_rows=0,
            dropped_invalid_numeric_rows=0,
            dropped_orphan_product_rows=0,
            dropped_nonpositive_quantity_rows=0,
            dropped_negative_sales_rows=0,
            raw_valid_sales_value=0.0,
            retained_sales_value=0.0,
            excluded_sales_value=0.0,
            unique_households=0,
            unique_baskets=0,
            catalog_product_count=catalog_count,
            active_product_count=0,
            zero_degree_product_count=catalog_count,
            retained_zero_dollar_rows=0,
            catalog_missing_department_count=missing_dept,
            catalog_missing_commodity_count=missing_comm,
            catalog_missing_sub_commodity_count=missing_sub,
            catalog_valid_sub_commodity_keys=len(sub_keys),
            catalog_valid_commodity_keys=len(comm_keys),
            catalog_missing_sub_commodity_key_count=missing_sub_key,
            catalog_missing_commodity_key_count=missing_comm_key,
            exact_duplicate_raw_rows=0,
            duplicate_basket_product_rows=0,
            multi_household_baskets=0,
            orphan_product_id_count=0,
            strict_referential_integrity=strict_referential_integrity,
        )
        return CleanedDataset(transactions=empty_df, product_catalog=product_catalog, report=report)

    # Step 1: Validate identifiers
    valid_hh_mask, valid_hh_vals = _validate_positive_id_series(transactions_df["household_key"])
    valid_basket_mask, valid_basket_vals = _validate_positive_id_series(
        transactions_df["BASKET_ID"]
    )
    valid_prod_mask, valid_prod_vals = _validate_positive_id_series(transactions_df["PRODUCT_ID"])
    valid_ids_mask = valid_hh_mask & valid_basket_mask & valid_prod_mask
    dropped_invalid_id_rows = int((~valid_ids_mask).sum())

    # Step 2: Validate numeric QUANTITY and SALES_VALUE (finite, non-null, non-bool)
    valid_qty_mask, qty_numeric = _validate_finite_numeric_series(transactions_df["QUANTITY"])
    valid_sales_mask, sales_numeric = _validate_finite_numeric_series(
        transactions_df["SALES_VALUE"]
    )
    raw_valid_sales_value = float(sales_numeric.loc[valid_sales_mask].sum())

    valid_numeric_mask = valid_qty_mask & valid_sales_mask
    invalid_numeric_after_id = valid_ids_mask & (~valid_numeric_mask)
    dropped_invalid_numeric_rows = int(invalid_numeric_after_id.sum())

    # Step 3 & 4: Approved cleaning rules (R2) on format-valid rows
    format_valid_mask = valid_ids_mask & valid_numeric_mask
    nonpos_qty_mask = format_valid_mask & (qty_numeric <= 0)
    dropped_nonpositive_quantity_rows = int(nonpos_qty_mask.sum())

    neg_sales_mask = format_valid_mask & (qty_numeric > 0) & (sales_numeric < 0.0)
    dropped_negative_sales_rows = int(neg_sales_mask.sum())

    candidate_mask = format_valid_mask & (qty_numeric > 0) & (sales_numeric >= 0.0)

    # Step 5: Referential integrity against product_catalog
    catalog_ids = set(product_catalog.keys())
    candidate_pids = valid_prod_vals.reindex(transactions_df.index)
    in_catalog_mask = candidate_pids.isin(catalog_ids)
    orphan_mask = candidate_mask & (~in_catalog_mask)
    dropped_orphan_product_rows = int(orphan_mask.sum())
    orphan_ids = sorted(set(int(x) for x in candidate_pids.loc[orphan_mask].dropna().tolist()))
    orphan_product_id_count = len(orphan_ids)

    if dropped_orphan_product_rows > 0 and strict_referential_integrity:
        raise ValueError(
            f"Referential integrity violation: {dropped_orphan_product_rows} transaction row(s) "
            f"reference {orphan_product_id_count} PRODUCT_ID(s) absent from product catalog; "
            f"examples: {orphan_ids[:5]}."
        )

    retained_mask = candidate_mask & in_catalog_mask

    # Assemble cleaned DataFrame preserving relevant columns with normalized dtypes
    cleaned = transactions_df.loc[retained_mask].copy()
    cleaned["household_key"] = valid_hh_vals.loc[retained_mask].astype("int64")
    cleaned["BASKET_ID"] = valid_basket_vals.loc[retained_mask].astype("int64")
    cleaned["PRODUCT_ID"] = valid_prod_vals.loc[retained_mask].astype("int64")
    cleaned_qty = qty_numeric.loc[retained_mask]
    if (cleaned_qty == np.floor(cleaned_qty)).all():
        cleaned["QUANTITY"] = cleaned_qty.astype("int64")
    else:
        cleaned["QUANTITY"] = cleaned_qty.astype("float64")
    cleaned["SALES_VALUE"] = sales_numeric.loc[retained_mask].astype("float64")
    cleaned = cleaned.reset_index(drop=True)

    # Step 6: Basket identity verification (each BASKET_ID -> single household_key)
    if len(cleaned) > 0:
        basket_hh_counts = cleaned.groupby("BASKET_ID")["household_key"].nunique()
        multi_hh_baskets = int((basket_hh_counts > 1).sum())
        if multi_hh_baskets > 0 and strict_basket_identity:
            bad_baskets = basket_hh_counts[basket_hh_counts > 1].index[:5].tolist()
            raise ValueError(
                f"Basket identity violation: {multi_hh_baskets} BASKET_ID(s) map to multiple "
                f"households; examples: {bad_baskets}."
            )
        dup_basket_prod = int(
            cleaned.duplicated(subset=["household_key", "BASKET_ID", "PRODUCT_ID"]).sum()
        )
        unique_households = int(cleaned["household_key"].nunique())
        unique_baskets = int(cleaned["BASKET_ID"].nunique())
        active_product_count = int(cleaned["PRODUCT_ID"].nunique())
        retained_zero_dollar_rows = int((cleaned["SALES_VALUE"] == 0.0).sum())
        retained_sales_value = float(cleaned["SALES_VALUE"].sum())
    else:
        multi_hh_baskets = 0
        dup_basket_prod = 0
        unique_households = 0
        unique_baskets = 0
        active_product_count = 0
        retained_zero_dollar_rows = 0
        retained_sales_value = 0.0

    excluded_valid_sales_mask = valid_sales_mask & (~retained_mask)
    excluded_sales_value = float(sales_numeric.loc[excluded_valid_sales_mask].sum())

    report = DataIngestionReport(
        raw_transaction_rows=raw_rows,
        cleaned_transaction_rows=int(len(cleaned)),
        dropped_invalid_id_rows=dropped_invalid_id_rows,
        dropped_invalid_numeric_rows=dropped_invalid_numeric_rows,
        dropped_orphan_product_rows=dropped_orphan_product_rows,
        dropped_nonpositive_quantity_rows=dropped_nonpositive_quantity_rows,
        dropped_negative_sales_rows=dropped_negative_sales_rows,
        raw_valid_sales_value=raw_valid_sales_value,
        retained_sales_value=retained_sales_value,
        excluded_sales_value=excluded_sales_value,
        unique_households=unique_households,
        unique_baskets=unique_baskets,
        catalog_product_count=catalog_count,
        active_product_count=active_product_count,
        zero_degree_product_count=catalog_count - active_product_count,
        retained_zero_dollar_rows=retained_zero_dollar_rows,
        catalog_missing_department_count=missing_dept,
        catalog_missing_commodity_count=missing_comm,
        catalog_missing_sub_commodity_count=missing_sub,
        catalog_valid_sub_commodity_keys=len(sub_keys),
        catalog_valid_commodity_keys=len(comm_keys),
        catalog_missing_sub_commodity_key_count=missing_sub_key,
        catalog_missing_commodity_key_count=missing_comm_key,
        exact_duplicate_raw_rows=exact_dup_raw,
        duplicate_basket_product_rows=dup_basket_prod,
        multi_household_baskets=multi_hh_baskets,
        orphan_product_id_count=orphan_product_id_count,
        strict_referential_integrity=strict_referential_integrity,
    )
    return CleanedDataset(transactions=cleaned, product_catalog=product_catalog, report=report)


def load_product_catalog(product_csv_path: Path | str) -> dict[int, ProductRecord]:
    """Load and validate a product catalog CSV without modifying the source file."""
    path = Path(product_csv_path)
    if not path.is_file():
        raise FileNotFoundError(f"Product catalog CSV not found: {path}")
    products_df = pd.read_csv(path, keep_default_na=True)
    return parse_product_catalog(products_df)


def load_and_clean_data(
    product_csv_path: Path | str,
    transaction_csv_path: Path | str,
    *,
    strict_referential_integrity: bool = True,
    strict_basket_identity: bool = True,
) -> CleanedDataset:
    """Load, validate, and clean raw product and transaction CSV files.

    Args:
        product_csv_path: Path to ``product.csv``.
        transaction_csv_path: Path to ``transaction_data.csv``.
        strict_referential_integrity: If True, raise ``ValueError`` when any
            cleaned transaction references a ``PRODUCT_ID`` missing from the
            catalog; if False, drop and log those orphan rows.
        strict_basket_identity: If True, raise ``ValueError`` when any
            ``BASKET_ID`` maps to more than one ``household_key``.

    Returns:
        ``CleanedDataset`` containing the cleaned transaction DataFrame,
        complete ``ProductRecord`` catalog, and reconciled ``DataIngestionReport``.
    """
    prod_path = Path(product_csv_path)
    trans_path = Path(transaction_csv_path)
    if not prod_path.is_file():
        raise FileNotFoundError(f"Product catalog CSV not found: {prod_path}")
    if not trans_path.is_file():
        raise FileNotFoundError(f"Transaction CSV not found: {trans_path}")

    catalog = load_product_catalog(prod_path)
    trans_df = pd.read_csv(trans_path, keep_default_na=True)
    return clean_transactions(
        trans_df,
        catalog,
        strict_referential_integrity=strict_referential_integrity,
        strict_basket_identity=strict_basket_identity,
    )
