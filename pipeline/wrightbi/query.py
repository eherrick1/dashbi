"""Read-only query layer over the normalized Wright.BI store."""
import datetime
import sqlite3
from pathlib import Path

from . import storage


VIEWS_SQL = Path(__file__).with_name("views.sql")


CPOR_FAVORITES = {
    "TOTRMEX": (1, "Total rooms expense"),
    "TOTRMPY": (2, "Rooms payroll"),
    "TOTRMLB": (3, "Rooms labor"),
    "TOTRMOE": (4, "Rooms other expenses"),
    "I00052": (5, "Cleaning supplies"),
    "I00065": (6, "Guest supplies"),
    "I00067": (7, "Laundry and dry cleaning"),
    "I00069": (8, "Linen"),
    "I00070": (9, "Operating supplies"),
}


def create_views():
    """Create or replace the scorecard views from the versioned SQL definition."""
    con = storage.connect()
    try:
        con.executescript(VIEWS_SQL.read_text(encoding="utf-8"))
        con.commit()
    finally:
        con.close()


def scorecard(year, month, hotel_id=None):
    """Return scorecard rows for one period, optionally filtered to one hotel."""
    sql = "SELECT * FROM vw_scorecard WHERE year = ? AND month = ?"
    params = [year, month]
    if hotel_id is not None:
        sql += " AND hotel_id = ?"
        params.append(hotel_id)
    sql += " ORDER BY hotel_name, hotel_id"

    con = storage.connect(read_only=True)
    con.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in con.execute(sql, params).fetchall()]
    finally:
        con.close()


def scorecard_history(year, hotel_id=None):
    """Return every scorecard month in a year for portfolio trend views."""
    sql = "SELECT * FROM vw_scorecard WHERE year = ?"
    params = [year]
    if hotel_id is not None:
        sql += " AND hotel_id = ?"
        params.append(hotel_id)
    sql += " ORDER BY month, hotel_name, hotel_id"

    con = storage.connect(read_only=True)
    con.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in con.execute(sql, params).fetchall()]
    finally:
        con.close()


def _agg_sum(rows, key):
    """Sum non-null monthly values; None when the whole range is empty."""
    values = [row[key] for row in rows if row[key] is not None]
    return sum(values) if values else None


def _agg_avg(rows, key):
    """Period-average of a non-additive metric (index / guest score) over months
    that reported it. None when nothing in the range reported."""
    values = [row[key] for row in rows if row[key] is not None]
    return sum(values) / len(values) if values else None


def _div0(numerator, denominator):
    """Match the SQL COALESCE(num / NULLIF(den, 0), 0) contract."""
    if numerator is None or denominator in (None, 0):
        return 0.0
    return numerator / denominator


def _ge(value, threshold):
    """Score flag: 1 when the value clears the threshold, else 0 (null -> 0)."""
    return 1 if (value is not None and value >= threshold) else 0


def scorecard_range(year, start_month, end_month, hotel_id=None):
    """Aggregate the per-month scorecard across a month range and re-score it.

    Dollar and room components are summed across the months; ratios, margins, and
    CPORs are recomputed from those sums (weighted, not averaged); the non-additive
    market/guest metrics (RevPAR index, ITR, Stay) are period-averaged. The 0-11
    score is then re-derived with the exact same thresholds as vw_scorecard, so a
    single-month range is identical to the single-month scorecard endpoint.
    """
    if end_month < start_month:
        raise ValueError("end_month must be on or after start_month")
    if start_month == end_month:
        return scorecard(year, start_month, hotel_id)

    sql = "SELECT * FROM vw_scorecard WHERE year = ? AND month BETWEEN ? AND ?"
    params = [year, start_month, end_month]
    if hotel_id is not None:
        sql += " AND hotel_id = ?"
        params.append(hotel_id)

    con = storage.connect(read_only=True)
    con.row_factory = sqlite3.Row
    try:
        month_rows = [dict(row) for row in con.execute(sql, params).fetchall()]
    finally:
        con.close()

    by_hotel = {}
    for row in month_rows:
        by_hotel.setdefault(row["hotel_id"], []).append(row)

    aggregated = [
        _aggregate_hotel_range(rows, year, start_month, end_month)
        for rows in by_hotel.values()
    ]
    aggregated.sort(key=lambda row: (row["hotel_name"] or "", row["hotel_id"]))
    return aggregated


