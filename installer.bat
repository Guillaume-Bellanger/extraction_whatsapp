@echo off
REM Installe OU met a jour l'application de classement (double-cliquer).
REM  - arrete l'application si elle tourne
REM  - copie le programme dans C:\GestionPatients\Application
REM  - prepare Python et les composants
REM  - cree C:\GestionPatients\ (Entree, Documents, Historique) s'il n'existe pas
REM  - lance l'application a chaque ouverture de session Windows
REM  - cree le raccourci "Documents a verifier" sur le Bureau
REM Les documents, le journal et les reglages ne sont jamais touches.
setlocal
set "APP=C:\GestionPatients\Application"
set "SOURCE=%~dp0"
if "%SOURCE:~-1%"=="\" set "SOURCE=%SOURCE:~0,-1%"

powershell -NoProfile -ExecutionPolicy Bypass -File "%SOURCE%\arreter_application.ps1"
if errorlevel 1 (
  echo L'application n'a pas pu etre fermee. Clic droit sur son icone ^> Quitter, puis relancez.
  goto erreur
)

if /i "%SOURCE%"=="%APP%" goto installe
echo Copie du programme dans %APP% ...
REM Jamais de photo, de PDF ni de rapport : seulement le programme.
robocopy "%SOURCE%" "%APP%" /E /XD .venv __pycache__ .git /XF *.jpg *.jpeg *.png *.heic *.webp *.pdf *.html *.csv *.log /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 goto erreur

:installe
cd /d "%APP%"
call preparer_python.bat
if errorlevel 1 goto erreur

".venv\Scripts\python.exe" -c "import gestion_patients as g; from gestion_patients.config import charger; e, r = charger(); print('Version', g.__version__); print('Dossiers prets :', e.racine); print('Documents recus a partir du', r.traiter_depuis)"
if errorlevel 1 goto erreur

set "CIBLE=%APP%\.venv\Scripts\pythonw.exe"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$w = New-Object -ComObject WScript.Shell; function Raccourci($dossier, $nom) { $l = $w.CreateShortcut((Join-Path $dossier ($nom + '.lnk'))); $l.TargetPath = '%CIBLE%'; $l.Arguments = '-m gestion_patients'; $l.WorkingDirectory = '%APP%'; $l.Description = 'Classement des ordonnances et mutuelles'; $l.Save() }; Raccourci ([Environment]::GetFolderPath('Startup')) 'Ordonnances et mutuelles'; Raccourci ([Environment]::GetFolderPath('Desktop')) 'Documents a verifier'"
if errorlevel 1 goto erreur

echo.
echo Termine. L'application demarre (icone en bas a droite, pres de l'horloge).
if /i not "%SOURCE%"=="%APP%" echo Le dossier "%SOURCE%" peut maintenant etre supprime.
start "" "%CIBLE%" -m gestion_patients
pause
exit /b 0

:erreur
echo.
echo Une erreur est survenue. Copiez le message ci-dessus.
pause
exit /b 1
