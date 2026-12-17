@echo off
rem StreamGuard - benchmark du moteur statique sur fixtures synthetiques
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo [ERREUR] Environnement absent. Lancez d'abord setup.bat
  exit /b 1
)
".venv\Scripts\python.exe" tools\benchmark_static.py %*
endlocal
