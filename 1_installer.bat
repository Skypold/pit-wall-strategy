@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Pit Wall Strategy : installation ===
echo.
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY (
  echo Python est introuvable.
  echo Installe-le depuis https://www.python.org/downloads/ en cochant "Add python.exe to PATH", puis relance ce fichier.
  pause
  exit /b 1
)
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
  echo Il faut Python 3.10 ou plus recent. Installe une version recente depuis https://www.python.org/downloads/
  pause
  exit /b 1
)
echo Creation de l'environnement Python du projet (.venv)...
%PY% -m venv .venv || (echo Echec de la creation de l'environnement. & pause & exit /b 1)
echo Installation de FastF1 (une ou deux minutes)...
.venv\Scripts\python -m pip install --upgrade pip >nul
.venv\Scripts\python -m pip install -r donnees\requirements.txt || (echo Echec de l'installation : verifie ta connexion internet. & pause & exit /b 1)
echo.
echo Installation terminee. Lance maintenant 2_calibrer_une_course.bat
pause
