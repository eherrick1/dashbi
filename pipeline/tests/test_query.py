import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from wrightbi import query, storage


def financial_row(year, scenario, tag, amt=None, stat=None, site_tag="079", month=6,
                  description=None, account_number=""):
    return {
        "site_tag": site_tag,
        "site_name": f"Test Hotel {site_tag}",
        "item_tag": tag,
        "description": description or tag,
        "account_number": account_number,
        "stat_account": "",
        "year": year,
        "month": month,
        "scenario": scenario,
        "stat": stat,
        "amt": amt,
        "source": "test",
    }


def daily_row(scenario, available, occupied, revenue, date="2026-07-14",
              site_tag="079", out_of_order=None):
    return {
        "site_tag": site_tag, "site_name": f"Test Hotel {site_tag}", "date": date,
        "scenario": scenario, "available_rooms": available,
        "occupied_rooms": occupied, "rooms_revenue": revenue,
        "out_of_order_rooms": out_of_order,
        "source_as_of": "Jul 15 2026 12:19PM", "source": "test_daily",
    }


class ScorecardQueryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(
            os.environ, {"WRIGHTBI_DB": os.path.join(self.temp.name, "test.db")}
        )
        self.env.start()
        storage.init_db()
        query.create_views()

        rows = []
        periods = {
            (2025, "actual"): {
                "TOTOPRV": 1200, "TOTGOP": 360, "TOTRMEX": 500,
                "TOTRMPY": 200, "RF0001": 100,
            },
            (2025, "budget"): {
                "TOTOPRV": 1000, "TOTGOP": 250, "TOTRMEX": 450,
                "TOTRMPY": 180, "RF0001": 90,
            },
            (2025, "forecast"): {
                "TOTOPRV": 1250, "TOTGOP": 375, "TOTRMEX": 510,
                "TOTRMPY": 205, "RF0001": 102,
            },
            (2024, "actual"): {
                "TOTOPRV": 1100, "TOTGOP": 275, "TOTRMEX": 440,
                "TOTRMPY": 176, "RF0001": 88,
            },
        }
        for (year, scenario), values in periods.items():
            for tag, value in values.items():
                rows.append(financial_row(
                    year, scenario, tag,
                    stat=value if tag == "RF0001" else None,
                    amt=None if tag == "RF0001" else value,
                ))
        storage.upsert_financial(rows)
        storage.set_period_status(2025, 6, "certified_actual", "test close")

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def _load_month(self, month, values, last_year=None):
        """Add one certified month, optionally with a prior-year actual."""
        rows = []
        for scenario, tags in values.items():
            for tag, value in tags.items():
                rows.append(financial_row(
                    2025, scenario, tag, month=month,
                    stat=value if tag == "RF0001" else None,
                    amt=None if tag == "RF0001" else value,
                ))
        for tag, value in (last_year or {}).items():
            rows.append(financial_row(
                2024, "actual", tag, month=month,
                stat=value if tag == "RF0001" else None,
                amt=None if tag == "RF0001" else value,
            ))
        storage.upsert_financial(rows)
        storage.set_period_status(2025, month, "certified_actual", "test close")

    def test_scorecard_range_sums_dollars_and_reweights_ratios(self):
        self._load_month(
            7,
            {
                "actual": {"TOTOPRV": 800, "TOTGOP": 240, "TOTRMEX": 300,
                           "TOTRMPY": 120, "RF0001": 60},
                "budget": {"TOTOPRV": 700, "TOTGOP": 175, "TOTRMEX": 280,
                           "TOTRMPY": 110, "RF0001": 55},
            },
            last_year={"TOTOPRV": 900, "TOTGOP": 225, "TOTRMEX": 260,
                       "TOTRMPY": 104, "RF0001": 52},
        )

        row = query.scorecard_range(2025, 6, 7)[0]
        self.assertEqual(2000, row["current_revenue"])
        self.assertEqual(1700, row["budget_revenue"])
        self.assertEqual(600, row["current_gop"])
        # Margins come from the summed dollars, not an average of the monthly
        # margins, so a big month carries proportionally more weight.
        self.assertAlmostEqual(600 / 2000, row["current_gop_margin"])
        self.assertAlmostEqual(425 / 1700, row["budget_gop_margin"])
        self.assertAlmostEqual(800 / 160, row["current_rooms_cpor"])
        # Revenue beats budget by 300 and GOP by 175.
        self.assertAlmostEqual(175 / 300, row["flow_through"])
        self.assertAlmostEqual(175 / 300, row["gop_efficiency"])
        self.assertEqual(1, row["has_last_year"])

    def test_scorecard_range_flow_through_ignores_the_efficiency_deadband(self):
        """vw_scorecard gates only gop_efficiency on a 100 dollar variance.
        flow_through is a plain ratio, so a small non-zero variance still
        reports one instead of collapsing to zero."""
        self._load_month(
            7,
            {
                "actual": {"TOTOPRV": 850, "TOTGOP": 200, "TOTRMEX": 300,
                           "TOTRMPY": 120, "RF0001": 60},
                "budget": {"TOTOPRV": 1000, "TOTGOP": 250, "TOTRMEX": 280,
                           "TOTRMPY": 110, "RF0001": 55},
            },
            last_year={"TOTOPRV": 900, "TOTGOP": 225, "TOTRMEX": 260,
                       "TOTRMPY": 104, "RF0001": 52},
        )

        row = query.scorecard_range(2025, 6, 7)
        row = row[0]
        # Revenue 2050 against budget 2000 is a 50 dollar variance: inside the
        # deadband, so no efficiency reading, but flow-through is 60 / 50.
        self.assertEqual(50, row["revenue_variance"])
        self.assertIsNone(row["gop_efficiency"])
        self.assertAlmostEqual(60 / 50, row["flow_through"])

    def test_scorecard_range_drops_a_partial_prior_year_comparison(self):
        """Month 7 has no 2024 actual. Summing only the months that do would
        compare two months of this year against one of last."""
        self._load_month(
            7,
            {
                "actual": {"TOTOPRV": 800, "TOTGOP": 240, "TOTRMEX": 300,
                           "TOTRMPY": 120, "RF0001": 60},
                "budget": {"TOTOPRV": 700, "TOTGOP": 175, "TOTRMEX": 280,
                           "TOTRMPY": 110, "RF0001": 55},
            },
        )

        row = query.scorecard_range(2025, 6, 7)[0]
        self.assertEqual(0, row["has_last_year"])
        self.assertIsNone(row["last_year_revenue"])
        # 2000 against a single month's 1100 would have indexed 1.82 and scored.
        self.assertEqual(0, row["revenue_vs_last_year_index"])
        self.assertEqual(0, row["score_revenue_vs_last_year"])
        self.assertEqual(0, row["score_gop_vs_last_year"])

    def test_core_scorecard_math_and_prior_year_join(self):
        result = query.scorecard(2025, 6)
        self.assertEqual(1, len(result))
        row = result[0]

        self.assertEqual(1200, row["actual_revenue"])
        self.assertEqual(1250, row["forecast_revenue"])
        self.assertEqual("certified_actual", row["period_status"])
        self.assertEqual("actual", row["data_basis"])
        self.assertEqual(1200, row["current_revenue"])
        self.assertEqual(1100, row["last_year_revenue"])
        self.assertAlmostEqual(0.30, row["actual_gop_margin"])
        self.assertAlmostEqual(1.20, row["gop_margin_vs_budget_index"])
        self.assertAlmostEqual(5.0, row["actual_rooms_cpor"])
        self.assertAlmostEqual(2.0, row["actual_rooms_labor_cpor"])
        self.assertAlmostEqual(1.0, row["rooms_labor_cpor_vs_budget_index"])
        self.assertAlmostEqual(0.55, row["flow_through"])
        self.assertAlmostEqual(0.55, row["gop_efficiency"])
        self.assertEqual("YES", row["flow_through_achieved"])
        self.assertEqual(7, row["financial_score"])
        self.assertEqual(7, row["overall_score"])
        self.assertEqual(11, row["overall_score_possible"])
        self.assertIsNone(row["revpar_index"])

    def test_open_period_uses_one_complete_forecast_scenario(self):
        storage.set_period_status(2025, 6, "open", "forecast remains primary")
        row = query.scorecard(2025, 6)[0]

        self.assertEqual("open", row["period_status"])
        self.assertEqual("forecast", row["data_basis"])
        self.assertEqual(1250, row["current_revenue"])
        self.assertEqual(375, row["current_gop"])
        self.assertEqual(510, row["current_rooms_expense"])
        self.assertEqual(205, row["current_rooms_labor"])
        self.assertEqual(102, row["current_occupied_rooms"])
        self.assertAlmostEqual(0.50, row["flow_through"])

    def test_forecast_fingerprint_tracks_seen_without_false_change(self):
        row = financial_row(2026, "forecast", "TOTOPRV", amt=1500)
        with mock.patch("wrightbi.storage._now", return_value="2026-07-03T12:00:00+00:00"):
            storage.upsert_financial([row])
        with mock.patch("wrightbi.storage._now", return_value="2026-07-10T12:00:00+00:00"):
            storage.upsert_financial([row])

        con = storage.connect(read_only=True)
        freshness = con.execute("""
            SELECT last_seen_at, last_changed_at
            FROM forecast_freshness
            WHERE site_tag = '079' AND year = 2026 AND month = 6
        """).fetchone()
        con.close()
        self.assertEqual("2026-07-10T12:00:00+00:00", freshness[0])
        self.assertEqual("2026-07-03T12:00:00+00:00", freshness[1])

        changed = {**row, "amt": 1600}
        with mock.patch("wrightbi.storage._now", return_value="2026-07-17T12:00:00+00:00"):
            storage.upsert_financial([changed])
        con = storage.connect(read_only=True)
        last_changed = con.execute("""
            SELECT last_changed_at FROM forecast_freshness
            WHERE site_tag = '079' AND year = 2026 AND month = 6
        """).fetchone()[0]
        con.close()
        self.assertEqual("2026-07-17T12:00:00+00:00", last_changed)

    def test_periods_expose_certification_status(self):
        periods = query.periods()

        self.assertEqual(2, len(periods))
        current = next(p for p in periods if p["year"] == 2025)
        prior = next(p for p in periods if p["year"] == 2024)
        self.assertEqual("certified_actual", current["period_status"])
        self.assertEqual("actual", current["data_basis"])
        self.assertIsNotNone(current["certified_at"])
        self.assertEqual("open", prior["period_status"])
        self.assertEqual("forecast", prior["data_basis"])

    def test_certify_through_marks_loaded_history(self):
        original_certified_at = next(
            p for p in query.periods() if p["year"] == 2025
        )["certified_at"]
        with mock.patch("wrightbi.storage._now", return_value="2099-01-01T00:00:00Z"):
            count = storage.certify_through(2025, 6, "historical close")
        periods = query.periods()

        self.assertEqual(2, count)
        self.assertTrue(all(p["period_status"] == "certified_actual" for p in periods))
        self.assertTrue(all(p["data_basis"] == "actual" for p in periods))
        current = next(p for p in periods if p["year"] == 2025)
        prior = next(p for p in periods if p["year"] == 2024)
        self.assertEqual(original_certified_at, current["certified_at"])
        self.assertEqual("2099-01-01T00:00:00Z", prior["certified_at"])

    def test_recreating_views_is_idempotent(self):
        query.create_views()
        query.create_views()
        self.assertEqual(1, len(query.scorecard(2025, 6)))

    def test_hotel_filter(self):
        hotel_id = query.scorecard(2025, 6)[0]["hotel_id"]
        self.assertEqual(1, len(query.scorecard(2025, 6, hotel_id)))
        self.assertEqual([], query.scorecard(2025, 6, hotel_id + 1))

    def test_scorecard_history_reads_the_year_with_one_query(self):
        storage.upsert_financial([
            financial_row(2025, "actual", "TOTOPRV", amt=1300, month=7),
            financial_row(2025, "budget", "TOTOPRV", amt=1250, month=7),
            financial_row(2025, "forecast", "TOTOPRV", amt=1325, month=7),
        ])
        storage.set_period_status(2025, 7, "certified_actual", "test close")

        statements = []
        connection = storage.connect(read_only=True)
        connection.set_trace_callback(statements.append)
        with mock.patch("wrightbi.query.storage.connect", return_value=connection):
            rows = query.scorecard_history(2025)

        selects = [
            statement for statement in statements
            if statement.lstrip().upper().startswith("SELECT")
        ]
        self.assertEqual([6, 7], sorted({row["month"] for row in rows}))
        self.assertEqual(1, len(selects))

    def test_daily_pulse_math_and_scenario_window_replacement(self):
        day = "2026-07-14"
        for row in (
            daily_row("actual", 100, 80, 8000),
            daily_row("budget", 100, 70, 7000),
            daily_row("forecast", 100, 75, 7875),
        ):
            storage.replace_room_daily(
                "079", day, day, row["scenario"], [row]
            )

        result = query.daily_pulse(day, day)
        self.assertEqual(1, len(result))
        row = result[0]
        self.assertAlmostEqual(.80, row["actual_occupancy"])
        self.assertAlmostEqual(100, row["actual_adr"])
        self.assertAlmostEqual(80, row["actual_revpar"])
        self.assertAlmostEqual(5, row["occupied_rooms_vs_forecast"])
        self.assertAlmostEqual(.05, row["occupancy_vs_forecast"])
        self.assertAlmostEqual(-5, row["adr_vs_forecast"])
        self.assertAlmostEqual(1.25, row["revpar_vs_forecast"])
        self.assertAlmostEqual(1000, row["rooms_revenue_vs_budget"])

        corrected = daily_row("actual", 100, 82, 8200)
        storage.replace_room_daily("079", day, day, "actual", [corrected])
        refreshed = query.daily_pulse(day, day)[0]
        self.assertEqual(82, refreshed["actual_occupied_rooms"])
        self.assertEqual(70, refreshed["budget_occupied_rooms"])
        con = storage.connect(read_only=True)
        count = con.execute("SELECT COUNT(*) FROM fact_room_daily").fetchone()[0]
        con.close()
        self.assertEqual(3, count)

    def test_latest_daily_date_returns_newest_active_night(self):
        self.assertIsNone(query.latest_daily_date())
        for day in ("2026-07-13", "2026-07-14", "2026-07-15"):
            storage.replace_room_daily(
                "079", day, day, "actual",
                [daily_row("actual", 100, 80, 8000, date=day)],
            )
        self.assertEqual("2026-07-15", query.latest_daily_date())

    def test_latest_daily_date_ignores_forward_forecast_and_budget(self):
        # Forecast runs forward past today so the drill-down calendar can show
        # rooms still to be sold, and budget covers the whole year. Neither is
        # an operating night: anchoring the daily view on them showed every
        # hotel as incomplete on a future date.
        for day in ("2026-07-27", "2026-07-28"):
            storage.replace_room_daily(
                "079", day, day, "actual",
                [daily_row("actual", 100, 80, 8000, date=day)],
            )
        for day in ("2026-08-30", "2026-08-31"):
            storage.replace_room_daily(
                "079", day, day, "forecast",
                [daily_row("forecast", 100, 75, 7500, date=day)],
            )
        storage.replace_room_daily(
            "079", "2026-12-31", "2026-12-31", "budget",
            [daily_row("budget", 100, 70, 7000, date="2026-12-31")],
        )

        self.assertEqual("2026-07-28", query.latest_daily_date())
        self.assertEqual("2026-07-28", query.latest_daily_date(1))

    def test_latest_daily_date_waits_for_a_majority_of_hotels(self):
        # A refresh works through hotels one at a time. The first to land must
        # not drag the portfolio view onto a night nobody else has.
        storage.upsert_financial([{
            "site_tag": "054", "site_name": "Second Hotel",
            "item_tag": "TOTOPRV", "description": "Revenue",
            "account_number": "", "stat_account": "",
            "year": 2026, "month": 7, "scenario": "actual",
            "stat": None, "amt": 10, "source": "test",
        }])
        for site in ("079", "054"):
            storage.replace_room_daily(
                site, "2026-07-27", "2026-07-27", "actual",
                [daily_row("actual", 100, 80, 8000,
                           site_tag=site, date="2026-07-27")],
            )
        storage.replace_room_daily(
            "079", "2026-07-28", "2026-07-28", "actual",
            [daily_row("actual", 100, 80, 8000, date="2026-07-28")],
        )

        # 1 of 2 is not a majority, so the portfolio holds at the 27th.
        self.assertEqual("2026-07-27", query.latest_daily_date())
        # That hotel's own drill-down still opens on its newest night.
        self.assertEqual("2026-07-28", query.latest_daily_date(1))

        storage.replace_room_daily(
            "054", "2026-07-28", "2026-07-28", "actual",
            [daily_row("actual", 100, 80, 8000,
                       site_tag="054", date="2026-07-28")],
        )
        self.assertEqual("2026-07-28", query.latest_daily_date())

    def test_latest_night_coverage_reports_a_partial_feed(self):
        # One hotel racing ahead of the rest is what a half-finished refresh
        # looks like, and it must not read as a complete night.
        storage.replace_room_daily(
            "079", "2026-07-27", "2026-07-27", "actual",
            [daily_row("actual", 100, 80, 8000, date="2026-07-27")],
        )
        complete = query.latest_night_coverage()
        self.assertEqual("2026-07-27", complete["date"])
        self.assertTrue(complete["complete"])

        storage.upsert_financial([{
            "site_tag": "054", "site_name": "Second Hotel",
            "item_tag": "TOTOPRV", "description": "Revenue",
            "account_number": "", "stat_account": "",
            "year": 2026, "month": 7, "scenario": "actual",
            "stat": None, "amt": 10, "source": "test",
        }])
        storage.replace_room_daily(
            "079", "2026-07-28", "2026-07-28", "actual",
            [daily_row("actual", 100, 80, 8000, date="2026-07-28")],
        )
        partial = query.latest_night_coverage()
        self.assertEqual("2026-07-28", partial["date"])
        self.assertEqual(1, partial["posted"])
        self.assertEqual(2, partial["active"])
        self.assertFalse(partial["complete"])
    def test_daily_pulse_nets_out_of_order_rooms_into_sellable_inventory(self):
        day = "2026-07-14"
        storage.replace_room_daily("079", day, day, "actual", [
            daily_row("actual", 124, 80, 8000, out_of_order=35),
        ])

        row = query.daily_pulse(day, day)[0]
        self.assertEqual(35, row["actual_out_of_order_rooms"])
        self.assertEqual(89, row["actual_sellable_rooms"])
        # Occupancy stays on full inventory; sellable occupancy is the extra
        # read, so an out-of-order night is not mistaken for weak demand.
        self.assertAlmostEqual(80 / 124, row["actual_occupancy"])
        self.assertAlmostEqual(80 / 89, row["actual_sellable_occupancy"])

    def test_daily_pulse_rejects_a_negative_out_of_order_count(self):
        """ProfitSword returns negative I00636 on forward forecast nights, where
        it is an adjustment line rather than an inventory count. Subtracting it
        would report more sellable rooms than the hotel physically has."""
        day = "2026-07-14"
        storage.replace_room_daily("079", day, day, "actual", [
            daily_row("actual", 124, 80, 8000, out_of_order=-38),
        ])

        row = query.daily_pulse(day, day)[0]
        self.assertIsNone(row["actual_out_of_order_rooms"])
        self.assertIsNone(row["actual_sellable_rooms"])
        self.assertIsNone(row["actual_sellable_occupancy"])

    def test_daily_pulse_reports_uncollected_out_of_order_rooms_as_unknown(self):
        """Rows loaded before I00636 collection must not read as zero."""
        day = "2026-07-14"
        storage.replace_room_daily("079", day, day, "actual", [
            daily_row("actual", 124, 80, 8000),
        ])

        row = query.daily_pulse(day, day)[0]
        self.assertIsNone(row["actual_out_of_order_rooms"])
        self.assertIsNone(row["actual_sellable_rooms"])
        self.assertIsNone(row["actual_sellable_occupancy"])

    @unittest.skipIf(sqlite3.sqlite_version_info < (3, 35),
                     "ALTER TABLE DROP COLUMN needs SQLite 3.35")
    def test_daily_pulse_survives_an_artifact_without_the_out_of_order_column(self):
        """Served artifacts are read-only and never migrated in the web app."""
        day = "2026-07-14"
        storage.replace_room_daily("079", day, day, "actual", [
            daily_row("actual", 124, 80, 8000, out_of_order=35),
        ])
        con = storage.connect()
        con.execute("ALTER TABLE fact_room_daily DROP COLUMN out_of_order_rooms")
        con.commit()
        con.close()

        row = query.daily_pulse(day, day)[0]
        self.assertEqual(80, row["actual_occupied_rooms"])
        self.assertIsNone(row["actual_out_of_order_rooms"])
        self.assertIsNone(row["actual_sellable_rooms"])

    def test_cpor_catalog_and_weighted_multi_month_range(self):
        rows = []
        for month, actual_cost, budget_cost, actual_rooms, budget_rooms in (
            (7, 100, 90, 10, 10),
            (8, 300, 240, 90, 80),
        ):
            rows.extend([
                financial_row(2025, "actual", "I00052", amt=actual_cost,
                              month=month, description="Cleaning Supplies"),
                financial_row(2025, "budget", "I00052", amt=budget_cost,
                              month=month, description="Cleaning Supplies"),
                financial_row(2025, "actual", "RF0001", stat=actual_rooms, month=month),
                financial_row(2025, "budget", "RF0001", stat=budget_rooms, month=month),
                financial_row(2024, "actual", "I00052", amt=80, month=month,
                              description="Cleaning Supplies"),
                financial_row(2024, "actual", "RF0001", stat=20, month=month),
            ])
            storage.set_period_status(2025, month, "certified_actual", "test close")
        storage.upsert_financial(rows)

        items = query.cpor_items(2025)
        cleaning = next(item for item in items if item["item_tag"] == "I00052")
        self.assertEqual("Cleaning supplies", cleaning["display_name"])
        self.assertTrue(cleaning["is_favorite"])

        row = query.cpor(2025, 7, 8, ["I00052"])[0]
        self.assertEqual(400, row["current_cost"])
        self.assertEqual(100, row["current_rooms"])
        self.assertAlmostEqual(4.0, row["current_cpor"])
        self.assertAlmostEqual(330 / 90, row["budget_cpor"])
        self.assertAlmostEqual(4.0, row["prior_year_cpor"])

    def test_cpor_rejects_total_combined_with_another_item(self):
        with self.assertRaisesRegex(ValueError, "double count"):
            query.cpor(2025, 6, 6, ["TOTRMEX", "I00052"])

    def test_cpor_marks_partial_multi_month_inputs_unavailable(self):
        rows = []
        for month in (7, 8):
            rows.extend([
                financial_row(2025, "actual", "I00888", amt=100, month=month),
                financial_row(2025, "actual", "RF0001", stat=20, month=month),
                financial_row(2025, "budget", "RF0001", stat=20, month=month),
                financial_row(2024, "actual", "I00888", amt=80, month=month),
                financial_row(2024, "actual", "RF0001", stat=20, month=month),
            ])
            storage.set_period_status(2025, month, "certified_actual", "test close")
        rows.append(financial_row(
            2025, "budget", "I00888", amt=90, month=7
        ))
        storage.upsert_financial(rows)

        row = query.cpor(2025, 7, 8, ["I00888"])[0]

        self.assertTrue(row["current_complete"])
        self.assertFalse(row["budget_complete"])
        self.assertTrue(row["prior_year_complete"])
        self.assertEqual(5, row["current_cpor"])
        self.assertIsNone(row["budget_cost"])
        self.assertIsNone(row["budget_rooms"])
        self.assertIsNone(row["budget_cpor"])
        self.assertIsNone(row["cost_variance"])

    def test_hotel_workspace_uses_mixed_basis_and_requires_complete_ranges(self):
        rows = []
        for month, actual, forecast, budget, prior in (
            (6, 100, 120, 90, 80),
            (7, 150, 200, 180, 170),
        ):
            for scenario, amount in (
                ("actual", actual), ("forecast", forecast), ("budget", budget),
            ):
                rows.append(financial_row(
                    2025, scenario, "I00052", amt=amount, month=month,
                    description="Cleaning Supplies", account_number="600100",
                ))
            rows.append(financial_row(
                2024, "actual", "I00052", amt=prior, month=month,
                description="Cleaning Supplies", account_number="600100",
            ))
        rows.extend([
            financial_row(
                2025, "actual", "I00999", amt=25, month=6,
                description="Partial Account", account_number="699999",
            ),
            financial_row(
                2025, "budget", "I00999", amt=20, month=6,
                description="Partial Account", account_number="699999",
            ),
        ])
        for scenario, values in (
            ("actual", (1300, 325, 520, 210, 104)),
            ("forecast", (1400, 350, 530, 215, 106)),
            ("budget", (1250, 300, 500, 200, 100)),
        ):
            for tag, amount in zip(
                ("TOTOPRV", "TOTGOP", "TOTRMEX", "TOTRMPY", "RF0001"),
                values,
            ):
                rows.append(financial_row(
                    2025, scenario, tag, month=7,
                    stat=amount if tag == "RF0001" else None,
                    amt=None if tag == "RF0001" else amount,
                ))
        storage.upsert_financial(rows)
        storage.set_period_status(2025, 7, "open", "forecast month")
        hotel_id = query.scorecard(2025, 6)[0]["hotel_id"]

        result = query.hotel_workspace(hotel_id, 2025, 6, 7)

        self.assertEqual("mixed", result["range"]["data_basis"])
        self.assertEqual(2, result["range"]["selected_month_count"])
        self.assertEqual([6, 7], [row["month"] for row in result["months"]])
        cleaning = next(
            row for row in result["line_items"] if row["item_tag"] == "I00052"
        )
        self.assertEqual(300, cleaning["current_amount"])
        self.assertEqual(270, cleaning["budget_amount"])
        self.assertEqual(250, cleaning["prior_year_amount"])
        self.assertEqual(30, cleaning["variance_to_budget"])
        self.assertEqual(50, cleaning["variance_to_prior_year"])
        partial = next(
            row for row in result["line_items"] if row["item_tag"] == "I00999"
        )
        self.assertIsNone(partial["current_amount"])
        self.assertIsNone(partial["budget_amount"])
        self.assertIsNone(partial["variance_to_budget"])

    def test_negative_revenue_uses_flex_efficiency(self):
        rows = [
            financial_row(2025, "actual", "TOTOPRV", amt=800, site_tag="080"),
            financial_row(2025, "budget", "TOTOPRV", amt=1000, site_tag="080"),
            financial_row(2025, "actual", "TOTGOP", amt=160, site_tag="080"),
            financial_row(2025, "budget", "TOTGOP", amt=250, site_tag="080"),
        ]
        storage.upsert_financial(rows)
        row = next(r for r in query.scorecard(2025, 6) if r["site_tag"] == "080")

        self.assertAlmostEqual(0.45, row["flow_through"])
        self.assertAlmostEqual(0.55, row["gop_efficiency"])
        self.assertEqual("YES", row["flow_through_achieved"])

    def test_flat_revenue_has_no_efficiency_score(self):
        rows = [
            financial_row(2025, "actual", "TOTOPRV", amt=1050, site_tag="081"),
            financial_row(2025, "budget", "TOTOPRV", amt=1000, site_tag="081"),
            financial_row(2025, "actual", "TOTGOP", amt=260, site_tag="081"),
            financial_row(2025, "budget", "TOTGOP", amt=250, site_tag="081"),
        ]
        storage.upsert_financial(rows)
        row = next(r for r in query.scorecard(2025, 6) if r["site_tag"] == "081")

        self.assertIsNone(row["gop_efficiency"])
        self.assertEqual(0, row["score_gop_efficiency"])
        self.assertEqual("YES", row["flow_through_achieved"])

    def test_guest_scores_feed_overall_score(self):
        storage.upsert_guest_scores([
            {
                "site_tag": "079", "site_name": "Test Hotel 079",
                "year": 2025, "month": 6,
                "description": "Primary Metric - Intent to Recommend (Property)",
                "score": 75, "quantity": 20, "benchmark_score": 70,
                "benchmark_quantity": 100, "source": "test",
            },
            {
                "site_tag": "079", "site_name": "Test Hotel 079",
                "year": 2025, "month": 6, "description": "Stay Score",
                "score": 85, "quantity": 20, "benchmark_score": 80,
                "benchmark_quantity": 100, "source": "test",
            },
        ])
        row = query.scorecard(2025, 6)[0]

        self.assertEqual(75, row["intent_to_recommend_score"])
        self.assertEqual(85, row["stay_score"])
        self.assertEqual(1, row["score_intent_to_recommend"])
        self.assertEqual(1, row["score_stay"])
        self.assertEqual(9, row["overall_score"])
        outlook = query.outlook(2025, 6, 6)[0]
        self.assertEqual(75, outlook["intent_to_recommend_score"])
        self.assertEqual(70, outlook["intent_to_recommend_benchmark"])
        self.assertEqual(85, outlook["stay_score"])
        self.assertEqual(80, outlook["stay_score_benchmark"])


