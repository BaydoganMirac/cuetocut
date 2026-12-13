[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Installer,
    [string]$ExpectedBundle,
    [ValidatePattern('^[A-Fa-f0-9]{40}$')][string]$PublisherThumbprint,
    [string]$PreviousInstaller,
    [string]$WorkDirectory = $env:CUETOCUT_BUILD_DIRECTORY,
    [switch]$VerifyStartup,
    [switch]$VerifyRetiredRuntime
)

$ErrorActionPreference = 'Stop'
$Installer = (Resolve-Path -LiteralPath $Installer).Path
if ($PublisherThumbprint) {
    . (Join-Path $PSScriptRoot 'signing.ps1')
    Assert-CueToCutSignature -File $Installer -Thumbprint $PublisherThumbprint
}
if ($ExpectedBundle) { $ExpectedBundle = (Resolve-Path -LiteralPath $ExpectedBundle).Path }
if ($PreviousInstaller) { $PreviousInstaller = (Resolve-Path -LiteralPath $PreviousInstaller).Path }
if ($VerifyRetiredRuntime -and !$PreviousInstaller) { throw 'Provide the published 0.2.75 installer for the retired runtime test.' }
$registryKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\CueToCut'
$startupSubkey = 'Software\Microsoft\Windows\CurrentVersion\Run'
$startupKey = "HKCU:\$startupSubkey"
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'CueToCut.lnk'
function Get-CueToCutStartup {
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($startupSubkey)
    if ($key) {
        try { $key.GetValue('CueToCut') }
        finally { $key.Dispose() }
    }
}
if ((Test-Path -LiteralPath $registryKey) -or (Test-Path -LiteralPath $shortcut) -or
    ($null -ne (Get-CueToCutStartup))) {
    throw 'Use a Windows account without an existing CueToCut installation for this test.'
}

if (!$WorkDirectory) { $WorkDirectory = Join-Path $env:LOCALAPPDATA 'CueToCutBuild/windows-x64' }
$scratch = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath((Join-Path $WorkDirectory 'install-test'))
if ((Test-Path -LiteralPath $scratch) -and (Get-ChildItem -LiteralPath $scratch -Force | Select-Object -First 1)) {
    throw 'The CueToCut installation test directory must be empty.'
}
New-Item -ItemType Directory -Path $scratch -Force | Out-Null
$app = Join-Path $scratch 'CueToCut.exe'
$installedVersion = Join-Path $scratch '_internal/CueToCut.version'
$testStartup = '"{0}" --sign-in' -f $app
$uninstaller = Join-Path $scratch 'Uninstall.exe'
$keep = Join-Path $scratch 'keep.txt'
$sentinel = 'Test file outside the installer manifest.'
$retired = @()
if ($VerifyRetiredRuntime) {
    $retired = @('api-ms-win-crt-private-l1-1-0.dll', 'libtommath.dll', 'tcl90.dll', 'tcl9tk90.dll') | ForEach-Object {
        Join-Path $scratch "_internal/$_"
    }
}
$startupLeft = $false
$startupAdded = $false

function Run-Checked([string]$Executable, [string[]]$Options) {
    $process = Start-Process -FilePath $Executable -ArgumentList $Options -WindowStyle Hidden -PassThru
    if (-not $process.WaitForExit(45000)) {
        Stop-Process -Id $process.Id
        throw "$Executable did not finish within 45 seconds."
    }
    if ($process.ExitCode -ne 0) { throw "$Executable exited with code $($process.ExitCode)." }
}

