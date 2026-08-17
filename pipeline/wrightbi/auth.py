"""Revocable guest access tokens for the read API.

The owner's `ADMIN_TOKEN` stays private and unshared. Anyone else who needs to
look at the dashboard gets their own random token. Only its SHA-256 hash, a
label, and an expiry date are published to the service through
`WRIGHTBI_GUEST_TOKENS`, so the running container never holds a value that could
be handed to somebody new.

Two independent kill switches follow from that:

1. Expiry. Every token carries a last valid date and stops working after it,
   whether or not anyone remembers to clean up.
2. Revocation. Removing one entry from the published list ends that person's
   access without touching the owner token or the other guests.

The local master list lives in the ignored `pipeline/data/guest_tokens.json`.
It is the record of who was issued what; the raw token is shown once at mint
time and is not stored, so a lost link is reissued rather than looked up.
"""
import datetime
import hashlib
import hmac
import json
import os
import secrets

from . import config

STORE_FILENAME = "guest_tokens.json"
ENV_VAR = "WRIGHTBI_GUEST_TOKENS"
DEFAULT_DAYS = 30


def mint():
    """Return a new random token. 32 bytes of urlsafe entropy."""
    return secrets.token_urlsafe(32)


def fingerprint(token):
    """Hash a token for storage. Only this value is ever published."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def today():
    return datetime.date.today()


def _iso(value, field):
    try:
        return datetime.date.fromisoformat(value).isoformat()
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Guest token {field} must be an ISO date: {value!r}") from exc


def entry(name, token, days=DEFAULT_DAYS, issued=None, note=""):
    """Build one published record for a freshly minted token."""
    name = (name or "").strip()
    if not name:
        raise ValueError("A guest token needs a name so you know who to revoke.")
    if not isinstance(days, int) or days < 1:
        raise ValueError("Guest token days must be a positive whole number.")
    issued = issued or today()
    return {
        "name": name,
        "hash": fingerprint(token),
        "issued": issued.isoformat(),
        "expires": (issued + datetime.timedelta(days=days)).isoformat(),
        "note": (note or "").strip(),
    }


def parse(raw):
    """Read the published list. Malformed input fails loudly rather than open."""
    if not raw or not raw.strip():
        return []
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{ENV_VAR} is not valid JSON: {exc}") from exc
    if isinstance(loaded, dict):
        loaded = loaded.get("tokens", [])
    if not isinstance(loaded, list):
        raise ValueError(f"{ENV_VAR} must be a JSON list of guest token entries.")
    entries = []
    for item in loaded:
        if not isinstance(item, dict):
            raise ValueError(f"{ENV_VAR} entries must be JSON objects.")
        digest = str(item.get("hash", "")).strip().lower()
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("Guest token hash must be a SHA-256 hex digest.")
        entries.append({
            "name": str(item.get("name", "")).strip() or "unnamed",
            "hash": digest,
            "issued": _iso(item["issued"], "issued") if item.get("issued") else None,
            # .get, not [], so an entry with no expiry raises the ValueError
            # this module promises instead of a bare KeyError out of startup.
            "expires": _iso(item.get("expires"), "expires"),
            "note": str(item.get("note", "")).strip(),
        })
    return entries


def serialize(entries):
    return json.dumps(entries, separators=(",", ":"), sort_keys=True)


def is_expired(record, on=None):
    return (on or today()).isoformat() > record["expires"]


def check(supplied, entries, on=None):
    """Match a bearer token against the published list.

    Returns (record, status) where status is "valid", "expired", or "unknown".
    Every entry is compared so a wrong token costs the same time as a right one.
    """
    digest = fingerprint(supplied or "")
    matched = None
    for record in entries:
        if hmac.compare_digest(digest, record["hash"]):
            matched = record
    if matched is None:
        return None, "unknown"
    return matched, ("expired" if is_expired(matched, on) else "valid")


# --- local master list ------------------------------------------------------

def store_path():
    return os.environ.get("WRIGHTBI_GUEST_TOKEN_STORE") or os.path.join(
        config.data_dir(), STORE_FILENAME
    )


def read_store(path=None):
    path = path or store_path()
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as handle:
        return parse(handle.read())


def write_store(entries, path=None):
    path = path or store_path()
    payload = json.dumps(entries, indent=2, sort_keys=True) + "\n"
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(payload)
    os.replace(tmp, path)
    return path


def published_entries(raw=None):
    """The list this process will actually enforce."""
    if raw is None:
        raw = os.environ.get(ENV_VAR, "")
    return parse(raw)


def share_link(base_url, token):
    return f"{(base_url or '').rstrip('/')}/?t={token}"
