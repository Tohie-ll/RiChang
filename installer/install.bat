@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if %errorlevel%==0 (set "PY=python") else (set "PY=py -3")
%PY% "%~dp0installer.py" install
echo.
pause
