# Handoff Prompts

Paste one of these to a fresh agent (or hand to a dev) to start a work package. Each
prompt points at the repo docs and enforces the logging protocol, so the worker starts
oriented and records what they do. Work these roughly top to bottom; dependencies are
noted in each and in `BACKLOG.md`.

## Current checkpoint: STR Data v6 deployed, July 16, 2026

Use this prompt first in the next session. Older prompts below are historical.

```
You are resuming work in the Wright.BI repo (github.com/eherrick1/dashbi, private,
branch master). Read AGENTS.md first, then docs/ARCHITECTURE.md, the newest eight
DEVLOG entries, and docs/BACKLOG.md (POLISH-PACK is first). Follow the logging
protocol.

State: stage one is COMPLETE and DEPLOYED. The dashboard runs at
https://wrightbi-u3zy5zun5a-uc.a.run.app on Cloud Run (project capital-processor,
us-central1) behind a shared dashboard password (owner holds it in
pipeline/data/cloud_admin_token.txt, never committed). A 4:30 AM local scheduled
task refreshes all sources nightly and publishes the SQLite artifact to GCS. The
11-point scorecard is complete with STR market data; a Power Automate flow drops
new STR star files into sample.data/str/. 69 tests: `python -m pytest -q` from
pipeline/.

STR-WEEKLY-TAB, STR-REPORT-POLISH, and STR-CONTROL-POLISH are DONE after five
major owner-reviewed iterations, label polish, and deployment on 2026-07-16
(read the seven newest DEVLOG entries; the original design reference is
sample.data/STAR Dashboard Files.zip). Final shape: Snapshot view (sortable
property table with expandable comp sets, MPI/ARI/RGI parity bar chart, trend
chart) plus a Trends view (hotels x trailing-periods matrix, hotel-relative
fitted-trend cell color, reversible slope order, 3+ streak badges, and
cadence-specific windows) plus a per-hotel drill-down overlay (KPIs vs comp set,
large trend chart, adaptive numeric point labels, period market table, rooms revenue
actual/budget/forecast summed from nightly facts to exact STR windows via
/api/v1/market/hotel). Portfolio roll-up cards render only when a single property
is filtered; the owner considers each hotel
its own thing. A portfolio-wide density redesign also shipped: sticky command
bar, one-screen layouts, sticky table headers, tables scroll internally
(owner direction recorded in docs/DASHBOARD_WORKSHOP.md).

The hotel overlay still defaults to Analysis and now has a STAR report choice.
That view uses the familiar Occupancy, ADR, and RevPAR blocks with real weekly
Total, percent-change, and rank fields plus green and red change cells. The
corporate workbook does not contain hotel-level daily competitive-set data or
Running 28 Days by day of week. Do not synthesize those values; connect the
individual property STAR workbook feed if the owner wants the full screenshot
layout.

Control semantics: Snapshot sorting has Ascending and Descending. Weekly windows
are 8/13/26/52 and Monthly windows are 6/12/24/36, remembered separately in the
portfolio and hotel views. YTD is a selected year, not a trailing window. The
hotel Analysis KPI strip has a Period selector and must always match it; opening
an older portfolio period carries that date into the hotel overlay.

The navigation tab is named STR Data. Movement badges use explicit wording such
as `3-week decline`; they count consecutive period-to-period movements in the
selected metric and do not represent points or rank changes.

LIVE: revision `wrightbi-00005-pz5` serves 100 percent of traffic. Deployment
published artifact generation `1784223847587114`; `/readyz` reported that exact
generation ready. Authenticated live Chrome verified every STR Data v6 path with
zero severe console messages. The published database contained zero
`demo_preview` rows.

Current uncommitted change inventory:
- `pipeline/wrightbi/templates/dashboard.html`: STR Data navigation name,
  Snapshot/Trends and cadence controls, hotel Analysis period selector, and the
  optional weekly STAR report structure.
- `pipeline/wrightbi/static/dashboard.js`: reversible property and slope order,
  hotel-relative fitted-trend colors, cadence-specific windows, year-based YTD,
  explicit movement-streak wording, adaptive point labels, selected-period KPIs,
  and STAR weekly-total rendering.
- `pipeline/wrightbi/static/dashboard.css`: compact matrix and hotel-overlay
  styling, trend residual colors, point labels, and classic STAR change colors.
- `docs/ARCHITECTURE.md`, `docs/DASHBOARD_WORKSHOP.md`, `docs/BACKLOG.md`,
  `docs/DEVLOG.md`, and this file: durable behavior, owner direction, work locks,
  chronology, deployment evidence, and resume instructions.

There are no query-layer, API, database-schema, parser, or test-file changes in
this working-tree change set. Eight tracked files are modified and uncommitted.
Cloud Run was source-deployed from this exact working tree, but the changes have
not been committed or pushed to GitHub. The next person should review, commit,
and push this checkpoint before making unrelated changes. Do not deploy an older
checkout over revision `wrightbi-00005-pz5`.

Validation inventory:
- `python -m pytest -q` from `pipeline`: 69 passed.
- `node --check pipeline/wrightbi/static/dashboard.js`: passed.
- `git diff --check`: passed.
- Production `/readyz`: status ok, artifact ready, generation
  `1784223847587114`.
- Authenticated production API: 75 market periods across month, week, and ytd.
- Authenticated live Chrome: STR Data label, reverse sort, explicit streak badge,
  trend residual colors, both cadence window sets, YTD years, period-aware KPIs,
  point labels, and STAR report sections passed with zero severe console errors.
- Published database audit: zero `demo_preview` rows.
- No local Flask process was left listening on port 5087 at handoff.

Next steps, in order:
1. OWNER: run the daily backfill
   (ingest-profitsword-daily --start 2026-01-01 --end 2026-07-14) and publish
   the artifact. Until it runs, the drill-down rooms revenue table is empty by
   design and its coverage column flags partial weeks. Local dev copies of the
   db may contain source='demo_preview' rows in fact_room_daily (synthetic
   revenue seeded for a design preview); delete them if found, never publish.
2. AGENT: after the backfill publish, verify that drill-down revenue coverage
   populates without redeploying the Cloud Run revision.
3. Owner review may produce STR design tweaks; treat the eight newest 07-16 DEVLOG
   entries as the pattern (he wants scorecard-style density, not mini-charts).
   Known optional follow-up: 4W/12W/T12 rolling grains are NOT in fact_market
   and were deliberately not synthesized; ingest them from star reports if the
   owner asks.

After that, the owner-set
direction in docs/DASHBOARD_WORKSHOP.md governs: cadence-based views (daily
pulse is the approved landing page), the funnel principle, persona heights (a
future CEO exception view), and a CPOR department grouping to be built from the
owner's P&Ls (arriving via Dropbox). Stage-two seams: per-user sign-in (IAP or
similar), CONTEXT-NOTES, MCP-LAYER.

Owner-side open items an agent should ask about, not do: daily backfill (above),
RevSync/Labor Sync question to Actabl (settles HE without
the API fee), P&L copies for the CPOR grouping. The revenue manager's STR tool
has arrived and is no longer open.

Environment gotchas (AGENTS.md and DEVLOG): work on local disk or repoint the
db with WRIGHTBI_DB and md5-verify copies; clear or redirect stale __pycache__;
verify written files landed intact on the synced folder; never commit secrets,
the database, star files, or transcripts.

Run Flask locally from pipeline/:  python -m flask --app wrightbi.api run --port 5087
Deploy:  scripts/deploy_cloud_run.ps1    Nightly refresh: scripts/run_scheduled_refresh.ps1

Do not use em dashes in repo prose. Keep SQL portable.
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
