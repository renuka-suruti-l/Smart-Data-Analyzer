"""Smoke test: open the main window and render every page headlessly.

Uses the Qt 'offscreen' platform so it needs no display.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pandas as pd
import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.main_window import PAGES, MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def app() -> QApplication:
    instance = QApplication.instance() or QApplication([])
    return instance


def _sample() -> pd.DataFrame:
    rows = 60
    return pd.DataFrame(
        {
            "id": list(range(rows)),
            "name": [" a ", "b", "c"] * (rows // 3),
            "score": [100 + (i % 5) for i in range(rows)],
            "value": ["1", "2", "3"] * (rows // 3),
            "when": pd.date_range("2024-01-01", periods=rows, freq="D"),
            "flag": [True, False] * (rows // 2),
        }
    )


def test_every_page_renders(app: QApplication) -> None:
    window = MainWindow()
    window.set_dataset(_sample(), "sample.csv", "memory")
    assert window.session is not None
    for key in PAGES:
        window.show_page(key)
        assert window.stack.count() == 1
    window.close()


def test_theme_toggle(app: QApplication) -> None:
    window = MainWindow()
    window.set_dataset(_sample(), "sample.csv", "memory")
    before = window.dark
    window.toggle_theme()
    assert window.dark is not before
    window.close()


def test_save_analysis_writes_history(app: QApplication, tmp_path, monkeypatch) -> None:
    from database.database import HistoryStore

    store = HistoryStore(tmp_path / "gui_history.db")
    window = MainWindow()
    monkeypatch.setattr(window, "store", store)
    window.set_dataset(_sample(), "sample.csv", "memory")
    window.save_current_analysis("gui note")
    rows = store.list_analyses()
    assert rows and rows[0]["name"] == "sample.csv"
    window.close()
