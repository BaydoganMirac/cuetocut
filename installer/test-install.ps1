[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Installer,
    [string]$ExpectedBundle,
    [string]$PreviousInstaller,
    [string]$WorkDirectory = $env:CUETOCUT_BUILD_DIRECTORY
)

$ErrorActionPreference = 'Stop'
$Installer = (Resolve-Path -LiteralPath $Installer).Path
if ($ExpectedBundle) { $ExpectedBundle = (Resolve-Path -LiteralPath $ExpectedBundle).Path }
if ($PreviousInstaller) { $PreviousInstaller = (Resolve-Path -LiteralPath $PreviousInstaller).Path }
$registryKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\CueToCut'
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'CueToCut.lnk'
if ((Test-Path -LiteralPath $registryKey) -or (Test-Path -LiteralPath $shortcut)) {
    throw 'Use a Windows account without an existing CueToCut installation for this test.'
}

if (!$WorkDirectory) { $WorkDirectory = Join-Path $env:LOCALAPPDATA 'CueToCutBuild/windows-x64' }
$scratch = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath((Join-Path $WorkDirectory 'install-test'))
if ((Test-Path -LiteralPath $scratch) -and (Get-ChildItem -LiteralPath $scratch -Force | Select-Object -First 1)) {
    throw 'The CueToCut installation test directory must be empty.'
}
New-Item -ItemType Directory -Path $scratch -Force | Out-Null
$app = Join-Path $scratch 'CueToCut.exe'
$uninstaller = Join-Path $scratch 'Uninstall.exe'
$keep = Join-Path $scratch 'keep.txt'
$sentinel = 'Test file outside the installer manifest.'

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
    }
    Run-Checked $Installer @('/S', "/D=$scratch")
    if ($PreviousInstaller -and (!(Test-Path -LiteralPath $keep) -or (Get-Content -LiteralPath $keep) -ne $sentinel)) {
        throw 'The upgrade changed a file outside the installer manifest.'
    }
    if (-not (Test-Path -LiteralPath $app) -or -not (Test-Path -LiteralPath $shortcut)) {
        throw 'The application or Start Menu shortcut was not installed.'
    }
    $installation = Get-ItemProperty -LiteralPath $registryKey
    if ($installation.InstallLocation -ne $scratch -or $installation.UninstallString -ne ('"{0}"' -f $uninstaller)) {
        throw 'The Windows uninstall entry does not point to this test installation.'
    }
    $version = (Get-Content -LiteralPath (Join-Path $scratch '_internal/CueToCut.version') -Raw).Trim()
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
    Set-Content -LiteralPath $keep -Value $sentinel
}
finally {
    if (Test-Path -LiteralPath $uninstaller) {
        Run-Checked $uninstaller @('/S')
        for ($attempt = 0; $attempt -lt 100 -and ((Test-Path -LiteralPath $registryKey) -or
                (Test-Path -LiteralPath $uninstaller)); $attempt++) {
            Start-Sleep -Milliseconds 100
        }
    }
}

if ((Test-Path -LiteralPath $registryKey) -or (Test-Path -LiteralPath $shortcut) -or
    (Test-Path -LiteralPath $app) -or (Test-Path -LiteralPath $uninstaller)) {
    throw 'The uninstaller left an application file, registry entry, or shortcut.'
}
if (!(Test-Path -LiteralPath $keep) -or (Get-Content -LiteralPath $keep) -ne $sentinel) {
    throw 'The uninstaller changed a file it did not install.'
}
Remove-Item -LiteralPath $keep
if (!(Get-ChildItem -LiteralPath $scratch -Force | Select-Object -First 1)) { Remove-Item -LiteralPath $scratch }
Write-Output 'Installation, standalone startup, DPAPI and uninstallation passed.'
