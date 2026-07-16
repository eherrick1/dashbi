import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from wrightbi import hosting


def make_database(path, hotel_name="Hotel"):
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE dim_hotel (hotel_id INTEGER, name TEXT);
        CREATE TABLE fact_financial (hotel_id INTEGER);
        CREATE TABLE reporting_period_status (year INTEGER, month INTEGER);
        CREATE VIEW vw_reporting_periods AS
            SELECT year, month FROM reporting_period_status;
        CREATE VIEW vw_scorecard AS
            SELECT hotel_id FROM fact_financial;
    """)
    con.execute("INSERT INTO dim_hotel VALUES (1, ?)", (hotel_name,))
    con.commit()
    con.close()


class FakeBlob:
    def __init__(self, source_path, generation="1"):
        self.source_path = Path(source_path)
        self.generation = generation
        self.uploaded_path = None

    def reload(self):
        return None

    def exists(self):
        return self.source_path.exists()

    def download_to_filename(self, destination):
        shutil.copyfile(self.source_path, destination)

    def upload_from_filename(self, source, content_type=None):
        self.uploaded_path = Path(source).with_suffix(".uploaded")
        shutil.copyfile(source, self.uploaded_path)
        self.generation = str(int(self.generation) + 1)


class FakeBucket:
    def __init__(self, blob):
        self.value = blob

    def blob(self, object_name):
        return self.value


class FakeClient:
    def __init__(self, blob):
        self.value = blob

    def bucket(self, bucket_name):
        return FakeBucket(self.value)


class HostingArtifactTest(unittest.TestCase):
    def tearDown(self):
        hosting._artifact_manager = None

    def test_manager_atomically_replaces_new_valid_generation(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp, "source.db")
            replacement = Path(temp, "replacement.db")
            target = Path(temp, "target.db")
            make_database(source, "First")
            make_database(replacement, "Second")
            clock = [0]
            blob = FakeBlob(source)
            manager = hosting.DatabaseArtifactManager(
                "bucket", "artifact.db", target, refresh_seconds=30,
                client=FakeClient(blob), clock=lambda: clock[0],
            )

            self.assertTrue(manager.refresh(force=True, raise_on_error=True))
            self.assertFalse(manager.refresh())
            blob.source_path = replacement
            blob.generation = "2"
            clock[0] = 31
            self.assertTrue(manager.refresh())

            con = sqlite3.connect(target)
            name = con.execute("SELECT name FROM dim_hotel").fetchone()[0]
            con.close()
            self.assertEqual("Second", name)
            self.assertEqual("ready", manager.public_status()["status"])

    def test_invalid_refresh_keeps_last_valid_database(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp, "source.db")
            corrupt = Path(temp, "corrupt.db")
            target = Path(temp, "target.db")
            make_database(source, "Valid")
            corrupt.write_text("not sqlite", encoding="utf-8")
            clock = [0]
            blob = FakeBlob(source)
            manager = hosting.DatabaseArtifactManager(
                "bucket", "artifact.db", target, refresh_seconds=30,
                client=FakeClient(blob), clock=lambda: clock[0],
            )
            manager.refresh(force=True, raise_on_error=True)

            blob.source_path = corrupt
            blob.generation = "2"
            clock[0] = 31
            self.assertFalse(manager.refresh())

            hosting.validate_database(target)
            self.assertEqual("stale", manager.public_status()["status"])

    def test_hosted_configuration_sets_query_path_before_serving(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp, "source.db")
            target = Path(temp, "hosted.db")
            make_database(source)
            blob = FakeBlob(source, generation="7")
            environment = {
                "WRIGHTBI_GCS_BUCKET": "bucket",
                "WRIGHTBI_GCS_OBJECT": "artifact.db",
                "WRIGHTBI_DB": str(target),
                "WRIGHTBI_GCS_REFRESH_SECONDS": "60",
            }
            with mock.patch.dict(os.environ, environment, clear=False):
                manager = hosting.configure_hosted_database(
                    client=FakeClient(blob)
                )

            self.assertEqual(target, Path(manager.target_path))
            self.assertEqual("7", manager.generation)
            hosting.validate_database(target)

    def test_hydrate_downloads_current_artifact(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp, "published.db")
            target = Path(temp, "local.db")
            make_database(source, "Hydrated")
            blob = FakeBlob(source, generation="5")
            downloaded = hosting.hydrate_database(
                "bucket", "artifact.db", target_path=target,
                client=FakeClient(blob),
            )
            self.assertTrue(downloaded)
            hosting.validate_database(target)
            con = sqlite3.connect(target)
            name = con.execute("SELECT name FROM dim_hotel").fetchone()[0]
            con.close()
            self.assertEqual("Hydrated", name)

    def test_hydrate_missing_artifact_is_noop(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp, "local.db")
            missing = Path(temp, "does_not_exist.db")
            blob = FakeBlob(missing)
            downloaded = hosting.hydrate_database(
                "bucket", "artifact.db", target_path=target,
                client=FakeClient(blob),
            )
            self.assertFalse(downloaded)
            self.assertFalse(target.exists())

    def test_publish_uses_consistent_validated_backup(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp, "source.db")
            make_database(source)
            blob = FakeBlob(source)

            result = hosting.publish_database(
                "bucket", "artifact.db", source_path=source,
                client=FakeClient(blob),
            )
            try:
                self.assertEqual("2", result["generation"])
                self.assertGreater(result["size"], 0)
                hosting.validate_database(blob.uploaded_path)
            finally:
                if blob.uploaded_path and blob.uploaded_path.exists():
                    os.unlink(blob.uploaded_path)


if __name__ == "__main__":
    unittest.main()
