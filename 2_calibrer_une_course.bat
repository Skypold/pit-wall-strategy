@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Lance d'abord 1_installer.bat
  pause
  exit /b 1
)
set PYTHONUTF8=1
.venv\Scripts\python donnees\calibrer.py %*
echo.
echo Ouverture du dossier des fichiers a importer...
start "" explorer "%~dp0donnees\calibrations"
pause
