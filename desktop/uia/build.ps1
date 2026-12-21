$ErrorActionPreference = 'Stop'
$target=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\build\uia'))
& python (Join-Path $PSScriptRoot 'prepare.py')
if ($LASTEXITCODE -ne 0) {throw 'FlaUI package verification failed'}
$f="$env:windir\Microsoft.NET\Framework64\v4.0.30319"
$refs=@('FlaUI.Core','FlaUI.UIA2','FlaUI.UIA3','Interop.UIAutomationClient') | ForEach-Object {
    '/r:' + (Join-Path $target "$_.dll")
}
$files=@('Check.cs','Fixture.cs','Probe.cs') | ForEach-Object { Join-Path $PSScriptRoot $_ }
$exe=Join-Path $target 'Check.exe'
& "$f\csc.exe" /nologo /codepage:65001 /target:winexe /out:$exe @refs /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:System.Web.Extensions.dll @files
if ($LASTEXITCODE -ne 0) {throw 'Build failed'}
$proc=Start-Process -FilePath $exe -WindowStyle Hidden -PassThru -ArgumentList '--selfcheck'
if (!$proc.WaitForExit(30000)) {throw 'Fixture timed out'}
if ($proc.ExitCode -ne 0) {throw 'Fixture failed. Run from the interactive Windows session.'}
Get-Content -LiteralPath (Join-Path $target 'self.json')
Get-FileHash -Algorithm SHA256 -LiteralPath $exe
