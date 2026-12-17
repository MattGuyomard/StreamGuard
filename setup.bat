@echo off
rem StreamGuard - installation de l'environnement local (.venv). Aucune modification systeme.
setlocal
chcp 65001 >nul
cd /d "%~dp0"

set "PYEXE="
rem 1) Python install manager / launcher : Python 3.12, sinon 3.13, sinon 3.14
for %%V in (3.12 3.13 3.14) do (
  if not defined PYEXE (
    py -V:%%V -c "import sys" >nul 2>&1 && set "PYEXE=py -V:%%V"
  )
)
for %%V in (3.12 3.13 3.14) do (
  if not defined PYEXE (
    py -%%V -c "import sys" >nul 2>&1 && set "PYEXE=py -%%V"
  )
)
if not defined PYEXE (
  echo [ERREUR] Python 3.12, 3.13 ou 3.14 est requis ^(onnxruntime n'existe pas encore pour 3.15^).
  echo          Installez-le pour votre utilisateur avec :   py install 3.12
  echo          ou depuis https://www.python.org/downloads/windows/
  exit /b 1
)
echo Python retenu : %PYEXE%

if not exist ".venv\Scripts\python.exe" (
  echo Creation de l'environnement virtuel .venv ...
  %PYEXE% -m venv .venv || (echo [ERREUR] creation du venv impossible & exit /b 1)
)

echo Installation des dependances testees ^(requirements.lock.txt^) ...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
".venv\Scripts\python.exe" -m pip install -r requirements.lock.txt --quiet || (echo [ERREUR] installation des dependances & exit /b 1)
".venv\Scripts\python.exe" -m pip install -e . --no-deps --quiet || (echo [ERREUR] installation de StreamGuard & exit /b 1)

if not exist "config\streamguard.json" (
  ".venv\Scripts\python.exe" -c "from streamguard.config import AppConfig, save_config; save_config(AppConfig(), 'config/streamguard.json')"
  echo Configuration par defaut creee : config\streamguard.json
)

echo.
".venv\Scripts\python.exe" -m streamguard.selfcheck
if errorlevel 1 exit /b 1
echo.
echo Installation terminee. Lancez StreamGuard avec launch.bat
endlocal
