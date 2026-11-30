@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Lance d'abord 1_installer.bat
  pause
  exit /b 1
)
set "ANNEE=2026"
set /p "ANNEE=Saison a calibrer (Entree pour 2026) : "
echo.
echo Toutes les courses deja courues vont etre telechargees et calibrees.
echo Compte environ une minute par course la premiere fois. Les courses deja calibrees sont sautees.
echo.
set PYTHONUTF8=1
.venv\Scripts\python donnees\calibrer.py --saison %ANNEE%
echo.
start "" explorer "%~dp0donnees\calibrations\%ANNEE%"
pause
