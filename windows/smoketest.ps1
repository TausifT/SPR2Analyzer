# Smoke test of a built exe the way a user runs it: from a copy of the release zip, with a clean PATH
# (no Python / conda folders), so missing DLLs show up.  Usage:
#   powershell -ExecutionPolicy Bypass -File windows\smoketest.ps1 <file.spr2> [<zip>]
param([Parameter(Mandatory=$true)][string]$Spr2, [string]$Zip)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
if (-not $Zip) { $Zip = (Get-ChildItem (Join-Path $root "dist") -Filter "SPR2Analyzer-*-win64.zip" | Sort-Object LastWriteTime | Select-Object -Last 1).FullName }
$tmp = Join-Path $env:TEMP ("spr2_smoke_" + [guid]::NewGuid().ToString("N").Substring(0, 8))
Expand-Archive $Zip $tmp
$exe = Get-ChildItem $tmp -Recurse -Filter "SPR2 Analyzer.exe" | Select-Object -First 1
$out = Join-Path $tmp "out"
$psi = New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName = $exe.FullName
$psi.Arguments = "--selftest `"$((Resolve-Path $Spr2).Path)`" `"$out`""
$psi.UseShellExecute = $false
$psi.EnvironmentVariables["PATH"] = "$env:SystemRoot\System32;$env:SystemRoot"
foreach ($k in "PYTHONPATH", "PYTHONHOME", "CONDA_PREFIX", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH") {
    if ($psi.EnvironmentVariables.ContainsKey($k)) { $psi.EnvironmentVariables.Remove($k) }
}
$p = [System.Diagnostics.Process]::Start($psi)
$p.WaitForExit()
if (Test-Path "$out\selftest.log") { Get-Content "$out\selftest.log" -Encoding utf8 } else { Write-Host "No selftest.log: the exe did not start." }
Write-Host "Exit code: $($p.ExitCode)   (copy in $tmp)"
exit $p.ExitCode
