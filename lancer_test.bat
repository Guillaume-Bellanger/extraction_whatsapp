@echo off
REM Outil de test OCR - double-cliquer pour lancer.
REM Lecture seule : aucun fichier n'est modifie, deplace ou supprime.
setlocal
cd /d "%~dp0"
call preparer_python.bat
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
