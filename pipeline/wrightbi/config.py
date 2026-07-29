"""Configuration with ignored .env and process-environment overrides."""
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
    override = os.environ.get("WRIGHTBI_DB")
    if override:
        return override
    return os.path.join(data_dir(), "wrightbi.db")


def _dotenv(path):
    """Read a small KEY=VALUE .env file without adding a dependency."""
    values = {}
    if not os.path.exists(path):
        return values
    with open(path, encoding="utf-8") as f:
        for line_number, raw in enumerate(f, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                raise ValueError(f"Invalid .env line {line_number}: expected KEY=VALUE")
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            values[key] = value
    return values


def _apply_env(cfg, env):
    tenant = env.get("WRIGHTBI_PROFITSWORD_BASE")
    if tenant:
        if "://" in tenant:
            tenant_url = tenant
        elif tenant.lower().endswith(".profitsage.net"):
            tenant_url = "https://" + tenant
        else:
            tenant_url = f"https://{tenant}.profitsage.net"
        cfg.setdefault("profitsword", {})["base_url"] = tenant_url.rstrip("/")
    overrides = {
        "WRIGHTBI_PROFITSWORD_BASE_URL": ("profitsword", "base_url"),
        "WRIGHTBI_PROFITSWORD_USERNAME": ("profitsword", "username"),
        "WRIGHTBI_PROFITSWORD_PASSWORD": ("profitsword", "password"),
        "WRIGHTBI_HE_BASE_URL": ("hotel_effectiveness", "base_url"),
        "WRIGHTBI_HE_USERNAME": ("hotel_effectiveness", "username"),
        "WRIGHTBI_HE_PASSWORD": ("hotel_effectiveness", "password"),
        "WRIGHTBI_HE_REVENUE_BEARER_TOKEN": (
            "hotel_effectiveness", "revenue_bearer_token"
        ),
        "WRIGHTBI_STR_WEEKLY_PASSWORD": ("str", "weekly_password"),
        "WRIGHTBI_STR_MONTHLY_PASSWORD": ("str", "monthly_password"),
        "WRIGHTBI_STR_DIR": ("str", "report_dir"),
        "WRIGHTBI_ALERT_WEBHOOK": ("scheduler", "alert_webhook"),
        "WRIGHTBI_GCS_BUCKET": ("hosting", "gcs_bucket"),
        "WRIGHTBI_GCS_OBJECT": ("hosting", "gcs_object"),
    }
    for env_name, (section, key) in overrides.items():
        value = env.get(env_name)
        if value:
            cfg.setdefault(section, {})[key] = value
    return cfg


def load(path=None, env_path=None):
    # WRIGHTBI_CONFIG repoints the config file. A Cloud Run secret volume mounted
    # onto /app/config.json would shadow the whole /app directory (hiding the
    # wrightbi package and entrypoint), so the job mounts the secret in its own
    # directory and points here with this override.
    path = path or os.environ.get("WRIGHTBI_CONFIG") or os.path.join(_HERE, "config.json")
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"No config at {path}. Copy config.example.json to config.json."
        )
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    env_path = env_path or os.path.join(_HERE, ".env")
    env = _dotenv(env_path)
    env.update(os.environ)
    return _apply_env(cfg, env)
