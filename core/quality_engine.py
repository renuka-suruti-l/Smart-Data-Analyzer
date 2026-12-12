"""Quality findings and a 0-100 score."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from core.outlier_engine import detect_iqr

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
