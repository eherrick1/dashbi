"""ProfitSword adapter: token caching and monthly extended pulls."""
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
            with open(TOKEN_CACHE, encoding="utf-8") as f:
                c = json.load(f)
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
        username = self.cfg.get("username", "")
        password = self.cfg.get("password", "")
        if not username or not password or "REPLACE_ME" in (username, password):
            raise RuntimeError(
                "ProfitSword credentials are not configured. Set "
                "WRIGHTBI_PROFITSWORD_USERNAME and "
                "WRIGHTBI_PROFITSWORD_PASSWORD in pipeline/.env."
            )
        import requests
        url = self.base + self.ep["token"]
        # ProfitSage uses the ASP.NET OAuth password grant with form encoding.
        resp = requests.post(url, data={
            "grant_type": "password",
            "username": username,
            "password": password,
        }, timeout=30)
        if not resp.ok:
            raise RuntimeError(
                f"ProfitSword authentication failed with HTTP {resp.status_code}."
            )
        data = resp.json()
        token = data.get(self.token_field) or data.get("token") or data.get("accessToken")
        if not token:
            raise RuntimeError(f"Token not found in response keys: {list(data)}")
        with open(TOKEN_CACHE, "w", encoding="utf-8") as f:
            json.dump(
                {"token": token, "expires_at": time.time() + TOKEN_TTL_SECONDS}, f
            )
        return token

    # --- pull -------------------------------------------------------------
    def pull(self, year, begin_month=1, end_month=12, dataset_id=-3,
             site_group=None, site_tag=None, item_list_id=None,
             include_totals="Y", include_zeros="N"):
        import requests
        params = {
            "year": year, "eyear": year,
            "begmonth": begin_month, "endmonth": end_month,
            "dataSetID": dataset_id,
            "includeTotals": include_totals,
            "includeZeroes": include_zeros,
        }
        if item_list_id:
            params["itemList"] = item_list_id
        if site_tag:
            params["siteTag"] = site_tag
        else:
            params["siteGroup"] = (
                site_group or self.cfg.get("default_site_group", "all")
            )
        url = self.base + self.ep["monthly_extended"]
        token = self.token()
        params["access_token"] = token
        resp = requests.get(url, params=params,
                            headers={"Authorization": f"Bearer {token}"}, timeout=120)
        if resp.status_code == 401:
            # Cached token rejected (revoked or expired early). Re-auth once.
            token = self.token(force=True)
            params["access_token"] = token
            resp = requests.get(url, params=params,
                                headers={"Authorization": f"Bearer {token}"},
                                timeout=120)
        if not resp.ok:
            # Do not use raise_for_status here. The prepared URL contains the
            # access_token query parameter and must never appear in an error.
            raise RuntimeError(
                f"ProfitSword monthly pull failed with HTTP {resp.status_code}."
            )
        return resp.json()

    def normalize(self, records, scenario):
        return normalize.financial_rows(records, scenario, source=self.name)

    def pull_guest_scores(self, year):
        """Pull consolidated brand guest scores from ProfitSword GSS."""
        import requests
        url = self.base + self.ep["gss"]
        token = self.token()
        params = {"year": year, "access_token": token}
        resp = requests.get(
            url, params=params,
            headers={"Authorization": f"Bearer {token}"}, timeout=120
        )
        if resp.status_code == 401:
            token = self.token(force=True)
            params["access_token"] = token
            resp = requests.get(
                url, params=params,
                headers={"Authorization": f"Bearer {token}"}, timeout=120
            )
        if not resp.ok:
            raise RuntimeError(
                f"ProfitSword GSS pull failed with HTTP {resp.status_code}."
            )
        return resp.json()

    def normalize_guest_scores(self, records):
        return normalize.guest_score_rows(records)

    def pull_sales_pace_rooms(self, start, end, as_of_date, site_tag):
        """Pull booking-detail rooms and revenue for one site and snapshot."""
        import requests
        url = self.base + self.ep.get(
            "sales_pace_rooms", "/PS-Handlers/api/DataPortalv3/SalesPaceRooms"
        )
        token = self.token()
        params = {
            "BD": start, "ED": end, "AsOfDate": as_of_date,
            "siteTag": site_tag, "access_token": token,
        }
        resp = requests.get(
            url, params=params,
            headers={"Authorization": f"Bearer {token}"}, timeout=120
        )
        if resp.status_code == 401:
            token = self.token(force=True)
            params["access_token"] = token
            resp = requests.get(
                url, params=params,
                headers={"Authorization": f"Bearer {token}"}, timeout=120
            )
        if not resp.ok:
            raise RuntimeError(
                f"ProfitSword sales pace pull failed with HTTP {resp.status_code}."
            )
        data = resp.json()
        if not isinstance(data, list):
            raise RuntimeError("ProfitSword sales pace response was not a record list.")
        return data

    def normalize_sales_pace(self, records):
        return normalize.sales_pace_rows(records)

    def pull_daily(self, start, end, dataset_id, site_tag, as_of_date=None,
                   include_totals="Y", include_zeros="N"):
        """Pull DailyExtended item-tag rows for one site and date window."""
        import requests
        url = self.base + self.ep.get(
            "daily_extended", "/PS-Handlers/api/DataPortalv3/DailyExtended"
        )
        token = self.token()
        params = {
            "BD": start, "ED": end, "dataSetID": dataset_id,
            "siteTag": site_tag, "includeTotals": include_totals,
            "includeZeroes": include_zeros, "access_token": token,
        }
        if as_of_date:
            params["AsOfDate"] = as_of_date
        resp = requests.get(
            url, params=params,
            headers={"Authorization": f"Bearer {token}"}, timeout=120
        )
        if resp.status_code == 401:
            token = self.token(force=True)
            params["access_token"] = token
            resp = requests.get(
                url, params=params,
                headers={"Authorization": f"Bearer {token}"}, timeout=120
            )
        if not resp.ok:
            raise RuntimeError(
                f"ProfitSword daily pull failed with HTTP {resp.status_code}."
            )
        data = resp.json()
        if not isinstance(data, list):
            raise RuntimeError("ProfitSword daily response was not a record list.")
        return data

    def normalize_daily(self, records, scenario):
        return normalize.daily_room_rows(records, scenario)

    def scenarios(self):
        """[(name, dataset_id), ...] from config."""
        return [(s["name"], s["dataset_id"]) for s in self.cfg.get("scenarios", [])]
