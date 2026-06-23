# Start the Image -> 3D Studio server (Windows).
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = "$Root\.venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    Write-Error "Virtual env missing. Run scripts\install.ps1 first."
}
Set-Location "$Root\server"
& $Python -m app.main
