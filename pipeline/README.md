# Wright.BI Ingest Pipeline

Local-first data pipeline that pulls hospitality data from source APIs, normalizes it
into a single SQLite store, and is structured so new sources (Hotel Effectiveness, STR,
guest scores) drop in as additional adapters — and so a web front end or MCP server can
sit on top of the same store later.

```
pipeline/
  wrightbi/
    config.py            # config + paths (WRIGHTBI_DB env overrides the db location)
    storage.py           # SQLite schema + idempotent upserts (source-agnostic)
    normalize.py         # raw payload -> normalized fact rows
    sources/
      base.py            # Source interface every adapter implements
      profitsword.py     # ProfitSword adapter: token cache + monthly extended
    cli.py               # command line entry point
  config.example.json    # copy -> config.json, fill in creds (config.json is gitignored)
  data/                  # wrightbi.db + token cache live here (gitignored)
```

## Setup

```bash
cd pipeline
python -m pip install -r requirements.txt      # just 'requests'
cp config.example.json config.json             # then edit creds + confirm endpoints
cp .env.example .env                           # put secrets in this ignored file
```

Credentials in `.env` override matching values in `config.json`. Process environment
variables override both. The supported secret variables are
`WRIGHTBI_PROFITSWORD_USERNAME`, `WRIGHTBI_PROFITSWORD_PASSWORD`,
`WRIGHTBI_HE_USERNAME`, `WRIGHTBI_HE_PASSWORD`, and
`WRIGHTBI_HE_REVENUE_BEARER_TOKEN`. `WRIGHTBI_ALERT_WEBHOOK` optionally receives one
short JSON message when an unattended refresh fails. Tenant URLs can be overridden with
`WRIGHTBI_PROFITSWORD_BASE_URL` and `WRIGHTBI_HE_BASE_URL`. The Postman-style
`WRIGHTBI_PROFITSWORD_BASE=wrightinvestments` is also supported; an explicit full URL
takes precedence.

## Commands

```bash
python -m wrightbi.cli init-db
# Offline: normalize a saved Postman response, no creds needed (great for testing)
python -m wrightbi.cli ingest-sample ../sample.data/response.json --scenario actual
# Live: pull each configured scenario (actual/budget/forecast), tag + upsert
python -m wrightbi.cli ingest-profitsword --year 2025 --begin-month 1 --end-month 12
# Set the complete active property scope. Quote the value to preserve leading zeros.
python -m wrightbi.cli set-active-hotels --site-tags '049,026,034,057,041,028,048,447,054,046,079'
# Live sales pace snapshots, one call per active property
python -m wrightbi.cli ingest-profitsword-pace --start 2026-07-14 --end 2027-01-31 --as-of 2026-07-14
# Offline validation with a saved SalesPaceRooms response
python -m wrightbi.cli ingest-pace-sample pace.json --start 2026-07-14 --end 2027-01-31 --as-of 2026-07-14
# Live daily room statistics for every active property and all three scenarios
python -m wrightbi.cli ingest-profitsword-daily --start 2026-07-14 --end 2026-07-14
# Offline daily validation from a saved DailyExtended response
python -m wrightbi.cli ingest-daily-sample daily.json --scenario actual
# Rebuild the versioned SQL views, then query one scorecard period as JSON
python -m wrightbi.cli create-views
# Accounting control: certify all loaded months through a closed period
python -m wrightbi.cli certify-through --year 2025 --month 12 --note "Historical accounting actuals"
# Reopen one month if accounting has not certified it
python -m wrightbi.cli set-period-status --year 2026 --month 6 --status open
python -m wrightbi.cli scorecard --year 2025 --month 1
python -m wrightbi.cli status
```

## Nightly refresh

The scheduler command reuses the live ingest functions above and records durable run
and step outcomes. Its default dated plan pulls the current financial and GSS year,
the prior night for Daily Pulse, a 180-day pace window, and only STR filenames not
already recorded in `raw_pull`. When `WRIGHTBI_GCS_BUCKET` is configured, a sixth step
publishes a validated, consistent database snapshot after the source steps. Hotel
Effectiveness is not scheduled while API access is declined.

```bash
# Inspect the exact dated plan without API calls or database writes
python -m wrightbi.cli refresh --dry-run
# Run every available source
python -m wrightbi.cli refresh
# Retry selected independent steps after correcting a source issue
python -m wrightbi.cli refresh --steps daily pace str
# Read the durable run and step ledger
python -m wrightbi.cli refresh-status --limit 5
```

