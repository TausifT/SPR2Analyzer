@echo off
rem Builds the standalone app:  dist\SPR2 Analyzer\SPR2 Analyzer.exe  and  dist\SPR2Analyzer-<version>-win64.zip
rem The build uses its own Python environment in .buildenv (next to the spr2analyzer folder);
rem the runtime environment in %LOCALAPPDATA%\SPR2Analyzer\venv is not touched.
setlocal EnableDelayedExpansion
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
set "BENV=%ROOT%\.buildenv"
cd /d "%ROOT%"

if exist "%BENV%\Scripts\python.exe" goto deps
call :findpy
if not defined PY (
  echo No Python 3.9 to 3.13 found. Install Python 3.11 or 3.12 and run this again.
  exit /b 1
)
echo Creating build environment with %PY%
%PY% -m venv "%BENV%" || exit /b 1

:deps
echo Installing build packages ...
"%BENV%\Scripts\python.exe" -m pip install -q --upgrade pip
"%BENV%\Scripts\python.exe" -m pip install -q -r "%ROOT%\requirements.txt" "pyinstaller>=6.10" pytest || exit /b 1

if /i "%~1"=="--test" (
  echo Running tests ...
  set QT_QPA_PLATFORM=offscreen
  "%BENV%\Scripts\python.exe" -m pytest -q "%ROOT%\tests" || exit /b 1
)

for /f "tokens=2 delims==" %%V in ('findstr /b /c:"__version__" "%ROOT%\spr2analyzer\__init__.py"') do set "VER=%%V"
set "VER=!VER: =!"
set "VER=!VER:"=!"
echo Building SPR2 Analyzer %VER% ...
"%BENV%\Scripts\pyinstaller.exe" --noconfirm --clean --log-level WARN --distpath "%ROOT%\dist" --workpath "%ROOT%\build" "%ROOT%\windows\packaging\spr2analyzer.spec" || exit /b 1
if not exist "%ROOT%\dist\SPR2 Analyzer\SPR2 Analyzer.exe" (
  echo Build failed: the exe is missing.
  exit /b 1
)

rem ---- zip: SPR2Analyzer-<ver>-win64\{SPR2 Analyzer\..., Install.bat, install.ps1, Uninstall.bat, README.md}
set "STAGE=%ROOT%\build\zip\SPR2Analyzer-%VER%-win64"
if exist "%ROOT%\build\zip" rmdir /s /q "%ROOT%\build\zip"
mkdir "%STAGE%"
xcopy /e /i /q /y "%ROOT%\dist\SPR2 Analyzer" "%STAGE%\SPR2 Analyzer" >nul
copy /y "%ROOT%\windows\Install.bat" "%STAGE%" >nul
copy /y "%ROOT%\windows\install.ps1" "%STAGE%" >nul
copy /y "%ROOT%\windows\Uninstall.bat" "%STAGE%" >nul
copy /y "%ROOT%\README.md" "%STAGE%" >nul
if exist "%ROOT%\CHANGELOG.md" copy /y "%ROOT%\CHANGELOG.md" "%STAGE%" >nul
set "ZIP=%ROOT%\dist\SPR2Analyzer-%VER%-win64.zip"
if exist "%ZIP%" del "%ZIP%"
"%BENV%\Scripts\python.exe" -c "import shutil, sys; shutil.make_archive(sys.argv[1][:-4], 'zip', sys.argv[2], sys.argv[3])" "%ZIP%" "%ROOT%\build\zip" "SPR2Analyzer-%VER%-win64" || exit /b 1
echo.
echo Built: %ROOT%\dist\SPR2 Analyzer\SPR2 Analyzer.exe
echo Zip:   %ZIP%
echo Smoke test:  "dist\SPR2 Analyzer\SPR2 Analyzer.exe" --selftest some.spr2 out_folder   (log in out_folder\selftest.log)
exit /b 0

:findpy
set "PY="
set "CHK=import sys; sys.exit(0 if (3,9)<=sys.version_info[:2]<=(3,13) else 1)"
for %%V in (3.11 3.12 3.13 3.10) do (
  if not defined PY ( py -%%V -c "!CHK!" >nul 2>&1 && set "PY=py -%%V" )
)
rem the base Python of the app's runtime environment
if not defined PY if exist "%LOCALAPPDATA%\SPR2Analyzer\venv\pyvenv.cfg" (
  for /f "tokens=1,* delims==" %%A in ('findstr /b /c:"home" "%LOCALAPPDATA%\SPR2Analyzer\venv\pyvenv.cfg"') do (
    for /f "tokens=*" %%H in ("%%B") do if exist "%%H\python.exe" set PY="%%H\python.exe"
  )
)
if not defined PY ( python -c "!CHK!" >nul 2>&1 && set "PY=python" )
exit /b 0
