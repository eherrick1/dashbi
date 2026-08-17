"""Wright.BI ingest CLI.

ProfitSword:
  python -m wrightbi.cli init-db
  python -m wrightbi.cli ingest-sample ../sample.data/response.json --scenario actual
  python -m wrightbi.cli ingest-profitsword --year 2025 --begin-month 1 --end-month 12
  python -m wrightbi.cli ingest-profitsword-gss --year 2025
  python -m wrightbi.cli ingest-profitsword-daily --start 2026-07-14 --end 2026-07-14
  python -m wrightbi.cli refresh
  python -m wrightbi.cli refresh-status

Hotel Effectiveness (live requires API access + base URL from API Viewer):
  python -m wrightbi.cli ingest-he-labor    --location 104609 --start 2026-06-01 --end 2026-06-30
  python -m wrightbi.cli ingest-he-revenue   --location 104609 --start 2026-06-01 --end 2026-06-30
  python -m wrightbi.cli ingest-he-employees --location 104609
  python -m wrightbi.cli ingest-he-cleans    --location 104609 --start 2026-06-01 --end 2026-06-30
  python -m wrightbi.cli ingest-he-sample --method labor --location 104609 sample_labor.xml

  python -m wrightbi.cli create-views
  python -m wrightbi.cli scorecard --year 2025 --month 6
  python -m wrightbi.cli certify-through --year 2025 --month 12
  python -m wrightbi.cli set-period-status --year 2026 --month 6 --status open
  python -m wrightbi.cli status
"""
import argparse, datetime, json
from pathlib import Path
from . import storage, config


# ---------- ProfitSword ----------
def cmd_init_db(a):
    from . import query
    storage.init_db(); query.create_views()
    print(f"DB and scorecard views ready at {config.db_path()}")

def cmd_ingest_sample(a):
    from .normalize import financial_rows
    records = json.load(open(a.path))
    storage.init_db()
    n = storage.upsert_financial(financial_rows(records, a.scenario))
    storage.log_pull("profitsword", "sample:" + a.path, {"scenario": a.scenario}, len(records))
    print(f"Ingested {n} rows from {a.path} as scenario='{a.scenario}'.")
    print("Counts:", storage.counts())

def cmd_ingest_profitsword(a):
    from .sources.profitsword import ProfitSword
    ps = ProfitSword(); storage.init_db()
    scen = ps.scenarios()
    if a.scenarios:
        wanted = {s.strip() for s in a.scenarios.split(",")}
        scen = [(n, d) for (n, d) in scen if n in wanted]
    il = ps.cfg.get("scorecard_item_list_id"); total = 0
    for name, dsid in scen:
        recs = ps.pull(year=a.year, begin_month=a.begin_month, end_month=a.end_month,
                       dataset_id=dsid, item_list_id=il)
        n = storage.upsert_financial(ps.normalize(recs, scenario=name))
        storage.log_pull("profitsword", "monthly_extended", {"year": a.year, "dataset_id": dsid, "scenario": name}, len(recs))
        print(f"  {name:9} dataset={dsid:>3}  ->  {n} rows"); total += n
    print(f"Done. {total} rows across {len(scen)} scenario(s)."); print("Counts:", storage.counts())
    return total


def cmd_ingest_profitsword_gss(a):
    from .sources.profitsword import ProfitSword
    ps = ProfitSword(); storage.init_db()
    records = ps.pull_guest_scores(a.year)
    rows = ps.normalize_guest_scores(records)
    n = storage.upsert_guest_scores(rows)
    storage.log_pull("profitsword_gss", "GSS", {"year": a.year}, len(records))
    print(f"Ingested {n} guest-score rows for {a.year}.")
    print("Counts:", storage.counts())
    return n


def cmd_ingest_gss_sample(a):
    from .normalize import guest_score_rows
    with open(a.path, encoding="utf-8") as f:
        records = json.load(f)
    storage.init_db()
    n = storage.upsert_guest_scores(guest_score_rows(records))
    storage.log_pull("profitsword_gss", "sample:GSS", {"file": a.path}, len(records))
    print(f"Ingested {n} guest-score rows from {a.path}.")
    print("Counts:", storage.counts())


def _iso_date(value):
    try:
        return datetime.date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise SystemExit(f"Invalid ISO date: {value}") from exc


def cmd_ingest_profitsword_pace(a):
    from .sources.profitsword import ProfitSword
    start, end, as_of = map(_iso_date, (a.start, a.end, a.as_of))
    if start > end:
        raise SystemExit("--start must not be after --end")
    ps = ProfitSword(); storage.init_db()
    sites = (
        [(a.site_tag, "")] if a.site_tag
        else storage.profitsword_sites(active_only=True)
    )
    if not sites:
        raise SystemExit("No ProfitSword sites are loaded. Ingest financials first.")
    total_raw = total_rows = 0
    for site_tag, _ in sites:
        records = ps.pull_sales_pace_rooms(start, end, as_of, site_tag)
        rows = ps.normalize_sales_pace(records)
        n = storage.replace_sales_pace(site_tag, as_of, start, end, rows)
        storage.log_pull("profitsword_sales_pace", "SalesPaceRooms", {
            "site_tag": site_tag, "start": start, "end": end, "as_of": as_of,
        }, len(records))
        print(f"  {site_tag}  raw={len(records)} aggregate={n}")
        total_raw += len(records); total_rows += n
    print(f"Done. {total_raw} booking-detail rows became {total_rows} private aggregates.")
    print("Counts:", storage.counts())
    return total_rows


