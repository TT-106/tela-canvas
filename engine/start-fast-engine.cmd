@echo off
setlocal
cd /d "%~dp0"
netstat -ano | findstr /r /c:":7417 .*LISTENING" >nul 2>&1
if not errorlevel 1 exit /b 0
set "PY_CMD="
where pythonw >nul 2>&1 && set "PY_CMD=pythonw"
if not defined PY_CMD (
  where python >nul 2>&1 && set "PY_CMD=python"
)
if not defined PY_CMD exit /b 0
start "" /min %PY_CMD% "%~dp0fast_engine.py" --serve
endlocal
exit /b 0
