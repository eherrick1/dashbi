"""Hotel Effectiveness adapter.

HE exposes raw Labor Management data via HTTP GET, one hotel per request,
max 31 days and 20,000 records per call. Responses are XML.

Auth:
  - GetLabor / GetEmployees / GetCleans  -> HTTP Basic (username:password)
  - GetRevenue                           -> Bearer token (generation TBD; paste
                                            a token into config for now)

The base URL, endpoint paths, and the XML record element name are copied from
the in-app API Viewer and set in config.json (no code changes needed).
"""
import base64, datetime, sys
import xml.etree.ElementTree as ET
from .. import config, normalize
from .base import Source

# HE caps every call at 20,000 records. A window that returns at or above the
# cap has almost certainly been truncated silently by the API.
RECORD_LIMIT = 20000


def _check_cap(rows, start, end):
    if len(rows) >= RECORD_LIMIT:
        print(f"WARNING: window {start}..{end} returned {len(rows)} records, at the "
              f"HE 20k cap. Data is likely truncated; lower max_days_per_request "
              f"in config and re-pull this range.", file=sys.stderr)
    return rows


def _localname(tag):
    return tag.split("}")[-1] if "}" in tag else tag


def parse_xml(content, record_element=None):
    """Flatten an XML payload into a list of lowercase-keyed dicts.

    If record_element is None, auto-detect the repeating row element (the most
    common non-root tag). Best-effort: set 'record_element' in config once you
    see the real payload in API Viewer for a guaranteed-correct parse."""
    if isinstance(content, bytes):
        content = content.decode("utf-8", "replace")
    root = ET.fromstring(content)
    if not record_element:
        from collections import Counter
        counts = Counter(_localname(e.tag) for e in root.iter())
        counts.pop(_localname(root.tag), None)
        if not counts:
            return []
        record_element = counts.most_common(1)[0][0]
    rows = []
    for e in root.iter():
        if _localname(e.tag) != record_element:
            continue
        d = {}
        for k, v in e.attrib.items():
            d[_localname(k).lower()] = v
        for c in e:
            txt = (c.text or "").strip()
            if txt:
                d[_localname(c.tag).lower()] = txt
        rows.append(d)
    return rows


class HotelEffectiveness(Source):
    name = "hotel_effectiveness"

    def __init__(self, cfg=None):
        cfg = cfg or config.load()["hotel_effectiveness"]
        self.cfg = cfg
        self.base = cfg["base_url"].rstrip("/")
        self.ep = cfg["endpoints"]
        self.max_days = int(cfg.get("max_days_per_request", 25))
        self.record_element = cfg.get("record_element")

    # --- auth -------------------------------------------------------------
    def _basic_headers(self):
        pair = f"{self.cfg['username']}:{self.cfg['password']}".encode("ascii")
        return {"Authorization": "Basic " + base64.b64encode(pair).decode("ascii")}

    def _bearer_headers(self):
        tok = self.cfg.get("revenue_bearer_token", "")
        if not tok:
            raise RuntimeError("GetRevenue needs a bearer token in config "
                               "('revenue_bearer_token'). Generation endpoint TBD.")
        return {"Authorization": f"Bearer {tok}"}

    # --- helpers ----------------------------------------------------------
    def site_tag_for(self, location_id):
        for h in self.cfg.get("hotels", []):
            if str(h.get("he_location_id")) == str(location_id):
                return h.get("site_tag")
        return None

    @staticmethod
    def _windows(start, end, max_days):
        d0 = datetime.date.fromisoformat(start)
        d1 = datetime.date.fromisoformat(end)
        step = datetime.timedelta(days=max_days - 1)
        cur = d0
        while cur <= d1:
            wend = min(cur + step, d1)
            yield cur.isoformat(), wend.isoformat()
            cur = wend + datetime.timedelta(days=1)

    def _get(self, url, params, headers):
        import requests
        resp = requests.get(url, params=params, headers=headers, timeout=120)
        resp.raise_for_status()
        return resp.content

    # --- pulls (chunked by date window) -----------------------------------
    def pull_labor(self, location_id, start, end, datatype="1,2,3,6", **filters):
        recs = []
        for s, e in self._windows(start, end, self.max_days):
            params = {"locationid": location_id, "startdate": s, "enddate": e, "datatype": datatype}
            params.update({k: v for k, v in filters.items() if v is not None})
            recs += _check_cap(parse_xml(self._get(self.base + self.ep["labor"], params,
                                                   self._basic_headers()), self.record_element), s, e)
        return recs

    def pull_revenue(self, location_id, start, end, data_type="both"):
        recs = []
        for s, e in self._windows(start, end, self.max_days):
            params = {"hotelID": location_id, "startDate": s, "endDate": e, "dataType": data_type}
            recs += _check_cap(parse_xml(self._get(self.base + self.ep["revenue"], params,
                                                   self._bearer_headers()), self.record_element), s, e)
        return recs

    def pull_cleans(self, location_id, start, end, summary_type=None):
        recs = []
        for s, e in self._windows(start, end, self.max_days):
            params = {"locationid": location_id, "startdate": s, "enddate": e}
            if summary_type is not None:
                params["summarytype"] = summary_type
            recs += _check_cap(parse_xml(self._get(self.base + self.ep["cleans"], params,
                                                   self._basic_headers()), self.record_element), s, e)
        return recs

    def pull_employees(self, location_id, **date_filters):
        params = {"locationid": location_id}
        params.update({k: v for k, v in date_filters.items() if v is not None})
        return parse_xml(self._get(self.base + self.ep["employees"], params, self._basic_headers()),
                         self.record_element)

    # base interface
    def pull(self, method="labor", **kw):
        return {"labor": self.pull_labor, "revenue": self.pull_revenue,
                "cleans": self.pull_cleans, "employees": self.pull_employees}[method](**kw)

    def normalize(self, records, method="labor"):
        return {"labor": normalize.he_labor_rows, "revenue": normalize.he_revenue_rows,
                "cleans": normalize.he_cleans_rows, "employees": normalize.he_employee_rows}[method](records)
