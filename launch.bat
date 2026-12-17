@echo off
rem StreamGuard - lancement du Test Lab. Optionnel : launch.bat chemin\vers\capture.png
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo [ERREUR] Environnement absent. Lancez d'abord setup.bat
  exit /b 1
)
".venv\Scripts\python.exe" -m streamguard.app.main %*
if errorlevel 1 (
  echo.
  echo StreamGuard s'est arrete avec une erreur. Journal : logs\streamguard.log
  pause
)
endlocal
