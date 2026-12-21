$ErrorActionPreference='Stop'
$target=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\build\wecom-probe'))
$runtime=Join-Path $target 'runtime'
& python (Join-Path $PSScriptRoot 'stage.py')
if($LASTEXITCODE -ne 0){throw 'Dependency checks failed'}
$python=Join-Path $runtime 'python.exe'
if((Get-AuthenticodeSignature -FilePath $python).Status -ne 'Valid'){throw 'Interpreter signature invalid'}
& $python -I -B (Join-Path $runtime 'verify.py')
if($LASTEXITCODE -ne 0){throw 'Restricted reader tests failed'}
$exe=Join-Path $target 'WeComTest.exe'
$csc="$env:windir\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
& $csc /nologo /codepage:65001 /target:winexe /out:$exe /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:System.Web.Extensions.dll (Join-Path $PSScriptRoot 'Check.cs')
if($LASTEXITCODE -ne 0){throw 'Build failed'}
$p=Start-Process -FilePath $exe -WindowStyle Hidden -PassThru -ArgumentList '--selfcheck'
if(!$p.WaitForExit(60000)){throw 'UI fixture timed out'}
Get-Content -LiteralPath (Join-Path $target 'self.json')
if($p.ExitCode -ne 0){throw 'Use the interactive desktop for the fixture'}
Get-FileHash -LiteralPath $exe