A failed step does not stop later independent steps. The final process exit is 1 if
any step failed, which lets Task Scheduler and monitoring detect the run. The optional
`WRIGHTBI_ALERT_WEBHOOK` value belongs in ignored `pipeline/.env`. STR automatic mode
skips an already audited filename; use `ingest-str-file` directly to force a corrected
workbook with the same name.

From the repo root, validate and then explicitly register the daily Windows task:

```powershell
.\scripts\run_scheduled_refresh.ps1 -AsOfDate 2026-07-15 -DryRun
.\scripts\install_scheduled_task.ps1 -At "04:30" -WhatIf
.\scripts\install_scheduled_task.ps1 -At "04:30"
```

The installed `Wright.BI Nightly Refresh` task uses the resolved Python executable,
starts missed runs when the machine
becomes available, retries failures three times at 15-minute intervals, and limits a
run to three hours. It is active at 4:30 AM local time and includes the hosted artifact
destination. Logs are written to ignored `pipeline/data/logs`.

## Cloud Run deployment

Production is served from
`https://wrightbi-u3zy5zun5a-uc.a.run.app`. The public HTML shell contains no data;
the read API requires the bearer token stored in Secret Manager and in ignored local
`pipeline/data/cloud_admin_token.txt` for owner browser access.

The root Dockerfile runs one non-root gunicorn worker with eight threads. At startup,
`wrightbi.wsgi` downloads `gs://capital-processor-wrightbi/artifacts/wrightbi.db` to
the Cloud Run in-memory filesystem, validates it, and fails closed before listening if
the artifact is unusable. The service checks GCS generation every five minutes and
atomically replaces only validated changes.

The deployment script is idempotent and covers cloud APIs, uniform-access storage,
the read-only runtime identity, pinned admin-token secret, artifact publishing, source
deployment, readiness, and the nightly publisher:

```powershell
# Inspect without changing cloud state
.\scripts\deploy_cloud_run.ps1 -WhatIf
# Publish the current database and deploy or update production
.\scripts\deploy_cloud_run.ps1 -Confirm:$false
```

For a database-only publish from `pipeline`, use:

```bash
python -m wrightbi.cli publish-database \
  --bucket capital-processor-wrightbi \
  --object artifacts/wrightbi.db
```

## Scorecard query layer

`wrightbi/views.sql` is the read contract between the normalized store and every
future API or UI. It builds five staged views:

1. `vw_financial_monthly` pivots the five ProfitSword tags into explicit actual,
   budget, and forecast columns.
2. `vw_reporting_periods` exposes each month's accounting status and selected basis.
3. `vw_scorecard_periods` selects one complete current scenario and joins the same
   month last year.
4. `vw_scorecard_metrics` calculates margins, CPOR, variances, flow-through, and GOP
   efficiency.
5. `vw_scorecard` adds the 0 to 11 score contract and component flags.

The two STR fields remain typed `NULL` placeholders until that source lands.
ProfitSword GSS supplies Intent to Recommend and Stay Score. `financial_score` reports
the 0 to 7 financial subtotal; `overall_score` remains on the final 0 to 11 scale, with
unavailable inputs contributing zero as they do in the legacy DAX.

`init-db` creates both tables and views. Use `create-views` after editing `views.sql`.
The `scorecard` command accepts an optional `--hotel-id` and emits JSON from the same
read-only function the API layer should use.

## Read API

The Flask API exposes the query layer without reading facts directly:

```bash
cd C:\Users\edwar\Wright.BI\pipeline
python -m flask --app wrightbi.api run --port 5087
# Hosted entry point with database artifact bootstrap:
gunicorn --bind :8080 wrightbi.wsgi:app
```

Open `http://127.0.0.1:5087/` for the dashboard. Run from the `pipeline` directory so
Python can import the `wrightbi` package. Daily Pulse is the landing view, with Hotel
outlook, Scorecard, CPOR, Rooms labor, Data, and Booking pace available behind tabs.
Shared property filters apply across views. The monthly views also show the accounting
basis, financial exceptions, portfolio summaries, and a year trend. No frontend build
step is required.

Illustrative design mockups are disabled by default and are never needed by the
production dashboard. For local design work only, set `WRIGHTBI_MOCKUPS=1` in the
Flask process environment before starting the server, then open `/mockups`.

