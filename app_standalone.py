"""Smart Data Analyzer: CSV/Excel/JSON/SQLite/MongoDB analysis desktop app in a single file."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np
import pandas as pd
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QObject, QThread, Qt, Signal, Slot
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from scipy import stats
from scipy.stats import kurtosis, pearsonr, skew

matplotlib.use("QtAgg")


# --- Constants and paths -------------------------------------------------
APP_NAME = "Smart Data Analyzer"
APP_VERSION = "1.0.0"
ORG_NAME = "SmartDataAnalyzer"
APP_ID = "SmartDataAnalyzer"

MIN_WINDOW_WIDTH = 1100
MIN_WINDOW_HEIGHT = 700
DEFAULT_WINDOW_SIZE = (1280, 820)

PREVIEW_ROWS = 400
CHART_SAMPLE_ROWS = 5000
MAX_CORR_COLUMNS = 24

SUPPORTED_IMPORT_SUFFIXES = (
    ".csv", ".xlsx", ".xls",
    ".json", ".jsonl", ".ndjson",
    ".sqlite", ".sqlite3", ".db", ".bson",
)


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_base_dir() -> Path:
    """Directory that contains bundled assets (PyInstaller _MEIPASS or project root)."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def install_dir() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def user_data_dir() -> Path:
    """Writable user data folder in AppData, never the install directory."""
    root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    path = root / APP_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    return user_data_dir() / "history.db"


def asset_path(*parts: str) -> Path:
    return app_base_dir().joinpath("assets", *parts)


# --- Outlier engine ------------------------------------------------------
IQR_FACTOR = 1.5
Z_THRESHOLD = 3.0


@dataclass(frozen=True)
class OutlierResult:
    method: str
    column: str
    count: int
    lower: float
    upper: float
    mask: pd.Series


def iqr_bounds(values: pd.Series, factor: float = IQR_FACTOR) -> tuple[float, float]:
    q1 = float(values.quantile(0.25))
    q3 = float(values.quantile(0.75))
    iqr = q3 - q1
    return q1 - factor * iqr, q3 + factor * iqr


def detect_iqr(df: pd.DataFrame, factor: float = IQR_FACTOR) -> list[OutlierResult]:
    results: list[OutlierResult] = []
    for column in df.select_dtypes(include="number").columns:
        values = df[column]
        finite = values.dropna()
        if len(finite) < 4:
            continue
        low, high = iqr_bounds(finite, factor)
        if high == low:
            continue
        mask = values.notna() & ((values < low) | (values > high))
        count = int(mask.sum())
        if count:
            results.append(OutlierResult("IQR", str(column), count, low, high, mask))
    return results


def detect_zscore(df: pd.DataFrame, threshold: float = Z_THRESHOLD) -> list[OutlierResult]:
    results: list[OutlierResult] = []
    for column in df.select_dtypes(include="number").columns:
        values = df[column]
        finite = values.dropna()
        if len(finite) < 4 or float(finite.std(ddof=0) or 0) == 0:
            continue
        z = pd.Series(np.abs(stats.zscore(finite, nan_policy="omit")), index=finite.index)
        mask = pd.Series(False, index=df.index)
        mask.loc[z.index] = z > threshold
        count = int(mask.sum())
        if count:
            mean = float(finite.mean())
            std = float(finite.std(ddof=0))
            results.append(
                OutlierResult(
                    "Z-score",
                    str(column),
                    count,
                    mean - threshold * std,
                    mean + threshold * std,
                    mask,
                )
            )
    return results


def combined_outlier_rows(df: pd.DataFrame, method: str = "IQR", factor: float = IQR_FACTOR, z: float = Z_THRESHOLD) -> pd.DataFrame:
    findings = detect_iqr(df, factor) if method == "IQR" else detect_zscore(df, z)
    if not findings:
        return df.iloc[0:0].copy()
    mask = findings[0].mask.copy()
    for item in findings[1:]:
        mask = mask | item.mask
    out = df.loc[mask].copy()
    flags = []
    for idx in out.index:
        cols = [item.column for item in findings if bool(item.mask.loc[idx])]
        flags.append(", ".join(cols))
    out.insert(0, "_outlier_columns", flags)
    return out


# --- Validators ----------------------------------------------------------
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


# --- Quality engine ------------------------------------------------------
NUMERIC_TEXT_SHARE = 0.8


@dataclass(frozen=True)
class Finding:
    kind: str  # missing | duplicate | type | inconsistent | outlier | invalid
    column: str | None
    count: int
    message: str


@dataclass(frozen=True)
class QualityReport:
    score: float
    grade: str
    missing_cells: int
    missing_pct: float
    duplicate_rows: int
    duplicate_pct: float
    type_issues: int
    outlier_values: int
    inconsistent_values: int
    invalid_values: int
    penalties: dict[str, float]
    findings: list[Finding]


def check_quality(df: pd.DataFrame) -> list[Finding]:
    findings = _missing(df) + _duplicates(df) + _outliers(df) + _invalid(df)
    for column in df.columns:
        findings += _text_checks(df[column])
    return findings


def quality_report(df: pd.DataFrame) -> QualityReport:
    findings = check_quality(df)
    rows = max(len(df), 1)
    cells = rows * max(df.shape[1], 1)
    missing_cells = int(df.isna().sum().sum())
    missing_pct = 100.0 * missing_cells / cells
    duplicate_rows = int(df.duplicated().sum())
    duplicate_pct = 100.0 * duplicate_rows / rows
    type_issues = sum(f.count for f in findings if f.kind == "type")
    outlier_values = sum(f.count for f in findings if f.kind == "outlier")
    inconsistent_values = sum(f.count for f in findings if f.kind == "inconsistent")
    invalid_values = sum(f.count for f in findings if f.kind == "invalid")

    penalties = {
        "missing": min(30.0, missing_pct * 0.6),
        "duplicates": min(20.0, duplicate_pct * 0.8),
        "types": min(15.0, min(type_issues, 50) * 0.3),
        "outliers": min(15.0, (100.0 * outlier_values / cells) * 0.8),
        "inconsistent": min(10.0, min(inconsistent_values, 40) * 0.25),
        "invalid": min(10.0, min(invalid_values, 40) * 0.25),
    }
    score = max(0.0, min(100.0, round(100.0 - sum(penalties.values()), 1)))
    return QualityReport(
        score=score,
        grade=_grade(score),
        missing_cells=missing_cells,
        missing_pct=round(missing_pct, 2),
        duplicate_rows=duplicate_rows,
        duplicate_pct=round(duplicate_pct, 2),
        type_issues=type_issues,
        outlier_values=outlier_values,
        inconsistent_values=inconsistent_values,
        invalid_values=invalid_values,
        penalties={k: round(v, 2) for k, v in penalties.items()},
        findings=findings,
    )


def _grade(score: float) -> str:
    if score >= 90:
        return "Excellent"
    if score >= 75:
        return "Good"
    if score >= 55:
        return "Fair"
    return "Poor"


def _missing(df: pd.DataFrame) -> list[Finding]:
    found: list[Finding] = []
    for column in df.columns:
        count = int(df[column].isna().sum())
        if count:
            pct = 100 * count / max(len(df), 1)
            found.append(Finding("missing", str(column), count, f"{count} missing ({pct:.1f}%)"))
    return found


def _duplicates(df: pd.DataFrame) -> list[Finding]:
    count = int(df.duplicated().sum())
    if not count:
        return []
    return [Finding("duplicate", None, count, f"{count} row(s) repeat an earlier row")]


def _invalid(df: pd.DataFrame) -> list[Finding]:
    found: list[Finding] = []
    for column in df.select_dtypes(include="number").columns:
        values = df[column]
        inf_count = int(values.isin([float("inf"), float("-inf")]).sum()) if values.dtype.kind in "fc" else 0
        if inf_count:
            found.append(Finding("invalid", str(column), inf_count, f"{inf_count} infinite value(s)"))
    return found


def _is_text_series(series: pd.Series) -> bool:
    """True for text columns across pandas 2 (object) and pandas 3 (str) string dtypes."""
    return series.dtype == object or pd.api.types.is_string_dtype(series)


def _text_checks(series: pd.Series) -> list[Finding]:
    if not _is_text_series(series):
        return []
    name = str(series.name)
    values = series.dropna().astype(str)
    if values.empty:
        return []
    found: list[Finding] = []
    numeric = pd.to_numeric(values.str.strip(), errors="coerce")
    share = float(numeric.notna().mean())
    if share == 1.0:
        found.append(Finding("type", name, len(values), "all values are numbers stored as text"))
    elif share >= NUMERIC_TEXT_SHARE:
        bad = int(numeric.isna().sum())
        found.append(Finding("type", name, bad, f"{bad} non-numeric value(s) in a mostly numeric column"))
    variants = int(values.nunique() - values.str.strip().str.lower().nunique())
    if variants > 0:
        found.append(Finding("inconsistent", name, variants, f"{variants} spelling/case variant(s)"))
    return found


def _outliers(df: pd.DataFrame) -> list[Finding]:
    found: list[Finding] = []
    for item in detect_iqr(df):
        found.append(
            Finding(
                "outlier",
                item.column,
                item.count,
                f"{item.count} value(s) outside {item.lower:.2f} to {item.upper:.2f} (IQR)",
            )
        )
    return found


# --- Profiler ------------------------------------------------------------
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


# --- Statistics engine ---------------------------------------------------
MIN_PAIR_ROWS = 3


@dataclass(frozen=True)
class CorrelationFinding:
    first: str
    second: str
    r: float
    p_value: float
    rows: int


