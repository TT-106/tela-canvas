@echo off
cd /d "%~dp0"
start "" http://127.0.0.1:7416
call start-gateway-local.bat
