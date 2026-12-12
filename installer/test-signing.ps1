# Offline tests of build guards. This script never signs, installs, or launches a package.
[CmdletBinding()]
param([string]$UnsignedPreview)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'signing.ps1')
foreach ($name in @('signing.ps1','build-setup.ps1','test-install.ps1','../build-windows.ps1')) {
    $issues = $null
    $null = [System.Management.Automation.Language.Parser]::ParseFile(
        (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot $name)).Path,[ref]$null,[ref]$issues)
    if ($issues) { throw $issues[0].Message }
}

$publisher = 'A' * 40
$valid = [pscustomobject]@{ Status='Valid'; SignerCertificate=@{Thumbprint=$publisher}; TimeStamperCertificate=@{} }
if (!(Test-CueToCutPublisher $valid $publisher)) { throw 'Expected the matching timestamped signer.' }
if (Test-CueToCutPublisher $valid ('B'*40)) { throw 'Accepted a different publisher.' }
$valid.TimeStamperCertificate = $null
if (Test-CueToCutPublisher $valid $publisher) { throw 'Accepted an absent timestamp.' }
$valid.TimeStamperCertificate = @{}
foreach ($status in @('NotSigned','UnknownError','HashMismatch','NotTrusted')) {
    $valid.Status = $status
    if (Test-CueToCutPublisher $valid $publisher) { throw "Accepted $status." }
}
foreach ($url in @('', 'file:///local','https://example:password@example.org')) {
    try { Get-CueToCutSigningProfile -Thumbprint $publisher -TimestampUrl $url }
    catch { if ($_.Exception.Message -like '*RFC 3161*') { continue }; throw }
    throw 'Invalid timestamp URL accepted.'
}
if ($UnsignedPreview) {
    if ((Get-AuthenticodeSignature -LiteralPath $UnsignedPreview).Status -ne 'NotSigned') {
        throw 'Use an unsigned fixture for this test.'
    }
    $blocked = $false
    try { Assert-CueToCutSignature -File $UnsignedPreview -Thumbprint $publisher }
    catch { if ($_.Exception.Message -like 'Missing or invalid*') { $blocked = $true } else { throw } }
    if (!$blocked) { throw 'Unsigned file passed the release gate.' }
}
Write-Output 'Windows signing guard checks passed.'
