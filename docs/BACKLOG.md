# Backlog

Discrete work packages. Each one is scoped so a single dev or agent can pick it up,
work it without blocking on the others, and hand it back. Before starting one, read
`AGENTS.md` and `docs/ARCHITECTURE.md`. When done, add a DEVLOG entry and update the
status here.

Status legend: TODO, IN PROGRESS, BLOCKED, DONE.

Dependencies use the item IDs below.

---

## Done

### GUEST-ACCESS — Revocable share links — DONE
Hashed, expiring guest tokens verified alongside `ADMIN_TOKEN`, a `?t=` link handler,
and `guest-new` / `guest-list` / `guest-revoke` / `guest-publish` CLI commands backed
by the `wrightbi-guest-tokens` secret. See DEVLOG 2026-08-11.

### PS-INGEST — ProfitSword ingest pipeline — DONE
ProfitSword adapter, SQLite store, CLI, verified against sample. See DEVLOG 2026-07-14.

### HE-ADAPTER — Hotel Effectiveness adapter — DONE
HE adapter, tables, CLI, offline test, cross-source join verified. See DEVLOG.

### PS-LIVE — First live ProfitSword pull — DONE
Confirmed the tenant API contract and loaded all 12 months of 2025 actual, budget,
and forecast data. The store holds 119,105 financial rows across 11 hotels with full
hotel-month coverage, every core scorecard tag, and no duplicate natural keys. See
DEVLOG 2026-07-14.

### QUERY-LAYER — Scorecard SQL view layer — DONE
Built and tested the staged scorecard views, loaded prior-year inputs, and reconciled
132 live hotel-month rows across 3,696 DAX-equivalent metric comparisons with zero
mismatches. See DEVLOG 2026-07-14.

### API-LAYER — Read API over the store — DONE
Added the Flask and gunicorn read API with health, hotels, periods, scorecard filtering,
optional bearer auth, and true read-only database connections. Verified over real HTTP
against the live local store. See DEVLOG 2026-07-14.

### GSS-ADAPTER — Brand guest scores source — DONE
Used ProfitSword's consolidated GSS endpoint instead of separate brand adapters. Added
normalized storage, live and offline ingest, benchmarks, and both guest-score points in
the scorecard. See DEVLOG 2026-07-14.

### PERIOD-STATUS - Certified actual versus open forecast selection - DONE
Added explicit portfolio-month certification, CLI controls, a reporting-period view,
and consistent current-scenario selection throughout the scorecard. All 24 loaded
historical periods are certified. See DEVLOG 2026-07-14.

### FRONTEND - Web scorecard UI - DONE
Added a responsive Flask-served dashboard with the four legacy views, shared filters,
period-basis messaging, portfolio summaries, financial exceptions, and year trends.
See DEVLOG 2026-07-14.

### BOOKING-PACE - Sales pace dashboard - DONE
Confirmed and integrated ProfitSword SalesPaceRooms with privacy-minimized snapshots,
coverage-aware pickup comparisons, live portfolio data, API contracts, and a dedicated
dashboard tab. See DEVLOG 2026-07-14.

### DASHBOARD-DESIGN - Flexible CPOR and forward outlook - DONE
Selected all three concepts after owner review. The final direction uses an 11-hotel
month-by-month outlook, explicit forecast-freshness warnings, portfolio risk, flexible
CPOR, and a shared hotel drilldown. Production packages are listed below. See DEVLOG
2026-07-14 and `docs/DASHBOARD_WORKSHOP.md`.

### DASHBOARD-MOCK-DETAIL - Monthly numeric hotel drilldown - DONE
Revised the approved mock with a one-month Outlook mode, selectable starting month,
clickable hotel-month cells, a 12-month hotel navigator, and actual or forecast,
budget, and variance dollars in the hotel workspace. See DEVLOG 2026-07-14.

### OUTLOOK-MATRIX - Hotel by month financial outlook - DONE
Loaded 2026 financials, confirmed the 11-hotel active scope, added forecast-change
tracking and the `/api/v1/outlook` contract, and shipped the production Hotel Outlook
with current-month default and numeric hotel detail. See DEVLOG 2026-07-14.

