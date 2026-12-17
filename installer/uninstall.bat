@echo off
chcp 65001 >nul
cd /d "%TEMP%"
where python >nul 2>nul
if %errorlevel%==0 (set "PY=python") else (set "PY=py -3")
%PY% "%~dp0installer.py" uninstall
echo.
pause
