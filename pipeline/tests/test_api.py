import datetime
import json
import os
import tempfile
import unittest
from unittest import mock

from wrightbi import config, hosting, query, storage
from wrightbi.api import create_app


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(
            os.environ, {"WRIGHTBI_DB": os.path.join(self.temp.name, "api.db")}
        )
        self.env.start()
        storage.init_db()
        query.create_views()
        storage.upsert_financial([{
            "site_tag": "079",
            "site_name": "Test Hotel",
            "item_tag": "TOTOPRV",
            "description": "Revenue",
            "account_number": "",
            "stat_account": "",
            "year": 2025,
            "month": 6,
            "scenario": "actual",
            "stat": None,
            "amt": 1000,
            "source": "test",
        }])
        self.client = create_app({"TESTING": True}).test_client()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_health(self):
        response = self.client.get("/healthz")
        self.assertEqual(200, response.status_code)
        self.assertEqual({"status": "ok"}, response.get_json())
        self.assertEqual(200, self.client.get("/readyz").status_code)

    def test_hosted_health_reports_artifact_generation(self):
        artifact = {
            "mode": "gcs", "status": "ready",
            "generation": "42", "updated_at": "2026-07-15T18:00:00+00:00",
        }
        with mock.patch.object(
            hosting, "hosted_artifact_status", return_value=artifact
        ):
            response = self.client.get("/healthz")

        self.assertEqual(200, response.status_code)
        self.assertEqual(artifact, response.get_json()["artifact"])

    def test_dashboard_shell(self):
        response = self.client.get("/")
        self.assertEqual(200, response.status_code)
        self.assertIn(b"Wright.BI", response.data)
        self.assertIn(b'data-view="daily"', response.data)
        self.assertIn(b'id="dailyPanel"', response.data)
        self.assertIn(b'id="dailyDrillDialog"', response.data)
        self.assertIn(b'id="detailFromMonth"', response.data)
        self.assertIn(b'id="detailLineBody"', response.data)
        self.assertIn(b'id="detailRevparIndex"', response.data)
        self.assertIn(b'id="cporPanel"', response.data)
        self.assertIn(b'id="cporCatalog"', response.data)
        self.assertIn(b'id="cporTableBody"', response.data)
        self.assertIn(b"Last night", response.data)
        self.assertNotIn(b'id="authButton"', response.data)

    def test_favicon_probe_is_empty_without_error(self):
        response = self.client.get("/favicon.ico")
        self.assertEqual(204, response.status_code)
        self.assertEqual(b"", response.data)

    def test_dashboard_mockups_are_disabled_by_default(self):
        response = self.client.get("/mockups")
        self.assertEqual(404, response.status_code)

    def test_dashboard_mockups_shell_when_enabled(self):
        client = create_app({
            "TESTING": True,
            "MOCKUPS_ENABLED": True,
        }).test_client()
        response = client.get("/mockups")
        self.assertEqual(200, response.status_code)
        self.assertIn(b"Financial workspace concepts", response.data)
        self.assertIn(b"Hotel by month outlook", response.data)
        self.assertIn(b"Forecast freshness", response.data)
        self.assertIn(b"Starting month", response.data)
        self.assertIn(b"Actual and forecast dollars for 2026", response.data)

        risk_response = client.get("/mockups?view=risk")
        self.assertIn(b'id="view-outlook" hidden', risk_response.data)
        self.assertIn(b'id="view-risk">', risk_response.data)



    def test_market_endpoints_contract(self):
        con = storage.connect()
        cols = ("hotel_id, str_number, grain, year, month, period_start, "
                "period_end, revpar_index, revpar_rank")
        con.execute(f"""
            INSERT INTO fact_market ({cols})
            VALUES (1, '6004', 'week', 2026, 6, '2026-06-21', '2026-06-27',
                    103.2, '1 of 7')
        """)
        con.commit(); con.close()
        periods = self.client.get("/api/v1/market/periods").get_json()
        self.assertEqual(1, periods["meta"]["count"])
        self.assertEqual("week", periods["data"][0]["grain"])
        market = self.client.get(
            "/api/v1/market?grain=week&period_end=2026-06-27").get_json()
        self.assertEqual(1, market["meta"]["count"])
        self.assertEqual(103.2, market["data"][0]["revpar_index"])
        self.assertEqual(
            "base_100_points", market["meta"]["units"]["indexes"])
        trend = self.client.get("/api/v1/market/trend?grain=week").get_json()
        self.assertEqual(1, trend["meta"]["count"])
        self.assertEqual(13, trend["meta"]["periods"])
        bad = self.client.get("/api/v1/market?grain=nope&period_end=2026-06-27")
        self.assertEqual(400, bad.status_code)
        missing = self.client.get("/api/v1/market")
        self.assertEqual(400, missing.status_code)


    def test_missing_database_health_does_not_create_file(self):
        missing = os.path.join(self.temp.name, "missing.db")
        with mock.patch.dict(os.environ, {"WRIGHTBI_DB": missing}):
            response = create_app({"TESTING": True}).test_client().get("/healthz")
        self.assertEqual(503, response.status_code)
        self.assertFalse(os.path.exists(missing))

    def test_scorecard_requires_period(self):
        response = self.client.get("/api/v1/scorecard")
        self.assertEqual(400, response.status_code)
        self.assertEqual("invalid_request", response.get_json()["error"]["code"])

    def test_scorecard_returns_json_contract(self):
        response = self.client.get("/api/v1/scorecard?year=2025&month=6")
        self.assertEqual(200, response.status_code)
        body = response.get_json()
        self.assertEqual(1, body["meta"]["count"])
        self.assertEqual(1000, body["data"][0]["actual_revenue"])

    def test_scorecard_history_returns_year_contract(self):
        response = self.client.get("/api/v1/scorecard/history?year=2025")
        self.assertEqual(200, response.status_code)
        body = response.get_json()
        self.assertEqual(1, body["meta"]["count"])
        self.assertEqual(2025, body["meta"]["year"])

    def test_daily_pulse_returns_actual_forecast_and_budget_contract(self):
        day = "2026-07-14"
        for scenario, occupied, revenue in (
            ("actual", 80, 8000),
            ("budget", 70, 7000),
            ("forecast", 75, 7875),
        ):
            storage.replace_room_daily("079", day, day, scenario, [{
                "site_tag": "079", "site_name": "Test Hotel", "date": day,
                "scenario": scenario, "available_rooms": 100,
                "occupied_rooms": occupied, "rooms_revenue": revenue,
                "source_as_of": "Jul 15 2026 12:19PM", "source": "test",
            }])

        response = self.client.get(
            "/api/v1/daily?start=2026-07-14&end=2026-07-14"
        )
        self.assertEqual(200, response.status_code)
        body = response.get_json()
        self.assertEqual("actual_minus_comparison", body["meta"]["variance_semantics"])
        self.assertEqual("prior_day_snapshot", body["meta"]["forecast_baseline"])
        self.assertEqual("ratio", body["meta"]["occupancy_unit"])
        self.assertEqual(1, body["meta"]["count"])
        row = body["data"][0]
        self.assertAlmostEqual(.80, row["actual_occupancy"])
        self.assertAlmostEqual(5, row["occupied_rooms_vs_forecast"])
        self.assertAlmostEqual(1000, row["rooms_revenue_vs_budget"])

        too_wide = self.client.get(
            "/api/v1/daily?start=2026-07-01&end=2026-08-01"
        )
        self.assertEqual(400, too_wide.status_code)

    def test_outlook_returns_values_percentages_and_freshness_policy(self):
        rows = []
        for scenario, revenue, gop in (
            ("budget", 1000, 250),
            ("forecast", 1200, 270),
        ):
            for tag, amount in (("TOTOPRV", revenue), ("TOTGOP", gop)):
                rows.append({
                    "site_tag": "079", "site_name": "Test Hotel",
                    "item_tag": tag, "description": tag,
                    "account_number": "", "stat_account": "",
                    "year": 2025, "month": 6, "scenario": scenario,
                    "stat": None, "amt": amount, "source": "test",
                })
        storage.upsert_financial(rows)
        query.create_views()

        # As of May, June is a forward month: no actuals have landed in it yet,
        # so a changed forecast hash really does mean someone re-forecast it.
        response = self.client.get(
            "/api/v1/outlook?year=2025&start_month=6&end_month=6"
            "&as_of=2025-05-12"
        )
        self.assertEqual(200, response.status_code)
        body = response.get_json()
        self.assertEqual("Thursday", body["meta"]["forecast_policy"]["refresh_weekday"])
        self.assertEqual(14, body["meta"]["forecast_policy"]["confirmation_needed_after_days"])
        self.assertEqual(1, body["meta"]["count"])
        row = body["data"][0]
        self.assertEqual(1200, row["current_revenue"])
        self.assertEqual(200, row["revenue_variance"])
        self.assertAlmostEqual(.20, row["revenue_variance_percent"])
        self.assertTrue(row["forecast_refresh_required"])
        self.assertEqual("current", row["forecast_freshness_status"])

        # The in-progress month is exempt: ProfitSword rewrites its forecast
        # with actuals nightly, so the hash moves on its own and cannot show
        # whether a human touched it.
        in_progress = self.client.get(
            "/api/v1/outlook?year=2025&start_month=6&end_month=6"
            "&as_of=2025-06-12"
        ).get_json()["data"][0]
        self.assertFalse(in_progress["forecast_refresh_required"])
        self.assertEqual("not_required", in_progress["forecast_freshness_status"])

        invalid = self.client.get(
            "/api/v1/outlook?year=2025&start_month=7&end_month=6"
        )
        self.assertEqual(400, invalid.status_code)

    def test_hotel_workspace_returns_full_year_context_and_line_item_range(self):
        rows = []
        for scenario, amount in (("actual", 125), ("budget", 100)):
            rows.append({
                "site_tag": "079", "site_name": "Test Hotel",
                "item_tag": "I00052", "description": "Cleaning Supplies",
                "account_number": "600100", "stat_account": "",
                "year": 2025, "month": 6, "scenario": scenario,
                "stat": None, "amt": amount, "source": "test",
            })
        storage.upsert_financial(rows)
        storage.set_period_status(2025, 6, "certified_actual", "test close")
        hotel_id = query.hotels()[0]["hotel_id"]

        response = self.client.get(
            f"/api/v1/hotel-workspace?hotel_id={hotel_id}&year=2025"
            "&start_month=6&end_month=6&as_of=2025-06-12"
        )

        self.assertEqual(200, response.status_code)
        body = response.get_json()
        self.assertEqual("item_tag", body["meta"]["line_item_identity"])
        self.assertEqual("full_year", body["meta"]["month_context"])
        self.assertEqual(1, len(body["data"]["months"]))
        line = body["data"]["line_items"][0]
        self.assertEqual("I00052", line["item_tag"])
        self.assertEqual(125, line["current_amount"])
        self.assertEqual(25, line["variance_to_budget"])

        invalid = self.client.get(
            f"/api/v1/hotel-workspace?hotel_id={hotel_id}&year=2025"
            "&start_month=7&end_month=6"
        )
        self.assertEqual(400, invalid.status_code)

    def test_cpor_catalog_and_range_contract(self):
        rows = []
        for scenario, cost, rooms in (("actual", 100, 20), ("budget", 90, 18)):
            rows.extend([{
                "site_tag": "079", "site_name": "Test Hotel",
                "item_tag": "I00052", "description": "Cleaning Supplies",
                "account_number": "", "stat_account": "",
                "year": 2025, "month": 6, "scenario": scenario,
                "stat": None, "amt": cost, "source": "test",
            }, {
                "site_tag": "079", "site_name": "Test Hotel",
                "item_tag": "RF0001", "description": "Occupied Rooms",
                "account_number": "", "stat_account": "",
                "year": 2025, "month": 6, "scenario": scenario,
                "stat": rooms, "amt": None, "source": "test",
            }])
        storage.upsert_financial(rows)
        storage.set_period_status(2025, 6, "certified_actual", "test close")

        catalog = self.client.get("/api/v1/cpor/items?year=2025").get_json()
        self.assertEqual("I00052", catalog["data"][0]["item_tag"])
        response = self.client.get(
            "/api/v1/cpor?year=2025&start_month=6&end_month=6&item_tag=I00052"
        )
        self.assertEqual(200, response.status_code)
        body = response.get_json()
        self.assertEqual("sum_cost_divided_by_sum_occupied_rooms", body["meta"]["calculation"])
        self.assertEqual("actual", body["meta"]["data_basis"])
        self.assertAlmostEqual(5.0, body["data"][0]["current_cpor"])

        invalid = self.client.get(
            "/api/v1/cpor?year=2025&start_month=6&end_month=6"
            "&item_tag=TOTRMEX&item_tag=I00052"
        )
        self.assertEqual(400, invalid.status_code)

    def test_pace_comparison_preserves_zero_row_cancellation(self):
        prior = [{
            "site_tag": "079", "site_name": "Test Hotel",
            "as_of_date": "2026-07-01", "stay_date": "2026-08-01",
            "booking_status": "Definite", "room_nights": 10,
            "room_revenue": 1200, "source_record_count": 1,
            "source": "test",
        }]
        storage.replace_sales_pace(
            "079", "2026-07-01", "2026-08-01", "2026-08-31", prior
        )
        storage.replace_sales_pace(
            "079", "2026-07-14", "2026-08-01", "2026-08-31", []
        )
        query.create_views()

        response = self.client.get(
            "/api/v1/pace?start=2026-08-01&end=2026-08-31"
            "&as_of=2026-07-14&compare_as_of=2026-07-01"
        )
        self.assertEqual(200, response.status_code)
        row = response.get_json()["data"][0]
        self.assertTrue(row["comparison_available"])
        self.assertEqual(0, row["room_nights"])
        self.assertEqual(10, row["previous_room_nights"])
        self.assertEqual(-10, row["pickup_room_nights"])

        snapshots = self.client.get("/api/v1/pace/snapshots").get_json()
        self.assertEqual(2, snapshots["meta"]["count"])

    def test_pace_rejects_invalid_snapshot_order(self):
        response = self.client.get(
            "/api/v1/pace?start=2026-08-01&end=2026-08-31"
            "&as_of=2026-07-01&compare_as_of=2026-07-14"
        )
        self.assertEqual(400, response.status_code)

    def test_hotel_and_period_filters(self):
        hotels = self.client.get("/api/v1/hotels").get_json()
        periods = self.client.get("/api/v1/periods").get_json()
        self.assertEqual(1, hotels["meta"]["count"])
        self.assertEqual([{
            "certified_at": None,
            "data_basis": "forecast",
            "month": 6,
            "period_status": "open",
            "status_note": None,
            "year": 2025,
        }], periods["data"])

    def test_str_source_reports_new_files_waiting_in_the_drop_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            open(os.path.join(folder, "WrightInvestmentsInc_20260718.xlsx"), "w").close()
            open(os.path.join(folder, "WrightInvestmentsInc_20260725.xlsx"), "w").close()
            with mock.patch.dict(os.environ, {"WRIGHTBI_STR_DIR": folder}), \
                    mock.patch.object(
                        storage, "logged_pull_endpoints",
                        return_value={"file:WrightInvestmentsInc_20260718.xlsx"}):
                body = self.client.get("/api/v1/str/source").get_json()

        self.assertTrue(body["data"]["exists"])
        self.assertEqual(
            ["WrightInvestmentsInc_20260725.xlsx"], body["data"]["new_files"])
        self.assertEqual(
            "WrightInvestmentsInc_20260718.xlsx", body["data"]["latest_loaded"])
        self.assertTrue(body["meta"]["writable"])

    def test_str_refresh_loads_only_unaudited_files(self):
        with tempfile.TemporaryDirectory() as folder:
            open(os.path.join(folder, "WrightInvestmentsInc_20260718.xlsx"), "w").close()
            open(os.path.join(folder, "WrightInvestmentsInc_20260725.xlsx"), "w").close()
            parsed = [{
                "str_number": "6004", "hotel_name": "Test", "grain": "week",
                "year": 2026, "month": 7, "period_start": "2026-07-19",
                "period_end": "2026-07-25",
            }]
            with mock.patch.dict(os.environ, {"WRIGHTBI_STR_DIR": folder}), \
                    mock.patch.object(
                        storage, "logged_pull_endpoints",
                        return_value={"file:WrightInvestmentsInc_20260718.xlsx"}), \
                    mock.patch.object(storage, "upsert_market", return_value=(13, {})), \
                    mock.patch.object(storage, "log_pull"), \
                    mock.patch(
                        "wrightbi.sources.str_reports.decrypt_workbook",
                        return_value=object()), \
                    mock.patch(
                        "wrightbi.sources.str_reports.parse_workbook",
                        return_value=parsed), \
                    mock.patch.object(
                        config, "load",
                        return_value={"str": {"weekly_password": "x",
                                              "report_dir": folder, "hotels": []}}):
                response = self.client.post("/api/v1/str/refresh")

        body = response.get_json()
        self.assertEqual(200, response.status_code)
        self.assertEqual(
            ["WrightInvestmentsInc_20260718.xlsx"], body["data"]["already_loaded"])
        self.assertEqual(
            ["WrightInvestmentsInc_20260725.xlsx"],
            [entry["file"] for entry in body["data"]["loaded"]])
        self.assertEqual(13, body["data"]["rows"])
        self.assertIn("week ending 2026-07-25", body["data"]["message"])

    def str_refresh_with_publish(self, hosting_cfg, publish=None):
        """Run the STR button end to end with one new file waiting."""
        with tempfile.TemporaryDirectory() as folder:
            open(os.path.join(folder, "WrightInvestmentsInc_20260725.xlsx"), "w").close()
            parsed = [{
                "str_number": "6004", "hotel_name": "Test", "grain": "week",
                "year": 2026, "month": 7, "period_start": "2026-07-19",
                "period_end": "2026-07-25",
            }]
            publish = publish or mock.Mock(return_value={
                "bucket": "b", "object": "artifacts/wrightbi.db",
                "generation": "42", "size": 1024,
            })
            with mock.patch.object(storage, "logged_pull_endpoints", return_value=set()), \
                    mock.patch.object(storage, "upsert_market", return_value=(13, {})), \
                    mock.patch.object(storage, "log_pull"), \
                    mock.patch(
                        "wrightbi.sources.str_reports.decrypt_workbook",
                        return_value=object()), \
                    mock.patch(
                        "wrightbi.sources.str_reports.parse_workbook",
                        return_value=parsed), \
                    mock.patch.object(hosting, "publish_database", publish), \
                    mock.patch.object(
                        config, "load",
                        return_value={"str": {"weekly_password": "x",
                                              "report_dir": folder, "hotels": []},
                                      "hosting": hosting_cfg}):
                response = self.client.post("/api/v1/str/refresh")
        return response.get_json()["data"], publish

    def test_str_refresh_publishes_and_flags_a_partial_daily_night(self):
        # Only one hotel has posted for the newest night, which is what a
        # half-finished refresh looks like. Publish still happens, loudly.
        with mock.patch.object(query, "latest_night_coverage", return_value={
            "date": "2026-07-28", "posted": 1, "active": 11, "complete": False,
        }):
            body, publish = self.str_refresh_with_publish({"gcs_bucket": "b"})

        publish.assert_called_once_with("b", "artifacts/wrightbi.db")
        self.assertEqual("published", body["publish"]["status"])
        self.assertIn("1 of 11 hotels", body["message"])

    def test_str_refresh_publish_failure_keeps_the_local_ingest(self):
        broken = mock.Mock(side_effect=RuntimeError("upload timed out"))
        with mock.patch.object(query, "latest_night_coverage", return_value={
            "date": "2026-07-28", "posted": 11, "active": 11, "complete": True,
        }):
            body, _ = self.str_refresh_with_publish({"gcs_bucket": "b"}, broken)

        self.assertEqual(13, body["rows"])
        self.assertEqual("failed", body["publish"]["status"])
        self.assertIn("publishing failed", body["message"])

    def test_str_refresh_skips_publish_without_a_bucket(self):
        body, publish = self.str_refresh_with_publish({})

        publish.assert_not_called()
        self.assertEqual("skipped", body["publish"]["status"])

    def test_dashboard_labels_the_store_and_disables_ingest_when_published(self):
        local = self.client.get("/").data
        self.assertIn(b"Local data store", local)
        self.assertNotIn(b"disabled", local.split(b'id="strCheckButton"')[1][:400])

        with mock.patch.object(
            hosting, "hosted_artifact_status",
            return_value={"mode": "gcs", "status": "ready"},
        ):
            published = self.client.get("/").data
        self.assertIn(b"Published artifact", published)
        self.assertNotIn(b"Local data store", published)
        self.assertIn(b"disabled", published.split(b'id="strCheckButton"')[1][:400])

    def test_str_refresh_is_refused_when_the_database_is_a_published_artifact(self):
        with mock.patch.object(
            hosting, "hosted_artifact_status",
            return_value={"mode": "gcs", "status": "ready"},
        ):
            response = self.client.post("/api/v1/str/refresh")

        self.assertEqual(409, response.status_code)
        self.assertEqual(
            "read_only_artifact", response.get_json()["error"]["code"])

    def test_admin_token_protects_api_but_not_health(self):
        client = create_app({"TESTING": True, "ADMIN_TOKEN": "secret"}).test_client()
        self.assertEqual(200, client.get("/healthz").status_code)
        self.assertIn(b'id="authButton"', client.get("/").data)
        self.assertEqual(401, client.get("/api/v1/hotels").status_code)
        response = client.get(
            "/api/v1/hotels", headers={"Authorization": "Bearer secret"}
        )
        self.assertEqual(200, response.status_code)

    def _guest_client(self, token, days=30, issued_days_ago=1):
        from wrightbi import auth
        issued = auth.today() - datetime.timedelta(days=issued_days_ago)
        record = auth.entry("Guest", token, days=days, issued=issued)
        return create_app({
            "TESTING": True,
            "ADMIN_TOKEN": "secret",
            "GUEST_TOKENS": auth.serialize([record]),
        }).test_client(), record

    def test_live_guest_token_reads_the_api_without_the_admin_token(self):
        client, _ = self._guest_client("guest-token-value")
        response = client.get(
            "/api/v1/hotels", headers={"Authorization": "Bearer guest-token-value"}
        )
        self.assertEqual(200, response.status_code)

    def test_expired_guest_token_is_refused_and_says_so(self):
        client, record = self._guest_client(
            "guest-token-value", days=1, issued_days_ago=5)
        response = client.get(
            "/api/v1/hotels", headers={"Authorization": "Bearer guest-token-value"}
        )
        self.assertEqual(401, response.status_code)
        error = response.get_json()["error"]
        self.assertEqual("access_expired", error["code"])
        self.assertIn(record["expires"], error["message"])

    def test_revoked_guest_token_is_indistinguishable_from_a_wrong_one(self):
        # Revocation is publishing a list without that entry.
        client = create_app({
            "TESTING": True, "ADMIN_TOKEN": "secret", "GUEST_TOKENS": "[]",
        }).test_client()
        response = client.get(
            "/api/v1/hotels", headers={"Authorization": "Bearer guest-token-value"}
        )
        self.assertEqual(401, response.status_code)
        self.assertEqual("unauthorized", response.get_json()["error"]["code"])

    def test_a_deployment_with_no_credentials_at_all_stays_open(self):
        # Local development: nothing configured, nothing enforced.
        client = create_app({"TESTING": True, "ADMIN_TOKEN": ""}).test_client()
        self.assertEqual(200, client.get("/api/v1/hotels").status_code)

    def test_a_guest_list_alone_still_protects_the_api(self):
        """Either credential turns auth on. Keying enforcement off ADMIN_TOKEN
        alone would serve a guest-only deployment wide open while appearing to
        enforce the very list it was handed."""
        from wrightbi import auth
        record = auth.entry("Guest", "guest-token-value")
        client = create_app({
            "TESTING": True, "ADMIN_TOKEN": "",
            "GUEST_TOKENS": auth.serialize([record]),
        }).test_client()

        self.assertEqual(401, client.get("/api/v1/hotels").status_code)
        self.assertEqual(200, client.get(
            "/api/v1/hotels",
            headers={"Authorization": "Bearer guest-token-value"},
        ).status_code)

    def test_malformed_guest_list_stops_the_app_from_starting(self):
        with self.assertRaises(ValueError):
            create_app({
                "TESTING": True, "ADMIN_TOKEN": "secret",
                "GUEST_TOKENS": '[{"name": "Guest", "hash": "nope", '
                                '"expires": "2030-01-01"}]',
            })