def _aggregate_hotel_range(rows, year, start_month, end_month):
    """Roll one hotel's months into a single re-scored scorecard row."""
    first = rows[0]

    # A prior-year comparison is only meaningful when every month in the range
    # has one. Summing the months that do against a full-range current would
    # compare, say, three months of this year with one of last, inflating both
    # the index and the point it scores. Partial coverage drops last year
    # entirely instead, which reads as "no comparison" rather than a good one.
    full_last_year = all(row["has_last_year"] for row in rows)

    def _agg_last_year(key):
        return _agg_sum(rows, key) if full_last_year else None

    # --- summed dollar / room components (basis-resolved current per month) ---
    cr = _agg_sum(rows, "current_revenue")
    br = _agg_sum(rows, "budget_revenue")
    lyr = _agg_last_year("last_year_revenue")
    cg = _agg_sum(rows, "current_gop")
    bg = _agg_sum(rows, "budget_gop")
    lyg = _agg_last_year("last_year_gop")
    cre = _agg_sum(rows, "current_rooms_expense")
    bre = _agg_sum(rows, "budget_rooms_expense")
    lyre = _agg_last_year("last_year_rooms_expense")
    crl = _agg_sum(rows, "current_rooms_labor")
    brl = _agg_sum(rows, "budget_rooms_labor")
    lyrl = _agg_last_year("last_year_rooms_labor")
    cor = _agg_sum(rows, "current_occupied_rooms")
    bor = _agg_sum(rows, "budget_occupied_rooms")
    lyor = _agg_last_year("last_year_occupied_rooms")

    # --- margins & CPORs recomputed from the sums (weighted) ---
    current_gop_margin = _div0(cg, cr)
    budget_gop_margin = _div0(bg, br)
    last_year_gop_margin = _div0(lyg, lyr)
    current_rooms_cpor = _div0(cre, cor)
    budget_rooms_cpor = _div0(bre, bor)
    last_year_rooms_cpor = _div0(lyre, lyor)
    current_rooms_labor_cpor = _div0(crl, cor)
    budget_rooms_labor_cpor = _div0(brl, bor)
    last_year_rooms_labor_cpor = _div0(lyrl, lyor)

    # --- indices & variances ---
    revenue_vs_budget_index = _div0(cr, br)
    revenue_vs_last_year_index = _div0(cr, lyr)
    gop_margin_vs_budget_index = _div0(current_gop_margin, budget_gop_margin)
    gop_margin_vs_last_year_index = _div0(current_gop_margin, last_year_gop_margin)
    revenue_variance = (cr or 0) - (br or 0)
    gop_variance = (cg or 0) - (bg or 0)

    # gop efficiency / flow-through: same CASE logic as vw_scorecard_metrics.
    # Only gop_efficiency carries the 100 dollar deadband. flow_through is a
    # plain COALESCE(delta / NULLIF(delta, 0), 0) in the view, so zeroing it
    # under the deadband would disagree for a small but non-zero variance.
    rev_delta = (cr or 0) - (br or 0)
    gop_delta = (cg or 0) - (bg or 0)
    flow_through = _div0(gop_delta, rev_delta)
    if abs(rev_delta) < 100:
        gop_efficiency = None
    elif rev_delta > 0:
        gop_efficiency = gop_delta / rev_delta
    else:
        gop_efficiency = 1 - (gop_delta / rev_delta)

    # rooms labor CPOR indices (NULL when budget CPOR is zero, matching the view)
    rooms_labor_cpor_vs_budget_index = (
        None if budget_rooms_labor_cpor == 0
        else (None if current_rooms_labor_cpor == 0
              else budget_rooms_labor_cpor / current_rooms_labor_cpor)
    )
    rooms_labor_cpor_vs_last_year_index = (
        None if last_year_rooms_labor_cpor == 0
        else (None if current_rooms_labor_cpor == 0
              else last_year_rooms_labor_cpor / current_rooms_labor_cpor)
    )

    # --- non-additive metrics: period-average over reporting months ---
    revpar_index = _agg_avg(rows, "revpar_index")
    revpar_index_change = _agg_avg(rows, "revpar_index_change")
    intent = _agg_avg(rows, "intent_to_recommend_score")
    intent_benchmark = _agg_avg(rows, "intent_to_recommend_benchmark")
    stay = _agg_avg(rows, "stay_score")
    stay_benchmark = _agg_avg(rows, "stay_score_benchmark")

    # --- score flags (identical thresholds to vw_scorecard) ---
    score_revenue_vs_budget = _ge(revenue_vs_budget_index, 1)
    score_revenue_vs_last_year = _ge(revenue_vs_last_year_index, 1)
    score_gop_vs_budget = _ge(gop_margin_vs_budget_index, 1)
    score_gop_vs_last_year = _ge(gop_margin_vs_last_year_index, 1)
    score_labor_vs_budget = _ge(rooms_labor_cpor_vs_budget_index, 0.001)
    score_labor_vs_last_year = _ge(rooms_labor_cpor_vs_last_year_index, 0.001)
    score_gop_efficiency = _ge(gop_efficiency, 0.5)
    score_revpar_index = _ge(revpar_index, 100)
    score_revpar_change = _ge(revpar_index_change, 0.001)
    score_intent_to_recommend = _ge(intent, 70)
    score_stay = _ge(stay, 80)

    financial_score = (
        score_revenue_vs_budget + score_revenue_vs_last_year
        + score_gop_vs_budget + score_gop_vs_last_year
        + score_labor_vs_budget + score_labor_vs_last_year + score_gop_efficiency
    )
    overall_score = (
        financial_score + score_revpar_index + score_revpar_change
        + score_intent_to_recommend + score_stay
    )

    bases = {row["data_basis"] for row in rows}
    data_basis = "actual" if bases == {"actual"} else (
        "mixed" if "actual" in bases else "forecast")

    return {
        "hotel_id": first["hotel_id"],
        "hotel_name": first["hotel_name"],
        "site_tag": first["site_tag"],
        "year": year,
        "month": end_month,
        "start_month": start_month,
        "end_month": end_month,
        "data_basis": data_basis,
        "period_status": None,
        "certified_at": None,
        "status_note": None,
        "has_last_year": 1 if full_last_year else 0,
        "current_revenue": cr, "budget_revenue": br, "last_year_revenue": lyr,
        "current_gop": cg, "budget_gop": bg, "last_year_gop": lyg,
        "current_rooms_expense": cre, "budget_rooms_expense": bre,
        "last_year_rooms_expense": lyre,
        "current_rooms_labor": crl, "budget_rooms_labor": brl,
        "last_year_rooms_labor": lyrl,
        "current_occupied_rooms": cor, "budget_occupied_rooms": bor,
        "last_year_occupied_rooms": lyor,
        "current_gop_margin": current_gop_margin,
        "budget_gop_margin": budget_gop_margin,
        "last_year_gop_margin": last_year_gop_margin,
        "current_rooms_cpor": current_rooms_cpor,
        "budget_rooms_cpor": budget_rooms_cpor,
        "last_year_rooms_cpor": last_year_rooms_cpor,
        "current_rooms_labor_cpor": current_rooms_labor_cpor,
        "budget_rooms_labor_cpor": budget_rooms_labor_cpor,
        "last_year_rooms_labor_cpor": last_year_rooms_labor_cpor,
        "revenue_variance": revenue_variance,
        "gop_variance": gop_variance,
        "revenue_vs_budget_index": revenue_vs_budget_index,
        "revenue_vs_last_year_index": revenue_vs_last_year_index,
        "gop_margin_vs_budget_index": gop_margin_vs_budget_index,
        "gop_margin_vs_last_year_index": gop_margin_vs_last_year_index,
        "flow_through": flow_through,
        "gop_efficiency": gop_efficiency,
        "rooms_cpor_vs_budget_index": _div0(budget_rooms_cpor, current_rooms_cpor),
        "rooms_cpor_vs_last_year_index": _div0(last_year_rooms_cpor, current_rooms_cpor),
        "rooms_cpor_vs_budget_amount": budget_rooms_cpor - current_rooms_cpor,
        "rooms_cpor_vs_last_year_amount": last_year_rooms_cpor - current_rooms_cpor,
        "rooms_labor_cpor_vs_budget_index": rooms_labor_cpor_vs_budget_index,
        "rooms_labor_cpor_vs_last_year_index": rooms_labor_cpor_vs_last_year_index,
        "rooms_labor_cpor_vs_budget_amount": budget_rooms_labor_cpor - current_rooms_labor_cpor,
        "rooms_labor_cpor_vs_last_year_amount": last_year_rooms_labor_cpor - current_rooms_labor_cpor,
        "revpar_index": revpar_index,
        "revpar_index_change": revpar_index_change,
        "intent_to_recommend_score": intent,
        "intent_to_recommend_benchmark": intent_benchmark,
        "stay_score": stay,
        "stay_score_benchmark": stay_benchmark,
        "score_revenue_vs_budget": score_revenue_vs_budget,
        "score_revenue_vs_last_year": score_revenue_vs_last_year,
        "score_gop_vs_budget": score_gop_vs_budget,
        "score_gop_vs_last_year": score_gop_vs_last_year,
        "score_labor_vs_budget": score_labor_vs_budget,
        "score_labor_vs_last_year": score_labor_vs_last_year,
        "score_gop_efficiency": score_gop_efficiency,
        "score_revpar_index": score_revpar_index,
        "score_revpar_change": score_revpar_change,
        "score_intent_to_recommend": score_intent_to_recommend,
        "score_stay": score_stay,
        "financial_score": financial_score,
        "overall_score": overall_score,
        "financial_score_possible": 7,
        "overall_score_possible": 11,
    }


def _ratio(numerator, denominator):
    if numerator is None or denominator in (None, 0):
        return None
    return numerator / denominator


def _difference(current, comparison):
    if current is None or comparison is None:
        return None
    return current - comparison


