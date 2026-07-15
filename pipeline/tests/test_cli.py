import argparse
import unittest
from unittest import mock

from wrightbi import cli


class DailyCliTest(unittest.TestCase):
    def test_forecast_ingest_requests_each_stay_date_as_of_prior_day(self):
        args = argparse.Namespace(
            start="2026-07-14", end="2026-07-15",
            site_tag="079", scenarios="forecast",
        )
        adapter = mock.Mock()
        adapter.scenarios.return_value = [("forecast", 1)]
        adapter.pull_daily.return_value = []
        adapter.normalize_daily.return_value = []

        with mock.patch(
            "wrightbi.sources.profitsword.ProfitSword", return_value=adapter
        ), mock.patch.object(cli.storage, "init_db"), mock.patch.object(
            cli.storage, "replace_room_daily", return_value=0
        ), mock.patch.object(cli.storage, "log_pull"), mock.patch("builtins.print"):
            cli.cmd_ingest_profitsword_daily(args)

        self.assertEqual([
            mock.call(
                "2026-07-14", "2026-07-14", 1, "079",
                as_of_date="2026-07-13",
            ),
            mock.call(
                "2026-07-15", "2026-07-15", 1, "079",
                as_of_date="2026-07-14",
            ),
        ], adapter.pull_daily.call_args_list)


if __name__ == "__main__":
    unittest.main()
