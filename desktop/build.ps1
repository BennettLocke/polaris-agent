$ErrorActionPreference = 'Stop'
$target = Join-Path $PSScriptRoot '..\build'
[void][IO.Directory]::CreateDirectory($target)
$csc = "$env:windir\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$exe = Join-Path $target 'Polaris.exe'
& $csc /nologo /codepage:65001 /target:winexe /optimize+ /out:$exe /r:System.Windows.Forms.dll /r:System.Web.Extensions.dll /r:System.Drawing.dll /r:Microsoft.CSharp.dll "$PSScriptRoot\Polaris.cs"
if ($LASTEXITCODE) { throw "Build failed" }
$p=Start-Process -FilePath $exe -WindowStyle Hidden -PassThru -Wait -ArgumentList '--selfcheck'
if ($p.ExitCode -ne 0) { throw "Desktop self check failed" }
Get-FileHash -Algorithm SHA256 -LiteralPath $exe
