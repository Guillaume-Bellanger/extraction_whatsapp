@echo off
REM Range d'un coup, SANS validation, tous les documents encore en attente :
REM   Documents\Ordonnances\ANNEE\ et Documents\Mutuelles\ANNEE\
REM sous le nom propose suivi de "(non verifie)". Nom ou date non lus : A_RENOMMER_...
REM Rien n'est supprime. Les prochains documents passeront par la validation.
REM A lancer depuis C:\GestionPatients\Application.
setlocal
cd /d "%~dp0"
echo Tous les documents en attente vont etre ranges SANS verification,
echo dans Ordonnances et Mutuelles, par annee, avec la mention "(non verifie)".
choice /m "Continuer"
if errorlevel 2 exit /b 0

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0arreter_application.ps1"
if errorlevel 1 goto erreur
".venv\Scripts\python.exe" -m gestion_patients --classer-sans-validation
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
