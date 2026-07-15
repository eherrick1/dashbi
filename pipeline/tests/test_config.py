import json
import os
import tempfile
import unittest
from unittest import mock

from wrightbi import config


class ConfigEnvironmentTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config_path = os.path.join(self.temp.name, "config.json")
        self.env_path = os.path.join(self.temp.name, ".env")
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump({
                "profitsword": {
                    "base_url": "https://json.example",
                    "username": "json-user",
                    "password": "json-password",
                },
                "hotel_effectiveness": {},
            }, f)

    def tearDown(self):
        self.temp.cleanup()

    def test_dotenv_overrides_json(self):
        with open(self.env_path, "w", encoding="utf-8") as f:
            f.write(
                "WRIGHTBI_PROFITSWORD_USERNAME=env-user\n"
                "WRIGHTBI_PROFITSWORD_PASSWORD='env password'\n"
            )
        with mock.patch.dict(os.environ, {}, clear=True):
            result = config.load(self.config_path, self.env_path)

        self.assertEqual("env-user", result["profitsword"]["username"])
        self.assertEqual("env password", result["profitsword"]["password"])
        self.assertEqual("https://json.example", result["profitsword"]["base_url"])

    def test_process_environment_has_highest_precedence(self):
        with open(self.env_path, "w", encoding="utf-8") as f:
            f.write("WRIGHTBI_PROFITSWORD_USERNAME=env-user\n")
        with mock.patch.dict(
            os.environ, {"WRIGHTBI_PROFITSWORD_USERNAME": "process-user"}, clear=True
        ):
            result = config.load(self.config_path, self.env_path)

        self.assertEqual("process-user", result["profitsword"]["username"])

    def test_blank_dotenv_value_does_not_erase_json(self):
        with open(self.env_path, "w", encoding="utf-8") as f:
            f.write("WRIGHTBI_PROFITSWORD_PASSWORD=\n")
        with mock.patch.dict(os.environ, {}, clear=True):
            result = config.load(self.config_path, self.env_path)

        self.assertEqual("json-password", result["profitsword"]["password"])

    def test_postman_style_base_builds_tenant_url(self):
        with open(self.env_path, "w", encoding="utf-8") as f:
            f.write("WRIGHTBI_PROFITSWORD_BASE=tenant-name\n")
        with mock.patch.dict(os.environ, {}, clear=True):
            result = config.load(self.config_path, self.env_path)

        self.assertEqual(
            "https://tenant-name.profitsage.net",
            result["profitsword"]["base_url"],
        )

    def test_full_base_url_overrides_postman_style_base(self):
        with open(self.env_path, "w", encoding="utf-8") as f:
            f.write(
                "WRIGHTBI_PROFITSWORD_BASE=tenant-name\n"
                "WRIGHTBI_PROFITSWORD_BASE_URL=https://override.example\n"
            )
        with mock.patch.dict(os.environ, {}, clear=True):
            result = config.load(self.config_path, self.env_path)

        self.assertEqual(
            "https://override.example", result["profitsword"]["base_url"]
        )

    def test_alert_webhook_stays_in_environment_override(self):
        with mock.patch.dict(
            os.environ, {"WRIGHTBI_ALERT_WEBHOOK": "https://alerts.example/hook"},
            clear=True,
        ):
            result = config.load(self.config_path, self.env_path)

        self.assertEqual(
            "https://alerts.example/hook",
            result["scheduler"]["alert_webhook"],
        )

    def test_database_override_does_not_touch_default_data_directory(self):
        with mock.patch.dict(
            os.environ, {"WRIGHTBI_DB": "C:/runtime/wrightbi.db"}, clear=True
        ), mock.patch.object(config, "data_dir") as data_dir:
            result = config.db_path()

        self.assertEqual("C:/runtime/wrightbi.db", result)
        data_dir.assert_not_called()


if __name__ == "__main__":
    unittest.main()
