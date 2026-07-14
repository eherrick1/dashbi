"""SQLite storage. Source-agnostic normalized schema.
Swap to Postgres later by reimplementing connect() + dialect tweaks."""
import sqlite3, datetime, json
from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS dim_hotel (
    hotel_id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name                  TEXT,
    profitsword_site_tag  TEXT UNIQUE,
    he_location_id        TEXT,
    str_id                TEXT,
    brand                 TEXT,
    region                TEXT
);
-- Partial unique index: ensure_hotel_he looks up by he_location_id, so it must
-- be unique when present (multiple NULLs stay allowed).
CREATE UNIQUE INDEX IF NOT EXISTS ux_hotel_he ON dim_hotel(he_location_id)
    WHERE he_location_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS raw_pull (
    pull_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    source      TEXT, endpoint TEXT, params_json TEXT,
    fetched_at  TEXT, row_count INTEGER
);

-- ProfitSword monthly extended. Grain: site + item_tag + year + month + scenario.
CREATE TABLE IF NOT EXISTS fact_financial (
    hotel_id INTEGER, site_tag TEXT, item_tag TEXT, description TEXT,
    account_number TEXT, stat_account TEXT, year INTEGER, month INTEGER,
    scenario TEXT, stat REAL, amt REAL,
    source TEXT DEFAULT 'profitsword', loaded_at TEXT,
    PRIMARY KEY (site_tag, item_tag, year, month, scenario)
);
CREATE INDEX IF NOT EXISTS ix_fin_tag    ON fact_financial(item_tag);
CREATE INDEX IF NOT EXISTS ix_fin_period ON fact_financial(year, month);
CREATE INDEX IF NOT EXISTS ix_fin_hotel  ON fact_financial(hotel_id);

-- Hotel Effectiveness employee dimension. Grain: location + eeid1.
CREATE TABLE IF NOT EXISTS dim_employee (
    hotel_id INTEGER, he_location_id TEXT, eeid1 TEXT, eeid2 TEXT, card1 TEXT,
    firstname TEXT, lastname TEXT, hiredate TEXT, termdate TEXT,
    home_division TEXT, home_dept TEXT, home_position TEXT, home_position_code TEXT,
    contractor_ind TEXT, salaried_ind TEXT, base_rate REAL,
    status_name TEXT, modified_on TEXT,
    source TEXT DEFAULT 'hotel_effectiveness', loaded_at TEXT,
    PRIMARY KEY (he_location_id, eeid1)
);

