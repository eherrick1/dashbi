[CmdletBinding(SupportsShouldProcess = $true, ConfirmImpact = "High")]
param(
    [string]$ProjectId = "capital-processor",
    [string]$Region = "us-central1",
    [string]$ServiceName = "wrightbi",
    [string]$BucketName = "capital-processor-wrightbi",
    [string]$ObjectName = "artifacts/wrightbi.db",
    [string]$ServiceAccountName = "wrightbi-dashboard",
    [string]$AdminSecretName = "wrightbi-admin-token",
    [string]$GuestSecretName = "wrightbi-guest-tokens",
    [string]$NightlyAt = "04:30",
    # Publishing the local database during a deploy was safe only while this
    # laptop was the sole writer. The Cloud Run Job now refreshes and publishes
    # nightly, so the hosted artifact is routinely newer than the local copy and
    # an unconditional publish here would quietly roll production data back to
    # whenever this machine last ran. Deploying code and shipping data are now
    # separate acts: pass -PublishDatabase only when the local copy really is
    # the one you want live (a manual STR load, for instance).
    [switch]$PublishDatabase
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$pipelineRoot = Join-Path $repoRoot "pipeline"
$tokenPath = Join-Path $pipelineRoot "data\cloud_admin_token.txt"
$serviceAccount = "$ServiceAccountName@$ProjectId.iam.gserviceaccount.com"

function Invoke-Gcloud {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)
    & gcloud @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "gcloud failed with exit code ${LASTEXITCODE}: $($Arguments -join ' ')"
    }
}

function Test-Gcloud {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)
    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = "SilentlyContinue"
    try {
        & gcloud @Arguments *> $null
        return $LASTEXITCODE -eq 0
    }
    finally {
        $ErrorActionPreference = $previousPreference
    }
}

Write-Output "Project: $ProjectId"
Write-Output "Region: $Region"
Write-Output "Service: $ServiceName"
Write-Output "Artifact: gs://$BucketName/$ObjectName"
Write-Output "Service account: $serviceAccount"
Write-Output "Admin token file: $tokenPath"

if (-not $PSCmdlet.ShouldProcess(
    "$ServiceName in $ProjectId",
    "Provision storage, identity, secret, artifact, Cloud Run service, and nightly publishing"
)) {
    return
}

Invoke-Gcloud services enable `
    run.googleapis.com `
    cloudbuild.googleapis.com `
    artifactregistry.googleapis.com `
    secretmanager.googleapis.com `
    storage.googleapis.com `
    --project $ProjectId `
    --quiet

if (-not (Test-Gcloud storage buckets describe "gs://$BucketName" --project $ProjectId)) {
    Invoke-Gcloud storage buckets create "gs://$BucketName" `
        --project $ProjectId `
        --location $Region `
        --uniform-bucket-level-access `
        --quiet
}

if (-not (Test-Gcloud iam service-accounts describe $serviceAccount --project $ProjectId)) {
    Invoke-Gcloud iam service-accounts create $ServiceAccountName `
        --project $ProjectId `
        --display-name "Wright.BI dashboard" `
        --quiet
}

Invoke-Gcloud storage buckets add-iam-policy-binding "gs://$BucketName" `
    --member "serviceAccount:$serviceAccount" `
    --role "roles/storage.objectViewer" `
    --quiet

if (-not (Test-Gcloud secrets describe $AdminSecretName --project $ProjectId)) {
    New-Item -ItemType Directory -Path (Split-Path -Parent $tokenPath) -Force |
        Out-Null
    $bytes = New-Object byte[] 32
    $generator = [Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $generator.GetBytes($bytes)
    }
    finally {
        $generator.Dispose()
    }
    $token = ([BitConverter]::ToString($bytes) -replace '-', '').ToLowerInvariant()
    [IO.File]::WriteAllText($tokenPath, $token)
    Invoke-Gcloud secrets create $AdminSecretName `
        --project $ProjectId `
        --replication-policy automatic `
        --data-file $tokenPath `
        --quiet
}
elseif (-not (Test-Path -LiteralPath $tokenPath)) {
    New-Item -ItemType Directory -Path (Split-Path -Parent $tokenPath) -Force |
        Out-Null
    Invoke-Gcloud secrets versions access latest `
        --secret $AdminSecretName `
        --project $ProjectId `
        --out-file $tokenPath
}

Invoke-Gcloud secrets add-iam-policy-binding $AdminSecretName `
    --project $ProjectId `
    --member "serviceAccount:$serviceAccount" `
    --role "roles/secretmanager.secretAccessor" `
    --quiet

