"""Dashboard: dataset overview, insights and recent analyses."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout

from app.widgets import EmptyState, StatCard, card_row
from core.insight_engine import generate_insights
from core.profiler import profile_dataset
from core.quality_engine import quality_report
from modules.base import ModulePage

if TYPE_CHECKING:
    from app.main_window import MainWindow


class DashboardPage(ModulePage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(
            window,
            "Dashboard",
            "Overview of the current working dataset, automatic insights and recent analyses.",
        )
        actions = card_row(
            _nav_button("Import data", lambda: window.show_page("import")),
            _nav_button("Explore table", lambda: window.show_page("explorer")),
            _nav_button("Check quality", lambda: window.show_page("quality")),
            _nav_button("Clean data", lambda: window.show_page("cleaning")),
        )
        self.body.addWidget(actions)

        session = window.session
        if session is None:
            self.body.addWidget(
                EmptyState("No dataset loaded yet. Import a CSV, XLSX or XLS file to begin.", "Import Data", lambda: window.show_page("import")),
                1,
            )
        else:
            df = session.working
            profile = profile_dataset(df)
            report = quality_report(df)
            cards = card_row(
                StatCard("Rows", f"{profile.rows:,}", session.name),
                StatCard("Columns", str(profile.columns), f"{profile.numeric_count} numeric"),
                StatCard("Quality", f"{report.score:.0f}/100", report.grade),
                StatCard("Missing", f"{profile.missing_cells:,}", f"{report.missing_pct:.1f}% of cells"),
            )
            self.body.addWidget(cards)

            insight_card = self.add_card()
            il = QVBoxLayout(insight_card)
            title = QLabel("Automatic insights")
            title.setObjectName("CardValue")
            il.addWidget(title)
            for item in generate_insights(df)[:8]:
                line = QLabel(f"• {item.title}: {item.detail}")
                line.setWordWrap(True)
                line.setObjectName("PageSubtitle")
                il.addWidget(line)
            self.body.addWidget(insight_card)

        recent = self.add_card()
        rl = QVBoxLayout(recent)
        heading = QLabel("Recent analyses")
        heading.setObjectName("CardValue")
        rl.addWidget(heading)
        records = window.store.list_analyses(8)
        if not records:
            empty = QLabel("No saved analyses yet. Run a quality check or export a report, then save to history.")
            empty.setObjectName("PageSubtitle")
            empty.setWordWrap(True)
            rl.addWidget(empty)
        else:
            for rec in records:
                score = rec.get("quality_score")
                score_txt = f"{float(score):.0f}/100" if score is not None else "-"
                line = QLabel(f"{rec['name']}  ·  {rec['rows']}×{rec['columns']}  ·  {score_txt}  ·  {rec['created_at']}")
                line.setObjectName("PageSubtitle")
                rl.addWidget(line)
        self.body.addWidget(recent)
        self.body.addStretch(1)


def _nav_button(text: str, callback) -> QPushButton:
    button = QPushButton(text)
    button.clicked.connect(callback)
    return button
