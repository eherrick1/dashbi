import argparse
import datetime
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from wrightbi import cli, storage


class FrozenDate(datetime.date):
    """datetime.date with a pinned today(), so forecast-window tests do not
    change meaning as the calendar moves."""
    TODAY = datetime.date(2026, 7, 16)

    @classmethod
    def today(cls):
        return cls.TODAY


class DailyCliTest(unittest.TestCase):
    def run_daily(self, args, scenarios=(("forecast", 1),)):
        adapter = mock.Mock()
        adapter.scenarios.return_value = list(scenarios)
        adapter.pull_daily.return_value = []
        adapter.normalize_daily.return_value = []
        with mock.patch(
            "wrightbi.sources.profitsword.ProfitSword", return_value=adapter
        ), mock.patch.object(cli.datetime, "date", FrozenDate), mock.patch.object(
            cli.storage, "init_db"
        ), mock.patch.object(
            cli.storage, "replace_room_daily", return_value=0
        ), mock.patch.object(cli.storage, "log_pull"), mock.patch.object(
            cli.storage, "counts", return_value={}
        ), mock.patch("builtins.print"):
            cli.cmd_ingest_profitsword_daily(args)
        return adapter

    def test_forecast_ingest_requests_each_stay_date_as_of_prior_day(self):
        # Both stay dates are in the past relative to the frozen today, so each
        # takes its own prior-day snapshot. The forward pull is off here.
        adapter = self.run_daily(argparse.Namespace(
            start="2026-07-14", end="2026-07-15",
            site_tag="079", scenarios="forecast",
            no_forecast_forward=True,
        ))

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

    def test_forward_forecast_pulls_future_nights_as_one_live_window(self):
        # Tonight onward has no prior-day snapshot to take, so it is pulled as a
        # single as-of-now window through the end of next month.
        adapter = self.run_daily(argparse.Namespace(
            start="2026-07-14", end="2026-07-15",
            site_tag="079", scenarios="forecast",
            forecast_forward_months=1,
        ))
        forward = [call for call in adapter.pull_daily.call_args_list
                   if "as_of_date" not in call.kwargs]

        self.assertEqual([
            mock.call("2026-07-16", "2026-08-15", 1, "079"),
            mock.call("2026-08-16", "2026-08-31", 1, "079"),
        ], forward)

    def test_trailing_forecast_replace_stops_before_the_forward_window(self):
        # The trailing window-replace must not delete forward forecast rows,
        # which is why its end is clamped to last night.
        adapter = mock.Mock()
        adapter.scenarios.return_value = [("forecast", 1)]
        adapter.pull_daily.return_value = []
        adapter.normalize_daily.return_value = []
        with mock.patch(
            "wrightbi.sources.profitsword.ProfitSword", return_value=adapter
        ), mock.patch.object(cli.datetime, "date", FrozenDate), mock.patch.object(
            cli.storage, "init_db"
        ), mock.patch.object(
            cli.storage, "replace_room_daily", return_value=0
        ) as replace, mock.patch.object(
            cli.storage, "log_pull"
        ), mock.patch.object(
            cli.storage, "counts", return_value={}
        ), mock.patch("builtins.print"):
            cli.cmd_ingest_profitsword_daily(argparse.Namespace(
                start="2026-07-10", end="2026-07-20",
                site_tag="079", scenarios="forecast",
                forecast_forward_months=0,
            ))
        trailing = [call.args[1:4] for call in replace.call_args_list
                    if call.args[1] < "2026-07-16"]

        self.assertEqual([("2026-07-10", "2026-07-15", "forecast")], trailing)


