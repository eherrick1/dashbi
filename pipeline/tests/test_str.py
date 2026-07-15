"""STR star report adapter tests: parse, crosswalk, idempotent upsert."""
import datetime
import io
import os

import openpyxl
import pytest

from wrightbi.sources import str_reports


def _index_sheet(workbook, title, title_line):
    ws = workbook.create_sheet(title)
    ws.cell(row=2, column=2, value="Wright Investments, Inc Index Report")
    ws.cell(row=5, column=2, value=title_line)
    ws.cell(row=7, column=2, value="")
    ws.cell(row=7, column=4, value="Occupancy")
    ws.cell(row=7, column=12, value="Average Daily Rate")
    ws.cell(row=7, column=20, value="RevPAR")
    headers = ["STR#", "Hotel Name"] + [
        "Hotel", "Hotel % Chg", "Comp Set", "Comp Set % Chg",
        "Index", "Index % Chg", "Rank", "% Chg Rank"] * 3
    for i, header in enumerate(headers, 2):
        ws.cell(row=8, column=i, value=header)
    data = [
        (6004, "Courtyard Winston-Salem", 65.7, -8.2, 66.4, -5.8, 99.0, -2.5),
        (99999, "Unmapped Hotel", 50.0, 1.0, 55.0, 2.0, 90.9, -1.0),
    ]
    for r, (num, name, *metrics) in enumerate(data, 9):
        ws.cell(row=r, column=2, value=num)
        ws.cell(row=r, column=3, value=name)
        for block in range(3):
            base = 4 + block * 8
            for i, value in enumerate(metrics[:-2]):
                ws.cell(row=r, column=base + i, value=value + block)
            ws.cell(row=r, column=base + 4, value=metrics[-2] + block)
            ws.cell(row=r, column=base + 5, value=metrics[-1] + block)
            ws.cell(row=r, column=base + 6, value="2 of 7")
    ws.cell(row=12, column=2, value="*Footnote text")
    return ws


def _workbook():
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    _index_sheet(wb, "Weekly Index",
                 "Week Of: Jul. 20, 2025 - Jul. 26, 2025 -- Comp Set Data")
    _index_sheet(wb, "MTD Index",
                 "July 2025 Month To Date Ending: July 26, 2025 -- Comp Set Data")
    _index_sheet(wb, "Monthly Index", "For the Month of: June 2025")
    _index_sheet(wb, "YTD Index",
                 "Year to Date: June 2025 -- Comp Set Data")
    _index_sheet(wb, "Monthly Index by Brand", "June 2025 -- Comp Set Data")
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return openpyxl.load_workbook(buffer, read_only=True, data_only=True)


def test_detect_kind():
    assert str_reports.detect_kind("WrightInvestmentsInc_20250720.xlsx") == "weekly"
    assert str_reports.detect_kind("WrightInvestmentsInc_20250600.xlsx") == "monthly"
    with pytest.raises(ValueError):
        str_reports.detect_kind("star-report.xlsx")


def test_parse_workbook_periods_and_blocks():
    rows = str_reports.parse_workbook(_workbook())
    by_grain = {}
    for row in rows:
        by_grain.setdefault(row["grain"], []).append(row)
    assert set(by_grain) == {"week", "mtd", "month", "ytd"}  # by-brand skipped
    assert all(len(v) == 2 for v in by_grain.values())

    ytd = by_grain["ytd"][0]
    assert ytd["period_start"] == "2025-01-01"
    assert ytd["period_end"] == "2025-06-30"

    week = next(r for r in by_grain["week"] if r["str_number"] == "6004")
    assert week["period_start"] == "2025-07-20"
    assert week["period_end"] == "2025-07-26"
    assert week["year"] == 2025 and week["month"] == 7
    assert week["occupancy_index"] == pytest.approx(99.0)
    assert week["adr_index"] == pytest.approx(100.0)   # +1 per block
    assert week["revpar_index"] == pytest.approx(101.0)
    assert week["revpar_rank"] == "2 of 7"

    month = by_grain["month"][0]
    assert month["period_start"] == "2025-06-01"
    assert month["period_end"] == "2025-06-30"

    mtd = by_grain["mtd"][0]
    assert mtd["period_start"] == "2025-07-01"
    assert mtd["period_end"] == "2025-07-26"


def test_upsert_market_crosswalk_and_idempotency(tmp_path, monkeypatch):
    monkeypatch.setenv("WRIGHTBI_DB", str(tmp_path / "test.db"))
    from wrightbi import storage
    storage.init_db()
    con = storage.connect()
    con.execute("INSERT INTO dim_hotel(name, profitsword_site_tag) VALUES(?,?)",
                ("WIN - Courtyard Winston-Salem", "079"))
    con.commit(); con.close()

    rows = str_reports.parse_workbook(_workbook())
    crosswalk = {"6004": "079"}
    n, skipped = storage.upsert_market(rows, crosswalk)
    assert n == 4          # one mapped hotel x four grains
    assert skipped == {"99999": "Unmapped Hotel"}

    n2, _ = storage.upsert_market(rows, crosswalk)
    assert n2 == 4         # rerun stays idempotent
    con = storage.connect()
    assert con.execute("SELECT COUNT(*) FROM fact_market").fetchone()[0] == 4
    str_id = con.execute(
        "SELECT str_id FROM dim_hotel WHERE profitsword_site_tag='079'"
    ).fetchone()[0]
    assert str_id == "6004"
    con.close()
