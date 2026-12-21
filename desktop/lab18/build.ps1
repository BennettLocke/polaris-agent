param([switch]$WorkerOnly)
$ErrorActionPreference='Stop'
Push-Location (Resolve-Path (Join-Path $PSScriptRoot '..\..'))
try {
    $null=New-Item -ItemType Directory -Path build/Lab18 -Force
    $compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    $bundle='build/Lab18/Core'
    $null=New-Item -ItemType Directory -Path $bundle -Force
    $names=@()
    $hashes=@()
    foreach($path in @('desktop/lab18/flow18.py','desktop/lab18/scenario18.py','desktop/sendtest/inspect02.py','desktop/lab17/reader17.py')){
        Copy-Item -LiteralPath $path -Destination $bundle -Force
        $names+='"'+[IO.Path]::GetFileName($path)+'"'
        $hashes+='"'+(Get-FileHash $path).Hash.ToLowerInvariant()+'"'
    }
    $table='static class Bundle{public static readonly string[] Names={'+($names -join ',')+'}, Hashes={'+($hashes -join ',')+'};}'
    [IO.File]::WriteAllText((Join-Path (Get-Location) 'build/Lab18/Bundle.cs'),$table,[Text.Encoding]::ASCII)
    $common=@('/nologo','/codepage:65001','/target:winexe','/optimize+','/define:LAB17;LAB18','/nowarn:0649','/r:System.Drawing.dll','/r:System.Windows.Forms.dll','/r:System.Web.Extensions.dll','/r:System.Security.dll')
    & $compiler @common /out:build\Lab18\Core.exe build\Lab18\Bundle.cs desktop\lab16\Lab.cs desktop\lab18\Guard18.cs desktop\sendtest\StationDesktop.cs desktop\lab18\Worker.cs desktop\wecom\Window.cs desktop\wecom\Guard.cs
    if($LASTEXITCODE){throw 'worker compile'}
    if(-not $WorkerOnly){
        & $compiler @common /out:build\Lab18\Lab18.exe desktop\lab16\Lab.cs desktop\lab16\Manager.cs
        if($LASTEXITCODE){throw 'supervisor compile'}
    }
    $check=Start-Process -FilePath .\build\Lab18\Core.exe -WindowStyle Hidden -ArgumentList '--self-test' -PassThru -Wait
    if($check.ExitCode){throw "Worker gate failed $($check.ExitCode)"}
    $v=(Get-FileHash build\Lab18\Core.exe).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText((Join-Path (Get-Location) 'build/Lab18/active.txt'),$v,[Text.Encoding]::ASCII)
    Write-Host "0.18.0 checked $v"
} finally {Pop-Location}