class SchedulerCliTest(unittest.TestCase):
    def refresh_args(self, **overrides):
        values = {
            "as_of": "2026-07-15",
            "steps": list(cli.REFRESH_STEPS),
            "financial_year": None,
            "financial_begin_month": 1,
            "financial_end_month": 12,
            "pace_days": 180,
            "daily_days": 1,
            "forecast_forward_months": 1,
            "str_dir": "C:/drop/str",
            "dry_run": False,
        }
        values.update(overrides)
        return argparse.Namespace(**values)

    def test_refresh_plan_uses_prior_night_and_forward_pace_window(self):
        with mock.patch.object(cli.config, "load", return_value={}):
            as_of, steps = cli._scheduled_refresh_steps(
                self.refresh_args(pace_days=10)
            )
        arguments = {name: vars(args) for name, _, args in steps}

        self.assertEqual("2026-07-15", as_of)
        self.assertEqual("2026-07-14", arguments["daily"]["start"])
        self.assertEqual("2026-07-14", arguments["daily"]["end"])
        self.assertEqual("2026-07-15", arguments["pace"]["as_of"])
        self.assertEqual("2026-07-25", arguments["pace"]["end"])
        self.assertTrue(arguments["str"]["only_new"])
        self.assertTrue(arguments["str"]["fail_on_error"])

    def test_refresh_plan_adds_publish_when_hosting_is_configured(self):
        with mock.patch.object(cli.config, "load", return_value={
            "hosting": {
                "gcs_bucket": "bucket",
                "gcs_object": "artifacts/live.db",
            }
        }):
            _, steps = cli._scheduled_refresh_steps(self.refresh_args())

        arguments = {name: vars(args) for name, _, args in steps}
        self.assertEqual("bucket", arguments["publish"]["bucket"])
        self.assertEqual("artifacts/live.db", arguments["publish"]["object"])

    def test_refresh_records_all_steps_and_fails_after_continuing(self):
        first = mock.Mock(return_value=7)
        broken = mock.Mock(side_effect=RuntimeError("source unavailable"))
        last = mock.Mock(return_value=2)
        planned = (
            "2026-07-15",
            [
                ("financials", first, argparse.Namespace()),
                ("gss", broken, argparse.Namespace()),
                ("str", last, argparse.Namespace()),
            ],
        )
        with tempfile.TemporaryDirectory() as temp, mock.patch.dict(
            os.environ, {"WRIGHTBI_DB": os.path.join(temp, "refresh.db")}
        ), mock.patch.object(
            cli, "_scheduled_refresh_steps", return_value=planned
        ), mock.patch.object(
            cli, "_send_refresh_failure_alert", return_value=False
        ), mock.patch("builtins.print"):
            with self.assertRaisesRegex(SystemExit, "1"):
                cli.cmd_refresh(self.refresh_args())
            runs = storage.refresh_runs()
            con = storage.connect()
            scheduler_audits = con.execute(
                "SELECT COUNT(*) FROM raw_pull WHERE source='scheduler'"
            ).fetchone()[0]
            con.close()

        self.assertTrue(last.called)
        self.assertEqual("failed", runs[0]["status"])
        self.assertEqual(
            ["succeeded", "failed", "succeeded"],
            [step["status"] for step in runs[0]["steps"]],
        )
        self.assertEqual(3, scheduler_audits)

    def test_incremental_str_directory_skips_audited_filename(self):
        with tempfile.TemporaryDirectory() as temp:
            old_path = Path(temp, "old.xlsx"); old_path.touch()
            new_path = Path(temp, "new.xlsx"); new_path.touch()
            args = argparse.Namespace(
                path=temp, only_new=True, fail_on_error=True
            )
            with mock.patch.object(
                cli.config, "load", return_value={
                    "str": {"weekly_password": "secret", "hotels": []}
                }
            ), mock.patch.object(
                storage, "init_db"
            ), mock.patch.object(
                storage, "logged_pull_endpoints", return_value={"file:old.xlsx"}
            ), mock.patch.object(
                storage, "upsert_market", return_value=(4, {})
            ), mock.patch.object(
                storage, "log_pull"
            ) as log_pull, mock.patch.object(
                storage, "counts", return_value={}
            ), mock.patch(
                "wrightbi.sources.str_reports.detect_kind", return_value="weekly"
            ), mock.patch(
                "wrightbi.sources.str_reports.decrypt_workbook", return_value=b"book"
            ) as decrypt, mock.patch(
                "wrightbi.sources.str_reports.parse_workbook", return_value=[{}]
            ), mock.patch("builtins.print"):
                result = cli.cmd_ingest_str_dir(args)

        self.assertEqual(4, result)
        decrypt.assert_called_once_with(str(new_path), "secret")
        self.assertEqual("file:new.xlsx", log_pull.call_args.args[1])

    def test_pace_defaults_to_active_profit_sword_sites(self):
        args = argparse.Namespace(
            start="2026-07-15", end="2026-07-25", as_of="2026-07-15",
            site_tag=None,
        )
        adapter = mock.Mock()
        adapter.pull_sales_pace_rooms.return_value = []
        adapter.normalize_sales_pace.return_value = []
        with mock.patch(
            "wrightbi.sources.profitsword.ProfitSword", return_value=adapter
        ), mock.patch.object(
            storage, "init_db"
        ), mock.patch.object(
            storage, "profitsword_sites", return_value=[("079", "Hotel")]
        ) as sites, mock.patch.object(
            storage, "replace_sales_pace", return_value=0
        ), mock.patch.object(
            storage, "log_pull"
        ), mock.patch.object(
            storage, "counts", return_value={}
        ), mock.patch("builtins.print"):
            cli.cmd_ingest_profitsword_pace(args)

        sites.assert_called_once_with(active_only=True)


if __name__ == "__main__":
    unittest.main()
