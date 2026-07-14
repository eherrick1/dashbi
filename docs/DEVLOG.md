# Dev Log

Newest entries at the top. Append a dated entry when you finish a unit of work. Keep it
factual: what changed, why, and anything the next person needs to know. No em dashes.

---

## 2026-07-14 (later)

### Code review fixes (PIPELINE-HARDENING)
- `storage.replace_labor` now takes `datatypes`; the window-replace delete is
  scoped to the datatype codes the load actually carries. Before this, pulling
  only actuals (datatype 1) silently wiped standards, forecast, and schedule
  rows in the same window. CLI passes the codes through; `ingest-he-sample`
  derives them from the parsed rows. Verified with synthetic XML: re-ingesting
  datatype 1 updated actuals and left datatype 2 untouched.
- HE pulls warn on stderr when a window returns >= 20,000 records (the API cap),
  since HE truncates silently. Fix is to lower `max_days_per_request`.
- ProfitSword `pull` retries once with a forced token refresh on HTTP 401, so a
  revoked or early-expired cached token no longer kills a run.
- `ingest-he-sample` refuses to run a window-replace when the sample has no
  dates and no --start/--end (previously it defaulted to an unbounded window
  that would delete every row for the location). Also removed dead code.
- Added a partial unique index on `dim_hotel.he_location_id` (lookup key for
  `ensure_hotel_he`). Replaced deprecated `datetime.utcnow()`.
- Removed `pipeline/data/wrightbi.db` (0 bytes) and its hot journal, leftovers
  of an interrupted write on the synced mount. Rebuild with `init-db` +
  `ingest-sample`; ProfitSword sample re-verified idempotent at 320 rows.
- Added root `.gitignore`. Git is NOT initialized yet: the sandbox's mount view
  served truncated file contents, so committing from there was unsafe. Owner
  should run `git init` + first commit locally (see AGENTS.md note below).
- New ARCHITECTURE section "Hosting target": Wright.BI will follow the owner's
  existing Cloud Run pattern (project `capital-processor`, us-central1, deploy
  from source, dual-mode local/cloud storage, ADMIN_TOKEN auth) used by the
  capital, xpenser, and incident apps. Store likely ships as a read-only SQLite
  artifact on GCS for stage one; Cloud SQL Postgres if needs grow. Local-only
  remains the mode for now; this is a design constraint, not current work.

---

## 2026-07-14

### Documentation and handoff structure
- Added `AGENTS.md` (repo-root operating guide), `docs/ARCHITECTURE.md`,
  `docs/DEVLOG.md`, and `docs/BACKLOG.md` so work can be handed to other devs and
  agents without losing context. Rationale: owner has limited Claude access and needs
  to spread work across multiple people and agents cleanly.

### Hotel Effectiveness adapter (source #2) built and verified
- Added HE tables to `storage.py`: `dim_employee`, `fact_labor`, `fact_revenue`,
  `fact_cleans`, plus `ensure_hotel_he()` crosswalk and window-replace helpers.
- Added `sources/hotel_effectiveness.py`: Basic auth (labor/employees/cleans) and
  Bearer (revenue), automatic date-window chunking under the 31-day / 20k-record
  limits, a generic XML flattener, and normalizers for all four methods.
- Added HE CLI commands (`ingest-he-labor`, `-revenue`, `-cleans`, `-employees`) and an
  offline `ingest-he-sample`. Added the `hotel_effectiveness` config block with a hotel
  crosswalk.
- Verified with synthetic API-Viewer-style XML: labor and revenue parsed, normalized,
  and stored. Window-replace idempotency confirmed (re-run held row count steady).
- Verified the cross-source join: loaded ProfitSword (creates hotel by `siteTag 079`),
  then HE labor for `locationid 104609` whose crosswalk points at `079`. Result was a
  single `dim_hotel` row carrying both source IDs and both feeds. This is the core
  multi-source design working.
- Read the HE 3rd Party API Overview. Confirmed the access model: API users must be type
  `3rd Party Integration`, assigned hotels, no department filters, wage visibility.
  Owner created a dedicated HE service user `Wright.bi`. Open blocker: HE support must
  confirm API access on it before base URL and Hotel IDs are available (ticket 844973,
  he-support@actabl.com). Also open: how the GetRevenue Bearer token is generated.
- Note for later: HE has a native RevSync / Labor Sync integration that pushes HE data
  into ProfitSword. If enabled, some labor/revenue may already arrive via ProfitSword.
  Confirm before double-loading.

### ProfitSword ingest (source #1) built and verified
- Stood up the pipeline package under `pipeline/`: `config.py`, `storage.py` (SQLite),
  `normalize.py`, `cli.py`, `sources/base.py`, `sources/profitsword.py`.
- ProfitSword adapter: on-disk token cache with 5-minute refresh buffer against the
  60-minute expiry, monthly-extended pulls, item-list and site-group support.
- Storage: `dim_hotel`, `fact_financial` (upsert on site + item_tag + year + month +
  scenario), `raw_pull` audit log.
- Verified against the saved sample (`sample.data/response.json`, one hotel, one month,
  320 rows). All 5 scorecard tags resolved; re-run stayed at 320 rows (idempotent).

### Analysis of the legacy Power BI file
- Cracked `Balanced Scorecard Complete V2 .pbix` (a zip). Report layout is 4 pages
  (CPOR, Data, ScoreCard, Rooms Labor), each essentially one matrix table plus slicers.
  Table-driven, which maps cleanly to a web rebuild.
- Exported all DAX to `dax_measures.txt`. Found the whole scorecard keys off only 5
  ProfitSword item tags (RF0001, TOTOPRV, TOTGOP, TOTRMEX, TOTRMPY); RevPAR index and
  guest scores come from STR and the brands, merged separately.
- Found the ProfitSword payload has no scenario field; the Power BI model derived
  scenario from which dataset was pulled. The pipeline replicates this by stamping
  scenario from the datasetId.

### Gotchas discovered (so nobody re-debugs them)
- SQLite "disk I/O error" happens on the network/synced mount used during development,
  not on local disk. Cause is temp-file locking on the mount. Fix: run on local disk;
  `WRIGHTBI_DB` env var can repoint the db.
- Stale `.pyc` execution: on the mount, Python sometimes ran an old cached bytecode
  while the source file showed new code (unreliable mtimes). Symptom was a function
  returning old behavior. Fix: delete `__pycache__`.
- One source file (`config.py`) got truncated mid-write on the mount once. If a file
  looks cut off, rewrite it and re-verify with a syntax check. All files were
  syntax-checked intact after the HE work.
