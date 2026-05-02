@echo off
REM Lanzador rapido en Windows
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
    echo Python no encontrado en PATH. Instala Python 3.9+ desde python.org
    pause
    exit /b 1
)
python -c "import numpy, matplotlib, openpyxl" 2>nul
if errorlevel 1 (
    echo Instalando dependencias...
    python -m pip install --user -r requirements.txt
)
python fvp_app.py
