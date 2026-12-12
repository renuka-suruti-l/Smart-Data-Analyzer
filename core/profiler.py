"""Column-level profiles for dashboard and explorer."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from utils.validators import numeric_columns


@dataclass(frozen=True)
class ColumnProfile:
    name: str
    dtype: str
    inferred: str
    non_null: int
    missing: int
    missing_pct: float
    unique: int
    sample: str
    minimum: str
    maximum: str
    mean: str


@dataclass(frozen=True)
class DatasetProfile:
    rows: int
    columns: int
    numeric_count: int
    text_count: int
    missing_cells: int
    duplicate_rows: int
    memory_bytes: int
    columns_detail: list[ColumnProfile]


def infer_kind(series: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    if pd.api.types.is_numeric_dtype(series):
        return "numeric"
    values = series.dropna().astype(str).str.strip()
    if values.empty:
        return "empty"
    parsed = pd.to_numeric(values, errors="coerce")
    if parsed.notna().mean() >= 0.9:
        return "numeric-text"
    try:
        dt = pd.to_datetime(values, errors="coerce", format="mixed")
        if dt.notna().mean() >= 0.9:
            return "datetime-text"
    except (ValueError, TypeError):
        pass
    return "text"


def profile_column(series: pd.Series) -> ColumnProfile:
    missing = int(series.isna().sum())
    non_null = int(series.notna().sum())
    unique = int(series.nunique(dropna=True))
    sample_vals = series.dropna().astype(str).head(3).tolist()
    minimum = maximum = mean = "-"
    if pd.api.types.is_numeric_dtype(series) and non_null:
        minimum = _fmt(series.min())
        maximum = _fmt(series.max())
        mean = _fmt(series.mean())
    elif non_null:
        as_str = series.dropna().astype(str)
        minimum = str(as_str.min())[:40]
        maximum = str(as_str.max())[:40]
    return ColumnProfile(
        name=str(series.name),
        dtype=str(series.dtype),
        inferred=infer_kind(series),
        non_null=non_null,
        missing=missing,
        missing_pct=round(100 * missing / max(len(series), 1), 2),
        unique=unique,
        sample=", ".join(sample_vals)[:80],
        minimum=minimum,
        maximum=maximum,
        mean=mean,
    )


def profile_dataset(df: pd.DataFrame) -> DatasetProfile:
    details = [profile_column(df[c]) for c in df.columns]
    return DatasetProfile(
        rows=int(len(df)),
        columns=int(df.shape[1]),
        numeric_count=len(numeric_columns(df)),
        text_count=int(df.shape[1] - len(numeric_columns(df))),
        missing_cells=int(df.isna().sum().sum()),
        duplicate_rows=int(df.duplicated().sum()),
        memory_bytes=int(df.memory_usage(deep=True).sum()),
        columns_detail=details,
    )


def _fmt(value: object) -> str:
    try:
        number = float(value)
        if number.is_integer():
            return f"{int(number):,}"
        return f"{number:,.4f}"
    except (TypeError, ValueError):
        return str(value)[:40]