def _has_column(con, table, column):
    return any(row[1] == column for row in con.execute(f"PRAGMA table_info({table})"))


def daily_pulse(start, end, hotel_id=None):
    """Return active hotel-day room results versus forecast and budget."""
    con = storage.connect(read_only=True)
    try:
        con.row_factory = sqlite3.Row
        # The served artifact is downloaded read-only and never migrated here,
        # so a snapshot published before out-of-order collection has no column
        # yet. Select NULL for it instead of failing the whole daily view:
        # callers already read NULL as "not loaded", not as zero rooms out.
        out_of_order = (
            "d.out_of_order_rooms"
            if _has_column(con, "fact_room_daily", "out_of_order_rooms") else "NULL"
        )
        sql = f"""
        SELECT h.hotel_id, h.name AS hotel_name,
               h.profitsword_site_tag AS site_tag, d.date,
               MAX(CASE WHEN d.scenario = 'actual'
                   THEN d.available_rooms END) AS actual_available_rooms,
               MAX(CASE WHEN d.scenario = 'budget'
                   THEN d.available_rooms END) AS budget_available_rooms,
               MAX(CASE WHEN d.scenario = 'forecast'
                   THEN d.available_rooms END) AS forecast_available_rooms,
               MAX(CASE WHEN d.scenario = 'actual'
                   THEN d.occupied_rooms END) AS actual_occupied_rooms,
               MAX(CASE WHEN d.scenario = 'budget'
                   THEN d.occupied_rooms END) AS budget_occupied_rooms,
               MAX(CASE WHEN d.scenario = 'forecast'
                   THEN d.occupied_rooms END) AS forecast_occupied_rooms,
               MAX(CASE WHEN d.scenario = 'actual'
                   THEN {out_of_order} END) AS actual_out_of_order_rooms,
               MAX(CASE WHEN d.scenario = 'actual'
                   THEN d.rooms_revenue END) AS actual_rooms_revenue,
               MAX(CASE WHEN d.scenario = 'budget'
                   THEN d.rooms_revenue END) AS budget_rooms_revenue,
               MAX(CASE WHEN d.scenario = 'forecast'
                   THEN d.rooms_revenue END) AS forecast_rooms_revenue,
               MAX(CASE WHEN d.scenario = 'actual'
                   THEN d.source_as_of END) AS actual_source_as_of,
               MAX(CASE WHEN d.scenario = 'budget'
                   THEN d.source_as_of END) AS budget_source_as_of,
               MAX(CASE WHEN d.scenario = 'forecast'
                   THEN d.source_as_of END) AS forecast_source_as_of
        FROM fact_room_daily AS d
        JOIN dim_hotel AS h ON h.hotel_id = d.hotel_id
        WHERE h.is_active = 1 AND d.date BETWEEN ? AND ?
        """
        params = [start, end]
        if hotel_id is not None:
            sql += " AND h.hotel_id = ?"
            params.append(hotel_id)
        sql += """
            GROUP BY h.hotel_id, h.name, h.profitsword_site_tag, d.date
            ORDER BY d.date, h.name, h.hotel_id
        """

        rows = []
        for source in con.execute(sql, params).fetchall():
            row = dict(source)
            for scenario in ("actual", "budget", "forecast"):
                occupied = row[f"{scenario}_occupied_rooms"]
                available = row[f"{scenario}_available_rooms"]
                revenue = row[f"{scenario}_rooms_revenue"]
                row[f"{scenario}_occupancy"] = _ratio(occupied, available)
                row[f"{scenario}_adr"] = _ratio(revenue, occupied)
                row[f"{scenario}_revpar"] = _ratio(revenue, available)
            for metric in (
                "available_rooms", "occupied_rooms", "rooms_revenue",
                "occupancy", "adr", "revpar",
            ):
                actual = row[f"actual_{metric}"]
                row[f"{metric}_vs_forecast"] = _difference(
                    actual, row[f"forecast_{metric}"]
                )
                row[f"{metric}_vs_budget"] = _difference(
                    actual, row[f"budget_{metric}"]
                )
            # ProfitSword posts out-of-order rooms as its own daily statistic
            # and leaves available_rooms at full inventory, so sellable rooms
            # net the two. Actual only: budgets do not plan rooms out of order,
            # and the forecast dataset returns negative I00636 values on forward
            # nights (observed -24 to -38 at site 054), so it is an adjustment
            # line there rather than an inventory count. A negative count is
            # therefore rejected outright: it would inflate sellable rooms above
            # physical inventory. NULL means the night predates collection.
            out_of_order = row["actual_out_of_order_rooms"]
            if out_of_order is not None and out_of_order < 0:
                out_of_order = row["actual_out_of_order_rooms"] = None
            sellable = _difference(row["actual_available_rooms"], out_of_order)
            row["actual_sellable_rooms"] = sellable
            row["actual_sellable_occupancy"] = _ratio(
                row["actual_occupied_rooms"],
                sellable if sellable and sellable > 0 else None,
            )
            rows.append(row)
        return rows
    finally:
        con.close()


def _latest_complete_night():
    """Newest night where more than half of active hotels posted an actual.

    Returns None when no night clears the bar, so the caller can fall back to
    the plain newest night rather than showing nothing at all.
    """
    con = storage.connect(read_only=True)
    try:
        row = con.execute("""
            SELECT d.date
            FROM fact_room_daily AS d
            JOIN dim_hotel AS h ON h.hotel_id = d.hotel_id
            WHERE h.is_active = 1 AND d.scenario = 'actual'
              AND d.occupied_rooms IS NOT NULL
            GROUP BY d.date
            HAVING COUNT(DISTINCT d.hotel_id) * 2 >
                   (SELECT COUNT(*) FROM dim_hotel WHERE is_active = 1)
            ORDER BY d.date DESC
            LIMIT 1
        """).fetchone()
        return row[0] if row and row[0] else None
    finally:
        con.close()


def latest_daily_date(hotel_id=None):
    """Return the most recent operating night present in fact_room_daily for
    active hotels, or None when no daily rows are loaded. The daily view uses
    this so it always opens on the freshest available night instead of a
    hard-coded 'yesterday' that the feed may not have reached yet.

    Actuals only. Forecast rows run forward past today so the drill-down
    calendar can show rooms still to be sold, and budget is loaded for the whole
    year; an unfiltered MAX would anchor the view on a future night where every
    hotel reads as incomplete.

    Portfolio-wide, this holds at the newest night a majority of active hotels
    have posted. A refresh works through hotels one at a time, so during the
    morning run the first hotel to land would otherwise drag the whole view onto
    a night nobody else has. Filtering to a single hotel takes that hotel's own
    newest night, since there is no quorum to wait for.
    """
    if hotel_id is None:
        complete = _latest_complete_night()
        if complete:
            return complete
    sql = """
        SELECT MAX(d.date)
        FROM fact_room_daily AS d
        JOIN dim_hotel AS h ON h.hotel_id = d.hotel_id
        WHERE h.is_active = 1 AND d.scenario = 'actual'
          AND d.occupied_rooms IS NOT NULL
    """
    params = []
    if hotel_id is not None:
        sql += " AND h.hotel_id = ?"
        params.append(hotel_id)
    con = storage.connect(read_only=True)
    try:
        row = con.execute(sql, params).fetchone()
        return row[0] if row and row[0] else None
    finally:
        con.close()


