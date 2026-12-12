@echo off
REM One-command setup of a ground-station laptop (Windows 10/11). Run it ONCE, ONLINE, at home:
REM
REM     setup.bat pilot      (or mission / front / down)
REM
REM Right-click > "Run as administrator" if you also want the firewall ports opened.
REM It does everything in docs\02_install.md for that role, then runs the self-check:
REM   1. Python virtual environment (.venv) + the packages that role needs
REM   2. FRONT/DOWN: PyTorch - the CUDA build if an NVIDIA GPU is found, else the CPU build
REM   3. FRONT/DOWN: AI models (object names; depth obstacle model when there is a GPU)
REM   4. PILOT/MISSION: offline map tiles for Thapar and DSU
REM   5. start at login, keep awake, firewall (autostart\windows\install_autostart.bat)
REM   6. python gs.py check  - the full self-check, printed at the end
REM Safe to run again. From then on the self-check also runs automatically at every start.
setlocal
set ROLE=%~1
if /i "%ROLE%"=="pilot" goto ok
if /i "%ROLE%"=="mission" goto ok
if /i "%ROLE%"=="front" goto ok
if /i "%ROLE%"=="down" goto ok
echo usage: %~nx0 pilot^|mission^|front^|down
exit /b 1
:ok
cd /d "%~dp0"

echo.
echo ==== 1. Python environment ====
where py >nul 2>&1 && (set PYBASE=py -3) || (set PYBASE=python)
if not exist .venv\Scripts\python.exe (
  %PYBASE% -m venv .venv || ( echo Install Python 3.11 or 3.12 from python.org, tick "Add to PATH", then run this again & exit /b 1 )
)
set PY=%CD%\.venv\Scripts\python.exe
"%PY%" -m pip install -q --upgrade pip
"%PY%" -m pip install -q numpy opencv-python psutil pymavlink pyserial pandas mss

if /i "%ROLE%"=="pilot" goto tiles
if /i "%ROLE%"=="mission" goto tiles

echo.
echo ==== 2. PyTorch ====
set GPU=
nvidia-smi -L >nul 2>&1 && set GPU=1
if defined GPU (
  nvidia-smi --query-gpu=name,compute_cap --format=csv,noheader
  "%PY%" -c "import torch,sys; sys.exit(0 if torch.cuda.is_available() else 1)" >nul 2>&1 && (
    echo PyTorch with CUDA already installed
  ) || (
    "%PY%" -m pip uninstall -y -q torch torchvision >nul 2>&1
    REM CUDA 12.6 wheels still include GTX 9xx/10xx as well as GTX 16xx / RTX
    "%PY%" -m pip install -q torch torchvision --index-url https://download.pytorch.org/whl/cu126 || "%PY%" -m pip install -q torch torchvision
  )
) else (
  echo No NVIDIA GPU found ^(or no NVIDIA driver - install it from nvidia.com and run this again^)
  "%PY%" -c "import torch" >nul 2>&1 || "%PY%" -m pip install -q torch torchvision --index-url https://download.pytorch.org/whl/cpu
)
"%PY%" -m pip install -q -r requirements.txt

echo.
echo ==== 3. AI models ====
if /i "%ROLE%"=="down" ( "%PY%" tools\download_models.py ) else (
  if defined GPU ( "%PY%" tools\download_models.py ) else ( echo FRONT without a GPU: no model needed ^(flow-based obstacle warning^) )
)
goto autostart

:tiles
echo.
echo ==== 4. Offline map tiles ====
"%PY%" tools\prefetch_tiles.py --preset thapar | findstr /v /r /c:"^  [0-9]*/"
"%PY%" tools\prefetch_tiles.py --preset dsu | findstr /v /r /c:"^  [0-9]*/"

:autostart
echo.
echo ==== 5. Start at login, keep awake, firewall ====
call autostart\windows\install_autostart.bat %ROLE%

echo.
echo ==== 6. Self-check ====
"%PY%" gs.py check
echo.
echo Setup finished for %ROLE%. Start now with:  "%PY%" gs.py %ROLE%   (or log off and on)
endlocal
