# SPR2 Analyzer installer (per-user, no admin rights needed).
# Copies the app to %LOCALAPPDATA%\Programs\SPR2Analyzer, sets up its Python environment,
# adds Start menu and desktop shortcuts, and makes .spr2 files open in the app.
param([switch]$NoShortcuts)   # -NoShortcuts: copy and set up only, leave shortcuts and file links alone
$ErrorActionPreference = "Stop"
$src  = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)   # repo root (script is in windows\)
$dest = Join-Path $env:LOCALAPPDATA "Programs\SPR2Analyzer"
$venv = Join-Path $env:LOCALAPPDATA "SPR2Analyzer\venv"

Write-Host "Installing SPR2 Analyzer to $dest"
if ((Resolve-Path $src).Path -ne $dest) {
    New-Item -ItemType Directory -Force $dest | Out-Null
    foreach ($item in "spr2analyzer", "windows", "docs", "requirements.txt", "README.md") {
        $p = Join-Path $src $item
        if (Test-Path $p) { Copy-Item $p $dest -Recurse -Force }
    }
    Get-ChildItem $dest -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
}

# Python environment (created by the launcher; SPR2_SETUP_ONLY stops it from starting the app).
if (-not (Test-Path (Join-Path $venv "Scripts\pythonw.exe"))) {
    $env:SPR2_SETUP_ONLY = "1"
    & cmd.exe /c "`"$dest\windows\SPR2Analyzer.bat`""
    Remove-Item Env:SPR2_SETUP_ONLY
    if (-not (Test-Path (Join-Path $venv "Scripts\pythonw.exe"))) {
        Write-Host "Python environment setup did not finish. Fix the problem shown above and run Install.bat again."
        exit 1
    }
}
$pyw = Join-Path $venv "Scripts\pythonw.exe"

# Let "pythonw -m spr2analyzer" find the app from any folder.
$site = Join-Path $venv "Lib\site-packages"
Set-Content -Path (Join-Path $site "spr2analyzer_app.pth") -Value $dest -Encoding ascii
if ($NoShortcuts) { Write-Host "Set up in $dest (no shortcuts)."; exit 0 }

# Shortcuts
$sh = New-Object -ComObject WScript.Shell
$targets = @(
    (Join-Path ([Environment]::GetFolderPath("Programs")) "SPR2 Analyzer.lnk"),
    (Join-Path ([Environment]::GetFolderPath("Desktop")) "SPR2 Analyzer.lnk")
)
foreach ($lnk in $targets) {
    $s = $sh.CreateShortcut($lnk)
    $s.TargetPath = $pyw
    $s.Arguments = "-m spr2analyzer"
    $s.WorkingDirectory = $dest
    $s.IconLocation = "$pyw,0"
    $s.Description = "Open and analyse BioNavis .spr2 measurements"
    $s.Save()
    Write-Host "Shortcut: $lnk"
}

# Open .spr2 files with SPR2 Analyzer (current user only).
$cls = "HKCU:\Software\Classes"
New-Item -Force "$cls\.spr2" | Out-Null
New-Item -Force "$cls\.spr2\OpenWithProgids" | Out-Null
New-ItemProperty -Force -Path "$cls\.spr2\OpenWithProgids" -Name "SPR2Analyzer.spr2" -Value "" -PropertyType String | Out-Null
if (-not (Get-ItemProperty "$cls\.spr2" -Name "(default)" -ErrorAction SilentlyContinue)."(default)") {
    Set-ItemProperty "$cls\.spr2" -Name "(default)" -Value "SPR2Analyzer.spr2"
}
New-Item -Force "$cls\SPR2Analyzer.spr2\DefaultIcon" | Out-Null
Set-ItemProperty "$cls\SPR2Analyzer.spr2" -Name "(default)" -Value "BioNavis SPR2 measurement"
Set-ItemProperty "$cls\SPR2Analyzer.spr2\DefaultIcon" -Name "(default)" -Value "`"$pyw`",0"
New-Item -Force "$cls\SPR2Analyzer.spr2\shell\open\command" | Out-Null
Set-ItemProperty "$cls\SPR2Analyzer.spr2\shell\open\command" -Name "(default)" -Value "`"$pyw`" -m spr2analyzer `"%1`""
Write-Host "Linked .spr2 files to SPR2 Analyzer"

Write-Host ""
Write-Host "Done. Start SPR2 Analyzer from the Start menu or the desktop, or double-click a .spr2 file."
