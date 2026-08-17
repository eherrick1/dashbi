"""Reusable STR star-report folder ingestion.

The weekly star report lands in a synced Dropbox folder every Wednesday or
Thursday morning. Both the CLI (`ingest-str-dir`, `refresh`) and the dashboard's
"Check for updates" button need the same behaviour: look at the folder, load the
files that are not already audited in raw_pull, and skip anything that fails so
one bad password does not stop the rest.

This module holds that logic as a plain function returning a structured result,
so the CLI can print it and the API can serialize it. The parsing adapter in
sources/str_reports.py stays dependency-free; the storage and config wiring
lives here.
"""
import datetime
import glob
import os

from . import config, storage
from .sources import str_reports


def report_directory(override=None):
    """Resolve the STR drop folder: explicit path, then WRIGHTBI_STR_DIR, then
    config, then the sample folder shipped with the repo.

    The environment variable is read directly rather than through config.load,
    which raises when there is no config.json. An override documented as an
    override should work in a checkout that has no config at all.
    """
    if override:
        return os.path.expanduser(str(override))
    from_env = os.environ.get("WRIGHTBI_STR_DIR")
    if from_env:
        return os.path.expanduser(from_env)
    try:
        configured = (config.load().get("str", {}) or {}).get("report_dir")
    except FileNotFoundError:
        configured = None
    if configured:
        return os.path.expanduser(str(configured))
    return os.path.join(os.path.dirname(config.project_root()), "sample.data", "str")


def _sort_key(filename):
    """Order by the WrightInvestmentsInc_YYYYMMDD.xlsx suffix so the newest
    report is loaded last. Monthly files use day 00, so they sort just before
    the first week of that month. The filename breaks ties, keeping the order
    stable for files that do not carry a date."""
    import re
    match = re.search(r"_(\d{4})(\d{2})(\d{2})\.xlsx$", filename, re.I)
    return ("".join(match.groups()) if match else "", filename)


def scan(directory=None):
    """Return what is in the folder and what has not been loaded yet, without
    writing anything. Used by the dashboard to report staleness."""
    directory = report_directory(directory)
    result = {
        "directory": directory,
        "exists": os.path.isdir(directory),
        "files": [],
        "new_files": [],
        "latest_loaded": None,
        "latest_available": None,
    }
    if not result["exists"]:
        return result
    names = sorted(
        (os.path.basename(path) for path in glob.glob(os.path.join(directory, "*.xlsx"))
         if not os.path.basename(path).startswith("~$")),
        key=_sort_key,
    )
    loaded = storage.logged_pull_endpoints("str")
    result["files"] = names
    result["new_files"] = [name for name in names if "file:" + name not in loaded]
    result["latest_available"] = names[-1] if names else None
    already = [name for name in names if "file:" + name in loaded]
    result["latest_loaded"] = already[-1] if already else None
    return result


def ingest_directory(directory=None, only_new=True):
    """Load every star report in the folder. Returns a structured summary.

    A file that fails to parse or decrypt is recorded in `failed` and the run
    continues, so a single bad workbook never blocks the rest of the drop.
    """
    directory = report_directory(directory)
    if not os.path.isdir(directory):
        raise FileNotFoundError(f"STR report folder not found: {directory}")

    cfg = config.load().get("str", {}) or {}
    crosswalk = {
        str(hotel["str_number"]): hotel.get("site_tag")
        for hotel in cfg.get("hotels", []) if hotel.get("site_tag")
    }
    paths = sorted(
        (path for path in glob.glob(os.path.join(directory, "*.xlsx"))
         if not os.path.basename(path).startswith("~$")),
        key=lambda path: _sort_key(os.path.basename(path)),
    )
    storage.init_db()
    already_loaded = storage.logged_pull_endpoints("str") if only_new else set()

    summary = {
        "directory": directory,
        "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "files_seen": len(paths),
        "loaded": [],
        "already_loaded": [],
        "failed": [],
        "rows": 0,
        "unmapped": {},
        "periods": [],
    }
    periods = set()
    for path in paths:
        name = os.path.basename(path)
        endpoint = "file:" + name
        if endpoint in already_loaded:
            summary["already_loaded"].append(name)
            continue
        try:
            kind = str_reports.detect_kind(path)
            password = cfg.get(f"{kind}_password")
            if not password:
                raise ValueError(f"no {kind} password configured")
            workbook = str_reports.decrypt_workbook(path, password)
            rows = str_reports.parse_workbook(workbook)
            stored, skipped = storage.upsert_market(rows, crosswalk)
            summary["unmapped"].update(skipped)
            storage.log_pull("str", endpoint, {"kind": kind}, len(rows))
            summary["loaded"].append({"file": name, "kind": kind, "rows": stored})
            summary["rows"] += stored
            for row in rows:
                if row.get("grain") and row.get("period_end"):
                    periods.add((row["grain"], row["period_end"]))
        except Exception as error:
            summary["failed"].append({
                "file": name, "error": f"{type(error).__name__}: {error}",
            })
    summary["periods"] = sorted(
        ({"grain": grain, "period_end": period_end} for grain, period_end in periods),
        key=lambda item: (item["period_end"], item["grain"]),
    )
    return summary


def summary_text(summary):
    """One-line human summary for the CLI and the dashboard status strip."""
    if summary["failed"] and not summary["loaded"]:
        return f"{len(summary['failed'])} file(s) failed to load."
    if not summary["loaded"]:
        return "Already current. No new star reports in the folder."
    files = len(summary["loaded"])
    newest = summary["loaded"][-1]
    latest_week = next(
        (period["period_end"] for period in reversed(summary["periods"])
         if period["grain"] == "week"), None)
    parts = [f"Loaded {files} new file{'' if files == 1 else 's'}",
             f"{summary['rows']} market rows"]
    if latest_week:
        parts.append(f"week ending {latest_week}")
    elif newest:
        parts.append(newest["file"])
    if summary["failed"]:
        parts.append(f"{len(summary['failed'])} failed")
    return " - ".join(parts) + "."
