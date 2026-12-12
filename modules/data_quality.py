"""Missing values, duplicates, invalid values and quality score."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout

from app.widgets import DataTable, StatCard, card_row
from core.quality_engine import quality_report
from modules.base import ModulePage

if TYPE_CHECKING:
    from app.main_window import MainWindow


class QualityPage(ModulePage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(
            window,
            "Data Quality",
            "Read-only checks on the working copy. Score starts at 100 and subtracts documented penalties.",
        )
        if not self.need_data():
            return
        df = window.session.working
        report = quality_report(df)
        cards = card_row(
            StatCard("Score", f"{report.score:.0f}/100", report.grade),
            StatCard("Missing cells", f"{report.missing_cells:,}", f"{report.missing_pct:.1f}%"),
            StatCard("Duplicate rows", f"{report.duplicate_rows:,}", f"{report.duplicate_pct:.1f}%"),
            StatCard("Outliers (IQR)", f"{report.outlier_values:,}"),
        )
        self.body.addWidget(cards)

        formula = self.add_card()
        fl = QVBoxLayout(formula)
        title = QLabel("How the score is calculated")
        title.setObjectName("CardValue")
        detail = QLabel(
            "Start at 100. Subtract: missing cells (up to 30), duplicate rows (up to 20), "
            "type issues (up to 15), IQR outliers (up to 15), inconsistent text (up to 10), "
            "invalid/infinite numbers (up to 10). Current penalties: "
            + ", ".join(f"{k} -{v}" for k, v in report.penalties.items() if v)
            + (" none" if not any(report.penalties.values()) else "")
            + "."
        )
        detail.setWordWrap(True)
        detail.setObjectName("PageSubtitle")
        fl.addWidget(title)
        fl.addWidget(detail)
        self.body.addWidget(formula)

        findings = pd.DataFrame(
            [{"kind": f.kind, "column": f.column or "-", "count": f.count, "message": f.message} for f in report.findings]
        )
        table_card = self.add_card()
        tl = QVBoxLayout(table_card)
        heading = QLabel("Findings")
        heading.setObjectName("CardValue")
        tl.addWidget(heading)
        if findings.empty:
            ok = QLabel("No problems found on the working copy.")
            ok.setObjectName("PageSubtitle")
            tl.addWidget(ok)
        else:
            table = DataTable()
            table.show_frame(findings, max_rows=500)
            tl.addWidget(table)
        self.body.addWidget(table_card, 1)

        save = QPushButton("Save this analysis to history")
        save.clicked.connect(lambda: window.save_current_analysis(f"Quality {report.score:.0f}/100"))
        self.body.addWidget(save)
