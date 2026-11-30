@echo off
REM Outil de test OCR - double-cliquer pour lancer.
REM Lecture seule : aucun fichier n'est modifie, deplace ou supprime.
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
  echo Python n'est pas installe.
  echo Installez Python 3.12 depuis https://www.python.org/downloads/windows/
  echo en cochant "Add python.exe to PATH", puis relancez ce fichier.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Premiere installation, patientez quelques minutes...
  py -3.12 -m venv .venv 2>nul || py -3 -m venv .venv
  if errorlevel 1 goto erreur
)
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto erreur

echo.
set "DOSSIER=C:\GestionPatients\Entree"
set /p "DOSSIER=Dossier a analyser [%DOSSIER%] : "
set "DEPUIS="
set /p "DEPUIS=Fichiers recus depuis le (AAAA-MM-JJ, vide = tout) : "
set "MAX=200"
set /p "MAX=Nombre maximum de fichiers [%MAX%] : "

".venv\Scripts\python.exe" outil_test.py "%DOSSIER%" --depuis "%DEPUIS%" --max %MAX%
pause
exit /b 0

:erreur
echo.
echo Une erreur est survenue pendant l'installation. Copiez le message ci-dessus.
pause
exit /b 1