def cmd_ingest_pace_sample(a):
    from .normalize import sales_pace_rows
    start, end, as_of = map(_iso_date, (a.start, a.end, a.as_of))
    if start > end:
        raise SystemExit("--start must not be after --end")
    with open(a.path, encoding="utf-8") as file:
        records = json.load(file)
    rows = sales_pace_rows(records)
    sites = sorted({row["site_tag"] for row in rows})
    storage.init_db(); total = 0
    for site_tag in sites:
        site_rows = [row for row in rows if row["site_tag"] == site_tag]
        total += storage.replace_sales_pace(
            site_tag, as_of, start, end, site_rows
        )
    storage.log_pull("profitsword_sales_pace", "sample:SalesPaceRooms", {
        "file": a.path, "start": start, "end": end, "as_of": as_of,
    }, len(records))
    print(f"Ingested {total} private pace aggregates from {a.path}.")
    print("Counts:", storage.counts())


def _pull_daily_retry(ps, *args, attempts=3, **kwargs):
    """Retry transient DailyExtended failures with backoff.

    Backfills make hundreds of sequential calls; occasional timeouts and 5xx
    responses are normal and must not kill the whole run.
    """
    import time
    last_error = None
    for attempt in range(attempts):
        try:
            return ps.pull_daily(*args, **kwargs)
        except Exception as error:  # RuntimeError from HTTP status, or requests timeout
            last_error = error
            if attempt < attempts - 1:
                delay = 3 * (attempt + 1) ** 2
                print(f"    retryable failure ({error}); retrying in {delay}s")
                time.sleep(delay)
    raise last_error


def _split_windows(start_date, end_date, length=31):
    """Slice a date range into ProfitSword-sized pull windows (31 day cap)."""
    windows = []
    cursor = start_date
    span = datetime.timedelta(days=length)
    while cursor <= end_date:
        window_end = min(cursor + span - datetime.timedelta(days=1), end_date)
        windows.append((cursor, window_end))
        cursor = window_end + datetime.timedelta(days=1)
    return windows


def _end_of_month(year, month):
    return datetime.date(year + (month == 12), month % 12 + 1, 1) - \
        datetime.timedelta(days=1)


def _forecast_forward_end(a, today=None):
    """Last stay date to pull live forecast for, or None when disabled.

    Default is the end of next month: the daily drill-down opens on the current
    month and pages one month forward, so that covers the calendar without
    pulling a horizon nobody looks at.
    """
    if getattr(a, "no_forecast_forward", False):
        return None
    today = today or datetime.date.today()
    explicit = getattr(a, "forecast_forward_end", None)
    if explicit:
        return datetime.date.fromisoformat(_iso_date(explicit))
    months = getattr(a, "forecast_forward_months", None)
    months = 1 if months is None else int(months)
    if months < 0:
        return None
    target = datetime.date(today.year, today.month, 1)
    for _ in range(months):
        target = _end_of_month(target.year, target.month) + datetime.timedelta(days=1)
    return _end_of_month(target.year, target.month)


