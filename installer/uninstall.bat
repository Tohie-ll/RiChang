@echo off
chcp 65001 >nul
cd /d "%TEMP%"
set "PY="
for /f "delims=" %%i in ('where python 2^>nul') do (
  if not defined PY (
    echo %%i | findstr /i /c:"WindowsApps" >nul
    if errorlevel 1 set "PY=%%i"
  )
)
if not defined PY (
  py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
)
if not defined PY (
  echo 未找到可用的 Python 3，无法卸载。请先安装 Python 3 并勾选 Add python.exe to PATH。
  pause
  exit /b 1
)
%PY% "%~dp0installer.py" uninstall
echo.
pause
