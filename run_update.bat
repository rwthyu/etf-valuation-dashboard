@echo off
cd /d "%~dp0"
python update_data.py
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Data update failed with code %ERRORLEVEL%.
    pause
) else (
    echo [OK] Dashboard data updated. Opening index.html...
    start "" "%~dp0index.html"
)
