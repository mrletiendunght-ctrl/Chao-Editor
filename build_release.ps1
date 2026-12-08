# Creates dist\Chao Editor.exe and dist\Chao-Editor-Setup.exe. Version comes from version.py.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$version = [regex]::Match((Get-Content version.py -Raw), 'VERSION = "([\d.]+)"').Groups[1].Value
if (-not $version) { throw 'VERSION not found in version.py' }
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw 'Inno Setup 6 is not installed' }
$work = Join-Path $env:TEMP 'chaoeditor_build'
python -m PyInstaller --noconfirm --noconsole --onefile --name "Chao Editor" --icon "$PSScriptRoot\logo.png" `
    --add-data "$PSScriptRoot\logo.png;." --hidden-import win32crypt --hidden-import win32print `
    --hidden-import win32com.client --distpath "$PSScriptRoot\dist" --workpath $work --specpath $work main.py
if ($LASTEXITCODE) { throw 'PyInstaller failed' }
& $iscc "/DAppVersion=$version" installer.iss
if ($LASTEXITCODE) { throw 'Inno Setup failed' }
Write-Host "Done. Create GitHub release with tag v$version and attach dist\Chao-Editor-Setup.exe"
