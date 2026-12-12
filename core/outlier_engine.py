"""IQR and Z-score outlier detection."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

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
