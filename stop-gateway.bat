@echo off
chcp 65001 >nul 2>&1
taskkill /im TelaCanvas.exe /f >nul 2>&1
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /c:":7417" ^| findstr /c:"LISTENING"') do taskkill /PID %%P /F /T >nul 2>&1
echo 已停止 TelaCanvas
pause
