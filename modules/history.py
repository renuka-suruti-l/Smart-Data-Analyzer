"""SQLite analysis history."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

from app.widgets import DataTable
from modules.base import ModulePage

if TYPE_CHECKING:
    from app.main_window import MainWindow


class HistoryPage(ModulePage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(
            window,
            "Analysis History",
            "Previous analyses stored in a local SQLite database under your AppData folder.",
        )
        records = window.store.list_analyses(100)
        card = self.add_card()
        layout = QVBoxLayout(card)
        path_label = QLabel(f"Database: {window.store._path}")
        path_label.setObjectName("PageSubtitle")
        path_label.setWordWrap(True)
        layout.addWidget(path_label)
        if not records:
            empty = QLabel("No history yet. Save an analysis from Data Quality or Reports.")
            empty.setObjectName("PageSubtitle")
            layout.addWidget(empty)
        else:
            table = DataTable()
            frame = pd.DataFrame(
                [
                    {
                        "id": r["id"],
                        "name": r["name"],
                        "rows": r["rows"],
                        "columns": r["columns"],
                        "quality": r["quality_score"],
                        "created": r["created_at"],
                        "source": r["source_path"],
                        "notes": r["notes"],
                    }
                    for r in records
                ]
            )
            table.show_frame(frame, 200)
            layout.addWidget(table)
            latest = records[0]
            insights = latest.get("insights") or []
            detail = QLabel("Latest insights:\n" + "\n".join(f"• {line}" for line in insights[:8]))
            detail.setWordWrap(True)
            layout.addWidget(detail)

        buttons = QHBoxLayout()
        save = QPushButton("Save current dataset snapshot")
        save.clicked.connect(lambda: window.save_current_analysis("Manual snapshot"))
        clear = QPushButton("Clear history")
        clear.setObjectName("Danger")
        clear.clicked.connect(self._clear)
        buttons.addWidget(save)
        buttons.addWidget(clear)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self.body.addWidget(card, 1)

    def _clear(self) -> None:
        if QMessageBox.question(self, "Clear history", "Delete all saved analyses from this computer?") != QMessageBox.StandardButton.Yes:
            return
        self.window_ref.store.clear()
        self.window_ref.notify("History cleared.")
        self.window_ref.reload_page()
