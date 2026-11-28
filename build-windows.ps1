[CmdletBinding()]
param(
    [ValidatePattern('^\d{1,4}\.\d{1,4}\.\d{1,4}$')]
    [string]$Version = '0.1.0',
    [string]$MakeNsis,
    [string]$OutputDirectory = (Join-Path $PSScriptRoot 'dist')
)

$ErrorActionPreference = 'Stop'
if (-not $IsWindows -and $env:OS -ne 'Windows_NT') { throw 'Windows is required to build this installer.' }
if (-not $MakeNsis) { $MakeNsis = (Get-Command makensis.exe -ErrorAction Stop).Source }
$MakeNsis = (Resolve-Path -LiteralPath $MakeNsis).Path
$platform = & python -c 'import platform; print(platform.machine())'
if ($LASTEXITCODE -ne 0 -or $platform -notin @('AMD64', 'x86_64')) { throw 'Use 64-bit x86 Python to build this installer.' }

$work = (New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot ('build/' + [guid]::NewGuid().ToString('N'))) -Force).FullName
$output = (New-Item -ItemType Directory -Path $OutputDirectory -Force).FullName
$icon = Join-Path $work 'CueToCut.ico'
$dist = Join-Path $work 'dist'
$bundle = Join-Path $dist 'CueToCut'
$installer = Join-Path $output "CueToCut-Setup-$Version-x64.exe"
$uninstallFiles = Join-Path $work 'uninstall-files.nsh'

& python -B (Join-Path $PSScriptRoot 'installer/create-icon.py') $icon
if ($LASTEXITCODE -ne 0) { throw 'The app icon could not be built.' }
& python -m PyInstaller --noconfirm --onedir --windowed --noupx --name CueToCut --icon $icon `
    --distpath $dist --workpath (Join-Path $work 'pyinstaller') --specpath $work `
    (Join-Path $PSScriptRoot 'cuetocut_client.py')
if ($LASTEXITCODE -ne 0) { throw 'The Windows application could not be built.' }

$runtime = & python -c 'from pathlib import Path; import sys; print(Path(sys.base_prefix))'
if ($LASTEXITCODE -ne 0) { throw 'The Python runtime path could not be resolved.' }
$licenses = (New-Item -ItemType Directory -Path (Join-Path $bundle 'Licenses')).FullName
Copy-Item -LiteralPath (Join-Path $runtime 'LICENSE.txt') -Destination (Join-Path $licenses 'Python.txt')
$tkLicense = Get-ChildItem -Path (Join-Path $runtime 'tcl/tk*/license.terms') -File | Select-Object -First 1
if ($tkLicense) { Copy-Item -LiteralPath $tkLicense.FullName -Destination (Join-Path $licenses 'Tcl-Tk.txt') }
$pyInstallerLicense = & python -c 'from importlib.metadata import distribution; d=distribution("pyinstaller"); print(d.locate_file(next(f for f in d.files if f.name=="COPYING.txt")))'
if ($LASTEXITCODE -ne 0) { throw 'The PyInstaller license path could not be resolved.' }
Copy-Item -LiteralPath $pyInstallerLicense -Destination (Join-Path $licenses 'PyInstaller.txt')

function Get-InstallRelativePath([string]$FilePath) {
    return $FilePath.Substring($bundle.Length + 1).Replace('$', '$$')
}

$commands = @(
    Get-ChildItem -LiteralPath $bundle -Recurse -File | ForEach-Object { '    Delete "$INSTDIR\{0}"' -f (Get-InstallRelativePath $_.FullName) }
    Get-ChildItem -LiteralPath $bundle -Recurse -Directory | Sort-Object { $_.FullName.Length } -Descending |
        ForEach-Object { '    RMDir "$INSTDIR\{0}"' -f (Get-InstallRelativePath $_.FullName) }
)
[System.IO.File]::WriteAllLines($uninstallFiles, [string[]]$commands, [System.Text.UTF8Encoding]::new($true))

& $MakeNsis '/V2' '/WX' "/DAPP_VERSION=$Version" "/DAPP_ICON=$icon" "/DAPP_BUNDLE=$bundle" `
    "/DUNINSTALL_FILES=$uninstallFiles" "/DSETUP_EXE=$installer" (Join-Path $PSScriptRoot 'installer/CueToCut.nsi')
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $installer -PathType Leaf)) { throw 'The Windows installer could not be built.' }

$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $installer).Hash.ToLowerInvariant()
Set-Content -LiteralPath "$installer.sha256" -Encoding ascii -Value "$hash  $([System.IO.Path]::GetFileName($installer))"
Write-Output $installer
