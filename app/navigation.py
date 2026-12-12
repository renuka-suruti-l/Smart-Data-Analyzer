"""Sidebar navigation for the nine application modules."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QVBoxLayout, QWidget

from config import APP_NAME, APP_VERSION

NAV_ITEMS: list[tuple[str, str]] = [
    ("dashboard", "Dashboard"),
    ("import", "Import Data"),
    ("explorer", "Data Explorer"),
    ("quality", "Data Quality"),
    ("analytics", "Data Analytics"),
    ("patterns", "Pattern Detection"),
    ("cleaning", "Cleaning Studio"),
    ("reports", "Reports & Export"),
    ("history", "Analysis History"),
]


class Sidebar(QFrame):
    def __init__(self, on_navigate: Callable[[str], None], on_toggle_theme: Callable[[], None]) -> None:
        super().__init__()
        self.setObjectName("Sidebar")
        self.setFixedWidth(232)
        self._on_navigate = on_navigate
        self._buttons: dict[str, QPushButton] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 22, 16, 16)
        layout.setSpacing(6)

        brand = QLabel(APP_NAME.replace(" ", "\n"))
        brand.setObjectName("BrandTitle")
        version = QLabel(f"v{APP_VERSION}  ·  Offline")
        version.setObjectName("BrandSub")
        layout.addWidget(brand)
        layout.addWidget(version)
        layout.addSpacing(18)

        for key, label in NAV_ITEMS:
            button = QPushButton(label)
            button.setObjectName("NavButton")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setProperty("active", False)
            button.clicked.connect(lambda _=False, k=key: self._on_navigate(k))
            layout.addWidget(button)
            self._buttons[key] = button

        layout.addStretch(1)
        self._dataset = QLabel("No dataset loaded")
        self._dataset.setObjectName("BrandSub")
        self._dataset.setWordWrap(True)
        layout.addWidget(self._dataset)

        theme = QPushButton("Toggle light / dark")
        theme.setObjectName("Ghost")
        theme.clicked.connect(on_toggle_theme)
        layout.addWidget(theme)

    def set_active(self, key: str) -> None:
        for name, button in self._buttons.items():
            button.setProperty("active", name == key)
            button.style().unpolish(button)
            button.style().polish(button)

    def set_dataset_caption(self, text: str) -> None:
        self._dataset.setText(text)
