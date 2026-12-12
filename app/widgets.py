"""Reusable UI pieces used by every module."""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableView,
    QVBoxLayout,
    QWidget,
)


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
