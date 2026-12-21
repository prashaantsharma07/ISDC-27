@echo off
REM TeamMARS command on Windows, for example:  teammars list,  teammars run vision,  teammars launcher
set PYTHONPATH=
if exist "%~dp0.teammars\Scripts\python.exe" (
  "%~dp0.teammars\Scripts\python.exe" "%~dp0teammars.py" %*
) else (
  py -3 "%~dp0teammars.py" %*
)
