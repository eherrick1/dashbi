"""Hosted gunicorn entry point with fail-closed database bootstrap."""
from .hosting import configure_hosted_database


configure_hosted_database()

from .api import app  # noqa: E402  Database must exist before the Flask app loads.


__all__ = ["app"]
