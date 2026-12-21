$ErrorActionPreference='Stop'
Push-Location (Resolve-Path (Join-Path $PSScriptRoot '..\..'))
try {
    $compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    $exe=Join-Path (Get-Location) 'build\Batch02.exe'
    & $compiler /nologo /codepage:65001 /target:winexe /optimize+ /out:build\Batch02.exe /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:System.Web.Extensions.dll /resource:desktop\sendtest\inspect02.py,inspect02.py desktop\sendtest\StationDesktop.cs desktop\sendtest\BatchPlan.cs desktop\sendtest\VerifiedRoute.cs desktop\sendtest\Batch02.cs desktop\wecom\Window.cs desktop\wecom\Guard.cs
    if($LASTEXITCODE){throw 'Batch compile failed'}
    $check=Start-Process -FilePath $exe -WindowStyle Hidden -ArgumentList '--self-test' -PassThru -Wait
    if($check.ExitCode){throw "Batch gate checks failed $($check.ExitCode)"}
    & $compiler /nologo /codepage:65001 /target:exe /out:build\TestPipe02.exe /r:System.Web.Extensions.dll desktop\sendtest\TestPipe02.cs
    if($LASTEXITCODE){throw 'Batch pipe compile failed'}
    Push-Location 'build\AutoIM\Reader15'
    try {
        @'
import sys
from pathlib import Path
sys.path.insert(0,'../../../desktop/sendtest')
from test_inspect02 import packet
for name in ['L0','E0','D0','V0','S3','F3','Q3']:
    Path('../../batch02-'+name+'.frame').write_bytes(packet(name[0],int(name[1])))
'@ | & ..\runtime\python.exe -I -B -X utf8 -
        if($LASTEXITCODE){throw 'Synthetic frame creation failed'}
    } finally {Pop-Location}
    & .\build\TestPipe02.exe
    if($LASTEXITCODE){throw 'Batch pipe failed'}
    Get-FileHash -LiteralPath $exe
} finally {Pop-Location}
