@echo off
rem Removes SPR2 Analyzer: shortcuts, .spr2 file link, Apps entry, Python environment, cache, search
rem index and the program folder %LOCALAPPDATA%\Programs\SPR2Analyzer.
rem Your .spr2 data files, saved analyses (.spra) and exports are not touched.
choice /m "Remove SPR2 Analyzer from this computer"
if errorlevel 2 exit /b 0
taskkill /im "SPR2 Analyzer.exe" /f >nul 2>&1
powershell -NoProfile -Command ^
 "Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path ([Environment]::GetFolderPath('Programs')) 'SPR2 Analyzer.lnk'), (Join-Path ([Environment]::GetFolderPath('Desktop')) 'SPR2 Analyzer.lnk');" ^
 "Remove-Item -Recurse -Force -ErrorAction SilentlyContinue 'HKCU:\Software\Classes\SPR2Analyzer.spr2';" ^
 "Remove-Item -Recurse -Force -ErrorAction SilentlyContinue 'HKCU:\Software\Classes\Applications\SPR2 Analyzer.exe';" ^
 "Remove-Item -Recurse -Force -ErrorAction SilentlyContinue 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\SPR2Analyzer';" ^
 "Remove-ItemProperty -ErrorAction SilentlyContinue 'HKCU:\Software\Classes\.spr2\OpenWithProgids' -Name 'SPR2Analyzer.spr2';" ^
 "if ((Get-ItemProperty 'HKCU:\Software\Classes\.spr2' -ErrorAction SilentlyContinue).'(default)' -eq 'SPR2Analyzer.spr2') { Remove-Item -Recurse -Force 'HKCU:\Software\Classes\.spr2' }"
rmdir /s /q "%LOCALAPPDATA%\SPR2Analyzer" 2>nul
set "PROG=%LOCALAPPDATA%\Programs\SPR2Analyzer"
if not exist "%PROG%" goto done
rem this script may live inside the program folder: delete it after this window closes
echo %~dp0 | find /i "%PROG%" >nul
if errorlevel 1 (
  rmdir /s /q "%PROG%"
) else (
  start "" /min cmd /c "timeout /t 2 >nul & rmdir /s /q ""%PROG%"""
)
:done
echo SPR2 Analyzer was removed.
pause
