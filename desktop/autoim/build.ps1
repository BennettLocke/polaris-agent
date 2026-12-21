$ErrorActionPreference='Stop'
$target=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\build\autoim'))
New-Item -ItemType Directory -Path $target -Force | Out-Null
$archive=Join-Path $PSScriptRoot '..\..\.tools\autoim\autoim-runtime.zip'
$digest='f63f507498688fa86db662c0fb36be957c44fdda902f8dcdfd72c1b00f597ac8'
if((Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash -ne $digest){throw 'Unexpected runtime archive'}
if(!(Test-Path -LiteralPath (Join-Path $target 'runtime'))){
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($archive,$target)
}
$csc="$env:windir\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$exe=Join-Path $target 'AutoIMTest.exe'
& $csc /nologo /codepage:65001 /target:winexe /out:$exe /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:System.Web.Extensions.dll (Join-Path $PSScriptRoot 'Check.cs') (Join-Path $PSScriptRoot '..\wecom\Window.cs')
if($LASTEXITCODE -ne 0){throw 'Build failed'}
Copy-Item (Join-Path $PSScriptRoot 'probe.py') $target
Copy-Item (Join-Path $PSScriptRoot 'verify.py') $target
& (Join-Path $target 'runtime\python.exe') -I -B -X utf8 (Join-Path $target 'verify.py')
if($LASTEXITCODE -ne 0){throw 'Read-only guard checks failed'}
$process=Start-Process -FilePath $exe -WindowStyle Hidden -PassThru -ArgumentList '--selfcheck'
if(!$process.WaitForExit(75000) -or $process.ExitCode -ne 0){throw 'Blank-frame selfcheck failed'}
Get-FileHash -LiteralPath $exe
