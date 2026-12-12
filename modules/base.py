"""Shared page helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget

from app.widgets import EmptyState, PageHeader

if TYPE_CHECKING:
    from app.main_window import MainWindow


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
