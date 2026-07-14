# Backlog

Discrete work packages. Each one is scoped so a single dev or agent can pick it up,
work it without blocking on the others, and hand it back. Before starting one, read
`AGENTS.md` and `docs/ARCHITECTURE.md`. When done, add a DEVLOG entry and update the
status here.

Status legend: TODO, IN PROGRESS, BLOCKED, DONE.

Dependencies use the item IDs below.

---

## Done

### PS-INGEST — ProfitSword ingest pipeline — DONE
ProfitSword adapter, SQLite store, CLI, verified against sample. See DEVLOG 2026-07-14.

### HE-ADAPTER — Hotel Effectiveness adapter — DONE
HE adapter, tables, CLI, offline test, cross-source join verified. See DEVLOG.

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

### PS-LIVE — First live ProfitSword pull — TODO
- **Goal:** confirm the real ProfitSword endpoints and run the first live ingest.
- **Why:** the endpoint paths, token request body, and token response field in config
  are best-guess defaults.
- **Scope:** from Nathan's Postman collection, copy the token request and the
  monthly-extended request. Update `config.json` (`endpoints`, `token_response_field`,
  and the token body shape in `sources/profitsword.py:token()` if it is not JSON
  `{username,password}`). Run `ingest-profitsword --year 2025` for actual, budget,
  forecast.
- **Files:** `pipeline/config.json`, maybe `pipeline/wrightbi/sources/profitsword.py`.
- **Depends on:** nothing (creds already exist).
- **Done when:** `fact_financial` holds a full year of all three scenarios for the
  portfolio and `status` row counts look right.

### HE-ACCESS — Enable and configure Hotel Effectiveness live pull — BLOCKED
- **Goal:** get HE data flowing.
- **Blocker:** HE support must enable API access on the `Wright.bi` user (type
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

### QUERY-LAYER — Scorecard SQL view layer — TODO (highest value next step)
- **Goal:** reproduce the Power BI scorecard math as SQL views over the store, so the
  front end reads finished numbers instead of recomputing.
- **Scope:** translate `dax_measures.txt` into SQL views. Start with the core set:
  Total Revenue and GOP (actual/budget/LY), GOP margin, CPOR and rooms labor CPOR vs
  budget and vs LY, flow-through / GOP efficiency, and the 0-11 Overall Score. Leave
  slots for RevPAR index (STR) and guest scores until those sources land.
- **Files:** new `pipeline/wrightbi/views.sql` (or a `views/` folder) plus a CLI
  command to (re)create views; update ARCHITECTURE scorecard section.
- **Depends on:** PS-LIVE for real numbers to validate against. Can start on sample.
- **Done when:** a query returns the ScoreCard page's columns per hotel for a chosen
  month, and the numbers reconcile to the Power BI output within rounding.

### STR-ADAPTER — STR RevPAR index source — TODO
- **Goal:** bring in STR RevPAR index and index change per hotel/period.
- **Scope:** new source adapter following the ARCHITECTURE "adding a source" steps.
  Confirm STR delivery format first (API, emailed file, or portal export). Add
  `fact_market` or similar, a `str_id` crosswalk on `dim_hotel`, CLI + offline sample.
- **Depends on:** decision on how STR data actually arrives.
- **Done when:** RevPAR index joins to hotels and can feed the Overall Score.

### GSS-ADAPTER — Brand guest scores source — TODO
- **Goal:** bring in Intent to Recommend and Stay Score plus benchmarks per hotel.
- **Scope:** new adapter. Brand feeds differ (Marriott vs others), so expect one
  sub-adapter per brand behind a common normalizer. Add a guest-scores fact table.
- **Depends on:** identifying each brand's export/API.
- **Done when:** guest scores and benchmarks join to hotels and feed the scorecard.

### API-LAYER — Read API over the store — TODO
- **Goal:** a thin HTTP API the front end calls, so the web app never touches SQLite
  directly and hosting stays swappable.
- **Scope:** FastAPI (or similar) exposing endpoints for the scorecard views by hotel
  and period. Read-only. Config-driven db path.
- **Depends on:** QUERY-LAYER.
- **Done when:** the scorecard data is retrievable over HTTP as JSON.

### FRONTEND — Web scorecard UI — TODO
- **Goal:** rebuild the 4 Power BI pages as a web dashboard, accessible by URL.
- **Scope:** the legacy design is table-driven (matrices + slicers for hotel / month /
  year). Reproduce those, then add the upgrades the web makes easy: month-over-month
  trends (Power BI only showed a single month), an exceptions view driven by the 0-11
  Overall Score, and booking-pace views from the ProfitSword sales-pace tags.
- **Depends on:** API-LAYER.
- **Done when:** a user can open the dashboard and see the scorecard for any hotel and
  period, no Power BI required.

### SCHEDULER — Automated nightly ingest — TODO
- **Goal:** keep the store fresh without manual runs.
- **Scope:** schedule the ingest commands (nightly for financials, respecting HE daily
  API limits). Log to `raw_pull`. Alert on failure.
- **Depends on:** PS-LIVE, HE-ACCESS.

### MCP-LAYER — Expose data via MCP (stage two) — TODO
- **Goal:** let other tools and agents query Wright.BI data through an MCP-style
  protocol.
- **Scope:** an MCP server over the same store / API layer. Design only until the core
  dashboard is live.
- **Depends on:** API-LAYER.

### HOSTING — Move from local to online — TODO
- **Goal:** make the dashboard reachable beyond the owner's machine when ready.
- **Scope:** choose a host, move the store (SQLite to Postgres if needed), deploy the
  API and front end, add auth. The adapter/store/serving split means this is a swap,
  not a rewrite.
- **Depends on:** FRONTEND, API-LAYER.