### FIX-PACK - Code review fixes from 2026-07-15 - DONE
Outlook uses dollar-variance signs with a neutral missing-budget state, the API access
button follows ADMIN_TOKEN, scorecard history uses one annual query, and `/mockups` is
disabled unless WRIGHTBI_MOCKUPS=1. Verified with 43 tests and a synthetic browser
check covering null budget and negative budget GOP. See DEVLOG 2026-07-15.

---

### PIPELINE-HARDENING — Code review fixes and repo hygiene — DONE
Fixed labor window-replace datatype clobbering, HE 20k truncation guard,
ProfitSword 401 re-auth, unique HE crosswalk index, dead code and empty-date
window guard in cmd_he_sample, utcnow deprecation. Removed the truncated db +
hot journal. Documented the Cloud Run hosting target in ARCHITECTURE. Git init
still pending on the owner's machine (sandbox mount could not safely commit).
See DEVLOG 2026-07-14.

---

## Open, ready to hand off

**Remaining work order (owner decision 2026-07-15 evening, do these in sequence, no picking):**

1. DAILY-PULSE backend (DONE 2026-07-15)
2. DAILY-PULSE frontend (DONE 2026-07-15)
3. HOTEL-WORKSPACE (DONE 2026-07-15)
4. CPOR-EXPLORER (DONE 2026-07-15)
5. STR-WEEKLY-TAB (DONE 2026-07-16)
6. SCHEDULER (DONE 2026-07-15)
7. HOSTING (DONE 2026-07-15)

HE-ACCESS stays externally blocked. CONTEXT-NOTES and MCP-LAYER are stage two.
Any dashboard redesign beyond these packages is an owner workshop discussion,
not an agent task.

### CLOUD-JOB - Move nightly refresh off the laptop - DONE 2026-07-16 (agent: opus-cloud-job)
- **Goal:** run the nightly refresh as a Cloud Run Job on a Cloud Scheduler
  trigger so it no longer depends on the owner's laptop Task Scheduler job at
  4:30 AM.
- **Scope:** follow `docs/CLOUD_RUN_JOB_RUNBOOK.md` end to end: enable APIs,
  Artifact Registry repo, `wrightbi-config` secret, `wrightbi-refresh` service
  account with bucket objectAdmin plus secret accessor, build the job image from
  `Dockerfile.job`, deploy the `wrightbi-refresh` Cloud Run Job with config
  mounted at `/app/config.json`, execute once to prove the artifact advances,
  then create the `wrightbi-refresh-nightly` Scheduler trigger at 04:30
  America/Chicago and force one run. STR stays out of the default job steps.
- **Depends on:** SCHEDULER, HOSTING.
- **Done when:** two cloud runs succeed and the GCS artifact generation advances
  with `/readyz` reflecting it. Only then retire the local task. Do not disable
  the local "Wright.BI Nightly Refresh" task before that.
- **Completion checkpoint:** two clean cloud runs done (manual run 8 generation
  1784234311765864, Scheduler-forced run 9 generation 1784234803674850),
  `/readyz` reflects the latest. Five bring-up blockers fixed (ignore files,
  secret mount shadowing /app, placeholder creds in the secret, /app/data
  permissions, shell path handling). Local writer left ENABLED pending owner
  decision. See DEVLOG 2026-07-16.

### DAILY-PULSE - Last-night rooms performance view - DONE
- **Goal:** answer the owner's daily question: rooms sold last night, at what
  rate, versus forecast and budget. See docs/DASHBOARD_WORKSHOP.md "Owner
  direction 2026-07-15".
- **Backend scope:** confirm the ProfitSword `daily_extended` payload with a live
  single-day pull (endpoint already in config), add a day-grain fact table with
  scenario stamping (actual, budget, forecast) mirroring fact_financial, an
  ingest CLI with window-replace idempotency, and a query/API contract for per
  hotel-day rooms, occupancy, ADR, RevPAR, and revenue with forecast and budget
  variances.
- **Backend checkpoint:** contract, fact table, live/offline ingest, query, and API
  are built. The July 14 live pull loaded 33 complete rows: 11 active hotels times
  actual, budget, and forecast. Forecast rows use each stay date's prior-day
  `AsOfDate` snapshot and differ from actual at all 11 hotels. Query and API math
  reconcile exactly, Python compilation passes, and the full suite passes 48 tests.
