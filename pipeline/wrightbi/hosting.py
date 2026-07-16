"""Cloud hosting helpers for publishing and serving a SQLite artifact."""
import datetime
import logging
import os
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

from . import config


LOG = logging.getLogger(__name__)
REQUIRED_DATABASE_OBJECTS = {
    "dim_hotel",
    "fact_financial",
    "reporting_period_status",
    "vw_reporting_periods",
    "vw_scorecard",
}
_artifact_manager = None


def validate_database(path):
    """Fail closed when an artifact is corrupt or lacks the read contract."""
    path = Path(path)
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError(f"Database artifact is missing or empty: {path}")
    uri = path.resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        quick_check = con.execute("PRAGMA quick_check").fetchone()[0]
        if quick_check != "ok":
            raise RuntimeError(f"Database artifact failed quick_check: {quick_check}")
        names = {
            row[0] for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
            ).fetchall()
        }
        missing = sorted(REQUIRED_DATABASE_OBJECTS - names)
        if missing:
            raise RuntimeError(
                "Database artifact is missing required objects: " + ", ".join(missing)
            )
    finally:
        con.close()


def _storage_client():
    from google.auth.exceptions import DefaultCredentialsError
    from google.cloud import storage
    try:
        return storage.Client()
    except DefaultCredentialsError:
        import subprocess
        from google.oauth2.credentials import Credentials
        token = subprocess.run(
            ["gcloud", "auth", "print-access-token", "--quiet"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        project = subprocess.run(
            ["gcloud", "config", "get-value", "project"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        if not token or not project:
            raise RuntimeError("gcloud did not return a user token and project")
        return storage.Client(project=project, credentials=Credentials(token))


class DatabaseArtifactManager:
    """Download validated GCS generations to one atomically replaced local file."""

    def __init__(self, bucket_name, object_name, target_path,
                 refresh_seconds=300, client=None, clock=None):
        self.bucket_name = bucket_name
        self.object_name = object_name
        self.target_path = Path(target_path)
        self.refresh_seconds = max(0, int(refresh_seconds))
        self.client = client or _storage_client()
        self.clock = clock or time.monotonic
        self.generation = None
        self.updated_at = None
        self.last_error = None
        self._last_checked = float("-inf")
        self._lock = threading.Lock()

    def _blob(self):
        return self.client.bucket(self.bucket_name).blob(self.object_name)

    def refresh(self, force=False, raise_on_error=False):
        now = self.clock()
        if not force and now - self._last_checked < self.refresh_seconds:
            return False
        with self._lock:
            now = self.clock()
            if not force and now - self._last_checked < self.refresh_seconds:
                return False
            self._last_checked = now
            temporary_path = self.target_path.with_name(
                f".{self.target_path.name}.{os.getpid()}.download"
            )
            try:
                blob = self._blob()
                blob.reload()
                generation = str(blob.generation)
                if self.target_path.exists() and generation == self.generation:
                    self.last_error = None
                    return False
                self.target_path.parent.mkdir(parents=True, exist_ok=True)
                blob.download_to_filename(str(temporary_path))
                validate_database(temporary_path)
                os.replace(temporary_path, self.target_path)
                self.generation = generation
                self.updated_at = datetime.datetime.now(
                    datetime.timezone.utc
                ).isoformat(timespec="seconds")
                self.last_error = None
                LOG.info(
                    "Loaded database artifact generation %s into %s",
                    generation, self.target_path,
                )
                return True
            except Exception as error:
                self.last_error = f"{type(error).__name__}: {error}"
                LOG.exception("Database artifact refresh failed")
                if raise_on_error or not self.target_path.exists():
                    raise
                return False
            finally:
                if temporary_path.exists():
                    temporary_path.unlink()

    def public_status(self):
        return {
            "mode": "gcs",
            "status": "stale" if self.last_error else "ready",
            "generation": self.generation,
            "updated_at": self.updated_at,
        }


def configure_hosted_database(client=None):
    """Load the configured GCS artifact before gunicorn starts serving."""
    global _artifact_manager
    bucket_name = os.environ.get("WRIGHTBI_GCS_BUCKET", "").strip()
    if not bucket_name:
        _artifact_manager = None
        return None
    object_name = os.environ.get(
        "WRIGHTBI_GCS_OBJECT", "artifacts/wrightbi.db"
    ).strip()
    target_path = os.environ.get("WRIGHTBI_DB", "/tmp/wrightbi.db")
    os.environ["WRIGHTBI_DB"] = target_path
    manager = DatabaseArtifactManager(
        bucket_name=bucket_name,
        object_name=object_name,
        target_path=target_path,
        refresh_seconds=os.environ.get("WRIGHTBI_GCS_REFRESH_SECONDS", "300"),
        client=client,
    )
    manager.refresh(force=True, raise_on_error=True)
    _artifact_manager = manager
    return manager


def refresh_hosted_database():
    if _artifact_manager is not None:
        return _artifact_manager.refresh()
    return False


def hosted_artifact_status():
    if _artifact_manager is None:
        return {"mode": "local", "status": "ready"}
    return _artifact_manager.public_status()


def publish_database(bucket_name, object_name="artifacts/wrightbi.db",
                     source_path=None, client=None):
    """Upload a transactionally consistent SQLite backup and return its metadata."""
    source_path = Path(source_path or config.db_path())
    validate_database(source_path)
    client = client or _storage_client()
    temporary = tempfile.NamedTemporaryFile(
        prefix="wrightbi-publish-", suffix=".db", delete=False
    )
    temporary_path = Path(temporary.name)
    temporary.close()
    try:
        source_uri = source_path.resolve().as_uri() + "?mode=ro"
        source = sqlite3.connect(source_uri, uri=True)
        destination = sqlite3.connect(temporary_path)
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()
        validate_database(temporary_path)
        blob = client.bucket(bucket_name).blob(object_name)
        blob.upload_from_filename(str(temporary_path), content_type="application/x-sqlite3")
        return {
            "bucket": bucket_name,
            "object": object_name,
            "generation": str(blob.generation) if blob.generation is not None else None,
            "size": temporary_path.stat().st_size,
        }
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def hydrate_database(bucket_name=None, object_name=None, target_path=None,
                     client=None):
    """Download the current published artifact into the local store so an
    ephemeral worker (a Cloud Run Job) refreshes on top of existing history
    instead of an empty database.

    Returns True when an artifact was downloaded, or False when no bucket is
    configured or no object exists yet (a first run bootstraps a fresh
    database). Raises only when a present artifact is unreadable or invalid,
    so a corrupt remote copy fails the run instead of silently rebuilding.
    """
    cfg_hosting = {}
    if not (bucket_name and object_name):
        try:
            cfg_hosting = config.load().get("hosting", {})
        except Exception:
            cfg_hosting = {}
    bucket_name = (bucket_name or os.environ.get("WRIGHTBI_GCS_BUCKET")
                   or cfg_hosting.get("gcs_bucket") or "").strip()
    if not bucket_name:
        LOG.info("No GCS bucket configured; hydrate skipped")
        return False
    object_name = (object_name or os.environ.get("WRIGHTBI_GCS_OBJECT")
                   or cfg_hosting.get("gcs_object") or "artifacts/wrightbi.db")
    target_path = Path(target_path or config.db_path())
    client = client or _storage_client()
    blob = client.bucket(bucket_name).blob(object_name)
    if not blob.exists():
        LOG.info("No artifact at gs://%s/%s; starting from a fresh database",
                 bucket_name, object_name)
        return False
    target_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = target_path.with_name(
        f".{target_path.name}.{os.getpid()}.hydrate"
    )
    try:
        blob.download_to_filename(str(temporary_path))
        validate_database(temporary_path)
        os.replace(temporary_path, target_path)
        LOG.info("Hydrated %s from gs://%s/%s generation %s",
                 target_path, bucket_name, object_name, blob.generation)
        return True
    finally:
        if temporary_path.exists():
            temporary_path.unlink()
