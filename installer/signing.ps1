# Optional Authenticode signing with a certificate in CurrentUser\My. No PFX files or passwords.
function Get-CueToCutSigningProfile {
    param([string]$Thumbprint, [string]$TimestampUrl, [string]$SignTool)
    if ($Thumbprint -notmatch '^[0-9a-fA-F]{40}$') { throw 'A signing certificate thumbprint is required.' }
    $server = $TimestampUrl -as [uri]
    if (!$server -or !$server.IsAbsoluteUri -or $server.Scheme -notin @('https','http') -or $server.UserInfo) {
        throw 'Provide an absolute RFC 3161 timestamp server URL without credentials.'
    }
    $certificate = Get-ChildItem -LiteralPath Cert:\CurrentUser\My -CodeSigningCert |
        Where-Object { $_.Thumbprint -eq $Thumbprint -and $_.HasPrivateKey -and
            $_.NotBefore -le (Get-Date) -and $_.NotAfter -gt (Get-Date) } | Select-Object -First 1
    if (!$certificate) { throw 'No matching, current code signing certificate with a private key.' }
    if (!$SignTool) { $SignTool = (Get-Command signtool.exe -CommandType Application -ErrorAction Stop).Source }
    $tool = (Resolve-Path -LiteralPath $SignTool -ErrorAction Stop).Path
    $signature = Get-AuthenticodeSignature -LiteralPath $tool
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch '(^|, )O=Microsoft Corporation(,|$)') {
        throw 'Use the signed Microsoft SignTool from the Windows SDK.'
    }
    return @{ Tool=$tool; Publisher=$certificate.Thumbprint; Timestamp=$server.AbsoluteUri }
}

function Test-CueToCutPublisher {
    param($Signature, [string]$Thumbprint)
    return $Signature.Status -eq 'Valid' -and $null -ne $Signature.TimeStamperCertificate -and
        $Thumbprint -match '^[0-9a-fA-F]{40}$' -and $Signature.SignerCertificate.Thumbprint -eq $Thumbprint
}

function Assert-CueToCutSignature {
    param([string]$File, [string]$Thumbprint)
    $signature = Get-AuthenticodeSignature -LiteralPath $File -ErrorAction Stop
    if (!(Test-CueToCutPublisher -Signature $signature -Thumbprint $Thumbprint)) {
        throw "Missing or invalid publisher signature or timestamp on $File."
    }
}

function Set-CueToCutSignature {
    param([string]$File, [hashtable]$Signing)
    & $Signing.Tool sign /sha1 $Signing.Publisher /fd SHA256 /tr $Signing.Timestamp /td SHA256 $File
    if ($LASTEXITCODE -ne 0) { throw "Could not sign and timestamp $File." }
    & $Signing.Tool verify /pa /tw $File
    if ($LASTEXITCODE -ne 0) { throw "Signature verification failed for $File." }
    Assert-CueToCutSignature -File $File -Thumbprint $Signing.Publisher
}
