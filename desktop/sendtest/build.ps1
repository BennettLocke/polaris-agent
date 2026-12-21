$ErrorActionPreference='Stop'
Push-Location (Resolve-Path (Join-Path $PSScriptRoot '..\..'))
try {
    $compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    $exe=Join-Path (Get-Location) 'build\OneShot01.exe'
    & $compiler /nologo /codepage:65001 /target:winexe /optimize+ /out:build\OneShot01.exe /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:System.Web.Extensions.dll /resource:desktop\sendtest\inspect01.py,inspect01.py desktop\sendtest\StationDesktop.cs desktop\sendtest\OneShot01.cs desktop\wecom\Window.cs desktop\wecom\Guard.cs
    if($LASTEXITCODE){throw 'OneShot compile failed'}
    $check=Start-Process -FilePath $exe -WindowStyle Hidden -ArgumentList '--self-test' -PassThru -Wait
    if($check.ExitCode){throw 'OneShot reservation test failed'}
    & $compiler /nologo /codepage:65001 /target:exe /out:build\TestPipe01.exe /r:System.Web.Extensions.dll desktop\sendtest\TestPipe01.cs
    if($LASTEXITCODE){throw 'Pipe test compile failed'}
    Push-Location 'build\AutoIM\Reader15'
    try {
        @'
import sys
from pathlib import Path
sys.path.insert(0,'../../../desktop/sendtest')
from test_inspect01 import target, sample, encode
for name,args in [('empty',()),('ready',(1,target.MARKER)),('title',(2,target.MARKER)),('draft',(1,'draft'))]:
    Path('../../send01-'+name+'.frame').write_bytes(encode(sample(*args).pixels,96))
'@ | & ..\runtime\python.exe -I -B -X utf8 -
        if($LASTEXITCODE){throw 'Frame test failed'}
    } finally {Pop-Location}
    & .\build\TestPipe01.exe
    if($LASTEXITCODE){throw 'Pipe integration failed'}
    Get-FileHash -LiteralPath $exe
} finally {Pop-Location}
