@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Polaris B - Start
if /I not "%COMPUTERNAME%"=="HVV" goto wrong
if /I "%~1"=="check" goto check
if /I not "%USERNAME%"=="94558" goto wrong
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
set "APP=%ProgramData%\Polaris-B\OneShot01.exe"
echo [1/2] Checking the existing SSH service on B...
"%PS%" -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop';function Test-PolarisListener {return [bool](netstat.exe -ano -p TCP | Select-String -Pattern '^\s*TCP\s+192\.168\.31\.214:22\s+0\.0\.0\.0:0\s+')};if(Test-PolarisListener){exit 0};if(-not ([Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces().GetIPProperties().UnicastAddresses.Address.IPAddressToString -contains '192.168.31.214')){Write-Host 'B IP address changed. SSH configuration unchanged.';exit 2};$p=Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -ArgumentList '-NoProfile -NonInteractive -Command if((Get-Service -Name sshd -ErrorAction Stop).Status -eq ''Stopped''){Start-Service -Name sshd -ErrorAction Stop}' -Verb RunAs -WindowStyle Hidden -Wait -PassThru;if($p.ExitCode -ne 0){exit 3};for($i=0;$i -lt 8;$i++){if(Test-PolarisListener){exit 0};Start-Sleep -Seconds 1};exit 4"
if errorlevel 1 goto sshproblem
echo SSH listening on B.
if /I "%~1"=="ssh" exit /b 0
:app
echo [2/2] Opening the single-message test window. No automatic send.
if not exist "%APP%" goto missing
if exist "%LOCALAPPDATA%\Polaris\send-tests\one-01.attempt" goto already
"%PS%" -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop';if(Get-Process -Name OneShot01 -ErrorAction SilentlyContinue){Write-Host 'OneShot01 is already open.';exit 0};if((Get-FileHash -LiteralPath $env:APP -Algorithm SHA256).Hash -ne '62B406FF32A9306F56F557269AD9DAA3F534580106F7A31453A4A2B516A38836'){exit 2};Start-Process -FilePath $env:APP -WindowStyle Normal"
if errorlevel 1 goto missing
exit /b 0
:sshproblem
echo SSH not verified. No settings changed. Local test is independent.
if /I "%~1"=="ssh" goto failed
goto app
:wrong
echo Please run on B as the regular desktop user.
goto failed
:missing
echo OneShot01 is missing or changed. Test not started.
goto failed
:already
echo Test 01 has already been attempted. No repeat.
:failed
pause
exit /b 1

:check
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; if((Get-FileHash -LiteralPath (Join-Path $env:ProgramData 'Polaris-B\OneShot01.exe')).Hash -ne '62B406FF32A9306F56F557269AD9DAA3F534580106F7A31453A4A2B516A38836'){exit 2};if(-not (netstat.exe -ano -p TCP | Select-String -Pattern '^\s*TCP\s+192\.168\.31\.214:22\s+0\.0\.0\.0:0\s+')){exit 3};Write-Host 'SSH listening and test file OK'"
exit /b %ERRORLEVEL%