class GuestTokenTests(unittest.TestCase):
    def test_minted_tokens_are_unique_and_stored_only_as_hashes(self):
        from wrightbi import auth
        token = auth.mint()
        record = auth.entry("Sarah", token, days=14)
        self.assertNotEqual(token, auth.mint())
        self.assertNotIn(token, json.dumps(record))
        self.assertEqual(auth.fingerprint(token), record["hash"])

    def test_expiry_is_inclusive_of_the_last_valid_day(self):
        from wrightbi import auth
        issued = datetime.date(2026, 8, 11)
        record = auth.entry("Sarah", "token", days=3, issued=issued)
        self.assertEqual("2026-08-14", record["expires"])
        self.assertFalse(auth.is_expired(record, datetime.date(2026, 8, 14)))
        self.assertTrue(auth.is_expired(record, datetime.date(2026, 8, 15)))

    def test_check_reports_valid_expired_and_unknown(self):
        from wrightbi import auth
        issued = datetime.date(2026, 8, 1)
        entries = [auth.entry("Sarah", "good", days=10, issued=issued)]
        self.assertEqual(
            "valid", auth.check("good", entries, datetime.date(2026, 8, 5))[1])
        self.assertEqual(
            "expired", auth.check("good", entries, datetime.date(2026, 9, 5))[1])
        record, status = auth.check("bad", entries, datetime.date(2026, 8, 5))
        self.assertEqual("unknown", status)
        self.assertIsNone(record)

    def test_a_guest_needs_a_name_so_it_can_be_revoked(self):
        from wrightbi import auth
        with self.assertRaises(ValueError):
            auth.entry("   ", "token")

    def test_share_link_carries_the_token_in_the_query_string(self):
        from wrightbi import auth
        self.assertEqual(
            "https://example.run.app/?t=abc",
            auth.share_link("https://example.run.app/", "abc"),
        )


if __name__ == "__main__":
    unittest.main()