def cmd_ingest_profitsword_daily(a):
    from .sources.profitsword import ProfitSword
    start, end = map(_iso_date, (a.start, a.end))
    if start > end:
        raise SystemExit("--start must not be after --end")
    ps = ProfitSword(); storage.init_db()
    scenarios = ps.scenarios()
    if a.scenarios:
        wanted = {name.strip() for name in a.scenarios.split(",") if name.strip()}
        scenarios = [(name, dataset_id) for name, dataset_id in scenarios
                     if name in wanted]
    if not scenarios:
        raise SystemExit("No matching ProfitSword scenarios were selected.")
    sites = ([(a.site_tag, "")] if a.site_tag
             else storage.profitsword_sites(active_only=True))
    if not sites:
        raise SystemExit("No active ProfitSword sites are loaded.")
    start_date = datetime.date.fromisoformat(start)
    end_date = datetime.date.fromisoformat(end)

    # ProfitSword caps a DailyExtended pull at 31 days. Split any longer range
    # into 31-day windows so a single command can backfill history. Each window
    # is window-replaced independently, so re-running a range stays idempotent.
    windows = _split_windows(start_date, end_date)

    total_raw = total_rows = 0
    failures = []
    for window_start, window_end in windows:
        w_start = window_start.isoformat()
        w_end = window_end.isoformat()
        if len(windows) > 1:
            print(f"[window {w_start} .. {w_end}]")
        stay_dates = [
            window_start + datetime.timedelta(days=offset)
            for offset in range((window_end - window_start).days + 1)
        ]
        for site_tag, _ in sites:
            for scenario, dataset_id in scenarios:
                records = []
                # A failed pull skips this site+scenario window instead of
                # aborting the run. The window-replace below is skipped too, so
                # rows already in the store for this window are kept, and the
                # failure list at the end says exactly what to re-run.
                try:
                    if scenario == "forecast":
                        # Prior-day forecast snapshots only matter near the stay
                        # date: once a night actualizes the forecast is
                        # superseded, and forecasts are never "locked" anyway.
                        # Skipping old dates also avoids the one-call-per-night
                        # storm that made long backfills fragile.
                        forecast_days = getattr(a, "forecast_days", None) or 7
                        cutoff = datetime.date.today() - datetime.timedelta(
                            days=forecast_days
                        )
                        # Tonight and beyond have no prior-day snapshot yet, so
                        # they are left to the forward pass below, which pulls
                        # the live forecast for the whole future window at once.
                        eligible = [d for d in stay_dates
                                    if cutoff <= d < datetime.date.today()]
                        skipped = len(stay_dates) - len(eligible)
                        if skipped:
                            print(
                                f"  {site_tag} forecast : skipping {skipped} stay "
                                f"dates older than {forecast_days} days"
                            )
                        if not eligible:
                            continue
                        forecast_replace_start = max(window_start, cutoff)
                        for stay_date in eligible:
                            stay = stay_date.isoformat()
                            as_of = (stay_date - datetime.timedelta(days=1)).isoformat()
                            batch = _pull_daily_retry(
                                ps, stay, stay, dataset_id, site_tag, as_of_date=as_of
                            )
                            records.extend(batch)
                            storage.log_pull("profitsword_daily", "DailyExtended", {
                                "site_tag": site_tag, "start": stay, "end": stay,
                                "dataset_id": dataset_id, "scenario": scenario,
                                "as_of_date": as_of,
                            }, len(batch))
                    else:
                        records = _pull_daily_retry(
                            ps, w_start, w_end, dataset_id, site_tag
                        )
                        storage.log_pull("profitsword_daily", "DailyExtended", {
                            "site_tag": site_tag, "start": w_start, "end": w_end,
                            "dataset_id": dataset_id, "scenario": scenario,
                        }, len(records))
                except Exception as error:
                    failures.append((site_tag, scenario, w_start, w_end, str(error)))
                    print(
                        f"  {site_tag} {scenario:9} FAILED after retries; "
                        "window skipped, existing rows kept"
                    )
                    continue
                rows = ps.normalize_daily(records, scenario)
                # Forecast replaces only the range actually pulled, so older
                # snapshot rows already in the store are left untouched, and the
                # forward window written by the pass below is not clobbered.
                if scenario == "forecast":
                    replace_start = forecast_replace_start.isoformat()
                    replace_end = min(
                        window_end,
                        datetime.date.today() - datetime.timedelta(days=1),
                    ).isoformat()
                else:
                    replace_start, replace_end = w_start, w_end
                count = storage.replace_room_daily(
                    site_tag, replace_start, replace_end, scenario, rows
                )
                print(
                    f"  {site_tag} {scenario:9} raw={len(records)} daily={count}"
                )
                total_raw += len(records); total_rows += count

    # ---- forward forecast ----
    # Tonight onward has no prior-day snapshot to take, so the live forecast is
    # pulled as one window per site. This is what fills the grey "forecast to be
    # sold" tiles on the daily drill-down calendar. Forecasts are never locked,
    # so re-pulling simply replaces the window with the current view.
    forward_end = _forecast_forward_end(a)
    forecast_dataset = next(
        (dataset_id for name, dataset_id in scenarios if name == "forecast"), None
    )
    if forward_end and forecast_dataset is not None:
        today = datetime.date.today()
        print(f"[forward forecast {today.isoformat()} .. {forward_end.isoformat()}]")
        for site_tag, _ in sites:
            for f_start, f_end in _split_windows(today, forward_end):
                try:
                    records = _pull_daily_retry(
                        ps, f_start.isoformat(), f_end.isoformat(),
                        forecast_dataset, site_tag
                    )
                    storage.log_pull("profitsword_daily", "DailyExtended", {
                        "site_tag": site_tag, "start": f_start.isoformat(),
                        "end": f_end.isoformat(), "dataset_id": forecast_dataset,
                        "scenario": "forecast", "horizon": "forward",
                    }, len(records))
                except Exception as error:
                    failures.append((site_tag, "forecast", f_start.isoformat(),
                                     f_end.isoformat(), str(error)))
                    print(
                        f"  {site_tag} forecast+ FAILED after retries; "
                        "forward window skipped, existing rows kept"
                    )
                    continue
                rows = ps.normalize_daily(records, "forecast")
                count = storage.replace_room_daily(
                    site_tag, f_start.isoformat(), f_end.isoformat(),
                    "forecast", rows
                )
                print(
                    f"  {site_tag} forecast+ raw={len(records)} daily={count}"
                )
                total_raw += len(records); total_rows += count

    print(
        f"Done. {total_raw} item-tag rows became {total_rows} hotel-day scenarios."
    )
    if failures:
        print(f"\n{len(failures)} pull(s) failed after retries. Re-run these:")
        for site_tag, scenario, w_start, w_end, error in failures:
            print(
                f"  python -m wrightbi.cli ingest-profitsword-daily "
                f"--start {w_start} --end {w_end} --site-tag {site_tag} "
                f"--scenarios {scenario}   # {error}"
            )
    print("Counts:", storage.counts())
    return total_rows


def cmd_ingest_daily_sample(a):
    from .normalize import daily_room_rows
    with open(a.path, encoding="utf-8") as file:
        records = json.load(file)
    rows = daily_room_rows(records, a.scenario)
    if not rows:
        raise SystemExit("Daily sample contains no room-stat item tags.")
    storage.init_db(); total = 0
    start = min(row["date"] for row in rows)
    end = max(row["date"] for row in rows)
    for site_tag in sorted({row["site_tag"] for row in rows}):
        site_rows = [row for row in rows if row["site_tag"] == site_tag]
        total += storage.replace_room_daily(
            site_tag, start, end, a.scenario, site_rows
        )
    storage.log_pull("profitsword_daily", "sample:DailyExtended", {
        "file": a.path, "start": start, "end": end, "scenario": a.scenario,
    }, len(records))
    print(f"Ingested {total} hotel-day scenario rows from {a.path}.")
    print("Counts:", storage.counts())


# ---------- Hotel Effectiveness ----------
def _he():
    from .sources.hotel_effectiveness import HotelEffectiveness
    return HotelEffectiveness()

def _he_locations(a, he):
    if a.location: return [a.location]
    return [h["he_location_id"] for h in he.cfg.get("hotels", [])]

def cmd_he_labor(a):
    he = _he(); storage.init_db(); total = 0
    for loc in _he_locations(a, he):
        recs = he.pull_labor(loc, a.start, a.end, datatype=a.datatype)
        rows = he.normalize(recs, "labor")
        n = storage.replace_labor(loc, a.start, a.end, rows, site_tag=he.site_tag_for(loc),
                                  datatypes=a.datatype.split(","))
        storage.log_pull("hotel_effectiveness", "GetLabor", {"loc": loc, "start": a.start, "end": a.end}, len(recs))
        print(f"  {loc}  labor {a.start}..{a.end}  ->  {n} rows"); total += n
    print(f"Done. {total} labor rows."); print("Counts:", storage.counts())