- **Frontend scope:** a Daily tab that opens on last night across all active
  hotels, allows a trailing-days view, and drills into the day-by-day month grid
  for one hotel. This becomes the landing page.
- **Frontend checkpoint:** Daily Pulse is the landing view with one, three, and
  seven-day windows, issue-first sorting, forecast and budget deltas, responsive
  styling, and a bookmarkable hotel month grid. Live Chrome checks covered all 11
  hotels, trailing-window switching, the existing Scorecard tab, and the drill.
  JavaScript syntax, Python compilation, and all 48 tests pass.
- **Done when:** the owner can open the dashboard in the morning and see last
  night's rooms, rate, and variance per hotel without touching a filter.

### POLISH-PACK - Post-release small items - PARTIAL (code done, owner steps left)
- **Scope:** (1) DONE 2026-07-16: redeployed sign-in reload, localStorage
  persistence, password wording, STR Data through v6, and density redesign in
  revision `wrightbi-00005-pz5`; (2) DONE 2026-07-16: the Scorecard period select defaults to the
  current calendar month; (3) owner-side: backfill
  daily history with `ingest-profitsword-daily --start 2026-01-01 --end 2026-07-14`
  and publish the artifact so Daily month grids have depth.
- **Done when:** a first-time device signs in once and every tab works, the
  Scorecard opens on the current month, and hotel Daily grids show the year.

### STR-WEEKLY-TAB - Weekly market index view - DONE 2026-07-16
- **Goal:** a weekly STR tab showing every hotel's index performance and trends,
  used as a diagnosing tool alongside the financial data.
- **Resolved:** the revenue manager's tool arrived 2026-07-16 and served as the
  design reference (sample.data/STAR Dashboard Files.zip). Built in Wright.BI
  style per the owner, then iterated twice same day on owner review: final
  shape is Snapshot + Trends matrix + per-hotel drill-down with rooms revenue
  vs plan (see the three 2026-07-16 DEVLOG entries). 4W/12W/T12 rolling grains
  were not replicated; ingest from star reports later if the owner asks.
- **Live:** deployed 2026-07-16 in revision `wrightbi-00005-pz5`. The drill-down
  revenue table remains incomplete until the separate POLISH-PACK daily backfill.
- **Data:** already loaded. `fact_market` week grain holds occupancy, ADR, and
  RevPAR values, comp set values, indexes, index changes, and ranks per hotel
  week since June 2025.
- **Done when:** weekly index performance and trend lines are visible per hotel
  and portfolio-wide, and the tab reads only from the query layer.

### STR-REPORT-POLISH - Familiar weekly STAR view and contextual trends - DONE 2026-07-16
- **Goal:** preserve the current STR analysis default while adding an optional
  weekly STAR-style hotel view, hotel-relative trend highlighting, and compact
  values on the hotel trend chart.
- **Data boundary:** the corporate workbook supplies hotel-level weekly totals,
  comparisons, indexes, changes, and ranks. It does not supply hotel-level daily
  competitive-set values or Running 28 Days by day of week. The UI must not
  synthesize those missing STAR fields.
- **Done when:** the hotel overlay has an optional weekly report layout from real
  fields, the trend matrix highlights meaningful deviation from each hotel's own
  fitted trend instead of parity, chart points have readable adaptive labels, and
  tests plus handoff documentation are current.

### STR-CONTROL-POLISH - Sort direction and period-aware controls - DONE 2026-07-16
- **Goal:** make property sorting reversible, align trailing-window choices with
  weekly and monthly cadence, make YTD a selected-year result, and ensure the
  hotel KPI strip reflects an explicit selected period.
- **Done when:** ascending and descending sort both work, Weekly uses 8/13/26/52,
  Monthly uses 6/12/24/36, YTD has no trailing-window control, and selecting a
  hotel period updates every KPI in the top strip.

### STR-LABEL-POLISH - Clear STR navigation and streak wording - DONE 2026-07-16
- **Goal:** rename the navigation tab to STR Data and replace ambiguous down/up
  streak badges with cadence-specific decline or increase wording.
- **Done when:** the tab reads STR Data and streak badges identify both their
  length and whether they refer to weeks or months.

### STR-LIVE-DEPLOY - Publish STR revisions to Cloud Run - DONE 2026-07-16
- **Goal:** deploy the completed STR Data revisions through the idempotent Cloud
  Run script and verify the authenticated live experience.
