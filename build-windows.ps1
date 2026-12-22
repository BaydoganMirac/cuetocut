[CmdletBinding()]
param(
    [ValidatePattern('^\d{1,4}\.\d{1,4}\.\d{1,4}$')]
    [string]$Version = '0.1.0',
    [string]$MakeNsis,
    [switch]$Portable,
    [switch]$Both,
    [switch]$SignedRelease,
    [string]$PublisherThumbprint,
    [string]$TimestampUrl,
    [string]$SignTool,
    [string]$WorkDirectory = $env:CUETOCUT_BUILD_DIRECTORY,
    [string]$OutputDirectory
)

$ErrorActionPreference = 'Stop'
if (-not $IsWindows -and $env:OS -ne 'Windows_NT') { throw 'Windows is required to build this installer.' }
if ($Portable -and $Both) { throw 'Choose either -Portable or -Both.' }
$signing = $null
if ($SignedRelease) {
    . (Join-Path $PSScriptRoot 'installer/signing.ps1')
    $signing = Get-CueToCutSigningProfile -Thumbprint $PublisherThumbprint -TimestampUrl $TimestampUrl -SignTool $SignTool
} elseif ($PublisherThumbprint -or $TimestampUrl -or $SignTool) {
    throw 'Use -SignedRelease when passing signing arguments.'
} else {
    Write-Warning 'Unsigned preview. Do not distribute as a signed release.'
}
if (-not $Portable) {
    if (-not $MakeNsis) { $MakeNsis = (Get-Command makensis.exe -ErrorAction Stop).Source }
    $MakeNsis = (Resolve-Path -LiteralPath $MakeNsis).Path
}
$platform = & python -c 'import platform; print(platform.machine())'
if ($LASTEXITCODE -ne 0 -or $platform -notin @('AMD64', 'x86_64')) { throw 'Use 64-bit x86 Python to build this installer.' }