def cmd_he_revenue(a):
    he = _he(); storage.init_db(); total = 0
    for loc in _he_locations(a, he):
        recs = he.pull_revenue(loc, a.start, a.end, data_type=a.data_type)
        rows = he.normalize(recs, "revenue")
        n = storage.replace_revenue(loc, a.start, a.end, rows, site_tag=he.site_tag_for(loc))
        storage.log_pull("hotel_effectiveness", "GetRevenue", {"loc": loc, "start": a.start, "end": a.end}, len(recs))
        print(f"  {loc}  revenue {a.start}..{a.end}  ->  {n} rows"); total += n
    print(f"Done. {total} revenue rows."); print("Counts:", storage.counts())

def cmd_he_cleans(a):
    he = _he(); storage.init_db(); total = 0
    for loc in _he_locations(a, he):
        recs = he.pull_cleans(loc, a.start, a.end)
        rows = he.normalize(recs, "cleans")
        n = storage.replace_cleans(loc, a.start, a.end, rows, site_tag=he.site_tag_for(loc))
        storage.log_pull("hotel_effectiveness", "GetCleans", {"loc": loc, "start": a.start, "end": a.end}, len(recs))
        print(f"  {loc}  cleans {a.start}..{a.end}  ->  {n} rows"); total += n
    print(f"Done. {total} cleans rows."); print("Counts:", storage.counts())

def cmd_he_employees(a):
    he = _he(); storage.init_db(); total = 0
    for loc in _he_locations(a, he):
        recs = he.pull_employees(loc)
        rows = he.normalize(recs, "employees")
        n = storage.upsert_employees(rows, site_tag=he.site_tag_for(loc))
        storage.log_pull("hotel_effectiveness", "GetEmployees", {"loc": loc}, len(recs))
        print(f"  {loc}  employees  ->  {n} rows"); total += n
    print(f"Done. {total} employee rows."); print("Counts:", storage.counts())

def cmd_he_sample(a):
    """Offline: parse a saved API-Viewer XML file, normalize, store. No creds."""
    from .sources.hotel_effectiveness import parse_xml
    from . import normalize
    cfg = config.load()["hotel_effectiveness"]
    records = parse_xml(open(a.path, "rb").read(), cfg.get("record_element"))
    normalizers = {"labor": normalize.he_labor_rows, "revenue": normalize.he_revenue_rows,
                   "cleans": normalize.he_cleans_rows, "employees": normalize.he_employee_rows}
    rows = normalizers[a.method](records)
    storage.init_db()
    loc = a.location or (rows[0]["he_location_id"] if rows else "")
    st = None
    for h in cfg.get("hotels", []):
        if str(h.get("he_location_id")) == str(loc): st = h.get("site_tag")
    if a.method == "employees":
        n = storage.upsert_employees(rows, st)
    else:
        dates = [r["date"] for r in rows if r.get("date")]
        start = a.start or (min(dates) if dates else None)
        end = a.end or (max(dates) if dates else None)
        if not start or not end:
            raise SystemExit("No dates in the sample and no --start/--end given. "
                             "Refusing an unbounded window-replace that would wipe "
                             "every row for the location.")
        if a.method == "labor":
            dts = sorted({r["datatype_code"] for r in rows if r.get("datatype_code")})
            n = storage.replace_labor(loc, start, end, rows, st, datatypes=dts or None)
        elif a.method == "revenue":
            n = storage.replace_revenue(loc, start, end, rows, st)
        else:
            n = storage.replace_cleans(loc, start, end, rows, st)
    storage.log_pull("hotel_effectiveness", "sample:" + a.method, {"file": a.path, "loc": loc}, len(records))
    print(f"Ingested {n} {a.method} rows from {a.path} (location {loc}).")
    print("Counts:", storage.counts())


# ---------- STR star reports ----------
def cmd_ingest_str_file(a):
    """Load one emailed STR star report (weekly or monthly Excel file)."""
    import os
    from .sources import str_reports
    cfg = config.load().get("str", {})
    kind = a.kind or str_reports.detect_kind(a.path)
    password = a.password or cfg.get(f"{kind}_password")
    if not password:
        raise SystemExit(
            f"No {kind} STR password. Set WRIGHTBI_STR_{kind.upper()}_PASSWORD "
            "in pipeline/.env or pass --password."
        )
    workbook = str_reports.decrypt_workbook(a.path, password)
    rows = str_reports.parse_workbook(workbook)
    crosswalk = {
        str(h["str_number"]): h.get("site_tag")
        for h in cfg.get("hotels", []) if h.get("site_tag")
    }
    storage.init_db()
    n, skipped = storage.upsert_market(rows, crosswalk)
    storage.log_pull("str", "file:" + os.path.basename(a.path),
                     {"kind": kind}, len(rows))
    grains = sorted({r["grain"] for r in rows})
    print(f"Ingested {n} market rows ({', '.join(grains)}) from {a.path}.")
    for str_number, name in sorted(skipped.items()):
        print(f"  skipped unmapped STR# {str_number} ({name}); "
              "add it to the str.hotels crosswalk in config.json to include it")
    print("Counts:", storage.counts())
    return n


def cmd_ingest_str_dir(a):
    """Bulk-load every STR star report in a folder. Skips files that fail so one
    bad password or stray xlsx does not stop a historical backload. The same
    routine backs the dashboard's Check for updates button."""
    from . import str_ingest
    directory = str_ingest.report_directory(getattr(a, "path", None))
    summary = str_ingest.ingest_directory(
        directory, only_new=getattr(a, "only_new", False)
    )
    if not summary["files_seen"]:
        raise SystemExit(f"No .xlsx files found in {directory}")
    for name in summary["already_loaded"]:
        print(f"  SKIP {name}  already audited")
    for entry in summary["loaded"]:
        print(f"  OK   {entry['file']}  {entry['kind']}  {entry['rows']} rows")
    for entry in summary["failed"]:
        print(f"  FAIL {entry['file']}  {entry['error']}")
    for str_number, hotel_name in sorted(summary["unmapped"].items()):
        print(f"  note: skipped unmapped STR# {str_number} ({hotel_name})")
    print(
        f"Done. {len(summary['loaded'])} file(s) loaded, "
        f"{len(summary['already_loaded'])} already audited, "
        f"{len(summary['failed'])} failed."
    )
    print("Counts:", storage.counts())
    if summary["failed"] and getattr(a, "fail_on_error", False):
        raise RuntimeError(f"{len(summary['failed'])} STR file(s) failed to ingest")
    return summary["rows"]