def numeric_summary(df: pd.DataFrame) -> pd.DataFrame:
    numeric = df.select_dtypes(include="number")
    if numeric.empty:
        return pd.DataFrame(columns=["count", "mean", "std", "min", "25%", "50%", "75%", "max", "skew", "kurtosis"])
    summary = numeric.describe().T
    summary["skew"] = numeric.apply(lambda s: float(skew(s.dropna(), bias=False)) if s.notna().sum() > 2 else np.nan)
    summary["kurtosis"] = numeric.apply(
        lambda s: float(kurtosis(s.dropna(), bias=False)) if s.notna().sum() > 3 else np.nan
    )
    return summary.round(4)


def distribution_table(df: pd.DataFrame, column: str, bins: int = 10) -> pd.DataFrame:
    if column not in df.columns:
        raise ValueError(f"No column named '{column}'.")
    series = df[column].dropna()
    if not pd.api.types.is_numeric_dtype(series):
        counts = series.astype(str).value_counts().head(30)
        return pd.DataFrame({"value": counts.index.astype(str), "count": counts.values})
    counts, edges = np.histogram(series.astype(float), bins=bins)
    labels = [f"{edges[i]:.4g} to {edges[i + 1]:.4g}" for i in range(len(counts))]
    return pd.DataFrame({"bin": labels, "count": counts})


def correlation_matrix(df: pd.DataFrame) -> pd.DataFrame:
    numeric = df.select_dtypes(include="number")
    if numeric.shape[1] > MAX_CORR_COLUMNS:
        numeric = numeric.iloc[:, :MAX_CORR_COLUMNS]
    return numeric.corr().round(4)


def group_summary(df: pd.DataFrame, group: str, value: str) -> pd.DataFrame:
    if group not in df.columns or value not in df.columns:
        raise ValueError("Choose a group column and a value column that exist.")
    if not pd.api.types.is_numeric_dtype(df[value]):
        raise ValueError(f"'{value}' must be a numeric column to summarise.")
    grouped = df.groupby(group, dropna=False)[value].agg(["count", "mean", "median", "std"])
    return grouped.round(4).reset_index()


def strong_correlations(df: pd.DataFrame, threshold: float = 0.7, alpha: float = 0.05) -> list[CorrelationFinding]:
    numeric = df.select_dtypes(include="number")
    cols = list(numeric.columns)[:MAX_CORR_COLUMNS]
    findings: list[CorrelationFinding] = []
    for i, first in enumerate(cols):
        for second in cols[i + 1 :]:
            pair = numeric[[first, second]].dropna()
            if len(pair) < MIN_PAIR_ROWS:
                continue
            if pair[first].nunique() < 2 or pair[second].nunique() < 2:
                continue
            r, p_value = pearsonr(pair[first], pair[second])
            if np.isfinite(r) and abs(r) >= threshold and p_value < alpha:
                findings.append(
                    CorrelationFinding(str(first), str(second), float(r), float(p_value), len(pair))
                )
    return sorted(findings, key=lambda f: -abs(f.r))


def top_numeric_columns(df: pd.DataFrame, limit: int = 6) -> list[str]:
    cols = numeric_columns(df)
    return cols[:limit]


# --- Insight engine ------------------------------------------------------
@dataclass(frozen=True)
class Insight:
    severity: str  # info | warning | success
    title: str
    detail: str


def generate_insights(df: pd.DataFrame) -> list[Insight]:
    insights: list[Insight] = []
    profile = profile_dataset(df)
    report = quality_report(df)

    insights.append(
        Insight(
            "success" if report.score >= 75 else "warning",
            f"Quality score {report.score:.0f}/100 ({report.grade})",
            "Starts at 100 and loses points for missing cells, duplicates, "
            "type issues, outliers, inconsistent text and invalid numbers.",
        )
    )
    insights.append(
        Insight(
            "info",
            f"{profile.rows:,} rows × {profile.columns} columns",
            f"{profile.numeric_count} numeric, {profile.text_count} non-numeric. "
            f"{profile.missing_cells:,} missing cells, {profile.duplicate_rows:,} duplicate rows.",
        )
    )

    if profile.duplicate_rows:
        insights.append(
            Insight(
                "warning",
                "Duplicate rows detected",
                f"{profile.duplicate_rows:,} extra copies of earlier rows. "
                "Review them in Data Quality, then remove them in Cleaning Studio if they are not meaningful.",
            )
        )

    high_missing = [c for c in profile.columns_detail if c.missing_pct >= 30]
    if high_missing:
        names = ", ".join(c.name for c in high_missing[:5])
        insights.append(
            Insight(
                "warning",
                "Columns with heavy missingness",
                f"{names} have 30% or more blanks. Filling or dropping those columns will change analysis results.",
            )
        )

    constants = [c for c in profile.columns_detail if c.unique <= 1 and c.non_null]
    if constants:
        names = ", ".join(c.name for c in constants[:6])
        insights.append(
            Insight(
                "info",
                "Low-variance columns",
                f"{names} have a single unique value and will not help correlations or grouping.",
            )
        )

    numeric_text = [c for c in profile.columns_detail if c.inferred == "numeric-text"]
    if numeric_text:
        names = ", ".join(c.name for c in numeric_text[:6])
        insights.append(
            Insight(
                "warning",
                "Numbers stored as text",
                f"{names} look numeric but are text. Convert types in Cleaning Studio before statistics.",
            )
        )

    summary = numeric_summary(df)
    if not summary.empty and "skew" in summary.columns:
        skewed = summary[summary["skew"].abs() > 1.5]
        if not skewed.empty:
            names = ", ".join(str(i) for i in skewed.index[:5])
            insights.append(
                Insight(
                    "info",
                    "Skewed numeric distributions",
                    f"{names} have |skew| > 1.5. Means will be pulled by the tail; medians may be more representative.",
                )
            )

    for item in strong_correlations(df, threshold=0.7)[:5]:
        insights.append(
            Insight(
                "info",
                f"Strong correlation: {item.first} ↔ {item.second}",
                f"Pearson r = {item.r:.3f} (p = {item.p_value:.4g}) on {item.rows} complete pairs.",
            )
        )

    if report.outlier_values:
        insights.append(
            Insight(
                "warning",
                "Outliers present",
                f"{report.outlier_values:,} numeric value(s) sit outside the 1.5×IQR fences. "
                "Inspect them in Pattern Detection before dropping rows.",
            )
        )

    if len(insights) == 2:
        insights.append(Insight("success", "No extra issues flagged", "Automatic rules did not find extra problems."))
    return insights


# --- Cleaning engine -----------------------------------------------------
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


# --- Data loader ---------------------------------------------------------
@dataclass
class DatasetSession:
    """Holds the original import and a separate working copy."""

    name: str
    source_path: str
    original: pd.DataFrame
    working: pd.DataFrame
    undo_stack: list[tuple[str, pd.DataFrame]] = field(default_factory=list)
    redo_stack: list[tuple[str, pd.DataFrame]] = field(default_factory=list)
    log: list[str] = field(default_factory=list)

    @classmethod
    def from_frame(cls, frame: pd.DataFrame, name: str, source_path: str) -> DatasetSession:
        copy = frame.copy()
        return cls(name=name, source_path=source_path, original=copy, working=copy.copy())

    def apply(self, label: str, new_frame: pd.DataFrame) -> None:
        self.undo_stack.append((label, self.working))
        self.working = new_frame.copy()
        self.redo_stack.clear()
        self.log.append(label)

    def undo(self) -> str | None:
        if not self.undo_stack:
            return None
        label, previous = self.undo_stack.pop()
        self.redo_stack.append((label, self.working))
        self.working = previous
        if self.log:
            self.log.pop()
        return label

    def redo(self) -> str | None:
        if not self.redo_stack:
            return None
        label, following = self.redo_stack.pop()
        self.undo_stack.append((label, self.working))
        self.working = following
        self.log.append(label)
        return label

    def reset_working(self) -> None:
        self.apply("Reset to original dataset", self.original.copy())


TABULAR = (".csv", ".xlsx", ".xls")
DOCUMENTS = (".json", ".jsonl", ".ndjson")
DATABASES = (".sqlite", ".sqlite3", ".db")


def load_file(path: str | Path, table: str | None = None) -> pd.DataFrame:
    file = Path(path)
    suffix = file.suffix.lower()
    if suffix not in SUPPORTED_IMPORT_SUFFIXES:
        raise DataImportError(f"Unsupported file type '{suffix or 'none'}'. Use CSV, Excel, JSON, SQLite or BSON.")
    if not file.is_file():
        raise DataImportError(f"File not found: {file.name}")
    if file.stat().st_size == 0:
        raise DataImportError(f"{file.name} is empty.")
    try:
        if suffix in TABULAR:
            _check_duplicate_headers(_read_header(file))
            frame = _read_csv(file) if suffix == ".csv" else _read_excel(file)
        elif suffix in DOCUMENTS:
            frame = _read_json(file)
        elif suffix in DATABASES:
            frame = _read_sqlite(file, table)
        else:
            frame = _read_bson(file)
    except DataImportError:
        raise
    except Exception as exc:
        raise DataImportError(f"Could not read {file.name}: {exc}") from exc
    return validate_frame(frame)


def list_sqlite_tables(path: str | Path) -> list[str]:
    conn = sqlite3.connect(str(path))
    try:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
    finally:
        conn.close()
    return [str(row[0]) for row in rows]


