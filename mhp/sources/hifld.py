"""Free nationwide mobile home park list (HIFLD "Mobile Home Parks").

The dataset was published by DHS / Oak Ridge National Laboratory through HIFLD Open. HIFLD Open
shut down in August 2025, but public ArcGIS copies remain. Each park has a name, address,
office phone (about a third of parks), county, size class, and coordinates. It has no owner
names, so finding owners takes county records or a skip-tracing service.

Most records were last validated around 2013, so expect some phones to be stale and some parks
to have closed or changed hands.
"""
from __future__ import annotations

from typing import Iterable, List, Optional

import httpx

from mhp.sources.base import RawLead

# Public copies of the dataset, tried in order. Each must expose the original HIFLD fields.
MIRRORS = [
    "https://services.arcgis.com/0ZRg6WRC7mxSLyKX/ArcGIS/rest/services/Mobile_Home_Parks/FeatureServer/0",
    "https://maps.nccs.nasa.gov/mapping/rest/services/hifld_open/public_venues/FeatureServer/3",
]
PAGE = 2000  # server maxRecordCount
NA = {"NOT AVAILABLE", "", "-999", "NONE"}

SIZES = {  # CLI name -> HIFLD SIZE values at or above that size
    "small": ["SMALL (<50)", "MEDIUM (51-100)", "LARGE (>100)"],
    "medium": ["MEDIUM (51-100)", "LARGE (>100)"],
    "large": ["LARGE (>100)"],
}
SIZE_LABEL = {"SMALL (<50)": "small", "MEDIUM (51-100)": "medium", "LARGE (>100)": "large"}


def _q(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def build_where(states: Optional[List[str]] = None, county: Optional[str] = None,
                min_size: str = "small", include_rv: bool = False,
                with_phone: bool = False, include_closed: bool = False) -> str:
    clauses = []
    if states:
        clauses.append(f"STATE IN ({','.join(_q(s.upper()) for s in states)})")
    if county:
        clauses.append(f"UPPER(COUNTY) = {_q(county.upper().replace(' COUNTY', ''))}")
    if min_size not in SIZES:
        raise ValueError(f"min_size must be one of {list(SIZES)}")
    if min_size != "small":
        clauses.append(f"SIZE IN ({','.join(_q(s) for s in SIZES[min_size])})")
    if not include_rv:
        clauses.append("TYPE <> 'RECREATIONAL VEHICLE PARK'")
    if with_phone:
        clauses.append("TELEPHONE <> 'NOT AVAILABLE'")
    if not include_closed:
        clauses.append("STATUS <> 'CLOSED'")
    return " AND ".join(clauses) or "1=1"


def _clean(v) -> Optional[str]:
    if v is None:
        return None
    s = str(v).strip()
    return None if s.upper() in NA else s


def _title(s: Optional[str]) -> Optional[str]:
    """HIFLD is ALL CAPS; make it readable without mangling short tokens like 'MHP' or 'RV'."""
    if not s:
        return s
    keep = {"MHP", "RV", "MHC", "LLC", "II", "III", "IV", "NE", "NW", "SE", "SW", "US", "KOA"}
    return " ".join(w if w in keep else w.capitalize() for w in s.split())


def to_raw(a: dict) -> RawLead:
    units = a.get("UNITS")
    return RawLead(
        source="hifld",
        source_id=str(a.get("MHPID") or a.get("OBJECTID")),
        park_name=_title(_clean(a.get("NAME"))),
        phone=_clean(a.get("TELEPHONE")),
        street=_title(_clean(a.get("ADDRESS"))),
        city=_title(_clean(a.get("CITY"))),
        state=_clean(a.get("STATE")),
        zip=_clean(a.get("ZIP")),
        lat=a.get("LATITUDE"), lng=a.get("LONGITUDE"),
        extra={
            "county": _title(_clean(a.get("COUNTY"))),
            "size": SIZE_LABEL.get(a.get("SIZE") or "", None),
            "units": str(units) if isinstance(units, (int, float)) and units > 0 else None,
            "park_type": _title(_clean(a.get("TYPE"))),
            "website": _clean(a.get("WEBSITE")),
            "listing_status": _title(_clean(a.get("STATUS"))),
        },
    )


class HifldSource:
    name = "hifld"

    def __init__(self, client: Optional[httpx.Client] = None, mirrors: Optional[List[str]] = None):
        self.client = client or httpx.Client(timeout=90)
        self.mirrors = mirrors or MIRRORS

    def count(self, where: str) -> int:
        last_err: Optional[Exception] = None
        for base in self.mirrors:
            try:
                r = self.client.get(f"{base}/query", params={"where": where, "returnCountOnly": "true", "f": "json"})
                r.raise_for_status()
                data = r.json()
                if "count" in data:
                    self.base = base
                    return int(data["count"])
                last_err = RuntimeError(data.get("error", data))
            except (httpx.HTTPError, ValueError) as e:
                last_err = e
        raise RuntimeError(f"No HIFLD mirror reachable: {last_err}")

    def fetch(self, where: str = "1=1", limit: Optional[int] = None, progress=None, **_q) -> Iterable[RawLead]:
        total = self.count(where)
        if limit:
            total = min(total, limit)
        offset = 0
        while offset < total:
            r = self.client.get(f"{self.base}/query", params={
                "where": where, "outFields": "*", "returnGeometry": "false",
                "orderByFields": "OBJECTID", "resultOffset": offset,
                "resultRecordCount": min(PAGE, total - offset), "f": "json",
            })
            r.raise_for_status()
            data = r.json()
            if "error" in data:
                raise RuntimeError(f"HIFLD query failed: {data['error']}")
            feats = data.get("features", [])
            if not feats:
                break
            for f in feats:
                yield to_raw(f["attributes"])
            offset += len(feats)
            if progress:
                progress(offset, total)