Endpoints are `GET /readyz`, `GET /healthz`, `GET /api/v1/hotels`, `GET /api/v1/periods`,
`GET /api/v1/daily?start=2026-07-14&end=2026-07-14`, `GET /api/v1/outlook`,
`GET /api/v1/hotel-workspace?hotel_id=2&year=2026&start_month=5&end_month=7`,
`GET /api/v1/cpor/items`,
`GET /api/v1/cpor?year=2026&start_month=7&end_month=9&item_tag=TOTRMEX`, and
`GET /api/v1/scorecard?year=2025&month=1&hotel_id=1`. The trend uses
`GET /api/v1/scorecard/history?year=2025&hotel_id=1`. `hotel_id` is optional. Set
`ADMIN_TOKEN` to require `Authorization: Bearer <token>` on `/api/*`; leave it unset
for local development. Health remains unauthenticated for deployment probes. Period
rows include `period_status`, `data_basis`, certification time, and an optional note.

## Sharing the dashboard with someone else

Keep `ADMIN_TOKEN` to yourself and issue that person their own link instead:

```bash
python -m wrightbi.cli guest-new --name "Sarah at Actabl" --days 14
python -m wrightbi.cli guest-publish     # nothing works until this runs
python -m wrightbi.cli guest-list        # who has access and for how long
python -m wrightbi.cli guest-revoke --name "Sarah at Actabl"
python -m wrightbi.cli guest-publish     # revocation takes effect here
python -m wrightbi.cli guest-revoke --expired   # tidy up dead entries
```

`guest-new` prints the whole link once, token included. Send that and nothing else.
Only the hash is kept, locally in the ignored `data/guest_tokens.json` and in the
`wrightbi-guest-tokens` secret, so a lost link is reissued rather than looked up.
`guest-publish` pins a new secret version onto a new Cloud Run revision, which takes
about a minute and is what makes a revocation immediate. The link is view-only: the
API has no write endpoints and the hosted UI hides ingest actions.

The CPOR tab supports curated favorites plus full item-catalog search, repeated
item-tag selections, contiguous month ranges, and an optional global hotel filter.
Total items must stand alone to prevent component double counting. The API returns a
CPOR value only when every selected item and occupied-room month is present for the
comparison basis. The range, selection, catalog mode, filter, and shared hotel
workspace are bookmarkable.

Hotel Outlook opens a shared hotel workspace. It keeps the selected year, hotel,
month, and P&L From and Through range in the URL; shows revenue, GOP, margin, rooms,
CPOR, forecast hygiene, STR, and guest context; and searches independent GL account
rows by description, account number, or item tag. Range totals are unavailable when
any selected month is missing, so partial sums cannot look complete.

Booking pace uses `GET /api/v1/pace/snapshots` and
`GET /api/v1/pace?start=2026-07-14&end=2027-01-31&as_of=2026-07-14&compare_as_of=2026-07-01`.
The live endpoint is `SalesPaceRooms` with exact parameters `BD`, `ED`, `AsOfDate`,
and `siteTag`. It does not accept `siteGroup`, so portfolio ingest loops sites. The
pipeline stores only daily status aggregates and explicit coverage, never booking or
account identity. On-the-books totals mean Definite plus Tentative.

Daily Pulse data uses ProfitSword `DailyExtended` with ISO `BD` and `ED`, one site,
and the actual, budget, or forecast dataset ID. The normalized fact stores only
available rooms, occupied rooms, and rooms revenue. The read API derives occupancy,
ADR, RevPAR, and actual-minus-forecast/budget variances for windows up to 31 days.
Actual and budget are current window pulls. Forecast ingest makes one request per stay
date with `AsOfDate` set to the prior day, so elapsed dates compare with the operating
forecast that existed before actualization.

The Daily Pulse UI opens on the prior calendar night, ranks forecast exceptions first,
and offers one, three, and seven-day windows. Its table shows actual rooms, occupancy,
ADR, RevPAR, and rooms revenue with forecast and budget deltas supplied by the API.
Selecting a hotel opens its day-by-day month grid. Daily URLs preserve the selected
window and drill with `view=daily`, `days`, `daily_hotel_id`, and `date` parameters.

## How scenarios work (important)

The ProfitSword payload has **no scenario field**. The pipeline stamps each pull with a
scenario based on which `datasetId` was requested:

| scenario | datasetId |
|----------|-----------|
| actual   | -3        |
| budget   | 2         |
| forecast | 1         |

The scorecard never mixes scenarios within a month. A `certified_actual` month uses
the complete actual scenario for every current measure. An `open` or unclassified
month uses the complete primary forecast scenario. Raw scenario columns remain
available for inspection. Accounting usually certifies the prior month around the
15th, but this remains an explicit command instead of a calendar assumption. Daily
room actuals and historical forecast snapshots are not part of this full-month view.

