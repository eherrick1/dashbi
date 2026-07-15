[CmdletBinding()]
param(
    [string]$Python = (Get-Command python -ErrorAction Stop).Source,
    [string]$AsOfDate = "",
    [string]$GcsBucket = "",
    [string]$GcsObject = "artifacts/wrightbi.db",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$pipelineRoot = Join-Path $repoRoot "pipeline"
$Python = (Get-Command $Python -ErrorAction Stop).Source
$logRoot = Join-Path $pipelineRoot "data\logs"
New-Item -ItemType Directory -Path $logRoot -Force | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$logPath = Join-Path $logRoot "refresh-$stamp.log"
$arguments = @("-m", "wrightbi.cli", "refresh")
if ($GcsBucket) {
    $env:WRIGHTBI_GCS_BUCKET = $GcsBucket
    $env:WRIGHTBI_GCS_OBJECT = $GcsObject
}
if ($AsOfDate) {
    $arguments += @("--as-of", $AsOfDate)
}
if ($DryRun) {
    $arguments += "--dry-run"
}

$exitCode = 1
Push-Location $pipelineRoot
try {
    "Wright.BI refresh started at $((Get-Date).ToString('o'))" |
        Tee-Object -FilePath $logPath
    $previousErrorPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $Python @arguments 2>&1 | Tee-Object -FilePath $logPath -Append
    $exitCode = $LASTEXITCODE
    $ErrorActionPreference = $previousErrorPreference
    "Wright.BI refresh exited with code $exitCode at $((Get-Date).ToString('o'))" |
        Tee-Object -FilePath $logPath -Append
}
catch {
    $_ | Out-String | Tee-Object -FilePath $logPath -Append
    $exitCode = 1
}
finally {
    Pop-Location
}

exit $exitCode
