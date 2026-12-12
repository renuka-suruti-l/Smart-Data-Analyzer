"""Unit tests for engines, import, cleaning, quality and history (no GUI)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from core.cleaning_engine import apply_steps, fill_missing, preview_changes, suggest_safe_cleaning
from core.data_loader import DatasetSession, load_file
from core.insight_engine import generate_insights
from core.outlier_engine import detect_iqr, detect_zscore
from core.profiler import profile_dataset
from core.quality_engine import quality_report
from core.statistics_engine import group_summary, strong_correlations
from database.database import HistoryStore
from utils.exporters import export_csv, export_excel, export_pdf_report
from utils.validators import DataImportError


def sample() -> pd.DataFrame:
    return pd.DataFrame({"name": [" a ", "b", " a "], "n": ["1", "2", "3"]})


def test_load_csv_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "data.csv"
    path.write_text("x,y\n1,2\n3,4\n", encoding="utf-8")
    assert list(load_file(path).columns) == ["x", "y"]


def test_empty_file_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "empty.csv"
    path.write_text("", encoding="utf-8")
    with pytest.raises(DataImportError):
        load_file(path)


def test_duplicate_headers_are_rejected(tmp_path: Path) -> None:
    path = tmp_path / "dupes.csv"
    path.write_text("a,a\n1,2\n", encoding="utf-8")
    with pytest.raises(DataImportError, match="Duplicate column"):
        load_file(path)


def test_unsupported_suffix_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("hi", encoding="utf-8")
    with pytest.raises(DataImportError, match="Unsupported"):
        load_file(path)


def test_excel_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "book.xlsx"
    pd.DataFrame({"a": [1, 2], "b": ["x", "y"]}).to_excel(path, index=False)
    loaded = load_file(path)
    assert list(loaded.columns) == ["a", "b"]
    assert len(loaded) == 2


def test_quality_score_bounds() -> None:
    clean = pd.DataFrame({"a": [1, 2, 3, 4], "b": [4, 5, 6, 7]})
    dirty = pd.DataFrame({"n": ["1", "2", None, "1"], "v": [1.0, 2.0, 2.0, 1000.0]})
    clean_score = quality_report(clean).score
    dirty_score = quality_report(dirty).score
    assert clean_score >= dirty_score
    assert 0 <= dirty_score <= 100


def test_quality_finds_missing_and_text_numbers() -> None:
    df = pd.DataFrame({"n": ["1", "2", None], "v": [1.0, 2.0, 2.0]})
    kinds = {f.kind for f in quality_report(df).findings}
    assert "missing" in kinds
    assert "type" in kinds


def test_iqr_and_zscore_flag_outlier() -> None:
    # 20 clustered points plus one extreme value: |z| ~ sqrt(20) > 3 for the outlier.
    values = [100 + (i % 3) for i in range(20)] + [100000]
    df = pd.DataFrame({"v": values})
    assert detect_iqr(df)
    assert detect_zscore(df)


def test_safe_cleaning_suggestions_and_apply() -> None:
    df = sample()
    steps = suggest_safe_cleaning(df)
    assert {s.step_id for s in steps} >= {"trim_text", "text_to_number"}
    out = apply_steps(df, steps)
    assert out["name"].tolist() == ["a", "b", "a"]
    assert out["n"].dtype.kind in "if"


def test_apply_does_not_modify_input() -> None:
    df = sample()
    apply_steps(df, suggest_safe_cleaning(df))
    assert df["name"].tolist() == [" a ", "b", " a "]


def test_zero_padded_codes_stay_text() -> None:
    df = pd.DataFrame({"code": ["007", "012"]})
    assert suggest_safe_cleaning(df) == []


def test_preview_reports_cell_changes() -> None:
    before = pd.DataFrame({"a": [1, None, 3]})
    after, filled = fill_missing(before, "a", "mean")
    preview = preview_changes(before, after)
    assert filled == 1
    assert preview.cells_changed == 1
    assert preview.missing_after == 0


def test_session_keeps_original_and_supports_undo() -> None:
    raw = sample()
    session = DatasetSession.from_frame(raw, "sample", "memory")
    session.apply("trim", apply_steps(session.working, suggest_safe_cleaning(session.working)))
    assert session.original["name"].tolist() == [" a ", "b", " a "]
    assert session.undo() == "trim"
    assert session.working["name"].tolist() == [" a ", "b", " a "]
    assert session.redo() == "trim"


def test_strong_correlation_detected() -> None:
    df = pd.DataFrame({"a": range(20), "b": [i * 2 + 1 for i in range(20)]})
    found = strong_correlations(df)
    assert found and found[0].r > 0.99


def test_group_summary_requires_numeric_value() -> None:
    df = pd.DataFrame({"g": ["a", "b"], "t": ["x", "y"]})
    with pytest.raises(ValueError, match="numeric"):
        group_summary(df, "g", "t")


def test_insights_are_generated() -> None:
    df = pd.DataFrame({"a": range(12), "b": [i * 2 for i in range(12)], "c": [None] * 12})
    items = generate_insights(df)
    assert items
    assert any("Quality score" in i.title for i in items)


def test_profiler_counts() -> None:
    df = pd.DataFrame({"a": [1, 2, None], "b": ["x", "x", "y"]})
    profile = profile_dataset(df)
    assert profile.rows == 3
    assert profile.missing_cells == 1


def test_history_store(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path / "history.db")
    store.save_analysis("demo", "file.csv", 10, 3, 88.5, "note", ["insight"])
    rows = store.list_analyses()
    assert rows[0]["name"] == "demo"
    assert rows[0]["insights"] == ["insight"]
    store.delete_analysis(int(rows[0]["id"]))
    assert store.list_analyses() == []


def test_exporters(tmp_path: Path) -> None:
    df = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
    csv_path = tmp_path / "out.csv"
    xlsx_path = tmp_path / "out.xlsx"
    pdf_path = tmp_path / "out.pdf"
    export_csv(df, csv_path)
    export_excel(df, xlsx_path)
    export_pdf_report(pdf_path, "Report", ["Rows: 2"], df)
    assert csv_path.stat().st_size > 0
    assert xlsx_path.stat().st_size > 0
    assert pdf_path.stat().st_size > 0
