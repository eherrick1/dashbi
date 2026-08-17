# Architecture

Durable design reference for Wright.BI. If code and this doc disagree, that is a bug
in one of them. Update this doc when the design changes.

## Goals and constraints

- Replace a single-user Power BI Balanced Scorecard with a web dashboard that others
  can reach by URL, with no per-seat BI license.
- Pull from several sources that arrive in different shapes (ProfitSword financials,
  Hotel Effectiveness labor, STR RevPAR index, brand guest scores) and unify them.
- Local-first now. Built so hosting is a later swap, not a rewrite.
- Leave room to expose the data through an MCP-style protocol later (stage two).
- Owner does the backend heavy lifting. The front end is intentionally the thin part.

## High-level shape

```
  Source APIs            Adapters              Store                Serving (future)
  -----------            --------              -----                ----------------
  ProfitSword   ---->  profitsword.py  ---\
  Hotel Eff.    ---->  hotel_effect..py ----> normalized SQLite --> query/view layer
  STR (future)  ---->  (str.py)         --/    (fact + dim)          |    |
  ProfitSword GSS -->  profitsword.py   -/                           v    v
                                                                  web UI  MCP server
```

The hard boundary is **adapter -> normalized store**. Everything downstream (query
layer, API, web UI, MCP) reads the store and never calls a source API directly. This
is what lets sources, storage, and presentation be worked on independently.

## Design principles

1. **One normalized store is the contract.** Adapters translate each source's raw
   payload into the shared schema below. Downstream code only knows the schema.
2. **Every property joins through `dim_hotel`.** Sources use different hotel IDs
   (ProfitSword `siteTag` `079`, HE six-digit `locationid` `104609`). `dim_hotel`
   carries a column per source ID so one property is one row across all feeds.
3. **Idempotent loads.** Re-running an ingest replaces, never duplicates. Monthly
   financial data uses upsert on a natural key. Daily-grain data uses window-replace
   (delete the date range for a hotel, then re-insert).
4. **Offline path per source.** Each source can normalize a saved sample file with no
   credentials, so logic is testable without live access.

## Data model (SQLite: `pipeline/data/wrightbi.db`)

| Table | Source | Grain | Key |
|-------|--------|-------|-----|
| `dim_hotel` | all | one property | `hotel_id`; unique `profitsword_site_tag`; unique-when-present `he_location_id`; carries `str_id` and explicit `is_active` portfolio scope |
| `reporting_period_status` | accounting control | one portfolio month | year + month; status is `open` or `certified_actual` |
| `forecast_freshness` | pipeline control | site + forecast month | content fingerprint, row count, last observed time, and last detected change time |
| `fact_financial` | ProfitSword | site + item_tag + year + month + scenario | that 5-tuple (upsert) |
| `fact_guest_score` | ProfitSword GSS | site + year + month + metric | that 4-tuple (upsert) |
| `fact_sales_pace` | ProfitSword SalesPaceRooms | site + as-of date + stay date + status | that 4-tuple; booking details are aggregated before storage |
| `sales_pace_load` | pipeline control | site + as-of date + requested stay window | records complete snapshot coverage, including zero-row responses |
| `fact_room_daily` | ProfitSword DailyExtended | site + date + scenario | that 3-tuple; scenario-scoped window replace; `available_rooms` is full inventory and `out_of_order_rooms` is posted separately |
| `dim_employee` | HE GetEmployees | location + employee | `he_location_id` + `eeid1` (upsert) |
| `fact_labor` | HE GetLabor | shift/day detail | window-replace by location + date |
| `fact_revenue` | HE GetRevenue | location + date + variable | window-replace |
| `fact_cleans` | HE GetCleans | location + date + employee | window-replace |
| `fact_market` | STR star files | STR property + grain (`week`/`mtd`/`month`) + period window | str_number + grain + period_start + period_end (upsert); values keep source units (percent numbers, base-100 index points) |
| `raw_pull` | all | one API call | audit log of every pull |
| `refresh_run` | scheduler | one unattended execution | requested step list, run status, start and finish times, and failure summary |
| `refresh_step` | scheduler | one source step in a refresh run | run + step; status, result count, timing, and error message |

Schema lives in `pipeline/wrightbi/storage.py` (`SCHEMA` string). To move to Postgres
later, reimplement `connect()` and the few SQLite-specific clauses; the shape holds.
`fact_financial` also has a composite hotel, period, item, and scenario index for
hotel-workspace range reads; it does not change the fact grain.

