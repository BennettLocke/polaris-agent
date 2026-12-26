param([switch]$WorkerOnly,[switch]$Knowledge,[switch]$Purchase,[switch]$ReuseNotice)
$ErrorActionPreference='Stop'
Push-Location (Resolve-Path (Join-Path $PSScriptRoot '..\..'))
try {
    $null=New-Item -ItemType Directory -Path build/Lab19 -Force
    $compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    $bundle='build/Lab19/Core'
    $null=New-Item -ItemType Directory -Path $bundle -Force
    python -B desktop/lab19/policy_source.py
    if($LASTEXITCODE){throw 'contract'}
    $names=@('"policy19.py"')
    $hashes=@('"'+(Get-FileHash "$bundle/policy19.py").Hash.ToLowerInvariant()+'"')
    $paths=@('desktop/lab19/flow19.py','desktop/lab19/scenario19.py','desktop/lab18/flow18.py','desktop/lab18/scenario18.py','desktop/sendtest/inspect02.py','desktop/lab17/reader17.py')
    if($Knowledge){
        $paths+=@('desktop/lab21/knowledge21.py','desktop/lab21/flow21.py','desktop/lab21/scenario21.py','desktop/lab21/cloud21.py')
    }
    if($Purchase){
        $paths+=@('desktop/qianniu/reception.py','desktop/qianniu/safety.py','desktop/lab22/contract22.py','desktop/lab22/flow22.py','desktop/lab22/scenario22.py','desktop/lab22/scanner25.py')
    }
    foreach($path in $paths){
        Copy-Item -LiteralPath $path -Destination $bundle -Force
        $names+='"'+[IO.Path]::GetFileName($path)+'"'
        $hashes+='"'+(Get-FileHash $path).Hash.ToLowerInvariant()+'"'
    }
    $table='static class Bundle{public static readonly string[] Names={'+($names -join ',')+'}, Hashes={'+($hashes -join ',')+'};}'
    [IO.File]::WriteAllText((Join-Path (Get-Location) 'build/Lab19/Bundle.cs'),$table,[Text.Encoding]::ASCII)
    $common=@('/nologo','/codepage:65001','/target:winexe','/optimize+','/define:LAB17;LAB18;LAB19','/nowarn:0649','/r:System.Drawing.dll','/r:System.Windows.Forms.dll','/r:System.Web.Extensions.dll','/r:System.Security.dll')
    if($Knowledge){$common+='/define:LAB21'}
    if($Purchase){
        if(-not $WorkerOnly -or -not $Knowledge){throw 'Purchase must use its separate supervisor'}
        $common+='/define:LAB22'
        if(-not $ReuseNotice){
            & $compiler @common /out:build\Lab19\Notice22.exe desktop\lab16\Lab.cs desktop\lab16\Manager.cs
            if($LASTEXITCODE){throw 'notification supervisor compile'}
        } elseif(-not (Test-Path -LiteralPath build\Lab19\Notice22.exe)){throw 'missing installed supervisor'}
    }
    $extra=@()
    if($Purchase){
        $wpf=Join-Path (Split-Path $compiler) 'WPF'
        $extra+=@("/r:$wpf\WindowsBase.dll","/r:$wpf\UIAutomationClient.dll","/r:$wpf\UIAutomationTypes.dll","desktop\lab22\EditorGuard.cs","desktop\lab22\PurchaseFormat.cs","desktop\lab22\PurchasePaste.cs","desktop\lab22\NoticeSearch.cs")}
    & $compiler @common /out:build\Lab19\Core.exe @extra build\Lab19\Bundle.cs desktop\lab16\Lab.cs desktop\lab18\Guard18.cs desktop\sendtest\StationDesktop.cs desktop\lab18\Worker.cs desktop\lab19\AutoReply.cs desktop\wecom\Window.cs desktop\wecom\Guard.cs
    if($LASTEXITCODE){throw 'worker compile'}
    if(-not $WorkerOnly){
        & $compiler @common /out:build\Lab19\Lab19.exe desktop\lab16\Lab.cs desktop\lab16\Manager.cs
        if($LASTEXITCODE){throw 'supervisor compile'}
    }
    $check=Start-Process -FilePath .\build\Lab19\Core.exe -WindowStyle Hidden -ArgumentList '--self-test' -PassThru -Wait
    if($check.ExitCode){throw "Worker gate failed $($check.ExitCode)"}
    $v=(Get-FileHash build\Lab19\Core.exe).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText((Join-Path (Get-Location) 'build/Lab19/active.txt'),$v,[Text.Encoding]::ASCII)
    if($Knowledge){
        Set-Content -LiteralPath "build/Lab19/knowledge.txt" -Encoding ASCII -Value $v
        if($Purchase){Write-Host "0.25.1 checked $v"}else{Write-Host "0.21.1 checked $v"}
    }else{
        if(Test-Path -LiteralPath 'build/Lab19/knowledge.txt'){Remove-Item -LiteralPath 'build/Lab19/knowledge.txt'}
        Write-Host "0.19.0 checked $v"
    }
} finally {Pop-Location}
