"""Load CSV, Excel, JSON, SQLite and BSON files into a validated DataFrame."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path

import pandas as pd

from config import SUPPORTED_IMPORT_SUFFIXES
from utils.validators import DataImportError, validate_frame

TABULAR = (".csv", ".xlsx", ".xls")
DOCUMENTS = (".json", ".jsonl", ".ndjson")
DATABASES = (".sqlite", ".sqlite3", ".db")


@dataclass
class DatasetSession:
    """Holds the original import and a separate working copy."""

    name: str
    source_path: str
    original: pd.DataFrame
    working: pd.DataFrame
    undo_stack: list[tuple[str, pd.DataFrame]] = field(default_factory=list)
    redo_stack: list[tuple[str, pd.DataFrame]] = field(default_factory=list)
    log: list[str] = field(default_factory=list)

    @classmethod
    def from_frame(cls, frame: pd.DataFrame, name: str, source_path: str) -> DatasetSession:
        copy = frame.copy()
        return cls(name=name, source_path=source_path, original=copy, working=copy.copy())

    def apply(self, label: str, new_frame: pd.DataFrame) -> None:
        self.undo_stack.append((label, self.working))
        self.working = new_frame.copy()
        self.redo_stack.clear()
        self.log.append(label)

    def undo(self) -> str | None:
        if not self.undo_stack:
            return None
        label, previous = self.undo_stack.pop()
        self.redo_stack.append((label, self.working))
        self.working = previous
        if self.log:
            self.log.pop()
        return label

    def redo(self) -> str | None:
        if not self.redo_stack:
            return None
        label, following = self.redo_stack.pop()
        self.undo_stack.append((label, self.working))
        self.working = following
        self.log.append(label)
        return label

    def reset_working(self) -> None:
        self.apply("Reset to original dataset", self.original.copy())


def load_file(path: str | Path, table: str | None = None) -> pd.DataFrame:
    file = Path(path)
    suffix = file.suffix.lower()
    if suffix not in SUPPORTED_IMPORT_SUFFIXES:
        raise DataImportError(f"Unsupported file type '{suffix or 'none'}'. Use CSV, Excel, JSON, SQLite or BSON.")
    if not file.is_file():
        raise DataImportError(f"File not found: {file.name}")
    if file.stat().st_size == 0:
        raise DataImportError(f"{file.name} is empty.")
    try:
        if suffix in TABULAR:
            _check_duplicate_headers(_read_header(file))
            frame = _read_csv(file) if suffix == ".csv" else _read_excel(file)
        elif suffix in DOCUMENTS:
            frame = _read_json(file)
        elif suffix in DATABASES:
            frame = _read_sqlite(file, table)
        else:
            frame = _read_bson(file)
    except DataImportError:
        raise
    except Exception as exc:
        raise DataImportError(f"Could not read {file.name}: {exc}") from exc
    return validate_frame(frame)


def list_sqlite_tables(path: str | Path) -> list[str]:
    conn = sqlite3.connect(str(path))
    try:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
    finally:
        conn.close()
    return [str(row[0]) for row in rows]


def read_mongo(uri: str, database: str, collection: str, limit: int = 0) -> pd.DataFrame:
    """Pull a MongoDB collection into a DataFrame. Needs pymongo installed."""
    try:
        from pymongo import MongoClient
    except ImportError as exc:
        raise DataImportError("MongoDB import needs pymongo. Install it with: pip install pymongo") from exc
    with MongoClient(uri, serverSelectionTimeoutMS=8000) as client:
        cursor = client[database][collection].find()
        if limit:
            cursor = cursor.limit(limit)
        docs = list(cursor)
    if not docs:
        raise DataImportError(f"{database}.{collection} has no documents.")
    return validate_frame(pd.json_normalize(docs))


def _read_csv(file: Path) -> pd.DataFrame:
    encodings = ("utf-8-sig", "utf-8", "cp1252", "latin-1")
    last_error: Exception | None = None
    for encoding in encodings:
        try:
            return pd.read_csv(file, encoding=encoding)
        except UnicodeDecodeError as exc:
            last_error = exc
    raise DataImportError(f"Could not decode {file.name}. Tried UTF-8 and Windows encodings.") from last_error


def _read_excel(file: Path) -> pd.DataFrame:
    engine = "xlrd" if file.suffix.lower() == ".xls" else "openpyxl"
    return pd.read_excel(file, engine=engine)


def _read_json(file: Path) -> pd.DataFrame:
    text = file.read_text(encoding="utf-8-sig").strip()
    lines = file.suffix.lower() in (".jsonl", ".ndjson")
    try:
        return pd.read_json(StringIO(text), lines=lines)
    except ValueError:
        # A single document, or a mixed array pandas could not infer.
        data = json.loads(text)
        return pd.json_normalize(data if isinstance(data, list) else [data])


def _read_bson(file: Path) -> pd.DataFrame:
    try:
        from bson import decode_all
    except ImportError as exc:
        raise DataImportError("BSON import needs pymongo. Install it with: pip install pymongo") from exc
    docs = decode_all(file.read_bytes())
    if not docs:
        raise DataImportError(f"{file.name} has no documents.")
    return pd.json_normalize(docs)


def _read_sqlite(file: Path, table: str | None = None) -> pd.DataFrame:
    tables = list_sqlite_tables(file)
    if not tables:
        raise DataImportError(f"{file.name} has no tables.")
    name = table if table in tables else tables[0]
    conn = sqlite3.connect(str(file))
    try:
        return pd.read_sql_query(f'SELECT * FROM "{name}"', conn)
    finally:
        conn.close()


def _read_header(file: Path) -> list[str]:
    if file.suffix.lower() == ".csv":
        row = pd.read_csv(file, header=None, nrows=1, dtype=str, encoding="utf-8", encoding_errors="replace").iloc[0]
    else:
        engine = "xlrd" if file.suffix.lower() == ".xls" else "openpyxl"
        row = pd.read_excel(file, header=None, nrows=1, dtype=str, engine=engine).iloc[0]
    return [str(name).strip() for name in row.dropna()]


def _check_duplicate_headers(header: list[str]) -> None:
    duplicates = sorted({name for name in header if header.count(name) > 1})
    if duplicates:
        names = ", ".join(duplicates)
        raise DataImportError(
            f"Duplicate column names: {names}. Rename them in the file and import again."
        )
