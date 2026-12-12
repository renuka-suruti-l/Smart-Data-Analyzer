"""CSV / Excel / JSON / SQLite / MongoDB import with background loading."""

from __future__ import annotations

from io import StringIO
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from app.widgets import DataTable
from core.data_loader import list_sqlite_tables, load_file, read_mongo
from modules.base import ModulePage
from utils.validators import DataImportError, validate_frame

if TYPE_CHECKING:
    from app.main_window import MainWindow

DATABASE_SUFFIXES = (".sqlite", ".sqlite3", ".db")
FILE_FILTER = (
    "Data files (*.csv *.xlsx *.xls *.json *.jsonl *.ndjson *.sqlite *.sqlite3 *.db *.bson);;"
    "Tabular (*.csv *.xlsx *.xls);;Documents (*.json *.jsonl *.ndjson);;"
    "Databases (*.sqlite *.sqlite3 *.db *.bson)"
)


class _MongoDialog(QDialog):
    """Small form that collects a MongoDB connection."""

    def __init__(self, parent) -> None:
        super().__init__(parent)
        self.setWindowTitle("Connect to MongoDB")
        self.resize(420, 0)
        form = QFormLayout(self)
        self._uri = QLineEdit("mongodb://localhost:27017")
        self._db = QLineEdit("test")
        self._col = QLineEdit()
        form.addRow("Connection URI", self._uri)
        form.addRow("Database", self._db)
        form.addRow("Collection", self._col)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def connection(self) -> tuple[str, str, str]:
        return self._uri.text().strip(), self._db.text().strip(), self._col.text().strip()


class ImportPage(ModulePage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(
            window,
            "Import Data",
            "Open a file or a MongoDB collection. The original data is never overwritten; analysis uses a working copy.",
        )
        card = self.add_card()
        layout = QVBoxLayout(card)
        hint = QLabel(
            "Supported: .csv, .xlsx, .xls, .json, .jsonl, .ndjson, .sqlite, .sqlite3, .db, .bson, "
            "or a live MongoDB collection. Large sources load in the background so the window stays responsive."
        )
        hint.setObjectName("PageSubtitle")
        hint.setWordWrap(True)
        row = QHBoxLayout()
        pick = QPushButton("Choose a file…")
        pick.clicked.connect(self._pick)
        mongo = QPushButton("Connect to MongoDB…")
        mongo.setObjectName("Secondary")
        mongo.clicked.connect(self._mongo)
        row.addWidget(pick)
        row.addWidget(mongo)
        row.addStretch(1)
        layout.addWidget(hint)
        layout.addLayout(row)

        paste_label = QLabel("Or paste a table (first line = column names, values separated by commas):")
        paste_label.setObjectName("PageSubtitle")
        self._text = QPlainTextEdit()
        self._text.setPlaceholderText("name,age,city\nAda,36,London\nLin,29,Oslo")
        self._text.setFixedHeight(160)
        paste_btn = QPushButton("Use pasted table")
        paste_btn.setObjectName("Secondary")
        paste_btn.clicked.connect(self._paste)
        layout.addWidget(paste_label)
        layout.addWidget(self._text)
        layout.addWidget(paste_btn)
        self.body.addWidget(card)

        if window.session is not None:
            preview = self.add_card()
            pl = QVBoxLayout(preview)
            caption = QLabel(
                f"Loaded: {window.session.name}  ·  {len(window.session.original):,} original rows  ·  "
                f"{len(window.session.working):,} working rows"
            )
            caption.setWordWrap(True)
            table = DataTable()
            table.show_frame(window.session.working)
            pl.addWidget(caption)
            pl.addWidget(table)
            self.body.addWidget(preview, 1)
        else:
            self.body.addStretch(1)

    def _pick(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import dataset", "", FILE_FILTER)
        if not path:
            return
        table = self._choose_table(path)
        self.window_ref.notify("Loading file…")
        self.window_ref.run_job(
            lambda: load_file(path, table),
            lambda frame: self.window_ref.set_dataset(frame, Path(path).stem, path),
        )

    def _choose_table(self, path: str) -> str | None:
        """Ask which table to use when a SQLite database holds more than one."""
        if Path(path).suffix.lower() not in DATABASE_SUFFIXES:
            return None
        try:
            tables = list_sqlite_tables(path)
        except Exception:
            return None  # not a real database; let the loader report it
        if len(tables) <= 1:
            return tables[0] if tables else None
        table, ok = QInputDialog.getItem(self, "Choose a table", "This database has several tables:", tables, 0, False)
        return table if ok else None

    def _mongo(self) -> None:
        dialog = _MongoDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        uri, database, collection = dialog.connection()
        if not (uri and database and collection):
            self.window_ref.notify("URI, database and collection are all required.", error=True)
            return
        self.window_ref.notify("Reading MongoDB collection…")
        self.window_ref.run_job(
            lambda: read_mongo(uri, database, collection),
            lambda frame: self.window_ref.set_dataset(frame, f"{database}.{collection}", uri),
        )

    def _paste(self) -> None:
        text = self._text.toPlainText().strip()
        if not text:
            self.window_ref.notify("Paste a table first.", error=True)
            return
        try:
            frame = validate_frame(pd.read_csv(StringIO(text)))
        except (DataImportError, Exception) as exc:
            self.window_ref.notify(f"Could not read the pasted table: {exc}", error=True)
            return
        self.window_ref.set_dataset(frame, "Pasted table", "manual entry")