$defaultWork = Join-Path $env:LOCALAPPDATA 'CueToCutBuild/windows-x64'
if (!$OutputDirectory) {
    $OutputDirectory = if ($WorkDirectory) { Join-Path $WorkDirectory 'artifacts' } else { Join-Path $PSScriptRoot 'dist' }
}
if (!$WorkDirectory) { $WorkDirectory = $defaultWork }
$work = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($WorkDirectory)
$output = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDirectory)
$icon = Join-Path $work 'CueToCut.ico'
$dist = Join-Path $work 'dist'
$bundle = Join-Path $dist 'CueToCut'
$staging = Join-Path $work 'packages'
$comparison = [StringComparison]::OrdinalIgnoreCase
foreach ($internal in @($bundle, $staging, (Join-Path $work 'pyinstaller'), (Join-Path $work 'cache'))) {
    if ($output.Equals($internal, $comparison) -or $output.StartsWith($internal + '\', $comparison)) {
        throw 'Choose an output directory outside the build cache, bundle and staging directories.'
    }
}

# These allowances cover the frozen app, both archives and the packagers' temporary files.
$required = @{}
foreach ($location in @(@{Path=$work; Bytes=160MB}, @{Path=$output; Bytes=64MB},
                          @{Path=[IO.Path]::GetTempPath(); Bytes=32MB})) {
    $root = [IO.Path]::GetPathRoot($location.Path)
    $required[$root] += $location.Bytes
}
foreach ($root in $required.Keys) {
    $free = [IO.DriveInfo]::new($root).AvailableFreeSpace
    Write-Verbose ('{0} {1:N0} MiB available, {2:N0} MiB needed' -f $root, ($free / 1MB), ($required[$root] / 1MB))
    if ($free -lt $required[$root]) {
        throw ('{0} needs {1:N0} MiB free for the build. Choose a roomier work and output directory.' -f $root, ($required[$root] / 1MB))
    }
}

New-Item -ItemType Directory -Path $work -Force | Out-Null
$lockPath = Join-Path $work 'build.lock'
try { $lock = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None') }
catch [IO.IOException] { throw "The Windows build workspace is busy or the lock could not be opened: $work" }
$previousCache = $env:PYINSTALLER_CONFIG_DIR
$stageReady = $false
$artifacts = @()
if (!$Portable) { $artifacts += "CueToCut-Setup-$Version-x64.exe" }
if ($Portable -or $Both) { $artifacts += "CueToCut-Portable-$Version-x64.zip" }
try {
    $marker = Join-Path $work '.cuetocut-windows-build'
    if (!(Test-Path -LiteralPath $marker)) {
        if ((Test-Path -LiteralPath $bundle) -or (Test-Path -LiteralPath $staging)) {
            throw 'The chosen workspace already contains data. Choose an unused CueToCut build directory.'
        }
        Set-Content -LiteralPath $marker -Encoding ascii -Value 'CueToCut Windows x64'
    }
    New-Item -ItemType Directory -Path $output,$staging -Force | Out-Null
    $stageReady = $true
    $env:PYINSTALLER_CONFIG_DIR = Join-Path $work 'cache'
    $versionFile = Join-Path $work 'CueToCut.version'
    if (!(Test-Path -LiteralPath $versionFile) -or (Get-Content -LiteralPath $versionFile -Raw).Trim() -ne $Version) {
        Set-Content -LiteralPath $versionFile -Encoding ascii -Value $Version
    }

    & python -B (Join-Path $PSScriptRoot 'installer/create-icon.py') $icon
    if ($LASTEXITCODE -ne 0) { throw 'The app icon could not be built.' }
    $repo = $PSScriptRoot
    $engineData = @(
        foreach ($name in @('__init__.py', 'archive_stream.py', 'config.py', 'preferences.py', 'readiness.py', 'storage.py')) {
            "--add-data=$(Join-Path $repo "cuetocut/$name");engine/cuetocut"
        }
        foreach ($module in Get-ChildItem -LiteralPath (Join-Path $repo 'cuetocut/engine') -File -Filter '*.py') {
            "--add-data=$($module.FullName);engine/cuetocut/engine"
        }
        "--add-data=$(Join-Path $repo 'cuetocut/engine/voice.ps1');engine/cuetocut/engine"
        "--add-data=$(Join-Path $repo 'cuetocut/engine/assets/hyperframes');engine/cuetocut/engine/assets/hyperframes"
        foreach ($file in @("package.json", "package-lock.json", "run.cjs", "src/index.jsx", "overlay.cjs", "src/overlay.jsx")) {
            $sub = if ($file.StartsWith("src/")) { "/src" } else { "" }
            "--add-data=$(Join-Path $repo "cuetocut/engine/assets/remotion/$file");engine/cuetocut/engine/assets/remotion$sub"
        }
        "--add-data=$(Join-Path $repo 'cuetocut/engine/assets/cuetocut-director/SKILL.md');engine/cuetocut/engine/assets/cuetocut-director"
        "--add-data=$(Join-Path $repo 'cuetocut/engine/assets/skills');engine/cuetocut/engine/assets/skills"
        "--add-data=$(Join-Path $repo 'cuetocut/engine/assets/shore.ogg');engine/cuetocut/engine/assets"
        "--add-data=$(Join-Path $repo 'cuetocut/engine/assets/music-calm.ogg');engine/cuetocut/engine/assets"
        "--add-data=$(Join-Path $repo 'cuetocut/engine/assets/music-reveal.ogg');engine/cuetocut/engine/assets"
        foreach ($style in Get-ChildItem -LiteralPath (Join-Path $repo 'frontend/assets/styles') -File -Filter '*.webp') {
            "--add-data=$($style.FullName);engine/frontend/assets/styles"
        }
        foreach ($name in @('production_runner.py', 'cuetocut_client.py', 'comfy_models.py', 'ffmpeg_tools.py',
                             'python_runtime.py', 'setup_download.py', 'local_storage.py', 'storage_move.py', 'archives.py',
                             'requirements-core.txt', 'requirements-engine.txt')) {
            "--add-data=$(Join-Path $PSScriptRoot $name);engine/client"
        }
    )
    & python -m PyInstaller --noconfirm --onedir --windowed --noupx --name CueToCut --icon $icon `
        "--add-data=$versionFile;." "--add-data=$(Join-Path $PSScriptRoot 'style-previews');style-previews" --paths $repo `
        --distpath $dist --workpath (Join-Path $work 'pyinstaller') --specpath $work @engineData `
        (Join-Path $PSScriptRoot 'cuetocut_client.py')
    if ($LASTEXITCODE -ne 0) { throw 'The Windows application could not be built.' }

    if ($signing) {
        Set-CueToCutSignature -File (Join-Path $bundle 'CueToCut.exe') -Signing $signing
    }
    $runtime = & python -c 'from pathlib import Path; import sys; print(Path(sys.base_prefix))'
    if ($LASTEXITCODE -ne 0) { throw 'The Python runtime path could not be resolved.' }
    $licenses = (New-Item -ItemType Directory -Path (Join-Path $bundle 'Licenses')).FullName
    Copy-Item -LiteralPath (Join-Path $runtime 'LICENSE.txt') -Destination (Join-Path $licenses 'Python.txt')
    $tkLicense = Get-ChildItem -Path (Join-Path $runtime 'tcl/tk*/license.terms') -File | Select-Object -First 1
    if ($tkLicense) { Copy-Item -LiteralPath $tkLicense.FullName -Destination (Join-Path $licenses 'Tcl-Tk.txt') }
    $pyInstallerLicense = & python -c 'from importlib.metadata import distribution; d=distribution("pyinstaller"); print(d.locate_file(next(f for f in d.files if f.name=="COPYING.txt")))'
    if ($LASTEXITCODE -ne 0) { throw 'The PyInstaller license path could not be resolved.' }
    Copy-Item -LiteralPath $pyInstallerLicense -Destination (Join-Path $licenses 'PyInstaller.txt')
    $websocketsLicense = & python -c 'from importlib.metadata import distribution; d=distribution("websockets"); print(d.locate_file(next(f for f in d.files if f.name=="LICENSE")))'
    if ($LASTEXITCODE -ne 0) { throw 'The WebSocket license path could not be resolved.' }
    Copy-Item -LiteralPath $websocketsLicense -Destination (Join-Path $licenses 'WebSockets.txt')

    if (!$Portable) {
        & (Join-Path $PSScriptRoot 'installer/build-setup.ps1') -Version $Version -Bundle $bundle -Icon $icon `
            -MakeNsis $MakeNsis -OutputDirectory $staging -Signing $signing | Out-Null
    }

    if ($Portable -or $Both) {
        $name = "CueToCut-Portable-$Version-x64.zip"
        $artifact = Join-Path $staging $name
        Compress-Archive -LiteralPath $bundle -DestinationPath $artifact -CompressionLevel Optimal -Force
        $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $artifact).Hash.ToLowerInvariant()
        Set-Content -LiteralPath "$artifact.sha256" -Encoding ascii -Value "$hash  $name"
    }
    foreach ($name in $artifacts) {
        Move-Item -LiteralPath (Join-Path $staging $name) -Destination (Join-Path $output $name) -Force
        Move-Item -LiteralPath (Join-Path $staging "$name.sha256") -Destination (Join-Path $output "$name.sha256") -Force
        Write-Output (Join-Path $output $name)
    }
} finally {
    try {
        if ($stageReady) {
            foreach ($name in $artifacts) {
                foreach ($file in @($name, "$name.sha256")) {
                    $path = Join-Path $staging $file
                    if (Test-Path -LiteralPath $path -PathType Leaf) { Remove-Item -LiteralPath $path }
                }
            }
        }
    } finally {
        $env:PYINSTALLER_CONFIG_DIR = $previousCache
        $lock.Dispose()
    }
}
