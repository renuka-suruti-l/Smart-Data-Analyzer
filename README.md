# Smart Data Analyzer

Windows desktop application for importing, profiling, cleaning and reporting on tabular data. Work stays on this computer. There are no cloud APIs.

## What it does

1. **Dashboard**: dataset overview, quality score, insights and recent analyses.
2. **Import Data**: CSV, XLSX and XLS (background load).
3. **Data Explorer**: preview, search, sort and filter.
4. **Data Quality**: missing values, duplicates, invalid values and a documented quality score.
5. **Data Analytics**: statistics, distributions and Pearson correlations.
6. **Pattern Detection**: IQR and Z-score outliers.
7. **Cleaning Studio**: missing-value handling, duplicate removal, type correction, preview, undo.
8. **Reports & Export**: CSV, Excel and PDF.
9. **Analysis History**: SQLite records in `%LOCALAPPDATA%\SmartDataAnalyzer\`.

The original import is never overwritten. Cleaning runs on a working copy. Changes can be previewed before they are applied.

## Quality score

The score starts at **100** and subtracts:

| Issue | Maximum penalty |
| --- | --- |
| Missing cells | 30 |
| Duplicate rows | 20 |
| Type issues (numbers stored as text, etc.) | 15 |
| IQR outliers | 15 |
| Inconsistent text | 10 |
| Invalid / infinite numbers | 10 |

## Run from source

Python 3.11 or later.

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Tests:

```bat
python -m pytest
```

## Standalone EXE

```bat
scripts\build_exe.bat
```

Output: `dist\SmartDataAnalyzer\SmartDataAnalyzer.exe`

The EXE bundles Python and dependencies. User history is written to AppData, not the install folder.

## Project layout

```
main.py
config.py
app/          UI shell, theme, navigation
modules/      nine functional pages
core/         loaders and analysis engines
database/     SQLite history
utils/        validation, export, workers
assets/icons
tests/
scripts/
```
