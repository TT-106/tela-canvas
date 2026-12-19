@echo off
chcp 65001 >nul 2>&1
setlocal
cd /d "%~dp0"
set "TELA_CANVAS_TELA_MODELS=%~dp0models"
set "TELA_CANVAS_TELA_TOKENIZER=%~dp0runtime\assets\qwen2-tokenizer"
if "%TELA_CANVAS_PASSCODE%"=="" set /p TELA_CANVAS_PASSCODE=请输入访问口令（至少 6 位）:
if "%TELA_CANVAS_PASSCODE%"=="" (echo 口令不能为空 & pause & exit /b 1)
echo.
echo TelaCanvas 局域网模式：http://本机IPv4:7416
echo 本机访问：http://127.0.0.1:7416
echo 口令：%TELA_CANVAS_PASSCODE%
echo 首次使用需放行防火墙 7416 端口（管理员 PowerShell）：
echo   netsh advfirewall firewall add rule name="TelaCanvas 7416" dir=in action=allow protocol=TCP localport=7416
echo 关闭本窗口即停止服务。
echo.
if exist "%~dp0engine\start-fast-engine.cmd" call "%~dp0engine\start-fast-engine.cmd"
TelaCanvas.exe --addr 0.0.0.0:7416 --auth passcode --allow-remote --tela-models "%~dp0models" --ffmpeg "%~dp0runtime\bin\ffmpeg.exe"
pause
