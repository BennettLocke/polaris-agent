$ErrorActionPreference = 'Stop'
$target = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\build'))
[void][IO.Directory]::CreateDirectory($target)
$f = "$env:windir\Microsoft.NET\Framework64\v4.0.30319"
$winmd = Get-ChildItem -LiteralPath 'C:\Program Files (x86)\Windows Kits\10\UnionMetadata' -Directory |
    Where-Object { $_.Name -match '^10\.' -and (Test-Path -LiteralPath (Join-Path $_.FullName 'Windows.winmd')) } |
    Sort-Object Name -Descending | Select-Object -First 1
if (!$winmd) {throw 'Windows 10 SDK not installed'}
$meta = Join-Path $winmd.FullName 'Windows.winmd'
Push-Location -LiteralPath $PSScriptRoot
try {
    & "$f\csc.exe" /nologo /codepage:65001 /out:"$target\WeComTests.exe" ReadOnlyTests.cs Guard.cs
    if ($LASTEXITCODE) {throw 'Build failed'}
    & "$target\WeComTests.exe"
    if ($LASTEXITCODE) {throw 'Guard failed'}
    $refs=@("/r:$meta","/r:System.Drawing.dll","/r:System.Runtime.dll","/r:System.Runtime.WindowsRuntime.dll","/r:System.Runtime.InteropServices.WindowsRuntime.dll")
    & "$f\csc.exe" /nologo /codepage:65001 /out:"$target\WeComSmoke.exe" @refs Smoke.cs Guard.cs Probe.cs Bubbles.cs
    if ($LASTEXITCODE) {throw 'Build failed'}
    & "$target\WeComSmoke.exe"
    if ($LASTEXITCODE) {throw 'OCR selfcheck failed'}
    $exe=Join-Path $target 'WeComRead.exe'
    & "$f\csc.exe" /nologo /codepage:65001 /optimize+ /target:winexe /main:Reader /out:$exe @refs /r:System.Windows.Forms.dll /r:System.Web.Extensions.dll Reader.cs Window.cs Smoke.cs Guard.cs Probe.cs Bubbles.cs
    if ($LASTEXITCODE) {throw 'Build failed'}
    $p=Start-Process -FilePath $exe -WindowStyle Hidden -PassThru -Wait -ArgumentList '--selfcheck'
    if ($p.ExitCode -ne 0) {throw 'Reader selfcheck failed'}
    Get-FileHash -Algorithm SHA256 -LiteralPath $exe
} finally {Pop-Location}
