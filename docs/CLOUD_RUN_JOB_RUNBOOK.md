# Cloud Run Job: nightly refresh (move the 4:30 AM job off the local machine)

Goal: run `wrightbi.cli refresh` on Google Cloud on a schedule instead of a
Windows Task Scheduler job on the owner's laptop. The job hydrates the current
published SQLite artifact from GCS, runs the ProfitSword / HE pulls, and
publishes the artifact back to the same bucket the live web service reads.

No em dashes. Follow the AGENTS.md logging protocol and append a DEVLOG entry
when done.

## What already exists (do not recreate)

- Project `capital-processor`, region `us-central1`.
- Web service `wrightbi` on Cloud Run (built from `./Dockerfile`).
- GCS artifact `gs://capital-processor-wrightbi/artifacts/wrightbi.db`.
- Web service account `wrightbi-dashboard@capital-processor.iam.gserviceaccount.com`
  (read-only `roles/storage.objectViewer` on the bucket). Leave it alone.

## What this runbook creates

- Artifact Registry repo `wrightbi` (if missing).
- Secret `wrightbi-config` holding the full `pipeline/config.json` (all source
  credentials). Mounted into the job at `/app/config.json`.
- Service account `wrightbi-refresh@capital-processor.iam.gserviceaccount.com`
  with write access to the bucket and read access to the config secret.
- Cloud Run **Job** `wrightbi-refresh` built from `Dockerfile.job`.
- Cloud Scheduler trigger `wrightbi-refresh-nightly` at 04:30 America/Chicago.

## Repo artifacts backing this (already committed)

- `Dockerfile.job` - batch image, entrypoint `scripts/job_entrypoint.sh`.
- `scripts/job_entrypoint.sh` - `hydrate-database` then `refresh --steps ...`.
- `cloudbuild.job.yaml` - builds the image with `Dockerfile.job`.
- `wrightbi.cli hydrate-database` - downloads the current artifact so the job
  builds on existing history rather than an empty DB.

STR is intentionally excluded from the default job steps (`financials gss daily
pace publish`). The weekly star files still land locally until the Power
Automate drop is pointed at GCS. Because the job hydrates from GCS first, any
STR the owner publishes locally is preserved across cloud runs.

---

## Steps

Run from the repo root with an authenticated gcloud (`gcloud auth login`,
`gcloud config set project capital-processor`). Commands use literal values so
they paste verbatim in PowerShell or bash.

### 1. Enable APIs

```
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com storage.googleapis.com cloudscheduler.googleapis.com --project capital-processor
```

### 2. Artifact Registry repo (skip if it already exists)

```
gcloud artifacts repositories create wrightbi --repository-format=docker --location=us-central1 --description="Wright.BI images" --project capital-processor
```

### 3. Store config.json as a secret

The job reads credentials from a mounted `config.json`, not from the image.

```
gcloud secrets create wrightbi-config --replication-policy=automatic --data-file=pipeline/config.json --project capital-processor
```

To update it later after editing `pipeline/config.json`:

```
gcloud secrets versions add wrightbi-config --data-file=pipeline/config.json --project capital-processor
```

### 4. Service account for the job

```
gcloud iam service-accounts create wrightbi-refresh --display-name="Wright.BI nightly refresh" --project capital-processor
```

### 5. Grant it bucket write + secret read

```
gcloud storage buckets add-iam-policy-binding gs://capital-processor-wrightbi --member="serviceAccount:wrightbi-refresh@capital-processor.iam.gserviceaccount.com" --role="roles/storage.objectAdmin" --project capital-processor
```

```
gcloud secrets add-iam-policy-binding wrightbi-config --member="serviceAccount:wrightbi-refresh@capital-processor.iam.gserviceaccount.com" --role="roles/secretmanager.secretAccessor" --project capital-processor
```

### 6. Build the job image

```
gcloud builds submit --config cloudbuild.job.yaml --substitutions _IMAGE=us-central1-docker.pkg.dev/capital-processor/wrightbi/wrightbi-refresh:latest --project capital-processor .
```

### 7. Deploy the Cloud Run Job