def read_mongo(uri: str, database: str, collection: str, limit: int = 0) -> pd.DataFrame:
    """Pull a MongoDB collection into a DataFrame. Needs pymongo installed."""
    try:
        from pymongo import MongoClient
    except ImportError as exc:
        raise DataImportError("MongoDB import needs pymongo. Install it with: pip install pymongo") from exc
    with MongoClient(uri, serverSelectionTimeoutMS=8000) as client:
        cursor = client[database][collection].find()
        if limit:
            cursor = cursor.limit(limit)
        docs = list(cursor)
    if not docs:
        raise DataImportError(f"{database}.{collection} has no documents.")
    return validate_frame(pd.json_normalize(docs))


def _read_csv(file: Path) -> pd.DataFrame:
    encodings = ("utf-8-sig", "utf-8", "cp1252", "latin-1")
    last_error: Exception | None = None
    for encoding in encodings:
        try:
            return pd.read_csv(file, encoding=encoding)
        except UnicodeDecodeError as exc:
            last_error = exc
    raise DataImportError(f"Could not decode {file.name}. Tried UTF-8 and Windows encodings.") from last_error


def _read_excel(file: Path) -> pd.DataFrame:
    engine = "xlrd" if file.suffix.lower() == ".xls" else "openpyxl"
    return pd.read_excel(file, engine=engine)


def _read_json(file: Path) -> pd.DataFrame:
    text = file.read_text(encoding="utf-8-sig").strip()
    lines = file.suffix.lower() in (".jsonl", ".ndjson")
    try:
        return pd.read_json(StringIO(text), lines=lines)
    except ValueError:
        # A single document, or a mixed array pandas could not infer.
        data = json.loads(text)
        return pd.json_normalize(data if isinstance(data, list) else [data])


def _read_bson(file: Path) -> pd.DataFrame:
    try:
        from bson import decode_all
    except ImportError as exc:
        raise DataImportError("BSON import needs pymongo. Install it with: pip install pymongo") from exc
    docs = decode_all(file.read_bytes())
    if not docs:
        raise DataImportError(f"{file.name} has no documents.")
    return pd.json_normalize(docs)


def _read_sqlite(file: Path, table: str | None = None) -> pd.DataFrame:
    tables = list_sqlite_tables(file)
    if not tables:
        raise DataImportError(f"{file.name} has no tables.")
    name = table if table in tables else tables[0]
    conn = sqlite3.connect(str(file))
    try:
        return pd.read_sql_query(f'SELECT * FROM "{name}"', conn)
    finally:
        conn.close()


def _read_header(file: Path) -> list[str]:
    if file.suffix.lower() == ".csv":
        row = pd.read_csv(file, header=None, nrows=1, dtype=str, encoding="utf-8", encoding_errors="replace").iloc[0]
    else:
        engine = "xlrd" if file.suffix.lower() == ".xls" else "openpyxl"
        row = pd.read_excel(file, header=None, nrows=1, dtype=str, engine=engine).iloc[0]
    return [str(name).strip() for name in row.dropna()]


def _check_duplicate_headers(header: list[str]) -> None:
    duplicates = sorted({name for name in header if header.count(name) > 1})
    if duplicates:
        names = ", ".join(duplicates)
        raise DataImportError(
            f"Duplicate column names: {names}. Rename them in the file and import again."
        )


# --- Exporters -----------------------------------------------------------
def export_csv(df: pd.DataFrame, path: Path) -> None:
    df.to_csv(path, index=False, encoding="utf-8-sig")


def export_excel(df: pd.DataFrame, path: Path, sheet_name: str = "Data") -> None:
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=sheet_name[:31])


def export_plotly_html(df: pd.DataFrame, path: Path, column: str | None = None) -> None:
    """Write an offline interactive histogram (Plotly) that opens in a browser."""
    import plotly.express as px

    numeric = df.select_dtypes(include="number")
    if column and column in df.columns:
        series_col = column
    elif not numeric.empty:
        series_col = str(numeric.columns[0])
    else:
        series_col = str(df.columns[0])
    fig = px.histogram(df, x=series_col, title=f"Distribution of {series_col}")
    fig.update_layout(template="plotly_white")
    fig.write_html(str(path), include_plotlyjs=True)


def export_pdf_report(
    path: Path,
    title: str,
    summary_lines: list[str],
    frame: pd.DataFrame,
    extra_tables: list[tuple[str, pd.DataFrame]] | None = None,
    max_rows: int = 20,
    max_cols: int = 8,
) -> None:
    doc = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=title,
    )
    styles = getSampleStyleSheet()
    heading = ParagraphStyle("SDATitle", parent=styles["Heading1"], textColor=colors.HexColor("#0F2744"), fontSize=18)
    sub = ParagraphStyle("SDASub", parent=styles["BodyText"], textColor=colors.HexColor("#334155"), fontSize=10, leading=14)
    story = [Paragraph(title, heading), Spacer(1, 8)]
    for line in summary_lines:
        story.append(Paragraph(line.replace("\n", "<br/>"), sub))
    story.append(Spacer(1, 10))
    story.append(Paragraph("Data preview", styles["Heading2"]))
    story.append(_table(frame, max_rows, max_cols))
    for label, extra in extra_tables or []:
        story.append(Spacer(1, 10))
        story.append(Paragraph(label, styles["Heading2"]))
        story.append(_table(extra, max_rows=min(18, len(extra) + 1), max_cols=min(8, extra.shape[1])))
    doc.build(story)


def _table(frame: pd.DataFrame, max_rows: int, max_cols: int) -> Table:
    shown = frame.iloc[:max_rows, :max_cols].copy()
    headers = [str(c)[:24] for c in shown.columns]
    body = shown.astype(str).fillna("").values.tolist()
    if not body:
        body = [[""] * max(len(headers), 1)]
    data = [headers] + [[cell[:40] for cell in row] for row in body]
    table = Table(data, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F2744")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
                ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#F8FAFC")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return table


# --- Background workers --------------------------------------------------
class Worker(QObject):
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[[], Any]) -> None:
        super().__init__()
        self._fn = fn

    @Slot()
    def run(self) -> None:
        try:
            self.finished.emit(self._fn())
        except Exception as exc:
            self.failed.emit(str(exc))


class JobRunner(QObject):
    """Owns a QThread for one background job. Results are delivered on the GUI thread."""

    succeeded = Signal(object)
    errored = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._thread: QThread | None = None
        self._worker: Worker | None = None
        self._on_done: Callable[[Any], None] | None = None
        self._on_error: Callable[[str], None] | None = None
        self.succeeded.connect(self._handle_done)
        self.errored.connect(self._handle_error)

    def start(self, fn: Callable[[], Any], on_done: Callable[[Any], None], on_error: Callable[[str], None]) -> None:
        self.cancel()
        self._on_done = on_done
        self._on_error = on_error
        thread = QThread(self)
        worker = Worker(fn)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self.succeeded)
        worker.failed.connect(self.errored)
        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._clear)
        self._thread = thread
        self._worker = worker
        thread.start()

    def _handle_done(self, result: object) -> None:
        callback = self._on_done
        self._on_done = None
        if callback:
            callback(result)

    def _handle_error(self, message: str) -> None:
        callback = self._on_error
        self._on_error = None
        if callback:
            callback(message)

    def _clear(self) -> None:
        self._thread = None
        self._worker = None

    def cancel(self) -> None:
        if self._thread is not None and self._thread.isRunning():
            self._thread.quit()
            self._thread.wait(200)
        self._clear()

    @property
    def busy(self) -> bool:
        return self._thread is not None and self._thread.isRunning()