def latest_night_coverage():
    """How many active hotels have posted an actual for the newest loaded night.

    A refresh that dies partway leaves one hotel ahead of the rest, which is
    enough to drag the daily view onto a night nobody else has. Callers use this
    to say so out loud rather than presenting partial data as complete.
    """
    con = storage.connect(read_only=True)
    try:
        active = con.execute(
            "SELECT COUNT(*) FROM dim_hotel WHERE is_active = 1"
        ).fetchone()[0]
        latest = con.execute("""
            SELECT MAX(d.date)
            FROM fact_room_daily AS d
            JOIN dim_hotel AS h ON h.hotel_id = d.hotel_id
            WHERE h.is_active = 1 AND d.scenario = 'actual'
        """).fetchone()[0]
        if not latest:
            return {"date": None, "posted": 0, "active": active, "complete": False}
        posted = con.execute("""
            SELECT COUNT(DISTINCT d.hotel_id)
            FROM fact_room_daily AS d
            JOIN dim_hotel AS h ON h.hotel_id = d.hotel_id
            WHERE h.is_active = 1 AND d.scenario = 'actual' AND d.date = ?
        """, (latest,)).fetchone()[0]
        return {
            "date": latest, "posted": posted, "active": active,
            # A clear majority means the feed landed; a stray hotel or two
            # running ahead does not.
            "complete": active > 0 and posted * 2 > active,
        }
    finally:
        con.close()


def hotels():
    """Return hotels available to scorecard consumers."""
    con = storage.connect(read_only=True)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("""
            SELECT hotel_id, name AS hotel_name,
                   profitsword_site_tag AS site_tag,
                   he_location_id, brand, region, is_active
            FROM dim_hotel
            WHERE is_active = 1
            ORDER BY name, hotel_id
        """).fetchall()
        return [dict(row) for row in rows]
    finally:
        con.close()


def cpor_items(year=None):
    """Return amount-bearing ProfitSword items available for CPOR analysis."""
    sql = """
        SELECT f.item_tag, MIN(f.description) AS description,
               COUNT(DISTINCT f.hotel_id) AS hotel_count,
               COUNT(*) AS row_count
        FROM fact_financial AS f
        JOIN dim_hotel AS h ON h.hotel_id = f.hotel_id
        WHERE h.is_active = 1 AND f.amt IS NOT NULL
    """
    params = []
    if year is not None:
        sql += " AND f.year = ?"
        params.append(year)
    sql += " GROUP BY f.item_tag ORDER BY description, f.item_tag"

    con = storage.connect(read_only=True)
    con.row_factory = sqlite3.Row
    try:
        items = []
        for source in con.execute(sql, params).fetchall():
            row = dict(source)
            favorite = CPOR_FAVORITES.get(row["item_tag"].upper())
            row["is_total"] = row["item_tag"].upper().startswith("TOT")
            row["is_favorite"] = favorite is not None
            row["favorite_order"] = favorite[0] if favorite else None
            row["display_name"] = favorite[1] if favorite else row["description"]
            items.append(row)
        return sorted(
            items,
            key=lambda item: (
                0 if item["is_favorite"] else 1,
                item["favorite_order"] or 9999,
                (item["description"] or "").casefold(),
                item["item_tag"],
            ),
        )
    finally:
        con.close()


