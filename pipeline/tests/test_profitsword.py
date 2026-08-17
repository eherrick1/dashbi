import os
import tempfile
import unittest
from unittest import mock

from wrightbi.sources import profitsword


def adapter_config():
    return {
        "base_url": "https://tenant.example",
        "username": "user",
        "password": "password",
        "endpoints": {
            "token": "/PS-Handlers/token",
            "monthly_extended": "/PS-Handlers/api/DataPortalv3/MonthlyExtended",
            "gss": "/PS-Handlers/api/DataPortalv3/GSS",
            "sales_pace_rooms": "/PS-Handlers/api/DataPortalv3/SalesPaceRooms",
            "daily_extended": "/PS-Handlers/api/DataPortalv3/DailyExtended",
        },
        "token_response_field": "access_token",
        "default_site_group": "all",
    }


class ProfitSwordRequestTest(unittest.TestCase):
    def test_placeholder_credentials_fail_before_request(self):
        cfg = adapter_config()
        cfg["username"] = "REPLACE_ME"
        with mock.patch("requests.post") as post:
            with self.assertRaisesRegex(RuntimeError, "not configured"):
                profitsword.ProfitSword(cfg).token(force=True)
        post.assert_not_called()

    def test_token_uses_form_encoded_password_grant(self):
        response = mock.Mock(ok=True)
        response.json.return_value = {"access_token": "secret-token"}
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(
            profitsword, "TOKEN_CACHE", os.path.join(temp, "token.json")
        ), mock.patch("requests.post", return_value=response) as post:
            token = profitsword.ProfitSword(adapter_config()).token(force=True)

        self.assertEqual("secret-token", token)
        post.assert_called_once_with(
            "https://tenant.example/PS-Handlers/token",
            data={
                "grant_type": "password",
                "username": "user",
                "password": "password",
            },
            timeout=30,
        )

    def test_monthly_pull_matches_legacy_power_query_contract(self):
        response = mock.Mock(ok=True, status_code=200)
        response.json.return_value = [{"siteTag": "079"}]
        adapter = profitsword.ProfitSword(adapter_config())
        with mock.patch.object(adapter, "token", return_value="secret-token"), \
                mock.patch("requests.get", return_value=response) as get:
            records = adapter.pull(2025, begin_month=1, end_month=2, dataset_id=-3)

        self.assertEqual([{"siteTag": "079"}], records)
        _, kwargs = get.call_args
        self.assertEqual({
            "year": 2025,
            "eyear": 2025,
            "begmonth": 1,
            "endmonth": 2,
            "dataSetID": -3,
            "includeTotals": "Y",
            "includeZeroes": "N",
            "siteGroup": "all",
            "access_token": "secret-token",
        }, kwargs["params"])
        self.assertEqual(
            {"Authorization": "Bearer secret-token"}, kwargs["headers"]
        )

    def test_monthly_error_does_not_include_token(self):
        response = mock.Mock(ok=False, status_code=500)
        adapter = profitsword.ProfitSword(adapter_config())
        with mock.patch.object(adapter, "token", return_value="secret-token"), \
                mock.patch("requests.get", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "HTTP 500") as raised:
                adapter.pull(2025, begin_month=1, end_month=1)

        self.assertNotIn("secret-token", str(raised.exception))

    def test_guest_score_pull_uses_year_and_token(self):
        response = mock.Mock(ok=True, status_code=200)
        response.json.return_value = [{"period": 202501}]
        adapter = profitsword.ProfitSword(adapter_config())
        with mock.patch.object(adapter, "token", return_value="secret-token"), \
                mock.patch("requests.get", return_value=response) as get:
            records = adapter.pull_guest_scores(2025)

        self.assertEqual([{"period": 202501}], records)
        _, kwargs = get.call_args
        self.assertEqual(
            {"year": 2025, "access_token": "secret-token"}, kwargs["params"]
        )

    def test_guest_score_normalization(self):
        rows = profitsword.ProfitSword(adapter_config()).normalize_guest_scores([{
            "siteTag": "079", "siteName": "Test Hotel", "period": 202501,
            "description": "Stay Score", "amount": 85, "quantity": 10,
            "benchmark Amount": 80, "benchmark Quantity": 100,
        }])

        self.assertEqual(2025, rows[0]["year"])
        self.assertEqual(1, rows[0]["month"])
        self.assertEqual(85.0, rows[0]["score"])
        self.assertEqual(80.0, rows[0]["benchmark_score"])

    def test_sales_pace_pull_uses_snapshot_contract(self):
        response = mock.Mock(ok=True, status_code=200)
        response.json.return_value = [{"siteTag": "079"}]
        adapter = profitsword.ProfitSword(adapter_config())
        with mock.patch.object(adapter, "token", return_value="secret-token"), \
                mock.patch("requests.get", return_value=response) as get:
            records = adapter.pull_sales_pace_rooms(
                "2026-08-01", "2026-08-31", "2026-07-14", "079"
            )

        self.assertEqual([{"siteTag": "079"}], records)
        _, kwargs = get.call_args
        self.assertEqual({
            "BD": "2026-08-01", "ED": "2026-08-31",
            "AsOfDate": "2026-07-14", "siteTag": "079",
            "access_token": "secret-token",
        }, kwargs["params"])

    def test_sales_pace_normalization_aggregates_without_identity(self):
        rows = profitsword.ProfitSword(adapter_config()).normalize_sales_pace([
            {
                "asofdate": "2026-07-14", "date": "08/01/2026",
                "status": "Definite", "qty": 10, "amt": 1200,
                "siteTag": "079", "siteName": "Test Hotel",
                "bookingName": "Private group", "accountName": "Private account",
            },
            {
                "asofdate": "2026-07-14", "date": "08/01/2026",
                "status": "Definite", "qty": 5, "amt": 700,
                "siteTag": "079", "siteName": "Test Hotel",
                "bookingName": "Another group", "accountName": "Another account",
            },
        ])

        self.assertEqual(1, len(rows))
        self.assertEqual(15, rows[0]["room_nights"])
        self.assertEqual(1900, rows[0]["room_revenue"])
        self.assertEqual(2, rows[0]["source_record_count"])
        self.assertNotIn("booking_name", rows[0])
        self.assertNotIn("account_name", rows[0])

    def test_daily_pull_uses_verified_window_contract(self):
        response = mock.Mock(ok=True, status_code=200)
        response.json.return_value = [{"siteTag": "079"}]
        adapter = profitsword.ProfitSword(adapter_config())
        with mock.patch.object(adapter, "token", return_value="secret-token"), \
                mock.patch("requests.get", return_value=response) as get:
            records = adapter.pull_daily(
                "2026-07-14", "2026-07-14", 1, "079",
                as_of_date="2026-07-13",
            )

        self.assertEqual([{"siteTag": "079"}], records)
        _, kwargs = get.call_args
        self.assertEqual({
            "BD": "2026-07-14", "ED": "2026-07-14", "dataSetID": 1,
            "siteTag": "079", "includeTotals": "Y", "includeZeroes": "N",
            "access_token": "secret-token", "AsOfDate": "2026-07-13",
        }, kwargs["params"])

    def test_daily_normalization_uses_four_base_tags(self):
        adapter = profitsword.ProfitSword(adapter_config())
        common = {
            "siteTag": "079", "siteName": "Test Hotel",
            "date": "2026-07-14T00:00:00", "asOfDate": "Jul 15 2026 12:19PM",
        }
        rows = adapter.normalize_daily([
            {**common, "itemTag": "RMAVL", "stat": 124, "amt": 0},
            {**common, "itemTag": "RF0001", "stat": 100, "amt": 12000},
            {**common, "itemTag": "TOTRMRV", "stat": 100, "amt": 12000},
            {**common, "itemTag": "I00636", "stat": 35, "amt": 0},
            {**common, "itemTag": "IGNORED", "stat": 999, "amt": 999},
        ], "actual")

        self.assertEqual(1, len(rows))
        self.assertEqual({
            "site_tag": "079", "site_name": "Test Hotel",
            "date": "2026-07-14", "scenario": "actual",
            "available_rooms": 124.0, "occupied_rooms": 100.0,
            "rooms_revenue": 12000.0, "out_of_order_rooms": 35.0,
            "source_as_of": "Jul 15 2026 12:19PM",
            "source": "profitsword_daily",
        }, rows[0])

    def test_daily_normalization_reads_a_missing_out_of_order_tag_as_zero(self):
        """includeZeroes=N drops I00636 on days with nothing out of order."""
        adapter = profitsword.ProfitSword(adapter_config())
        common = {
            "siteTag": "079", "siteName": "Test Hotel",
            "date": "2026-07-14T00:00:00", "asOfDate": "Jul 15 2026 12:19PM",
        }
        rows = adapter.normalize_daily([
            {**common, "itemTag": "RMAVL", "stat": 124, "amt": 0},
            {**common, "itemTag": "RF0001", "stat": 100, "amt": 12000},
        ], "actual")

        self.assertEqual(0.0, rows[0]["out_of_order_rooms"])


if __name__ == "__main__":
    unittest.main()
