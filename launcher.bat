@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo [品研] 未找到虚拟环境，请在项目目录依次运行
  echo py -3 -m venv .venv
  echo .venv\Scripts\python.exe -m pip install -r requirements.txt
  popd
  if not defined PINYAN_NO_PAUSE pause
  exit /b 1
)
".venv\Scripts\python.exe" -X utf8 launcher.py "%~1"
set "rc=%errorlevel%"
popd
if not defined PINYAN_NO_PAUSE (
  if not "%rc%"=="0" pause
  if "%rc%"=="0" if "%~1"=="check" pause
)
exit /b %rc%
