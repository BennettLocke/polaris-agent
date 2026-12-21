$ErrorActionPreference='Stop'
$target=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..\build\autoim\watch'))
$py=Join-Path $target '..\runtime\python.exe'
if(!(Test-Path -LiteralPath (Join-Path $target '..\runtime\python.exe'))){
    & (Join-Path $PSScriptRoot '..\build.ps1')
}
& $py -I -B -X utf8 (Join-Path $PSScriptRoot 'stage.py')
if($LASTEXITCODE -ne 0){throw 'Stage failed'}
& $py -I -B -X utf8 (Join-Path $target 'verify_watch.py')
if($LASTEXITCODE -ne 0){throw 'Watch tests failed'}
foreach($sample in 'verify_media.py','verify_frames.py'){
    & $py -I -B -X utf8 (Join-Path $target $sample)
    if($LASTEXITCODE -ne 0){throw "Fixture failed in $sample"}
}
$csc="$env:windir\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$exe=Join-Path $target 'Watch.exe'
& $csc /nologo /codepage:65001 /target:winexe /out:$exe /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:System.Web.Extensions.dll (Join-Path $PSScriptRoot 'Watch.cs') (Join-Path $PSScriptRoot '..\..\wecom\Window.cs')
if($LASTEXITCODE -ne 0){throw 'Build failed'}
$proc=Start-Process -FilePath $exe -WindowStyle Hidden -PassThru -ArgumentList '--selfcheck'
if(!$proc.WaitForExit(96000) -or $proc.ExitCode -ne 0){throw 'Offline IPC check failed'}
Get-FileHash -LiteralPath $exe
