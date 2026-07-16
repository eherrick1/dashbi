# Handoff Prompts

Paste one of these to a fresh agent (or hand to a dev) to start a work package. Each
prompt points at the repo docs and enforces the logging protocol, so the worker starts
oriented and records what they do. Work these roughly top to bottom; dependencies are
noted in each and in `BACKLOG.md`.

## Current checkpoint: STR tab v3 (matrix + drill-down), July 16, 2026 (end of day)

Use this prompt first in the next session. Older prompts below are historical.

```
You are resuming work in the Wright.BI repo (github.com/eherrick1/dashbi, private,
branch master). Read AGENTS.md first, then docs/ARCHITECTURE.md, the newest three
DEVLOG entries, and docs/BACKLOG.md (POLISH-PACK is first). Follow the logging
protocol.

State: stage one is COMPLETE and DEPLOYED. The dashboard runs at
https://wrightbi-u3zy5zun5a-uc.a.run.app on Cloud Run (project capital-processor,
us-central1) behind a shared dashboard password (owner holds it in
pipeline/data/cloud_admin_token.txt, never committed). A 4:30 AM local scheduled
task refreshes all sources nightly and publishes the SQLite artifact to GCS. The
11-point scorecard is complete with STR market data; a Power Automate flow drops
new STR star files into sample.data/str/. 64 tests: `python -m pytest -q` from
pipeline/.

STR-WEEKLY-TAB is DONE and went through three owner-reviewed iterations on
2026-07-16 (read the three newest DEVLOG entries; the design reference is
sample.data/STAR Dashboard Files.zip). Final shape: Snapshot view (sortable
property table with expandable comp sets, MPI/ARI/RGI parity bar chart, trend
chart) plus a Trends view (hotels x trailing-periods matrix, parity-tinted
cells, worst least-squares slope first, 3+ streak badges, 8/13/26/52 window)
plus a per-hotel drill-down overlay (KPIs vs comp set, large trend chart,
period market table, rooms revenue actual/budget/forecast summed from nightly
facts to exact STR windows via /api/v1/market/hotel). Portfolio roll-up cards
render only when a single property is filtered; the owner considers each hotel
its own thing. A portfolio-wide density redesign also shipped: sticky command
bar, one-screen layouts, sticky table headers, tables scroll internally
(owner direction recorded in docs/DASHBOARD_WORKSHOP.md). 69 tests pass.

NOT LIVE YET. Next steps, in order:
1. OWNER: redeploy (scripts/deploy_cloud_run.ps1) so everything above reaches
   Cloud Run. Nothing built today is visible on the hosted URL until then.
2. OWNER: run the daily backfill
   (ingest-profitsword-daily --start 2026-01-01 --end 2026-07-14) and publish
   the artifact. Until it runs, the drill-down rooms revenue table is empty by
   design and its coverage column flags partial weeks. Local dev copies of the
   db may contain source='demo_preview' rows in fact_room_daily (synthetic
   revenue seeded for a design preview); delete them if found, never publish.
3. AGENT: after redeploy, verify the STR tab live (all three views) and that
   drill-down revenue populates post-backfill.
4. Owner review may produce STR design tweaks; treat the three 07-16 DEVLOG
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

Owner-side open items an agent should ask about, not do: redeploy and daily
backfill (above), RevSync/Labor Sync question to Actabl (settles HE without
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
