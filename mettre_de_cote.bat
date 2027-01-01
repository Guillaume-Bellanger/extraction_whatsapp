@echo off
REM Met de cote, sans verification, les documents en attente recus AVANT une date.
REM Ils sont ranges dans C:\GestionPatients\Documents\Historique non trie\ANNEE\
REM (Ordonnances, Mutuelles, Autres), sous le nom propose suivi de "(non verifie)".
REM Rien n'est supprime. Les documents plus recents restent dans la fenetre de validation.
REM A lancer depuis C:\GestionPatients\Application.
setlocal
cd /d "%~dp0"
set "AVANT=%~1"
if "%AVANT%"=="" set /p "AVANT=Mettre de cote les documents recus avant le (AAAA-MM-JJ, ex. 2026-01-01) : "
if "%AVANT%"=="" exit /b 0

echo.
echo Les documents en attente recus avant le %AVANT% seront ranges SANS verification
echo dans Documents\Historique non trie, classes par annee.
choice /m "Continuer"
if errorlevel 2 exit /b 0

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0arreter_application.ps1"
if errorlevel 1 goto erreur
".venv\Scripts\python.exe" -m gestion_patients --mettre-de-cote %AVANT%
if errorlevel 1 goto erreur
start "" ".venv\Scripts\pythonw.exe" -m gestion_patients

echo.
echo Termine. L'application est relancee.
pause
exit /b 0

:erreur
echo.
echo Une erreur est survenue. Copiez le message ci-dessus.
pause
exit /b 1
