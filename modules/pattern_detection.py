"""IQR and Z-score outlier detection."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from app.widgets import ChartCanvas, DataTable, StatCard, card_row
from config import CHART_SAMPLE_ROWS
from core.outlier_engine import combined_outlier_rows, detect_iqr, detect_zscore
from core.statistics_engine import top_numeric_columns
from modules.base import ModulePage

if TYPE_CHECKING:
    from app.main_window import MainWindow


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
