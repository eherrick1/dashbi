# Dev Log

Newest entries at the top. Append a dated entry when you finish a unit of work. Keep it
factual: what changed, why, and anything the next person needs to know. No em dashes.

---

## 2026-08-27

### STR star report for week ending 2026-08-22 loaded and published
Operational run, no code change. Loaded `WrightInvestmentsInc_20260816.xlsx`
(the only file in the drop folder not already audited) and published the
artifact. Live now: generation `1787858266957579`, `readyz` ok.

- **Hydrate before publishing a local STR load.** The local database had not
  been touched since its 2026-08-21 publish, while the nightly cloud job had
  moved the GCS artifact on six days of financials, GSS, daily, and pace.
  Publishing the local copy straight up would have rolled the live site back to
  the 21st. Ran `hydrate-database` first, then `ingest-str-dir --only-new`, then
  `publish-database`. `publish_database` has no staleness guard of its own, so
  this ordering is the only thing preventing that regression. Anyone loading STR
  by hand should treat hydrate as step one, not an optional step.
- **The star passwords live in `pipeline/.env`, not `config.json`.** The values
  in `config.json` are stale and no longer decrypt any weekly file, including
  ones that loaded fine in August. `config.load` reads `.env` from the pipeline
  directory of the checkout it is running in, so a git worktree has no `.env`
  and silently falls back to the stale config values. The failure looks exactly
  like STR rotating the password: `InvalidKeyError: The file could not be
  decrypted with this password` on every file. If a load fails that way, check
  which checkout you are in before assuming the password changed. Worth
  removing the dead `str.weekly_password` and `str.monthly_password` keys from
  `config.json` so there is one source of truth.
- **Data notes.** 21 rows, `fact_market` 1586 to 1607, week and MTD grains both
  ending 2026-08-22. The weekly file is named for the Sunday, so `_20260816`
  carries the week ending the 22nd. Ten hotels in the week rather than eleven:
  LKP - Grand Adirondack is absent, which is its existing pattern in the star
  file (it also missed 07-18 through 08-08) and not something this load caused.
- **Backup.** Pre-hydrate copy of the local database saved as
  `pipeline/data/wrightbi.db.bak-before-str-20260827`. Prior GCS generation
  `1787823398010676` is still available through object versioning if a rollback
  is needed.
- **Still missing.** The drop folder has nothing for the week ending 2026-08-29
  yet, and no August monthly file. Both are expected later, so the dashboard is
  current as of the 22nd rather than fully caught up to today.

---

## 2026-08-17

### Pre-ship review of the in-flight working tree
Reviewed everything sitting uncommitted before committing it. Five fixes, all
folded into the same commit as the code they correct, since none of it had been
published yet. Suite is 98 passed, and it now passes with or without
`pipeline/config.json` present.

- **Range flow-through disagreed with the view.** `_aggregate_hotel_range` zeroed
  `flow_through` whenever the revenue variance was inside the 100 dollar
  deadband, but `vw_scorecard_metrics` gates only `gop_efficiency` on that
  deadband. `flow_through` there is a plain
  `COALESCE(delta / NULLIF(delta, 0), 0)`, so a small non-zero variance reported
  a real ratio in single-month mode and zero in range mode. Now `_div0`.
- **Partial prior-year coverage inflated the range comparison.** The last-year
  sums skipped months that had no prior-year actual, then compared that shorter
  span against a full-range current. Three months of this year against one of
  last indexes near 1.8 and wrongly scores both last-year points. A range now
  requires prior-year data in every month or drops the comparison entirely, and
  `has_last_year` means all months rather than any.
- **A guest-only deployment served wide open.** `require_api_token` returned
  early when `ADMIN_TOKEN` was empty, so a deployment given
  `WRIGHTBI_GUEST_TOKENS` and no admin token ignored the list it was told to
  enforce. Either credential now turns auth on. The genuinely unconfigured case
  still stays open for local work, and that is covered by its own test.
- **A guest entry with no expiry crashed startup with a bare KeyError.**
  `auth.parse` indexed `item["expires"]` before the validator saw it, defeating
  the module's promise to fail loudly with a readable message. Now `.get`.
- **`WRIGHTBI_STR_DIR` did not work without a config file.** It is applied inside
  `config.load`, which raises when there is no `config.json`, so the documented
  override could not rescue a checkout that lacked one. `report_directory` reads
  the variable directly first. This is also what made
  `test_str_source_reports_new_files_waiting_in_the_drop_folder` fail in a clean
  checkout while passing locally.

Also corrected the closing note in the 2026-08-11 entry below: the
`test_outlook_returns_values_percentages_and_freshness_policy` failure was not a
regression from in-flight edits. Excluding the in-progress month from
`forecast_refresh_required` is deliberate and documented in `query.py`; the test
still asserted the old rule. It now covers both sides, a forward month requiring
a refresh and the current month exempt.

`scorecard_range` had no tests at all despite being the most intricate new code
in the tree, a Python re-implementation of the view's scoring. Added three:
weighted aggregation, the flow-through deadband, and partial prior-year
coverage. Verified against live data as well, where the three-month range
reconciles exactly to the sum of the monthly endpoint for all 11 hotels.

