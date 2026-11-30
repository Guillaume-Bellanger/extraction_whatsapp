@echo off
REM Outil de test OCR - double-cliquer pour lancer.
REM Lecture seule : aucun fichier n'est modifie, deplace ou supprime.
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto installer_paquets

REM Recherche de Python : lanceur "py", dossier d'installation habituel, puis "python".
set "PYTHON="
py -3 -c "import sys" >nul 2>nul && set "PYTHON=py -3"
if not defined PYTHON for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
  if exist "%%D\python.exe" set "PYTHON="%%D\python.exe""
)
if not defined PYTHON for /d %%D in ("%ProgramFiles%\Python3*") do (
  if exist "%%D\python.exe" set "PYTHON="%%D\python.exe""
)
if not defined PYTHON python -c "import sys" >nul 2>nul && set "PYTHON=python"
if not defined PYTHON (
  echo Python est introuvable.
  echo Dans le Terminal Windows, tapez :
  echo   winget install Python.Python.3.13 --force --override "/passive PrependPath=1 Include_launcher=1"
  echo puis fermez le Terminal et relancez ce fichier.
  pause
  exit /b 1
)

echo Premiere installation, patientez quelques minutes...
%PYTHON% -m venv .venv
if errorlevel 1 goto erreur

:installer_paquets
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
