"""Table preview with search, sort and column filter."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from app.widgets import DataTable, StatCard, card_row
from config import PREVIEW_ROWS
from modules.base import ModulePage

if TYPE_CHECKING:
    from app.main_window import MainWindow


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
