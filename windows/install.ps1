# SPR2 Analyzer installer (per-user, no admin rights needed).
#
# Standalone build (preferred): when a "SPR2 Analyzer" folder with "SPR2 Analyzer.exe" is next to this
# script (release zip) or in ..\dist (after windows\build.bat), it is copied to
# %LOCALAPPDATA%\Programs\SPR2Analyzer. No Python is needed on the PC.
#
# Python fallback: otherwise the source (spr2analyzer\) is copied and a private Python environment is
# set up in %LOCALAPPDATA%\SPR2Analyzer\venv by SPR2Analyzer.bat.
#
# Both add Start menu and desktop shortcuts, make .spr2 files open in the app and add an entry to
# Settings > Apps (current user only).
param([switch]$NoShortcuts,   # copy and set up only, leave shortcuts and file links alone
      [switch]$PythonOnly)    # ignore a standalone build and use the Python environment
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$dest = Join-Path $env:LOCALAPPDATA "Programs\SPR2Analyzer"
$venv = Join-Path $env:LOCALAPPDATA "SPR2Analyzer\venv"
$exeName = "SPR2 Analyzer.exe"

# where is the app?  (release zip: next to this script; repository: one folder up)
$src = $here
if (-not (Test-Path (Join-Path $src "spr2analyzer")) -and (Test-Path (Join-Path $here "..\spr2analyzer"))) {
    $src = (Resolve-Path (Join-Path $here "..")).Path
}
$built = $null
foreach ($cand in @((Join-Path $here "SPR2 Analyzer"), (Join-Path $src "dist\SPR2 Analyzer"))) {
    if (Test-Path (Join-Path $cand $exeName)) { $built = (Resolve-Path $cand).Path; break }
}
if ($PythonOnly) { $built = $null }

New-Item -ItemType Directory -Force $dest | Out-Null
$version = ""

