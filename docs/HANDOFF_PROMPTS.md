# Handoff Prompts

Paste one of these to a fresh agent (or hand to a dev) to start a work package. Each
prompt points at the repo docs and enforces the logging protocol, so the worker starts
oriented and records what they do. Work these roughly top to bottom; dependencies are
noted in each and in `BACKLOG.md`.

## Current checkpoint: fixed work order, July 15, 2026

### Live coordination checkpoint: stage-one production complete

FIX-PACK is complete in local commit `d61d2dd`. DAILY-PULSE backend is complete and
committed locally as `dbc0fa5`. DAILY-PULSE frontend is complete. No Daily Pulse
shared-file lock remains. Its frontend commit is `4a6b122`. HOTEL-WORKSPACE is also
complete in local commit `7082b6f`; no shared-file lock remains.

CPOR-EXPLORER is complete and its shared-file lock is released. The production
explorer provides curated favorites, full-catalog search, safe repeated item-tag
selection, contiguous weighted ranges, all-hotel comparison, optional global hotel
filtering, and links into the shared workspace. Total items must stand alone and
incomplete item or room ranges return unavailable values. Live Chrome covered
11-hotel and one-hotel views, selection guardrails, deep-link reopen and close,
responsive layout, and console output. JavaScript syntax, Python compilation, and all
51 tests pass.

SCHEDULER is complete and its lock is released. The orchestrator, refresh run and step
ledger, raw-pull outcome audits, optional failure webhook, incremental STR handling,
and PowerShell task scripts are built. Full live run 1 succeeded in 81 seconds across
all five steps. Follow-up run 2 limited pace to the 11 active hotels, and run 3 proved
all 63 audited STR files skip without parsing. All 56 tests pass.

The enabled `Wright.BI Nightly Refresh` Windows task is registered for 4:30 AM local
time, with the next run on July 16. It starts when available, retries three times at
15-minute intervals, has a three-hour limit, ignores overlaps, and uses the current
user's interactive limited session. Hotel Effectiveness stays excluded while paid API
access is declined.

SCHEDULER is committed locally as `c719c9a`. HOSTING is complete and its lock is
released. The fixed stage-one work order is complete; no dashboard, scheduler, or
hosting shared-file lock remains.

Container packaging, atomic GCS database bootstrap and refresh, consistent artifact
publishing, hosted health metadata, nightly publish integration, and an idempotent
deployment script are built. Thirty-three focused tests and the deployment `-WhatIf`
plan passed before activation.

Live hosting is now active at `https://wrightbi-u3zy5zun5a-uc.a.run.app` on revision
`wrightbi-00003-7h9`. The dedicated bucket, least-privilege service account, pinned
admin secret, 68 MB artifact, public shell, protected API, and readiness endpoint are
healthy. Hosted API reconciliation and authenticated desktop/responsive Chrome checks
pass with zero severe console messages. The 4:30 AM task now includes artifact publish.
The running service adopted a post-deploy artifact generation on its five-minute poll
without a new revision. All 64 tests and final documentation checks pass.

HOTEL-WORKSPACE is complete and its shared-file lock is released. The contract,
composite fact index, STR/GSS context, completeness-safe P&L ranges, and shared dialog
are in place. The optimized Outlook rows reconciled across all 132 live 2026
hotel-months with zero mismatches; one-hotel workspace reads take about 0.07 seconds.
Live Chrome covered search, range and month switching, invalid ranges, URL state,
responsive layout, and console output. JavaScript syntax, Python compilation, and all
50 tests passed at its checkpoint.

The live contract is confirmed. Use
`/PS-Handlers/api/DataPortalv3/DailyExtended` with ISO `BD` and `ED`, `dataSetID`, and
one `siteTag`. RMAVL stat is available rooms, RF0001 stat is occupied rooms, and
TOTRMRV amt is rooms revenue. Actual, budget, and forecast all returned the same flat
shape. `fact_room_daily`, scenario-window ingest, `query.daily_pulse`, and
`/api/v1/daily` are implemented. A July 14 live pull holds 33 complete rows for 11
active hotels times three scenarios. Forecast rows use the prior-day `AsOfDate`
snapshot, differ from actual for all 11 hotels, and preserve the operating comparison
before ProfitSword actualizes the date. Query and API coverage and all derived math
reconciled exactly. Python compilation and all 48 tests pass. The frontend should use
the API values directly and must not recalculate ratios or variances in JavaScript.
It must open on last night across active hotels, offer trailing-days windows, and
provide a one-hotel month grid drilldown while keeping existing views reachable.