-- HE GetLabor. Daily/shift grain; loaded by window-replace for idempotency.
CREATE TABLE IF NOT EXISTS fact_labor (
    hotel_id INTEGER, he_location_id TEXT, date TEXT,
    datatype_code TEXT, datatype_name TEXT,
    eeid1 TEXT, employee_name TEXT, division TEXT, dept TEXT,
    position_name TEXT, position_code TEXT, category TEXT,
    contractor_ind TEXT, salaried_ind TEXT, plan_type TEXT, plan_name TEXT,
    hours REAL, wages REAL,
    source TEXT DEFAULT 'hotel_effectiveness', loaded_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_lab_loc  ON fact_labor(he_location_id, date);
CREATE INDEX IF NOT EXISTS ix_lab_dt   ON fact_labor(datatype_code);

-- HE GetRevenue. Daily grain; window-replace.
CREATE TABLE IF NOT EXISTS fact_revenue (
    hotel_id INTEGER, he_location_id TEXT, date TEXT, data_type TEXT,
    variable_type TEXT, variable_id TEXT, variable_name TEXT, value REAL,
    last_modified TEXT,
    source TEXT DEFAULT 'hotel_effectiveness', loaded_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_rev_loc ON fact_revenue(he_location_id, date);

-- HE GetCleans. Daily grain; window-replace.
CREATE TABLE IF NOT EXISTS fact_cleans (
    hotel_id INTEGER, he_location_id TEXT, date TEXT,
    eeid1 TEXT, employee_name TEXT, var_id TEXT, var_name TEXT, cleans REAL,
    source TEXT DEFAULT 'hotel_effectiveness', loaded_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_cln_loc ON fact_cleans(he_location_id, date);
"""

def connect():
    con = sqlite3.connect(config.db_path())
    con.execute("PRAGMA foreign_keys=ON")
    return con

def init_db():
    con = connect(); con.executescript(SCHEMA); con.commit(); con.close()

def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")

# --- hotel crosswalk ------------------------------------------------------
def ensure_hotel(con, site_tag, name):
    row = con.execute("SELECT hotel_id FROM dim_hotel WHERE profitsword_site_tag=?", (site_tag,)).fetchone()
    if row: return row[0]
    cur = con.execute("INSERT INTO dim_hotel(name, profitsword_site_tag) VALUES(?,?)", (name, site_tag))
    con.commit(); return cur.lastrowid

def ensure_hotel_he(con, he_location_id, name, site_tag=None):
    """Resolve hotel_id for an HE location. If a ProfitSword site_tag crosswalk
    is supplied, attach he_location_id to that existing hotel; else find/create
    by he_location_id."""
    row = con.execute("SELECT hotel_id FROM dim_hotel WHERE he_location_id=?", (he_location_id,)).fetchone()
    if row: return row[0]
    if site_tag:
        row = con.execute("SELECT hotel_id FROM dim_hotel WHERE profitsword_site_tag=?", (site_tag,)).fetchone()
        if row:
            con.execute("UPDATE dim_hotel SET he_location_id=? WHERE hotel_id=?", (he_location_id, row[0]))
            con.commit(); return row[0]
    cur = con.execute("INSERT INTO dim_hotel(name, he_location_id) VALUES(?,?)", (name, he_location_id))
    con.commit(); return cur.lastrowid

# --- ProfitSword ----------------------------------------------------------
def upsert_financial(rows):
    con = connect(); now = _now(); n = 0
    for r in rows:
        hid = ensure_hotel(con, r["site_tag"], r["site_name"])
        con.execute("""
            INSERT INTO fact_financial
              (hotel_id, site_tag, item_tag, description, account_number, stat_account,
               year, month, scenario, stat, amt, source, loaded_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(site_tag, item_tag, year, month, scenario) DO UPDATE SET
              description=excluded.description, account_number=excluded.account_number,
              stat_account=excluded.stat_account, stat=excluded.stat, amt=excluded.amt,
              hotel_id=excluded.hotel_id, loaded_at=excluded.loaded_at
        """, (hid, r["site_tag"], r["item_tag"], r["description"], r["account_number"],
              r["stat_account"], r["year"], r["month"], r["scenario"], r["stat"], r["amt"],
              r["source"], now))
        n += 1
    con.commit(); con.close(); return n

# --- Hotel Effectiveness --------------------------------------------------
def upsert_employees(rows, site_tag=None):
    con = connect(); now = _now(); n = 0
    for r in rows:
        hid = ensure_hotel_he(con, r["he_location_id"], r.get("hotel_name",""), site_tag)
        con.execute("""
            INSERT INTO dim_employee
              (hotel_id, he_location_id, eeid1, eeid2, card1, firstname, lastname,
               hiredate, termdate, home_division, home_dept, home_position,
               home_position_code, contractor_ind, salaried_ind, base_rate,
               status_name, modified_on, loaded_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(he_location_id, eeid1) DO UPDATE SET
              eeid2=excluded.eeid2, card1=excluded.card1, firstname=excluded.firstname,
              lastname=excluded.lastname, hiredate=excluded.hiredate, termdate=excluded.termdate,
              home_division=excluded.home_division, home_dept=excluded.home_dept,
              home_position=excluded.home_position, home_position_code=excluded.home_position_code,
              contractor_ind=excluded.contractor_ind, salaried_ind=excluded.salaried_ind,
              base_rate=excluded.base_rate, status_name=excluded.status_name,
              modified_on=excluded.modified_on, hotel_id=excluded.hotel_id, loaded_at=excluded.loaded_at
        """, (hid, r["he_location_id"], r["eeid1"], r["eeid2"], r["card1"], r["firstname"],
              r["lastname"], r["hiredate"], r["termdate"], r["home_division"], r["home_dept"],
              r["home_position"], r["home_position_code"], r["contractor_ind"], r["salaried_ind"],
              r["base_rate"], r["status_name"], r["modified_on"], now))
        n += 1
    con.commit(); con.close(); return n

def _window_replace(table, location_id, start, end, rows, cols, site_tag=None, extra_where=None):
    """Delete existing rows for a location + date window, then insert. Makes
    daily-grain HE loads idempotent and correction-safe.

    extra_where: optional (sql_fragment, params) tuple appended to the delete,
    e.g. ("AND datatype_code IN (?,?)", ["1", "2"]), so a partial load only
    replaces the slice it actually carries."""
    con = connect(); now = _now()
    where = "he_location_id=? AND date>=? AND date<=?"
    params = [location_id, start, end]
    if extra_where:
        where += " " + extra_where[0]; params += list(extra_where[1])
    con.execute(f"DELETE FROM {table} WHERE {where}", params)
    n = 0
    for r in rows:
        hid = ensure_hotel_he(con, r["he_location_id"], r.get("hotel_name",""), site_tag)
        vals = [hid] + [r.get(c) for c in cols] + [now]
        placeholders = ",".join(["?"] * (len(cols) + 2))
        con.execute(f"INSERT INTO {table}(hotel_id,{','.join(cols)},loaded_at) VALUES({placeholders})", vals)
        n += 1
    con.commit(); con.close(); return n

LABOR_COLS = ["he_location_id","date","datatype_code","datatype_name","eeid1","employee_name",
              "division","dept","position_name","position_code","category","contractor_ind",
              "salaried_ind","plan_type","plan_name","hours","wages"]
REVENUE_COLS = ["he_location_id","date","data_type","variable_type","variable_id",
                "variable_name","value","last_modified"]
CLEANS_COLS = ["he_location_id","date","eeid1","employee_name","var_id","var_name","cleans"]

def replace_labor(location_id, start, end, rows, site_tag=None, datatypes=None):
    """datatypes: the datatype codes this load covers (list of str). When given,
    the delete is scoped to those codes so pulling only actuals (datatype 1)
    does not wipe standards, forecast, or schedule rows in the same window."""
    extra = None
    if datatypes:
        codes = [str(d).strip() for d in datatypes if str(d).strip()]
        if codes:
            extra = ("AND datatype_code IN (%s)" % ",".join("?" * len(codes)), codes)
    return _window_replace("fact_labor", location_id, start, end, rows, LABOR_COLS, site_tag, extra)

def replace_revenue(location_id, start, end, rows, site_tag=None):
    return _window_replace("fact_revenue", location_id, start, end, rows, REVENUE_COLS, site_tag)

def replace_cleans(location_id, start, end, rows, site_tag=None):
    return _window_replace("fact_cleans", location_id, start, end, rows, CLEANS_COLS, site_tag)

# --- logging / status -----------------------------------------------------
def log_pull(source, endpoint, params, row_count):
    con = connect()
    con.execute("INSERT INTO raw_pull(source,endpoint,params_json,fetched_at,row_count) VALUES(?,?,?,?,?)",
                (source, endpoint, json.dumps(params), _now(), row_count))
    con.commit(); con.close()

def counts():
    con = connect(); out = {}
    for t in ("dim_hotel","dim_employee","fact_financial","fact_labor","fact_revenue","fact_cleans","raw_pull"):
        out[t] = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    con.close(); return out
