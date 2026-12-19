@echo off
chcp 65001 >nul 2>&1
setlocal
cd /d "%~dp0"
set "TELA_CANVAS_TELA_MODELS=%~dp0models"
set "TELA_CANVAS_TELA_TOKENIZER=%~dp0runtime\assets\qwen2-tokenizer"
if "%TELA_CANVAS_PASSCODE%"=="" set /p TELA_CANVAS_PASSCODE=请输入访问口令（至少 6 位）:
if "%TELA_CANVAS_PASSCODE%"=="" (echo 口令不能为空 & pause & exit /b 1)
echo.
echo TelaCanvas 本机模式：http://127.0.0.1:7416
echo 口令：%TELA_CANVAS_PASSCODE%
echo 关闭本窗口即停止服务。
echo.
if exist "%~dp0engine\start-fast-engine.cmd" call "%~dp0engine\start-fast-engine.cmd"
TelaCanvas.exe --addr 127.0.0.1:7416 --auth passcode --tela-models "%~dp0models" --ffmpeg "%~dp0runtime\bin\ffmpeg.exe"
pause
