[CmdletBinding(SupportsShouldProcess = $true, ConfirmImpact = "Medium")]
param(
    [string]$TaskName = "Wright.BI Nightly Refresh",
    [datetime]$At = "04:30",
    [string]$Python = (Get-Command python -ErrorAction Stop).Source,
    [string]$GcsBucket = "",
    [string]$GcsObject = "artifacts/wrightbi.db"
)

$ErrorActionPreference = "Stop"
$runner = Join-Path $PSScriptRoot "run_scheduled_refresh.ps1"
if (-not (Test-Path -LiteralPath $runner)) {
    throw "Refresh runner not found at $runner"
}

$powershell = (Get-Command powershell.exe -ErrorAction Stop).Source
$actionArguments = (
    '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "{0}" -Python "{1}"' -f
    $runner, $Python
)
if ($GcsBucket) {
    $actionArguments += ' -GcsBucket "{0}" -GcsObject "{1}"' -f $GcsBucket, $GcsObject
}
$action = New-ScheduledTaskAction -Execute $powershell -Argument $actionArguments
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 15) `
    -ExecutionTimeLimit (New-TimeSpan -Hours 3)
$description = (
    "Refreshes Wright.BI financial, guest, daily, pace, and dropped STR data. " +
    "The task exit code and pipeline data logs report failures."
)

if ($PSCmdlet.ShouldProcess($TaskName, "Register or update daily task at $At")) {
    Register-ScheduledTask `
        -TaskName $TaskName `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Description $description `
        -Force | Out-Null
    Write-Output "Registered '$TaskName' for $At."
}
