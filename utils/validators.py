"""Input validation shared by loaders and engines."""

from __future__ import annotations

import pandas as pd


class DataImportError(Exception):
    """A file could not be read or does not contain usable data."""


def validate_frame(frame: pd.DataFrame) -> pd.DataFrame:
    if frame is None or not isinstance(frame, pd.DataFrame):
        raise DataImportError("The file did not contain a table.")
    if frame.columns.empty:
        raise DataImportError("The file has no columns.")
    if frame.empty:
        raise DataImportError("The file has column headers but no data rows.")
    renamed = frame.set_axis([str(name).strip() or f"Column_{i + 1}" for i, name in enumerate(frame.columns)], axis=1)
    empty_names = [i for i, name in enumerate(renamed.columns) if not str(name).strip()]
    if empty_names:
        raise DataImportError("One or more column names are empty.")
    return renamed


def require_column(df: pd.DataFrame, column: str) -> None:
    if column not in df.columns:
        raise ValueError(f"No column named '{column}'.")


def numeric_columns(df: pd.DataFrame) -> list[str]:
    return [str(c) for c in df.select_dtypes(include="number").columns]


def text_columns(df: pd.DataFrame) -> list[str]:
    return [str(c) for c in df.select_dtypes(include=["object", "string"]).columns]
