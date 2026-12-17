@echo off
rem StreamGuard - tests automatises (unitaires, integration avec OCR reel, interface offscreen)
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo [ERREUR] Environnement absent. Lancez d'abord setup.bat
  exit /b 1
)
set "QT_QPA_PLATFORM=offscreen"
set "QT_QPA_FONTDIR=%WINDIR%\Fonts"
".venv\Scripts\python.exe" -m pytest %*
endlocal
