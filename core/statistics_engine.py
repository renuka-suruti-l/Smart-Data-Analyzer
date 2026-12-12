"""Descriptive statistics, distributions and correlations."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.stats import pearsonr, skew, kurtosis

from config import MAX_CORR_COLUMNS
from utils.validators import numeric_columns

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
