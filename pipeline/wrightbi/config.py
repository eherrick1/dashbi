"""Config loading. Reads pipeline/config.json (real creds, gitignored).
Copy config.example.json -> config.json and fill in values."""
import json, os

_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/

def project_root():
    return _HERE

def data_dir():
    d = os.path.join(_HERE, "data")
    os.makedirs(d, exist_ok=True)
    return d

def db_path():
    # WRIGHTBI_DB repoints the store (tests, network mounts, shared location).
    return os.environ.get("WRIGHTBI_DB", os.path.join(data_dir(), "wrightbi.db"))

def load(path=None):
    path = path or os.path.join(_HERE, "config.json")
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"No config at {path}. Copy config.example.json -> config.json and fill it in."
        )
    with open(path) as f:
        return json.load(f)