## Source: ProfitSword (financials)

- Auth: username + password are sent as an OAuth password grant to the tenant's
  `/PS-Handlers/token` endpoint. The returned access token is sent in the
  `access_token` query parameter and Bearer header. The adapter caches it on disk and
  refreshes with a 5-minute safety buffer, so callers never juggle tokens.
- Endpoint of record: `monthly extended` (also `daily extended` for day grain).
- **No scenario field in the payload.** Scenario is derived from which `datasetId` you
  request and stamped by the adapter: actual = `-3`, budget = `2`, forecast = `1`.
  `ingest-profitsword` pulls each, tags it, unions them.
- Payload is a flat list of records with 10 fields: `siteTag, siteName, accountNumber,
  statAccount, itemTag, description, year, month, stat, amt`. Everything keys off
  `itemTag`.
- **Scorecard needs only 5 item tags** from ProfitSword: `RF0001` (occupied rooms),
  `TOTOPRV` (total operating revenue), `TOTGOP` (GOP), `TOTRMEX` (rooms expense),
  `TOTRMPY` (rooms labor). One hotel-month returns ~320 rows if you pull everything.
  Actabl can build an "item list" ID limited to the tags we need; set it in config as
  `scorecard_item_list_id` and payloads shrink from ~320 rows to ~5.
- Each complete forecast ingest calculates a stable content fingerprint per hotel and
  month. `forecast_freshness` advances `last_seen_at` on every pull and advances
  `last_changed_at` only when normalized content changes. This supports a Thursday
  refresh expectation for the current month plus the following two months without
  storing full historical forecasts. It proves that data changed, not which user
  reviewed or saved it.
- ProfitSword also consolidates brand guest surveys through the authenticated GSS
  endpoint. `fact_guest_score` stores monthly score, response quantity, benchmark
  score, and benchmark quantity by metric description. The scorecard uses `Primary
  Metric - Intent to Recommend (Property)` and `Stay Score`.
- `SalesPaceRooms` supplies booking-detail rooms and revenue for one site, a future
  stay window (`BD` and `ED`), and a nightly `AsOfDate` snapshot. The pipeline
  aggregates before storage and does not retain booking names, account names, or
  sales-manager identity. Active on-the-books totals include only Definite and
  Tentative statuses. Cancelled, Lost Business, Prospect, and Turned Down remain
  available as status aggregates for future funnel analysis.
- `DailyExtended` uses `/PS-Handlers/api/DataPortalv3/DailyExtended` with ISO `BD`
  and `ED`, one `siteTag`, and the same scenario `dataSetID` values as monthly data.
  It returns the flat item-tag shape plus `date` and `asOfDate`. `fact_room_daily`
  stores RMAVL stat as available rooms, RF0001 stat as occupied rooms, TOTRMRV
  amt as rooms revenue, and I00636 stat as out-of-order rooms. Occupancy, ADR,
  and RevPAR are derived downstream. Actual
  and budget use current pulls. Forecast uses a separate call for each stay date with
  `AsOfDate` set to the prior day, preserving the operating forecast that existed
  before the stay date actualized.
- Available rooms (RMAVL) is full physical inventory and does not net out rooms
  posted out of order, so sellable inventory is available minus out of order.
  ProfitSword omits the tag entirely on days with none (the pipeline pulls with
  `includeZeroes=N`), so the normalizer reads an absent tag as zero and reserves
  NULL for rows loaded before this statistic was collected.
- Only the actual scenario's I00636 is trustworthy. Budget does not carry it.
  Forecast mirrors actual on a prior-day snapshot pull but returns negative
  values on the forward forecast pass, where it acts as an adjustment line
  rather than an inventory count, so the query layer reads actual only and
  rejects a negative count. See DEVLOG 2026-08-17.

## Source: Hotel Effectiveness (labor, revenue, cleans, employees)

- Response format is **XML**, not JSON. The adapter has a generic XML flattener; set
  `record_element` in config once you see the real payload in API Viewer for an exact
  parse.
- Auth: HTTP **Basic** for GetLabor/GetEmployees/GetCleans, **Bearer** for GetRevenue
  (token generation endpoint still unknown; paste a token into config for now).
- Limits: one hotel per call, max 31 days, max 20,000 records. The adapter chunks date
  ranges into windows (default 25 days) automatically.
