@echo off
REM Installe l'application de classement : double-cliquer une seule fois.
REM  - prepare Python et les composants
REM  - cree C:\GestionPatients\ (Entree, Documents, Historique)
REM  - lance l'application a chaque ouverture de session Windows
REM  - cree le raccourci "Documents a verifier" sur le Bureau
setlocal
cd /d "%~dp0"
call preparer_python.bat
if errorlevel 1 goto erreur

".venv\Scripts\python.exe" -c "from gestion_patients.config import charger; e, r = charger(); print('Dossiers prets :', e.racine); print('Documents recus a partir du', r.traiter_depuis)"
if errorlevel 1 goto erreur

set "CIBLE=%CD%\.venv\Scripts\pythonw.exe"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$w = New-Object -ComObject WScript.Shell; function Raccourci($dossier, $nom) { $l = $w.CreateShortcut((Join-Path $dossier ($nom + '.lnk'))); $l.TargetPath = '%CIBLE%'; $l.Arguments = '-m gestion_patients'; $l.WorkingDirectory = '%CD%'; $l.Description = 'Classement des ordonnances et mutuelles'; $l.Save() }; Raccourci ([Environment]::GetFolderPath('Startup')) 'Ordonnances et mutuelles'; Raccourci ([Environment]::GetFolderPath('Desktop')) 'Documents a verifier'"
if errorlevel 1 goto erreur

echo.
echo Installation terminee. L'application demarre (icone en bas a droite, pres de l'horloge).
start "" "%CIBLE%" -m gestion_patients
pause
exit /b 0

:erreur
echo.
echo Une erreur est survenue. Copiez le message ci-dessus.
pause
exit /b 1
