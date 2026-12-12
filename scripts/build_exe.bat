@echo off
setlocal
cd /d "%~dp0\.."
set "VENV=no code\.venv"
if not exist "%VENV%\Scripts\python.exe" (
  echo Create a virtual environment first: python -m venv "%VENV%"
  exit /b 1
)
call "%VENV%\Scripts\activate"
python -c "from scripts.make_icon import write_icon; write_icon()"
python -m PyInstaller --noconfirm --clean --workpath "no code\build" --distpath "no code\dist" SmartDataAnalyzer.spec
if errorlevel 1 exit /b 1
echo Built "no code\dist\SmartDataAnalyzer\SmartDataAnalyzer.exe"
endlocal
