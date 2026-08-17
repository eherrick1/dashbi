# AGENTS.md — Operating Guide for Wright.BI

Read this first. It applies to every human dev and every AI agent working in this
repo. It exists so that people working in parallel stay consistent and do not step
on each other.

> **Every agent and dev must log their work.** Claim an item before you start and
> record what you did when you finish. If it is not in `docs/DEVLOG.md` and
> `docs/BACKLOG.md`, it did not happen as far as everyone else is concerned. This is
> how parallel workers stay aware of each other. See "Logging protocol" below. It is
> mandatory, not optional.

## What this project is

Wright.BI replaces a clunky, single-user Power BI "Balanced Scorecard" with an
accessible web dashboard for a hotel portfolio. It is fed by a multi-source data
pipeline. Local-first today, built so it can go online and multi-user later, and
eventually expose data through an MCP-style protocol.

Full design is in `docs/ARCHITECTURE.md`. History and decisions are in
`docs/DEVLOG.md`. Open work is in `docs/BACKLOG.md`.

## Repo map

```
Wright.BI/
  AGENTS.md                     # this file
  docs/
    ARCHITECTURE.md             # durable design reference (read before coding)
    DEVLOG.md                   # dated log of what was done and why
    BACKLOG.md                  # discrete, handoff-ready work packages
  pipeline/                     # the ingest pipeline (source #1 built here)
    README.md                   # how to run the pipeline
    config.example.json         # copy to config.json, fill in creds (gitignored)
    requirements.txt
    wrightbi/                   # Python package
      config.py  storage.py  normalize.py  cli.py
      sources/  base.py  profitsword.py  hotel_effectiveness.py
    data/                       # wrightbi.db + token cache (gitignored)
  sample.data/response.json     # saved ProfitSword sample for offline testing
  dax_measures.txt              # exported Power BI DAX (source of scorecard logic)
  HotelEffectivenessAPI.md      # working notes for the HE API
```

The legacy `Balanced Scorecard Complete V2 .pbix` was removed once Wright.BI
replaced it. `dax_measures.txt` holds the exported measure logic and is what to
read for scorecard provenance. The workbook itself remains in git history if it
is ever needed again.

## Golden rules

1. Before writing code, read `docs/ARCHITECTURE.md`. The normalized database schema
   is the contract between components. Do not change it without updating that doc and
   adding a DEVLOG entry.
2. **Log everything, at both ends.** Before you start, set your BACKLOG item to
   IN PROGRESS with your name so nobody else grabs it. When you finish, add a dated
   DEVLOG entry and set the item to DONE. Same for any change, even a small fix that is
   not a formal item: write a DEVLOG line.
3. Take one BACKLOG item at a time. Each is scoped to be handed off independently. If
   an item is already IN PROGRESS by someone else, pick a different one.
4. Never commit `config.json`, `data/*.db`, or any credentials. They are gitignored.
   Keep it that way.
5. No em dashes in any prose you write (docs, comments, commit messages, emails).

## Logging protocol (mandatory)

This is the mechanism that keeps parallel workers aware of each other. Follow it every
time.

**When you start:** open `docs/BACKLOG.md`, set your item to `IN PROGRESS` and add your
name or agent id in parentheses. If the work is not a listed item, add a short one to
BACKLOG first, then claim it. If your item is already IN PROGRESS by someone else, stop
and pick another. This is the lock that prevents two people building the same thing.

**While you work:** if you discover something others need (a schema change, a new
gotcha, a decision), write a DEVLOG line immediately rather than waiting until the end.

**When you finish:** add a dated entry to the top of `docs/DEVLOG.md` covering what
changed, why, and anything the next person needs. Set your BACKLOG item to `DONE`.
Update `docs/ARCHITECTURE.md` if the design or schema changed.

A DEVLOG entry should answer three things: what did you change, why, and what should the
next person know. Keep it short and factual. Never edit or delete someone else's past
entries; the log is append-only history.

If you use git, the commit message is not a substitute for the DEVLOG. Commits track
code; the DEVLOG tracks intent and status that other workers scan quickly.

## How to run and test the pipeline

```bash
cd pipeline
python -m pip install -r requirements.txt        # just 'requests'
cp config.example.json config.json               # fill in creds + endpoints

python -m wrightbi.cli init-db
# Offline test, no creds needed:
python -m wrightbi.cli ingest-sample ../sample.data/response.json --scenario actual
python -m wrightbi.cli status
```

There is an offline path for every source (`ingest-sample`, `ingest-he-sample`) that
normalizes a saved API response with no credentials. Use it to validate logic before
touching live APIs.

## Known gotchas (learned the hard way, see DEVLOG)

- Run on a normal local disk. SQLite throws "disk I/O error" on some network or
  synced-folder mounts because of temp-file locking. Not a code bug. `WRIGHTBI_DB`
  env var can repoint the database if needed.
- If you edit a module on a synced folder and behavior does not match the source,
  delete `__pycache__`. Stale `.pyc` files can be executed if the mount reports
  unreliable modification times.
- Large file writes on a synced folder can truncate. After writing or editing a file,
  verify it is complete (syntax-check code, check the last line of docs).
- Agent sandboxes can see a stale, truncated view of this folder through their mount
  even when the real files on disk are complete. If a file looks cut off, verify on
  the host side before "fixing" it, and never run git commits from a sandbox mount
  that shows wrong file sizes.
- Git setup is pending. From the repo root on the owner's machine run:
  `git init`, `git add -A`, `git commit -m "Initial commit: pipeline, docs, samples"`.
  The root `.gitignore` already excludes config.json, data/, and caches.

## Conventions

- Python standard library first. The only third-party dependency is `requests`.
- Adding a new data source: implement `sources/base.py:Source` (`pull` + `normalize`),
  add a fact table to `storage.py`, a CLI subcommand to `cli.py`, and a config block.
  See ARCHITECTURE "Adding a new source." Keep sources isolated from each other.
- Loads must be idempotent. Re-running an ingest must not duplicate rows.
- All properties join through `dim_hotel`. New sources add their own ID column and a
  crosswalk to an existing hotel.
