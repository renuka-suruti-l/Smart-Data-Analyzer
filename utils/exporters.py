"""CSV, Excel and PDF exporters."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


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