$secretVersionPath = & gcloud secrets versions list $AdminSecretName `
    --project $ProjectId `
    --filter "state=ENABLED" `
    --sort-by "~createTime" `
    --limit 1 `
    --format "value(name)"
if ($LASTEXITCODE -ne 0 -or -not $secretVersionPath) {
    throw "No enabled admin token secret version was found."
}
$secretVersion = ($secretVersionPath -split '/')[-1]

# Guest links are hashed and expiring, so an empty list is the safe starting
# state. `guest-publish` replaces this version whenever a link is issued or
# revoked; a deploy must never roll that list backwards, so an existing secret
# is reused as-is rather than reset.
if (-not (Test-Gcloud secrets describe $GuestSecretName --project $ProjectId)) {
    $emptyGuestList = Join-Path ([IO.Path]::GetTempPath()) "wrightbi-guest-tokens.json"
    [IO.File]::WriteAllText($emptyGuestList, "[]")
    try {
        Invoke-Gcloud secrets create $GuestSecretName `
            --project $ProjectId `
            --replication-policy automatic `
            --data-file $emptyGuestList `
            --quiet
    }
    finally {
        Remove-Item -LiteralPath $emptyGuestList -Force -ErrorAction SilentlyContinue
    }
}

Invoke-Gcloud secrets add-iam-policy-binding $GuestSecretName `
    --project $ProjectId `
    --member "serviceAccount:$serviceAccount" `
    --role "roles/secretmanager.secretAccessor" `
    --quiet

$guestVersionPath = & gcloud secrets versions list $GuestSecretName `
    --project $ProjectId `
    --filter "state=ENABLED" `
    --sort-by "~createTime" `
    --limit 1 `
    --format "value(name)"
if ($LASTEXITCODE -ne 0 -or -not $guestVersionPath) {
    throw "No enabled guest token secret version was found."
}
$guestVersion = ($guestVersionPath -split '/')[-1]

if ($PublishDatabase) {
    Write-Output "Publishing the local database to gs://$BucketName/$ObjectName"
    Push-Location $pipelineRoot
    try {
        python -m wrightbi.cli publish-database `
            --bucket $BucketName `
            --object $ObjectName
        if ($LASTEXITCODE -ne 0) {
            throw "Database artifact publish failed with exit code $LASTEXITCODE"
        }
    }
    finally {
        Pop-Location
    }
}
else {
    Write-Output "Skipping database publish. The nightly Cloud Run Job owns the"
    Write-Output "hosted artifact; pass -PublishDatabase to override with the local copy."
}

Push-Location $repoRoot
try {
    Invoke-Gcloud run deploy $ServiceName `
        --project $ProjectId `
        --region $Region `
        --source . `
        --service-account $serviceAccount `
        --allow-unauthenticated `
        --ingress all `
        --execution-environment gen2 `
        --port 8080 `
        --memory 1Gi `
        --cpu 1 `
        --concurrency 20 `
        --timeout 300 `
        --min-instances 0 `
        --max-instances 1 `
        --set-env-vars "WRIGHTBI_GCS_BUCKET=$BucketName,WRIGHTBI_GCS_OBJECT=$ObjectName,WRIGHTBI_DB=/tmp/wrightbi.db,WRIGHTBI_GCS_REFRESH_SECONDS=300" `
        --set-secrets "ADMIN_TOKEN=$AdminSecretName`:$secretVersion,WRIGHTBI_GUEST_TOKENS=$GuestSecretName`:$guestVersion" `
        --quiet
}
finally {
    Pop-Location
}

& (Join-Path $PSScriptRoot "install_scheduled_task.ps1") `
    -At $NightlyAt `
    -GcsBucket $BucketName `
    -GcsObject $ObjectName
if ($LASTEXITCODE -ne 0) {
    throw "Nightly task update failed with exit code $LASTEXITCODE"
}

$serviceUrl = & gcloud run services describe $ServiceName `
    --project $ProjectId `
    --region $Region `
    --format "value(status.url)"
if ($LASTEXITCODE -ne 0 -or -not $serviceUrl) {
    throw "Cloud Run did not return a service URL."
}
$health = $null
for ($attempt = 1; $attempt -le 12; $attempt++) {
    try {
        $candidate = Invoke-RestMethod "$serviceUrl/readyz" -TimeoutSec 30
        if ($candidate.status -eq "ok") {
            $health = $candidate
            break
        }
    }
    catch {
        if ($attempt -eq 12) {
            throw
        }
    }
    Start-Sleep -Seconds 5
}
if (-not $health -or $health.status -ne "ok") {
    throw "Cloud Run readiness did not become healthy."
}

Write-Output "Cloud Run service: $serviceUrl"
Write-Output "Admin token is stored locally at: $tokenPath"
Write-Output "Health status: $($health.status)"
