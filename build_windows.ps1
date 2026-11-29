# Builds dist\FamilyFeudin\FamilyFeudin.exe plus dist\FamilyFeudin-Windows.zip (no Python needed on the target PC).
# Usage (PowerShell, from this folder):  .\build_windows.ps1
# One-folder (not --onefile) on purpose: --onefile unpacks DLLs into %TEMP%, which Windows
# code-integrity policies (Smart App Control / WDAC) block with "Bad Image ... 0xc0e90002".
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path .build-venv)) { python -m venv .build-venv }
.\.build-venv\Scripts\python -m pip install --quiet --upgrade pyinstaller pillow

.\.build-venv\Scripts\python -m unittest discover -s tests
if ($LASTEXITCODE -ne 0) { throw "Tests failed" }

.\.build-venv\Scripts\pyinstaller --noconfirm --clean --onedir --console `
    --name FamilyFeudin `
    --icon public\icon.png `
    --add-data "public;public" `
    --add-data "data\answer_key.json;data" `
    server.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$zip = "dist\FamilyFeudin-Windows.zip"
Compress-Archive -Path dist\FamilyFeudin -DestinationPath $zip -Force
Write-Host "`nBuilt: $(Resolve-Path dist\FamilyFeudin\FamilyFeudin.exe)"
Write-Host "Share: $(Resolve-Path $zip)"