- GetLabor datatype codes: `1` actual, `2` realtime standard/plans, `3` forecast
  standard, `6` scheduled shifts.
- Access requirement: the API user must be type `3rd Party Integration`, assigned to
  the hotels, with no department filters and wage visibility, or API Viewer will not
  appear. Our HE service user is `Wright.bi`.

## Source: STR (market RevPAR index)

- No self-serve API. Weekly and monthly star reports arrive by email as
  password-protected Excel workbooks; weekly and monthly use different passwords
  (`WRIGHTBI_STR_WEEKLY_PASSWORD` / `WRIGHTBI_STR_MONTHLY_PASSWORD` in `.env`).
- The file is the source of record: `ingest-str-file <path>` decrypts in memory,
  detects weekly vs monthly from the `*_YYYYMMDD.xlsx` name (day `00` is monthly),
  and parses every per-hotel index sheet (Weekly Index, MTD Index, monthly
  equivalents). Email auto-forwarding can automate delivery later without parser
  changes.
- Hotels join through the `str.hotels` crosswalk in config (STR# to ProfitSword
  site tag). The adapter never creates `dim_hotel` rows; unmapped STR properties
  are reported and skipped.
- `vw_scorecard` reads month-grain rows only. Week and MTD grains are stored for
  future outlook context. Score rules preserve the legacy DAX: RevPAR index >= 100
  and index change >= 0.001 each score one point; missing months contribute zero.
- STR data is licensed: star report files are gitignored (`sample.data/str/`).

## Unattended refresh

`python -m wrightbi.cli refresh` is the stage-one scheduling boundary. One dated run
attempts the independent source steps in order and continues after a step failure so
one unavailable feed does not block the others. The default plan refreshes the current
year of ProfitSword financials and GSS, prior-night DailyExtended for the 11 active
hotels, a 180-day SalesPaceRooms window for those active hotels, and new filenames in
the dropped STR directory. Hotel Effectiveness is excluded while paid API access is
declined.

Every source call keeps its existing `raw_pull` audit. The scheduler also writes one
outcome audit per step plus `refresh_run` and `refresh_step` records. A failed run
returns process exit code 1 after all selected steps have been attempted. If
`WRIGHTBI_ALERT_WEBHOOK` is configured in the ignored `.env`, it posts a short failure
message without credentials or source payloads. `refresh-status` reads the durable
ledger, and `--steps` supports a focused recovery run.

`scripts/run_scheduled_refresh.ps1` resolves the repo and Python paths and writes
timestamped logs under ignored `pipeline/data/logs`. The companion installer creates
or updates one daily Windows Task Scheduler entry with start-when-available, three
15-minute retries, and a three-hour limit. Installation is an explicit operator step;
the repository never registers a machine task during setup or tests.

## Adding a new source (STR, guest scores, anything)

1. Create `pipeline/wrightbi/sources/<name>.py` implementing `Source.pull()` and
   `Source.normalize()` from `sources/base.py`.
2. Add its fact table(s) to `storage.py:SCHEMA` and a load helper (upsert or
   window-replace). Reuse `ensure_hotel_*` so the property lands on the right
   `dim_hotel` row; add a source ID column to `dim_hotel` if needed.
3. Add a CLI subcommand in `cli.py` (live) plus an offline `*-sample` command.
4. Add a config block with base URL, auth, and a hotel crosswalk.
5. Update this doc's data-model table, add a DEVLOG entry, close the BACKLOG item.

## Scorecard logic (for the query layer)

The Power BI measures are exported verbatim in `dax_measures.txt` and are the spec for
the SQL view layer that will sit on the store. Key measures and where their inputs come
from:

- Revenue and GOP: `Total Revenue` = sum of `amt` where `itemTag = TOTOPRV`; `Total
  GOP` = where `itemTag = TOTGOP`. Actual vs budget comes from the `scenario` column.
- CPOR family: expenses divided by occupied rooms (`RF0001` stat). Rooms labor CPOR
  uses `TOTRMPY`; rooms CPOR uses `TOTRMEX`. Compared vs budget and vs last year.
- Flow-through / GOP efficiency: (GOP variance) / (revenue variance), with sign-aware
  handling for flat, positive, and negative revenue swings.
- `Overall Score`: a 0 to 11 points model that sums pass/fail flags across revenue,
  GOP, labor CPOR, RevPAR index, and guest scores.
