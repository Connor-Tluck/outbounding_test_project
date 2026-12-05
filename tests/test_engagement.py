from datetime import date, timedelta

from fastapi.testclient import TestClient

from mhp.dedupe import upsert_leads
from mhp.models import get_session
from mhp.sources.base import RawLead
from mhp.web.app import create_app


def _client(tmp_path, n=5):
    db = tmp_path / "t.db"
    with get_session(db) as s:
        upsert_leads(s, [RawLead(source="hifld", source_id=str(i), park_name=f"Park {i:02d}",
                                 state="TX" if i % 2 else "OK", phone=f"512-555-01{i:02d}",
                                 lat=30 + i / 100, lng=-97, extra={"county": "Travis", "size": "medium"})
                         for i in range(n)])
    return TestClient(create_app(db))


def test_pages_served(tmp_path):
    c = _client(tmp_path)
    for path in ("/", "/leads", "/analytics", "/static/leads.js", "/static/analytics.js", "/static/detail.js"):
        assert c.get(path).status_code == 200, path


def test_table_paging_sorting_filters(tmp_path):
    c = _client(tmp_path, n=12)
    r = c.get("/api/leads/table?page=2&page_size=5&sort=park_name&dir=desc").json()
    assert r["total"] == 12 and len(r["rows"]) == 5
    assert r["rows"][0]["park_name"] == "Park 06"
    assert c.get("/api/leads/table?state=TX").json()["total"] == 6
    assert c.get("/api/leads/table?q=Park 1").json()["total"] == 2  # Park 10, Park 11
    assert c.get("/api/leads/table?sort=bogus").status_code == 200  # falls back to park_name


def test_log_call_updates_lead_and_history(tmp_path):
    c = _client(tmp_path)
    lid = c.get("/api/leads/table").json()["rows"][0]["id"]
    fu = (date.today() + timedelta(days=3)).isoformat()
    r = c.post(f"/api/leads/{lid}/calls", json={"outcome": "voicemail", "note": "left msg", "follow_up_on": fu}).json()
    assert r["status"] == "contacted" and r["call_count"] == 1 and r["follow_up_on"] == fu
    assert r["last_contacted_at"]
    r = c.post(f"/api/leads/{lid}/calls", json={"outcome": "not_interested"}).json()
    assert r["status"] == "dead" and r["call_count"] == 2
    hist = c.get(f"/api/leads/{lid}/activity").json()
    kinds = [(h["kind"], h["outcome"] or h["to_status"]) for h in hist]
    assert ("call", "voicemail") in kinds and ("status", "contacted") in kinds and ("status", "dead") in kinds
    assert c.post(f"/api/leads/{lid}/calls", json={"outcome": "nope"}).status_code == 422


def test_patch_logs_status_and_notes_and_follow_up(tmp_path):
    c = _client(tmp_path)
    lid = c.get("/api/leads/table").json()["rows"][0]["id"]
    c.patch(f"/api/leads/{lid}", json={"status": "interested", "notes": "owner wants 2M"})
    c.patch(f"/api/leads/{lid}", json={"status": "interested", "notes": "owner wants 2M"})  # no-op: no new activity
    hist = c.get(f"/api/leads/{lid}/activity").json()
    assert [h["kind"] for h in hist].count("status") == 1
    assert [h["kind"] for h in hist].count("note") == 1
    r = c.patch(f"/api/leads/{lid}", json={"follow_up_on": date.today().isoformat()}).json()
    assert r["follow_up_on"] == date.today().isoformat()
    assert c.get("/api/leads/table?follow_up=due").json()["total"] == 1
    r = c.patch(f"/api/leads/{lid}", json={"clear_follow_up": True}).json()
    assert r["follow_up_on"] is None


def test_bulk_update(tmp_path):
    c = _client(tmp_path)
    ids = [r["id"] for r in c.get("/api/leads/table").json()["rows"][:3]]
    assert c.post("/api/leads/bulk", json={"ids": ids, "status": "contacted"}).json()["updated"] == 3
    assert c.get("/api/leads/table?status=contacted").json()["total"] == 3
    assert c.post("/api/leads/bulk", json={"ids": ids, "status": "bogus"}).status_code == 422


def test_export_csv_respects_filters(tmp_path):
    c = _client(tmp_path)
    r = c.get("/api/leads/export.csv?state=OK")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    lines = r.text.strip().splitlines()
    assert lines[0].startswith("id,park_name") and len(lines) == 1 + 3


def test_analytics(tmp_path):
    c = _client(tmp_path, n=6)
    rows = c.get("/api/leads/table").json()["rows"]
    c.post(f"/api/leads/{rows[0]['id']}/calls", json={"outcome": "spoke_owner"})
    c.post(f"/api/leads/{rows[1]['id']}/calls", json={"outcome": "no_answer"})
    c.patch(f"/api/leads/{rows[0]['id']}", json={"status": "interested", "follow_up_on": date.today().isoformat()})
    a = c.get("/api/analytics?days=7").json()
    k = a["kpis"]
    assert k["total"] == 6 and k["calls"] == 2 and k["connects"] == 1 and k["connect_rate"] == 50.0
    assert k["worked"] == 2 and k["interested"] == 1 and k["follow_ups_due"] == 1 and k["leads_touched"] == 2
    assert len(a["calls_by_day"]) == 7 and a["calls_by_day"][-1]["calls"] == 2
    assert {o["outcome"]: o["count"] for o in a["outcomes"]}["spoke_owner"] == 1
    assert {p["status"]: p["count"] for p in a["pipeline"]} == {"new": 4, "contacted": 1, "interested": 1, "dead": 0}
    assert sum(s["calls"] for s in a["by_state"]) == 2
    assert a["recent"] and a["follow_ups"][0]["id"] == rows[0]["id"]
    tx = c.get("/api/analytics?state=TX").json()
    assert tx["kpis"]["total"] == 3