The Daily Pulse frontend is the default landing view with one, three, and seven-day
windows, exception-first sorting, API-provided forecast and budget deltas, and a
bookmarkable hotel month grid. Live Chrome checks covered 11-row landing data,
trailing-window switching, the existing 11-row Scorecard, a 31-day hotel drill, and
responsive layout. Dashboard shell assertions, JavaScript syntax, Python compilation,
and all 48 tests pass. Keep the unrelated `.env.example` edit out of future commits.

A pre-existing `.env.example` change adds empty STR password placeholders. It contains
no secrets and is intentionally kept separate from FIX-PACK history.

Use this prompt first in the next session. It reflects current master plus the July 15
handoff updates. The owner has set a fixed work order; do not
offer alternatives or ask the owner to choose priorities. Older prompts below are
historical.

```
You are resuming work in the Wright.BI repo (github.com/eherrick1/dashbi, private,
branch master). Read AGENTS.md first, then docs/ARCHITECTURE.md, the two newest
entries in docs/DEVLOG.md, and the "Work order" section at the top of the open
items in docs/BACKLOG.md. Follow the mandatory logging protocol.

State as of July 15, 2026:
- All four sources are designed; three are live. ProfitSword financials, GSS guest
  scores, and sales pace are loaded for 2024 through 2026. STR arrives as emailed
  password-protected Excel star reports; the adapter, fact_market (week, mtd,
  month, ytd), and a full backload of 62 files (June 2025 through July 2026) are
  done. The owner is building a Power Automate flow to drop new star files into
  sample.data/str/.
  `python -m wrightbi.cli ingest-str-dir ../sample.data/str` loads them.
- The 11-point scorecard is complete: financial 7 points plus RevPAR index,
  RevPAR index change, intent to recommend, and stay score.
- Hotel Effectiveness API access carries an added fee that the owner declined. Do not
  scrape the MFA login. Check ProfitSword RevSync or Labor Sync first, then scheduled
  HE report exports. Ticket 844973 matters only if paid API access is reconsidered.
- Stage-one production is live on Cloud Run. The protected API reads validated GCS
  SQLite generations, and the 4:30 AM task refreshes sources then publishes the store.
- 64 tests pass: `python -m pytest -q` from pipeline/.
- STR passwords live in pipeline/.env; never commit .env, config.json, the
  database, star files, or transcripts (already gitignored).

FIX-PACK, both DAILY-PULSE layers, HOTEL-WORKSPACE, CPOR-EXPLORER, SCHEDULER, and
HOSTING are complete. STR-WEEKLY-TAB remains blocked on the owner's design artifact.
Do not invent that weekly UI before the artifact arrives. CONTEXT-NOTES and MCP-LAYER
remain stage two and require an owner decision before claiming them.
Read docs/DASHBOARD_WORKSHOP.md "Owner direction 2026-07-15" before any UI
work; it defines the cadence-based structure (daily pulse, weekly market,
monthly outlook) the owner chose. Claim each item in BACKLOG before
editing, finish each with the full test suite, a browser check for UI work, a
DEVLOG entry, and a git commit with a clear message. Push to origin when the
owner confirms.

Environment warnings that cost hours if ignored (all in AGENTS.md and DEVLOG):
run on local disk or copy the SQLite db to a local temp path via WRIGHTBI_DB and
copy back with an md5 check; if Python behaves as if code is old, clear or
redirect __pycache__; verify any file you write landed intact (the synced folder
can truncate writes).

Run Flask from the pipeline directory:
  cd pipeline
  python -m flask --app wrightbi.api run --port 5087

Do not use em dashes in repo prose. Keep SQL portable per ARCHITECTURE.
```

