@echo off
rem SPR2 Analyzer launcher. Creates a private Python environment on first run.
setlocal EnableDelayedExpansion
rem The app lives one folder up (this script is in its "windows" folder).
for %%I in ("%~dp0..") do set "APPDIR=%%~fI\"
set "VENV=%LOCALAPPDATA%\SPR2Analyzer\venv"

if exist "%VENV%\Scripts\pythonw.exe" goto run

echo First run: setting up the SPR2 Analyzer Python environment in
echo   %VENV%
echo This downloads about 150 MB and takes a few minutes.
echo.
call :findpy
if not defined PY (
  echo No compatible Python ^(3.9 to 3.13^) was found.
  where winget >nul 2>&1
  if !errorlevel! equ 0 (
    choice /m "Install Python 3.12 now with winget"
    if !errorlevel! equ 1 (
      winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
      call :findpy
    )
  )
)
if not defined PY (
  echo.
  echo Install Python 3.12 from https://www.python.org/downloads/ and run this again.
  pause
  exit /b 1
)
echo Using Python: %PY%
%PY% -m venv "%VENV%" || (pause & exit /b 1)
"%VENV%\Scripts\python.exe" -m pip install --upgrade pip
"%VENV%\Scripts\python.exe" -m pip install -r "%APPDIR%requirements.txt" || (
  echo Package installation failed. Check the internet connection and run this again.
  rmdir /s /q "%VENV%"
  pause & exit /b 1
)
echo Setup complete.

:run
if defined SPR2_SETUP_ONLY exit /b 0
cd /d "%APPDIR%"
start "" "%VENV%\Scripts\pythonw.exe" -m spr2analyzer %*
exit /b 0

:findpy
rem PySide6 6.8 supports Python 3.9 to 3.13.
set "PY="
set "CHK=import sys; sys.exit(0 if (3,9)<=sys.version_info[:2]<=(3,13) else 1)"
for %%V in (3.12 3.11 3.13 3.10 3.9) do (
  if not defined PY ( py -%%V -c "!CHK!" >nul 2>&1 && set "PY=py -%%V" )
)
if not defined PY ( python -c "!CHK!" >nul 2>&1 && set "PY=python" )
for %%V in (312 311 313 310 39) do (
  if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
)
if not defined PY if exist "%USERPROFILE%\.claude-science\conda\envs\python\python.exe" set PY="%USERPROFILE%\.claude-science\conda\envs\python\python.exe"
exit /b 0
