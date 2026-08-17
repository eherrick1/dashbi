"""SQLite storage. Source-agnostic normalized schema.
Swap to Postgres later by reimplementing connect() + dialect tweaks."""
import sqlite3, datetime, hashlib, json
from pathlib import Path
from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS dim_hotel (
    hotel_id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name                  TEXT,
    profitsword_site_tag  TEXT UNIQUE,
    he_location_id        TEXT,
    str_id                TEXT,
    brand                 TEXT,
    region                TEXT,
    is_active             INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1))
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

-- One unattended refresh and its independently attempted source steps.
CREATE TABLE IF NOT EXISTS refresh_run (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    as_of_date TEXT NOT NULL,
    requested_steps_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('running', 'succeeded', 'failed')),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    error_summary TEXT
);
CREATE INDEX IF NOT EXISTS ix_refresh_run_started
    ON refresh_run(started_at DESC);

CREATE TABLE IF NOT EXISTS refresh_step (
    run_id INTEGER NOT NULL,
    step_name TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('running', 'succeeded', 'failed')),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    result_count INTEGER,
    error_message TEXT,
    PRIMARY KEY (run_id, step_name),
    FOREIGN KEY (run_id) REFERENCES refresh_run(run_id)
);

-- Manual accounting close control. Unclassified periods are treated as open.
CREATE TABLE IF NOT EXISTS reporting_period_status (
    year INTEGER, month INTEGER,
    status TEXT NOT NULL CHECK(status IN ('open', 'certified_actual')),
    certified_at TEXT, note TEXT, updated_at TEXT,
    PRIMARY KEY (year, month)
);

-- Latest observed forecast fingerprint. This detects content changes without
-- retaining complete historical forecast versions.
CREATE TABLE IF NOT EXISTS forecast_freshness (
    site_tag TEXT, year INTEGER, month INTEGER,
    content_hash TEXT NOT NULL, row_count INTEGER NOT NULL,
    last_seen_at TEXT NOT NULL, last_changed_at TEXT NOT NULL,
    PRIMARY KEY (site_tag, year, month)
);
CREATE INDEX IF NOT EXISTS ix_forecast_freshness_period
    ON forecast_freshness(year, month);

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
CREATE INDEX IF NOT EXISTS ix_fin_hotel_period_tag
    ON fact_financial(hotel_id, year, month, item_tag, scenario);

-- ProfitSword GSS. Grain: site + period + guest metric description.
CREATE TABLE IF NOT EXISTS fact_guest_score (
    hotel_id INTEGER, site_tag TEXT, year INTEGER, month INTEGER,
    description TEXT, score REAL, quantity REAL,
    benchmark_score REAL, benchmark_quantity REAL,
    source TEXT DEFAULT 'profitsword_gss', loaded_at TEXT,
    PRIMARY KEY (site_tag, year, month, description)
);
CREATE INDEX IF NOT EXISTS ix_gss_period ON fact_guest_score(year, month);
CREATE INDEX IF NOT EXISTS ix_gss_hotel ON fact_guest_score(hotel_id);

-- ProfitSword SalesPaceRooms, aggregated to avoid retaining booking/account names.
-- Grain: site + snapshot date + stay date + booking status.
CREATE TABLE IF NOT EXISTS fact_sales_pace (
    hotel_id INTEGER, site_tag TEXT, as_of_date TEXT, stay_date TEXT,
    booking_status TEXT, room_nights REAL, room_revenue REAL,
    source_record_count INTEGER,
    source TEXT DEFAULT 'profitsword_sales_pace', loaded_at TEXT,
    PRIMARY KEY (site_tag, as_of_date, stay_date, booking_status)
);
CREATE INDEX IF NOT EXISTS ix_pace_snapshot
    ON fact_sales_pace(as_of_date, stay_date);
CREATE INDEX IF NOT EXISTS ix_pace_hotel
    ON fact_sales_pace(hotel_id, as_of_date);
