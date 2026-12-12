# Smart Data Analyzer

<p align="center">
  <strong>A private, local-first desktop application for profiling, cleaning, analyzing, and reporting on tabular data.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-Windows-blue" alt="Platform: Windows">
  <img src="https://img.shields.io/badge/python-3.11+-3776AB?logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/UI-PySide6-41CD52" alt="PySide6">
  <img src="https://img.shields.io/badge/database-SQLite-003B57?logo=sqlite&logoColor=white" alt="SQLite">
</p>

Smart Data Analyzer makes it easy to turn CSV and Excel files into useful insights. It includes a guided workflow for importing data, checking quality, detecting patterns, cleaning records, visualizing distributions, and exporting reports. Your data stays on your computer.

## Demo

[![Watch the Smart Data Analyzer demo](https://img.shields.io/badge/▶-Watch%20Demo-red)](https://github.com/renuka-suruti-l/Smart-Data-Analyzer/blob/main/Smart%20Data%20Analyser.mp4)

## Features

- **Dashboard** - Dataset summary, quality score, insights, and recent analyses
- **Import Data** - CSV, XLSX, and XLS files loaded in the background
- **Data Explorer** - Preview, search, sort, and filter records
- **Data Quality** - Missing values, duplicate rows, invalid values, and text consistency
- **Analytics** - Summary statistics, distributions, and Pearson correlations
- **Pattern Detection** - IQR and Z-score outlier analysis
- **Cleaning Studio** - Fill or remove missing values, remove duplicates, and correct types
- **Reports** - Export cleaned data and analysis reports to CSV, Excel, or PDF
- **Analysis History** - Local SQLite history in `%LOCALAPPDATA%\SmartDataAnalyzer\`
- **Safe Cleaning** - The original dataset is preserved while changes are tested on a working copy

## Quality Score

The quality score starts at **100**. Penalties are capped by issue category:

| Issue | Maximum penalty |
| --- | --- |
| Missing cells | 30 |
| Duplicate rows | 20 |
| Type issues | 15 |
| IQR outliers | 15 |
| Inconsistent text | 10 |
| Invalid or infinite numbers | 10 |

## Technology Stack

- **Language:** Python
- **Desktop UI:** PySide6
- **Data processing:** pandas and NumPy
- **Statistics:** SciPy
- **Visualizations:** matplotlib and Plotly
- **Excel support:** openpyxl and xlrd
- **Reporting:** ReportLab
- **Local storage:** SQLite
- **Packaging:** PyInstaller

## Getting Started

### Requirements

- Windows 10 or later
- Python 3.11 or later

### Run from source

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python main.py
```

### Run tests

```powershell
python -m pytest
```

## Build a Standalone Windows Application

```powershell
scripts\build_exe.bat
```

The packaged application is written to:

```text
dist\SmartDataAnalyzer\SmartDataAnalyzer.exe
```

The executable bundles Python and project dependencies. Application history is stored outside the installation directory in `%LOCALAPPDATA%\SmartDataAnalyzer\`.

## Project Structure

```text
main.py                 Application entry point
app/                    Main window, navigation, theme, and widgets
modules/                Dashboard and feature pages
core/                   Loading, profiling, cleaning, and analysis engines
database/               SQLite persistence
utils/                  Validation, export, and worker utilities
scripts/                Packaging and build helpers
tests/                  Core and GUI smoke tests
```

## Privacy

Smart Data Analyzer processes local files and stores project history locally. It does not require cloud APIs or external services for its main workflow.
