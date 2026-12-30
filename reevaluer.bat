@echo off
REM Relit les ordonnances et mutuelles DEJA VALIDEES avec les regles actuelles,
REM et ecrit un bilan ANONYME (ni nom, ni date de soin) a envoyer pour le suivi :
REM   C:\GestionPatients\Historique\reevaluation.txt
REM A lancer apres une mise a jour. L'application peut rester ouverte.
cd /d "%~dp0"
set "SORTIE=C:\GestionPatients\Historique\reevaluation.txt"
echo Relecture des documents deja valides : quelques minutes, ne fermez pas cette fenetre...
".venv\Scripts\python.exe" -m gestion_patients --reevaluer "%SORTIE%"
if errorlevel 1 goto erreur
start "" notepad "%SORTIE%"
exit /b 0

:erreur
echo.
echo Une erreur est survenue. Copiez le message ci-dessus.
pause
exit /b 1
