@echo off
REM Usage (run once, as the normal user):  install_autostart.bat pilot   (or mission / front / down)
REM Starts the ground station automatically at login, keeps the laptop awake on mains power,
REM and opens the firewall ports on the wired network. The firewall part needs "Run as administrator".
if "%~1"=="" ( echo Usage: %~nx0 pilot^|mission^|front^|down & exit /b 1 )
set ROLE=%~1
set GS=%~dp0..\..
pushd "%GS%" & set GS=%CD% & popd
set STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup
(
  echo @echo off
  echo cd /d "%GS%"
  echo title ISDC %ROLE%
  echo if exist .venv\Scripts\python.exe ^( .venv\Scripts\python.exe gs.py %ROLE% ^) else ^( python gs.py %ROLE% ^)
) > "%STARTUP%\isdc_%ROLE%.bat"
echo Autostart created: "%STARTUP%\isdc_%ROLE%.bat"

REM never sleep / turn off the screen while plugged in
powercfg /change standby-timeout-ac 0
powercfg /change monitor-timeout-ac 0
powercfg /change hibernate-timeout-ac 0

REM firewall: UDP 47800 (laptop links), TCP 8080 (screens), TCP 8090 (camera streams)
netsh advfirewall firewall add rule name="ISDC GS UDP" dir=in action=allow protocol=UDP localport=47800 >nul 2>&1 && echo Firewall UDP 47800 open || echo Firewall: run this file as administrator to open ports
netsh advfirewall firewall add rule name="ISDC GS TCP" dir=in action=allow protocol=TCP localport=8080,8090 >nul 2>&1
echo Done. Log off and on (or reboot) to test.
