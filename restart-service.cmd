@echo off
chcp 65001 >nul 2>&1
setlocal
cd /d "%~dp0"
set "LAN=0"
netstat -ano | findstr /c:":7416" | findstr /c:"LISTENING" | findstr /c:"0.0.0.0:7416" >nul && set "LAN=1"
echo 正在停止网关和 sidecar...
taskkill /im tela-canvas.exe /f >nul 2>&1
taskkill /im gateway.exe /f >nul 2>&1
taskkill /im TelaCanvas.exe /f >nul 2>&1
taskkill /im tela-sidecar.exe /f >nul 2>&1
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /c:":7417" ^| findstr /c:"LISTENING"') do taskkill /PID %%P /F /T >nul 2>&1
ping -n 3 127.0.0.1 >nul
if "%LAN%"=="1" (
  echo 正在启动网关（局域网模式）...
  start "" "%~dp0start-gateway.bat"
) else (
  echo 正在启动网关（本机模式）...
  start "" "%~dp0start-gateway-local.bat"
)