def cpor(year, start_month, end_month, item_tags, hotel_id=None):
    """Return weighted CPOR for selected items over a contiguous month range."""
    tags = list(dict.fromkeys(
        str(tag).strip().upper() for tag in item_tags if str(tag).strip()
    ))
    if not tags:
        raise ValueError("At least one item_tag is required")
    if len(tags) > 1 and any(tag.startswith("TOT") for tag in tags):
        raise ValueError(
            "Total items cannot be combined with other items because that can double count costs"
        )

    con = storage.connect(read_only=True)
    con.row_factory = sqlite3.Row
    try:
        placeholders = ", ".join("?" for _ in tags)
        known = {
            row["item_tag"].upper(): dict(row)
            for row in con.execute(f"""
                SELECT f.item_tag, MIN(f.description) AS description
                FROM fact_financial AS f
                JOIN dim_hotel AS h ON h.hotel_id = f.hotel_id
                WHERE h.is_active = 1 AND f.amt IS NOT NULL
                  AND UPPER(f.item_tag) IN ({placeholders})
                GROUP BY f.item_tag
            """, tags).fetchall()
        }
        unknown = [tag for tag in tags if tag not in known]
        if unknown:
            raise ValueError(f"Unknown amount-bearing item_tag: {', '.join(unknown)}")

        hotel_clause = ""
        hotel_params = []
        if hotel_id is not None:
            hotel_clause = " AND h.hotel_id = ?"
            hotel_params.append(hotel_id)

        sql = f"""
            WITH selected_hotels AS (
                SELECT h.hotel_id, h.name AS hotel_name,
                       h.profitsword_site_tag AS site_tag
                FROM dim_hotel AS h
                WHERE h.is_active = 1{hotel_clause}
            ),
            selected_periods AS (
                SELECT year, month, data_basis
                FROM vw_reporting_periods
                WHERE year = ? AND month BETWEEN ? AND ?
            ),
            costs AS (
                SELECT f.hotel_id,
                       SUM(CASE WHEN f.scenario = p.data_basis THEN f.amt END)
                           AS current_cost,
                       SUM(CASE WHEN f.scenario = 'budget' THEN f.amt END)
                           AS budget_cost,
                       COUNT(CASE WHEN f.scenario = p.data_basis THEN 1 END)
                           AS current_cost_row_count,
                       COUNT(CASE WHEN f.scenario = 'budget' THEN 1 END)
                           AS budget_cost_row_count
                FROM fact_financial AS f
                JOIN selected_hotels AS h ON h.hotel_id = f.hotel_id
                JOIN selected_periods AS p
                  ON p.year = f.year AND p.month = f.month
                WHERE UPPER(f.item_tag) IN ({placeholders}) AND f.amt IS NOT NULL
                GROUP BY f.hotel_id
            ),
            rooms AS (
                SELECT f.hotel_id,
                       SUM(CASE WHEN f.scenario = p.data_basis THEN f.stat END)
                           AS current_rooms,
                       SUM(CASE WHEN f.scenario = 'budget' THEN f.stat END)
                           AS budget_rooms,
                       COUNT(CASE WHEN f.scenario = p.data_basis THEN 1 END)
                           AS current_room_month_count,
                       COUNT(CASE WHEN f.scenario = 'budget' THEN 1 END)
                           AS budget_room_month_count
                FROM fact_financial AS f
                JOIN selected_hotels AS h ON h.hotel_id = f.hotel_id
                JOIN selected_periods AS p
                  ON p.year = f.year AND p.month = f.month
                WHERE UPPER(f.item_tag) = 'RF0001' AND f.stat IS NOT NULL
                GROUP BY f.hotel_id
            ),
            prior_costs AS (
                SELECT f.hotel_id, SUM(f.amt) AS prior_year_cost,
                       COUNT(*) AS prior_cost_row_count
                FROM fact_financial AS f
                JOIN selected_hotels AS h ON h.hotel_id = f.hotel_id
                WHERE f.year = ? AND f.month BETWEEN ? AND ?
                  AND f.scenario = 'actual'
                  AND UPPER(f.item_tag) IN ({placeholders}) AND f.amt IS NOT NULL
                GROUP BY f.hotel_id
            ),
            prior_rooms AS (
                SELECT f.hotel_id, SUM(f.stat) AS prior_year_rooms,
                       COUNT(*) AS prior_room_month_count
                FROM fact_financial AS f
                JOIN selected_hotels AS h ON h.hotel_id = f.hotel_id
                WHERE f.year = ? AND f.month BETWEEN ? AND ?
                  AND f.scenario = 'actual'
                  AND UPPER(f.item_tag) = 'RF0001' AND f.stat IS NOT NULL
                GROUP BY f.hotel_id
            )
            SELECT h.hotel_id, h.hotel_name, h.site_tag,
                   c.current_cost, c.budget_cost,
                   c.current_cost_row_count, c.budget_cost_row_count,
                   r.current_rooms, r.budget_rooms,
                   r.current_room_month_count, r.budget_room_month_count,
                   pc.prior_year_cost, pc.prior_cost_row_count,
                   pr.prior_year_rooms,
                   pr.prior_room_month_count
            FROM selected_hotels AS h
            LEFT JOIN costs AS c ON c.hotel_id = h.hotel_id
            LEFT JOIN rooms AS r ON r.hotel_id = h.hotel_id
            LEFT JOIN prior_costs AS pc ON pc.hotel_id = h.hotel_id
            LEFT JOIN prior_rooms AS pr ON pr.hotel_id = h.hotel_id
            ORDER BY h.hotel_name, h.hotel_id
        """
        params = [
            *hotel_params, year, start_month, end_month, *tags,
            year - 1, start_month, end_month, *tags,
            year - 1, start_month, end_month,
        ]
        month_count = end_month - start_month + 1
        rows = []
        for source in con.execute(sql, params).fetchall():
            row = dict(source)
            expected_cost_rows = month_count * len(tags)
            row["current_complete"] = (
                row["current_cost_row_count"] == expected_cost_rows
                and row["current_room_month_count"] == month_count
            )
            row["budget_complete"] = (
                row["budget_cost_row_count"] == expected_cost_rows
                and row["budget_room_month_count"] == month_count
            )
            row["prior_year_complete"] = (
                row["prior_cost_row_count"] == expected_cost_rows
                and row["prior_room_month_count"] == month_count
            )
            current_cost = row["current_cost"] if row["current_complete"] else None
            budget_cost = row["budget_cost"] if row["budget_complete"] else None
            prior_cost = (
                row["prior_year_cost"] if row["prior_year_complete"] else None
            )
            current_rooms = row["current_rooms"] if row["current_complete"] else None
            budget_rooms = row["budget_rooms"] if row["budget_complete"] else None
            prior_rooms = (
                row["prior_year_rooms"] if row["prior_year_complete"] else None
            )
            row["current_cost"] = current_cost
            row["budget_cost"] = budget_cost
            row["prior_year_cost"] = prior_cost
            row["current_rooms"] = current_rooms
            row["budget_rooms"] = budget_rooms
            row["prior_year_rooms"] = prior_rooms
            row["current_cpor"] = (
                current_cost / current_rooms
                if current_cost is not None and current_rooms not in (None, 0) else None
            )
            row["budget_cpor"] = (
                budget_cost / budget_rooms
                if budget_cost is not None and budget_rooms not in (None, 0) else None
            )
            row["prior_year_cpor"] = (
                prior_cost / prior_rooms
                if prior_cost is not None and prior_rooms not in (None, 0) else None
            )
            row["cost_variance"] = (
                current_cost - budget_cost
                if current_cost is not None and budget_cost is not None else None
            )
            row["cpor_variance"] = (
                row["current_cpor"] - row["budget_cpor"]
                if row["current_cpor"] is not None and row["budget_cpor"] is not None
                else None
            )
            row["cpor_variance_percent"] = (
                row["current_cpor"] / row["budget_cpor"] - 1
                if row["current_cpor"] is not None
                and row["budget_cpor"] not in (None, 0) else None
            )
            row["cpor_vs_prior_year"] = (
                row["current_cpor"] - row["prior_year_cpor"]
                if row["current_cpor"] is not None
                and row["prior_year_cpor"] is not None else None
            )
            row["month_count"] = month_count
            row["selected_item_count"] = len(tags)
            rows.append(row)
        return rows
    finally:
        con.close()