### Out-of-order rooms on the Daily pulse calendar
- **What changed.** DailyExtended item tag `I00636` (Out of Order Rooms #) now
  ingests into a new `fact_room_daily.out_of_order_rooms` column. `daily_pulse`
  returns `actual_out_of_order_rooms` and derives `actual_sellable_rooms` and
  `actual_sellable_occupancy`. Each hotel calendar tile shows a small amber
  "N OOO" tag on the rooms line, with a hover title giving sellable rooms and
  sellable occupancy. The dialog header line carries the month total, nightly
  average, and peak night.
- **Why.** `available_rooms` (RMAVL) is full physical inventory and does not net
  out rooms posted out of order, so the calendar was reporting occupancy against
  rooms that could not be sold. PPK - Four Points Memphis East ran 1,176
  out-of-order room nights in July 2026 against 3,844 available, which is the
  difference between a 30 percent month and a 42 percent month on sellable
  rooms. Without the count, that reads as a demand problem.
- **Data notes for the next person.** Only the actual scenario is trustworthy.
  Budget returns nothing, because budgets do not plan rooms out of order. The
  pipeline pulls with `includeZeroes=N`, so ProfitSword omits the tag entirely
  on days with nothing out of order. The normalizer therefore reads an absent
  tag as 0.0 and reserves NULL for rows loaded before collection started. The UI
  respects that split: NULL months say "Out-of-order rooms not loaded for this
  month" instead of claiming zero. Verified the daily sum reconciles exactly to
  the monthly P&L stat (PPK July 2026: 1,176 both ways).
- **Do not trust forecast I00636.** On a snapshot pull for a past stay date the
  forecast dataset mirrors actual, which looks usable. On the forward forecast
  pass it returns negative values (observed -24 to -38 at site 054 for August
  2026), so on forward nights it behaves as an adjustment line rather than an
  inventory count. Carrying it onto forecast tiles was tried and reverted: it
  produced 124 - (-38) = 162 sellable rooms at a 124-room hotel. `daily_pulse`
  now rejects a negative count outright, and forecast tiles say nothing about
  inventory rather than claiming zero. A regression test covers the negative
  case. Anyone extending this to forward nights needs a different source.
- **Calendar states.** Posted night with rooms out shows the tag. Posted month
  with no rooms out says "No rooms out of order". Posted month with no statistic
  says "not loaded for this month". A month still in the future says nothing at
  all, because a forward month is not a collection gap. All four verified live.
- **Deployment gotcha.** The web app serves a read-only GCS artifact and never
  calls `init_db()`, so it does not migrate. Deploying the image before the
  refresh job republishes would otherwise break the entire Daily pulse view with
  "no such column". `daily_pulse` now probes `PRAGMA table_info` and selects
  NULL when the column is absent, so an old artifact degrades to "not loaded"
  instead of failing. A regression test covers it.
- **Owner step left.** History is not backfilled. Re-run
  `python -m wrightbi.cli ingest-profitsword-daily --start ... --end ...`
  (31-day maximum per call) across 2025-07-01 to date, then publish. Verified in
  a scratch copy of the live database, not in `pipeline/data/wrightbi.db`.
- **Rebased onto `deploy/cloud-run-nightly-refresh`.** This work started from
  `master` at 2354252 and was four commits behind, including `4a32a2a`, which
  restructured the same calendar tile branch into actual, forecast, and empty.
  The out-of-order tag now sits inside the actual branch. Not deployed.

### Deployed, backfilled, and one footgun defused
Live: service revision `wrightbi-00028-jht`, artifact generation
`1786984020188057`, `origin/master` at `f7cd574`. Nightly Scheduler untouched
and still ENABLED at 04:30 America/Chicago.

- **Backfilled the whole history.** Hydrated the published artifact, re-ingested
  `--scenarios actual` for each month from 2025-07 through 2026-08, and
  republished. All 4,532 actual nights now carry a value, up from 77. Actuals
  only: that is the scenario the statistic is trustworthy in, and window-replace
  is scenario-scoped so budget and forecast rows were never touched. Ten seconds
  per month, no row growth, `quick_check` ok, and no night where out-of-order
  exceeds available rooms.
- **The negative-value guard earned its place.** Across the full backfilled
  history the actual scenario never goes below zero, while forecast holds 72
  negative values ranging to -41. That is the split the query layer already
  assumes. Anyone tempted to widen this to forecast should read those 72 rows
  first.
- **Portfolio signal worth noticing.** 12,956 out-of-order room nights since
  2025-07, and PPK is 8,813 of them, peaking at 57 rooms of 124 in one night.
  Monthly out-of-order roughly doubled between 2025 and 2026, from 550 to 800 a
  month up to 1,200 to 1,550. HMB is a distant second at 1,896.
- **`deploy_cloud_run.ps1` published the local database on every deploy.** That
  was safe while the laptop was the only writer. It is not safe now: the Cloud
  Run Job refreshes and publishes nightly, so the hosted artifact is routinely
  newer, and an unconditional publish would roll production data back to
  whenever this machine last ran. The publish is now behind an opt-in
  `-PublishDatabase` switch and the script says which mode it took. This deploy
  used `gcloud run deploy --source .` directly for that reason, omitting
  `--set-env-vars` and `--set-secrets` so the admin and guest token wiring
  carried forward untouched.
- **Two process notes.** The job's first execution failed because runbook step 7
  was read from a stale worktree copy that still mounted the config secret at
  `/app/config.json`, which shadows the whole app directory. The corrected
  `/config/config.json` form is in the current runbook and in blocker 2 of the
  2026-07-16 entry below. Nothing was deployed from that failure and no data was
  touched. Separately, Git Bash mangles `/tmp` and `/config` paths in gcloud
  arguments exactly as blocker 5 describes, so every gcloud call here went
  through PowerShell.

### Deploy sequencing, resolved
- Asked to deploy mid-session and did not, because the branch was not
  self-consistent: the committed frontend called `/api/v1/daily/latest`,
  which existed only in the owner's uncommitted `api.py`, and roughly 688
  uncommitted lines sat alongside it. `deploy --source .` ships the working
  directory, so any deploy would have dropped that work.
- Resolved by reviewing and committing the in-flight tree first. Both
  concerns are gone: the route ships with its caller, and nothing of
  substance is left uncommitted.
- Deploying this needs two images, not one. The web service carries the
  query and calendar changes; the Cloud Run Job (`Dockerfile.job`, runbook
  steps 6 and 7) carries the ingest changes. Without the job, the
  out-of-order column is never populated going forward and every month
  reads as not loaded no matter what the web service is running.

---

## 2026-08-11

### Revocable, expiring guest links (GUEST-ACCESS)
Added a second class of API credential so somebody can be sent a view-only link
without handing out `ADMIN_TOKEN`. Owner access is unchanged.

What changed:

- `pipeline/wrightbi/auth.py` (new). Mints a 32-byte urlsafe token, hashes it with
  SHA-256, and builds one published record of name, hash, issued date, expiry date,
  and note. Verification compares the supplied hash against every entry with
  `hmac.compare_digest` and reports valid, expired, or unknown.
- `api.py` accepts `ADMIN_TOKEN` first, then the guest list from
  `WRIGHTBI_GUEST_TOKENS`. The list is parsed once in `create_app`, so a malformed
  secret stops the revision from booting instead of silently serving with no guest
  access. Cloud Run keeps the previous healthy revision in that case. An expired
  but genuine token gets a 401 with code `access_expired` and its date; anything
  else gets the existing generic `unauthorized`.
- CLI: `guest-new`, `guest-list`, `guest-revoke`, `guest-publish`. The local master
  list is the ignored `pipeline/data/guest_tokens.json` and holds hashes only. The
  raw token is printed once inside the share link and is not recoverable, so a lost
  link is reissued rather than looked up.
- `guest-publish` adds a Secret Manager version and then runs
  `gcloud run services update` pinned to that exact version. Pinning matters:
  adding a secret version alone leaves already-running instances on the old list,
  so a revoked link would keep working until the next cold start. Pinning forces a
  new revision, which is what makes revocation immediate.
- Frontend: `dashboard.js` claims a `?t=` token before any state is read, saves it
  to `localStorage` like a typed one, and strips it from the URL with
  `history.replaceState`. The auth dialog paragraph is now `#authNote` so an
  expired guest sees why the link stopped working instead of a password box.
- `scripts/deploy_cloud_run.ps1` creates `wrightbi-guest-tokens` as an empty list
  on first deploy, binds the runtime service account as accessor, and mounts the
  newest enabled version. A deploy reuses an existing secret as-is; it must never
  roll the live list backwards over a revocation.

Follow-up fix the same day: `guest-publish` died with `WinError 2` on Windows.
`gcloud` there is `gcloud.cmd`, and `CreateProcess` only appends `.exe`, so a
bare `"gcloud"` in a `subprocess` argument list is never found. `_gcloud` now
resolves the real path with `shutil.which`, which honors `PATHEXT`, and exits
with a readable message instead of a traceback when the CLI is absent. Any
future `subprocess` call to a cloud CLI from this repo needs the same treatment.

Next person should know: expiry is inclusive of the last valid date. Guest access
is read-only because the API has no write endpoints, and the hosted UI already
hides ingest actions when it is serving the GCS artifact, so no separate
permission model was needed. Suite is 93 passed, 1 failed, and all 11 new auth
tests pass. That one failure,
`test_outlook_returns_values_percentages_and_freshness_policy`, is not from this
work: it passes on a clean HEAD checkout and fails as soon as the uncommitted
working-tree `query.py` is dropped in, so `forecast_refresh_required` is
regressed by in-flight query-layer edits that predate this item.

---

## 2026-07-16

### Cloud Run Job for the nightly refresh (DEPLOYED and scheduled)
Deployed the nightly refresh as Cloud Run Job `wrightbi-refresh` on project
`capital-processor` / region `us-central1`, triggered by Cloud Scheduler
`wrightbi-refresh-nightly` at 04:30 America/Chicago. Two clean cloud runs
completed: run 8 (manual `jobs execute`, artifact generation 1784234311765864)
and run 9 (Scheduler forced, generation 1784234803674850). `/readyz` on the live
web service reflects the latest generation. Pipeline suite was green first (71
passed).

Resources created: Artifact Registry repo `wrightbi`; secret `wrightbi-config`
(version 2 is the live one, see credential note below); service account
`wrightbi-refresh@capital-processor.iam.gserviceaccount.com` with bucket
`roles/storage.objectAdmin`, secret `roles/secretmanager.secretAccessor`, and
job `roles/run.invoker`; the Cloud Run Job; the Scheduler trigger. The read-only
web service account `wrightbi-dashboard` was left untouched.

Five blockers in the committed setup had to be fixed to make the job actually run.
The next person needs to know these:

1. Build context excluded the entrypoint. `.gcloudignore` and `.dockerignore`
   both excluded the whole `scripts/` directory (they were tuned for the web
   `./Dockerfile`, which does not need scripts), but `Dockerfile.job` does
   `COPY scripts/job_entrypoint.sh`. Changed the `scripts` line in both ignore
   files to `scripts/*` plus `!scripts/job_entrypoint.sh` so only the entrypoint
   is included.
2. Secret mount shadowed the app. Mounting the config secret at
   `/app/config.json` makes Cloud Run mount a volume over the whole `/app`
   directory, hiding the `wrightbi` package and the entrypoint. The container
   failed to start ("Application exec likely failed"). Fixed by mounting the
   secret in its own directory `/config/config.json` and adding a `WRIGHTBI_CONFIG`
   env override to `config.load()` (backward compatible; the web service does not
   set it). Runbook step 7 updated to match.
3. Secret held placeholder credentials. The committed `pipeline/config.json` has
   `REPLACE_ME` ProfitSword creds; the real creds live in `pipeline/.env`, which
   the local pipeline merges via `config.load()` but which is not present in the
   container. Stored the merged config (the exact `config.load()` output) as
   secret `wrightbi-config` version 2, so the job authenticates the same way the
   laptop does. Version 1 still has placeholders; `:latest` points to version 2.
   HE creds remain placeholders, which is fine because HE is not in the default
   job steps.
4. Token cache dir was not writable. `sources/profitsword.py` writes a token
   cache under `config.data_dir()` = `/app/data`, which the uid 10001 runtime
   user cannot create in the root-owned `/app`. Every data step failed with
   `PermissionError: /app/data`. Added `mkdir -p /app/data && chown 10001:10001
   /app/data` to `Dockerfile.job` before the `USER` switch. The DB itself is
   already repointed to `/tmp/wrightbi.db` via `WRIGHTBI_DB`.
5. Shell path handling. Passing `WRIGHTBI_DB=/tmp/wrightbi.db` through Git Bash
   mangles it (MSYS path conversion turned `/tmp` into the Windows temp path, and
   that mangled value overrode the Dockerfile ENV, so hydrate tried to mkdir a
   `C:/Users/...` path inside Linux). In PowerShell a bare comma-separated
   `--set-env-vars` value is parsed as an array and space-joined into one var.
   Deploy from PowerShell with the whole `--set-env-vars` value quoted as a single
   string. Runbook commands paste correctly in PowerShell that way.

Observation, not changed: `cmd_refresh` runs the `publish` step even when earlier
data steps fail. The two failed runs during bring-up still published the unchanged
hydrated database and advanced the GCS generation. `validate_database` guards
corruption, so this is safe, but a failed refresh advancing the generation with no
new data is a latent surprise. Left as is; flag if it matters later.

Local writer left enabled on purpose. The owner's Windows task "Wright.BI Nightly
Refresh" is still Ready. The two-clean-runs gate is met, but when asked, the owner
chose to leave it enabled for the night of 2026-07-16 as a fallback, so it was not
touched. That means both the laptop and the cloud job publish at 04:30 (redundant,
not harmful because each hydrates then republishes a validated artifact). To retire
it later: `Disable-ScheduledTask -TaskName "Wright.BI Nightly Refresh"`. Keep the
repo and gcloud on that machine for manual STR loads per the runbook.

Files changed in this change set (for code review). Code and config:
- `pipeline/wrightbi/config.py`: `config.load()` now honors a `WRIGHTBI_CONFIG`
  env var to repoint the config file, falling back to the old `_HERE/config.json`.
  Backward compatible; only the Cloud Run Job sets the var. This is the one
  application-code change.
- `Dockerfile.job`: create `/app/data` owned by uid 10001 before the `USER`
  switch so the ProfitSword token cache is writable under the non-root user.
- `.gcloudignore` and `.dockerignore`: replaced the blanket `scripts` exclusion
  with `scripts/*` plus `!scripts/job_entrypoint.sh`, so the job image build can
  COPY the entrypoint while still keeping the PowerShell helper scripts out of the
  build context.

Docs:
- `docs/CLOUD_RUN_JOB_RUNBOOK.md`: step 7 corrected to mount the secret at
  `/config/config.json` and set `WRIGHTBI_CONFIG`, with a note on why mounting at
  `/app/config.json` breaks container start.
- `docs/BACKLOG.md`: added the CLOUD-JOB item and marked it DONE with a completion
  checkpoint.
- `docs/DEVLOG.md`: this entry.

Not part of this change set. The working tree also shows three modified dashboard
files (`pipeline/wrightbi/static/dashboard.css`, `.../static/dashboard.js`,
`.../templates/dashboard.html`). Those are the earlier uncommitted STR v6 working
diff described in HANDOFF_PROMPTS, not this work. Review or commit them under that
checkpoint, separately from the Cloud Run Job change.

Cloud-side changes are not in git (they are gcloud provisioning, not code):
Artifact Registry repo `wrightbi`, secret `wrightbi-config` (version 2 holds live
credentials and is deliberately not in the repo), service account
`wrightbi-refresh` and its three IAM bindings, the Cloud Run Job, and the Cloud
Scheduler trigger. The full command sequence is in the runbook.

Reviewer callouts: (1) no automated test was added for the new `WRIGHTBI_CONFIG`
branch in `config.py`; the existing 71 tests still pass. Add one if the team wants
coverage on the override. (2) The publish-on-partial-failure behavior noted above
is pre-existing in `cmd_refresh`, not introduced here.

### Cloud Run Job for the nightly refresh (built, not yet deployed)
- Added a serverless path to move the 4:30 AM refresh off the owner's laptop,
  which is the sole writer today and silently misses runs when the machine is
  asleep (no refresh_run row for 2026-07-16; live artifact stuck at the
  2026-07-15 20:37 generation).
- New code: `hosting.hydrate_database()` downloads the current published GCS
  artifact into the local store, and a `wrightbi.cli hydrate-database` command
  wraps it. This lets an ephemeral job refresh on top of existing history
  instead of an empty database. Two hosting tests added.
- New container: `Dockerfile.job` (batch image) with `scripts/job_entrypoint.sh`
  running `hydrate-database` then `refresh --steps financials gss daily pace
  publish`. STR is excluded until the star files land in GCS; the job hydrates
  first so locally published STR is preserved. `cloudbuild.job.yaml` builds it.
- Runbook: `docs/CLOUD_RUN_JOB_RUNBOOK.md` has the full gcloud sequence (config
  secret mounted at /app/config.json, `wrightbi-refresh` service account with
  bucket objectAdmin + secret accessor, Cloud Run Job, Cloud Scheduler at 04:30
  America/Chicago, and retiring the local task).
- Verification note: the Linux dev mount served stale copies of the three edited
  files this session (the known truncation/lag gotcha), so the in-sandbox test
  re-run reflected pre-edit content. The on-disk files are correct. Run
  `python -m pytest -q` from `pipeline/` on Windows before deploying.

### STR Data v6 handoff consolidated
- Consolidated the complete owner-review sequence, file-by-file change inventory,
  deployment revision and artifact generation, browser/API/test evidence, known
  daily competitive-set limitation, remaining DailyExtended backfill, and exact
  source-control state into the current HANDOFF_PROMPTS entry.
- The Cloud Run source deployment contains the current eight-file working-tree
  diff, but those changes are not committed or pushed to GitHub. The next worker
  should review and commit this checkpoint before unrelated edits and must not
  deploy an older checkout over revision `wrightbi-00005-pz5`.
- Stopped the temporary local Flask server and verified nothing is listening on
  port 5087. Production remained healthy at revision `wrightbi-00005-pz5`, 100
  percent traffic, artifact generation `1784223847587114` ready.

### STR Data v6 deployed to Cloud Run
- Ran the idempotent `scripts/deploy_cloud_run.ps1` path after JavaScript,
  whitespace, active gcloud project, local token/database, and all 69 tests
  passed. It published database generation `1784223847587114`, retained the
  existing Secret Manager token, refreshed the 4:30 AM nightly task, and
  deployed revision `wrightbi-00005-pz5` with 100 percent traffic.
- Production `/readyz` reports status `ok`, artifact status `ready`, GCS mode,
  and the exact published generation. An authenticated market-period read
  returned 75 periods across month, week, and ytd grains. The pre-publish audit
  confirmed zero `demo_preview` rows in `fact_room_daily`.
- Authenticated live Chrome verified STR Data, reversible sorting, the explicit
  `3-week decline` badge, fitted-trend colors, 6/12/24/36 monthly choices, YTD
  year choices with no trailing control, selected-period KPI updates, adaptive
  chart labels, and all three STAR report metric sections. There were zero
  severe console messages.
- Live service: `https://wrightbi-u3zy5zun5a-uc.a.run.app`. The separate
  historical DailyExtended backfill remains an owner-side POLISH-PACK step; it
  is not required for STR market facts but determines rooms-revenue coverage in
  the hotel drill-down.

### STR tab v6: clear navigation and movement-streak labels
- Renamed the navigation tab from STR market to STR Data at owner request.
- Replaced ambiguous badges such as `down 3` with `3-week decline` or
  `3-month decline`; upward streaks use the matching increase wording. The
  badge means consecutive period-to-period movement in the selected metric,
  not index points or rank movement.
- JavaScript syntax and a live local browser check passed. The browser rendered
  STR Data, the real LKP badge rendered `3-week decline`, and there were zero
  severe console messages.

### STR tab v5: reversible sort, cadence controls, and selected-period KPIs
- Added an explicit Ascending or Descending control. Snapshot properties reverse
  by the selected metric with missing values kept last. In Trends, the same
  direction orders the fitted slopes lowest-first or highest-first; the unused
  Snapshot Sort by control is hidden there.
- Trailing choices now follow cadence. Weekly uses 8, 13, 26, and 52 periods;
  Monthly uses 6, 12, 24, and 36. Each cadence remembers its own selection in
  both the portfolio view and hotel overlay.
- YTD is now a Year selector with one choice per loaded year. It selects the
  latest available YTD record in that year, hides Snapshot/Trends and trailing
  controls, and fixes the context chart to monthly points from the selected
  year. Current data offers 2026 through May and full-year 2025.
- The hotel Analysis overlay now includes a Period selector. The header and all
  six KPI cards use that selected week or month instead of always showing the
  newest result. Opening an older portfolio period carries that date into the
  hotel and automatically chooses the smallest window that contains it.
- Corrected the dialog label-width rule so all desktop hotel controls remain on
  one compact row while mobile labels stay full width. Browser checks verified
  reversed sorting, both window sets, YTD year behavior, older-period carryover,
  KPI updates, and zero severe console messages. JavaScript syntax, Git
  whitespace, and all 69 tests pass.

### STR tab v4: familiar weekly report, contextual trend color, chart values
- Owner supplied classic and current STAR screenshots. The hotel overlay still
  defaults to Analysis and now offers an optional STAR report view using the
  familiar Occupancy, ADR, and RevPAR sections with My Property, Comp Set,
  Index, Total, percent change, and rank. Positive and negative changes use
  green and red issue-scanning colors, and any of the loaded weekly periods can
  be selected.
- The corporate workbook contains the exact hotel-level weekly Total fields but
  does not contain hotel-level Sunday-through-Saturday competitive-set data or
  Running 28 Days by day of week. The report states that boundary and does not
  synthesize the missing values. Connecting individual property STAR workbooks
  is the honest path to the complete screenshot layout.
- Trend matrix colors now compare each result with that hotel's least-squares
  fitted trend, not with the fixed 100 parity threshold. A metric-aware neutral
  band suppresses small noise; red means meaningfully below the hotel's trend,
  green means above, and tooltips show the residual.
- The hotel drill-down chart now draws point markers and numeric values on the
  selected property line. It labels every point through 13 periods and samples
  longer 26 and 52-period windows while always labeling the newest point.
- Browser checks covered 11 matrix rows, both trend directions and neutral
  cells, Analysis and STAR switching, Monthly-to-weekly report switching, all
  51 weekly choices, red negative changes, 52-period adaptive labels, and zero
  severe console messages. JavaScript syntax, Git whitespace, and all 69 tests
  pass.

### STR tab v3: trend matrix and hotel drill-down (owner review, same day)
- Owner feedback on the mini-chart grid: too hard to digest. Direction: a
  scorecard-like side-by-side, RGI default; a real per-hotel drill-down with
  comp set and rooms revenue actual/budget/forecast; and no portfolio roll-up
  numbers because each hotel stands alone.
- Trends view is now a matrix: hotels as rows, trailing periods as columns,
  cell = metric value tinted teal at/above 100 and red below (index metrics;
  RevPAR/Occ/ADR render neutral). Worst trend first by least-squares slope,
  slope arrow column at the right edge, 3+ streak badge on the hotel name.
  Metric select on the panel; the 8/13/26/52 window picker carries over.
- Hotel drill-down: clicking a hotel name anywhere in the STR tab opens a
  full-screen overlay workspace with its own weekly/monthly toggle and window
  picker; KPI strip for the latest period (property vs comp set plus MPI/ARI/
  RGI with rank); one large trend chart with a metric select (property vs comp
  set, or index vs parity); a period-by-period market table; and a rooms
  revenue table (actual, budget, forecast, variances) summed from nightly
  ProfitSword facts over the exact STR windows, with a days-coverage column
  that flags partial periods.
- New query market_hotel() and endpoint /api/v1/market/hotel. Revenue windows
  come from fact_room_daily, so weekly actual/budget/forecast aligns to star
  report weeks exactly. Until the daily backfill runs, the revenue table is
  empty and says so; the coverage column guards against partial-week reads.
- Portfolio summary cards now render only when one property is filtered; the
  averaged all-hotel numbers are gone per owner direction.
- 69 tests pass (new market_hotel test). jsdom smoke: matrix 11x13 with parity
  tinting and streak flags, drill-down KPIs/chart/tables, weekly-monthly
  switching inside the dialog, snapshot opener intact.

### STR Trends view: per-hotel diagnosis grid (owner follow-up, same day)
- Owner direction: the STR tab must answer "which hotels are trending down in
  RGI, or up in MPI/ARI" at a glance, without losing the snapshot view.
- Added a Snapshot / Trends toggle on the STR tab. Trends replaces the table
  and charts with a small-multiples grid: one mini-chart per hotel with MPI,
  ARI, and RGI lines (RGI heaviest) against the dashed parity line.
- Cards sort worst-trending first by the Sort by metric (index metrics only;
  falls back to RGI). Each card carries three slope chips (least-squares
  points per week or month, up/down arrows) and streak flags when an index
  has moved the same direction 3+ consecutive periods. Cards with a 3+ RGI
  down-streak get a red border; 3+ up gets teal.
- Trailing window picker (8 / 13 / 26 / 52 periods) shows only in Trends and
  refetches the trend series. Defaults to 13.
- Verified via jsdom against the live store: 11 cards, correct sort, streak
  flags, window switching, sort-metric switching, snapshot restores intact.
  First real run flagged JHW (Jackson Hole) as worst RGI trend, -7.5 pts/wk
  over 13 weeks, which is exactly the intended use.

### STR-WEEKLY-TAB complete: STR market view built from the revenue manager's tool
- Heather's STR dashboard arrived (sample.data/STAR Dashboard Files.zip). Kept her
  layout ideas (summary cards, sortable property table with expandable comp set
  rows, MPI/ARI/RGI parity chart, trend lines) but restyled everything to the
  Wright.BI design language per the owner. Her tool embeds data in the HTML; ours
  reads only from the query layer, so it refreshes with the nightly pipeline and
  already shows fresher data (weeks through Jul 11, 2026) than her copy (May 30).
- Query layer: market_periods(), market(), market_trend() over fact_market
  (grains week, month, ytd; active hotels only). API: /api/v1/market/periods,
  /api/v1/market, /api/v1/market/trend. Units preserved from the star reports:
  percent numbers, base-100 indexes, "n of m" rank text.
- Frontend: new "STR market" tab. Grain toggle (Weekly / Monthly / YTD), period
  select, sort select, six summary cards (Occ, ADR, RevPAR, MPI, ARI, RGI with
  above-parity count), property table with per-cell change badges and expandable
  comp set rows, MPI/ARI/RGI grouped bar chart against a dashed parity line, and
  a trailing-13-period trend chart (portfolio: all-hotel lines plus bold average;
  single hotel: property vs comp set). The global property filter applies.
- Not built: 4W/12W and T12 rolling aggregates from her tool. fact_market does
  not carry those grains and STR indexes cannot be honestly averaged from weekly
  rows without denominators. If wanted, ingest them from the star reports later.

### Density redesign: fit on one screen, owner direction
- Owner direction: dashboards should be reviewable without scrolling; he kept
  losing the filter context while scrolling between parameters and numbers.
  Decisions: sticky filter bar, tighter spacing on all tabs, laptop-first budget.
- The view tabs and global filters (period, property, refresh) now live in a
  single command bar that sticks to the top of the viewport on scroll.
- Compressed the chrome everywhere: topbar 74 to 48px, hero title block roughly
  180 to 60px, summary cards 125 to 64px min-height, control heights 43 to 32px,
  table cells 13/14 to 7/10px padding, chart heights 190 to 150px.
- Every table header is now sticky within its scroll container, and the shared
  monthly table scrolls internally (max-height on .table-scroll) instead of
  growing the page. Existing per-view scroll budgets retuned for the shorter
  chrome (daily, cpor, outlook).
- POLISH-PACK item shipped code-side: the Scorecard period select now defaults
  to the current calendar month when it is loaded. Redeploy and the daily
  backfill remain owner-side.

### Verification and gotchas
- 68 tests pass (4 new: market query trio and API contract). node --check clean.
- No headless browser is available in this sandbox (network allowlist), so
  rendering was verified with a jsdom smoke test against a live Flask instance
  and the real store: STR tab renders 11 properties, 51 weekly periods, cards,
  both charts, comp set expand, grain toggle, and hotel filtering.
- A standalone design preview with embedded data was generated for owner review
  outside the repo (WrightBI_design_preview.html in the session outputs).
- Mount truncation bit twice more (query.py, api.py truncated mid-write by the
  file tool). Recovered by rewriting via shell heredocs and verifying with
  py_compile plus grep of the expected tail. Same gotcha as documented on 07-15.

---

## 2026-07-15 (evening owner review of the hosted release)

### Live review, sign-in fixes, and verified diagnosis of the "only Daily works" report
- Independently reviewed the day's seven delivered packages: 64 tests pass, the
  Cloud Run service answers /readyz with a ready artifact, the nightly 4:30 AM
  task is registered, and the store carries scheduler ledgers and one Daily
  Pulse night (2026-07-14).
- Restored the STR password lines that HEAD's .env.example had lost and
  documented the new webhook and GCS variables.
- Owner reviewed the hosted dashboard live. Daily Pulse approved as-is.
- Diagnosed the owner-reported "only Daily works": the pre-sign-in bootstrap
  fetches (periods, hotels) failed with 401 and were never retried, starving
  every tab except Daily. Fix: successful sign-in now reloads the app.
  Verified Scorecard and CPOR Explorer live on Cloud Run after the fix logic.
- Auth usability decisions by the owner: the dashboard secret persists in
  localStorage (enter once per device, not per tab) and the UI calls it a
  password, not a token ("Sign in" button, "Enter the dashboard password").
- All three fixes are committed and require one redeploy to go live. Existing
  signed-in browsers only need a manual refresh.

### Known small follow-ups (not blocking)
- Scorecard period select still defaults to the newest loaded month (Dec 2026
  forecast); it should default to the current calendar month.
- fact_room_daily holds only 2026-07-14; run
  `python -m wrightbi.cli ingest-profitsword-daily --start 2026-01-01 --end 2026-07-14`
  once from the owner's machine to backfill the Daily month grids, then publish.

## 2026-07-15 (HOSTING complete)

### Wright.BI production service released
- Added the non-root Python 3.12 and gunicorn image, safe build exclusions, fail-closed
  GCS artifact bootstrap, periodic generation refresh, atomic replacement, hosted
  readiness metadata, consistent SQLite publisher, and nightly publish integration.
- Added separate Docker and gcloud source exclusions. The verified future upload list
  contains 25 deployable files and excludes the PBIX, local database, token, configs,
  licensed reports, tests, and working docs.
- Added and exercised the idempotent Cloud Run deployment script. It provisions
  uniform-access storage, a read-only service identity, pinned Secret Manager bearer
  token, artifact, source deployment, health checks, and the local scheduled publisher.
- Deployed revision `wrightbi-00003-7h9` with 100 percent traffic at
  `https://wrightbi-u3zy5zun5a-uc.a.run.app`. Readiness reports a valid GCS generation;
  unauthenticated API calls return 401 while the public shell remains reachable.
- Hosted reconciliation returned all 11 active hotels, all 11 July 14 Daily Pulse
  rows, and all 11 July rooms-expense CPOR rows. Authenticated Chrome verified Daily,
  CPOR, the shared hotel workspace, responsive width, and zero severe console messages.
- Published generation `1784139783220382` after the final revision and confirmed the
  already-running service adopted it on the five-minute poll without a redeploy while
  readiness stayed healthy. This verifies the actual nightly artifact handoff.
- Fixed activation findings in the durable code: full gcloud instance flag names,
  non-throwing resource probes, edge-propagation readiness retries, lazy database-path
  fallback evaluation for the non-root image, and an empty favicon response.
- All 64 tests, Python and JavaScript syntax, JSON parsing, PowerShell parsing, Git
  checks, Cloud Build, hosted readiness, API auth, live data reconciliation, and browser
  checks pass. HOSTING is DONE and its lock is released. The fixed stage-one work order
  is complete; STR-WEEKLY-TAB remains externally blocked on the owner's design artifact.

## 2026-07-15 (HOSTING in progress)

### Cloud deployment package claimed by /root
- Claimed HOSTING after SCHEDULER completion in local commit `c719c9a`. The weekly STR
  tab remains blocked on the owner's design artifact.
- The durable target is the existing stage-one Cloud Run design in ARCHITECTURE: one
  read-only Flask and gunicorn service with app-level bearer auth and a SQLite database
  artifact, leaving Cloud SQL as a later multi-writer option.
- This pass will close packaging, runtime configuration, artifact retrieval, health,
  deployment, and operator-runbook gaps. Other agents should not edit deployment
  files, runtime database bootstrap, hosting docs, or related tests while this lock is
  active.

### Hosting package checkpoint
- Added a non-root Python 3.12 and gunicorn container that binds Cloud Run's injected
  port, plus a narrow build context that excludes local data, credentials, licensed
  reports, tests, and the legacy PBIX.
- Added a GCS artifact manager that downloads to a temporary file, validates SQLite
  integrity and required read objects, atomically replaces the serving database, and
  periodically checks object generations while retaining the last valid artifact on
  transient refresh failures. Hosted health exposes only safe artifact status.
- Added a consistent SQLite backup publisher and optional nightly publish step. Local
  publishing can use ADC or the current gcloud user token; hosted reads use the Cloud
  Run service identity. Thirty-three focused hosting, API, CLI, and configuration
  tests pass.
- Added an idempotent deployment script for the bucket, service account, pinned admin
  token secret, artifact, Cloud Run source deployment, health check, and nightly task
  update. PowerShell parsing and its `-WhatIf` plan pass. No cloud resources have been
  created by this package yet.

### Live Cloud Run checkpoint
- Provisioned uniform-access bucket `capital-processor-wrightbi`, read-only service
  account `wrightbi-dashboard`, Secret Manager secret `wrightbi-admin-token`, and the
  validated 68 MB `artifacts/wrightbi.db` object. The admin token is also retained only
  in ignored local `pipeline/data/cloud_admin_token.txt` for browser access.
- Deployed `wrightbi-00003-7h9` in `us-central1` with one 1 GiB instance maximum,
  20-request concurrency, the pinned secret version, and 100 percent traffic. Public
  HTML and readiness are reachable; API reads require the bearer token.
- Fixed two activation findings before the final revision: gcloud requires the full
  min/max instance flag names, and `config.db_path()` eagerly created its local default
  even when the hosted path override was set. The deployment health probe now retries
  edge propagation through `/readyz`.
- Hosted reconciliation returns ready artifact generation `1784139461437323`, 11
  active hotels, 11 July 14 Daily Pulse rows, and 11 July rooms-expense CPOR rows.
  Authenticated Chrome verified Daily, CPOR, the shared hotel workspace, 500-pixel
  responsive width, and zero severe console messages.
- Updated the enabled 4:30 AM task with the bucket and object. Its dry run now shows a
  sixth publish step after all source refreshes. Final full-suite and documentation
  checks remain before releasing HOSTING.

## 2026-07-15 (SCHEDULER complete)

### Nightly refresh activated
- Added `refresh` and `refresh-status` with deterministic date windows for current-year
  financials and GSS, prior-night Daily Pulse, 180-day active-hotel pace, and new STR
  filenames. Independent steps continue after failures, finish with a nonzero process
  status, write raw-pull outcomes and a durable run and step ledger, and can notify an
  optional webhook configured only through ignored local environment state.
- Added the PowerShell runner and idempotent Task Scheduler installer. The runner uses
  the resolved repo and Python paths and writes timestamped ignored logs. Dry-run,
  intentional failure, installer `-WhatIf`, and PowerShell syntax checks pass.
- Full live refresh run 1 completed all five sources in 81 seconds. Follow-up run 2
  confirmed pace calls only the 11 active hotels, and run 3 confirmed 63 audited STR
  files are skipped without parsing. The store holds complete step outcomes and
  scheduler audits for these runs.
- Registered and verified the enabled `Wright.BI Nightly Refresh` task for 4:30 AM
  local time. It starts when the machine becomes available, retries three times at
  15-minute intervals, limits execution to three hours, and ignores overlapping runs.
  It uses the current user's interactive limited session; the next run is July 16.
- Python compilation, JSON and PowerShell parsing, Git checks, and all 56 tests pass.
  SCHEDULER is DONE and its lock is released. STR-WEEKLY-TAB remains blocked, so
  HOSTING is the next fixed-order package.

## 2026-07-15 (SCHEDULER in progress)

### Unattended refresh package claimed by /root
- Claimed SCHEDULER after CPOR-EXPLORER completion in local commit `093bac4`.
  The weekly STR tab remains blocked on the owner's design artifact.
- Scope is one testable refresh orchestrator for the currently available live feeds:
  ProfitSword financials, GSS, prior-night Daily Pulse, booking pace, and the STR drop
  directory. It will record durable run and step outcomes, return a failing process
  status for alerting, and include a Windows Task Scheduler installation path.
- Hotel Effectiveness is intentionally excluded while paid API access is declined.
  Other agents should not edit the scheduler, refresh-run storage contract, related
  CLI and tests, or scheduler documentation while this lock is active.

### Refresh orchestrator checkpoint
- Added a dated five-step refresh plan, durable run and step status, raw-pull outcome
  audits, nonzero failure handling after all independent steps are attempted, optional
  failure webhook delivery, and incremental STR filename detection.
- Added PowerShell runner and installer scripts. The runner resolves the repo and
  pipeline paths itself and writes ignored timestamped logs. Its dry run and the task
  installer's `-WhatIf` path both completed successfully; no task has been registered.
- Ten focused CLI and configuration tests pass. The next check is one controlled live
  run through the exact PowerShell entry point before the package is documented and
  released.

### Live scheduler checkpoint
- The exact PowerShell runner completed full live refresh run 1 in 81 seconds. All
  five steps succeeded: 96,245 financial results, 504 guest-score rows, 33 Daily
  Pulse rows across 11 hotels and three scenarios, 1,516 private pace aggregates,
  and 22 market rows from the one unaudited STR workbook.
- Reconciliation found the existing pace command called all 13 known ProfitSword
  sites. Limited its unattended default to the 11 active hotels and verified the
  correction in successful run 2 with 1,297 private aggregates. Run 3 then confirmed
  that all 63 audited STR files are skipped with zero parsing work.
- The live store has complete durable run and step outcomes plus five scheduler audit
  rows for the full run. The Windows task is still intentionally not registered.

## 2026-07-15 (CPOR-EXPLORER complete)

### Flexible weighted cost comparison released
- Added the production CPOR Explorer with curated favorites, full-catalog search,
  item-tag selection chips, contiguous month controls, the total-item double-counting
  guard, optional global hotel filtering, and an all-hotel weighted comparison table.
  The browser displays API values directly and links each property into the shared
  hotel workspace.
- Made current, budget, and prior-year CPOR unavailable when any selected item-month or
  occupied-room month is missing. This closes the last partial-range ambiguity while
  preserving weighted `SUM(cost) / SUM(rooms)` math and server-side guardrails.
- Separated `workspace_hotel_id` from the CPOR `hotel_id` filter in URL state. Opening,
  refreshing, and closing a hotel workspace now preserves the original comparison and
  repeated item tags. Live Chrome verified 11-hotel and one-hotel paths, deep-link
  reopening, safe close behavior, total-item selection blocking, full-catalog search,
  responsive width, and zero severe console messages.
- JavaScript syntax, Python compilation, Git whitespace and prose checks, and all 51
  tests pass. CPOR-EXPLORER is DONE and its shared-file lock is released. The weekly
  STR tab remains blocked on the owner's design artifact, so SCHEDULER is the next
  unblocked fixed-order package.

## 2026-07-15 (CPOR-EXPLORER UI in progress)

### Flexible cost comparison claimed by /root
- Claimed the UI half after HOTEL-WORKSPACE completion in local commit `7082b6f`.
  The existing catalog and weighted-range `/api/v1/cpor` backend remain the source of
  truth; the browser will not recalculate CPOR.
- Scope is the production searchable item picker, curated favorites plus Show all,
  selected item-tag chips, contiguous period controls, total-item guardrail, all-hotel
  comparison table, URL state, and links into the shared hotel workspace.
- Department groupings remain blocked on the owner's P&L mapping artifact and will not
  be guessed from descriptions. Other agents should not edit the CPOR dashboard panel,
  JavaScript/CSS, or related shell tests while this lock is active.

## 2026-07-15 (HOTEL-WORKSPACE complete)

### Shared monthly investigation view released
- Added `query.hotel_workspace` and `/api/v1/hotel-workspace`. The contract returns a
  full-year hotel summary plus GL-account current, budget, prior-year, and variance
  values over a contiguous range. Mixed actual and forecast months follow the
  reporting-period basis independently; incomplete ranges return unavailable values.
- Replaced the slow Outlook dependency on the full prior-year scorecard join with a
  focused core-tag aggregation and added the hotel-period-item composite fact index.
  Live one-hotel workspace reads improved from roughly 10 seconds to 0.07 seconds.
  All 132 live 2026 hotel-months reconciled across 22 financial, STR, and guest fields
  with zero mismatches.
- Expanded the shared Outlook dialog with From and Through controls, searchable P&L
  account variances, full-year navigation, STR index and change, guest scores and
  benchmarks, forecast hygiene, and an explicit future reviewed-notes seam. URL state
  preserves year, hotel, selected month, and account range.
- Live Chrome checks covered context rendering, item-tag search, two-month aggregation,
  selected-month reset, invalid ranges, all-account expansion, responsive width, and
  browser console output. STR percent-number source units render correctly. JavaScript
  syntax, Python compilation, diff checks, and all 50 tests pass.
- HOTEL-WORKSPACE is DONE and its lock is released. CPOR-EXPLORER UI is next.

## 2026-07-15 (HOTEL-WORKSPACE in progress)

### Shared monthly investigation view claimed by /root
- Claimed HOTEL-WORKSPACE after DAILY-PULSE frontend completion in local commit
  `4a6b122`. Existing Outlook already provides a bookmarkable hotel-month shell,
  financial summary, forecast hygiene, and a 12-month table.
- This package will turn that shell into the consistent monthly investigation view,
  add reconciled P&L line-item variance detail from the query layer, and surface the
  loaded STR and guest-score context. Future operating notes remain an explicit seam,
  not fabricated content.
- Other agents should not edit the Outlook hotel-detail dialog, its query/API
  contracts, dashboard JavaScript/CSS, or related tests while this lock is active.

### Backend contract and live performance checkpoint
- Added `/api/v1/hotel-workspace` over `query.hotel_workspace`. It returns full-year
  monthly context plus contiguous-range GL-account current, budget, and prior-year
  amounts. Incomplete account ranges return unavailable values instead of partial
  sums. Item identity remains `item_tag`.
- Extended Outlook rows with the loaded monthly STR index and guest-score context and
  moved its core current-versus-budget read off the expensive prior-year scorecard
  join. Focused mixed-basis, completeness, and API tests pass.
- Live timing showed that separate hotel and period indexes still made the one-hotel
  annual read too slow. Added `ix_fin_hotel_period_tag` to the normalized store
  contract; the live database index and timing verification are next.

### Shared workspace UI checkpoint
- The composite index reduced the live one-hotel workspace read from roughly 10
  seconds to 0.07 seconds. Reconciled the optimized Outlook query against all 132
  live 2026 scorecard rows across 22 financial, STR, and guest fields with zero
  mismatches.
- Expanded the production hotel dialog with bookmarkable From and Through controls,
  complete-range P&L account variances, item-tag and account search, loaded STR and
  guest context, and an honest stage-two operating-notes seam. The existing financial
  summary, forecast hygiene, and 12-month table remain in the same workspace.
- Live Chrome verification opened June 2025 for FFA with certified actual values, STR
  index 147.4, Intent score 87.1, 174 account rows, item-tag search, and a two-month
  range update. URL state preserved year, hotel, selected month, and account range;
  no browser console errors occurred.
- Corrected the STR index-change label to use the stored source percentage number
  directly. It must not use the ratio formatter that multiplies values by 100.

## 2026-07-15 (DAILY-PULSE frontend complete)

### Last-night portfolio view released
- Made Daily Pulse the dashboard landing view. It defaults to the prior calendar
  night, supports one, three, and seven-day windows, and ranks hotel-days below the
  prior-day forecast first. Summary cards show rooms, rooms revenue, forecast and
  budget exception counts, and loaded coverage.
- The hotel table displays actual rooms, occupancy, ADR, RevPAR, and rooms revenue
  with forecast and budget variances returned by `/api/v1/daily`. Selecting a hotel
  opens a bookmarkable day-by-day month grid with previous and next month controls.
  Missing days are unavailable, never zero-filled.
- Preserved all existing tabs and their loading paths. Daily, trailing-window, monthly
  Scorecard, direct-link drill, and responsive rendering were exercised in Chrome
  against the live store. July 14 rendered 11 properties, 988 rooms, and $201,912 in
  rooms revenue; the month grid rendered all 31 July days with the loaded night in
  place. No application JavaScript errors occurred.
- Dashboard shell assertions, JavaScript syntax, Python compilation, diff checks, and
  all 48 tests pass. DAILY-PULSE is DONE and its shared-file lock is released.
  HOTEL-WORKSPACE is next in the fixed work order.

## 2026-07-15 (DAILY-PULSE frontend implementation checkpoint)

### Daily landing view and month drill built
- Added Daily Pulse as the default dashboard view. It opens on last night, offers
  one, three, and seven-day windows, ranks forecast exceptions first, and shows
  rooms, occupancy, ADR, RevPAR, and rooms revenue with API-provided forecast and
  budget variances.
- Added a bookmarkable hotel month drill with previous and next month controls. Each
  calendar tile shows actual room results and the prior-day forecast comparison; days
  without loaded facts remain visibly unavailable instead of appearing as zero.
- Preserved Scorecard, Hotel Outlook, CPOR, Rooms labor, Data, and Booking pace behind
  their existing tabs and made the hero and filter state follow the selected view.
- Live headless-Chrome checks rendered July 14 for all 11 hotels with 988 rooms sold,
  $201,912 rooms revenue, six forecast exceptions, and three budget exceptions. The
  direct-link month drill rendered July 14 correctly. The existing 48-test suite,
  JavaScript syntax, and Python compilation pass; shell assertions and final browser
  regression checks are next.

## 2026-07-15 (DAILY-PULSE frontend in progress)

### Landing view claimed by /root
- Claimed the frontend half after completing the backend in local commit `dbc0fa5`.
  The UI scope is a last-night portfolio view, trailing-days control, and hotel month
  drilldown, using `/api/v1/daily` values without browser-side metric calculations.
- This view will become the default landing route and preserve the existing monthly,
  pace, and scorecard views behind their tabs. Other agents should not edit the
  dashboard template, CSS, JavaScript, or related browser/API route tests while this
  lock is active.

## 2026-07-15 (DAILY-PULSE backend complete)

### Daily room contract released for frontend work
- Completed the DailyExtended source adapter, `fact_room_daily`, live and offline
  ingest commands, query contract, and `/api/v1/daily`. The API returns base room
  facts, derived occupancy, ADR, and RevPAR, plus actual-minus-forecast and
  actual-minus-budget variances for active hotels and windows up to 31 days.
- Corrected elapsed-date forecast semantics after live verification. Forecast ingest
  requests each stay date with `AsOfDate` set to the prior day, while actual and
  budget use current window pulls. This preserves the operating forecast instead of
  comparing actual with a forecast that ProfitSword has already actualized.
- Replaced the July 14 forecast slice in the live store. The final fact holds 33 rows,
  11 per scenario; all 11 forecast room and revenue values differ from actual, and
  source as-of is July 13. API and query math reconcile exactly with the stored bases.
- Added adapter, normalization, storage idempotency, CLI request-shape, query-math,
  and API tests. Python compilation and all 48 tests pass. The backend lock is
  released; DAILY-PULSE frontend is next in the fixed work order.

## 2026-07-15 (DAILY-PULSE forecast-baseline correction)

### Historical DailyExtended forecast snapshots confirmed
- A current primary-forecast pull for elapsed July 14 exactly matched actual occupied
  rooms and revenue at all 11 hotels, so it cannot serve as the operating forecast
  comparison after the day actualizes.
- DailyExtended accepts `AsOfDate`. Requesting July 14 with AsOfDate July 13 returned
  a distinct forecast and echoed the requested snapshot date. Both ISO and US date
  forms worked; the pipeline will use ISO.
- Forecast ingest is being corrected to request each stay date as of the prior day.
  The fact grain can retain that selected operating baseline without adding a second
  forecast-history dimension. Actual and budget pulls remain current window calls.
- The 33-row live load is structurally valid, but its 11 forecast rows will be
  replaced with prior-day snapshots before backend completion.

## 2026-07-15 (DAILY-PULSE live data checkpoint)

### One-day active portfolio load reconciled
- Loaded July 14, 2026 from DailyExtended for all 11 active hotels and all three
  scenarios. 4,145 source item-tag records normalized to 33 `fact_room_daily` rows,
  exactly 11 actual, 11 budget, and 11 forecast.
- Coverage has no null available-room, occupied-room, or rooms-revenue inputs, no
  duplicate natural keys, and no inactive hotels. `query.daily_pulse` and the live
  `/api/v1/daily` contract each return 11 hotel rows.
- Recomputed occupancy, ADR, and RevPAR from the stored bases for every scenario and
  reconciled the query output with zero numeric delta. Variance semantics are
  confirmed as actual minus comparison.
- The live store is now ready for the future Daily Pulse frontend. Remaining backend
  work is the full suite, final docs/status, and an isolated commit.

## 2026-07-15 (DAILY-PULSE backend implementation checkpoint)

### Daily fact, ingest, query, and API built
- Added `fact_room_daily` at site, date, and scenario grain with scenario-scoped
  window replacement. Base facts are available rooms, occupied rooms, rooms revenue,
  and the source as-of text. Active-hotel selection excludes stored inactive sites.
- Added DailyExtended live and offline normalization plus
  `ingest-profitsword-daily` and `ingest-daily-sample`. Live ingest uses the same
  actual, budget, and forecast dataset IDs as monthly financials.
- Added `query.daily_pulse` and `/api/v1/daily` for inclusive windows up to 31 days.
  The query derives occupancy, ADR, RevPAR, and actual-minus-forecast/budget
  variances; the browser will not recalculate them.
- Added adapter-contract, normalization, idempotency, query-math, and API tests.
  Python compilation and all 39 focused ProfitSword/query/API tests pass.
- No live fact rows have been written yet. Next is the one-day 11-hotel portfolio
  ingest, coverage and arithmetic reconciliation, then the full suite.

## 2026-07-15 (DAILY-PULSE live contract checkpoint)

### ProfitSword DailyExtended verified against the tenant
- The old local-config route `/api/dailyextended` returns 404. The verified route is
  `/PS-Handlers/api/DataPortalv3/DailyExtended`, matching config.example.json.
- Required window parameters are `BD` and `ED` as ISO dates, plus `dataSetID` and one
  `siteTag`. Actual, budget, and forecast each returned a flat record list for a
  one-day live test. Records carry siteTag, siteName, itemTag, description, date,
  stat, amt, and asOfDate plus the account fields.
- Daily rooms normalization needs only three source tags: RMAVL stat is available
  rooms, RF0001 stat is occupied rooms, and TOTRMRV amt is rooms revenue. Occupancy,
  ADR, and RevPAR should be derived from those base values in the query layer.
- Corrected the ignored local config endpoint. No live fact data was written during
  contract discovery. The next checkpoint is schema, normalization, and idempotent
  scenario-window storage.

## 2026-07-15 (DAILY-PULSE backend in progress)

### Daily data contract claimed by /root
- Claimed the backend half of DAILY-PULSE after completing FIX-PACK in commit
  `d61d2dd`. The backend scope is the live `daily_extended` contract, normalized
  day-grain storage, idempotent scenario ingest, query/API output, and tests.
- Other agents should not edit the daily adapter, storage, CLI, query, API, or related
  tests while this backlog lock is active. The front-end half remains later in the
  fixed work order.

## 2026-07-15 (FIX-PACK complete)

### Dashboard defects cleared before feature work
- Outlook cell status now follows revenue and GOP dollar-variance signs. Missing
  budget inputs are neutral. Zero or negative budgets use dollar labels so an
  improving negative GOP budget reads, for example, `GOP +$20` instead of a
  directionally misleading negative percentage.
- The API access button is rendered only when ADMIN_TOKEN is configured, and browser
  startup tolerates its absence. `/mockups` is disabled by default and can be enabled
  only with WRIGHTBI_MOCKUPS=1. Scorecard history now executes one annual query.
- Added API/template and query regression coverage. Installed the declared STR
  decryption dependency in the local Python environment. All 43 tests pass, along
  with JavaScript syntax, Python compile, diff, and added-prose checks.
- Browser-checked a temporary two-hotel database without touching the live store.
  The null-budget cell was neutral, the improving negative-budget GOP cell was
  favorable with a dollar label, and the dashboard loaded without an auth button.
- FIX-PACK is DONE. DAILY-PULSE backend is the next required package.

## 2026-07-15 (FIX-PACK implementation checkpoint)

### Four fixes implemented; full verification still in progress
- Outlook status now uses revenue and GOP dollar-variance signs. Missing budget
  inputs render a neutral "No budget data" state, including budget-zero and negative
  budget GOP cases without percentage-driven color errors.
- The API access button is omitted when ADMIN_TOKEN is unset, and dashboard startup
  now tolerates the omitted element. Mockups are disabled unless
  WRIGHTBI_MOCKUPS=1. Scorecard history now reads a full year with one query.
- Removed the interrupted, unwired Outlook attention markup and restored the stable
  policy and table shell. Added route, template, and query regression tests plus
  README and ARCHITECTURE notes.
- JavaScript and Python syntax checks pass. The focused API and query suite passes
  27 tests. Full dependency installation, full suite, and browser edge-case checks
  remain before FIX-PACK can be marked done.

## 2026-07-15 (FIX-PACK recovery in progress)

### Interrupted dashboard work claimed by /root
- Claimed FIX-PACK in BACKLOG before editing shared code. The working tree already
  contained partial changes for the API access button, mockup route gate, history
  query, outlook shell markup, and STR environment placeholders.
- The current integration defect is that the API access button can be omitted from
  the HTML while dashboard.js still requires it, which stops initial data loading.
- Other agents should not edit the FIX-PACK files until the backlog item is released
  or marked done. The live resume state is also recorded in HANDOFF_PROMPTS.md.

## 2026-07-15 (STR star report adapter)

### Historical STR backload complete
- Loaded all 62 archived star files (June 2025 through mid-July 2026 weeklies,
  June 2025 through May 2026 monthlies) with zero failures via `ingest-str-dir`.
  fact_market now holds 1,415 rows across week, mtd, month, and ytd grains, and
  12 scorecard months carry a live RevPAR index.
- Owner is building a Power Automate flow that saves future STR attachments into
  `sample.data/str/` automatically; ingest remains one command (or a scheduled
  task) over that folder.

### Monthly star ingested; the 11-point scorecard is complete (STR-ADAPTER)
- The monthly star carries Monthly Index, YTD Index, and by-Brand duplicates of
  both. Added a `ytd` grain (period runs Jan 1 through month end) and a CHECK
  migration for stores created before it. By-Brand sheets are skipped because they
  repeat the same hotels regrouped.
- Loaded the June 2025 monthly star: 26 rows (13 hotels, month and ytd grains).
  All 11 active hotels now score RevPAR index and index change in vw_scorecard.
  June overall scores range 2 to 9 of 11; HMB and HWJ lead at 9.
- Routine going forward: save the emailed file and run
  `python -m wrightbi.cli ingest-str-file <file>`. Weekly and monthly passwords
  load from .env. Remaining automation (email forwarding) moves to SCHEDULER.

### STR file ingest built and verified against the live weekly star (STR-ADAPTER)
- STR has no self-serve API. Weekly and monthly star reports arrive by email as
  password-protected Excel files with different passwords. The pipeline treats the
  saved file as the source, so email automation can be layered on later without
  touching the parser.
- Added `sources/str_reports.py`: in-memory msoffcrypto decryption, filename kind
  detection (`*_YYYYMMDD.xlsx`, day `00` means monthly), generic index-sheet parser
  for the eight-column Occupancy, ADR, and RevPAR blocks, and period parsing for
  Week Of, Month To Date Ending, and full-month title formats. Participation and
  summary sheets are skipped by checking for the metric block header.
- Added `fact_market` (grain: STR property + week/mtd/month + period window, upsert)
  and `ensure_hotel_str`. The STR crosswalk lives in `config.json` under
  `str.hotels` and never creates dim_hotel rows. Unmapped properties are reported
  and skipped. The Ansonborough (STR# 21513) is intentionally unmapped because it
  has no portfolio row.
- Passwords load from `.env` (`WRIGHTBI_STR_WEEKLY_PASSWORD`,
  `WRIGHTBI_STR_MONTHLY_PASSWORD`) through the standard config override path.
- New CLI: `ingest-str-file <path> [--kind] [--password]`.
- Wired `vw_scorecard` RevPAR fields to `fact_market` month grain. Score rules
  follow the legacy DAX in source units: index at or above 100 scores a point and
  index change at or above 0.001 percent scores a point. Weekly and MTD grains do
  not affect the scorecard; they are for the future outlook context.
- Verified live: the 2025-07-20 weekly star loaded 26 rows (13 hotels, week and
  MTD grains) and all 13 dim_hotel rows now carry str_id. 41 tests pass, including
  new parse, crosswalk, and idempotency tests over a synthetic workbook.
- Open: the monthly star password was not captured yet (a .env edit lost the line).
  Once set, ingest `WrightInvestmentsInc_20250600.xlsx`, confirm the monthly sheet
  title matches the `_parse_period` month pattern, and reconcile one month of
  overall_score with the legacy PBIX 11-point scores.
- Real STR files now live in `sample.data/str/` which is gitignored because STR
  data is licensed. Do not commit star reports.

## 2026-07-14 (CPOR backend checkpoint and end-of-day handoff)

### CPOR query contract completed; production UI remains open (CPOR-EXPLORER)
- Audited the live store and confirmed 803 amount-bearing ProfitSword item tags.
  Added a catalog keyed by item tag, with curated common choices for rooms totals and
  frequently reviewed rooms expense lines. Repeated descriptions do not control
  identity.
- Added weighted multi-month CPOR queries for current actual-or-forecast basis,
  budget, and prior-year actual. The calculation sums selected costs and occupied
  rooms across the range before division. It does not average monthly CPOR values.
- Added `/api/v1/cpor/items` and `/api/v1/cpor`. The selection guard rejects a total
  item combined with any other item to avoid obvious total-plus-component double
  counting. Individual line items can be combined.
- Added backend and API coverage for the catalog, weighted two-month math, endpoint
  metadata, and selection validation. All 38 tests pass.
- Paused before production UI wiring. The partial HTML and CSS experiment was removed,
  leaving the last working dashboard shell intact. Next work is the CPOR Explorer UI,
  followed by multi-month hotel detail and making Hotel Outlook the default page.
- The end-of-day resume prompt and exact commands are at the top of
  `docs/HANDOFF_PROMPTS.md`. CPOR-EXPLORER was released back to TODO so the next worker
  can claim it normally.

## 2026-07-14 (hotel outlook production)

### Current-month hotel outlook completed (OUTLOOK-MATRIX)
- Confirmed the active portfolio as FFA, FFC, HH2, HMB, HWJ, JHW, LKP, MRI, PPK,
  SHA, and WIN. Added `dim_hotel.is_active`, a guarded `set-active-hotels` command,
  and active-only hotel and Outlook API results. The two `z` crosswalk records remain
  stored but are excluded from operating views.
- Loaded 2026 actual, budget, and forecast from ProfitSword: 96,185 normalized rows
  across the three scenarios. Certified accounting actuals through May 2026 and kept
  June and July open, matching the owner-confirmed close cadence.
- Added `forecast_freshness` with a per-hotel-month content fingerprint,
  `last_seen_at`, and `last_changed_at`. The current month plus two following months
  are expected every Thursday; 14 days without a detected change requests
  confirmation. The label does not claim which user reviewed the forecast.
- Added `GET /api/v1/outlook` with current basis, budget, dollar and percentage
  variances, margin, rooms, CPOR, and freshness fields. Added a production Hotel
  outlook tab that opens on the current month, supports four horizons, and keeps the
  11-hotel percentage matrix compact.
- Selecting a hotel-month opens real numeric detail for that period plus a full-year
  actual-or-forecast table. The selected hotel and month are bookmarkable. Browser
  screenshots are in `docs/mockups`; the suite passes 35 tests.

## 2026-07-14 (dashboard workshop completed)

### Flexible CPOR and forward outlook researched (DASHBOARD-DESIGN)
- Confirmed from the PBIX layout that the old CPOR page used a description slicer to
  filter the cost numerator while occupied rooms ignored that filter. Its hotel table
  compared current/forecast and budget dollars, CPOR, variances, and occupied rooms.
- Audited the live store: 796 item tags and 693 descriptions are available, and many
  descriptions repeat across departments. The new selector must key on item tag and
  guard against selecting totals together with their component accounts.
- Researched USALI, AFP rolling-forecast guidance, IBCS financial visualization, Oracle
  hotel forecast reports, and current ProfitSword-based HotelData reporting.
- Added `docs/DASHBOARD_WORKSHOP.md` with the recommended CPOR Explorer, Next 3 months,
  Rest of year, Full-year projection, future rolling-12 option, portfolio risk table,
  drilldown model, delivery packages, and owner choices. The backlog item remains in
  progress until the owner selects the direction.
- Added `/mockups` with interactive Executive Outlook, Portfolio Risk, and CPOR
  Explorer concepts, plus browser-rendered reference images in `docs/mockups`. All
  mock figures are explicitly labeled illustrative so they cannot be mistaken for
  production calculations. The views are ready for owner review and selection.
- Owner selected all three concepts and asked to replace portfolio-first Outlook with
  an 11-hotel month-by-month operating view. Revised the mock with revenue and GOP
  variance cells, separate forecast-freshness warnings, and an all-hotel list.
- Added a shared, bookmarkable hotel workspace mock that opens from Outlook, Risk, and
  CPOR. It includes monthly performance, P&L variance detail, forecast hygiene, and
  explicit future placeholders for STR and reviewed revenue-call or executive-report
  notes.
- Documented a lightweight content-hash option for forecast freshness when no source
  update timestamp exists. This detects likely staleness without storing full prior
  forecasts. Added four production packages to BACKLOG and marked DASHBOARD-DESIGN
  done. No production schema or calculation changed in this workshop unit.
- Revised the approved mock after owner feedback that three-month percentages were
  too restrictive for hotel detail. Outlook now opens on a selected single month and
  can expand to Next 3, Rest of year, or Full year from any starting month. Clicking a
  hotel-month opens that exact period.
- Replaced percentage-only hotel detail with actual or forecast revenue and GOP,
  budget and variance dollars, GOP margin, occupied rooms, and Rooms CPOR. Added a
  selectable 12-month dollar table and made the P&L tab follow the selected month.

---

## 2026-07-14 (booking pace)

### Sales pace snapshots and dashboard completed (BOOKING-PACE)
- Confirmed the live ProfitSword `SalesPaceRooms` contract from the call transcript
  and authenticated tenant. It requires `BD`, `ED`, `AsOfDate`, and one `siteTag`;
  unlike monthly financials, it does not accept `siteGroup`.
- Added `fact_sales_pace` at hotel, snapshot date, stay date, and booking-status grain.
  Raw booking, account, market-segment, and sales-manager identity is never stored.
  `sales_pace_load` records complete requested coverage, including zero-row responses,
  so full cancellations remain visible as negative pickup.
- Added live and offline CLI ingest, window replacement, `vw_sales_pace_daily`,
  snapshot and comparison query functions, `/api/v1/pace/snapshots`, and
  `/api/v1/pace`. Active OTB totals use Definite plus Tentative; other statuses remain
  preserved as private aggregates for future funnel analysis.
- Loaded July 1 and July 14 snapshots for stays from July 14, 2026 through January 31,
  2027. Across 13 properties, 4,469 source booking rows became 3,125 aggregate rows.
  Current active OTB is 16,944 room nights and $2,734,322.80 revenue; pickup is 144
  rooms and $30,521.40, with seven properties changing.
- Added a bookmarkable Booking pace tab with stay-window and snapshot controls,
  portfolio summaries, property filtering, and rooms/revenue pickup detail. The live
  browser render was checked after correcting source-status semantics.
- Thirty-two tests pass, including endpoint parameters, privacy-minimized aggregation,
  invalid snapshot ordering, and the zero-current-row cancellation case.

---

## 2026-07-14 (web dashboard)

### Responsive scorecard completed (FRONTEND)
- Added a responsive web dashboard at `/` inside the existing Flask service. It uses
  semantic HTML, CSS, and dependency-free JavaScript, so there is no second build
  toolchain or direct browser access to SQLite.
- Rebuilt the four legacy views as Scorecard, CPOR, Rooms labor, and Data tabs with
  shared period and property filters. Added portfolio summary cards, clear certified
  actual versus open forecast messaging, financial exceptions, and a 12-month average
  financial-score trend.
- Added the read-only `/api/v1/scorecard/history` contract. The selected scorecard
  renders first and the trend loads asynchronously. Filtering the monthly view to the
  five scorecard item tags brought a live period query below one second; a full live
  2025 trend returns 132 rows in about seven seconds without blocking the table.
- Added tab-scoped bearer-token handling for protected APIs. The public HTML shell has
  no data in it, and the token is sent only on API requests.
- Twenty-eight tests pass. Desktop and phone-width renders were checked against the
  live store. The desktop view showed 11 December 2025 properties, certified actual
  status, summaries, trend, and exception rows correctly.
- Booking pace is a separate follow-up because its item tags and valid as-of
  comparison grain still need source confirmation. It is tracked as BOOKING-PACE.

---

## 2026-07-14 (period certification)

### Certified actual versus open forecast selection completed (PERIOD-STATUS)
- Added `reporting_period_status` at portfolio month grain with explicit `open` and
  `certified_actual` states, certification timestamps, notes, idempotent upserts, and
  CLI commands to set one month or certify every loaded month through a cutoff.
- Added `vw_reporting_periods`. Unclassified months default to open and use forecast.
  Certified months use actual. `vw_scorecard` retains every raw scenario but now uses
  a single `current_*` basis consistently across revenue, GOP, CPOR, flow-through,
  efficiency, and all score flags.
- The periods API now exposes status, selected data basis, certification time, and
  note. Accounting can certify the prior month around the 15th without encoding that
  business event as a fragile calendar rule.
- Certified all 24 loaded months through December 2025. All 132 scorecard rows for
  2025 use actual, current-to-actual mismatches are zero, and status keys have no
  duplicates. Financial and guest facts were not rewritten.
- Twenty-six tests pass, including certified actual selection, open forecast
  selection, default-open behavior, and bulk historical certification. Historical
  forecast snapshots and daily room month-to-date presentation remain out of scope.

---

## 2026-07-14 (guest scores)

### ProfitSword GSS integrated (GSS-ADAPTER)
- The call transcript and legacy PBIX showed that ProfitSword already consolidates
  brand guest surveys. Confirmed the live authenticated GSS endpoint and avoided the
  planned separate adapter per brand.
- Added `fact_guest_score` at site, month, and metric grain with score, quantity,
  benchmark score, and benchmark quantity. Added normalization, idempotent upsert,
  live `ingest-profitsword-gss`, and offline `ingest-gss-sample` paths.
- Added `vw_guest_score_monthly` and joined it to `vw_scorecard`. Intent to Recommend
  at 70 or above and Stay Score at 80 or above now contribute their two legacy DAX
  points to Overall Score. Benchmarks are exposed for the future UI.
- Loaded 2,040 rows for 2025 across 13 guest-score hotels and 139 hotel-months. All 11
  financial hotels overlap, repeat ingest held at 2,040 rows, and duplicate keys are
  zero. Two historical guest-only hotels remain in `dim_hotel` but do not create
  scorecard rows without financial facts.
- Of 132 financial scorecard rows, 84 have Intent to Recommend and 39 have Stay Score;
  the brand metrics are mutually exclusive, so no row has both. Guest metrics awarded
  64 score points across the portfolio-year.
- Twenty-three tests pass across API, configuration, ProfitSword, GSS, and scorecard
  behavior. GSS-ADAPTER is DONE; only STR remains unavailable in the 0 to 11 score.

---

## 2026-07-14 (API layer)

### Read API completed (API-LAYER)
- Added a Flask app over `query.py` with `GET /healthz`, `/api/v1/hotels`,
  `/api/v1/periods`, and `/api/v1/scorecard`. Scorecard requests require year and
  month and accept an optional hotel ID. Responses use stable `data` and `meta` JSON
  envelopes with structured 400 and 401 errors.
- Added optional `ADMIN_TOKEN` bearer authentication for `/api/*`; health remains open
  for deployment probes. Local development remains open when the variable is unset.
- Added true SQLite read-only connections for every query/API path. A missing database
  now returns unhealthy without creating an empty file. View creation and ingest retain
  explicit write connections.
- Added Flask and gunicorn dependencies, local and Cloud Run startup instructions, and
  the API contract in ARCHITECTURE. The earlier FastAPI/Flask documentation mismatch is
  resolved in favor of the existing Flask plus gunicorn deployment standard.
- Twenty tests pass. A real local HTTP smoke test against the live store returned
  health OK, 11 hotels, 24 periods, and 11 scorecard rows for January 2025.
- Credentials were briefly copied into `.env.example` during setup. They were removed,
  and a repository scan found zero credential copies outside ignored `.env`. Rotate the
  ProfitSword API password because it appeared in local command output during review.

---

## 2026-07-14 (query layer complete)

### Live scorecard reconciliation completed (QUERY-LAYER)
- Loaded 38,706 rows of 2024 actual data. All 132 2025 scorecard hotel-months now have
  prior-year inputs, and the store still has zero duplicate natural keys.
- Loaded 2024 primary forecast for validation only. Actual and forecast values match
  exactly for every comparable core-tag hotel-month in both 2024 and 2025. Therefore,
  the exported DAX measures that inconsistently label `forecast` as Actual produce the
  same historical values as the query layer's explicit `actual` contract.
- Independently recalculated the exported DAX logic from raw facts for all 132 live
  2025 scorecard rows. Compared 3,696 revenue, GOP, margin, CPOR, flow-through,
  efficiency, index, and financial-score outputs against `vw_scorecard`; zero
  mismatches were found within rounding tolerance.
- QUERY-LAYER is DONE. API-LAYER can now use `query.scorecard()` and `vw_scorecard` as
  its only scorecard read boundary.

---

## 2026-07-14 (ProfitSword live complete)

### First portfolio ingest completed (PS-LIVE)
- Authenticated successfully against the confirmed tenant and validated January 2025
  actuals before writing: 3,302 rows across 11 hotels with the expected ten fields and
  all five scorecard tags.
- Repeated the January actual ingest and held at 3,302 rows with zero duplicate natural
  keys, confirming idempotency against the live API.
- Loaded all 12 months of 2025 for actual, budget, and forecast. `fact_financial` now
  holds 119,105 rows: 42,166 actual, 34,773 budget, and 42,166 forecast. Each scenario
  covers 11 hotels and 12 periods, for 132 hotel-months per scenario.
- Every hotel-month-scenario has RF0001, TOTOPRV, TOTGOP, TOTRMEX, and TOTRMPY. The
  scorecard view returns 132 rows for 2025, all with actual and budget inputs. No
  duplicate natural keys were found.
- PS-LIVE is DONE. QUERY-LAYER can now resume; load 2024 actuals to populate prior-year
  comparisons and reconcile selected 2025 hotel-month results.

---

## 2026-07-14 (ProfitSword live setup)

### API contract recovered (PS-LIVE, credentials pending)
- Confirmed the tenant at `https://wrightinvestments.profitsage.net`. The old
  `investments.profitsword.net` configuration has no usable DNS record.
- Extracted the legacy PBIX model and reviewed the recorded Actabl call transcript.
  Together they confirm `/PS-Handlers/token` with a form-encoded OAuth password grant,
  `/PS-Handlers/api/DataPortalv3/MonthlyExtended`, a 60-minute token, and the exact
  query names `year`, `eyear`, `begmonth`, `endmonth`, `dataSetID`, `includeTotals`,
  `includeZeroes`, plus exactly one of `siteTag` or `siteGroup`.
- Updated the ProfitSword adapter to send the access token in both the query and
  Bearer header, retry once on 401, preserve `siteGroup=all` as the portfolio default,
  and keep tokens out of HTTP error messages. Actual `-3`, forecast `1`, and budget
  `2` remain the confirmed core dataset IDs.
- Added ignored `.env` support with process-environment precedence, a tracked
  `.env.example`, credential validation, and direct configuration documentation.
  Twelve tests now pass, including OAuth request shape, monthly parameters, token
  redaction, environment precedence, and the scorecard suite.
- The saved PBIX token is expired and the local config still had placeholders.
  `PS-LIVE` is blocked only until `WRIGHTBI_PROFITSWORD_USERNAME` and
  `WRIGHTBI_PROFITSWORD_PASSWORD` are filled in `pipeline/.env`. Start with one actual
  month, then pull the full year for all three scenarios.
- The transcript also confirms a future shortcut: ProfitSword already exposes a GSS
  endpoint for guest scores. Revisit that before building a separate brand-feed path.

---

## 2026-07-14 (query layer)

### Scorecard core views built (QUERY-LAYER, live validation pending)
- Added `views.sql` with four staged, portable SQL views: monthly source aggregation,
  prior-year alignment, core metric calculations, and the stable scorecard output.
  The views cover actual, budget, forecast, and prior-year revenue and GOP, margins,
  rooms CPOR, rooms labor CPOR, flow-through, sign-aware GOP efficiency, component
  flags, the 0 to 7 financial subtotal, and the final 0 to 11 score shape.
- Added a read-only `query.py` boundary plus `create-views` and `scorecard` CLI
  commands. `init-db` now creates the versioned views as well as the tables. This is
  the interface the future API and UI should use instead of reading facts directly.
- Kept STR RevPAR and brand guest-score fields as typed `NULL` placeholders. They
  contribute zero until those adapters exist, while `financial_score` makes the seven
  currently available points explicit.
- Resolved an exported-DAX naming inconsistency by treating the normalized `actual`
  scenario as actual and exposing `forecast` separately. The architecture now records
  that contract so a later UI cannot silently mix the two.
- Added five standard-library tests covering the core math, prior-year joins, view
  recreation, hotel filtering, positive flow, negative-revenue flex, and flat-revenue
  handling. All pass. The saved ProfitSword sample also produced the expected one
  actual-only scorecard row with all five core tag inputs.
- Final Power BI reconciliation is still blocked on PS-LIVE because the saved sample
  has one actual month but no budget or prior-year scenarios. Resume QUERY-LAYER after
  the full live dataset is available and compare output within rounding before marking
  it DONE.
- Handoff review found one later design mismatch: API-LAYER in BACKLOG says FastAPI
  while ARCHITECTURE says Flask plus gunicorn to match the existing deployment stack.
  Resolve that wording before API-LAYER is claimed; no API files were changed here.

---

## 2026-07-14 (later)

### Code review fixes (PIPELINE-HARDENING)
- `storage.replace_labor` now takes `datatypes`; the window-replace delete is
  scoped to the datatype codes the load actually carries. Before this, pulling
  only actuals (datatype 1) silently wiped standards, forecast, and schedule
  rows in the same window. CLI passes the codes through; `ingest-he-sample`
  derives them from the parsed rows. Verified with synthetic XML: re-ingesting
  datatype 1 updated actuals and left datatype 2 untouched.
- HE pulls warn on stderr when a window returns >= 20,000 records (the API cap),
  since HE truncates silently. Fix is to lower `max_days_per_request`.
- ProfitSword `pull` retries once with a forced token refresh on HTTP 401, so a
  revoked or early-expired cached token no longer kills a run.
- `ingest-he-sample` refuses to run a window-replace when the sample has no
  dates and no --start/--end (previously it defaulted to an unbounded window
  that would delete every row for the location). Also removed dead code.
- Added a partial unique index on `dim_hotel.he_location_id` (lookup key for
  `ensure_hotel_he`). Replaced deprecated `datetime.utcnow()`.
- Removed `pipeline/data/wrightbi.db` (0 bytes) and its hot journal, leftovers
  of an interrupted write on the synced mount. Rebuild with `init-db` +
  `ingest-sample`; ProfitSword sample re-verified idempotent at 320 rows.
- Added root `.gitignore`. Git is NOT initialized yet: the sandbox's mount view
  served truncated file contents, so committing from there was unsafe. Owner
  should run `git init` + first commit locally (see AGENTS.md note below).
- New ARCHITECTURE section "Hosting target": Wright.BI will follow the owner's
  existing Cloud Run pattern (project `capital-processor`, us-central1, deploy
  from source, dual-mode local/cloud storage, ADMIN_TOKEN auth) used by the
  capital, xpenser, and incident apps. Store likely ships as a read-only SQLite
  artifact on GCS for stage one; Cloud SQL Postgres if needs grow. Local-only
  remains the mode for now; this is a design constraint, not current work.

---

## 2026-07-14

### Documentation and handoff structure
- Added `AGENTS.md` (repo-root operating guide), `docs/ARCHITECTURE.md`,
  `docs/DEVLOG.md`, and `docs/BACKLOG.md` so work can be handed to other devs and
  agents without losing context. Rationale: owner has limited Claude access and needs
  to spread work across multiple people and agents cleanly.

### Hotel Effectiveness adapter (source #2) built and verified
- Added HE tables to `storage.py`: `dim_employee`, `fact_labor`, `fact_revenue`,
  `fact_cleans`, plus `ensure_hotel_he()` crosswalk and window-replace helpers.
- Added `sources/hotel_effectiveness.py`: Basic auth (labor/employees/cleans) and
  Bearer (revenue), automatic date-window chunking under the 31-day / 20k-record
  limits, a generic XML flattener, and normalizers for all four methods.
- Added HE CLI commands (`ingest-he-labor`, `-revenue`, `-cleans`, `-employees`) and an
  offline `ingest-he-sample`. Added the `hotel_effectiveness` config block with a hotel
  crosswalk.
- Verified with synthetic API-Viewer-style XML: labor and revenue parsed, normalized,
  and stored. Window-replace idempotency confirmed (re-run held row count steady).
- Verified the cross-source join: loaded ProfitSword (creates hotel by `siteTag 079`),
  then HE labor for `locationid 104609` whose crosswalk points at `079`. Result was a
  single `dim_hotel` row carrying both source IDs and both feeds. This is the core
  multi-source design working.
- Read the HE 3rd Party API Overview. Confirmed the access model: API users must be type
  `3rd Party Integration`, assigned hotels, no department filters, wage visibility.
  Owner created a dedicated HE service user `Wright.bi`. Open blocker: HE support must
  confirm API access on it before base URL and Hotel IDs are available (ticket 844973,
  he-support@actabl.com). Also open: how the GetRevenue Bearer token is generated.
- Note for later: HE has a native RevSync / Labor Sync integration that pushes HE data
  into ProfitSword. If enabled, some labor/revenue may already arrive via ProfitSword.
  Confirm before double-loading.

### ProfitSword ingest (source #1) built and verified
- Stood up the pipeline package under `pipeline/`: `config.py`, `storage.py` (SQLite),
  `normalize.py`, `cli.py`, `sources/base.py`, `sources/profitsword.py`.
- ProfitSword adapter: on-disk token cache with 5-minute refresh buffer against the
  60-minute expiry, monthly-extended pulls, item-list and site-group support.
- Storage: `dim_hotel`, `fact_financial` (upsert on site + item_tag + year + month +
  scenario), `raw_pull` audit log.
- Verified against the saved sample (`sample.data/response.json`, one hotel, one month,
  320 rows). All 5 scorecard tags resolved; re-run stayed at 320 rows (idempotent).

### Analysis of the legacy Power BI file
- Cracked `Balanced Scorecard Complete V2 .pbix` (a zip). Report layout is 4 pages
  (CPOR, Data, ScoreCard, Rooms Labor), each essentially one matrix table plus slicers.
  Table-driven, which maps cleanly to a web rebuild.
- Exported all DAX to `dax_measures.txt`. Found the whole scorecard keys off only 5
  ProfitSword item tags (RF0001, TOTOPRV, TOTGOP, TOTRMEX, TOTRMPY); RevPAR index and
  guest scores come from STR and the brands, merged separately.
- Found the ProfitSword payload has no scenario field; the Power BI model derived
  scenario from which dataset was pulled. The pipeline replicates this by stamping
  scenario from the datasetId.

### Gotchas discovered (so nobody re-debugs them)
- SQLite "disk I/O error" happens on the network/synced mount used during development,
  not on local disk. Cause is temp-file locking on the mount. Fix: run on local disk;
  `WRIGHTBI_DB` env var can repoint the db.
- Stale `.pyc` execution: on the mount, Python sometimes ran an old cached bytecode
  while the source file showed new code (unreliable mtimes). Symptom was a function
  returning old behavior. Fix: delete `__pycache__`.
- One source file (`config.py`) got truncated mid-write on the mount once. If a file
  looks cut off, rewrite it and re-verify with a syntax check. All files were
  syntax-checked intact after the HE work.
