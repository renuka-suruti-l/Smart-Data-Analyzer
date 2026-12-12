"""SQLite history stored in the user's AppData directory."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from config import database_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS analyses (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    source_path TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    rows INTEGER NOT NULL,
    columns INTEGER NOT NULL,
    quality_score REAL,
    notes TEXT,
    insights_json TEXT
);
"""


class HistoryStore:
    def __init__(self, db_path: Path | None = None) -> None:
        self._path = Path(db_path) if db_path else database_path()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def save_analysis(
        self,
        name: str,
        source_path: str | None,
        rows: int,
        columns: int,
        quality_score: float | None,
        notes: str = "",
        insights: list[str] | None = None,
    ) -> int:
        payload = json.dumps(insights or [], ensure_ascii=False)
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO analyses (name, source_path, rows, columns, quality_score, notes, insights_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (name, source_path, rows, columns, quality_score, notes, payload),
            )
            return int(cursor.lastrowid or 0)

    def list_analyses(self, limit: int = 50) -> list[dict[str, object]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, name, source_path, created_at, rows, columns, quality_score, notes, insights_json
                FROM analyses
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        records = []
        for row in rows:
            item = dict(row)
            try:
                item["insights"] = json.loads(item.get("insights_json") or "[]")
            except json.JSONDecodeError:
                item["insights"] = []
            records.append(item)
        return records

    def delete_analysis(self, analysis_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM analyses WHERE id = ?", (analysis_id,))

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM analyses")
