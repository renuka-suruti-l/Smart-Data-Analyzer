"""Cleaning studio: preview working-copy changes before applying."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from app.widgets import DataTable, StatCard, card_row
from core.cleaning_engine import (
    FILL_STRATEGIES,
    apply_steps,
    convert_dtype,
    drop_missing_rows,
    fill_missing,
    preview_changes,
    remove_duplicates,
    suggest_safe_cleaning,
)
from modules.base import ModulePage

if TYPE_CHECKING:
    from app.main_window import MainWindow


class CleaningPage(ModulePage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(
            window,
            "Data Cleaning Studio",
            "Edits apply only to the working copy. Preview first. Undo restores the previous working version.",
        )
        if not self.need_data():
            return
        session = window.session
        df = session.working
        self._steps = suggest_safe_cleaning(df)
        self._checks: list[QCheckBox] = []

        cards = card_row(
            StatCard("Original rows", f"{len(session.original):,}", "Never modified"),
            StatCard("Working rows", f"{len(df):,}"),
            StatCard("Undo steps", str(len(session.undo_stack))),
        )
        self.body.addWidget(cards)

        suggest = self.add_card()
        sl = QVBoxLayout(suggest)
        sl.addWidget(QLabel("Safe automatic suggestions"))
        if not self._steps:
            ok = QLabel("Nothing to fix automatically.")
            ok.setObjectName("PageSubtitle")
            sl.addWidget(ok)
        else:
            for step in self._steps:
                box = QCheckBox(f"{step.title}: {step.detail}" + (f" ({step.column})" if step.column else ""))
                box.setChecked(True)
                sl.addWidget(box)
                self._checks.append(box)
            preview_btn = QPushButton("Preview selected")
            apply_btn = QPushButton("Apply selected")
            preview_btn.setObjectName("Secondary")
            preview_btn.clicked.connect(self._preview_selected)
            apply_btn.clicked.connect(self._apply_selected)
            row = QHBoxLayout()
            row.addWidget(preview_btn)
            row.addWidget(apply_btn)
            row.addStretch(1)
            sl.addLayout(row)
        self.body.addWidget(suggest)

        manual = self.add_card()
        ml = QVBoxLayout(manual)
        ml.addWidget(QLabel("Manual tools"))
        cols = [str(c) for c in df.columns]
        self._column = QComboBox()
        self._column.addItems(cols)
        self._strategy = QComboBox()
        self._strategy.addItems(list(FILL_STRATEGIES))
        self._constant = QLineEdit()
        self._constant.setPlaceholderText("Constant fill value")
        self._dtype = QComboBox()
        self._dtype.addItems(["numeric", "datetime", "text", "category"])
        tools = QHBoxLayout()
        fill = QPushButton("Fill missing")
        fill.clicked.connect(self._fill)
        drop = QPushButton("Drop missing rows")
        drop.setObjectName("Secondary")
        drop.clicked.connect(self._drop_missing)
        dupes = QPushButton("Remove duplicates")
        dupes.setObjectName("Secondary")
        dupes.clicked.connect(self._dupes)
        types = QPushButton("Convert type")
        types.setObjectName("Secondary")
        types.clicked.connect(self._types)
        tools.addWidget(self._column)
        tools.addWidget(self._strategy)
        tools.addWidget(self._constant)
        tools.addWidget(fill)
        tools.addWidget(drop)
        tools.addWidget(dupes)
        tools.addWidget(self._dtype)
        tools.addWidget(types)
        ml.addLayout(tools)
        self.body.addWidget(manual)

        history = QHBoxLayout()
        undo = QPushButton("Undo")
        redo = QPushButton("Redo")
        reset = QPushButton("Reset working copy to original")
        undo.setObjectName("Secondary")
        redo.setObjectName("Secondary")
        reset.setObjectName("Danger")
        undo.clicked.connect(self._undo)
        redo.clicked.connect(self._redo)
        reset.clicked.connect(self._reset)
        history.addWidget(undo)
        history.addWidget(redo)
        history.addWidget(reset)
        history.addStretch(1)
        self.body.addLayout(history)

        self._preview_label = QLabel("Working copy preview")
        self._preview_label.setObjectName("PageSubtitle")
        self.body.addWidget(self._preview_label)
        self._table = DataTable()
        self._table.show_frame(df)
        self.body.addWidget(self._table, 1)

    def _chosen(self):
        return [step for step, box in zip(self._steps, self._checks) if box.isChecked()]

    def _preview_selected(self) -> None:
        chosen = self._chosen()
        if not chosen:
            self.window_ref.notify("Tick at least one suggestion first.", error=True)
            return
        before = self.window_ref.session.working
        try:
            after = apply_steps(before, chosen)
        except Exception as exc:
            self.window_ref.notify(str(exc), error=True)
            return
        preview = preview_changes(before, after)
        self._preview_label.setText(
            f"Preview (not applied): rows {preview.rows_before}→{preview.rows_after}, "
            f"cells changed {preview.cells_changed}, missing {preview.missing_before}→{preview.missing_after}, "
            f"duplicates {preview.duplicates_before}→{preview.duplicates_after}."
        )
        self._table.show_frame(after)

    def _apply_selected(self) -> None:
        chosen = self._chosen()
        if not chosen:
            self.window_ref.notify("Tick at least one suggestion first.", error=True)
            return
        before = self.window_ref.session.working
        try:
            after = apply_steps(before, chosen)
        except Exception as exc:
            self.window_ref.notify(str(exc), error=True)
            return
        preview = preview_changes(before, after)
        text = (
            f"Rows: {preview.rows_before} → {preview.rows_after}\n"
            f"Cells changed: {preview.cells_changed}\n"
            f"Missing cells: {preview.missing_before} → {preview.missing_after}\n\nApply to the working copy?"
        )
        if QMessageBox.question(self, "Confirm cleaning", text) != QMessageBox.StandardButton.Yes:
            return
        self.window_ref.session.apply(" + ".join(s.title for s in chosen), after)
        self.window_ref.notify(f"Applied {len(chosen)} change(s) to the working copy.")
        self.window_ref.reload_page()

    def _fill(self) -> None:
        column = self._column.currentText()
        try:
            after, filled = fill_missing(
                self.window_ref.session.working,
                column,
                self._strategy.currentText(),
                self._constant.text(),
            )
        except ValueError as exc:
            self.window_ref.notify(str(exc), error=True)
            return
        preview = preview_changes(self.window_ref.session.working, after)
        self._preview_label.setText(f"Preview fill: {filled} cell(s) in '{column}'. Rows unchanged ({preview.rows_after}).")
        self._table.show_frame(after)
        if QMessageBox.question(self, "Apply fill", f"Fill {filled} missing value(s) in '{column}'?") != QMessageBox.StandardButton.Yes:
            return
        self.window_ref.session.apply(f"Fill missing in {column} ({self._strategy.currentText()})", after)
        self.window_ref.reload_page()

    def _drop_missing(self) -> None:
        after, removed = drop_missing_rows(self.window_ref.session.working, self._column.currentText())
        if QMessageBox.question(self, "Drop rows", f"Remove {removed} row(s) with missing '{self._column.currentText()}'?") != QMessageBox.StandardButton.Yes:
            return
        self.window_ref.session.apply(f"Drop missing rows in {self._column.currentText()}", after)
        self.window_ref.reload_page()

    def _dupes(self) -> None:
        after, removed = remove_duplicates(self.window_ref.session.working)
        if QMessageBox.question(self, "Remove duplicates", f"Remove {removed} duplicate row(s)?") != QMessageBox.StandardButton.Yes:
            return
        self.window_ref.session.apply("Remove duplicates", after)
        self.window_ref.reload_page()

    def _types(self) -> None:
        column = self._column.currentText()
        kind = self._dtype.currentText()
        after = convert_dtype(self.window_ref.session.working, column, kind)
        if QMessageBox.question(self, "Convert type", f"Convert '{column}' to {kind}? Invalid values become blank.") != QMessageBox.StandardButton.Yes:
            return
        self.window_ref.session.apply(f"Convert {column} to {kind}", after)
        self.window_ref.reload_page()

    def _undo(self) -> None:
        label = self.window_ref.session.undo()
        self.window_ref.notify(f"Undid: {label}" if label else "Nothing to undo.")
        self.window_ref.reload_page()

    def _redo(self) -> None:
        label = self.window_ref.session.redo()
        self.window_ref.notify(f"Redid: {label}" if label else "Nothing to redo.")
        self.window_ref.reload_page()

    def _reset(self) -> None:
        if QMessageBox.question(self, "Reset", "Replace the working copy with the original import?") != QMessageBox.StandardButton.Yes:
            return
        self.window_ref.session.reset_working()
        self.window_ref.reload_page()
