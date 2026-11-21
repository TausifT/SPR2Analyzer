@echo off
rem Removes SPR2 Analyzer's shortcuts, .spr2 link, Python environment and cache.
rem Your .spr2 data files and exports are not touched.
choice /m "Remove SPR2 Analyzer from this computer"
if errorlevel 2 exit /b 0
powershell -NoProfile -Command ^
 "Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path ([Environment]::GetFolderPath('Programs')) 'SPR2 Analyzer.lnk'), (Join-Path ([Environment]::GetFolderPath('Desktop')) 'SPR2 Analyzer.lnk');" ^
 "Remove-Item -Recurse -Force -ErrorAction SilentlyContinue 'HKCU:\Software\Classes\SPR2Analyzer.spr2';" ^
 "Remove-ItemProperty -ErrorAction SilentlyContinue 'HKCU:\Software\Classes\.spr2\OpenWithProgids' -Name 'SPR2Analyzer.spr2';" ^
 "if ((Get-ItemProperty 'HKCU:\Software\Classes\.spr2' -ErrorAction SilentlyContinue).'(default)' -eq 'SPR2Analyzer.spr2') { Remove-Item -Recurse -Force 'HKCU:\Software\Classes\.spr2' }"
rmdir /s /q "%LOCALAPPDATA%\SPR2Analyzer" 2>nul
echo Removed. You can now delete the folder %LOCALAPPDATA%\Programs\SPR2Analyzer.
pause
