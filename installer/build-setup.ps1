[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^\d{1,4}\.\d{1,4}\.\d{1,4}$')][string]$Version,
    [Parameter(Mandatory)][string]$Bundle,
    [Parameter(Mandatory)][string]$Icon,
    [Parameter(Mandatory)][string]$MakeNsis,
    [Parameter(Mandatory)][string]$OutputDirectory
)

$ErrorActionPreference = 'Stop'
$Bundle = (Resolve-Path -LiteralPath $Bundle).Path
$Icon = (Resolve-Path -LiteralPath $Icon).Path
$MakeNsis = (Resolve-Path -LiteralPath $MakeNsis).Path
$embeddedVersion = Join-Path $Bundle '_internal/CueToCut.version'
if (!(Test-Path -LiteralPath (Join-Path $Bundle 'CueToCut.exe') -PathType Leaf) -or
    !(Test-Path -LiteralPath $embeddedVersion -PathType Leaf) -or
    (Get-Content -LiteralPath $embeddedVersion -Raw).Trim() -ne $Version) {
    throw 'The Windows bundle does not match the installer version.'
}

$output = (New-Item -ItemType Directory -Path $OutputDirectory -Force).FullName
$artifact = Join-Path $output "CueToCut-Setup-$Version-x64.exe"
$manifest = Join-Path $output ('.' + [IO.Path]::GetRandomFileName() + '.nsh')

function Get-InstallRelativePath([string]$FilePath) {
    return $FilePath.Substring($Bundle.Length + 1).Replace('$', '$$')
}

try {
    $commands = @(
        Get-ChildItem -LiteralPath $Bundle -Recurse -File | ForEach-Object {
            '    Delete "$INSTDIR\{0}"' -f (Get-InstallRelativePath $_.FullName)
        }
        Get-ChildItem -LiteralPath $Bundle -Recurse -Directory | Sort-Object { $_.FullName.Length } -Descending |
            ForEach-Object { '    RMDir "$INSTDIR\{0}"' -f (Get-InstallRelativePath $_.FullName) }
    )
    [IO.File]::WriteAllLines($manifest, [string[]]$commands, [Text.UTF8Encoding]::new($true))
    & $MakeNsis '/V2' '/WX' "/DAPP_VERSION=$Version" "/DAPP_ICON=$Icon" "/DAPP_BUNDLE=$Bundle" `
        "/DUNINSTALL_FILES=$manifest" "/DSETUP_EXE=$artifact" (Join-Path $PSScriptRoot 'CueToCut.nsi')
    if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $artifact -PathType Leaf)) {
        throw 'The Windows installer could not be built.'
    }
} finally {
    if (Test-Path -LiteralPath $manifest -PathType Leaf) { Remove-Item -LiteralPath $manifest }
}

$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $artifact).Hash.ToLowerInvariant()
Set-Content -LiteralPath "$artifact.sha256" -Encoding ascii -Value "$hash  $([IO.Path]::GetFileName($artifact))"
Write-Output $artifact
