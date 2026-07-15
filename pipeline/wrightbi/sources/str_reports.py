"""STR star report file adapter.

STR has no self-serve API. Weekly and monthly star reports arrive by email as
password-protected Excel workbooks (weekly and monthly use different
passwords). This adapter decrypts a saved file offline and normalizes the
per-hotel index sheets into fact_market rows.

File naming: WrightInvestmentsInc_YYYYMMDD.xlsx. A day of "00" marks the
monthly report; anything else is the weekly report for that week-ending date.

Index sheet layout (Weekly Index, MTD Index, and the monthly equivalents):
a title block in column B, a header row where column B is "STR#", then one
row per hotel. Three metric blocks of eight columns each start at column D:
Occupancy (D..K), ADR (L..S), RevPAR (T..AA). Within a block the columns are
hotel value, hotel % change, comp set value, comp set % change, index,
index % change, rank, and % change rank.
"""
import datetime
import io
import os
import re

import msoffcrypto
import openpyxl

# (field prefix, first column of the eight-column block, 1-indexed)
METRIC_BLOCKS = (("occupancy", 4), ("adr", 12), ("revpar", 20))

_MONTHS = {name: i for i, name in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"], 1)}
_MONTHS.update({name[:3]: i for name, i in list(_MONTHS.items())})


def detect_kind(path):
    """weekly or monthly, from the YYYYMMDD suffix (day 00 means monthly)."""
    match = re.search(r"_(\d{4})(\d{2})(\d{2})\.xlsx$", os.path.basename(path), re.I)
    if not match:
        raise ValueError(
            f"Cannot detect report kind from filename {os.path.basename(path)!r}; "
            "expected *_YYYYMMDD.xlsx. Pass --kind weekly|monthly."
        )
    return "monthly" if match.group(3) == "00" else "weekly"


def decrypt_workbook(path, password):
    """Decrypt an STR file in memory and return an openpyxl workbook."""
    decrypted = io.BytesIO()
    with open(path, "rb") as fh:
        office = msoffcrypto.OfficeFile(fh)
        if office.is_encrypted():
            office.load_key(password=password)
            office.decrypt(decrypted)
        else:  # allow already-decrypted files (tests, manual saves)
            decrypted.write(fh.read())
    decrypted.seek(0)
    return openpyxl.load_workbook(decrypted, read_only=True, data_only=True)


def _parse_date(text):
    """Parse 'Jul. 20, 2025' / 'July 20, 2025' style dates."""
    cleaned = text.replace(".", "").replace(",", " ").strip()
    parts = cleaned.split()
    if len(parts) != 3:
        raise ValueError(f"Unrecognized STR date: {text!r}")
    month = _MONTHS.get(parts[0].lower())
    if not month:
        raise ValueError(f"Unrecognized STR month in date: {text!r}")
    return datetime.date(int(parts[2]), month, int(parts[1]))


def _month_bounds(year, month):
    start = datetime.date(year, month, 1)
    next_month = datetime.date(year + (month == 12), month % 12 + 1, 1)
    return start, next_month - datetime.timedelta(days=1)


def _parse_period(title_lines):
    """Return (grain, year, month, period_start, period_end) from title text."""
    joined = " | ".join(title_lines)

    match = re.search(r"Week Of:\s*(.+?)\s*-\s*(.+?)\s*(?:--|\||$)", joined)
    if match:
        start = _parse_date(match.group(1))
        end = _parse_date(match.group(2))
        return "week", end.year, end.month, start, end

    match = re.search(
        r"(\w+)\s+(\d{4})\s+Month\s*To\s*Date\s*Ending:\s*(.+?)\s*(?:--|\||$)",
        joined, re.I)
    if match:
        month = _MONTHS.get(match.group(1).lower())
        year = int(match.group(2))
        end = _parse_date(match.group(3))
        return "mtd", year, month, datetime.date(year, month, 1), end

    match = re.search(
        r"Year\s*to\s*Date:\s*(" + "|".join(_MONTHS) + r")\.?\s+(\d{4})",
        joined, re.I)
    if match:
        month = _MONTHS[match.group(1).lower()]
        year = int(match.group(2))
        _, end = _month_bounds(year, month)
        return "ytd", year, month, datetime.date(year, 1, 1), end

    # Full-month sheets in the monthly star. Accept common title variants.
    match = re.search(
        r"(?:Month\s+of:?\s*|Monthly\b.*?)\b(" + "|".join(_MONTHS) + r")\.?\s+(\d{4})",
        joined, re.I)
    if match:
        month = _MONTHS[match.group(1).lower()]
        year = int(match.group(2))
        start, end = _month_bounds(year, month)
        return "month", year, month, start, end

    raise ValueError(
        "Could not determine the report period from the sheet title. "
        f"Title lines were: {title_lines!r}. Add the new pattern to "
        "sources/str_reports.py:_parse_period."
    )


def _block_fields(prefix, row, base):
    """Extract one eight-column metric block. base is 1-indexed; row is a tuple."""
    def cell(offset):
        value = row[base - 1 + offset]
        return value if value != "" else None
    return {
        prefix: cell(0),
        f"{prefix}_change_pct": cell(1),
        f"compset_{prefix}": cell(2),
        f"compset_{prefix}_change_pct": cell(3),
        f"{prefix}_index": cell(4),
        f"{prefix}_index_change_pct": cell(5),
        f"{prefix}_rank": cell(6),
    }


def parse_workbook(workbook):
    """Parse every index sheet. Returns a list of normalized fact_market rows."""
    rows = []
    for sheet in workbook.worksheets:
        if "by brand" in sheet.title.lower():
            continue  # same hotels regrouped by brand; primary sheets carry all data
        grid = list(sheet.iter_rows(min_row=1, max_row=sheet.max_row,
                                    max_col=30, values_only=True))
        header_index = None
        for i, row in enumerate(grid[:12]):
            if len(row) > 1 and isinstance(row[1], str) and row[1].strip() == "STR#":
                header_index = i
                break
        if header_index is None:
            continue  # summary/help sheet, not a per-hotel index sheet
        block_labels = {str(value).strip() for value in
                        (grid[header_index - 1] if header_index else ()) if value}
        if "Occupancy" not in block_labels:
            continue  # participation/response sheet, no metric blocks

        titles = [str(row[1]).strip() for row in grid[:header_index]
                  if len(row) > 1 and row[1] not in (None, "")]
        grain, year, month, period_start, period_end = _parse_period(titles)

        for row in grid[header_index + 1:]:
            str_number = row[1] if len(row) > 1 else None
            if not isinstance(str_number, (int, float)):
                if rows and rows[-1]["_sheet"] == sheet.title:
                    break  # footnotes follow the data block
                continue
            record = {
                "_sheet": sheet.title,
                "str_number": str(int(str_number)),
                "hotel_name": str(row[2]).strip() if row[2] else "",
                "grain": grain,
                "year": year,
                "month": month,
                "period_start": period_start.isoformat(),
                "period_end": period_end.isoformat(),
            }
            for prefix, base in METRIC_BLOCKS:
                record.update(_block_fields(prefix, row, base))
            rows.append(record)
    for record in rows:
        record.pop("_sheet")
    if not rows:
        raise ValueError("No per-hotel index sheet found in this workbook.")
    return rows