def outlook(year, start_month, end_month, hotel_id=None, as_of=None):
    """Return active hotel-month financial outlook rows and freshness signals."""
    as_of_date = as_of or datetime.date.today()
    hotel_clause = ""
    params = [year, start_month, end_month]
    if hotel_id is not None:
        hotel_clause = " AND f.hotel_id = ?"
        params.append(hotel_id)
    params.extend([year, start_month, end_month])
    sql = f"""
        WITH core AS (
            SELECT f.hotel_id, h.name AS hotel_name,
                   h.profitsword_site_tag AS site_tag,
                   f.year, f.month,
                   SUM(CASE WHEN LOWER(f.scenario) = 'actual'
                       AND UPPER(f.item_tag) = 'TOTOPRV' THEN f.amt END
                   ) AS actual_revenue,
                   SUM(CASE WHEN LOWER(f.scenario) = 'budget'
                       AND UPPER(f.item_tag) = 'TOTOPRV' THEN f.amt END
                   ) AS budget_revenue,
                   SUM(CASE WHEN LOWER(f.scenario) = 'forecast'
                       AND UPPER(f.item_tag) = 'TOTOPRV' THEN f.amt END
                   ) AS forecast_revenue,
                   SUM(CASE WHEN LOWER(f.scenario) = 'actual'
                       AND UPPER(f.item_tag) = 'TOTGOP' THEN f.amt END
                   ) AS actual_gop,
                   SUM(CASE WHEN LOWER(f.scenario) = 'budget'
                       AND UPPER(f.item_tag) = 'TOTGOP' THEN f.amt END
                   ) AS budget_gop,
                   SUM(CASE WHEN LOWER(f.scenario) = 'forecast'
                       AND UPPER(f.item_tag) = 'TOTGOP' THEN f.amt END
                   ) AS forecast_gop,
                   SUM(CASE WHEN LOWER(f.scenario) = 'actual'
                       AND UPPER(f.item_tag) = 'TOTRMEX' THEN f.amt END
                   ) AS actual_rooms_expense,
                   SUM(CASE WHEN LOWER(f.scenario) = 'budget'
                       AND UPPER(f.item_tag) = 'TOTRMEX' THEN f.amt END
                   ) AS budget_rooms_expense,
                   SUM(CASE WHEN LOWER(f.scenario) = 'forecast'
                       AND UPPER(f.item_tag) = 'TOTRMEX' THEN f.amt END
                   ) AS forecast_rooms_expense,
                   SUM(CASE WHEN LOWER(f.scenario) = 'actual'
                       AND UPPER(f.item_tag) = 'RF0001' THEN f.stat END
                   ) AS actual_occupied_rooms,
                   SUM(CASE WHEN LOWER(f.scenario) = 'budget'
                       AND UPPER(f.item_tag) = 'RF0001' THEN f.stat END
                   ) AS budget_occupied_rooms,
                   SUM(CASE WHEN LOWER(f.scenario) = 'forecast'
                       AND UPPER(f.item_tag) = 'RF0001' THEN f.stat END
                   ) AS forecast_occupied_rooms
            FROM fact_financial AS f
            JOIN dim_hotel AS h ON h.hotel_id = f.hotel_id
            WHERE h.is_active = 1 AND f.year = ?
              AND f.month BETWEEN ? AND ?{hotel_clause}
              AND UPPER(f.item_tag) IN (
                  'RF0001', 'TOTOPRV', 'TOTGOP', 'TOTRMEX'
              )
            GROUP BY f.hotel_id, h.name, h.profitsword_site_tag,
                     f.year, f.month
        ),
        guest AS (
            SELECT hotel_id, year, month,
                   AVG(CASE WHEN description =
                       'Primary Metric - Intent to Recommend (Property)'
                       THEN score END) AS intent_to_recommend_score,
                   AVG(CASE WHEN description =
                       'Primary Metric - Intent to Recommend (Property)'
                       THEN benchmark_score END) AS intent_to_recommend_benchmark,
                   AVG(CASE WHEN description = 'Stay Score'
                       THEN score END) AS stay_score,
                   AVG(CASE WHEN description = 'Stay Score'
                       THEN benchmark_score END) AS stay_score_benchmark
            FROM fact_guest_score
            WHERE year = ? AND month BETWEEN ? AND ?
            GROUP BY hotel_id, year, month
        )
        SELECT c.*, COALESCE(s.status, 'open') AS period_status,
               CASE WHEN s.status = 'certified_actual'
                    THEN 'actual' ELSE 'forecast' END AS data_basis,
               mk.revpar_index,
               mk.revpar_index_change_pct AS revpar_index_change,
               g.intent_to_recommend_score,
               g.intent_to_recommend_benchmark,
               g.stay_score, g.stay_score_benchmark,
               fr.last_seen_at AS forecast_last_seen_at,
               fr.last_changed_at AS forecast_last_changed_at
        FROM core AS c
        LEFT JOIN reporting_period_status AS s
          ON s.year = c.year AND s.month = c.month
        LEFT JOIN guest AS g
          ON g.hotel_id = c.hotel_id AND g.year = c.year AND g.month = c.month
        LEFT JOIN fact_market AS mk
          ON mk.hotel_id = c.hotel_id AND mk.grain = 'month'
         AND mk.year = c.year AND mk.month = c.month
        LEFT JOIN forecast_freshness AS fr
          ON fr.site_tag = c.site_tag AND fr.year = c.year AND fr.month = c.month
        ORDER BY c.hotel_name, c.hotel_id, c.month
    """

    con = storage.connect(read_only=True)
    con.row_factory = sqlite3.Row
    try:
        rows = []
        for source in con.execute(sql, params).fetchall():
            row = dict(source)
            basis = row["data_basis"]
            row["current_revenue"] = row[f"{basis}_revenue"]
            row["current_gop"] = row[f"{basis}_gop"]
            row["current_rooms_expense"] = row[f"{basis}_rooms_expense"]
            row["current_occupied_rooms"] = row[f"{basis}_occupied_rooms"]
            row["revenue_variance"] = _difference(
                row["current_revenue"], row["budget_revenue"]
            )
            row["gop_variance"] = _difference(
                row["current_gop"], row["budget_gop"]
            )
            for name, numerator, denominator in (
                ("current_gop_margin", row["current_gop"], row["current_revenue"]),
                ("budget_gop_margin", row["budget_gop"], row["budget_revenue"]),
                ("current_rooms_cpor", row["current_rooms_expense"], row["current_occupied_rooms"]),
                ("budget_rooms_cpor", row["budget_rooms_expense"], row["budget_occupied_rooms"]),
            ):
                value = _ratio(numerator, denominator)
                row[name] = 0 if value is None else value
            budget_revenue = row["budget_revenue"]
            budget_gop = row["budget_gop"]
            row["revenue_variance_percent"] = (
                row["current_revenue"] / budget_revenue - 1
                if budget_revenue not in (None, 0) and row["current_revenue"] is not None
                else None
            )
            row["gop_variance_percent"] = (
                row["current_gop"] / budget_gop - 1
                if budget_gop not in (None, 0) and row["current_gop"] is not None
                else None
            )
            month_offset = (row["year"] - as_of_date.year) * 12 + row["month"] - as_of_date.month
            # The current month is excluded on purpose. ProfitSword overwrites the
            # forecast scenario with actuals as nights close, so the content hash for
            # the in-progress month changes on every nightly pull whether or not a
            # human touched the forecast. Only forward months, which carry no actuals,
            # give a trustworthy "someone re-forecast this" signal.
            row["forecast_refresh_required"] = (
                row["data_basis"] == "forecast" and 1 <= month_offset <= 2
            )
            changed_at = row["forecast_last_changed_at"]
            age_days = None
            if changed_at:
                changed_date = datetime.datetime.fromisoformat(changed_at).date()
                age_days = max(0, (as_of_date - changed_date).days)
            row["forecast_age_days"] = age_days
            if row["data_basis"] == "actual":
                row["forecast_freshness_status"] = "certified_actual"
            elif not row["forecast_refresh_required"]:
                row["forecast_freshness_status"] = "not_required"
            elif age_days is None:
                row["forecast_freshness_status"] = "unknown"
            elif age_days >= 14:
                row["forecast_freshness_status"] = "confirmation_needed"
            elif age_days >= 7:
                # Forecasts are expected weekly (Thursday), so a week without a
                # detected change means nobody has updated it this cycle.
                row["forecast_freshness_status"] = "overdue"
            else:
                row["forecast_freshness_status"] = "current"
            for scenario in ("actual", "forecast"):
                for metric in (
                    "revenue", "gop", "rooms_expense", "occupied_rooms",
                ):
                    row.pop(f"{scenario}_{metric}", None)
            rows.append(row)
        return rows
    finally:
        con.close()


