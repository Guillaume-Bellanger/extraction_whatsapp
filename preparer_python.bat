@echo off
REM Prepare l'environnement Python (.venv) et installe les composants.
REM Appele par installer.bat et lancer_test.bat ; ne pas lancer seul.
if exist ".venv\Scripts\python.exe" goto paquets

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
  exit /b 1
)
echo Premiere installation, patientez quelques minutes...
%PYTHON% -m venv .venv
if errorlevel 1 exit /b 1

:paquets
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 exit /b 1
exit /b 0
