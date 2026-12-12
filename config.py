"""Application constants and writable user-data paths."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "Smart Data Analyzer"
APP_VERSION = "1.0.0"
ORG_NAME = "SmartDataAnalyzer"
APP_ID = "SmartDataAnalyzer"

MIN_WINDOW_WIDTH = 1100
MIN_WINDOW_HEIGHT = 700
DEFAULT_WINDOW_SIZE = (1280, 820)

PREVIEW_ROWS = 400
CHART_SAMPLE_ROWS = 5000
MAX_CORR_COLUMNS = 24

SUPPORTED_IMPORT_SUFFIXES = (
    ".csv", ".xlsx", ".xls",
    ".json", ".jsonl", ".ndjson",
    ".sqlite", ".sqlite3", ".db", ".bson",
)


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_base_dir() -> Path:
    """Directory that contains bundled assets (PyInstaller _MEIPASS or project root)."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def install_dir() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def user_data_dir() -> Path:
    """Writable user data folder in AppData, never the install directory."""
    root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    path = root / APP_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    return user_data_dir() / "history.db"


def asset_path(*parts: str) -> Path:
    return app_base_dir().joinpath("assets", *parts)
