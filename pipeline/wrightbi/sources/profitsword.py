"""ProfitSword adapter: token caching + monthly extended pulls.

NOTE ON ENDPOINTS: the exact URL paths, request body shape, and the token
response field come from the Postman collection Nathan supplied. They are
config-driven (see config.json 'endpoints' + 'token_response_field') so you
can match them exactly without touching code. Sensible guesses are provided.
"""
import os, json, time, datetime
from .. import config, normalize
from .base import Source

TOKEN_CACHE = os.path.join(config.data_dir(), ".token_cache.json")
TOKEN_TTL_SECONDS = 55 * 60  # 60-min token, refresh with a 5-min safety buffer


class ProfitSword(Source):
    name = "profitsword"

    def __init__(self, cfg=None):
        cfg = cfg or config.load()["profitsword"]
        self.cfg = cfg
        self.base = cfg["base_url"].rstrip("/")
        self.ep = cfg["endpoints"]
        self.token_field = cfg.get("token_response_field", "access_token")

    # --- auth -------------------------------------------------------------
    def _cached_token(self):
        if not os.path.exists(TOKEN_CACHE):
            return None
        try:
            c = json.load(open(TOKEN_CACHE))
        except Exception:
            return None
        if time.time() < c.get("expires_at", 0):
            return c["token"]
        return None

    def token(self, force=False):
        if not force:
            t = self._cached_token()
            if t:
                return t
        import requests
        url = self.base + self.ep["token"]
        # Body shape is a guess; confirm against Postman. Common patterns are
        # JSON {username,password} or form-encoded. Try JSON first.
        resp = requests.post(url, json={
            "username": self.cfg["username"],
            "password": self.cfg["password"],
        }, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        token = data.get(self.token_field) or data.get("token") or data.get("accessToken")
        if not token:
            raise RuntimeError(f"Token not found in response keys: {list(data)}")
        json.dump({"token": token, "expires_at": time.time() + TOKEN_TTL_SECONDS},
                  open(TOKEN_CACHE, "w"))
        return token

    # --- pull -------------------------------------------------------------
    def pull(self, year, begin_month=1, end_month=12, dataset_id=-3,
             site_group=None, site_tag=None, item_list_id=None,
             include_totals="Y", include_zeros="N"):
        import requests
        params = {
            "year": year, "beginYear": year, "endYear": year,
            "beginMonth": begin_month, "endMonth": end_month,
            "datasetId": dataset_id,
            "includeTotals": include_totals,
            "includeZeros": include_zeros,
        }
        if item_list_id:
            params["itemList"] = item_list_id
        if site_tag:
            params["siteTag"] = site_tag
        else:
            params["siteGroup"] = site_group or self.cfg.get("default_site_group", "all")
        url = self.base + self.ep["monthly_extended"]
        resp = requests.get(url, params=params,
                            headers={"Authorization": f"Bearer {self.token()}"}, timeout=120)
        if resp.status_code == 401:
            # Cached token rejected (revoked or expired early). Re-auth once.
            resp = requests.get(url, params=params,
                                headers={"Authorization": f"Bearer {self.token(force=True)}"},
                                timeout=120)
        resp.raise_for_status()
        return resp.json()

    def normalize(self, records, scenario):
        return normalize.financial_rows(records, scenario, source=self.name)

    def scenarios(self):
        """[(name, dataset_id), ...] from config."""
        return [(s["name"], s["dataset_id"]) for s in self.cfg.get("scenarios", [])]
