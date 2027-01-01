@echo off
REM Remet dans la fenetre de validation les documents ranges par classer_sans_validation.bat
REM ("(non verifie)", "A_RENOMMER", "Historique non trie"). Ils sont relus ; les documents
REM SURS sont ranges automatiquement (si le rangement automatique est active), les autres
REM attendent la validation. Peut durer longtemps : laisser le PC allume et branche.
setlocal
cd /d "%~dp0"
echo Les documents ranges "(non verifie)" vont revenir dans la fenetre de validation.
choice /m "Continuer"
if errorlevel 2 exit /b 0

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0arreter_application.ps1"
if errorlevel 1 goto erreur
".venv\Scripts\python.exe" -m gestion_patients --remettre-en-validation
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