`--set-secrets` mounts the config secret as a file. Do not mount it at
`/app/config.json`: a Cloud Run secret volume mounts over the parent directory,
so mounting into `/app` shadows the `wrightbi` package and the entrypoint and the
container fails to start ("Application exec likely failed"). Mount it in its own
directory (`/config/config.json`) and point `config.load()` there with
`WRIGHTBI_CONFIG`.

```
gcloud run jobs deploy wrightbi-refresh --image us-central1-docker.pkg.dev/capital-processor/wrightbi/wrightbi-refresh:latest --region us-central1 --service-account wrightbi-refresh@capital-processor.iam.gserviceaccount.com --set-env-vars WRIGHTBI_DB=/tmp/wrightbi.db,WRIGHTBI_GCS_BUCKET=capital-processor-wrightbi,WRIGHTBI_GCS_OBJECT=artifacts/wrightbi.db,WRIGHTBI_CONFIG=/config/config.json --set-secrets /config/config.json=wrightbi-config:latest --max-retries 1 --task-timeout 3600 --memory 2Gi --cpu 1 --project capital-processor
```

### 8. Test it manually and watch it run

```
gcloud run jobs execute wrightbi-refresh --region us-central1 --wait --project capital-processor
```

Then confirm the artifact moved and the live site sees it:

```
gcloud storage objects describe gs://capital-processor-wrightbi/artifacts/wrightbi.db --format="value(generation,updated)" --project capital-processor
```

```
curl https://wrightbi-u3zy5zun5a-uc.a.run.app/readyz
```

`readyz` should report `status: ok` and, within ~5 minutes, a `generation`
matching the object above. If the execution failed, read logs:

```
gcloud run jobs executions list --job wrightbi-refresh --region us-central1 --project capital-processor
gcloud logging read "resource.type=cloud_run_job AND resource.labels.job_name=wrightbi-refresh" --limit 100 --project capital-processor --freshness=1h
```

### 9. Schedule it (04:30 America/Chicago)

Grant the job's service account permission to run the job, then create the
Scheduler trigger.

```
gcloud run jobs add-iam-policy-binding wrightbi-refresh --member="serviceAccount:wrightbi-refresh@capital-processor.iam.gserviceaccount.com" --role="roles/run.invoker" --region us-central1 --project capital-processor
```

```
gcloud scheduler jobs create http wrightbi-refresh-nightly --location us-central1 --schedule="30 4 * * *" --time-zone="America/Chicago" --uri="https://us-central1-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/capital-processor/jobs/wrightbi-refresh:run" --http-method POST --oauth-service-account-email wrightbi-refresh@capital-processor.iam.gserviceaccount.com --project capital-processor
```

Force one scheduled run to prove the trigger works:

```
gcloud scheduler jobs run wrightbi-refresh-nightly --location us-central1 --project capital-processor
```

If the trigger returns PERMISSION_DENIED on `:run`, grant the OAuth service
account `roles/run.developer` at the project level and retry.

### 10. Retire the local writer (after two clean cloud runs)

On the owner's machine, so the laptop and the cloud job do not both publish:

```
Disable-ScheduledTask -TaskName "Wright.BI Nightly Refresh"
```

Keep the repo and gcloud on that machine for manual STR loads: drop new star
files, then `python -m wrightbi.cli ingest-str-dir <folder> --only-new` and
`python -m wrightbi.cli publish-database`. The next cloud run hydrates from GCS
and inherits them.

---

## Redeploying after code changes

Rebuild the image (step 6) and redeploy the job (step 7). Everything else
persists. To add STR to the cloud job once star files land in a GCS prefix,
set `--set-env-vars ...,REFRESH_STEPS="financials gss daily pace str publish"`
and add a sync of that prefix into the job (future work).

## Rollback

The job only writes the GCS artifact via `publish-database`, which uploads a
validated backup as a new object generation. To roll back, restore a prior
generation of `artifacts/wrightbi.db` (object versioning) or republish from a
known-good local database. Pause automation with:

```
gcloud scheduler jobs pause wrightbi-refresh-nightly --location us-central1 --project capital-processor
```
