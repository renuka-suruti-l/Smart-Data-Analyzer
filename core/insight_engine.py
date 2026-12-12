"""Rule-based insights from quality, stats and outliers."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from core.profiler import profile_dataset
from core.quality_engine import quality_report
from core.statistics_engine import numeric_summary, strong_correlations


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
