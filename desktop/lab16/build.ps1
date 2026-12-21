param([switch]$WorkerOnly)
$ErrorActionPreference='Stop'
Push-Location (Resolve-Path (Join-Path $PSScriptRoot '..\..'))
try {
    $null=New-Item -ItemType Directory -Path build/Lab16 -Force
    $compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    $src=[IO.File]::ReadAllText((Resolve-Path desktop/sendtest/inspect02.py))
    [IO.File]::WriteAllText((Join-Path (Get-Location) 'build/Lab16/inspect16.py'),"LAB16=True"+[Environment]::NewLine+$src,[Text.UTF8Encoding]::new($false))
    $common=@('/nologo','/codepage:65001','/target:winexe','/optimize+','/define:LAB16','/r:System.Drawing.dll','/r:System.Windows.Forms.dll','/r:System.Web.Extensions.dll','/r:System.Security.dll')
    & $compiler @common /out:build\Lab16\Core.exe /resource:build\Lab16\inspect16.py,inspect16.py desktop\lab16\Lab.cs desktop\sendtest\BatchPlan.cs desktop\sendtest\StationDesktop.cs desktop\sendtest\VerifiedRoute.cs desktop\lab16\Core.cs desktop\wecom\Window.cs desktop\wecom\Guard.cs
    if($LASTEXITCODE){throw 'worker compile'}
    if(-not $WorkerOnly){
        & $compiler @common /out:build\Lab16\Lab16.exe desktop\lab16\Lab.cs desktop\sendtest\BatchPlan.cs desktop\lab16\Manager.cs
        if($LASTEXITCODE){throw 'supervisor compile'}
    }
    $check=Start-Process -FilePath .\build\Lab16\Core.exe -WindowStyle Hidden -ArgumentList '--self-test' -PassThru -Wait
    if($check.ExitCode){throw "Worker gate failed $($check.ExitCode)"}
    $v=(Get-FileHash build\Lab16\Core.exe).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText((Join-Path (Get-Location) 'build/Lab16/active.txt'),$v,[Text.Encoding]::ASCII)
    Write-Host "0.16.1 checked $v"
} finally {Pop-Location}
