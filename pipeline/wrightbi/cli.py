"""Wright.BI ingest CLI.

ProfitSword:
  python -m wrightbi.cli init-db
  python -m wrightbi.cli ingest-sample ../sample.data/response.json --scenario actual
  python -m wrightbi.cli ingest-profitsword --year 2025 --begin-month 1 --end-month 12

Hotel Effectiveness (live requires API access + base URL from API Viewer):
  python -m wrightbi.cli ingest-he-labor    --location 104609 --start 2026-06-01 --end 2026-06-30
  python -m wrightbi.cli ingest-he-revenue   --location 104609 --start 2026-06-01 --end 2026-06-30
  python -m wrightbi.cli ingest-he-employees --location 104609
  python -m wrightbi.cli ingest-he-cleans    --location 104609 --start 2026-06-01 --end 2026-06-30
  python -m wrightbi.cli ingest-he-sample --method labor --location 104609 sample_labor.xml

  python -m wrightbi.cli status
"""
import argparse, json
from . import storage, config


# ---------- ProfitSword ----------
def cmd_init_db(a):
    storage.init_db(); print(f"DB ready at {config.db_path()}")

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


def cmd_status(a):
    print("DB:", config.db_path()); print("Counts:", storage.counts())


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

    sub.add_parser("status").set_defaults(fn=cmd_status)

    a = p.parse_args(argv); a.fn(a)


if __name__ == "__main__":
    main()
