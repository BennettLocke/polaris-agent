param([switch]$ReuseNotice)
$ErrorActionPreference='Stop'
& "$PSScriptRoot\..\lab19\build.ps1" -WorkerOnly -Knowledge -Purchase -ReuseNotice:$ReuseNotice
