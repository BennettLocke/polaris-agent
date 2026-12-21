param([switch]$ShellOnly)
$ErrorActionPreference = 'Stop'
$target = Join-Path $PSScriptRoot '..\build'
[void][IO.Directory]::CreateDirectory($target)
$csc = "$env:windir\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$exe = Join-Path $target 'Polaris.exe'
if(-not $ShellOnly){
    & (Join-Path $PSScriptRoot 'autoim\watch\build.ps1')
    $bundle=Join-Path $target 'AutoIM\Reader15'
    New-Item -ItemType Directory -Force -Path $bundle | Out-Null
    foreach($name in 'autoim_parts.py','watch.py','LICENSE-AutoIM.txt'){
        Copy-Item -LiteralPath (Join-Path $target "autoim\watch\$name") -Destination $bundle
    }
    Copy-Item -Path "$PSScriptRoot\autoim\station\*.py" -Destination $bundle
    $py=Join-Path $target 'autoim\runtime\python.exe'
    foreach($test in "$bundle\test_integrated.py","$bundle\test_adaptive.py","$bundle\test_recovery.py","$bundle\test_continuity.py","$bundle\test_groups.py","$bundle\test_advice.py","$bundle\test_rehearsal.py","$bundle\test_accuracy.py","$bundle\test_v15.py","$bundle\test_bench151.py","$bundle\replay15.py","$bundle\verify_preview.py","$PSScriptRoot\autoim\station\test_host.py"){
        & $py -I -B -X utf8 $test
        if ($LASTEXITCODE){throw "Integrated tests failed"}
    }
    & $py -I -B -X utf8 "$PSScriptRoot\autoim\verify_preview_flow.py"
    if ($LASTEXITCODE){throw "Offline preview replay failed"}
}
& $csc /nologo /codepage:65001 /define:INTEGRATED /main:Station /target:winexe /optimize+ /out:$exe /r:System.Security.dll /r:System.Windows.Forms.dll /r:System.Web.Extensions.dll /r:System.Drawing.dll /r:Microsoft.CSharp.dll "$PSScriptRoot\Polaris.cs" "$PSScriptRoot\wecom\Window.cs" "$PSScriptRoot\autoim\watch\Watch.cs" "$PSScriptRoot\autoim\station\Pane.cs" "$PSScriptRoot\autoim\station\Groups.cs" "$PSScriptRoot\autoim\station\Workbench.cs" "$PSScriptRoot\lab22\PurchaseApi.cs" "$PSScriptRoot\lab22\PurchaseFormat.cs" "$PSScriptRoot\lab22\PurchaseDesk.cs" "$PSScriptRoot\lab22\PurchaseCheck.cs"
if ($LASTEXITCODE) { throw "Shell build failed" }
foreach($case in '--selfcheck','--purchase-check'){
    $p=Start-Process -FilePath $exe -WindowStyle Hidden -PassThru -Wait -ArgumentList $case
    if ($p.ExitCode -ne 0) { throw "Shell check failed $case $($p.ExitCode)" }
}

if(-not $ShellOnly){
$p=Start-Process -FilePath $exe -WindowStyle Hidden -PassThru -Wait -ArgumentList '--reader-check'
if ($p.ExitCode -ne 0) { throw "Offline observer check failed" }
$p=Start-Process -FilePath $exe -WindowStyle Hidden -PassThru -Wait -ArgumentList '--archive-check'
if ($p.ExitCode -ne 0) { throw "Archive check failed" }
}
$portable = Join-Path $target 'Purchase224'
[void][IO.Directory]::CreateDirectory($portable)
Copy-Item -LiteralPath $exe -Destination (Join-Path $portable 'Polaris.exe') -Force
Get-FileHash -Algorithm SHA256 -LiteralPath $exe