if __name__ == "__main__":
    unittest.main()


def market_row(str_number, grain, period_start, period_end, year, month,
               revpar_index=100.0):
    return {
        "str_number": str_number, "hotel_name": f"Hotel {str_number}",
        "grain": grain, "year": year, "month": month,
        "period_start": period_start, "period_end": period_end,
        "occupancy": 65.0, "occupancy_change_pct": 2.0,
        "compset_occupancy": 60.0, "compset_occupancy_change_pct": 1.0,
        "occupancy_index": 108.3, "occupancy_index_change_pct": 1.0,
        "occupancy_rank": "2 of 7",
        "adr": 150.0, "adr_change_pct": 3.0,
        "compset_adr": 140.0, "compset_adr_change_pct": 1.5,
        "adr_index": 107.1, "adr_index_change_pct": 1.4, "adr_rank": "3 of 7",
        "revpar": 97.5, "revpar_change_pct": 5.1,
        "compset_revpar": 84.0, "compset_revpar_change_pct": 2.6,
        "revpar_index": revpar_index, "revpar_index_change_pct": 2.4,
        "revpar_rank": "1 of 7",
    }


class MarketQueryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(
            os.environ, {"WRIGHTBI_DB": os.path.join(self.temp.name, "mkt.db")}
        )
        self.env.start()
        storage.init_db()
        con = storage.connect()
        con.execute(
            "INSERT INTO dim_hotel(name, profitsword_site_tag) VALUES(?,?)",
            ("AAA - Active Hotel", "079"))
        con.execute(
            "INSERT INTO dim_hotel(name, profitsword_site_tag, is_active) "
            "VALUES(?,?,0)", ("zZZ - Closed Hotel", "080"))
        con.commit(); con.close()
        rows = []
        for week_index in range(3):
            start = f"2026-06-{7 + week_index * 7:02d}"
            end = f"2026-06-{13 + week_index * 7:02d}"
            rows.append(market_row(
                "6004", "week", start, end, 2026, 6,
                revpar_index=100.0 + week_index))
            rows.append(market_row("9999", "week", start, end, 2026, 6))
        rows.append(market_row("6004", "month", "2026-05-01", "2026-05-31",
                               2026, 5))
        rows.append(market_row("6004", "ytd", "2026-01-01", "2026-05-31",
                               2026, 5))
        storage.upsert_market(rows, {"6004": "079", "9999": "080"})

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_market_periods_exclude_inactive_hotels_and_sort_newest_first(self):
        periods = query.market_periods()
        self.assertEqual(5, len(periods))
        self.assertEqual("2026-06-27", periods[0]["period_end"])
        self.assertTrue(all(p["hotel_count"] == 1 for p in periods))
        grains = {p["grain"] for p in periods}
        self.assertEqual({"week", "month", "ytd"}, grains)

    def test_market_returns_one_period_for_active_hotels(self):
        rows = query.market("week", "2026-06-27")
        self.assertEqual(1, len(rows))
        row = rows[0]
        self.assertEqual("AAA - Active Hotel", row["hotel_name"])
        self.assertAlmostEqual(102.0, row["revpar_index"])
        self.assertEqual("1 of 7", row["revpar_rank"])
        self.assertAlmostEqual(84.0, row["compset_revpar"])
        self.assertEqual([], query.market("week", "2020-01-04"))
        with self.assertRaises(ValueError):
            query.market("mtd", "2026-06-27")

    def test_market_trend_windows_latest_periods_in_order(self):
        rows = query.market_trend("week", periods=2)
        self.assertEqual(2, len(rows))
        self.assertEqual(["2026-06-20", "2026-06-27"],
                         [row["period_end"] for row in rows])
        self.assertEqual(
            1, len(query.market_trend("week", hotel_id=1, periods=1)))


    def test_market_hotel_combines_series_and_windowed_revenue(self):
        con = storage.connect()
        for day, revenue in (("2026-06-21", 1000), ("2026-06-22", 1100)):
            for scenario, factor in (("actual", 1.0), ("budget", 0.9), ("forecast", 0.95)):
                con.execute("""
                    INSERT INTO fact_room_daily
                        (hotel_id, site_tag, date, scenario, available_rooms,
                         occupied_rooms, rooms_revenue, source, loaded_at)
                    VALUES (1, '079', ?, ?, 100, 80, ?, 'test', '2026-07-16')
                """, (day, scenario, revenue * factor))
        con.commit(); con.close()
        result = query.market_hotel(1, "week", 3)
        self.assertEqual(3, len(result["market"]))
        self.assertEqual(1, len(result["revenue"]))
        window = result["revenue"][0]
        self.assertEqual("2026-06-21", window["period_start"])
        self.assertEqual(7, window["period_days"])
        self.assertAlmostEqual(2100.0, window["actual_rooms_revenue"])
        self.assertAlmostEqual(1890.0, window["budget_rooms_revenue"])
        self.assertAlmostEqual(1995.0, window["forecast_rooms_revenue"])
        self.assertEqual(2, window["actual_days_with_data"])
        with self.assertRaises(ValueError):
            query.market_hotel(1, "bogus", 3)