- **Done when:** the new revision is ready, `/readyz` reports a ready artifact,
  and a live browser confirms STR Data, cadence controls, report view, trend
  labels, and period-aware hotel KPIs.

### DAILY-OOO - Out-of-order rooms on the daily calendar - DONE 2026-08-17
- **Goal:** show how many rooms were out of order on the Daily pulse hotel
  calendar, so a weak occupancy night is not misread as weak demand when a
  chunk of the hotel was unsellable.
- **Done when:** DailyExtended ingests I00636, the daily API exposes the count
  plus sellable rooms and sellable occupancy, and each calendar tile carries the
  count with a month total in the dialog header.
- **Owner step left:** backfill history with
  `python -m wrightbi.cli ingest-profitsword-daily` per month from 2025-07-01,
  then publish. Until a month is re-ingested the header reads "Out-of-order
  rooms not loaded for this month" rather than claiming zero.

### STR-V6-HANDOFF - Consolidate the deployed STR checkpoint - DONE 2026-07-16
- **Goal:** give the next agent one complete inventory of behavior, files,
  deployment evidence, validation, source-control state, and remaining work.
- **Done when:** HANDOFF_PROMPTS, DEVLOG, and BACKLOG agree on the deployed
  revision and the next worker can resume without reconstructing this session.

### CPOR-EXPLORER - Selectable line-item CPOR - DONE
- **Goal:** restore flexible cost selection with safe item-tag identity and hotel
  comparisons.
- **Scope:** add the item catalog and selectable CPOR query contract, prevent total and
  component double counting, expose the read API, and connect the approved mock UI.
- **Depends on:** QUERY-LAYER, FRONTEND.
- **Completion checkpoint:** the catalog and CPOR endpoints plus the production HTML,
  CSS, and JavaScript explorer are complete. Users can switch between nine curated
  favorites and the full searchable live catalog, combine safe item tags, compare a
  contiguous weighted period across all active hotels, filter one hotel, and open the
  shared hotel workspace without losing CPOR state. Total items must stand alone and
  incomplete item or room ranges return unavailable values. JavaScript syntax,
  Python compilation, all 51 tests, and live desktop and responsive Chrome checks pass.
- **Done when:** users can search and combine approved financial items and compare all
  active hotels against budget and prior year.

### HOTEL-WORKSPACE - Shared hotel drilldown - DONE
- **Goal:** make a hotel clickable from Outlook, Portfolio Risk, and CPOR, with one
  consistent place to investigate its numbers.
- **Scope:** add a bookmarkable hotel and month route, a 12-month table with current,
  budget, and variance dollars, P&L line-item variance drilldown, forecast-hygiene
  status, and seams for STR and operating notes.
- **Depends on:** OUTLOOK-MATRIX. Core monthly detail is complete; line-item P&L
  expansion can share the CPOR-EXPLORER item catalog.
- **Completion checkpoint:** `/api/v1/hotel-workspace` returns full-year monthly
  context and completeness-safe GL-account variances for a contiguous range. The
  shared dialog adds From and Through controls, item search, STR and guest context,
  forecast hygiene, the 12-month table, and stable URL state. A composite fact index
  keeps one-hotel reads below a tenth of a second on the live store. All 50 tests and
  live desktop/responsive browser checks pass.
- **Done when:** selecting a hotel preserves the hotel and period in the URL and opens
  reconciled monthly and P&L detail from the query layer.

### CONTEXT-NOTES - Revenue-call and executive-report notes - TODO (stage 2)
- **Goal:** place operating explanations beside the relevant hotel and reporting
  period.
- **Scope:** confirm the transcript tool export, define note source, meeting date,
  hotel, reporting period, summary, tags, and source-link metadata, then add reviewed
  import and display paths. Keep raw transcripts outside the dashboard unless needed.
- **Depends on:** HOTEL-WORKSPACE and a transcript export sample.
- **Done when:** reviewed revenue-call and monthly executive notes can be attached to
  the correct hotel and period with visible source and date provenance.

