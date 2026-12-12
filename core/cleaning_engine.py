"""Cleaning transforms. Each one returns a new DataFrame."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import pandas as pd

from utils.validators import require_column

FILL_STRATEGIES = ("mean", "median", "mode", "constant", "ffill", "bfill")


@dataclass(frozen=True)
class CleaningStep:
    step_id: str
    title: str
    detail: str
    column: str | None = None
    extra: str | None = None


@dataclass(frozen=True)
class Preview:
    rows_before: int
    rows_after: int
    cols_before: int
    cols_after: int
    cells_changed: int
    missing_before: int
    missing_after: int
    duplicates_before: int
    duplicates_after: int
    sample_after: pd.DataFrame


def suggest_safe_cleaning(df: pd.DataFrame) -> list[CleaningStep]:
    steps: list[CleaningStep] = []
    padded = _count_padded_text(df)
    if padded:
        steps.append(CleaningStep("trim_text", "Trim extra spaces", f"{padded} cell(s) have leading or trailing spaces"))
    dupes = int(df.duplicated().sum())
    if dupes:
        steps.append(
            CleaningStep("drop_duplicates", "Remove exact duplicate rows", f"{dupes} row(s) repeat an earlier row")
        )
    for column in df.select_dtypes(include=["object", "string"]).columns:
        if _is_numeric_text(df[column]):
            steps.append(
                CleaningStep(
                    "text_to_number",
                    "Convert text to numbers",
                    "every non-empty value parses as a number",
                    str(column),
                )
            )
    return steps


def apply_steps(df: pd.DataFrame, steps: list[CleaningStep]) -> pd.DataFrame:
    out = df.copy()
    for step in steps:
        out = _TRANSFORMS[step.step_id](out, step.column, step.extra)
    return out


def preview_changes(before: pd.DataFrame, after: pd.DataFrame) -> Preview:
    changed = 0
    if list(before.columns) == list(after.columns):
        common_index = before.index.intersection(after.index)
        common = before.loc[common_index]
        aligned = after.loc[common_index]
        differs = (common != aligned) & ~(common.isna() & aligned.isna())
        changed = int(differs.to_numpy().sum())
    return Preview(
        rows_before=len(before),
        rows_after=len(after),
        cols_before=before.shape[1],
        cols_after=after.shape[1],
        cells_changed=changed,
        missing_before=int(before.isna().sum().sum()),
        missing_after=int(after.isna().sum().sum()),
        duplicates_before=int(before.duplicated().sum()),
        duplicates_after=int(after.duplicated().sum()),
        sample_after=after.head(20).copy(),
    )


def fill_missing(df: pd.DataFrame, column: str, strategy: str, constant: object = None) -> tuple[pd.DataFrame, int]:
    require_column(df, column)
    if strategy not in FILL_STRATEGIES:
        raise ValueError(f"Unknown fill strategy '{strategy}'.")
    missing = int(df[column].isna().sum())
    if missing == 0:
        return df.copy(), 0
    out = df.copy()
    if strategy == "ffill":
        out[column] = out[column].ffill()
    elif strategy == "bfill":
        out[column] = out[column].bfill()
    else:
        fill_value = _fill_value(df[column], strategy, constant)
        out[column] = df[column].fillna(fill_value)
    filled = missing - int(out[column].isna().sum())
    return out, filled


def drop_missing_rows(df: pd.DataFrame, column: str | None = None) -> tuple[pd.DataFrame, int]:
    if column:
        require_column(df, column)
        mask = df[column].isna()
        return df.loc[~mask].copy(), int(mask.sum())
    before = len(df)
    out = df.dropna()
    return out.copy(), before - len(out)


def remove_duplicates(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    mask = df.duplicated(keep="first")
    return df.loc[~mask].copy(), int(mask.sum())


def convert_dtype(df: pd.DataFrame, column: str, kind: str) -> pd.DataFrame:
    require_column(df, column)
    out = df.copy()
    series = out[column]
    if kind == "numeric":
        out[column] = pd.to_numeric(series, errors="coerce")
    elif kind == "datetime":
        out[column] = pd.to_datetime(series, errors="coerce", format="mixed")
    elif kind == "text":
        out[column] = series.astype(str).where(series.notna(), other=pd.NA)
    elif kind == "category":
        out[column] = series.astype("category")
    else:
        raise ValueError(f"Unknown type '{kind}'.")
    return out


def drop_column(df: pd.DataFrame, column: str) -> pd.DataFrame:
    require_column(df, column)
    return df.drop(columns=[column]).copy()


def rename_column(df: pd.DataFrame, old: str, new: str) -> pd.DataFrame:
    new = new.strip()
    require_column(df, old)
    if not new:
        raise ValueError("The new column name cannot be empty.")
    if new != old and new in df.columns:
        raise ValueError(f"A column named '{new}' already exists.")
    return df.rename(columns={old: new})


def _strip(series: pd.Series) -> pd.Series:
    return series.map(lambda value: value.strip() if isinstance(value, str) else value)


def _count_padded_text(df: pd.DataFrame) -> int:
    total = 0
    for column in df.select_dtypes(include=["object", "string"]):
        values = df[column].dropna()
        total += int(values.map(lambda v: isinstance(v, str) and v != v.strip()).sum())
    return total


def _is_numeric_text(series: pd.Series) -> bool:
    values = _strip(series).dropna()
    if values.empty:
        return False
    as_str = values.astype(str)
    if as_str.str.match(r"^[+-]?0\d").any():
        return False
    return bool(pd.to_numeric(values, errors="coerce").notna().all())


def _trim(df: pd.DataFrame, _column: str | None, _extra: str | None) -> pd.DataFrame:
    out = df.copy()
    for column in out.select_dtypes(include=["object", "string"]):
        out[column] = _strip(out[column])
    return out


def _drop_duplicates(df: pd.DataFrame, _column: str | None, _extra: str | None) -> pd.DataFrame:
    return df.drop_duplicates(keep="first")


def _to_number(df: pd.DataFrame, column: str | None, _extra: str | None) -> pd.DataFrame:
    out = df.copy()
    out[column] = pd.to_numeric(_strip(out[column]))
    return out


def _fill_value(series: pd.Series, strategy: str, constant: object) -> object:
    if strategy in ("mean", "median"):
        if not pd.api.types.is_numeric_dtype(series):
            raise ValueError(f"'{strategy}' needs a numeric column.")
        return series.mean() if strategy == "mean" else series.median()
    if strategy == "mode":
        modes = series.mode(dropna=True)
        if modes.empty:
            raise ValueError("The column has no values to take a mode from.")
        return modes.iloc[0]
    if constant is None or str(constant) == "":
        raise ValueError("Type the value to fill with.")
    return constant


_TRANSFORMS: dict[str, Callable[[pd.DataFrame, str | None, str | None], pd.DataFrame]] = {
    "trim_text": _trim,
    "drop_duplicates": _drop_duplicates,
    "text_to_number": _to_number,
}
