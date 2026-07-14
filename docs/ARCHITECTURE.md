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
  Guest (future)---->  (guest.py)       -/                           v    v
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
| `dim_hotel` | all | one property | `hotel_id`; unique `profitsword_site_tag`; unique-when-present `he_location_id`; carries `str_id` |
| `fact_financial` | ProfitSword | site + item_tag + year + month + scenario | that 5-tuple (upsert) |
| `dim_employee` | HE GetEmployees | location + employee | `he_location_id` + `eeid1` (upsert) |
| `fact_labor` | HE GetLabor | shift/day detail | window-replace by location + date |
| `fact_revenue` | HE GetRevenue | location + date + variable | window-replace |
| `fact_cleans` | HE GetCleans | location + date + employee | window-replace |
| `raw_pull` | all | one API call | audit log of every pull |

Schema lives in `pipeline/wrightbi/storage.py` (`SCHEMA` string). To move to Postgres
later, reimplement `connect()` and the few SQLite-specific clauses; the shape holds.

## Source: ProfitSword (financials)

- Auth: username + password generates a 60-minute Bearer token. The adapter caches it
  on disk and refreshes with a 5-minute safety buffer, so callers never juggle tokens.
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
- External inputs: RevPAR index comes from **STR**, guest scores (Intent to Recommend,
  Stay Score) come from the **brands**. These are separate sources, not ProfitSword,
  and merge on hotel + period.

The query layer's job is to reproduce these in SQL views so the front end reads
finished numbers. See BACKLOG item QUERY-LAYER.

## Hosting target (design constraint, not current work)

The owner already runs three production apps on the same stack: the capital
tool, xpenser (expense approval), and the incident app. All follow one pattern,
and Wright.BI should slot into it when it goes online:

- One GCP project (`capital-processor`), region `us-central1`, one Cloud Run
  service per app, deployed from source (`gcloud run deploy --source .`) with a
  `python:3.12-slim` + gunicorn Dockerfile.
- Dual-mode storage switched by env vars: local runs use SQLite + disk; on
  Cloud Run the same code uses Firestore + GCS. Nothing else changes.
- `--allow-unauthenticated` at the edge, app-level auth via `ADMIN_TOKEN` (plus
  `FLASK_SECRET`, `BASE_URL`). `--max-instances 1` where writes are not
  concurrency-safe.
- Office365 SMTP for mail. Secrets as Cloud Run env vars, never committed.

Wright.BI differs from those apps in one important way: its query layer is SQL
views over fact tables, so Firestore is a poor fit for the store. The likely
online shape is one of:

1. **SQLite artifact on GCS (preferred for stage one).** The nightly ingest
   (local or a Cloud Run Job) builds `wrightbi.db` and uploads it to GCS. The
   dashboard service downloads it at startup or on a schedule and serves it
   read-only. Cheap, simple, no new database service, and a natural fit for a
   read-only dashboard refreshed nightly with `--max-instances 1`.
2. **Cloud SQL Postgres** if multi-writer or realtime needs appear later. The
   `storage.connect()` seam and plain-SQL schema were built for this swap.

Practical consequences for code written now:

- Keep every SQL statement portable (no SQLite-only tricks without a comment).
- Keep all reads going through the query/view layer, never ad hoc from the UI.
- Keep config strictly env-overridable (the `WRIGHTBI_DB` pattern) so the same
  code runs local and on Cloud Run, matching the other apps' dual-mode style.
- The API layer (BACKLOG API-LAYER) should be Flask + gunicorn to match the
  existing Dockerfiles, unless there is a strong reason otherwise.
