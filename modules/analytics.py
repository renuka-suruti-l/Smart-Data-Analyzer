"""Statistics, distributions and correlations with charts."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from app.widgets import ChartCanvas, DataTable, StatCard, card_row
from config import CHART_SAMPLE_ROWS
from core.statistics_engine import correlation_matrix, numeric_summary, strong_correlations, top_numeric_columns
from modules.base import ModulePage

if TYPE_CHECKING:
    from app.main_window import MainWindow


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


