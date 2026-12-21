$ErrorActionPreference="Stop"
Push-Location (Resolve-Path (Join-Path $PSScriptRoot '..\..'))
try {
    $compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    & $compiler /nologo /codepage:65001 /target:exe /out:build\Lab17\TestPipe17.exe /r:System.Web.Extensions.dll desktop\lab17\TestPipe17.cs
    if ($LASTEXITCODE){throw "compile"}
    Push-Location build\AutoIM\Reader15
    try {
        & ..\runtime\python.exe -I -B -X utf8 ..\..\..\desktop\lab17\frames.py
        if ($LASTEXITCODE){throw "frame"}
    } finally {Pop-Location}
    & .\build\Lab17\TestPipe17.exe
    if ($LASTEXITCODE){throw "pipe"}
} finally { Pop-Location }
