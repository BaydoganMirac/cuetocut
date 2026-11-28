@echo off
setlocal
where python.exe >nul 2>nul
if errorlevel 1 (
    echo CueToCut icin Python 3.12 veya daha yeni bir surum gerekli.
    pause
    exit /b 1
)
python.exe -X utf8 -B "%~dp0cuetocut_client.py"
if errorlevel 1 pause