- External inputs: RevPAR index comes from **STR**. Intent to Recommend and Stay Score
  are already consolidated across brands by the ProfitSword GSS endpoint and merge on
  hotel + period through `fact_guest_score`.

The query layer reproduces these in versioned SQL views so the front end reads
finished numbers. The implementation is `pipeline/wrightbi/views.sql`, managed by
`pipeline/wrightbi/query.py` and the `create-views` CLI command.

### Query layer contract

The views are staged so each concern has one boundary:

| View | Contract |
|------|----------|
| `vw_financial_monthly` | one hotel-month with the five core tags pivoted into explicit actual, budget, and forecast inputs |
| `vw_reporting_periods` | one loaded month with its accounting status and selected `actual` or `forecast` data basis |
| `vw_sales_pace_daily` | privacy-minimized active rooms and revenue by hotel, snapshot, and future stay date, with definite and tentative components |
| `vw_scorecard_periods` | one complete current scenario plus the same month's prior-year actual inputs |
| `vw_scorecard_metrics` | revenue, GOP, margin, CPOR, flow-through, GOP efficiency, and comparison indexes |
| `vw_scorecard` | stable API/UI row with component score flags, a 0 to 7 financial subtotal, and the final 0 to 11 score shape |

All downstream readers should use `vw_scorecard` through the read-only functions in
`query.py`. They should not recalculate measures or query facts directly.

Scenario semantics are explicit. Raw actual, budget, and forecast values remain in
separate columns. Score-driving `current_*` fields use actual only when accounting has
marked the month `certified_actual`; an open or unclassified month uses the complete
primary forecast scenario. This prevents a scorecard row from mixing partially booked
actual revenue with forecast expenses or rooms. The switch is portfolio-wide at the
month grain and is controlled with `set-period-status` or `certify-through`.

Accounting normally certifies the prior month around the 15th, but the pipeline does
not infer certification from the calendar. The explicit control records when the
month was certified and allows reopening if accounting changes its decision. Daily
actualized room information is a separate future daily or month-to-date presentation;
it does not change the full-month scorecard basis. Historical forecast snapshots are
out of scope. The store retains only the latest actual, budget, and primary forecast
for each natural key.

The STR RevPAR fields join from `fact_market` at month grain and stay `NULL` for
months without a loaded monthly star. ProfitSword GSS supplies the two guest-score
fields. Missing inputs
contribute zero score points, matching DAX comparison behavior. `financial_score` and
`financial_score_possible = 7` distinguish the currently testable subtotal from
`overall_score_possible = 11`.

## Read API

`pipeline/wrightbi/api.py` is a thin Flask boundary over `query.py`. It exposes health,
hotel filters, available periods with status and data basis, and scorecard rows. The
API performs no measure math and contains no write endpoints. `ADMIN_TOKEN`, when set,
protects `/api/*` with a
Bearer token while leaving `/healthz` available to hosting probes. Local development
can leave it unset. Gunicorn serves the same app on Cloud Run.

`GET /api/v1/outlook` returns active hotel-month rows with actual-or-forecast current
values, budget, dollar and percentage variances, margin, rooms, CPOR, and forecast
freshness. Its policy metadata records Thursday refreshes, a three-month required
window, a 14-day confirmation threshold, and `last_change_detected` timestamp
semantics. The optimized query reads only the four required ProfitSword item tags and
joins monthly STR and guest context directly, avoiding the prior-year scorecard join.

`GET /api/v1/hotel-workspace` accepts one active hotel, year, and contiguous From and
Through months. It returns full-year monthly context plus GL-account current, budget,
prior-year, and variance values for the selected range. Current follows each month's
certified-actual or open-forecast basis. If an account is missing any selected month,
its aggregate is `NULL` rather than a misleading partial sum. Account identity is
always `item_tag`; account number and description are labels.

Flexible CPOR uses two read endpoints. `GET /api/v1/cpor/items` returns distinct,
amount-bearing ProfitSword items for active hotels, keyed by `item_tag` rather than
description. `GET /api/v1/cpor` accepts a year, contiguous start and end months,
repeated item tags, and an optional hotel. Current cost follows the certified-actual or
open-forecast basis independently for each selected month. Multi-month CPOR is always
`SUM(selected cost) / SUM(occupied rooms)` across the full range. Budget and prior-year
actual use the same weighted rule. Current, budget, and prior-year results are
unavailable unless every selected item and every occupied-room month is present, so a
partial range cannot look like a complete CPOR result. A total item must stand alone
because combining it with another item can count component costs twice.

