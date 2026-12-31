@echo off
REM Reprise de l'historique : traite aussi les photos et PDF recus depuis le 01/01/2024
REM (encore presents dans C:\GestionPatients\Entree). Ordonnances et mutuelles arrivent
REM dans la fenetre de validation au fur et a mesure ; transmissions rangees directement.
REM Peut durer plusieurs heures : laisser le PC allume et branche.
REM A lancer depuis C:\GestionPatients\Application.
setlocal
cd /d "%~dp0"
set "DEPUIS=2024-01-01"
if not "%~1"=="" set "DEPUIS=%~1"

echo Reprise de l'historique a partir du %DEPUIS%.
echo Toutes les ordonnances et mutuelles depuis cette date passeront par la fenetre de validation.
choice /m "Continuer"
if errorlevel 2 exit /b 0

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0arreter_application.ps1"
if errorlevel 1 goto erreur
".venv\Scripts\python.exe" -m gestion_patients --traiter-depuis %DEPUIS%
if errorlevel 1 goto erreur
start "" ".venv\Scripts\pythonw.exe" -m gestion_patients

echo.
echo C'est parti. La lecture commence dans 3 minutes et peut durer plusieurs heures.
echo Avancement : clic droit sur l'icone bleue, ligne "Lecture en cours".
echo Les documents a valider arrivent au fur et a mesure dans la fenetre.
pause
exit /b 0

:erreur
echo.
echo Une erreur est survenue. Copiez le message ci-dessus.
pause
exit /b 1
