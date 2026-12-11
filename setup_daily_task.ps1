param(
    [string]$TaskName = "ETF_Valuation_Dashboard_Daily",
    [string]$RunTime = "18:30"
)

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonExe = (Get-Command python -ErrorAction Stop).Source
$UpdateScript = Join-Path $ScriptDir "update_data.py"

$Action = New-ScheduledTaskAction -Execute $PythonExe -Argument "`"$UpdateScript`"" -WorkingDirectory $ScriptDir
$Trigger = New-ScheduledTaskTrigger -Daily -At $RunTime
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Description "Daily update for Global Index Temperature Dashboard" -Force | Out-Null

Write-Host "Scheduled task '$TaskName' registered to run daily at $RunTime."
Write-Host "Command: $PythonExe `"$UpdateScript`""
