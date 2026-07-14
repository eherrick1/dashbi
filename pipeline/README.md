# Wright.BI Ingest Pipeline

Local-first data pipeline that pulls hospitality data from source APIs, normalizes it
into a single SQLite store, and is structured so new sources (Hotel Effectiveness, STR,
guest scores) drop in as additional adapters — and so a web front end or MCP server can
sit on top of the same store later.

```
pipeline/
  wrightbi/
    config.py            # config + paths (WRIGHTBI_DB env overrides the db location)
    storage.py           # SQLite schema + idempotent upserts (source-agnostic)
    normalize.py         # raw payload -> normalized fact rows
    sources/
      base.py            # Source interface every adapter implements
      profitsword.py     # ProfitSword adapter: token cache + monthly extended
    cli.py               # command line entry point
  config.example.json    # copy -> config.json, fill in creds (config.json is gitignored)
  data/                  # wrightbi.db + token cache live here (gitignored)
```

## Setup

```bash
cd pipeline
python -m pip install -r requirements.txt      # just 'requests'
cp config.example.json config.json             # then edit creds + confirm endpoints
```

## Commands

```bash
python -m wrightbi.cli init-db
# Offline: normalize a saved Postman response, no creds needed (great for testing)
python -m wrightbi.cli ingest-sample ../sample.data/response.json --scenario actual
# Live: pull each configured scenario (actual/budget/forecast), tag + upsert
python -m wrightbi.cli ingest-profitsword --year 2025 --begin-month 1 --end-month 12
python -m wrightbi.cli status
```

## How scenarios work (important)

The ProfitSword payload has **no scenario field**. The pipeline stamps each pull with a
scenario based on which `datasetId` was requested:

| scenario | datasetId |
|----------|-----------|
| actual   | -3        |
| budget   | 2         |
| forecast | 1         |

`ingest-profitsword` pulls each one, tags it, and unions them into `fact_financial` —
which is exactly what the Power BI model relied on downstream.

## Scorecard item tags

The entire Balanced Scorecard keys off just five ProfitSword item tags:
`RF0001` (occupied rooms), `TOTOPRV` (total operating revenue), `TOTGOP` (GOP),
`TOTRMEX` (total rooms expense), `TOTRMPY` (rooms labor). RevPAR Index and guest
scores come from STR and the brands, not ProfitSword.

**Recommended:** ask Nathan to build an item-list ID containing these (plus any you
want room to grow into), put it in `config.json` as `scorecard_item_list_id`, and the
per-hotel monthly payload drops from ~320 rows to ~5.

## TODO before first live run

The endpoint paths, token request body, and token response field in `config.json` are
best-guess defaults. Confirm them against Nathan's Postman collection and adjust:

- `endpoints.token` / `endpoints.monthly_extended`
- token request body shape (JSON `{username,password}` assumed)
- `token_response_field` (the JSON key holding the token)

Everything is config-driven, so no code changes needed to match the collection.

## Notes

- Run on local disk. SQLite errors on some network mounts (temp-file locking); not an
  issue on a normal Windows drive.
- Token is cached in `data/.token_cache.json` and auto-refreshed with a 5-min buffer
  before the 60-min expiry — no manual token juggling.
- `WRIGHTBI_DB` env var repoints the database (handy for tests or a shared location).

## Next adapters (same pattern)

Implement `Source.pull()` + `Source.normalize()` in a new file under `sources/`, add a
fact table to `storage.py`, and a CLI subcommand. `dim_hotel` already carries
`he_location_id` and `str_id` columns to cross-walk properties across sources.

## Hotel Effectiveness (source #2)

HE exposes Labor Management data as **XML** over HTTP GET — one hotel per call,
max 31 days / 20,000 records. Auth is HTTP **Basic** for GetLabor/GetEmployees/
GetCleans and a **Bearer token** for GetRevenue. Adapter handles date-window
chunking, XML parsing, and normalization into `fact_labor`, `fact_revenue`,
`fact_cleans`, and `dim_employee`.

```bash
python -m wrightbi.cli ingest-he-labor    --location 104609 --start 2026-06-01 --end 2026-06-30
python -m wrightbi.cli ingest-he-revenue   --location 104609 --start 2026-06-01 --end 2026-06-30
python -m wrightbi.cli ingest-he-employees --location 104609
python -m wrightbi.cli ingest-he-cleans    --location 104609 --start 2026-06-01 --end 2026-06-30
# offline: parse a saved API-Viewer XML file, no creds
python -m wrightbi.cli ingest-he-sample sample_labor.xml --method labor
```
Omit `--location` to loop every hotel in the config crosswalk. Daily-grain loads
use window-replace (delete the date range, re-insert) so re-pulls are idempotent
and pick up corrections.

### Cross-source join
`config.json > hotel_effectiveness.hotels` maps each HE `he_location_id` to its
ProfitSword `site_tag`. That's how one property carries both feeds on a single
`dim_hotel` row (verified: ProfitSword site 079 + HE location 104609 = one hotel).

### Before HE can run live
Per the HE 3rd-Party API Overview, your user needs **Web Services/API access**
enabled (user type `3rd Party Integration` or the permission added to your login),
assigned to the hotels, with **no department filters** and **wage visibility** —
otherwise API Viewer won't appear under Reports > Export Data & API. Copy the
**base URL** and confirm the **XML record element name** from API Viewer into
`config.json` (`base_url`, `record_element`). GetRevenue's bearer-token
generation endpoint is still an open item; paste a token into
`revenue_bearer_token` for now.

> Note: HE also has a native **RevSync / Labor Sync** integration that pushes HE
> labor & revenue *into* ProfitSword. If that's enabled, some of this data may
> already reach you through the ProfitSword feed — worth confirming before
> double-loading.
