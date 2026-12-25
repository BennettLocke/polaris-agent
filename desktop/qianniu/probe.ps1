param([switch]$SelfTest, [string]$OutputPath)
$ErrorActionPreference = 'Stop'
$framework = "$env:windir\Microsoft.NET\Framework64\v4.0.30319"
$exe = Join-Path $env:TEMP ("PolarisProbe-" + [guid]::NewGuid() + ".exe")
$refs = 'WindowsBase','UIAutomationClient','UIAutomationTypes' | ForEach-Object {
    "/r:$framework\WPF\$_.dll"
}
try {
    & "$framework\csc.exe" /nologo /optimize+ /codepage:65001 /target:exe "/out:$exe" @refs /r:System.Drawing.dll /r:System.Web.Extensions.dll "$PSScriptRoot\Probe.cs" "$PSScriptRoot\Checks.cs" "$PSScriptRoot\ForegroundInput.cs"
    if ($LASTEXITCODE) { throw 'Build failed' }
    if ($SelfTest) {
        & $exe --self-test
        if ($LASTEXITCODE) { throw 'Self-test failed' }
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