CREATE TABLE IF NOT EXISTS sales_pace_load (
    site_tag TEXT, as_of_date TEXT, start_date TEXT, end_date TEXT,
    source_record_count INTEGER, loaded_at TEXT,
    PRIMARY KEY (site_tag, as_of_date, start_date, end_date)
);
CREATE INDEX IF NOT EXISTS ix_pace_load_snapshot
    ON sales_pace_load(as_of_date, start_date, end_date);

-- ProfitSword DailyExtended room statistics. Grain: site + date + scenario.
-- Occupancy, ADR, and RevPAR are derived in the query layer from these base facts.
-- available_rooms is full physical inventory: it does not net out
-- out_of_order_rooms, so sellable inventory is the difference of the two.
CREATE TABLE IF NOT EXISTS fact_room_daily (
    hotel_id INTEGER, site_tag TEXT, date TEXT,
    scenario TEXT NOT NULL CHECK(scenario IN ('actual', 'budget', 'forecast')),
    available_rooms REAL, occupied_rooms REAL, rooms_revenue REAL,
    out_of_order_rooms REAL,
    source_as_of TEXT,
    source TEXT DEFAULT 'profitsword_daily', loaded_at TEXT,
    PRIMARY KEY (site_tag, date, scenario)
);
CREATE INDEX IF NOT EXISTS ix_room_daily_date ON fact_room_daily(date, scenario);
CREATE INDEX IF NOT EXISTS ix_room_daily_hotel ON fact_room_daily(hotel_id, date);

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

-- STR star reports (emailed Excel). Grain: STR property + grain + period.
-- Values keep source units: occupancy and % changes are percent numbers,
-- indexes are base-100 points, ranks are "n of m" strings.
CREATE TABLE IF NOT EXISTS fact_market (
    hotel_id INTEGER, str_number TEXT, grain TEXT NOT NULL
        CHECK(grain IN ('week', 'mtd', 'month', 'ytd')),
    year INTEGER, month INTEGER, period_start TEXT, period_end TEXT,
    occupancy REAL, occupancy_change_pct REAL,
    compset_occupancy REAL, compset_occupancy_change_pct REAL,
    occupancy_index REAL, occupancy_index_change_pct REAL, occupancy_rank TEXT,
    adr REAL, adr_change_pct REAL,
    compset_adr REAL, compset_adr_change_pct REAL,
    adr_index REAL, adr_index_change_pct REAL, adr_rank TEXT,
    revpar REAL, revpar_change_pct REAL,
    compset_revpar REAL, compset_revpar_change_pct REAL,
    revpar_index REAL, revpar_index_change_pct REAL, revpar_rank TEXT,
    source TEXT DEFAULT 'str_star_report', loaded_at TEXT,
    PRIMARY KEY (str_number, grain, period_start, period_end)
);
CREATE INDEX IF NOT EXISTS ix_market_period ON fact_market(grain, year, month);
CREATE INDEX IF NOT EXISTS ix_market_hotel ON fact_market(hotel_id);
-- ensure_hotel_str looks dim_hotel up by str_id, so it must be unique when set.
CREATE UNIQUE INDEX IF NOT EXISTS ux_hotel_str ON dim_hotel(str_id)
    WHERE str_id IS NOT NULL;