`GET /api/v1/daily` accepts an inclusive ISO `start` and `end` window of at most 31
days plus an optional hotel. It returns active hotel-day actual, primary forecast,
and budget room inputs; derived occupancy ratios, ADR, and RevPAR; and
actual-minus-forecast and actual-minus-budget variances. All ratio and rate math lives
in `query.py`, not the browser. The forecast comparison is the DailyExtended snapshot
as of the day before each stay date, not the current forecast after actualization.

## Web dashboard

The stage-one web UI is served by the same Flask application at `/`. It uses semantic
HTML, responsive CSS, and dependency-free JavaScript in `wrightbi/templates` and
`wrightbi/static`. There is no separate frontend build or package manager. The UI
reads only the versioned API and never opens SQLite directly.

Daily Pulse is the landing view and reads `/api/v1/daily`. It defaults to the prior
calendar night across all active hotels, provides one, three, and seven-day windows,
and ranks hotel-days below forecast first. Each metric displays the actual value plus
the API-provided forecast and budget variances. Selecting a hotel opens a month grid
with visibly unavailable days where facts have not been loaded. `view`, `days`,
`daily_hotel_id`, and `date` URL parameters preserve the daily context.

The four legacy Power BI pages remain available as Scorecard, CPOR, Rooms labor, and Data tabs.
Period and property filters apply across them. CPOR is a production explorer backed by
the flexible CPOR endpoints. It provides curated favorites, full-catalog search,
item-tag selection chips, a total-item double-counting guard, contiguous weighted
periods, completeness status, and all-hotel comparisons. Its URL preserves the range,
catalog mode, repeated item tags, and optional global hotel filter. Selecting a hotel
opens the shared workspace without changing that global filter.

The scorecard also adds a financial
score trend and a financially defined exceptions filter. Period status is prominent
so users can see whether `current_*` values mean certified actual or primary forecast.
The selected period loads first; the year trend loads asynchronously through
`GET /api/v1/scorecard/history` so it cannot delay the operating table.

The STR Data tab keeps Snapshot and Trends as portfolio-level analysis views. The Trends
matrix colors each cell by its residual from that hotel's least-squares fitted trend,
with metric-aware neutral tolerances, rather than by the fixed base-100 parity line.
This exposes a hotel moving below its own normal trajectory even when it remains above
100. Selecting a hotel opens Analysis by default and offers an optional weekly STAR
report layout using the source-supported Total, percent-change, and rank fields for
Occupancy, ADR, and RevPAR. The corporate workbook does not supply hotel-level daily
competitive-set or Running 28 Days detail, so the UI labels that boundary and never
synthesizes those fields. The drill-down trend chart uses adaptive point labels to
preserve readability across 8, 13, 26, and 52-period windows.

STR control semantics follow reporting cadence. Weekly trailing windows are 8, 13,
26, and 52 weeks; Monthly windows are 6, 12, 24, and 36 months, with the selection
remembered independently per cadence. YTD is not a trailing window. Its selector has
one entry per loaded year and resolves to the latest available cumulative YTD row in
that year, while its context chart uses only that year's loaded monthly points. Hotel
Analysis has an explicit period selector; its header and KPI strip always describe
that selected row. Opening a portfolio row carries its period into the hotel overlay
and expands the trailing window only as far as needed to contain it.

Booking pace is a fifth tab backed by explicit nightly SalesPaceRooms snapshots. It
compares the same future stay window across two as-of dates and reports room and
revenue pickup. `sales_pace_load` proves snapshot coverage even when the source returns
zero bookings, so a full cancellation appears as negative pickup instead of vanishing.

Hotel Outlook is a production tab backed by `/api/v1/outlook`. It defaults to the
current month, lists the 11 explicitly active hotels, and keeps percentage cells
compact for scanning. One month, Next 3, Rest of year, and Full year are available.
Selecting a cell opens that hotel and month with revenue, GOP, budget and dollar
variances, margin, occupied rooms, CPOR, and a full-year numeric table. The shared
hotel workspace also shows loaded STR and guest context plus searchable P&L account
variances over a bookmarkable contiguous range. Future reviewed operating notes have
an explicit stage-two seam; the UI never displays raw transcript content.