def hotel_workspace(hotel_id, year, start_month, end_month, as_of=None):
    """Return full-year hotel context plus complete-range GL account variances."""
    con = storage.connect(read_only=True)
    con.row_factory = sqlite3.Row
    try:
        hotel = con.execute("""
            SELECT hotel_id, name AS hotel_name,
                   profitsword_site_tag AS site_tag, brand, region
            FROM dim_hotel
            WHERE hotel_id = ? AND is_active = 1
        """, (hotel_id,)).fetchone()
        if hotel is None:
            raise ValueError("Unknown active hotel_id")

        selected_periods = con.execute("""
            SELECT year, month, data_basis
            FROM vw_reporting_periods
            WHERE year = ? AND month BETWEEN ? AND ?
            ORDER BY month
        """, (year, start_month, end_month)).fetchall()
        selected_month_count = len(selected_periods)
        bases = {row["data_basis"] for row in selected_periods}
        data_basis = next(iter(bases)) if len(bases) == 1 else "mixed"

        line_items = []
        if selected_month_count:
            rows = con.execute("""
                WITH selected AS (
                    SELECT year, month, data_basis
                    FROM vw_reporting_periods
                    WHERE year = ? AND month BETWEEN ? AND ?
                ),
                selected_values AS (
                    SELECT f.item_tag,
                           MIN(f.description) AS description,
                           MIN(f.account_number) AS account_number,
                           COUNT(DISTINCT CASE
                               WHEN (p.data_basis = 'actual' AND f.scenario = 'actual')
                                 OR (p.data_basis = 'forecast' AND f.scenario = 'forecast')
                               THEN f.month END) AS current_month_count,
                           SUM(CASE
                               WHEN (p.data_basis = 'actual' AND f.scenario = 'actual')
                                 OR (p.data_basis = 'forecast' AND f.scenario = 'forecast')
                               THEN f.amt END) AS current_amount,
                           COUNT(DISTINCT CASE
                               WHEN f.scenario = 'budget' THEN f.month END
                           ) AS budget_month_count,
                           SUM(CASE WHEN f.scenario = 'budget' THEN f.amt END
                           ) AS budget_amount
                    FROM selected AS p
                    JOIN fact_financial AS f
                      ON f.year = p.year AND f.month = p.month
                    WHERE f.hotel_id = ? AND f.amt IS NOT NULL
                      AND TRIM(COALESCE(f.account_number, '')) <> ''
                    GROUP BY f.item_tag
                ),
                prior_values AS (
                    SELECT f.item_tag,
                           COUNT(DISTINCT f.month) AS prior_year_month_count,
                           SUM(f.amt) AS prior_year_amount
                    FROM fact_financial AS f
                    WHERE f.hotel_id = ? AND f.year = ?
                      AND f.month BETWEEN ? AND ?
                      AND f.scenario = 'actual' AND f.amt IS NOT NULL
                      AND TRIM(COALESCE(f.account_number, '')) <> ''
                    GROUP BY f.item_tag
                )
                SELECT v.*, p.prior_year_month_count, p.prior_year_amount
                FROM selected_values AS v
                LEFT JOIN prior_values AS p ON p.item_tag = v.item_tag
            """, (
                year, start_month, end_month, hotel_id,
                hotel_id, year - 1, start_month, end_month,
            )).fetchall()
            for source in rows:
                row = dict(source)
                current = (
                    row["current_amount"]
                    if row["current_month_count"] == selected_month_count else None
                )
                budget = (
                    row["budget_amount"]
                    if row["budget_month_count"] == selected_month_count else None
                )
                prior = (
                    row["prior_year_amount"]
                    if row["prior_year_month_count"] == selected_month_count else None
                )
                row["selected_month_count"] = selected_month_count
                row["current_amount"] = current
                row["budget_amount"] = budget
                row["prior_year_amount"] = prior
                row["variance_to_budget"] = _difference(current, budget)
                row["variance_to_prior_year"] = _difference(current, prior)
                line_items.append(row)

        line_items.sort(key=lambda row: (
            0 if row["variance_to_budget"] is not None else 1,
            -abs(row["variance_to_budget"] or 0),
            (row["description"] or "").casefold(),
            row["item_tag"],
        ))
        result = {
            "hotel": dict(hotel),
            "range": {
                "year": year, "start_month": start_month,
                "end_month": end_month,
                "selected_month_count": selected_month_count,
                "data_basis": data_basis,
            },
            "line_items": line_items,
        }
    finally:
        con.close()

    result["months"] = outlook(year, 1, 12, hotel_id, as_of)
    return result


def periods():
    """Return available financial periods and their reporting basis."""
    con = storage.connect(read_only=True)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("""
            SELECT year, month, period_status, data_basis,
                   certified_at, status_note
            FROM vw_reporting_periods
            ORDER BY year DESC, month DESC
        """).fetchall()
        return [dict(row) for row in rows]
    finally:
        con.close()


def pace_snapshots():
    """Return loaded sales-pace snapshots and their coverage."""
    con = storage.connect(read_only=True)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("""
            SELECT as_of_date, MIN(start_date) AS coverage_start,
                   MAX(end_date) AS coverage_end,
                   COUNT(DISTINCT site_tag) AS hotel_count,
                   MAX(loaded_at) AS loaded_at
            FROM sales_pace_load
            GROUP BY as_of_date
            ORDER BY as_of_date DESC
        """).fetchall()
        return [dict(row) for row in rows]
    finally:
        con.close()


def sales_pace(start, end, as_of_date, compare_as_of_date, hotel_id=None):
    """Compare one covered on-the-books snapshot to another."""
    con = storage.connect(read_only=True)
    con.row_factory = sqlite3.Row
    try:
        def covered(snapshot):
            sql = """
                SELECT DISTINCT h.hotel_id, h.name AS hotel_name,
                       h.profitsword_site_tag AS site_tag
                FROM sales_pace_load AS l
                JOIN dim_hotel AS h
                  ON h.profitsword_site_tag = l.site_tag
                WHERE l.as_of_date = ?
                  AND l.start_date <= ? AND l.end_date >= ?
            """
            params = [snapshot, start, end]
            if hotel_id is not None:
                sql += " AND h.hotel_id = ?"
                params.append(hotel_id)
            return {row["hotel_id"]: dict(row) for row in con.execute(sql, params)}

        def values(snapshot):
            sql = """
                SELECT hotel_id,
                       SUM(room_nights) AS room_nights,
                       SUM(room_revenue) AS room_revenue,
                       SUM(definite_room_nights) AS definite_room_nights,
                       SUM(definite_room_revenue) AS definite_room_revenue,
                       SUM(tentative_room_nights) AS tentative_room_nights,
                       SUM(tentative_room_revenue) AS tentative_room_revenue
                FROM vw_sales_pace_daily
                WHERE as_of_date = ? AND stay_date BETWEEN ? AND ?
            """
            params = [snapshot, start, end]
            if hotel_id is not None:
                sql += " AND hotel_id = ?"
                params.append(hotel_id)
            sql += " GROUP BY hotel_id"
            return {row["hotel_id"]: dict(row) for row in con.execute(sql, params)}

        current_sites = covered(as_of_date)
        comparison_sites = covered(compare_as_of_date)
        current_values = values(as_of_date)
        comparison_values = values(compare_as_of_date)
        metric_names = (
            "room_nights", "room_revenue", "definite_room_nights",
            "definite_room_revenue", "tentative_room_nights",
            "tentative_room_revenue",
        )
        result = []
        for current in current_sites.values():
            hid = current["hotel_id"]
            comparison_available = hid in comparison_sites
            row = {
                **current,
                "start_date": start, "end_date": end,
                "as_of_date": as_of_date,
                "compare_as_of_date": compare_as_of_date,
                "comparison_available": comparison_available,
            }
            for metric in metric_names:
                current_value = (current_values.get(hid) or {}).get(metric) or 0
                prior_value = (
                    ((comparison_values.get(hid) or {}).get(metric) or 0)
                    if comparison_available else None
                )
                row[metric] = current_value
                row[f"previous_{metric}"] = prior_value
                row[f"pickup_{metric}"] = (
                    current_value - prior_value
                    if comparison_available else None
                )
            result.append(row)
        return sorted(result, key=lambda row: (row["hotel_name"], row["hotel_id"]))
    finally:
        con.close()


