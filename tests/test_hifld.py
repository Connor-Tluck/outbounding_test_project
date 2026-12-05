import httpx
import respx
from sqlmodel import select

from mhp.dedupe import upsert_leads
from mhp.models import Lead
from mhp.sources.hifld import HifldSource, build_where, to_raw

BASE = "https://example.test/FeatureServer/0"

ATTRS = {
    "OBJECTID": 1, "MHPID": 12767, "NAME": "BALDWIN MOBILE HOME MANOR", "ADDRESS": "400 DATE PALM AVENUE",
    "CITY": "MCALLEN", "STATE": "TX", "ZIP": "78501", "TELEPHONE": "(956) 682-4411",
    "TYPE": "MOBILE HOME PARK", "STATUS": "OPEN", "COUNTY": "HIDALGO", "LATITUDE": 26.206,
    "LONGITUDE": -98.221, "WEBSITE": "NOT AVAILABLE", "UNITS": -999, "SIZE": "MEDIUM (51-100)",
}


def test_build_where():
    w = build_where(["tx", "ok"], county="Hidalgo County", min_size="medium", with_phone=True)
    assert "STATE IN ('TX','OK')" in w
    assert "UPPER(COUNTY) = 'HIDALGO'" in w
    assert "SIZE IN ('MEDIUM (51-100)','LARGE (>100)')" in w
    assert "TYPE <> 'RECREATIONAL VEHICLE PARK'" in w
    assert "TELEPHONE <> 'NOT AVAILABLE'" in w
    assert "O''BRIEN" in build_where(county="O'Brien")  # quotes escaped


def test_to_raw_cleans_fields():
    r = to_raw(ATTRS)
    assert r.park_name == "Baldwin Mobile Home Manor"
    assert r.street == "400 Date Palm Avenue"
    assert r.extra["county"] == "Hidalgo" and r.extra["size"] == "medium"
    assert r.extra["units"] is None and r.extra["website"] is None
    assert (r.lat, r.lng) == (26.206, -98.221)


@respx.mock
def test_fetch_pages_and_upserts(session):
    def handler(request):
        p = request.url.params
        if p.get("returnCountOnly") == "true":
            return httpx.Response(200, json={"count": 3})
        off = int(p["resultOffset"])
        feats = [{"attributes": {**ATTRS, "OBJECTID": i, "MHPID": i, "ADDRESS": f"{i} MAIN ST",
                                 "TELEPHONE": "NOT AVAILABLE"}}
                 for i in range(off, min(off + 2, 3))]
        return httpx.Response(200, json={"features": feats})

    respx.get(f"{BASE}/query").mock(side_effect=handler)
    src = HifldSource(mirrors=[BASE])
    src_page = __import__("mhp.sources.hifld", fromlist=["PAGE"])
    old = src_page.PAGE
    src_page.PAGE = 2
    try:
        result = upsert_leads(session, src.fetch(where="1=1"))
    finally:
        src_page.PAGE = old
    assert result.inserted == 3
    leads = session.exec(select(Lead)).all()
    assert all(l.geocode_status == "matched" and l.county == "Hidalgo" and l.size == "medium" for l in leads)
    assert all(l.phone is None for l in leads)
    # re-pull is idempotent
    assert upsert_leads(session, src.fetch(where="1=1")).inserted == 0


@respx.mock
def test_falls_back_to_next_mirror():
    respx.get("https://down.test/query").mock(return_value=httpx.Response(500))
    respx.get(f"{BASE}/query").mock(return_value=httpx.Response(200, json={"count": 7}))
    src = HifldSource(mirrors=["https://down.test", BASE])
    assert src.count("1=1") == 7 and src.base == BASE