# ---------- unattended refresh ----------
REFRESH_STEPS = ("financials", "gss", "daily", "pace", "str", "publish")


def _scheduled_refresh_steps(a):
    as_of = datetime.date.fromisoformat(_iso_date(a.as_of))
    if a.pace_days < 1:
        raise SystemExit("--pace-days must be at least 1")
    if a.financial_begin_month > a.financial_end_month:
        raise SystemExit("--financial-begin-month must not exceed --financial-end-month")
    prior_night = as_of - datetime.timedelta(days=1)
    pace_end = as_of + datetime.timedelta(days=a.pace_days)
    financial_year = a.financial_year or as_of.year
    planned = [
        ("financials", cmd_ingest_profitsword, argparse.Namespace(
            year=financial_year,
            begin_month=a.financial_begin_month,
            end_month=a.financial_end_month,
            scenarios=None,
        )),
        ("gss", cmd_ingest_profitsword_gss, argparse.Namespace(
            year=financial_year,
        )),
        ("daily", cmd_ingest_profitsword_daily, argparse.Namespace(
            # Trailing window, not just last night: hotels post to ProfitSword
            # late sometimes, so re-pulling recent nights heals gaps
            # automatically once the source catches up (window-replace is
            # idempotent).
            start=(as_of - datetime.timedelta(days=a.daily_days)).isoformat(),
            end=prior_night.isoformat(),
            site_tag=None, scenarios=None, forecast_days=a.daily_days,
            # Forward forecast for the drill-down calendar's grey tiles.
            forecast_forward_months=a.forecast_forward_months,
            forecast_forward_end=None, no_forecast_forward=False,
        )),
        ("pace", cmd_ingest_profitsword_pace, argparse.Namespace(
            start=as_of.isoformat(), end=pace_end.isoformat(),
            as_of=as_of.isoformat(), site_tag=None,
        )),
        ("str", cmd_ingest_str_dir, argparse.Namespace(
            path=a.str_dir, only_new=True, fail_on_error=True,
        )),
    ]
    hosting_cfg = config.load().get("hosting", {})
    bucket_name = hosting_cfg.get("gcs_bucket")
    if bucket_name:
        planned.append(("publish", cmd_publish_database, argparse.Namespace(
            bucket=bucket_name,
            object=hosting_cfg.get("gcs_object") or "artifacts/wrightbi.db",
        )))
    selected = set(a.steps)
    return as_of.isoformat(), [step for step in planned if step[0] in selected]


def _failure_text(error):
    if isinstance(error, SystemExit):
        return str(error) if str(error) else f"process exit {error.code}"
    return f"{type(error).__name__}: {error}"


