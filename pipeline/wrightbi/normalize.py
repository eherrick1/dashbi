"""Turn raw source payloads into normalized fact rows."""
import datetime

def _num(v):
    try:
        if v is None or v == "": return 0.0
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return 0.0

def _optional_num(v):
    if v is None or v == "":
        return None
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None

def _s(v):
    return "" if v is None else str(v).strip()

# --- ProfitSword ----------------------------------------------------------
def financial_rows(records, scenario, source="profitsword"):
    """ProfitSword monthly-extended records -> fact_financial dicts.
    Payload has NO scenario field; we stamp it from which dataset_id was pulled
    (actual=-3, budget=2, forecast=1)."""
    out = []
    for r in records:
        out.append({
            "site_tag": _s(r.get("siteTag")), "site_name": r.get("siteName",""),
            "item_tag": r.get("itemTag",""), "description": r.get("description",""),
            "account_number": _s(r.get("accountNumber")), "stat_account": _s(r.get("statAccount")),
            "year": int(r.get("year",0) or 0), "month": int(r.get("month",0) or 0),
            "scenario": scenario, "stat": _num(r.get("stat")), "amt": _num(r.get("amt")),
            "source": source,
        })
    return out


def guest_score_rows(records, source="profitsword_gss"):
    """ProfitSword GSS records to normalized monthly guest-score rows."""
    out = []
    for r in records:
        period = int(r.get("period"))
        year, month = divmod(period, 100)
        if year < 2000 or month < 1 or month > 12:
            raise ValueError(f"Invalid GSS period: {period}")
        out.append({
            "site_tag": _s(r.get("siteTag")),
            "site_name": _s(r.get("siteName")),
            "year": year,
            "month": month,
            "description": _s(r.get("description")),
            "score": _num(r.get("amount")),
            "quantity": _num(r.get("quantity")),
            "benchmark_score": _num(r.get("benchmark Amount")),
            "benchmark_quantity": _num(r.get("benchmark Quantity")),
            "source": source,
        })
    return out


def sales_pace_rows(records, source="profitsword_sales_pace"):
    """Aggregate booking detail without retaining booking or account identity."""
    grouped = {}
    for record in records:
        try:
            stay_date = datetime.datetime.strptime(
                _s(record.get("date")), "%m/%d/%Y"
            ).date().isoformat()
            as_of_date = datetime.date.fromisoformat(
                _s(record.get("asofdate"))
            ).isoformat()
        except ValueError as exc:
            raise ValueError("Invalid SalesPaceRooms date") from exc
        key = (
            _s(record.get("siteTag")), as_of_date, stay_date,
            _s(record.get("status")) or "Unknown",
        )
        if key not in grouped:
            grouped[key] = {
                "site_tag": key[0], "site_name": _s(record.get("siteName")),
                "as_of_date": as_of_date, "stay_date": stay_date,
                "booking_status": key[3], "room_nights": 0.0,
                "room_revenue": 0.0, "source_record_count": 0,
                "source": source,
            }
        grouped[key]["room_nights"] += _num(record.get("qty"))
        grouped[key]["room_revenue"] += _num(record.get("amt"))
        grouped[key]["source_record_count"] += 1
    return list(grouped.values())


