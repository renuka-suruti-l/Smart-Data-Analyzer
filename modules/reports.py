"""CSV, Excel and PDF export of the working dataset and quality summary."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from app.widgets import StatCard, card_row
from core.insight_engine import generate_insights
from core.quality_engine import quality_report
from core.statistics_engine import numeric_summary
from modules.base import ModulePage
from utils.exporters import export_csv, export_excel, export_pdf_report, export_plotly_html

if TYPE_CHECKING:
    from app.main_window import MainWindow


class ReportsPage(ModulePage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(
            window,
            "Reports & Export",
            "Export the working copy. The original import is never changed by exporting.",
        )
        if not self.need_data():
            return
        session = window.session
        df = session.working
        report = quality_report(df)
        self.body.addWidget(
            card_row(
                StatCard("Working rows", f"{len(df):,}"),
                StatCard("Original rows", f"{len(session.original):,}"),
                StatCard("Quality", f"{report.score:.0f}/100"),
            )
        )
        card = self.add_card()
        layout = QVBoxLayout(card)
        layout.addWidget(QLabel("Choose a format. Files are written where you pick; nothing is uploaded."))
        row = QHBoxLayout()
        csv_btn = QPushButton("Export CSV")
        xlsx_btn = QPushButton("Export Excel")
        pdf_btn = QPushButton("Export PDF report")
        html_btn = QPushButton("Export Plotly HTML chart")
        html_btn.setObjectName("Secondary")
        csv_btn.clicked.connect(self._csv)
        xlsx_btn.clicked.connect(self._excel)
        pdf_btn.clicked.connect(self._pdf)
        html_btn.clicked.connect(self._html)
        row.addWidget(csv_btn)
        row.addWidget(xlsx_btn)
        row.addWidget(pdf_btn)
        row.addWidget(html_btn)
        row.addStretch(1)
        layout.addLayout(row)
        save = QPushButton("Also save this snapshot to Analysis History")
        save.setObjectName("Secondary")
        save.clicked.connect(lambda: window.save_current_analysis("Exported report"))
        layout.addWidget(save)
        self.body.addWidget(card)
        self.body.addStretch(1)

    def _csv(self) -> None:
        df = self.window_ref.session.working
        self._write("CSV files (*.csv)", ".csv", lambda path: export_csv(df, path) or path)

    def _excel(self) -> None:
        df = self.window_ref.session.working
        self._write("Excel files (*.xlsx)", ".xlsx", lambda path: export_excel(df, path) or path)

    def _html(self) -> None:
        df = self.window_ref.session.working
        self._write("HTML files (*.html)", ".html", lambda path: export_plotly_html(df, path) or path)

    def _pdf(self) -> None:
        session = self.window_ref.session

        def build(path: Path) -> Path:
            df = session.working
            report = quality_report(df)
            insights = generate_insights(df)
            summary = [
                f"Dataset: {session.name}",
                f"Source: {session.source_path}",
                f"Working rows: {len(df):,}  ·  Original rows: {len(session.original):,}  ·  Columns: {df.shape[1]}",
                f"Quality score: {report.score:.0f}/100 ({report.grade})",
                f"Missing cells: {report.missing_cells:,}  ·  Duplicates: {report.duplicate_rows:,}",
                "Insights:",
                *[f"• {item.title}: {item.detail}" for item in insights[:10]],
            ]
            stats = numeric_summary(df).reset_index().rename(columns={"index": "column"})
            export_pdf_report(
                path,
                f"{session.name} analysis report",
                summary,
                df,
                extra_tables=[("Numeric summary", stats)] if not stats.empty else None,
            )
            return path

        self._write("PDF files (*.pdf)", ".pdf", build)

    def _write(self, filter_name: str, extension: str, worker) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export", f"{self.window_ref.session.name}{extension}", filter_name)
        if not path:
            return
        target = Path(path)
        self.window_ref.notify("Writing file…")
        self.window_ref.run_job(
            lambda: worker(target),
            lambda done: self.window_ref.notify(f"Saved {Path(str(done)).name}"),
        )
