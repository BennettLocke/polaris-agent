# Run on the release owner's Windows account. Never export private XML to disk.
param(
    [Parameter(Mandatory=$true)][ValidateSet('init','sign')][string]$Action,
    [string]$PublicKeyPath,
    [string]$Vault = "$env:LOCALAPPDATA\PolarisPublisher\desktop-28.dpapi",
    [ValidateSet('stable','preview')][string]$Channel,
    [string]$Exe, [string]$Output, [string]$Commit
)
$ErrorActionPreference='Stop'
if (!$PublicKeyPath) {$PublicKeyPath=Join-Path $PSScriptRoot 'publisher.xml'}
Add-Type -AssemblyName System.Security
function Get-PolarisDigest([string]$FileName) {
    $alg=[Security.Cryptography.SHA256]::Create()
    $stream=[IO.File]::OpenRead($FileName)
    try {return [BitConverter]::ToString($alg.ComputeHash($stream)).Replace('-','').ToLowerInvariant()}
    finally {$stream.Dispose(); $alg.Dispose()}
}
$rsa=New-Object System.Security.Cryptography.RSACryptoServiceProvider 3072
$rsa.PersistKeyInCsp=$false
try {
    $utf8 = New-Object Text.UTF8Encoding $false
    if ($Action -eq 'init') {
        if ((Test-Path -LiteralPath $Vault) -or (Test-Path -LiteralPath $PublicKeyPath)){throw 'Key already exists. Refusing to replace.'}
        [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($Vault))
        $protected=[Security.Cryptography.ProtectedData]::Protect($rsa.ExportCspBlob($true),$null,'CurrentUser')
        [IO.File]::WriteAllBytes($Vault,$protected)
        [IO.File]::WriteAllText($PublicKeyPath,$rsa.ToXmlString($false),$utf8)
        return
    }
    if (!$Channel -or !$Output -or $Commit -cnotmatch '^[0-9a-f]{40}$'){throw 'Missing channel, output or source revision'}
    $rsa.ImportCspBlob([Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($Vault),$null,'CurrentUser'))
    if ($rsa.ToXmlString($false) -cne [IO.File]::ReadAllText($PublicKeyPath).Trim()){throw 'Wrong release key'}
    $file=Get-Item -LiteralPath $Exe
    if ($file.VersionInfo.ProductName -cne ('Polaris-'+$Channel) -or $file.VersionInfo.Comments -cne $Commit){throw 'Build identity mismatch'}
    $v=$file.VersionInfo.ProductVersion
    if ($v -notmatch '^\d+\.\d+\.\d+$'){throw 'Unexpected version'}
    $sha=Get-PolarisDigest $file.FullName
    $len=$file.Length
    $payload=@('polaris28',$Channel,$v,$sha,$len,$Commit,'') -join [char]10
    $sig=[Convert]::ToBase64String($rsa.SignData($utf8.GetBytes($payload),'SHA256'))
    $dir=Join-Path $Output $Channel
    [void][IO.Directory]::CreateDirectory($dir)
    $package=Join-Path $dir ($sha+'.exe')
    Copy-Item -LiteralPath $file.FullName -Destination $package
    if ((Get-PolarisDigest $package) -cne $sha){throw 'Content changed'}
    $manifest=@{channel=$Channel;version=$v;sha=$sha;size=$len;commit=$Commit;signature=$sig}|ConvertTo-Json -Compress
    [IO.File]::WriteAllText((Join-Path $dir 'latest.json'),$manifest,$utf8)
} finally {$rsa.Dispose()}
