@echo off
REM Rangement automatique des documents SURS (patient deja valide, tout lu sans doute).
REM Les autres documents passent toujours par la fenetre de validation.
REM Pour revenir en arriere : activer_rangement_auto.bat non
REM Liste des documents ranges seuls : C:\GestionPatients\Historique\ranges_sans_verification.txt
setlocal
cd /d "%~dp0"
set "CHOIX=oui"
if /i "%~1"=="non" set "CHOIX=non"

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0arreter_application.ps1"
if errorlevel 1 goto erreur
".venv\Scripts\python.exe" -m gestion_patients --rangement-auto %CHOIX%
if errorlevel 1 goto erreur
start "" ".venv\Scripts\pythonw.exe" -m gestion_patients
echo L'application est relancee.
pause
exit /b 0

:erreur
echo.
echo Une erreur est survenue. Copiez le message ci-dessus.
pause
exit /b 1