MARKET_GRAINS = ("week", "month", "ytd")

_MARKET_COLUMNS = """
    fm.grain, fm.period_start, fm.period_end, fm.year, fm.month,
    fm.occupancy, fm.occupancy_change_pct,
    fm.compset_occupancy, fm.compset_occupancy_change_pct,
    fm.occupancy_index, fm.occupancy_index_change_pct, fm.occupancy_rank,
    fm.adr, fm.adr_change_pct,
    fm.compset_adr, fm.compset_adr_change_pct,
    fm.adr_index, fm.adr_index_change_pct, fm.adr_rank,
    fm.revpar, fm.revpar_change_pct,
    fm.compset_revpar, fm.compset_revpar_change_pct,
    fm.revpar_index, fm.revpar_index_change_pct, fm.revpar_rank
"""


def market_periods():
    """Return loaded STR periods per grain, newest first, active hotels only."""
    con = storage.connect(read_only=True)
    con.row_factory = sqlite3.Row
    try:
        placeholders = ",".join("?" for _ in MARKET_GRAINS)
        rows = con.execute(f"""
            SELECT fm.grain, fm.period_start, fm.period_end,
                   fm.year, fm.month,
                   COUNT(DISTINCT fm.hotel_id) AS hotel_count
            FROM fact_market AS fm
            JOIN dim_hotel AS h
              ON h.hotel_id = fm.hotel_id AND h.is_active = 1
            WHERE fm.grain IN ({placeholders})
            GROUP BY fm.grain, fm.period_start, fm.period_end
            ORDER BY fm.period_end DESC, fm.grain
        """, MARKET_GRAINS).fetchall()
        return [dict(row) for row in rows]
    finally:
        con.close()


def market(grain, period_end, hotel_id=None):
    """Return one STR period's market rows for active hotels."""
    if grain not in MARKET_GRAINS:
        raise ValueError(f"grain must be one of {', '.join(MARKET_GRAINS)}")
    params = [grain, period_end]
    hotel_clause = ""
    if hotel_id is not None:
        hotel_clause = " AND h.hotel_id = ?"
        params.append(hotel_id)
    con = storage.connect(read_only=True)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(f"""
            SELECT h.hotel_id, h.name AS hotel_name, h.brand,
                   {_MARKET_COLUMNS}
            FROM fact_market AS fm
            JOIN dim_hotel AS h
              ON h.hotel_id = fm.hotel_id AND h.is_active = 1
            WHERE fm.grain = ? AND fm.period_end = ?{hotel_clause}
            ORDER BY h.name, h.hotel_id
        """, params).fetchall()
        return [dict(row) for row in rows]
    finally:
        con.close()


def market_trend(grain, hotel_id=None, periods=13):
    """Return the trailing STR series per active hotel for trend lines."""
    if grain not in MARKET_GRAINS:
        raise ValueError(f"grain must be one of {', '.join(MARKET_GRAINS)}")
    params = [grain, periods, grain]
    hotel_clause = ""
    if hotel_id is not None:
        hotel_clause = " AND h.hotel_id = ?"
        params.append(hotel_id)
    con = storage.connect(read_only=True)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(f"""
            WITH windowed AS (
                SELECT DISTINCT period_start, period_end
                FROM fact_market
                WHERE grain = ?
                ORDER BY period_end DESC
                LIMIT ?
            )
            SELECT h.hotel_id, h.name AS hotel_name,
                   {_MARKET_COLUMNS}
            FROM fact_market AS fm
            JOIN windowed AS w
              ON w.period_start = fm.period_start
             AND w.period_end = fm.period_end
            JOIN dim_hotel AS h
              ON h.hotel_id = fm.hotel_id AND h.is_active = 1
            WHERE fm.grain = ?{hotel_clause}
            ORDER BY fm.period_end, h.name, h.hotel_id
        """, params).fetchall()
        return [dict(row) for row in rows]
    finally:
        con.close()


def health():
    """Check that the configured store and scorecard view are readable."""
    con = storage.connect(read_only=True)
    try:
        row = con.execute("""
            SELECT COUNT(*)
            FROM sqlite_master
            WHERE type = 'view' AND name = 'vw_scorecard'
        """).fetchone()
        return bool(row and row[0] == 1)
    finally:
        con.close()


def market_hotel(hotel_id, grain, periods=13):
    """Return one hotel's STR series plus rooms revenue by scenario for the
    same trailing period windows. Rooms revenue comes from fact_room_daily,
    so weekly figures align exactly to the STR star report weeks."""
    if grain not in MARKET_GRAINS:
        raise ValueError(f"grain must be one of {', '.join(MARKET_GRAINS)}")
    series_grain = "month" if grain == "ytd" else grain
    market_rows = market_trend(series_grain, hotel_id, periods)
    con = storage.connect(read_only=True)
    con.row_factory = sqlite3.Row
    try:
        revenue_rows = con.execute("""
            WITH windowed AS (
                SELECT DISTINCT period_start, period_end
                FROM fact_market
                WHERE grain = ? AND hotel_id = ?
                ORDER BY period_end DESC
                LIMIT ?
            )
            SELECT w.period_start, w.period_end, d.scenario,
                   SUM(d.rooms_revenue) AS rooms_revenue,
                   SUM(d.occupied_rooms) AS occupied_rooms,
                   COUNT(DISTINCT d.date) AS days_with_data
            FROM windowed AS w
            JOIN fact_room_daily AS d
              ON d.hotel_id = ?
             AND d.date BETWEEN w.period_start AND w.period_end
            GROUP BY w.period_start, w.period_end, d.scenario
            ORDER BY w.period_end
        """, (series_grain, hotel_id, periods, hotel_id)).fetchall()
    finally:
        con.close()
    revenue = {}
    for row in revenue_rows:
        key = (row["period_start"], row["period_end"])
        entry = revenue.setdefault(key, {
            "period_start": row["period_start"],
            "period_end": row["period_end"],
        })
        scenario = row["scenario"]
        entry[f"{scenario}_rooms_revenue"] = row["rooms_revenue"]
        entry[f"{scenario}_occupied_rooms"] = row["occupied_rooms"]
        entry[f"{scenario}_days_with_data"] = row["days_with_data"]
    period_days = {}
    for entry in revenue.values():
        start = datetime.date.fromisoformat(entry["period_start"])
        end = datetime.date.fromisoformat(entry["period_end"])
        entry["period_days"] = (end - start).days + 1
    return {
        "market": market_rows,
        "revenue": sorted(revenue.values(), key=lambda e: e["period_end"]),
    }
