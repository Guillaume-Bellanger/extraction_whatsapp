@echo off
REM Mise a jour de l'application de classement.
REM  1. Telecharger la nouvelle version (bouton Code > Download ZIP sur GitHub)
REM  2. Extraire le ZIP (clic droit > Extraire tout)
REM  3. Double-cliquer sur CE fichier, dans le dossier extrait
REM Les documents, le journal, le suivi des corrections et les reglages
REM (C:\GestionPatients) sont conserves. Les documents en attente aussi.
echo Mise a jour de l'application de classement...
echo.
call "%~dp0installer.bat"
