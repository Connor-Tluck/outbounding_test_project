import zipfile

from fastapi.testclient import TestClient

from mhp.dedupe import upsert_leads
from mhp.export.kml import export
from mhp.models import Lead, get_session
from mhp.sources.base import RawLead
from mhp.web.app import create_app


def _seed(db):
    with get_session(db) as s:
        upsert_leads(s, [
            RawLead(source="t", park_name="Mapped Park", street="1 A St", zip="78701", state="TX",
                    phone="512-555-0101", lat=30.27, lng=-97.74),
            RawLead(source="t", park_name="Unmapped Park", street="2 B St", zip="37201", state="TN"),
        ])


def test_api_list_and_patch(tmp_path):
    db = tmp_path / "t.db"
    _seed(db)
    client = TestClient(create_app(db))

    assert client.get("/").status_code == 200
    data = client.get("/api/leads").json()
    assert len(data["features"]) == 1 and len(data["unmapped"]) == 1
    assert data["states"] == ["TN", "TX"]
    assert data["features"][0]["properties"]["phone_display"] == "(512) 555-0101"
    assert len(client.get("/api/leads?state=tn").json()["unmapped"]) == 1
    assert len(client.get("/api/leads?q=mapped park").json()["features"]) == 1

    lid = data["unmapped"][0]["id"]
    r = client.patch(f"/api/leads/{lid}", json={"status": "contacted", "notes": "call back Tue",
                                                 "lat": 36.16, "lng": -86.78})
    assert r.status_code == 200
    assert r.json()["geocode_status"] == "manual"
    data = client.get("/api/leads?status=contacted").json()
    assert data["features"][0]["properties"]["notes"] == "call back Tue"

    assert client.patch(f"/api/leads/{lid}", json={"status": "bogus"}).status_code == 422
    assert client.patch(f"/api/leads/{lid}", json={"lat": 1}).status_code == 422
    assert client.patch("/api/leads/9999", json={}).status_code == 404


def test_export_kmz(tmp_path):
    out = tmp_path / "leads.kmz"
    leads = [Lead(id=1, park_name="A & B Park", lat=30.0, lng=-97.0, phone="+15125550101", status="interested"),
             Lead(id=2, park_name="No coords")]
    assert export(leads, out) == 1
    with zipfile.ZipFile(out) as z:
        kml = z.read(z.namelist()[0]).decode()
    assert "A &amp; B Park" in kml and "-97.0,30.0" in kml and "tel:+15125550101" in kml
