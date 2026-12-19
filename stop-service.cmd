@echo off
setlocal
cd /d "%~dp0"
echo Stopping TelaCanvas gateway and sidecar...
taskkill /im tela-sidecar.exe /f /t >nul 2>&1
taskkill /im gateway.exe /f /t >nul 2>&1
taskkill /im TelaCanvas.exe /f /t >nul 2>&1
taskkill /im tela-canvas.exe /f /t >nul 2>&1
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /c:":7417" ^| findstr /c:"LISTENING"') do taskkill /PID %%P /F /T >nul 2>&1
ping -n 2 127.0.0.1 >nul
netstat -ano | findstr /c:":7416" | findstr /c:"LISTENING" >nul
if not errorlevel 1 goto bypid
goto stopped
:bypid
echo Port 7416 is still listening; trying the owning process by PID...
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /c:":7416" ^| findstr /c:"LISTENING"') do (
  echo   PID %%P
  taskkill /PID %%P /F /T
)
ping -n 2 127.0.0.1 >nul
netstat -ano | findstr /c:":7416" | findstr /c:"LISTENING" >nul
if not errorlevel 1 goto failed
:stopped
echo Stopped: port 7416 is not listening.
goto end
:failed
echo Failed: port 7416 is still listening.
echo If access denied: run this script as Administrator on the machine that runs TelaCanvas.
exit /b 1
:end
endlocal