-- HE GetCleans. Daily grain; window-replace.
CREATE TABLE IF NOT EXISTS fact_cleans (
    hotel_id INTEGER, he_location_id TEXT, date TEXT,
    eeid1 TEXT, employee_name TEXT, var_id TEXT, var_name TEXT, cleans REAL,
    source TEXT DEFAULT 'hotel_effectiveness', loaded_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_cln_loc ON fact_cleans(he_location_id, date);
"""

def connect(read_only=False):
    path = config.db_path()
    if read_only:
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        con = sqlite3.connect(uri, uri=True)
    else:
        con = sqlite3.connect(path)
    con.execute("PRAGMA foreign_keys=ON")
    return con

def init_db():
    con = connect()
    con.executescript(SCHEMA)
    columns = {row[1] for row in con.execute("PRAGMA table_info(dim_hotel)")}
    if "is_active" not in columns:
        con.execute("ALTER TABLE dim_hotel ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")
    # Daily rows loaded before out-of-order collection stay NULL, which the
    # query layer reports as unknown rather than as zero rooms out of order.
    daily_columns = {row[1] for row in con.execute("PRAGMA table_info(fact_room_daily)")}
    if "out_of_order_rooms" not in daily_columns:
        con.execute("ALTER TABLE fact_room_daily ADD COLUMN out_of_order_rooms REAL")
    # Migrate fact_market created before the ytd grain existed (CHECK rebuild).
    market_sql = con.execute("""
        SELECT sql FROM sqlite_master WHERE type='table' AND name='fact_market'
    """).fetchone()
    if market_sql and "'ytd'" not in market_sql[0]:
        con.execute("ALTER TABLE fact_market RENAME TO fact_market_old")
        con.executescript(SCHEMA)
        con.execute("INSERT INTO fact_market SELECT * FROM fact_market_old")
        con.execute("DROP TABLE fact_market_old")
    con.commit()
    con.close()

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


def ensure_hotel_str(con, str_number, site_tag=None):
    """Resolve hotel_id for an STR property. STR reports include properties
    outside the portfolio store (comp-set style extras), so this never creates
    hotels: it returns an existing row by str_id, attaches str_id through the
    configured ProfitSword site_tag crosswalk, or returns None to skip."""
    row = con.execute("SELECT hotel_id FROM dim_hotel WHERE str_id=?",
                      (str(str_number),)).fetchone()
    if row:
        return row[0]
    if site_tag:
        row = con.execute(
            "SELECT hotel_id FROM dim_hotel WHERE profitsword_site_tag=?",
            (site_tag,)).fetchone()
        if row:
            con.execute("UPDATE dim_hotel SET str_id=? WHERE hotel_id=?",
                        (str(str_number), row[0]))
            con.commit()
            return row[0]
    return None


def set_hotel_activity(active_site_tags):
    """Set the complete active ProfitSword hotel scope."""
    tags = {str(tag).strip() for tag in active_site_tags if str(tag).strip()}
    con = connect()
    try:
        con.execute("UPDATE dim_hotel SET is_active = 0")
        if tags:
            placeholders = ",".join("?" for _ in tags)
            con.execute(
                f"UPDATE dim_hotel SET is_active = 1 "
                f"WHERE profitsword_site_tag IN ({placeholders})",
                sorted(tags),
            )
        con.commit()
    finally:
        con.close()

# --- ProfitSword ----------------------------------------------------------
def upsert_financial(rows):
    con = connect(); now = _now(); n = 0
    forecast_groups = {}
    for row in rows:
        if str(row.get("scenario", "")).lower() != "forecast":
            continue
        key = (str(row["site_tag"]), int(row["year"]), int(row["month"]))
        forecast_groups.setdefault(key, []).append({
            "item_tag": row.get("item_tag"),
            "account_number": row.get("account_number"),
            "stat": row.get("stat"),
            "amt": row.get("amt"),
        })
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
    for (site_tag, year, month), values in forecast_groups.items():
        canonical = json.dumps(
            sorted(values, key=lambda value: (
                str(value["item_tag"]), str(value["account_number"])
            )),
            sort_keys=True,
            separators=(",", ":"),
        )
        content_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        con.execute("""
            INSERT INTO forecast_freshness
              (site_tag, year, month, content_hash, row_count,
               last_seen_at, last_changed_at)
            VALUES (?,?,?,?,?,?,?)
            ON CONFLICT(site_tag, year, month) DO UPDATE SET
              content_hash=excluded.content_hash,
              row_count=excluded.row_count,
              last_seen_at=excluded.last_seen_at,
              last_changed_at=CASE
                WHEN forecast_freshness.content_hash <> excluded.content_hash
                  OR forecast_freshness.row_count <> excluded.row_count
                THEN excluded.last_changed_at
                ELSE forecast_freshness.last_changed_at
              END
        """, (site_tag, year, month, content_hash, len(values), now, now))
    con.commit(); con.close(); return n


def upsert_guest_scores(rows):
    con = connect(); now = _now(); n = 0
    for r in rows:
        hid = ensure_hotel(con, r["site_tag"], r["site_name"])
        con.execute("""
            INSERT INTO fact_guest_score
              (hotel_id, site_tag, year, month, description, score, quantity,
               benchmark_score, benchmark_quantity, source, loaded_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(site_tag, year, month, description) DO UPDATE SET
              hotel_id=excluded.hotel_id, score=excluded.score,
              quantity=excluded.quantity,
              benchmark_score=excluded.benchmark_score,
              benchmark_quantity=excluded.benchmark_quantity,
              source=excluded.source, loaded_at=excluded.loaded_at
        """, (hid, r["site_tag"], r["year"], r["month"], r["description"],
              r["score"], r["quantity"], r["benchmark_score"],
              r["benchmark_quantity"], r["source"], now))
        n += 1
    con.commit(); con.close(); return n


def replace_sales_pace(site_tag, as_of_date, start, end, rows):
    """Replace one hotel's complete pace snapshot window."""
    con = connect(); now = _now()
    try:
        con.execute("""
            DELETE FROM fact_sales_pace
            WHERE site_tag = ? AND as_of_date = ?
              AND stay_date BETWEEN ? AND ?
        """, (site_tag, as_of_date, start, end))
        n = 0
        for row in rows:
            if row["site_tag"] != site_tag or row["as_of_date"] != as_of_date:
                raise ValueError("sales pace row does not match replacement window")
            if not start <= row["stay_date"] <= end:
                raise ValueError("sales pace row falls outside replacement window")
            hotel_id = ensure_hotel(con, row["site_tag"], row["site_name"])
            con.execute("""
                INSERT INTO fact_sales_pace
                  (hotel_id, site_tag, as_of_date, stay_date, booking_status,
                   room_nights, room_revenue, source_record_count, source, loaded_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)
            """, (
                hotel_id, row["site_tag"], row["as_of_date"], row["stay_date"],
                row["booking_status"], row["room_nights"], row["room_revenue"],
                row["source_record_count"], row["source"], now,
            ))
            n += 1
        con.execute("""
            INSERT INTO sales_pace_load
              (site_tag, as_of_date, start_date, end_date,
               source_record_count, loaded_at)
            VALUES (?,?,?,?,?,?)
            ON CONFLICT(site_tag, as_of_date, start_date, end_date) DO UPDATE SET
              source_record_count=excluded.source_record_count,
              loaded_at=excluded.loaded_at
        """, (
            site_tag, as_of_date, start, end,
            sum(row["source_record_count"] for row in rows), now,
        ))
        con.commit()
        return n
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def replace_room_daily(site_tag, start, end, scenario, rows):
    """Replace one site's complete DailyExtended scenario window."""
    scenario = str(scenario).strip().lower()
    if scenario not in {"actual", "budget", "forecast"}:
        raise ValueError(f"Invalid daily room scenario: {scenario}")
    con = connect(); now = _now()
    try:
        con.execute("""
            DELETE FROM fact_room_daily
            WHERE site_tag = ? AND scenario = ? AND date BETWEEN ? AND ?
        """, (site_tag, scenario, start, end))
        n = 0
        for row in rows:
            if row["site_tag"] != site_tag or row["scenario"] != scenario:
                raise ValueError("daily room row does not match replacement slice")
            if not start <= row["date"] <= end:
                raise ValueError("daily room row falls outside replacement window")
            hotel_id = ensure_hotel(con, row["site_tag"], row["site_name"])
            con.execute("""
                INSERT INTO fact_room_daily
                  (hotel_id, site_tag, date, scenario,
                   available_rooms, occupied_rooms, rooms_revenue,
                   out_of_order_rooms, source_as_of, source, loaded_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """, (
                hotel_id, row["site_tag"], row["date"], row["scenario"],
                row["available_rooms"], row["occupied_rooms"],
                row["rooms_revenue"], row.get("out_of_order_rooms"),
                row["source_as_of"], row["source"], now,
            ))
            n += 1
        con.commit()
        return n
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def profitsword_sites(active_only=False):
    """Return financial hotels for site-by-site source calls."""
    con = connect(read_only=True)
    try:
        sql = """
            SELECT profitsword_site_tag, name
            FROM dim_hotel
            WHERE profitsword_site_tag IS NOT NULL
        """
        if active_only:
            sql += " AND is_active = 1"
        sql += " ORDER BY profitsword_site_tag"
        return con.execute(sql).fetchall()
    finally:
        con.close()


def set_period_status(year, month, status, note=None):
    if month < 1 or month > 12:
        raise ValueError("month must be between 1 and 12")
    if status not in ("open", "certified_actual"):
        raise ValueError("status must be open or certified_actual")
    now = _now()
    certified_at = now if status == "certified_actual" else None
    con = connect()
    try:
        con.execute("""
            INSERT INTO reporting_period_status
              (year, month, status, certified_at, note, updated_at)
            VALUES (?,?,?,?,?,?)
            ON CONFLICT(year, month) DO UPDATE SET
              status=excluded.status,
              certified_at=CASE
                WHEN reporting_period_status.status = 'certified_actual'
                 AND excluded.status = 'certified_actual'
                THEN reporting_period_status.certified_at
                ELSE excluded.certified_at
              END,
              note=excluded.note,
              updated_at=excluded.updated_at
        """, (year, month, status, certified_at, note, now))
        con.commit()
    finally:
        con.close()


def certify_through(year, month, note=None):
    """Certify every loaded financial period through the supplied year-month."""
    if month < 1 or month > 12:
        raise ValueError("month must be between 1 and 12")
    now = _now()
    con = connect()
    try:
        periods = con.execute("""
            SELECT DISTINCT year, month
            FROM fact_financial
            WHERE year < ? OR (year = ? AND month <= ?)
        """, (year, year, month)).fetchall()
        for period_year, period_month in periods:
            con.execute("""
                INSERT INTO reporting_period_status
                  (year, month, status, certified_at, note, updated_at)
                VALUES (?,?,'certified_actual',?,?,?)
                ON CONFLICT(year, month) DO UPDATE SET
                  status=excluded.status,
                  certified_at=CASE
                    WHEN reporting_period_status.status = 'certified_actual'
                    THEN reporting_period_status.certified_at
                    ELSE excluded.certified_at
                  END,
                  note=excluded.note,
                  updated_at=excluded.updated_at
            """, (period_year, period_month, now, note, now))
        con.commit()
        return len(periods)
    finally:
        con.close()

# --- STR star reports -------------------------------------------------------
MARKET_METRIC_COLS = [
    "occupancy", "occupancy_change_pct",
    "compset_occupancy", "compset_occupancy_change_pct",
    "occupancy_index", "occupancy_index_change_pct", "occupancy_rank",
    "adr", "adr_change_pct", "compset_adr", "compset_adr_change_pct",
    "adr_index", "adr_index_change_pct", "adr_rank",
    "revpar", "revpar_change_pct", "compset_revpar", "compset_revpar_change_pct",
    "revpar_index", "revpar_index_change_pct", "revpar_rank",
]

def upsert_market(rows, crosswalk):
    """Upsert STR rows. crosswalk maps str_number -> ProfitSword site_tag.
    Returns (stored_count, skipped) where skipped lists unmapped properties."""
    con = connect(); now = _now(); n = 0; skipped = {}
    try:
        for r in rows:
            str_number = str(r["str_number"])
            hid = ensure_hotel_str(con, str_number, crosswalk.get(str_number))
            if hid is None:
                skipped[str_number] = r.get("hotel_name", "")
                continue
            metric_values = [r.get(c) for c in MARKET_METRIC_COLS]
            assignments = ", ".join(
                f"{c}=excluded.{c}" for c in MARKET_METRIC_COLS)
            con.execute(f"""
                INSERT INTO fact_market
                  (hotel_id, str_number, grain, year, month,
                   period_start, period_end, {", ".join(MARKET_METRIC_COLS)},
                   source, loaded_at)
                VALUES ({",".join("?" * (7 + len(MARKET_METRIC_COLS) + 2))})
                ON CONFLICT(str_number, grain, period_start, period_end)
                DO UPDATE SET hotel_id=excluded.hotel_id, year=excluded.year,
                  month=excluded.month, {assignments},
                  source=excluded.source, loaded_at=excluded.loaded_at
            """, (hid, str_number, r["grain"], r["year"], r["month"],
                  r["period_start"], r["period_end"], *metric_values,
                  "str_star_report", now))
            n += 1
        con.commit()
        return n, skipped
    finally:
        con.close()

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


def logged_pull_endpoints(source):
    """Return successful audited endpoints for incremental file ingestion."""
    con = connect()
    try:
        return {
            row[0] for row in con.execute(
                "SELECT DISTINCT endpoint FROM raw_pull WHERE source=?",
                (source,),
            ).fetchall()
        }
    finally:
        con.close()


def start_refresh_run(as_of_date, step_names):
    now = _now()
    con = connect()
    try:
        cursor = con.execute("""
            INSERT INTO refresh_run
              (as_of_date, requested_steps_json, status, started_at)
            VALUES (?, ?, 'running', ?)
        """, (as_of_date, json.dumps(list(step_names)), now))
        con.commit()
        return cursor.lastrowid
    finally:
        con.close()


def start_refresh_step(run_id, step_name):
    con = connect()
    try:
        con.execute("""
            INSERT INTO refresh_step (run_id, step_name, status, started_at)
            VALUES (?, ?, 'running', ?)
        """, (run_id, step_name, _now()))
        con.commit()
    finally:
        con.close()


def finish_refresh_step(run_id, step_name, status, result_count=None,
                        error_message=None):
    if status not in ("succeeded", "failed"):
        raise ValueError("Refresh step status must be succeeded or failed")
    con = connect()
    try:
        con.execute("""
            UPDATE refresh_step
            SET status=?, finished_at=?, result_count=?, error_message=?
            WHERE run_id=? AND step_name=?
        """, (status, _now(), result_count, error_message, run_id, step_name))
        con.commit()
    finally:
        con.close()


def finish_refresh_run(run_id, status, error_summary=None):
    if status not in ("succeeded", "failed"):
        raise ValueError("Refresh run status must be succeeded or failed")
    con = connect()
    try:
        con.execute("""
            UPDATE refresh_run
            SET status=?, finished_at=?, error_summary=?
            WHERE run_id=?
        """, (status, _now(), error_summary, run_id))
        con.commit()
    finally:
        con.close()


def refresh_runs(limit=10):
    """Return newest durable refresh outcomes with their source steps."""
    limit = max(1, min(int(limit), 100))
    con = connect()
    con.row_factory = sqlite3.Row
    try:
        runs = [dict(row) for row in con.execute("""
            SELECT run_id, as_of_date, requested_steps_json, status,
                   started_at, finished_at, error_summary
            FROM refresh_run
            ORDER BY run_id DESC
            LIMIT ?
        """, (limit,)).fetchall()]
        for run in runs:
            run["requested_steps"] = json.loads(run.pop("requested_steps_json"))
            run["steps"] = [dict(row) for row in con.execute("""
                SELECT step_name, status, started_at, finished_at,
                       result_count, error_message
                FROM refresh_step
                WHERE run_id=?
                ORDER BY started_at, step_name
            """, (run["run_id"],)).fetchall()]
        return runs
    finally:
        con.close()

def counts():
    con = connect(); out = {}
    for t in ("dim_hotel","dim_employee","reporting_period_status",
              "forecast_freshness",
              "fact_financial","fact_guest_score","fact_sales_pace",
              "fact_room_daily",
              "sales_pace_load",
              "fact_labor","fact_revenue","fact_cleans","fact_market",
              "raw_pull", "refresh_run", "refresh_step"):
        out[t] = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    con.close(); return out