if ($built) {
    # ---------------------------------------------------------------- standalone exe
    Write-Host "Installing the standalone SPR2 Analyzer to $dest"
    Get-Process -Name "SPR2 Analyzer" -ErrorAction SilentlyContinue | ForEach-Object {
        Write-Host "Closing the running SPR2 Analyzer ..."; $_.CloseMainWindow() | Out-Null; Start-Sleep 2
        if (-not $_.HasExited) { $_ | Stop-Process -Force }
    }
    # remove an older install (exe build or Python source) but keep nothing of the user's data here
    foreach ($old in "_internal", $exeName, "spr2analyzer", "windows", "docs", "SPR2Analyzer.bat", "requirements.txt") {
        $p = Join-Path $dest $old
        if (Test-Path $p) { Remove-Item $p -Recurse -Force }
    }
    Copy-Item (Join-Path $built "*") $dest -Recurse -Force
    foreach ($item in "README.md", "CHANGELOG.md", "Uninstall.bat") {
        foreach ($d in $here, $src, (Join-Path $src "windows")) {
            $p = Join-Path $d $item
            if (Test-Path $p) { Copy-Item $p $dest -Force; break }
        }
    }
    $target = Join-Path $dest $exeName
    $targs = ""
    $icon = "$target,0"
    $openCmd = "`"$target`" `"%1`""
    $version = (Get-Item $target).VersionInfo.ProductVersion
} else {
    # ---------------------------------------------------------------- Python fallback
    if (-not (Test-Path (Join-Path $src "spr2analyzer"))) {
        Write-Host "Neither a standalone build ('SPR2 Analyzer' folder) nor the spr2analyzer source was found next to this script."
        exit 1
    }
    Write-Host "Installing SPR2 Analyzer (Python version) to $dest"
    if ((Resolve-Path $src).Path -ne $dest) {
        foreach ($item in "spr2analyzer", "windows", "docs", "requirements.txt", "README.md", "CHANGELOG.md") {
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
    Copy-Item (Join-Path $dest "windows\Uninstall.bat") $dest -Force -ErrorAction SilentlyContinue
    $target = $pyw
    $targs = "-m spr2analyzer"
    $ico = Join-Path $dest "spr2analyzer\assets\icon.ico"
    $icon = if (Test-Path $ico) { "$ico,0" } else { "$pyw,0" }
    $openCmd = "`"$pyw`" -m spr2analyzer `"%1`""
    $m = Select-String -Path (Join-Path $dest "spr2analyzer\__init__.py") -Pattern '__version__ = "(.*)"' -ErrorAction SilentlyContinue
    if ($m) { $version = $m.Matches[0].Groups[1].Value }
}
if ($NoShortcuts) { Write-Host "Set up in $dest (no shortcuts)."; exit 0 }

# ---------------------------------------------------------------- shortcuts
$sh = New-Object -ComObject WScript.Shell
$targets = @(
    (Join-Path ([Environment]::GetFolderPath("Programs")) "SPR2 Analyzer.lnk"),
    (Join-Path ([Environment]::GetFolderPath("Desktop")) "SPR2 Analyzer.lnk")
)
foreach ($lnk in $targets) {
    $s = $sh.CreateShortcut($lnk)
    $s.TargetPath = $target
    $s.Arguments = $targs
    $s.WorkingDirectory = $dest
    $s.IconLocation = $icon
    $s.Description = "Open and analyse BioNavis .spr2 measurements"
    $s.Save()
    Write-Host "Shortcut: $lnk"
}

# ---------------------------------------------------------------- .spr2 files open in the app (current user)
$cls = "HKCU:\Software\Classes"
New-Item -Force "$cls\.spr2" | Out-Null
New-Item -Force "$cls\.spr2\OpenWithProgids" | Out-Null
New-ItemProperty -Force -Path "$cls\.spr2\OpenWithProgids" -Name "SPR2Analyzer.spr2" -Value "" -PropertyType String | Out-Null
$cur = (Get-ItemProperty "$cls\.spr2" -Name "(default)" -ErrorAction SilentlyContinue)."(default)"
if (-not $cur -or $cur -eq "SPR2Analyzer.spr2") {
    Set-ItemProperty "$cls\.spr2" -Name "(default)" -Value "SPR2Analyzer.spr2"
}
New-Item -Force "$cls\SPR2Analyzer.spr2\DefaultIcon" | Out-Null
Set-ItemProperty "$cls\SPR2Analyzer.spr2" -Name "(default)" -Value "BioNavis SPR2 measurement"
Set-ItemProperty "$cls\SPR2Analyzer.spr2\DefaultIcon" -Name "(default)" -Value $icon
New-Item -Force "$cls\SPR2Analyzer.spr2\shell\open\command" | Out-Null
Set-ItemProperty "$cls\SPR2Analyzer.spr2\shell\open\command" -Name "(default)" -Value $openCmd
if ($built) {   # "Open with" list
    $app = "$cls\Applications\$exeName"
    New-Item -Force "$app\shell\open\command" | Out-Null
    Set-ItemProperty "$app" -Name "FriendlyAppName" -Value "SPR2 Analyzer"
    Set-ItemProperty "$app\shell\open\command" -Name "(default)" -Value $openCmd
    New-Item -Force "$app\SupportedTypes" | Out-Null
    New-ItemProperty -Force -Path "$app\SupportedTypes" -Name ".spr2" -Value "" -PropertyType String | Out-Null
}
Write-Host "Linked .spr2 files to SPR2 Analyzer"

# ---------------------------------------------------------------- Settings > Apps entry
$un = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\SPR2Analyzer"
New-Item -Force $un | Out-Null
Set-ItemProperty $un -Name "DisplayName" -Value "SPR2 Analyzer"
Set-ItemProperty $un -Name "DisplayVersion" -Value $version
Set-ItemProperty $un -Name "Publisher" -Value "SPR2 Analyzer"
Set-ItemProperty $un -Name "InstallLocation" -Value $dest
Set-ItemProperty $un -Name "DisplayIcon" -Value $icon
Set-ItemProperty $un -Name "UninstallString" -Value "`"$(Join-Path $dest 'Uninstall.bat')`""
New-ItemProperty -Force -Path $un -Name "NoModify" -Value 1 -PropertyType DWord | Out-Null
New-ItemProperty -Force -Path $un -Name "NoRepair" -Value 1 -PropertyType DWord | Out-Null

# tell Explorer that file associations changed
try {
    Add-Type -Namespace Win32 -Name Shell -MemberDefinition '[DllImport("shell32.dll")] public static extern void SHChangeNotify(int e, int f, System.IntPtr a, System.IntPtr b);'
    [Win32.Shell]::SHChangeNotify(0x08000000, 0, [IntPtr]::Zero, [IntPtr]::Zero)
} catch { }

Write-Host ""
Write-Host "Done ($(if ($built) {'standalone'} else {'Python'}) version $version)."
Write-Host "Start SPR2 Analyzer from the Start menu or the desktop, or double-click a .spr2 file."
