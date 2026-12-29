# Run once from the interactive B desktop account after replacing the entry binary.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
if ($env:COMPUTERNAME -ne 'HVV' -or $env:USERNAME -ne '94558' -or
    -not [Environment]::UserInteractive -or (Get-Process -Id $PID).SessionId -eq 0) {
    throw 'Run from the interactive B desktop account.'
}
$entry = Join-Path $env:ProgramData ('Polaris-B\Desktop\' + [string][char]0x5317 + [char]0x6781 + [char]0x661f + '.exe')
if ((Get-Item -LiteralPath $entry).VersionInfo.ProductName -ne 'Polaris-stable') {
    throw 'Expected the stable Polaris desktop entry.'
}
$action = New-ScheduledTaskAction -Execute $entry -Argument '--watchdog' -WorkingDirectory (Split-Path $entry)
$principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)
# The winning instance becomes the host. Do not kill it at the default 72-hour limit.
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -Hidden -StartWhenAvailable
Register-ScheduledTask -TaskName 'Polaris-Desktop-B-Watchdog' -Principal $principal -Action $action -Trigger $trigger -Settings $settings -Force