`ingest-profitsword` pulls each one, tags it, and unions them into `fact_financial` —
which is exactly what the Power BI model relied on downstream.

## Scorecard item tags

The entire Balanced Scorecard keys off just five ProfitSword item tags:
`RF0001` (occupied rooms), `TOTOPRV` (total operating revenue), `TOTGOP` (GOP),
`TOTRMEX` (total rooms expense), `TOTRMPY` (rooms labor). RevPAR Index comes from STR.
Guest scores are available through ProfitSword's consolidated GSS endpoint.

```bash
python -m wrightbi.cli ingest-profitsword-gss --year 2025
# Offline validation with a saved GSS response:
python -m wrightbi.cli ingest-gss-sample saved_gss.json
```

**Recommended:** ask Nathan to build an item-list ID containing these (plus any you
want room to grow into), put it in `config.json` as `scorecard_item_list_id`, and the
per-hotel monthly payload drops from ~320 rows to ~5.

## Confirmed live API contract

The Wright Investments tenant uses
`https://wrightinvestments.profitsage.net`. Authentication is a form-encoded OAuth
password grant at `/PS-Handlers/token`; the returned 60-minute token is cached and
sent to `/PS-Handlers/api/DataPortalv3/MonthlyExtended` as both `access_token` and a
Bearer header. The exact monthly parameters and casing are covered by adapter tests.

The first live 2025 load was completed for all 11 hotels and all three core scenarios.
Put API credentials in the ignored `.env`, not in the tracked example configuration.

## Notes

- Run on local disk. SQLite errors on some network mounts (temp-file locking); not an
  issue on a normal Windows drive.
- Token is cached in `data/.token_cache.json` and auto-refreshed with a 5-min buffer
  before the 60-min expiry — no manual token juggling.
- `WRIGHTBI_DB` env var repoints the database (handy for tests or a shared location).

## Next adapters (same pattern)

Implement `Source.pull()` + `Source.normalize()` in a new file under `sources/`, add a
fact table to `storage.py`, and a CLI subcommand. `dim_hotel` already carries
`he_location_id` and `str_id` columns to cross-walk properties across sources.

## Hotel Effectiveness (source #2)

HE exposes Labor Management data as **XML** over HTTP GET — one hotel per call,
max 31 days / 20,000 records. Auth is HTTP **Basic** for GetLabor/GetEmployees/
GetCleans and a **Bearer token** for GetRevenue. Adapter handles date-window
chunking, XML parsing, and normalization into `fact_labor`, `fact_revenue`,
`fact_cleans`, and `dim_employee`.

```bash
python -m wrightbi.cli ingest-he-labor    --location 104609 --start 2026-06-01 --end 2026-06-30
python -m wrightbi.cli ingest-he-revenue   --location 104609 --start 2026-06-01 --end 2026-06-30
python -m wrightbi.cli ingest-he-employees --location 104609
python -m wrightbi.cli ingest-he-cleans    --location 104609 --start 2026-06-01 --end 2026-06-30
# offline: parse a saved API-Viewer XML file, no creds
python -m wrightbi.cli ingest-he-sample sample_labor.xml --method labor
```
Omit `--location` to loop every hotel in the config crosswalk. Daily-grain loads
use window-replace (delete the date range, re-insert) so re-pulls are idempotent
and pick up corrections.

### Cross-source join
`config.json > hotel_effectiveness.hotels` maps each HE `he_location_id` to its
ProfitSword `site_tag`. That's how one property carries both feeds on a single
`dim_hotel` row (verified: ProfitSword site 079 + HE location 104609 = one hotel).

### Before HE can run live
Per the HE 3rd-Party API Overview, your user needs **Web Services/API access**
enabled (user type `3rd Party Integration` or the permission added to your login),
assigned to the hotels, with **no department filters** and **wage visibility** —
otherwise API Viewer won't appear under Reports > Export Data & API. Copy the
**base URL** and confirm the **XML record element name** from API Viewer into
`config.json` (`base_url`, `record_element`). GetRevenue's bearer-token
generation endpoint is still an open item; paste a token into
`revenue_bearer_token` for now.

> Note: HE also has a native **RevSync / Labor Sync** integration that pushes HE
> labor & revenue *into* ProfitSword. If that's enabled, some of this data may
> already reach you through the ProfitSword feed — worth confirming before
> double-loading.
