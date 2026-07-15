"""Wright.BI ingest CLI.

ProfitSword:
  python -m wrightbi.cli init-db
  python -m wrightbi.cli ingest-sample ../sample.data/response.json --scenario actual
  python -m wrightbi.cli ingest-profitsword --year 2025 --begin-month 1 --end-month 12
  python -m wrightbi.cli ingest-profitsword-gss --year 2025
  python -m wrightbi.cli ingest-profitsword-daily --start 2026-07-14 --end 2026-07-14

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


def cmd_ingest_profitsword_gss(a):
    from .sources.profitsword import ProfitSword
    ps = ProfitSword(); storage.init_db()
    records = ps.pull_guest_scores(a.year)
    rows = ps.normalize_guest_scores(records)
    n = storage.upsert_guest_scores(rows)
    storage.log_pull("profitsword_gss", "GSS", {"year": a.year}, len(records))
    print(f"Ingested {n} guest-score rows for {a.year}.")
    print("Counts:", storage.counts())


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
    sites = [(a.site_tag, "")] if a.site_tag else storage.profitsword_sites()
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


def cmd_ingest_profitsword_daily(a):
    from .sources.profitsword import ProfitSword
    start, end = map(_iso_date, (a.start, a.end))
    if start > end:
        raise SystemExit("--start must not be after --end")
    if (datetime.date.fromisoformat(end) -
            datetime.date.fromisoformat(start)).days > 30:
        raise SystemExit("Daily ingest windows cannot exceed 31 days")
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
    stay_dates = [
        start_date + datetime.timedelta(days=offset)
        for offset in range((end_date - start_date).days + 1)
    ]

    total_raw = total_rows = 0
    for site_tag, _ in sites:
        for scenario, dataset_id in scenarios:
            records = []
            if scenario == "forecast":
                for stay_date in stay_dates:
                    stay = stay_date.isoformat()
                    as_of = (stay_date - datetime.timedelta(days=1)).isoformat()
                    batch = ps.pull_daily(
                        stay, stay, dataset_id, site_tag, as_of_date=as_of
                    )
                    records.extend(batch)
                    storage.log_pull("profitsword_daily", "DailyExtended", {
                        "site_tag": site_tag, "start": stay, "end": stay,
                        "dataset_id": dataset_id, "scenario": scenario,
                        "as_of_date": as_of,
                    }, len(batch))
            else:
                records = ps.pull_daily(start, end, dataset_id, site_tag)
                storage.log_pull("profitsword_daily", "DailyExtended", {
                    "site_tag": site_tag, "start": start, "end": end,
                    "dataset_id": dataset_id, "scenario": scenario,
                }, len(records))
            rows = ps.normalize_daily(records, scenario)
            count = storage.replace_room_daily(
                site_tag, start, end, scenario, rows
            )
            print(
                f"  {site_tag} {scenario:9} raw={len(records)} daily={count}"
            )
            total_raw += len(records); total_rows += count
    print(
        f"Done. {total_raw} item-tag rows became {total_rows} hotel-day scenarios."
    )
    print("Counts:", storage.counts())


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


def cmd_ingest_str_dir(a):
    """Bulk-load every STR star report in a folder. Skips files that fail so one
    bad password or stray xlsx does not stop a historical backload."""
    import glob, os
    from .sources import str_reports
    cfg = config.load().get("str", {})
    crosswalk = {
        str(h["str_number"]): h.get("site_tag")
        for h in cfg.get("hotels", []) if h.get("site_tag")
    }
    paths = sorted(glob.glob(os.path.join(a.path, "*.xlsx")))
    if not paths:
        raise SystemExit(f"No .xlsx files found in {a.path}")
    storage.init_db()
    loaded = failed = 0
    all_skipped = {}
    for file_path in paths:
        name = os.path.basename(file_path)
        try:
            kind = str_reports.detect_kind(file_path)
            password = cfg.get(f"{kind}_password")
            if not password:
                raise ValueError(f"no {kind} password configured")
            workbook = str_reports.decrypt_workbook(file_path, password)
            rows = str_reports.parse_workbook(workbook)
            n, skipped = storage.upsert_market(rows, crosswalk)
            all_skipped.update(skipped)
            storage.log_pull("str", "file:" + name, {"kind": kind}, len(rows))
            print(f"  OK   {name}  {kind}  {n} rows")
            loaded += 1
        except Exception as error:
            print(f"  FAIL {name}  {type(error).__name__}: {error}")
            failed += 1
    for str_number, hotel_name in sorted(all_skipped.items()):
        print(f"  note: skipped unmapped STR# {str_number} ({hotel_name})")
    print(f"Done. {loaded} file(s) loaded, {failed} failed.")
    print("Counts:", storage.counts())


def cmd_status(a):
    print("DB:", config.db_path()); print("Counts:", storage.counts())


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
    s.add_argument("path", help="Folder containing STR star .xlsx files")
    s.set_defaults(fn=cmd_ingest_str_dir)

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

    s = sub.add_parser("set-active-hotels")
    s.add_argument("--site-tags", required=True,
                   help="Comma-separated complete active ProfitSword site-tag list")
    s.set_defaults(fn=cmd_set_active_hotels)

    a = p.parse_args(argv); a.fn(a)


if __name__ == "__main__":
    main()
