# Handoff Prompts

Paste one of these to a fresh agent (or hand to a dev) to start a work package. Each
prompt points at the repo docs and enforces the logging protocol, so the worker starts
oriented and records what they do. Work these roughly top to bottom; dependencies are
noted in each and in `BACKLOG.md`.

## Current checkpoint: resume CPOR and dashboard navigation

Use this prompt first in the next session. It reflects the working tree at the end of
July 14, 2026. Older prompts below are historical and their packages may already be
complete.

```
You are resuming work in the Wright.BI repo. Read AGENTS.md first, then read
docs/ARCHITECTURE.md, the newest entry in docs/DEVLOG.md, and CPOR-EXPLORER plus
HOTEL-WORKSPACE in docs/BACKLOG.md. Follow the mandatory logging protocol and claim
CPOR-EXPLORER before editing.

The last session stopped at a stable checkpoint. The CPOR backend is implemented in
pipeline/wrightbi/query.py and pipeline/wrightbi/api.py:
- GET /api/v1/cpor/items returns the searchable amount-bearing item catalog.
- GET /api/v1/cpor accepts year, start_month, end_month, repeated item_tag, and an
  optional hotel_id.
- Multi-month CPOR is weighted correctly as total selected costs divided by total
  occupied rooms, not an average of monthly CPOR values.
- A total item cannot be combined with another item because that can double count.
- Curated common choices include rooms totals, cleaning supplies, guest supplies,
  laundry, linen, and operating supplies.
- Backend and API tests pass. Run `python -m unittest discover -s tests -v` from
  pipeline to verify before continuing.

The interrupted HTML and CSS experiment was removed before handoff, so the existing
dashboard remains stable. Next, build the production CPOR Explorer in dashboard.html,
dashboard.css, and dashboard.js. It needs common-choice buttons, search across the full
catalog, selected-item chips, From and Through month controls, weighted portfolio
summary, and an all-hotel table with current or forecast dollars, budget dollars,
CPOR, variance percentage, prior-year CPOR, and occupied rooms. A hotel row should
open the shared hotel detail.

After CPOR is visually checked, mark CPOR-EXPLORER DONE. Then claim HOTEL-WORKSPACE
and add From and Through month controls to hotel detail. Aggregate revenue, GOP,
margin, rooms, and rooms CPOR across the selected range, while retaining the monthly
table. Finally make Hotel Outlook the default landing page and the first tab. Preserve
bookmarkable view, hotel, and month-range URL state.

Run Flask from the pipeline directory:
  cd C:\Users\edwar\Wright.BI\pipeline
  python -m flask --app wrightbi.api run --port 5087

Do not commit credentials, config.json, the database, or token cache. Finish with the
full test suite, a browser check, a DEVLOG entry, BACKLOG status updates, and any
needed ARCHITECTURE or README changes. Do not use em dashes in repo prose.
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
