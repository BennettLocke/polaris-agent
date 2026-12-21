param([switch]$WorkerOnly)
$ErrorActionPreference='Stop'
Push-Location (Resolve-Path (Join-Path $PSScriptRoot '..\..'))
try {
    $null=New-Item -ItemType Directory -Path build/Lab17 -Force
    $compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    $src=[IO.File]::ReadAllText((Resolve-Path desktop/sendtest/inspect02.py))
    $init=@"
LAB16=LAB17=True
import sys,os
sys.path.insert(0,os.getcwd())
if __name__=='__main__':
    from preview_link import connect
    lab_relay=None if os.environ.get('POLARIS_LAB_OFFLINE')=='1' else connect()
"@
    $src=$init+[Environment]::NewLine+$src+[Environment]::NewLine+[IO.File]::ReadAllText((Resolve-Path desktop/lab17/reader17.py))
    if($src.Length -gt 29000){throw 'Embedded module too long'}
    [IO.File]::WriteAllText((Join-Path (Get-Location) 'build/Lab17/inspect17.py'),$src,[Text.UTF8Encoding]::new($false))
    $common=@('/nologo','/codepage:65001','/target:winexe','/optimize+','/define:LAB17','/r:System.Drawing.dll','/r:System.Windows.Forms.dll','/r:System.Web.Extensions.dll','/r:System.Security.dll')
    & $compiler @common /out:build\Lab17\Core.exe /resource:build\Lab17\inspect17.py,inspect17.py desktop\lab16\Lab.cs desktop\lab17\Queue17.cs desktop\sendtest\StationDesktop.cs desktop\sendtest\VerifiedRoute.cs desktop\lab17\Core.cs desktop\lab17\Arbiter.cs desktop\wecom\Window.cs desktop\wecom\Guard.cs
    if($LASTEXITCODE){throw 'worker compile'}
    if(-not $WorkerOnly){
        & $compiler @common /out:build\Lab17\Lab17.exe desktop\lab16\Lab.cs desktop\lab17\Queue17.cs desktop\lab16\Manager.cs
        if($LASTEXITCODE){throw 'supervisor compile'}
    }
    $check=Start-Process -FilePath .\build\Lab17\Core.exe -WindowStyle Hidden -ArgumentList '--self-test' -PassThru -Wait
    if($check.ExitCode){throw "Worker gate failed $($check.ExitCode)"}
    $v=(Get-FileHash build\Lab17\Core.exe).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText((Join-Path (Get-Location) 'build/Lab17/active.txt'),$v,[Text.Encoding]::ASCII)
    Write-Host "0.17.1 checked $v"
} finally {Pop-Location}