try {
    if ($PreviousInstaller) {
        Run-Checked $PreviousInstaller @('/S', "/D=$scratch")
        Set-Content -LiteralPath $keep -Value $sentinel
    } else {
        Run-Checked $Installer @('/S', "/D=$scratch")
    }
    $priorHash = (Get-FileHash -LiteralPath $app -Algorithm SHA256).Hash
    $priorVersion = (Get-ItemProperty -LiteralPath $registryKey).DisplayVersion
    $checkEngine = $PreviousInstaller -and $priorVersion -eq '0.2.96'
    if ($checkEngine) {
        $oldEngine = Join-Path $scratch '_internal/engine'
        $oldPackages = 'sahnevi', 'yerel-masal-pilot' | ForEach-Object { Join-Path $oldEngine $_ }
        $retired = @(Get-ChildItem -LiteralPath $oldPackages -Recurse -File -Force).FullName
        if ($retired.Count -ne 45) { throw 'Unexpected 0.2.96 engine contents.' }
    }
    if ($VerifyRetiredRuntime) {
        if ($priorVersion -ne '0.2.75') { throw 'The retired runtime test requires 0.2.75 as its starting version.' }
        foreach ($path in $retired) {
            if (!(Test-Path -LiteralPath $path -PathType Leaf)) { throw "The previous package is missing this file: $path" }
        }
    }
    foreach ($lockedPath in @($app, $installedVersion)) {
        $locked = [IO.File]::Open($lockedPath, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::None)
        try {
            $blocked = Start-Process -FilePath $Installer -ArgumentList @('/S', "/D=$scratch") -WindowStyle Hidden -PassThru
            if (-not $blocked.WaitForExit(45000)) {
                Stop-Process -Id $blocked.Id
                throw "The installer did not stop while this file was in use: $lockedPath"
            }
            $blockedCode = $blocked.ExitCode
        }
        finally {
            $locked.Dispose()
        }
        if ((Get-FileHash -LiteralPath $app -Algorithm SHA256).Hash -ne $priorHash -or
            (Get-ItemProperty -LiteralPath $registryKey).DisplayVersion -ne $priorVersion -or
            (Get-Content -LiteralPath $installedVersion -Raw).Trim() -ne $priorVersion) {
            throw "The installer changed the application with exit code $blockedCode while this file was in use: $lockedPath"
        }
        if ($blockedCode -ne 32) { throw "The installer reported exit code $blockedCode while this file was in use: $lockedPath" }
    }
    if ($PreviousInstaller) { Run-Checked $Installer @('/S', "/D=$scratch") }
    if ($PublisherThumbprint) { Assert-CueToCutSignature -File $app -Thumbprint $PublisherThumbprint }
    foreach ($path in $retired) {
        if (Test-Path -LiteralPath $path) { throw "The upgrade left a retired runtime file: $path" }
    }
    if ($checkEngine -and ($oldPackages | Where-Object { Test-Path -LiteralPath $_ })) {
        throw 'The upgrade left an empty engine directory.'
    }
    if ($PreviousInstaller -and (!(Test-Path -LiteralPath $keep) -or (Get-Content -LiteralPath $keep) -ne $sentinel)) {
        throw 'The upgrade changed a file outside the installer manifest.'
    }
    if (-not (Test-Path -LiteralPath $app) -or -not (Test-Path -LiteralPath $shortcut)) {
        throw 'The application or Start Menu shortcut was not installed.'
    }
    if ($null -ne (Get-CueToCutStartup)) {
        throw 'Installation must leave Windows startup off until the user enables it.'
    }
    $installation = Get-ItemProperty -LiteralPath $registryKey
    if ($installation.InstallLocation -ne $scratch -or $installation.UninstallString -ne ('"{0}"' -f $uninstaller)) {
        throw 'The Windows uninstall entry does not point to this test installation.'
    }
    $version = (Get-Content -LiteralPath $installedVersion -Raw).Trim()
    if ($installation.DisplayVersion -ne $version -or (Get-Item -LiteralPath $Installer).VersionInfo.FileVersion -ne "$version.0") {
        throw 'The bundle, installer and Windows uninstall entry must report the same version.'
    }
    $shell = New-Object -ComObject WScript.Shell
    if ($shell.CreateShortcut($shortcut).TargetPath -ne $app) { throw 'The Start Menu shortcut points elsewhere.' }
    if ($ExpectedBundle) {
        foreach ($file in Get-ChildItem -LiteralPath $ExpectedBundle -Recurse -File) {
            $installedFile = Join-Path $scratch $file.FullName.Substring($ExpectedBundle.Length + 1)
            if ((Get-FileHash -LiteralPath $installedFile -Algorithm SHA256).Hash -ne
                (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash) {
                throw "The installed file does not match the release: $installedFile"
            }
        }
    }

    $savedPath = $env:Path
    $savedPythonPath = $env:PYTHONPATH
    try {
        $env:Path = Join-Path $env:SystemRoot 'System32'
        $env:PYTHONPATH = $null
        Run-Checked $app @('--self-test')
    }
    finally {
        $env:Path = $savedPath
        $env:PYTHONPATH = $savedPythonPath
    }
    if ($PreviousInstaller) {
        $newHash = (Get-FileHash -LiteralPath $app -Algorithm SHA256).Hash
        Run-Checked $PreviousInstaller @('/S', "/D=$scratch")
        if ((Get-ItemProperty -LiteralPath $registryKey).DisplayVersion -ne $priorVersion -or
            (Get-FileHash -LiteralPath $app -Algorithm SHA256).Hash -ne $priorHash -or
            (Get-Content -LiteralPath $keep) -ne $sentinel) {
            throw 'Rolling back did not restore the previous version and preserve the user file.'
        }
        Run-Checked $app @('--self-test')
        if ($VerifyRetiredRuntime -or $checkEngine) {
            Set-Content -LiteralPath $retired[-1] -Value $sentinel
        }
        Run-Checked $Installer @('/S', "/D=$scratch")
        if ((Get-ItemProperty -LiteralPath $registryKey).DisplayVersion -ne $version -or
            (Get-FileHash -LiteralPath $app -Algorithm SHA256).Hash -ne $newHash -or
            (Get-Content -LiteralPath $keep) -ne $sentinel) {
            throw 'Reinstalling the new version did not restore its executable and preserve the user file.'
        }
        Run-Checked $app @('--self-test')
    }
    Set-Content -LiteralPath $keep -Value $sentinel
    if ($VerifyStartup) {
        if (!(Test-Path -LiteralPath $startupKey)) { New-Item -Path $startupKey | Out-Null }
        New-ItemProperty -LiteralPath $startupKey -Name CueToCut -Value $testStartup -PropertyType String | Out-Null
        $startupAdded = $true
    }
}
finally {
    try {
        if (Test-Path -LiteralPath $uninstaller) {
            Run-Checked $uninstaller @('/S')
            for ($attempt = 0; $attempt -lt 100 -and ((Test-Path -LiteralPath $registryKey) -or
                    (Test-Path -LiteralPath $uninstaller)); $attempt++) {
                Start-Sleep -Milliseconds 100
            }
        }
    }
    finally {
        $startupLeft = $startupAdded -and (Get-CueToCutStartup) -eq $testStartup
        if ($startupLeft) { Remove-ItemProperty -LiteralPath $startupKey -Name CueToCut }
    }
}

if ($startupLeft) { throw 'The uninstaller left the startup entry for this test installation.' }
if ((Test-Path -LiteralPath $registryKey) -or (Test-Path -LiteralPath $shortcut) -or
    (Test-Path -LiteralPath $app) -or (Test-Path -LiteralPath $uninstaller)) {
    throw 'The uninstaller left an application file, registry entry, or shortcut.'
}
if (!(Test-Path -LiteralPath $keep) -or (Get-Content -LiteralPath $keep) -ne $sentinel) {
    throw 'The uninstaller changed a file it did not install.'
}
if ($VerifyRetiredRuntime -or $checkEngine) {
    foreach ($path in $retired[0..($retired.Count - 2)]) {
        if (Test-Path -LiteralPath $path) { throw "A retired runtime file survived reinstall or uninstall: $path" }
    }
    if (!(Test-Path -LiteralPath $retired[-1]) -or (Get-Content -LiteralPath $retired[-1]) -ne $sentinel) {
        throw 'The installer or uninstaller changed a file that only shared the retired runtime filename.'
    }
    Remove-Item -LiteralPath $retired[-1]
    $runtime = Split-Path -Parent $retired[-1]
    while ($runtime -ne $scratch -and !(Get-ChildItem -LiteralPath $runtime -Force | Select-Object -First 1)) {
        [IO.Directory]::Delete($runtime)
        $runtime = Split-Path -Parent $runtime
    }
    Write-Output 'Published retired files removed, modified file preserved.'
}
Remove-Item -LiteralPath $keep
if (!(Get-ChildItem -LiteralPath $scratch -Force | Select-Object -First 1)) { Remove-Item -LiteralPath $scratch }
Write-Output 'Installation, standalone startup, DPAPI and uninstallation passed.'
if ($PreviousInstaller) { Write-Output 'Upgrade, in-use protection and rollback passed.' }
if ($VerifyStartup) { Write-Output 'Windows startup opt-in removal passed.' }