def daily_room_rows(records, scenario, source="profitsword_daily"):
    """Collapse DailyExtended item-tag records to one room-stat row per site-day."""
    scenario = _s(scenario).lower()
    if scenario not in {"actual", "budget", "forecast"}:
        raise ValueError(f"Invalid daily room scenario: {scenario}")
    tag_fields = {
        "RMAVL": ("available_rooms", "stat"),
        "RF0001": ("occupied_rooms", "stat"),
        "TOTRMRV": ("rooms_revenue", "amt"),
        "I00636": ("out_of_order_rooms", "stat"),
    }
    grouped = {}
    for record in records:
        item_tag = _s(record.get("itemTag")).upper()
        if item_tag not in tag_fields:
            continue
        raw_date = _s(record.get("date"))
        try:
            date = datetime.datetime.fromisoformat(
                raw_date.replace("Z", "+00:00")
            ).date().isoformat()
        except ValueError as exc:
            raise ValueError(f"Invalid DailyExtended date: {raw_date}") from exc
        site_tag = _s(record.get("siteTag"))
        key = (site_tag, date)
        if key not in grouped:
            grouped[key] = {
                "site_tag": site_tag,
                "site_name": _s(record.get("siteName")),
                "date": date,
                "scenario": scenario,
                "available_rooms": None,
                "occupied_rooms": None,
                "rooms_revenue": None,
                # ProfitSword omits I00636 on days with nothing out of order
                # when includeZeroes is N, so an absent tag means zero rather
                # than unknown. NULL is reserved for rows loaded before this
                # statistic was collected.
                "out_of_order_rooms": 0.0,
                "source_as_of": _s(record.get("asOfDate")),
                "source": source,
            }
        field, value_field = tag_fields[item_tag]
        grouped[key][field] = _optional_num(record.get(value_field))
        if not grouped[key]["source_as_of"]:
            grouped[key]["source_as_of"] = _s(record.get("asOfDate"))
    return list(grouped.values())

# --- Hotel Effectiveness --------------------------------------------------
# HE returns XML; the parser lowercases every key, so we match on lowercase
# field names from the API docs.
def he_labor_rows(records):
    out = []
    for r in records:
        out.append({
            "he_location_id": _s(r.get("locationid")), "hotel_name": _s(r.get("hotelname")),
            "date": _s(r.get("date")), "datatype_code": _s(r.get("datatypecode")),
            "datatype_name": _s(r.get("datatypename")), "eeid1": _s(r.get("eeid1")),
            "employee_name": _s(r.get("eename1")), "division": _s(r.get("division")),
            "dept": _s(r.get("dept")), "position_name": _s(r.get("positionname")),
            "position_code": _s(r.get("positioncode")), "category": _s(r.get("category")),
            "contractor_ind": _s(r.get("contractorind")), "salaried_ind": _s(r.get("salariedind")),
            "plan_type": _s(r.get("plantype")), "plan_name": _s(r.get("planname")),
            "hours": _num(r.get("hours")), "wages": _num(r.get("wages")),
        })
    return out

def he_revenue_rows(records):
    out = []
    for r in records:
        out.append({
            "he_location_id": _s(r.get("hotelid")), "hotel_name": _s(r.get("hotelname")),
            "date": _s(r.get("date")), "data_type": _s(r.get("datatype")),
            "variable_type": _s(r.get("variabletype")), "variable_id": _s(r.get("variableid")),
            "variable_name": _s(r.get("variablename")), "value": _num(r.get("value")),
            "last_modified": _s(r.get("lastdatemodified")),
        })
    return out

def he_cleans_rows(records):
    out = []
    for r in records:
        out.append({
            "he_location_id": _s(r.get("locationid")), "hotel_name": _s(r.get("hotelname")),
            "date": _s(r.get("date")), "eeid1": _s(r.get("eeid1")),
            "employee_name": _s(r.get("eename1")), "var_id": _s(r.get("varid")),
            "var_name": _s(r.get("otheevar_name")), "cleans": _num(r.get("cleans")),
        })
    return out

def he_employee_rows(records):
    out = []
    for r in records:
        out.append({
            "he_location_id": _s(r.get("locationid")), "hotel_name": _s(r.get("hotelname")),
            "eeid1": _s(r.get("eeid1")), "eeid2": _s(r.get("eeid2")), "card1": _s(r.get("card1")),
            "firstname": _s(r.get("firstname")), "lastname": _s(r.get("lastname")),
            "hiredate": _s(r.get("hiredate")), "termdate": _s(r.get("termdate")),
            "home_division": _s(r.get("homedivision")), "home_dept": _s(r.get("homedept")),
            "home_position": _s(r.get("homeposition")), "home_position_code": _s(r.get("homepositioncode")),
            "contractor_ind": _s(r.get("contractorind")), "salaried_ind": _s(r.get("salariedind")),
            "base_rate": _num(r.get("baserate")), "status_name": _s(r.get("eep_status_name")),
            "modified_on": _s(r.get("modifiedon")),
        })
    return out