Outlook cell color is based on the signs of the revenue and GOP dollar variances,
not percentage division. Both values at or above budget are favorable, one below
budget is a watch state, and both below budget are unfavorable. Missing budget data
is always neutral. This rule also behaves correctly when budget GOP is negative.
Cells use dollar variance text when a zero or negative budget makes a percentage
undefined or directionally misleading.

When `ADMIN_TOKEN` is configured, the browser can submit it to the API access dialog.
The token persists in `localStorage` (owner decision 2026-07-15: enter once per
device rather than per tab) and is attached only to `/api/*`
requests. The HTML shell contains no scorecard data.

### Guest access

`ADMIN_TOKEN` is the owner credential and is never shared. Anyone else who needs to
look at the dashboard gets their own token, minted with `guest-new`. Only its
SHA-256 hash, a name, and an expiry date are published to the service through the
`WRIGHTBI_GUEST_TOKENS` environment variable, backed by the `wrightbi-guest-tokens`
secret. The running container therefore holds nothing that could be handed to a new
person. The local master list is the ignored `pipeline/data/guest_tokens.json`; the
raw token appears once, in the share link, and is not stored.

Two independent kill switches follow. Expiry is carried by the token itself and is
inclusive of its last valid date. Revocation is removing the entry and running
`guest-publish`, which adds a secret version and updates Cloud Run pinned to that
version. Pinning is required: a new secret version alone would leave running
instances on the old list until their next cold start. Expiry and revocation are
per person, so neither disturbs the owner token or the other guests.

A guest link carries the token as `?t=`. The shell claims it into `localStorage`
and strips it from the URL. Guest access is read-only in the same way owner access
is: the API has no write endpoints, and the hosted UI hides ingest actions whenever
it is serving the published artifact. An expired token receives a 401 with code
`access_expired` and its date so the holder can tell a dead link from a wrong one.

The illustrative `/mockups` route is disabled by default. Local design sessions can
enable it with `WRIGHTBI_MOCKUPS=1`; hosted deployments leave the flag unset.

## Production hosting

Stage one is live in project `capital-processor`, region `us-central1`:

| Resource | Production value | Purpose |
|----------|------------------|---------|
| Cloud Run service | `wrightbi` | Python 3.12, Flask, and gunicorn; one 1 GiB instance maximum |
| Service URL | `https://wrightbi-u3zy5zun5a-uc.a.run.app` | Public dashboard shell and protected read API |
| GCS bucket | `capital-processor-wrightbi` | Uniform-access database artifacts |
| GCS object | `artifacts/wrightbi.db` | Validated, transactionally consistent SQLite snapshot |
| Service account | `wrightbi-dashboard` | Runtime identity with object-viewer access only |
| Secret | `wrightbi-admin-token` | Pinned `ADMIN_TOKEN` version for API bearer auth |
| Secret | `wrightbi-guest-tokens` | Pinned list of hashed, expiring guest tokens |

The local 4:30 AM refresh remains the only writer. After all source steps succeed, it
uses SQLite's backup API to create a consistent temporary snapshot, validates
`quick_check` and the required read objects, and uploads that snapshot to GCS. The
Cloud Run service downloads the object to `/tmp/wrightbi.db` before gunicorn starts.
Every five minutes it checks the object generation, validates a changed download, and
atomically replaces the local file. A transient refresh failure keeps the last valid
database and reports a stale artifact state in readiness metadata.

The container runs as a non-root user, binds `0.0.0.0` on Cloud Run's injected `PORT`,
and stores no credentials or database in the image. Cloud Run is publicly invokable so
the dashboard HTML can load, but every `/api/*` request requires the Secret
Manager-backed bearer token. `/readyz` and `/healthz` remain public and expose only
database readiness, artifact mode, safe status, generation, and update time.

`scripts/deploy_cloud_run.ps1` idempotently enables services, provisions the bucket,
runtime identity and IAM, creates or reuses the admin secret, publishes the current
database, deploys from the root Dockerfile, verifies readiness, and updates the local
nightly task with the artifact destination. The local copy of the browser token is
ignored at `pipeline/data/cloud_admin_token.txt`.

Cloud SQL Postgres remains the stage-two option only if multi-writer or near-real-time
requirements appear. Keep SQL portable, keep all reads in the query layer, and retain
the environment-switched `WRIGHTBI_DB` boundary so that later change remains a storage
swap rather than an application rewrite.
