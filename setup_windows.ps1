# Inventory Autopilot setup for Windows. Run in PowerShell from this folder:
#   powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
Write-Host "1/4 Python libraries"
$py = (Get-Command python -ErrorAction SilentlyContinue)
if (-not $py) { Write-Host "Python not found. Install Python 3.11 from python.org (tick 'Add to PATH'), then run this again."; exit 1 }
python -m pip install --user -r requirements.txt
Write-Host "2/4 Login file"
if (-not (Test-Path ".env.local")) { Copy-Item ".env.local.example" ".env.local"; Write-Host "   Created .env.local - open it and fill the staging email and password." }
Write-Host "3/4 Claude Code skill"
$skillDir = Join-Path $env:USERPROFILE ".claude\skills\inventory-autopilot"
New-Item -ItemType Directory -Force $skillDir | Out-Null
$text = Get-Content -Raw -Encoding UTF8 "skill\inventory-autopilot\SKILL.md"
$text = $text.Replace("{{ENGINE_DIR}}", $root.Replace("\", "/"))
[System.IO.File]::WriteAllText((Join-Path $skillDir "SKILL.md"), $text, (New-Object System.Text.UTF8Encoding $false))
Write-Host "   Installed: in Claude Code type /inventory-autopilot"
Write-Host "4/4 Health check"
python engine\doctor.py
