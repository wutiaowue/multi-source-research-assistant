param(
    [string] $TaskName = 'MultiSourceResearch-AIDaily'
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$python = (Resolve-Path -LiteralPath (Join-Path $projectRoot '.venv/Scripts/python.exe')).Path
$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $python -Argument '-B -m app.daily_news' -WorkingDirectory $projectRoot

# 08:30 in Beijing is 00:30 UTC. Preserve the offset even on hosts in other time zones.
$now = [DateTime]::UtcNow
$firstRun = $now.Date.AddMinutes(30)
if ($firstRun -le $now) { $firstRun = $firstRun.AddDays(1) }
$trigger = New-ScheduledTaskTrigger -Daily -At $firstRun.ToLocalTime()
$trigger.StartBoundary = $firstRun.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'", [Globalization.CultureInfo]::InvariantCulture)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 4) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
    -Settings $settings -Principal $principal -Force
Get-ScheduledTaskInfo -TaskName $TaskName | Select-Object TaskName, NextRunTime