def _send_refresh_failure_alert(run_id, as_of, failures):
    try:
        scheduler_cfg = config.load().get("scheduler", {})
        webhook = scheduler_cfg.get("alert_webhook")
    except Exception:
        webhook = None
    if not webhook:
        return False
    import urllib.request
    detail = "; ".join(f"{name}: {message}" for name, message in failures)
    payload = json.dumps({
        "text": f"Wright.BI refresh {run_id} failed for {as_of}. {detail}",
    }).encode("utf-8")
    request = urllib.request.Request(
        webhook, data=payload, headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        response.read()
    return True


def cmd_refresh(a):
    as_of, steps = _scheduled_refresh_steps(a)
    if a.dry_run:
        print(json.dumps({
            "as_of": as_of,
            "steps": [
                {"name": name, "arguments": vars(arguments)}
                for name, _, arguments in steps
            ],
        }, indent=2))
        return 0
    storage.init_db()
    run_id = storage.start_refresh_run(as_of, [name for name, _, _ in steps])
    failures = []
    print(f"Refresh run {run_id} for {as_of}: {len(steps)} step(s).")
    for name, function, arguments in steps:
        print(f"\n[{name}] starting")
        storage.start_refresh_step(run_id, name)
        try:
            result_count = function(arguments)
        except (Exception, SystemExit) as error:
            message = _failure_text(error)[:2000]
            failures.append((name, message))
            storage.finish_refresh_step(
                run_id, name, "failed", error_message=message
            )
            storage.log_pull("scheduler", name, {
                "run_id": run_id, "as_of": as_of,
                "status": "failed", "error": message,
            }, 0)
            print(f"[{name}] FAILED: {message}")
        else:
            result_count = int(result_count or 0)
            storage.finish_refresh_step(
                run_id, name, "succeeded", result_count=result_count
            )
            storage.log_pull("scheduler", name, {
                "run_id": run_id, "as_of": as_of, "status": "succeeded",
            }, result_count)
            print(f"[{name}] succeeded with result count {result_count}.")
    if failures:
        summary = "; ".join(f"{name}: {message}" for name, message in failures)
        storage.finish_refresh_run(run_id, "failed", summary[:4000])
        try:
            alerted = _send_refresh_failure_alert(run_id, as_of, failures)
            print("Failure webhook sent." if alerted else "No failure webhook configured.")
        except Exception as error:
            print(f"Failure webhook could not be sent: {_failure_text(error)}")
        raise SystemExit(1)
    storage.finish_refresh_run(run_id, "succeeded")
    print(f"Refresh run {run_id} succeeded.")
    return run_id


def cmd_refresh_status(a):
    print(json.dumps(storage.refresh_runs(a.limit), indent=2))


def cmd_publish_database(a):
    from .hosting import publish_database
    hosting_cfg = config.load().get("hosting", {})
    bucket_name = a.bucket or hosting_cfg.get("gcs_bucket")
    if not bucket_name:
        raise SystemExit(
            "No GCS bucket configured. Set WRIGHTBI_GCS_BUCKET or pass --bucket."
        )
    object_name = (
        a.object or hosting_cfg.get("gcs_object") or "artifacts/wrightbi.db"
    )
    result = publish_database(bucket_name, object_name)
    storage.log_pull("hosting", f"gs://{bucket_name}/{object_name}", {
        "generation": result["generation"], "status": "published",
    }, result["size"])
    print(json.dumps(result, indent=2))
    return result["size"]


def cmd_hydrate_database(a):
    from .hosting import hydrate_database
    hosting_cfg = config.load().get("hosting", {})
    bucket_name = a.bucket or hosting_cfg.get("gcs_bucket")
    object_name = (
        a.object or hosting_cfg.get("gcs_object") or "artifacts/wrightbi.db"
    )
    if not bucket_name:
        print("No GCS bucket configured; keeping the current local database.")
        return 0
    downloaded = hydrate_database(bucket_name, object_name)
    print(
        f"Hydrated local database from gs://{bucket_name}/{object_name}."
        if downloaded else
        f"No artifact at gs://{bucket_name}/{object_name}; starting fresh."
    )
    return 0


def cmd_status(a):
    storage.init_db()
    print("DB:", config.db_path()); print("Counts:", storage.counts())
    latest = storage.refresh_runs(1)
    print("Latest refresh:", latest[0] if latest else "none")


def cmd_create_views(a):
    from . import query
    storage.init_db(); query.create_views()
    print(f"Scorecard views recreated at {config.db_path()}")


def cmd_scorecard(a):
    from . import query
    rows = query.scorecard(a.year, a.month, a.hotel_id)
    print(json.dumps(rows, indent=2))


def cmd_set_period_status(a):
    storage.init_db()
    storage.set_period_status(a.year, a.month, a.status, a.note)
    print(f"Set {a.year}-{a.month:02d} to {a.status}.")


def cmd_certify_through(a):
    storage.init_db()
    n = storage.certify_through(a.year, a.month, a.note)
    print(f"Certified {n} loaded period(s) through {a.year}-{a.month:02d}.")


# ---------- guest access ----------
DEFAULT_SERVICE_URL = "https://wrightbi-u3zy5zun5a-uc.a.run.app"
GUEST_SECRET_NAME = "wrightbi-guest-tokens"
GUEST_PROJECT = "capital-processor"
GUEST_REGION = "us-central1"
GUEST_SERVICE = "wrightbi"


def _service_url(a):
    import os
    explicit = getattr(a, "url", None)
    if explicit:
        return explicit.rstrip("/")
    env = os.environ.get("WRIGHTBI_SERVICE_URL")
    if env:
        return env.rstrip("/")
    try:
        configured = config.load().get("hosting", {}).get("service_url")
    except FileNotFoundError:
        configured = None
    return (configured or DEFAULT_SERVICE_URL).rstrip("/")


def _gcloud(args, stdin_text=None, check=True):
    # On Windows gcloud is gcloud.cmd. CreateProcess only appends .exe, so the
    # bare name raises WinError 2. shutil.which honors PATHEXT and finds it.
    import shutil, subprocess
    executable = shutil.which("gcloud")
    if not executable:
        raise SystemExit(
            "gcloud was not found on PATH. Open a new shell after installing the "
            "Google Cloud CLI, or run: gcloud auth login"
        )
    result = subprocess.run(
        [executable, *args], input=stdin_text, capture_output=True, text=True
    )
    if check and result.returncode != 0:
        raise SystemExit(
            f"gcloud {' '.join(args)} failed ({result.returncode}): "
            f"{(result.stderr or result.stdout).strip()}"
        )
    return result


def _guest_table(entries):
    from . import auth
    today = auth.today()
    if not entries:
        return "No guest links have been issued."
    lines = [f"{'Name':<28} {'Issued':<12} {'Expires':<12} Status"]
    for record in sorted(entries, key=lambda r: (r["expires"], r["name"])):
        expires = datetime.date.fromisoformat(record["expires"])
        days = (expires - today).days
        status = (f"expired {-days}d ago" if days < 0
                  else "expires today" if days == 0
                  else f"{days} days left")
        lines.append(
            f"{record['name'][:28]:<28} {record.get('issued') or '--':<12} "
            f"{record['expires']:<12} {status}"
        )
    return "\n".join(lines)


def cmd_guest_new(a):
    from . import auth
    entries = auth.read_store()
    if any(record["name"].lower() == a.name.strip().lower() for record in entries):
        raise SystemExit(
            f"A guest link named {a.name!r} already exists. "
            "Revoke it first or pick another name."
        )
    token = auth.mint()
    record = auth.entry(a.name, token, days=a.days, note=a.note or "")
    entries.append(record)
    path = auth.write_store(entries)
    link = auth.share_link(_service_url(a), token)
    print(f"Guest link for {record['name']}, valid through {record['expires']}:")
    print()
    print(f"  {link}")
    print()
    print("Send that link and nothing else. The raw token is shown once and is")
    print(f"not stored; only its hash is kept in {path}.")
    print()
    print("It does not work until it is published:")
    print("  python -m wrightbi.cli guest-publish")


def cmd_guest_list(a):
    from . import auth
    print(_guest_table(auth.read_store()))


def cmd_guest_revoke(a):
    from . import auth
    entries = auth.read_store()
    if a.expired:
        keep = [r for r in entries if not auth.is_expired(r)]
        removed = [r["name"] for r in entries if auth.is_expired(r)]
    else:
        if not a.name:
            raise SystemExit("Pass --name or --expired.")
        wanted = a.name.strip().lower()
        keep = [r for r in entries if r["name"].lower() != wanted]
        removed = [r["name"] for r in entries if r["name"].lower() == wanted]
    if not removed:
        raise SystemExit("Nothing matched. Run guest-list to see the issued links.")
    auth.write_store(keep)
    print(f"Removed: {', '.join(removed)}")
    print("Access continues until you publish the shortened list:")
    print("  python -m wrightbi.cli guest-publish")


def cmd_guest_publish(a):
    from . import auth
    entries = auth.read_store()
    live = [record for record in entries if not auth.is_expired(record)]
    dropped = len(entries) - len(live)
    payload = auth.serialize(live)
    if a.dry_run:
        print(payload)
        return 0
    service_account = f"wrightbi-dashboard@{a.project}.iam.gserviceaccount.com"
    exists = _gcloud(
        ["secrets", "describe", a.secret, "--project", a.project], check=False
    ).returncode == 0
    if not exists:
        _gcloud(["secrets", "create", a.secret, "--project", a.project,
                 "--replication-policy", "automatic", "--data-file", "-"],
                stdin_text=payload)
        _gcloud(["secrets", "add-iam-policy-binding", a.secret,
                 "--project", a.project,
                 "--member", f"serviceAccount:{service_account}",
                 "--role", "roles/secretmanager.secretAccessor", "--quiet"])
    else:
        _gcloud(["secrets", "versions", "add", a.secret, "--project", a.project,
                 "--data-file", "-"], stdin_text=payload)
    version = _gcloud([
        "secrets", "versions", "list", a.secret, "--project", a.project,
        "--filter", "state=ENABLED", "--sort-by", "~createTime",
        "--limit", "1", "--format", "value(name)",
    ]).stdout.strip().split("/")[-1]
    if not version:
        raise SystemExit("No enabled guest token secret version was found.")
    # Pinning the version forces a new Cloud Run revision. Adding a secret
    # version alone would leave already-running instances on the old list, so
    # a revoked link could keep working until the next cold start.
    _gcloud(["run", "services", "update", a.service, "--project", a.project,
             "--region", a.region,
             "--update-secrets", f"{auth.ENV_VAR}={a.secret}:{version}",
             "--quiet"])
    print(f"Published {len(live)} live guest link(s) as {a.secret}:{version}.")
    if dropped:
        print(f"{dropped} expired entr(y/ies) were left out of the published list.")
    print(_guest_table(live))
    return 0


def cmd_set_active_hotels(a):
    storage.init_db()
    tags = [tag.strip() for tag in a.site_tags.split(",") if tag.strip()]
    known = {site_tag for site_tag, _ in storage.profitsword_sites()}
    unknown = sorted(set(tags) - known)
    if unknown:
        raise SystemExit(f"Unknown ProfitSword site tag(s): {', '.join(unknown)}")
    storage.set_hotel_activity(tags)
    print(f"Set {len(tags)} active hotel(s): {', '.join(sorted(tags))}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="wrightbi")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init-db").set_defaults(fn=cmd_init_db)

    s = sub.add_parser("ingest-sample"); s.add_argument("path")
    s.add_argument("--scenario", default="actual"); s.set_defaults(fn=cmd_ingest_sample)

    s = sub.add_parser("ingest-profitsword")
    s.add_argument("--year", type=int, required=True)
    s.add_argument("--begin-month", type=int, default=1)
    s.add_argument("--end-month", type=int, default=12)
    s.add_argument("--scenarios", default=None); s.set_defaults(fn=cmd_ingest_profitsword)

    s = sub.add_parser("ingest-profitsword-gss")
    s.add_argument("--year", type=int, required=True)
    s.set_defaults(fn=cmd_ingest_profitsword_gss)

    s = sub.add_parser("ingest-gss-sample")
    s.add_argument("path")
    s.set_defaults(fn=cmd_ingest_gss_sample)

    s = sub.add_parser("ingest-profitsword-pace")
    s.add_argument("--start", required=True)
    s.add_argument("--end", required=True)
    s.add_argument("--as-of", required=True)
    s.add_argument("--site-tag", default=None)
    s.set_defaults(fn=cmd_ingest_profitsword_pace)

    s = sub.add_parser("ingest-pace-sample")
    s.add_argument("path")
    s.add_argument("--start", required=True)
    s.add_argument("--end", required=True)
    s.add_argument("--as-of", required=True)
    s.set_defaults(fn=cmd_ingest_pace_sample)

    s = sub.add_parser("ingest-profitsword-daily")
    s.add_argument("--start", required=True)
    s.add_argument("--end", required=True)
    s.add_argument("--site-tag", default=None)
    s.add_argument("--scenarios", default=None,
                   help="Comma-separated subset of actual,budget,forecast")
    s.add_argument("--forecast-days", type=int, default=7,
                   help="Only pull prior-day forecast snapshots for stay dates "
                        "within this many days (older forecasts are superseded "
                        "by actuals and are skipped)")
    s.add_argument("--forecast-forward-months", type=int, default=1,
                   help="Pull live forecast for future stay dates through the "
                        "end of this many months ahead (0 = rest of this month, "
                        "default 1 = end of next month)")
    s.add_argument("--forecast-forward-end", default=None,
                   help="Explicit last future stay date to forecast, overriding "
                        "--forecast-forward-months")
    s.add_argument("--no-forecast-forward", action="store_true",
                   help="Skip the forward forecast pull entirely")
    s.set_defaults(fn=cmd_ingest_profitsword_daily)

    s = sub.add_parser("ingest-daily-sample")
    s.add_argument("path")
    s.add_argument("--scenario", choices=["actual", "budget", "forecast"],
                   default="actual")
    s.set_defaults(fn=cmd_ingest_daily_sample)

    def add_loc_window(sp, window=True):
        sp.add_argument("--location", default=None, help="HE 6-digit id; omit to loop config hotels")
        if window:
            sp.add_argument("--start", required=True); sp.add_argument("--end", required=True)

    s = sub.add_parser("ingest-he-labor"); add_loc_window(s)
    s.add_argument("--datatype", default="1,2,3,6"); s.set_defaults(fn=cmd_he_labor)
    s = sub.add_parser("ingest-he-revenue"); add_loc_window(s)
    s.add_argument("--data-type", default="both"); s.set_defaults(fn=cmd_he_revenue)
    s = sub.add_parser("ingest-he-cleans"); add_loc_window(s); s.set_defaults(fn=cmd_he_cleans)
    s = sub.add_parser("ingest-he-employees"); add_loc_window(s, window=False); s.set_defaults(fn=cmd_he_employees)

    s = sub.add_parser("ingest-he-sample")
    s.add_argument("path"); s.add_argument("--method", required=True,
                   choices=["labor","revenue","cleans","employees"])
    s.add_argument("--location", default=None); s.add_argument("--start", default=None)
    s.add_argument("--end", default=None); s.set_defaults(fn=cmd_he_sample)

    s = sub.add_parser("ingest-str-file")
    s.add_argument("path")
    s.add_argument("--kind", choices=["weekly", "monthly"], default=None,
                   help="Override filename-based detection (day 00 = monthly)")
    s.add_argument("--password", default=None,
                   help="Override the configured password for this file")
    s.set_defaults(fn=cmd_ingest_str_file)

    s = sub.add_parser("ingest-str-dir")
    s.add_argument("path", nargs="?", default=None,
                   help="Folder containing STR star .xlsx files; defaults to "
                        "str.report_dir in config.json")
    s.add_argument("--only-new", action="store_true",
                   help="Skip filenames already recorded in raw_pull")
    s.add_argument("--fail-on-error", action="store_true",
                   help="Return a failure when any workbook cannot be loaded")
    s.set_defaults(fn=cmd_ingest_str_dir)

    s = sub.add_parser("refresh")
    s.add_argument("--as-of", default=datetime.date.today().isoformat(),
                   help="Refresh date in ISO format; defaults to today")
    s.add_argument("--steps", nargs="+", choices=REFRESH_STEPS,
                   default=list(REFRESH_STEPS),
                   help="Source steps to run; defaults to every available feed")
    s.add_argument("--financial-year", type=int, default=None)
    s.add_argument("--financial-begin-month", type=int, choices=range(1, 13),
                   default=1)
    s.add_argument("--financial-end-month", type=int, choices=range(1, 13),
                   default=12)
    s.add_argument("--pace-days", type=int, default=180)
    s.add_argument("--daily-days", type=int, default=7,
                   help="Trailing nights to re-pull each refresh so "
                        "late-posting hotels heal automatically")
    s.add_argument("--forecast-forward-months", type=int, default=1,
                   help="Pull live forecast for future stay dates through the "
                        "end of this many months ahead (default 1)")
    s.add_argument(
        "--str-dir", default=None,
        help="STR star report drop folder; defaults to str.report_dir in "
             "config.json (WRIGHTBI_STR_DIR overrides)",
    )
    s.add_argument("--dry-run", action="store_true",
                   help="Print the dated step plan without pulling or writing")
    s.set_defaults(fn=cmd_refresh)

    s = sub.add_parser("refresh-status")
    s.add_argument("--limit", type=int, default=10)
    s.set_defaults(fn=cmd_refresh_status)

    s = sub.add_parser("publish-database")
    s.add_argument("--bucket", default=None)
    s.add_argument("--object", default=None)
    s.set_defaults(fn=cmd_publish_database)

    s = sub.add_parser("hydrate-database")
    s.add_argument("--bucket", default=None)
    s.add_argument("--object", default=None)
    s.set_defaults(fn=cmd_hydrate_database)

    sub.add_parser("status").set_defaults(fn=cmd_status)

    sub.add_parser("create-views").set_defaults(fn=cmd_create_views)

    s = sub.add_parser("scorecard")
    s.add_argument("--year", type=int, required=True)
    s.add_argument("--month", type=int, choices=range(1, 13), required=True)
    s.add_argument("--hotel-id", type=int, default=None)
    s.set_defaults(fn=cmd_scorecard)

    s = sub.add_parser("set-period-status")
    s.add_argument("--year", type=int, required=True)
    s.add_argument("--month", type=int, choices=range(1, 13), required=True)
    s.add_argument("--status", choices=["open", "certified_actual"], required=True)
    s.add_argument("--note", default=None)
    s.set_defaults(fn=cmd_set_period_status)

    s = sub.add_parser("certify-through")
    s.add_argument("--year", type=int, required=True)
    s.add_argument("--month", type=int, choices=range(1, 13), required=True)
    s.add_argument("--note", default=None)
    s.set_defaults(fn=cmd_certify_through)

    s = sub.add_parser("guest-new", help="Mint a revocable, expiring view link")
    s.add_argument("--name", required=True, help="Who it is for, so you can revoke it")
    s.add_argument("--days", type=int, default=30, help="Days until it expires")
    s.add_argument("--note", default=None)
    s.add_argument("--url", default=None, help="Service URL override")
    s.set_defaults(fn=cmd_guest_new)

    s = sub.add_parser("guest-list", help="Show issued guest links and expiry")
    s.set_defaults(fn=cmd_guest_list)

    s = sub.add_parser("guest-revoke", help="Remove a guest link from the list")
    s.add_argument("--name", default=None)
    s.add_argument("--expired", action="store_true", help="Drop every expired link")
    s.set_defaults(fn=cmd_guest_revoke)

    s = sub.add_parser("guest-publish",
                       help="Push the live guest list to Cloud Run (revocation)")
    s.add_argument("--project", default=GUEST_PROJECT)
    s.add_argument("--region", default=GUEST_REGION)
    s.add_argument("--service", default=GUEST_SERVICE)
    s.add_argument("--secret", default=GUEST_SECRET_NAME)
    s.add_argument("--dry-run", action="store_true",
                   help="Print the payload without touching the cloud")
    s.set_defaults(fn=cmd_guest_publish)

    s = sub.add_parser("set-active-hotels")
    s.add_argument("--site-tags", required=True,
                   help="Comma-separated complete active ProfitSword site-tag list")
    s.set_defaults(fn=cmd_set_active_hotels)

    a = p.parse_args(argv); a.fn(a)


if __name__ == "__main__":
    main()
