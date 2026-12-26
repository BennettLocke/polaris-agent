param([switch]$SelfTest, [string]$OutputPath, [string]$Observe, [switch]$Once, [switch]$BuildObserver)
$ErrorActionPreference = 'Stop'
$framework = "$env:windir\Microsoft.NET\Framework64\v4.0.30319"
$exe = Join-Path $env:TEMP ("PolarisProbe-" + [guid]::NewGuid() + ".exe")
$refs = 'WindowsBase','UIAutomationClient','UIAutomationTypes' | ForEach-Object {
    "/r:$framework\WPF\$_.dll"
}
try {
    if ($Observe -or $SelfTest -or $BuildObserver) {
        $refs += @('/define:OBSERVER','/r:System.Runtime.dll','/r:System.Windows.Forms.dll',"$PSScriptRoot\Reception.cs","$PSScriptRoot\HostLease.cs",'/r:System.Runtime.WindowsRuntime.dll',
            '/r:System.Runtime.InteropServices.WindowsRuntime.dll',"$PSScriptRoot\Vision.cs",
            "$PSScriptRoot\Observer.cs","$PSScriptRoot\PopupGuard.cs","$PSScriptRoot\PopupTests.cs","$PSScriptRoot\VisualTests.cs")
        $meta = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\UnionMetadata\10.*\Windows.winmd" |
            Sort-Object FullName -Descending | Select-Object -First 1
        if (!$meta) { throw 'Windows SDK required to build observer' }
        $refs += "/r:$($meta.FullName)"
    }
    & "$framework\csc.exe" /nologo /optimize+ /codepage:65001 /target:exe "/out:$exe" @refs /r:System.Drawing.dll /r:System.Web.Extensions.dll "$PSScriptRoot\Probe.cs" "$PSScriptRoot\Checks.cs" "$PSScriptRoot\ForegroundInput.cs"
    if ($LASTEXITCODE) { throw 'Build failed' }
    if ($SelfTest -or $BuildObserver) {
        & $exe --self-test
        if ($LASTEXITCODE) { throw 'Self-test failed' }
        if ($BuildObserver) {
            $dir = New-Item -ItemType Directory -Force "$PSScriptRoot\..\..\build\Qianniu"
            Copy-Item -LiteralPath $exe -Destination "$dir\Observer.exe"
            Copy-Item "$PSScriptRoot\observe.py","$PSScriptRoot\safety.py","$PSScriptRoot\config.example.json","$PSScriptRoot\observe.cmd" -Destination $dir
        }
        return
    }
    if ($Observe) {
        $options = @()
        if ($Once) { $options += '--once' }
        & python -I -B -X utf8 "$PSScriptRoot\observe.py" $exe $Observe @options
        if ($LASTEXITCODE) { throw "Observation stopped ($LASTEXITCODE)" }
        return
    }
    if (!$OutputPath) {
        $OutputPath = Join-Path $env:TEMP ("qianniu-" + [guid]::NewGuid() + ".json")
    }
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $exe
    $info.UseShellExecute = $false
    $info.RedirectStandardOutput = $true
    $info.StandardOutputEncoding = [Text.Encoding]::UTF8
    $process = [Diagnostics.Process]::Start($info)
    $json = $process.StandardOutput.ReadToEnd()
    $process.WaitForExit()
    if ($process.ExitCode) { throw "Probe failed ($($process.ExitCode))" }
    $stream = [IO.File]::Open([IO.Path]::GetFullPath($OutputPath), 'CreateNew', 'Write')
    try {
        $bytes = [Text.Encoding]::UTF8.GetBytes($json)
        $stream.Write($bytes,0,$bytes.Length)
    } finally { $stream.Dispose() }
    Write-Host $OutputPath
} finally {
    if (Test-Path -LiteralPath $exe) { Remove-Item -LiteralPath $exe }
}