# --- History store -------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS analyses (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    source_path TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    rows INTEGER NOT NULL,
    columns INTEGER NOT NULL,
    quality_score REAL,
    notes TEXT,
    insights_json TEXT
);
"""


class HistoryStore:
    def __init__(self, db_path: Path | None = None) -> None:
        self._path = Path(db_path) if db_path else database_path()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def save_analysis(
        self,
        name: str,
        source_path: str | None,
        rows: int,
        columns: int,
        quality_score: float | None,
        notes: str = "",
        insights: list[str] | None = None,
    ) -> int:
        payload = json.dumps(insights or [], ensure_ascii=False)
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO analyses (name, source_path, rows, columns, quality_score, notes, insights_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (name, source_path, rows, columns, quality_score, notes, payload),
            )
            return int(cursor.lastrowid or 0)

    def list_analyses(self, limit: int = 50) -> list[dict[str, object]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, name, source_path, created_at, rows, columns, quality_score, notes, insights_json
                FROM analyses
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        records = []
        for row in rows:
            item = dict(row)
            try:
                item["insights"] = json.loads(item.get("insights_json") or "[]")
            except json.JSONDecodeError:
                item["insights"] = []
            records.append(item)
        return records

    def delete_analysis(self, analysis_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM analyses WHERE id = ?", (analysis_id,))

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM analyses")


# --- Theme ---------------------------------------------------------------
LIGHT = {
    "window": "#F3F6FB",
    "surface": "#FFFFFF",
    "sidebar": "#0F2744",
    "sidebar_text": "#E8EEF7",
    "sidebar_muted": "#93A4BB",
    "sidebar_active": "#1D4ED8",
    "accent": "#2563EB",
    "accent_hover": "#1D4ED8",
    "text": "#0F172A",
    "muted": "#64748B",
    "border": "#E2E8F0",
    "success": "#059669",
    "warning": "#D97706",
    "danger": "#DC2626",
    "card_shadow": "#0F172A14",
}

DARK = {
    "window": "#0B1220",
    "surface": "#151C2C",
    "sidebar": "#070D18",
    "sidebar_text": "#E5E7EB",
    "sidebar_muted": "#94A3B8",
    "sidebar_active": "#2563EB",
    "accent": "#3B82F6",
    "accent_hover": "#60A5FA",
    "text": "#E5E7EB",
    "muted": "#94A3B8",
    "border": "#243044",
    "success": "#34D399",
    "warning": "#FBBF24",
    "danger": "#F87171",
    "card_shadow": "#00000055",
}


def build_stylesheet(dark: bool = False) -> str:
    c = DARK if dark else LIGHT
    return f"""
    QMainWindow, QWidget#Root {{
        background: {c['window']};
        color: {c['text']};
        font-family: "Segoe UI", "Inter", sans-serif;
        font-size: 13px;
    }}
    QWidget#Sidebar {{
        background: {c['sidebar']};
        color: {c['sidebar_text']};
    }}
    QLabel#BrandTitle {{
        color: #FFFFFF;
        font-size: 18px;
        font-weight: 700;
    }}
    QLabel#BrandSub {{
        color: {c['sidebar_muted']};
        font-size: 11px;
    }}
    QPushButton#NavButton {{
        background: transparent;
        color: {c['sidebar_text']};
        border: none;
        border-radius: 10px;
        padding: 10px 14px;
        text-align: left;
        font-size: 13px;
        font-weight: 600;
    }}
    QPushButton#NavButton:hover {{
        background: rgba(255,255,255,0.08);
    }}
    QPushButton#NavButton[active="true"] {{
        background: {c['sidebar_active']};
        color: #FFFFFF;
    }}
    QFrame#Card, QFrame#TableCard {{
        background: {c['surface']};
        border: 1px solid {c['border']};
        border-radius: 14px;
    }}
    QLabel#PageTitle {{
        font-size: 26px;
        font-weight: 700;
        color: {c['text']};
    }}
    QLabel#PageSubtitle {{
        color: {c['muted']};
        font-size: 13px;
    }}
    QLabel#CardKicker {{
        color: {c['muted']};
        font-size: 11px;
        font-weight: 600;
        letter-spacing: 0.4px;
    }}
    QLabel#CardValue {{
        font-size: 24px;
        font-weight: 700;
        color: {c['text']};
    }}
    QPushButton {{
        background: {c['accent']};
        color: #FFFFFF;
        border: none;
        border-radius: 10px;
        padding: 8px 16px;
        font-weight: 600;
        min-height: 34px;
    }}
    QPushButton:hover {{
        background: {c['accent_hover']};
    }}
    QPushButton:disabled {{
        background: {c['border']};
        color: {c['muted']};
    }}
    QPushButton#Ghost, QPushButton#Secondary {{
        background: {c['surface']};
        color: {c['text']};
        border: 1px solid {c['border']};
    }}
    QPushButton#Ghost:hover, QPushButton#Secondary:hover {{
        border-color: {c['accent']};
        color: {c['accent']};
        background: {c['surface']};
    }}
    QPushButton#Danger {{
        background: {c['danger']};
    }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
        background: {c['surface']};
        color: {c['text']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 6px 10px;
        min-height: 32px;
    }}
    QComboBox QAbstractItemView {{
        background: {c['surface']};
        color: {c['text']};
        selection-background-color: {c['accent']};
    }}
    QTableView {{
        background: {c['surface']};
        alternate-background-color: {c['window']};
        color: {c['text']};
        gridline-color: {c['border']};
        border: 1px solid {c['border']};
        border-radius: 10px;
        selection-background-color: {c['accent']};
        selection-color: #FFFFFF;
    }}
    QHeaderView::section {{
        background: {c['window']};
        color: {c['text']};
        border: none;
        border-bottom: 1px solid {c['border']};
        padding: 8px;
        font-weight: 700;
    }}
    QScrollArea {{
        border: none;
        background: transparent;
    }}
    QProgressBar {{
        border: none;
        background: {c['border']};
        border-radius: 6px;
        text-align: center;
        color: {c['text']};
        height: 10px;
    }}
    QProgressBar::chunk {{
        background: {c['accent']};
        border-radius: 6px;
    }}
    QStatusBar {{
        background: {c['surface']};
        color: {c['muted']};
        border-top: 1px solid {c['border']};
    }}
    QCheckBox, QRadioButton {{
        color: {c['text']};
        spacing: 8px;
    }}
    QSplitter::handle {{
        background: {c['border']};
    }}
    """


# --- Reusable widgets ----------------------------------------------------
class DataFrameModel(QAbstractTableModel):
    def __init__(self, frame: pd.DataFrame | None = None) -> None:
        super().__init__()
        self._df = frame if frame is not None else pd.DataFrame()

    def set_frame(self, frame: pd.DataFrame) -> None:
        self.beginResetModel()
        self._df = frame
        self.endResetModel()

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return 0 if parent and parent.isValid() else len(self._df)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        return 0 if parent and parent.isValid() else self._df.shape[1]

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return None
        value = self._df.iat[index.row(), index.column()]
        if pd.isna(value):
            return ""
        text = str(value)
        return text if len(text) < 200 else text[:197] + "..."

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return str(self._df.columns[section])
        if self._df.index.dtype != object:
            try:
                return str(self._df.index[section])
            except Exception:
                return str(section)
        return str(section)


class DataTable(QTableView):
    def __init__(self) -> None:
        super().__init__()
        self._model = DataFrameModel()
        self.setModel(self._model)
        self.setAlternatingRowColors(True)
        self.setSortingEnabled(False)
        self.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.horizontalHeader().setStretchLastSection(True)
        self.verticalHeader().setVisible(True)
        self.setObjectName("TableCard")

    def show_frame(self, frame: pd.DataFrame, max_rows: int = 400) -> None:
        self._model.set_frame(frame.head(max_rows).reset_index(drop=True))
        self.resizeColumnsToContents()


class StatCard(QFrame):
    def __init__(self, kicker: str, value: str, hint: str = "") -> None:
        super().__init__()
        self.setObjectName("Card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        self._kicker = QLabel(kicker.upper())
        self._kicker.setObjectName("CardKicker")
        self._value = QLabel(value)
        self._value.setObjectName("CardValue")
        self._hint = QLabel(hint)
        self._hint.setObjectName("PageSubtitle")
        self._hint.setWordWrap(True)
        layout.addWidget(self._kicker)
        layout.addWidget(self._value)
        layout.addWidget(self._hint)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_value(self, value: str, hint: str | None = None) -> None:
        self._value.setText(value)
        if hint is not None:
            self._hint.setText(hint)


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 8)
        heading = QLabel(title)
        heading.setObjectName("PageTitle")
        sub = QLabel(subtitle)
        sub.setObjectName("PageSubtitle")
        sub.setWordWrap(True)
        layout.addWidget(heading)
        layout.addWidget(sub)


class EmptyState(QFrame):
    def __init__(self, text: str, button: str, callback: Callable[[], None]) -> None:
        super().__init__()
        self.setObjectName("Card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 60, 40, 60)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label = QLabel(text)
        label.setObjectName("PageSubtitle")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setWordWrap(True)
        action = QPushButton(button)
        action.clicked.connect(callback)
        layout.addWidget(label)
        layout.addWidget(action, alignment=Qt.AlignmentFlag.AlignCenter)


class ChartCanvas(FigureCanvasQTAgg):
    def __init__(self, width: float = 6.4, height: float = 3.4) -> None:
        self.figure = Figure(figsize=(width, height), tight_layout=True)
        super().__init__(self.figure)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def axes(self):
        self.figure.clear()
        return self.figure.add_subplot(111)


def card_row(*widgets: QWidget) -> QWidget:
    wrap = QWidget()
    layout = QHBoxLayout(wrap)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(12)
    for widget in widgets:
        layout.addWidget(widget)
    return wrap


# --- Navigation ----------------------------------------------------------
NAV_ITEMS: list[tuple[str, str]] = [
    ("dashboard", "Dashboard"),
    ("import", "Import Data"),
    ("explorer", "Data Explorer"),
    ("quality", "Data Quality"),
    ("analytics", "Data Analytics"),
    ("patterns", "Pattern Detection"),
    ("cleaning", "Cleaning Studio"),
    ("reports", "Reports & Export"),
    ("history", "Analysis History"),
]


class Sidebar(QFrame):
    def __init__(self, on_navigate: Callable[[str], None], on_toggle_theme: Callable[[], None]) -> None:
        super().__init__()
        self.setObjectName("Sidebar")
        self.setFixedWidth(232)
        self._on_navigate = on_navigate
        self._buttons: dict[str, QPushButton] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 22, 16, 16)
        layout.setSpacing(6)

        brand = QLabel(APP_NAME.replace(" ", "\n"))
        brand.setObjectName("BrandTitle")
        version = QLabel(f"v{APP_VERSION}  ·  Offline")
        version.setObjectName("BrandSub")
        layout.addWidget(brand)
        layout.addWidget(version)
        layout.addSpacing(18)

        for key, label in NAV_ITEMS:
            button = QPushButton(label)
            button.setObjectName("NavButton")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setProperty("active", False)
            button.clicked.connect(lambda _=False, k=key: self._on_navigate(k))
            layout.addWidget(button)
            self._buttons[key] = button

        layout.addStretch(1)
        self._dataset = QLabel("No dataset loaded")
        self._dataset.setObjectName("BrandSub")
        self._dataset.setWordWrap(True)
        layout.addWidget(self._dataset)

        theme = QPushButton("Toggle light / dark")
        theme.setObjectName("Ghost")
        theme.clicked.connect(on_toggle_theme)
        layout.addWidget(theme)

    def set_active(self, key: str) -> None:
        for name, button in self._buttons.items():
            button.setProperty("active", name == key)
            button.style().unpolish(button)
            button.style().polish(button)

    def set_dataset_caption(self, text: str) -> None:
        self._dataset.setText(text)


# --- Page base -----------------------------------------------------------
class ModulePage(QWidget):
    def __init__(self, window: MainWindow, title: str, subtitle: str) -> None:
        super().__init__()
        self.window_ref = window
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(4, 4, 12, 12)
        self.body.setSpacing(14)
        self.body.addWidget(PageHeader(title, subtitle))
        scroll.setWidget(body)
        root.addWidget(scroll)

    def need_data(self, go_to: str = "import") -> bool:
        if self.window_ref.session is None:
            empty = EmptyState("Import a CSV or Excel file to use this module.", "Go to Import Data", lambda: self.window_ref.show_page(go_to))
            self.body.addWidget(empty, 1)
            return False
        return True

    def add_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        return card


# --- Dashboard page ------------------------------------------------------
class DashboardPage(ModulePage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(
            window,
            "Dashboard",
            "Overview of the current working dataset, automatic insights and recent analyses.",
        )
        actions = card_row(
            _nav_button("Import data", lambda: window.show_page("import")),
            _nav_button("Explore table", lambda: window.show_page("explorer")),
            _nav_button("Check quality", lambda: window.show_page("quality")),
            _nav_button("Clean data", lambda: window.show_page("cleaning")),
        )
        self.body.addWidget(actions)

        session = window.session
        if session is None:
            self.body.addWidget(
                EmptyState("No dataset loaded yet. Import a CSV, XLSX or XLS file to begin.", "Import Data", lambda: window.show_page("import")),
                1,
            )
        else:
            df = session.working
            profile = profile_dataset(df)
            report = quality_report(df)
            cards = card_row(
                StatCard("Rows", f"{profile.rows:,}", session.name),
                StatCard("Columns", str(profile.columns), f"{profile.numeric_count} numeric"),
                StatCard("Quality", f"{report.score:.0f}/100", report.grade),
                StatCard("Missing", f"{profile.missing_cells:,}", f"{report.missing_pct:.1f}% of cells"),
            )
            self.body.addWidget(cards)

            insight_card = self.add_card()
            il = QVBoxLayout(insight_card)
            title = QLabel("Automatic insights")
            title.setObjectName("CardValue")
            il.addWidget(title)
            for item in generate_insights(df)[:8]:
                line = QLabel(f"• {item.title}: {item.detail}")
                line.setWordWrap(True)
                line.setObjectName("PageSubtitle")
                il.addWidget(line)
            self.body.addWidget(insight_card)

        recent = self.add_card()
        rl = QVBoxLayout(recent)
        heading = QLabel("Recent analyses")
        heading.setObjectName("CardValue")
        rl.addWidget(heading)
        records = window.store.list_analyses(8)
        if not records:
            empty = QLabel("No saved analyses yet. Run a quality check or export a report, then save to history.")
            empty.setObjectName("PageSubtitle")
            empty.setWordWrap(True)
            rl.addWidget(empty)
        else:
            for rec in records:
                score = rec.get("quality_score")
                score_txt = f"{float(score):.0f}/100" if score is not None else "-"
                line = QLabel(f"{rec['name']}  ·  {rec['rows']}×{rec['columns']}  ·  {score_txt}  ·  {rec['created_at']}")
                line.setObjectName("PageSubtitle")
                rl.addWidget(line)
        self.body.addWidget(recent)
        self.body.addStretch(1)


def _nav_button(text: str, callback) -> QPushButton:
    button = QPushButton(text)
    button.clicked.connect(callback)
    return button


# --- Import page ---------------------------------------------------------
DATABASE_SUFFIXES = (".sqlite", ".sqlite3", ".db")
FILE_FILTER = (
    "Data files (*.csv *.xlsx *.xls *.json *.jsonl *.ndjson *.sqlite *.sqlite3 *.db *.bson);;"
    "Tabular (*.csv *.xlsx *.xls);;Documents (*.json *.jsonl *.ndjson);;"
    "Databases (*.sqlite *.sqlite3 *.db *.bson)"
)


class _MongoDialog(QDialog):
    """Small form that collects a MongoDB connection."""

    def __init__(self, parent) -> None:
        super().__init__(parent)
        self.setWindowTitle("Connect to MongoDB")
        self.resize(420, 0)
        form = QFormLayout(self)
        self._uri = QLineEdit("mongodb://localhost:27017")
        self._db = QLineEdit("test")
        self._col = QLineEdit()
        form.addRow("Connection URI", self._uri)
        form.addRow("Database", self._db)
        form.addRow("Collection", self._col)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def connection(self) -> tuple[str, str, str]:
        return self._uri.text().strip(), self._db.text().strip(), self._col.text().strip()


class ImportPage(ModulePage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(
            window,
            "Import Data",
            "Open a file or a MongoDB collection. The original data is never overwritten; analysis uses a working copy.",
        )
        card = self.add_card()
        layout = QVBoxLayout(card)
        hint = QLabel(
            "Supported: .csv, .xlsx, .xls, .json, .jsonl, .ndjson, .sqlite, .sqlite3, .db, .bson, "
            "or a live MongoDB collection. Large sources load in the background so the window stays responsive."
        )
        hint.setObjectName("PageSubtitle")
        hint.setWordWrap(True)
        row = QHBoxLayout()
        pick = QPushButton("Choose a file…")
        pick.clicked.connect(self._pick)
        mongo = QPushButton("Connect to MongoDB…")
        mongo.setObjectName("Secondary")
        mongo.clicked.connect(self._mongo)
        row.addWidget(pick)
        row.addWidget(mongo)
        row.addStretch(1)
        layout.addWidget(hint)
        layout.addLayout(row)

        paste_label = QLabel("Or paste a table (first line = column names, values separated by commas):")
        paste_label.setObjectName("PageSubtitle")
        self._text = QPlainTextEdit()
        self._text.setPlaceholderText("name,age,city\nAda,36,London\nLin,29,Oslo")
        self._text.setFixedHeight(160)
        paste_btn = QPushButton("Use pasted table")
        paste_btn.setObjectName("Secondary")
        paste_btn.clicked.connect(self._paste)
        layout.addWidget(paste_label)
        layout.addWidget(self._text)
        layout.addWidget(paste_btn)
        self.body.addWidget(card)

        if window.session is not None:
            preview = self.add_card()
            pl = QVBoxLayout(preview)
            caption = QLabel(
                f"Loaded: {window.session.name}  ·  {len(window.session.original):,} original rows  ·  "
                f"{len(window.session.working):,} working rows"
            )
            caption.setWordWrap(True)
            table = DataTable()
            table.show_frame(window.session.working)
            pl.addWidget(caption)
            pl.addWidget(table)
            self.body.addWidget(preview, 1)
        else:
            self.body.addStretch(1)

    def _pick(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import dataset", "", FILE_FILTER)
        if not path:
            return
        table = self._choose_table(path)
        self.window_ref.notify("Loading file…")
        self.window_ref.run_job(
            lambda: load_file(path, table),
            lambda frame: self.window_ref.set_dataset(frame, Path(path).stem, path),
        )

    def _choose_table(self, path: str) -> str | None:
        """Ask which table to use when a SQLite database holds more than one."""
        if Path(path).suffix.lower() not in DATABASE_SUFFIXES:
            return None
        try:
            tables = list_sqlite_tables(path)
        except Exception:
            return None  # not a real database; let the loader report it
        if len(tables) <= 1:
            return tables[0] if tables else None
        table, ok = QInputDialog.getItem(self, "Choose a table", "This database has several tables:", tables, 0, False)
        return table if ok else None

    def _mongo(self) -> None:
        dialog = _MongoDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        uri, database, collection = dialog.connection()
        if not (uri and database and collection):
            self.window_ref.notify("URI, database and collection are all required.", error=True)
            return
        self.window_ref.notify("Reading MongoDB collection…")
        self.window_ref.run_job(
            lambda: read_mongo(uri, database, collection),
            lambda frame: self.window_ref.set_dataset(frame, f"{database}.{collection}", uri),
        )

    def _paste(self) -> None:
        text = self._text.toPlainText().strip()
        if not text:
            self.window_ref.notify("Paste a table first.", error=True)
            return
        try:
            frame = validate_frame(pd.read_csv(StringIO(text)))
        except (DataImportError, Exception) as exc:
            self.window_ref.notify(f"Could not read the pasted table: {exc}", error=True)
            return
        self.window_ref.set_dataset(frame, "Pasted table", "manual entry")


# --- Explorer page -------------------------------------------------------
class ExplorerPage(ModulePage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(
            window,
            "Data Explorer",
            "Search, sort and filter the working copy. The original import stays unchanged.",
        )
        if not self.need_data():
            return
        self._df = window.session.working
        cards = card_row(
            StatCard("Working rows", f"{len(self._df):,}"),
            StatCard("Columns", str(self._df.shape[1])),
            StatCard("Preview cap", str(PREVIEW_ROWS), "Full data stays in memory"),
        )
        self.body.addWidget(cards)

        controls = self.add_card()
        cl = QHBoxLayout(controls)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search any column…")
        self._column = QComboBox()
        self._column.addItem("All columns")
        self._column.addItems([str(c) for c in self._df.columns])
        self._sort = QComboBox()
        self._sort.addItem("No sort")
        self._sort.addItems([str(c) for c in self._df.columns])
        self._order = QComboBox()
        self._order.addItems(["Ascending", "Descending"])
        apply_btn = QPushButton("Apply")
        apply_btn.clicked.connect(self._apply)
        reset = QPushButton("Reset view")
        reset.setObjectName("Secondary")
        reset.clicked.connect(self._reset)
        cl.addWidget(QLabel("Find"))
        cl.addWidget(self._search, 1)
        cl.addWidget(self._column)
        cl.addWidget(self._sort)
        cl.addWidget(self._order)
        cl.addWidget(apply_btn)
        cl.addWidget(reset)
        self.body.addWidget(controls)

        self._status = QLabel()
        self._status.setObjectName("PageSubtitle")
        self.body.addWidget(self._status)
        self._table = DataTable()
        self.body.addWidget(self._table, 1)
        self._reset()

    def _reset(self) -> None:
        self._search.clear()
        self._column.setCurrentIndex(0)
        self._sort.setCurrentIndex(0)
        self._show(self._df)

    def _apply(self) -> None:
        view = self._df
        query = self._search.text().strip()
        column = self._column.currentText()
        if query:
            if column == "All columns":
                mask = pd.Series(False, index=view.index)
                for name in view.columns:
                    mask = mask | view[name].astype(str).str.contains(query, case=False, na=False)
                view = view.loc[mask]
            else:
                view = view.loc[view[column].astype(str).str.contains(query, case=False, na=False)]
        sort_col = self._sort.currentText()
        if sort_col != "No sort":
            view = view.sort_values(sort_col, ascending=self._order.currentText() == "Ascending", kind="mergesort")
        self._show(view)

    def _show(self, view: pd.DataFrame) -> None:
        self._status.setText(f"Showing {min(len(view), PREVIEW_ROWS):,} of {len(view):,} matching rows (working copy).")
        self._table.show_frame(view, PREVIEW_ROWS)


# --- Quality page --------------------------------------------------------
class QualityPage(ModulePage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(
            window,
            "Data Quality",
            "Read-only checks on the working copy. Score starts at 100 and subtracts documented penalties.",
        )
        if not self.need_data():
            return
        df = window.session.working
        report = quality_report(df)
        cards = card_row(
            StatCard("Score", f"{report.score:.0f}/100", report.grade),
            StatCard("Missing cells", f"{report.missing_cells:,}", f"{report.missing_pct:.1f}%"),
            StatCard("Duplicate rows", f"{report.duplicate_rows:,}", f"{report.duplicate_pct:.1f}%"),
            StatCard("Outliers (IQR)", f"{report.outlier_values:,}"),
        )
        self.body.addWidget(cards)

        formula = self.add_card()
        fl = QVBoxLayout(formula)
        title = QLabel("How the score is calculated")
        title.setObjectName("CardValue")
        detail = QLabel(
            "Start at 100. Subtract: missing cells (up to 30), duplicate rows (up to 20), "
            "type issues (up to 15), IQR outliers (up to 15), inconsistent text (up to 10), "
            "invalid/infinite numbers (up to 10). Current penalties: "
            + ", ".join(f"{k} -{v}" for k, v in report.penalties.items() if v)
            + (" none" if not any(report.penalties.values()) else "")
            + "."
        )
        detail.setWordWrap(True)
        detail.setObjectName("PageSubtitle")
        fl.addWidget(title)
        fl.addWidget(detail)
        self.body.addWidget(formula)

        findings = pd.DataFrame(
            [{"kind": f.kind, "column": f.column or "-", "count": f.count, "message": f.message} for f in report.findings]
        )
        table_card = self.add_card()
        tl = QVBoxLayout(table_card)
        heading = QLabel("Findings")
        heading.setObjectName("CardValue")
        tl.addWidget(heading)
        if findings.empty:
            ok = QLabel("No problems found on the working copy.")
            ok.setObjectName("PageSubtitle")
            tl.addWidget(ok)
        else:
            table = DataTable()
            table.show_frame(findings, max_rows=500)
            tl.addWidget(table)
        self.body.addWidget(table_card, 1)

        save = QPushButton("Save this analysis to history")
        save.clicked.connect(lambda: window.save_current_analysis(f"Quality {report.score:.0f}/100"))
        self.body.addWidget(save)


# --- Analytics page ------------------------------------------------------
class AnalyticsPage(ModulePage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(
            window,
            "Data Analytics",
            "Descriptive statistics, histograms and Pearson correlations computed locally.",
        )
        if not self.need_data():
            return
        self._df = window.session.working
        summary = numeric_summary(self._df)
        cards = card_row(
            StatCard("Numeric columns", str(self._df.select_dtypes("number").shape[1])),
            StatCard("Strong pairs", str(len(strong_correlations(self._df)))),
        )
        self.body.addWidget(cards)

        stats_card = self.add_card()
        sl = QVBoxLayout(stats_card)
        sl.addWidget(QLabel("Numeric summary (count, mean, spread, skew)"))
        table = DataTable()
        if summary.empty:
            sl.addWidget(QLabel("No numeric columns to summarise."))
        else:
            shown = summary.reset_index().rename(columns={"index": "column"})
            table.show_frame(shown, 200)
            sl.addWidget(table)
        self.body.addWidget(stats_card)

        dist_card = self.add_card()
        dl = QVBoxLayout(dist_card)
        controls = QHBoxLayout()
        self._column = QComboBox()
        cols = [str(c) for c in self._df.columns]
        self._column.addItems(cols)
        numeric = top_numeric_columns(self._df)
        if numeric:
            self._column.setCurrentText(numeric[0])
        draw = QPushButton("Update chart")
        draw.clicked.connect(self._draw)
        controls.addWidget(QLabel("Distribution for"))
        controls.addWidget(self._column, 1)
        controls.addWidget(draw)
        self._canvas = ChartCanvas()
        dl.addLayout(controls)
        dl.addWidget(self._canvas)
        self.body.addWidget(dist_card)

        corr_card = self.add_card()
        cl = QVBoxLayout(corr_card)
        cl.addWidget(QLabel("Correlation heatmap (Pearson)"))
        self._heat = ChartCanvas(height=4.2)
        cl.addWidget(self._heat)
        pairs = strong_correlations(self._df)
        if pairs:
            lines = QLabel(
                "Strong significant pairs: "
                + "; ".join(f"{p.first}↔{p.second} r={p.r:.2f}" for p in pairs[:6])
            )
            lines.setWordWrap(True)
            lines.setObjectName("PageSubtitle")
            cl.addWidget(lines)
        self.body.addWidget(corr_card)
        self._draw()
        self._draw_heatmap()

    def _draw(self) -> None:
        column = self._column.currentText()
        ax = self._canvas.axes()
        series = self._df[column].dropna().head(CHART_SAMPLE_ROWS)
        if series.empty:
            ax.set_title("No values to plot")
        elif pd.api.types.is_numeric_dtype(series):
            ax.hist(series.astype(float), bins=min(30, max(8, series.nunique())), color="#2563EB", edgecolor="white")
            ax.set_xlabel(column)
            ax.set_ylabel("Count")
        else:
            counts = series.astype(str).value_counts().head(15)
            ax.bar(counts.index.astype(str), counts.values, color="#2563EB")
            ax.tick_params(axis="x", rotation=40)
            ax.set_ylabel("Count")
        ax.set_title(f"Distribution of {column}")
        self._canvas.draw()

    def _draw_heatmap(self) -> None:
        matrix = correlation_matrix(self._df)
        ax = self._heat.axes()
        if matrix.empty:
            ax.set_title("Need at least two numeric columns")
            self._heat.draw()
            return
        image = ax.imshow(matrix.to_numpy(), cmap="Blues", vmin=-1, vmax=1)
        ax.set_xticks(range(len(matrix.columns)))
        ax.set_yticks(range(len(matrix.index)))
        ax.set_xticklabels(matrix.columns, rotation=45, ha="right", fontsize=8)
        ax.set_yticklabels(matrix.index, fontsize=8)
        self._heat.figure.colorbar(image, ax=ax, fraction=0.046)
        ax.set_title("Pearson correlation")
        self._heat.draw()


# --- Pattern detection page ----------------------------------------------
class PatternPage(ModulePage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(
            window,
            "Pattern Detection",
            "Find numeric outliers with the 1.5×IQR rule or a Z-score threshold. Detection never edits the data.",
        )
        if not self.need_data():
            return
        self._df = window.session.working
        numeric = top_numeric_columns(self._df, 20)
        if not numeric:
            self.body.addWidget(QLabel("This dataset has no numeric columns to scan for outliers."))
            return

        controls = self.add_card()
        cl = QHBoxLayout(controls)
        self._method = QComboBox()
        self._method.addItems(["IQR", "Z-score"])
        self._factor = QDoubleSpinBox()
        self._factor.setRange(1.0, 4.0)
        self._factor.setValue(1.5)
        self._factor.setSingleStep(0.1)
        self._z = QDoubleSpinBox()
        self._z.setRange(2.0, 6.0)
        self._z.setValue(3.0)
        self._z.setSingleStep(0.1)
        run = QPushButton("Detect")
        run.clicked.connect(self._run)
        cl.addWidget(QLabel("Method"))
        cl.addWidget(self._method)
        cl.addWidget(QLabel("IQR factor"))
        cl.addWidget(self._factor)
        cl.addWidget(QLabel("Z threshold"))
        cl.addWidget(self._z)
        cl.addWidget(run)
        cl.addStretch(1)
        self.body.addWidget(controls)

        self._cards_host = QVBoxLayout()
        self.body.addLayout(self._cards_host)
        self._table = DataTable()
        self.body.addWidget(self._table, 1)
        self._canvas = ChartCanvas()
        self._column = QComboBox()
        self._column.addItems(numeric)
        chart_row = QHBoxLayout()
        chart_row.addWidget(QLabel("Box plot"))
        chart_row.addWidget(self._column)
        refresh = QPushButton("Refresh plot")
        refresh.setObjectName("Secondary")
        refresh.clicked.connect(self._plot)
        chart_row.addWidget(refresh)
        chart_row.addStretch(1)
        self.body.addLayout(chart_row)
        self.body.addWidget(self._canvas)
        self._run()
        self._plot()

    def _run(self) -> None:
        method = self._method.currentText()
        if method == "IQR":
            findings = detect_iqr(self._df, self._factor.value())
        else:
            findings = detect_zscore(self._df, self._z.value())
        while self._cards_host.count():
            item = self._cards_host.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        total = sum(f.count for f in findings)
        self._cards_host.addWidget(
            card_row(
                StatCard("Method", method),
                StatCard("Flagged values", f"{total:,}"),
                StatCard("Columns affected", str(len(findings))),
            )
        )
        rows = combined_outlier_rows(self._df, method, self._factor.value(), self._z.value())
        self._table.show_frame(rows, 400)

    def _plot(self) -> None:
        column = self._column.currentText()
        ax = self._canvas.axes()
        values = self._df[column].dropna().astype(float).head(CHART_SAMPLE_ROWS)
        ax.boxplot(values.to_numpy(), orientation="vertical", tick_labels=[column])
        ax.set_title(f"Box plot of {column}")
        self._canvas.draw()


# --- Cleaning page -------------------------------------------------------
class CleaningPage(ModulePage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(
            window,
            "Data Cleaning Studio",
            "Edits apply only to the working copy. Preview first. Undo restores the previous working version.",
        )
        if not self.need_data():
            return
        session = window.session
        df = session.working
        self._steps = suggest_safe_cleaning(df)
        self._checks: list[QCheckBox] = []

        cards = card_row(
            StatCard("Original rows", f"{len(session.original):,}", "Never modified"),
            StatCard("Working rows", f"{len(df):,}"),
            StatCard("Undo steps", str(len(session.undo_stack))),
        )
        self.body.addWidget(cards)

        suggest = self.add_card()
        sl = QVBoxLayout(suggest)
        sl.addWidget(QLabel("Safe automatic suggestions"))
        if not self._steps:
            ok = QLabel("Nothing to fix automatically.")
            ok.setObjectName("PageSubtitle")
            sl.addWidget(ok)
        else:
            for step in self._steps:
                box = QCheckBox(f"{step.title}: {step.detail}" + (f" ({step.column})" if step.column else ""))
                box.setChecked(True)
                sl.addWidget(box)
                self._checks.append(box)
            preview_btn = QPushButton("Preview selected")
            apply_btn = QPushButton("Apply selected")
            preview_btn.setObjectName("Secondary")
            preview_btn.clicked.connect(self._preview_selected)
            apply_btn.clicked.connect(self._apply_selected)
            row = QHBoxLayout()
            row.addWidget(preview_btn)
            row.addWidget(apply_btn)
            row.addStretch(1)
            sl.addLayout(row)
        self.body.addWidget(suggest)

        manual = self.add_card()
        ml = QVBoxLayout(manual)
        ml.addWidget(QLabel("Manual tools"))
        cols = [str(c) for c in df.columns]
        self._column = QComboBox()
        self._column.addItems(cols)
        self._strategy = QComboBox()
        self._strategy.addItems(list(FILL_STRATEGIES))
        self._constant = QLineEdit()
        self._constant.setPlaceholderText("Constant fill value")
        self._dtype = QComboBox()
        self._dtype.addItems(["numeric", "datetime", "text", "category"])
        tools = QHBoxLayout()
        fill = QPushButton("Fill missing")
        fill.clicked.connect(self._fill)
        drop = QPushButton("Drop missing rows")
        drop.setObjectName("Secondary")
        drop.clicked.connect(self._drop_missing)
        dupes = QPushButton("Remove duplicates")
        dupes.setObjectName("Secondary")
        dupes.clicked.connect(self._dupes)
        types = QPushButton("Convert type")
        types.setObjectName("Secondary")
        types.clicked.connect(self._types)
        tools.addWidget(self._column)
        tools.addWidget(self._strategy)
        tools.addWidget(self._constant)
        tools.addWidget(fill)
        tools.addWidget(drop)
        tools.addWidget(dupes)
        tools.addWidget(self._dtype)
        tools.addWidget(types)
        ml.addLayout(tools)
        self.body.addWidget(manual)

        history = QHBoxLayout()
        undo = QPushButton("Undo")
        redo = QPushButton("Redo")
        reset = QPushButton("Reset working copy to original")
        undo.setObjectName("Secondary")
        redo.setObjectName("Secondary")
        reset.setObjectName("Danger")
        undo.clicked.connect(self._undo)
        redo.clicked.connect(self._redo)
        reset.clicked.connect(self._reset)
        history.addWidget(undo)
        history.addWidget(redo)
        history.addWidget(reset)
        history.addStretch(1)
        self.body.addLayout(history)

        self._preview_label = QLabel("Working copy preview")
        self._preview_label.setObjectName("PageSubtitle")
        self.body.addWidget(self._preview_label)
        self._table = DataTable()
        self._table.show_frame(df)
        self.body.addWidget(self._table, 1)

    def _chosen(self):
        return [step for step, box in zip(self._steps, self._checks) if box.isChecked()]

    def _preview_selected(self) -> None:
        chosen = self._chosen()
        if not chosen:
            self.window_ref.notify("Tick at least one suggestion first.", error=True)
            return
        before = self.window_ref.session.working
        try:
            after = apply_steps(before, chosen)
        except Exception as exc:
            self.window_ref.notify(str(exc), error=True)
            return
        preview = preview_changes(before, after)
        self._preview_label.setText(
            f"Preview (not applied): rows {preview.rows_before}→{preview.rows_after}, "
            f"cells changed {preview.cells_changed}, missing {preview.missing_before}→{preview.missing_after}, "
            f"duplicates {preview.duplicates_before}→{preview.duplicates_after}."
        )
        self._table.show_frame(after)

    def _apply_selected(self) -> None:
        chosen = self._chosen()
        if not chosen:
            self.window_ref.notify("Tick at least one suggestion first.", error=True)
            return
        before = self.window_ref.session.working
        try:
            after = apply_steps(before, chosen)
        except Exception as exc:
            self.window_ref.notify(str(exc), error=True)
            return
        preview = preview_changes(before, after)
        text = (
            f"Rows: {preview.rows_before} → {preview.rows_after}\n"
            f"Cells changed: {preview.cells_changed}\n"
            f"Missing cells: {preview.missing_before} → {preview.missing_after}\n\nApply to the working copy?"
        )
        if QMessageBox.question(self, "Confirm cleaning", text) != QMessageBox.StandardButton.Yes:
            return
        self.window_ref.session.apply(" + ".join(s.title for s in chosen), after)
        self.window_ref.notify(f"Applied {len(chosen)} change(s) to the working copy.")
        self.window_ref.reload_page()

    def _fill(self) -> None:
        column = self._column.currentText()
        try:
            after, filled = fill_missing(
                self.window_ref.session.working,
                column,
                self._strategy.currentText(),
                self._constant.text(),
            )
        except ValueError as exc:
            self.window_ref.notify(str(exc), error=True)
            return
        preview = preview_changes(self.window_ref.session.working, after)
        self._preview_label.setText(f"Preview fill: {filled} cell(s) in '{column}'. Rows unchanged ({preview.rows_after}).")
        self._table.show_frame(after)
        if QMessageBox.question(self, "Apply fill", f"Fill {filled} missing value(s) in '{column}'?") != QMessageBox.StandardButton.Yes:
            return
        self.window_ref.session.apply(f"Fill missing in {column} ({self._strategy.currentText()})", after)
        self.window_ref.reload_page()

    def _drop_missing(self) -> None:
        after, removed = drop_missing_rows(self.window_ref.session.working, self._column.currentText())
        if QMessageBox.question(self, "Drop rows", f"Remove {removed} row(s) with missing '{self._column.currentText()}'?") != QMessageBox.StandardButton.Yes:
            return
        self.window_ref.session.apply(f"Drop missing rows in {self._column.currentText()}", after)
        self.window_ref.reload_page()

    def _dupes(self) -> None:
        after, removed = remove_duplicates(self.window_ref.session.working)
        if QMessageBox.question(self, "Remove duplicates", f"Remove {removed} duplicate row(s)?") != QMessageBox.StandardButton.Yes:
            return
        self.window_ref.session.apply("Remove duplicates", after)
        self.window_ref.reload_page()

    def _types(self) -> None:
        column = self._column.currentText()
        kind = self._dtype.currentText()
        after = convert_dtype(self.window_ref.session.working, column, kind)
        if QMessageBox.question(self, "Convert type", f"Convert '{column}' to {kind}? Invalid values become blank.") != QMessageBox.StandardButton.Yes:
            return
        self.window_ref.session.apply(f"Convert {column} to {kind}", after)
        self.window_ref.reload_page()

    def _undo(self) -> None:
        label = self.window_ref.session.undo()
        self.window_ref.notify(f"Undid: {label}" if label else "Nothing to undo.")
        self.window_ref.reload_page()

    def _redo(self) -> None:
        label = self.window_ref.session.redo()
        self.window_ref.notify(f"Redid: {label}" if label else "Nothing to redo.")
        self.window_ref.reload_page()

    def _reset(self) -> None:
        if QMessageBox.question(self, "Reset", "Replace the working copy with the original import?") != QMessageBox.StandardButton.Yes:
            return
        self.window_ref.session.reset_working()
        self.window_ref.reload_page()


# --- Reports page --------------------------------------------------------
class ReportsPage(ModulePage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(
            window,
            "Reports & Export",
            "Export the working copy. The original import is never changed by exporting.",
        )
        if not self.need_data():
            return
        session = window.session
        df = session.working
        report = quality_report(df)
        self.body.addWidget(
            card_row(
                StatCard("Working rows", f"{len(df):,}"),
                StatCard("Original rows", f"{len(session.original):,}"),
                StatCard("Quality", f"{report.score:.0f}/100"),
            )
        )
        card = self.add_card()
        layout = QVBoxLayout(card)
        layout.addWidget(QLabel("Choose a format. Files are written where you pick; nothing is uploaded."))
        row = QHBoxLayout()
        csv_btn = QPushButton("Export CSV")
        xlsx_btn = QPushButton("Export Excel")
        pdf_btn = QPushButton("Export PDF report")
        html_btn = QPushButton("Export Plotly HTML chart")
        html_btn.setObjectName("Secondary")
        csv_btn.clicked.connect(self._csv)
        xlsx_btn.clicked.connect(self._excel)
        pdf_btn.clicked.connect(self._pdf)
        html_btn.clicked.connect(self._html)
        row.addWidget(csv_btn)
        row.addWidget(xlsx_btn)
        row.addWidget(pdf_btn)
        row.addWidget(html_btn)
        row.addStretch(1)
        layout.addLayout(row)
        save = QPushButton("Also save this snapshot to Analysis History")
        save.setObjectName("Secondary")
        save.clicked.connect(lambda: window.save_current_analysis("Exported report"))
        layout.addWidget(save)
        self.body.addWidget(card)
        self.body.addStretch(1)

    def _csv(self) -> None:
        df = self.window_ref.session.working
        self._write("CSV files (*.csv)", ".csv", lambda path: export_csv(df, path) or path)

    def _excel(self) -> None:
        df = self.window_ref.session.working
        self._write("Excel files (*.xlsx)", ".xlsx", lambda path: export_excel(df, path) or path)

    def _html(self) -> None:
        df = self.window_ref.session.working
        self._write("HTML files (*.html)", ".html", lambda path: export_plotly_html(df, path) or path)

    def _pdf(self) -> None:
        session = self.window_ref.session

        def build(path: Path) -> Path:
            df = session.working
            report = quality_report(df)
            insights = generate_insights(df)
            summary = [
                f"Dataset: {session.name}",
                f"Source: {session.source_path}",
                f"Working rows: {len(df):,}  ·  Original rows: {len(session.original):,}  ·  Columns: {df.shape[1]}",
                f"Quality score: {report.score:.0f}/100 ({report.grade})",
                f"Missing cells: {report.missing_cells:,}  ·  Duplicates: {report.duplicate_rows:,}",
                "Insights:",
                *[f"• {item.title}: {item.detail}" for item in insights[:10]],
            ]
            stats = numeric_summary(df).reset_index().rename(columns={"index": "column"})
            export_pdf_report(
                path,
                f"{session.name} analysis report",
                summary,
                df,
                extra_tables=[("Numeric summary", stats)] if not stats.empty else None,
            )
            return path

        self._write("PDF files (*.pdf)", ".pdf", build)

    def _write(self, filter_name: str, extension: str, worker) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export", f"{self.window_ref.session.name}{extension}", filter_name)
        if not path:
            return
        target = Path(path)
        self.window_ref.notify("Writing file…")
        self.window_ref.run_job(
            lambda: worker(target),
            lambda done: self.window_ref.notify(f"Saved {Path(str(done)).name}"),
        )


# --- History page --------------------------------------------------------
class HistoryPage(ModulePage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(
            window,
            "Analysis History",
            "Previous analyses stored in a local SQLite database under your AppData folder.",
        )
        records = window.store.list_analyses(100)
        card = self.add_card()
        layout = QVBoxLayout(card)
        path_label = QLabel(f"Database: {window.store._path}")
        path_label.setObjectName("PageSubtitle")
        path_label.setWordWrap(True)
        layout.addWidget(path_label)
        if not records:
            empty = QLabel("No history yet. Save an analysis from Data Quality or Reports.")
            empty.setObjectName("PageSubtitle")
            layout.addWidget(empty)
        else:
            table = DataTable()
            frame = pd.DataFrame(
                [
                    {
                        "id": r["id"],
                        "name": r["name"],
                        "rows": r["rows"],
                        "columns": r["columns"],
                        "quality": r["quality_score"],
                        "created": r["created_at"],
                        "source": r["source_path"],
                        "notes": r["notes"],
                    }
                    for r in records
                ]
            )
            table.show_frame(frame, 200)
            layout.addWidget(table)
            latest = records[0]
            insights = latest.get("insights") or []
            detail = QLabel("Latest insights:\n" + "\n".join(f"• {line}" for line in insights[:8]))
            detail.setWordWrap(True)
            layout.addWidget(detail)

        buttons = QHBoxLayout()
        save = QPushButton("Save current dataset snapshot")
        save.clicked.connect(lambda: window.save_current_analysis("Manual snapshot"))
        clear = QPushButton("Clear history")
        clear.setObjectName("Danger")
        clear.clicked.connect(self._clear)
        buttons.addWidget(save)
        buttons.addWidget(clear)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self.body.addWidget(card, 1)

    def _clear(self) -> None:
        if QMessageBox.question(self, "Clear history", "Delete all saved analyses from this computer?") != QMessageBox.StandardButton.Yes:
            return
        self.window_ref.store.clear()
        self.window_ref.notify("History cleared.")
        self.window_ref.reload_page()


# --- Main window ---------------------------------------------------------
PAGES = {
    "dashboard": DashboardPage,
    "import": ImportPage,
    "explorer": ExplorerPage,
    "quality": QualityPage,
    "analytics": AnalyticsPage,
    "patterns": PatternPage,
    "cleaning": CleaningPage,
    "reports": ReportsPage,
    "history": HistoryPage,
}


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        self.setMinimumSize(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT)
        self.resize(*DEFAULT_WINDOW_SIZE)
        icon = asset_path("icons", "app.ico")
        if icon.exists():
            self.setWindowIcon(QIcon(str(icon)))

        self.store = HistoryStore()
        self.session: DatasetSession | None = None
        self.dark = False
        self._page_key = "dashboard"
        self._runner = JobRunner(self)

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.sidebar = Sidebar(self.show_page, self.toggle_theme)
        layout.addWidget(self.sidebar)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(24, 20, 24, 12)
        self.stack = QStackedWidget()
        right_layout.addWidget(self.stack, 1)
        layout.addWidget(right, 1)

        self._progress = QProgressBar()
        self._progress.setRange(0, 0)
        self._progress.setVisible(False)
        self._progress.setFixedWidth(180)
        self.statusBar().addPermanentWidget(self._progress)
        self.apply_theme()
        self.show_page("dashboard")
        self._placed = False

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._placed:
            self._placed = True
            self._fit_on_screen()

    def _fit_on_screen(self) -> None:
        """Clamp to the desktop and centre so the native title bar stays visible."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        width = min(DEFAULT_WINDOW_SIZE[0], area.width() - 40)
        height = min(DEFAULT_WINDOW_SIZE[1], area.height() - 40)
        self.resize(max(width, MIN_WINDOW_WIDTH), max(height, MIN_WINDOW_HEIGHT))
        frame = self.frameGeometry()
        frame.moveCenter(area.center())
        frame.moveTop(max(frame.top(), area.top()))
        frame.moveLeft(max(frame.left(), area.left()))
        self.move(frame.topLeft())

    def apply_theme(self) -> None:
        self.setStyleSheet(build_stylesheet(self.dark))

    def toggle_theme(self) -> None:
        self.dark = not self.dark
        self.apply_theme()
        self.reload_page()

    def show_page(self, key: str) -> None:
        self._page_key = key
        page = PAGES[key](self)
        while self.stack.count():
            old = self.stack.widget(0)
            self.stack.removeWidget(old)
            old.deleteLater()
        self.stack.addWidget(page)
        self.sidebar.set_active(key)

    def reload_page(self) -> None:
        self.show_page(self._page_key)
        self._refresh_caption()

    def set_dataset(self, frame: pd.DataFrame, name: str, source: str) -> None:
        self.session = DatasetSession.from_frame(frame, name, source)
        self._refresh_caption()
        self.notify(f"Loaded {name} ({len(frame):,} rows × {frame.shape[1]} columns).")
        self.show_page("explorer")

    def _refresh_caption(self) -> None:
        if self.session is None:
            self.sidebar.set_dataset_caption("No dataset loaded")
            return
        df = self.session.working
        self.sidebar.set_dataset_caption(f"{self.session.name}\n{len(df):,} rows × {df.shape[1]} cols")

    def notify(self, message: str, error: bool = False) -> None:
        self.statusBar().showMessage(message, 8000)
        if error:
            QMessageBox.warning(self, APP_NAME, message)

    def save_current_analysis(self, notes: str = "") -> None:
        if self.session is None:
            self.notify("Import a dataset first.", error=True)
            return
        df = self.session.working
        report = quality_report(df)
        insights = [f"{i.title}: {i.detail}" for i in generate_insights(df)]
        self.store.save_analysis(
            self.session.name,
            self.session.source_path,
            len(df),
            df.shape[1],
            report.score,
            notes,
            insights,
        )
        self.notify("Saved to analysis history.")

    def run_job(self, fn, on_done) -> None:
        if self._runner.busy:
            self.notify("Please wait for the current task to finish.", error=True)
            return
        self._progress.setVisible(True)

        def done(result) -> None:
            self._progress.setVisible(False)
            on_done(result)

        def fail(message: str) -> None:
            self._progress.setVisible(False)
            self.notify(message, error=True)

        self._runner.start(fn, done, fail)


# --- Entry point ---------------------------------------------------------
def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    icon = asset_path("icons", "app.ico")
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