---

## PS-LIVE — first live ProfitSword pull

```
You are working in the Wright.BI repo. Read AGENTS.md first, then docs/ARCHITECTURE.md,
and follow the logging protocol in AGENTS.md (claim the item as IN PROGRESS in
docs/BACKLOG.md before you start, write a DEVLOG entry and set it DONE when finished).

Take BACKLOG item PS-LIVE. The ProfitSword adapter is already built and tested against
a saved sample; your job is the first live pull. The endpoint paths, token request body,
and token response field in config are best-guess defaults that need to be confirmed
against Nathan's Postman collection.

Steps:
1. From the Postman collection, get the exact token request (URL, method, body shape,
   and the JSON field that holds the token) and the monthly-extended request URL.
2. Update pipeline/config.json (endpoints, token_response_field) and, if the token body
   is not JSON {username,password}, adjust sources/profitsword.py token().
3. Run: python -m wrightbi.cli ingest-profitsword --year 2025 for actual, budget, and
   forecast.
4. Confirm fact_financial holds a full year of all three scenarios and status counts
   look right.

Run on a local disk, not a network mount (see AGENTS.md gotchas). Do not commit
config.json. When done, log it.
```

---

## HE-ACCESS — enable and configure the Hotel Effectiveness live pull

```
You are working in the Wright.BI repo. Read AGENTS.md first, then docs/ARCHITECTURE.md,
and follow the logging protocol (claim the item, log when done).

Take BACKLOG item HE-ACCESS. The Hotel Effectiveness adapter is already built and tested
with synthetic XML. It is BLOCKED until API access is enabled on the HE service user
"Wright.bi" (type 3rd Party Integration, hotels assigned, no department filters, wage
visibility). Confirm that is done before proceeding; if not, the blocker is HE support
ticket 844973 / he-support@actabl.com.

Once access is live:
1. Log in as Wright.bi, open Reports > Export Data & API > API Viewer. Copy the base URL
   and the six-digit Hotel IDs.
2. Run a test pull in API Viewer and note the repeating XML element name.
3. Set base_url, record_element, and the hotels crosswalk (he_location_id to
   ProfitSword site_tag) in pipeline/config.json.
4. Resolve how the GetRevenue Bearer token is generated and set revenue_bearer_token.
5. Run ingest-he-labor and ingest-he-revenue for one hotel and a date range. Confirm
   fact_labor and fact_revenue populate and join to the right dim_hotel row.

Do not commit config.json. When done, log it.
```

---

## QUERY-LAYER — scorecard SQL view layer (highest-value next step)

```
You are working in the Wright.BI repo. Read AGENTS.md first, then docs/ARCHITECTURE.md
(especially the "Scorecard logic" section) and follow the logging protocol.

Take BACKLOG item QUERY-LAYER. Goal: reproduce the Power BI scorecard math as SQL views
over the SQLite store, so the front end reads finished numbers instead of recomputing.

The measures are exported verbatim in dax_measures.txt at the repo root; that is your
spec. Start with the core set: Total Revenue and GOP (actual, budget, last year), GOP
margin, CPOR and rooms labor CPOR vs budget and vs last year, flow-through / GOP
efficiency, and the 0-11 Overall Score. Leave placeholders for RevPAR index (STR) and
guest scores until those sources land.

Remember the data shape: fact_financial keys off item_tag, scenario is a column
(actual/budget/forecast), and the five tags that matter are RF0001, TOTOPRV, TOTGOP,
TOTRMEX, TOTRMPY. Occupied rooms come from the stat column of RF0001.

Deliver SQL views plus a CLI command to (re)create them, and validate the numbers
against the Power BI output within rounding. You can develop against the sample data;
full validation needs PS-LIVE done. Keep the SQL portable (see the ARCHITECTURE
"Hosting target" section: the store may move to Postgres, so no SQLite-only tricks
without a comment). Update ARCHITECTURE if you change the schema. Log your work
when done.
```
