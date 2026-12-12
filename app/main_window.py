"""Main window: sidebar, stacked modules, shared session and background jobs."""

from __future__ import annotations

import pandas as pd
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import (
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.navigation import Sidebar
from app.theme import build_stylesheet
from config import APP_NAME, APP_VERSION, DEFAULT_WINDOW_SIZE, MIN_WINDOW_HEIGHT, MIN_WINDOW_WIDTH, asset_path
from core.data_loader import DatasetSession
from core.insight_engine import generate_insights
from core.quality_engine import quality_report
from database.database import HistoryStore
from modules.analytics import AnalyticsPage
from modules.cleaning_studio import CleaningPage
from modules.dashboard import DashboardPage
from modules.data_explorer import ExplorerPage
from modules.data_quality import QualityPage
from modules.history import HistoryPage
from modules.import_data import ImportPage
from modules.pattern_detection import PatternPage
from modules.reports import ReportsPage
from utils.workers import JobRunner

PAGES = {
    "dashboard": DashboardPage,
    "import": ImportPage,
    "explorer": ExplorerPage,
    "quality": QualityPage,
    "analytics": AnalyticsPage,
    "patterns": PatternPage,
    "cleaning": CleaningPage,
    "reports": ReportsPage,
    "history": HistoryPage,
}


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        self.setMinimumSize(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT)
        self.resize(*DEFAULT_WINDOW_SIZE)
        icon = asset_path("icons", "app.ico")
        if icon.exists():
            self.setWindowIcon(QIcon(str(icon)))

        self.store = HistoryStore()
        self.session: DatasetSession | None = None
        self.dark = False
        self._page_key = "dashboard"
        self._runner = JobRunner(self)

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.sidebar = Sidebar(self.show_page, self.toggle_theme)
        layout.addWidget(self.sidebar)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(24, 20, 24, 12)
        self.stack = QStackedWidget()
        right_layout.addWidget(self.stack, 1)
        layout.addWidget(right, 1)

        self._progress = QProgressBar()
        self._progress.setRange(0, 0)
        self._progress.setVisible(False)
        self._progress.setFixedWidth(180)
        self.statusBar().addPermanentWidget(self._progress)
        self.apply_theme()
        self.show_page("dashboard")
        self._placed = False

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._placed:
            self._placed = True
            self._fit_on_screen()

    def _fit_on_screen(self) -> None:
        """Clamp to the desktop and centre so the native title bar stays visible."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        width = min(DEFAULT_WINDOW_SIZE[0], area.width() - 40)
        height = min(DEFAULT_WINDOW_SIZE[1], area.height() - 40)
        self.resize(max(width, MIN_WINDOW_WIDTH), max(height, MIN_WINDOW_HEIGHT))
        frame = self.frameGeometry()
        frame.moveCenter(area.center())
        frame.moveTop(max(frame.top(), area.top()))
        frame.moveLeft(max(frame.left(), area.left()))
        self.move(frame.topLeft())

    def apply_theme(self) -> None:
        self.setStyleSheet(build_stylesheet(self.dark))

    def toggle_theme(self) -> None:
        self.dark = not self.dark
        self.apply_theme()
        self.reload_page()

    def show_page(self, key: str) -> None:
        self._page_key = key
        page = PAGES[key](self)
        while self.stack.count():
            old = self.stack.widget(0)
            self.stack.removeWidget(old)
            old.deleteLater()
        self.stack.addWidget(page)
        self.sidebar.set_active(key)

    def reload_page(self) -> None:
        self.show_page(self._page_key)
        self._refresh_caption()

    def set_dataset(self, frame: pd.DataFrame, name: str, source: str) -> None:
        self.session = DatasetSession.from_frame(frame, name, source)
        self._refresh_caption()
        self.notify(f"Loaded {name} ({len(frame):,} rows × {frame.shape[1]} columns).")
        self.show_page("explorer")

    def _refresh_caption(self) -> None:
        if self.session is None:
            self.sidebar.set_dataset_caption("No dataset loaded")
            return
        df = self.session.working
        self.sidebar.set_dataset_caption(f"{self.session.name}\n{len(df):,} rows × {df.shape[1]} cols")

    def notify(self, message: str, error: bool = False) -> None:
        self.statusBar().showMessage(message, 8000)
        if error:
            QMessageBox.warning(self, APP_NAME, message)

    def save_current_analysis(self, notes: str = "") -> None:
        if self.session is None:
            self.notify("Import a dataset first.", error=True)
            return
        df = self.session.working
        report = quality_report(df)
        insights = [f"{i.title}: {i.detail}" for i in generate_insights(df)]
        self.store.save_analysis(
            self.session.name,
            self.session.source_path,
            len(df),
            df.shape[1],
            report.score,
            notes,
            insights,
        )
        self.notify("Saved to analysis history.")

    def run_job(self, fn, on_done) -> None:
        if self._runner.busy:
            self.notify("Please wait for the current task to finish.", error=True)
            return
        self._progress.setVisible(True)

        def done(result) -> None:
            self._progress.setVisible(False)
            on_done(result)

        def fail(message: str) -> None:
            self._progress.setVisible(False)
            self.notify(message, error=True)

        self._runner.start(fn, done, fail)
