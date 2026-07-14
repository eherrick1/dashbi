# Handoff Prompts

Paste one of these to a fresh agent (or hand to a dev) to start a work package. Each
prompt points at the repo docs and enforces the logging protocol, so the worker starts
oriented and records what they do. Work these roughly top to bottom; dependencies are
noted in each and in `BACKLOG.md`.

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
full validation needs PS-LIVE done. Update ARCHITECTURE if you change the schema. Log
your work when done.
```