### HE-ACCESS — Enable and configure Hotel Effectiveness live pull — BLOCKED (and re-scoped 2026-07-15)
- **Cost update:** HE quoted an added monthly fee for API access. Owner declined
  for now. Do NOT build a login scraper; the site has MFA and automated logins
  are brittle and likely violate HE terms.
- **Cheaper paths to evaluate, in order:** (1) ask Actabl whether RevSync /
  Labor Sync already pushes HE labor into ProfitSword, so the existing API
  covers it; (2) HE scheduled email report exports parsed with the same
  emailed-file pattern proven by the STR adapter; (3) accept ProfitSword TOTRMPY
  as sufficient, since the scorecard labor points already work without HE.
- **Original blocker (only relevant if the API fee is ever accepted):** HE
  support must enable API access on the `Wright.bi` user (type
  `3rd Party Integration`, hotels assigned, no department filters, wage visibility).
  Ticket 844973 / he-support@actabl.com.
- **Scope after unblock:** log in as `Wright.bi`, open Reports > Export Data & API >
  API Viewer, copy the base URL and the six-digit Hotel IDs. Set `base_url`,
  `record_element` (the repeating XML element name), and the `hotels` crosswalk in
  config. Resolve the GetRevenue Bearer token generation and set `revenue_bearer_token`.
  Run `ingest-he-labor` / `-revenue` for a hotel and a date range.
- **Files:** `pipeline/config.json`.
- **Done when:** `fact_labor` and `fact_revenue` populate for at least one hotel and
  join to the correct `dim_hotel` row.

### STR-ADAPTER — STR RevPAR index source — DONE (manual file ingest; email automation moved to SCHEDULER)
- **Goal:** bring in STR RevPAR index and index change per hotel/period.
- **Delivery decision:** emailed password-protected Excel star reports (weekly and
  monthly, different passwords). File-first design; email automation later.
- **Checkpoint:** `sources/str_reports.py`, `fact_market`, `str.hotels` crosswalk,
  `ingest-str-file` CLI, and the `vw_scorecard` RevPAR join are built and tested.
  The 2025-07-20 weekly star is loaded (13 hotels, week + MTD grains).
- **Completed 2026-07-15:** both passwords in `.env`, weekly and monthly stars
  loaded (week, mtd, month, ytd grains), RevPAR index and change feed
  overall_score for all 11 active hotels. Email-forwarding automation is tracked
  under SCHEDULER.
- **Done when:** monthly RevPAR index flows into overall_score and a routine
  weekly/monthly ingest path exists.

### SCHEDULER - Automated nightly ingest - DONE
- **Goal:** keep the store fresh without manual runs.
- **Scope:** orchestrate the live, available ProfitSword financial, GSS, Daily
  Pulse, booking-pace, and dropped STR file paths with one unattended command,
  durable run status, failure exit codes, and a Windows Task Scheduler install path.
  HE remains excluded while paid API access is declined.
- **Depends on:** PS-LIVE. HE-ACCESS is not required while that source is declined.
- **Completion checkpoint:** `refresh` and `refresh-status`, the run and step ledger,
  raw-pull outcome audits, active-hotel scope, incremental STR detection, optional
  failure webhook, and tested PowerShell runner and installer are complete. A full
  five-step live run succeeded in 81 seconds. The enabled `Wright.BI Nightly Refresh`
  task runs at 4:30 AM local time with catch-up and retry settings. All 56 tests pass.

### MCP-LAYER — Expose data via MCP (stage two) — TODO
- **Goal:** let other tools and agents query Wright.BI data through an MCP-style
  protocol.
- **Scope:** an MCP server over the same store / API layer. Design only until the core
  dashboard is live.
- **Depends on:** API-LAYER.

### HOSTING - Move from local to online - DONE
- **Goal:** make the dashboard reachable beyond the owner's machine when ready.
- **Scope:** choose a host, move the store (SQLite to Postgres if needed), deploy the
  API and front end, add auth. The adapter/store/serving split means this is a swap,
  not a rewrite.
- **Depends on:** FRONTEND, API-LAYER.
- **Completion checkpoint:** stage-one production is live on Cloud Run behind
  Secret Manager bearer auth. The non-root container atomically serves validated GCS
  SQLite generations, the nightly task publishes consistent snapshots, and the
  idempotent deploy script provisions and verifies the full path. Hosted API and
  authenticated browser checks pass, as do all 64 local tests.
