from __future__ import annotations

import csv
import io
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import func
from sqlmodel import Session, or_, select

from mhp import analytics
from mhp.models import CALL_OUTCOMES, LEAD_STATUSES, Activity, Lead, get_session
from mhp.normalize import format_phone_display

STATIC = Path(__file__).parent / "static"
SORTABLE = {
    "park_name": Lead.park_name, "state": Lead.state, "county": Lead.county, "city": Lead.city,
    "size": Lead.size, "status": Lead.status, "phone": Lead.phone, "call_count": Lead.call_count,
    "last_contacted_at": Lead.last_contacted_at, "follow_up_on": Lead.follow_up_on,
    "updated_at": Lead.updated_at,
}


class Filters(BaseModel):
    q: Optional[str] = None
    state: Optional[str] = None
    county: Optional[str] = None
    status: Optional[str] = None
    size: Optional[str] = None
    has_phone: bool = False
    follow_up: Optional[str] = None  # due | scheduled
    never_called: bool = False

    def apply(self, stmt):
        if self.state:
            stmt = stmt.where(Lead.state == self.state.upper())
        if self.county:
            stmt = stmt.where(Lead.county == self.county)
        if self.status:
            stmt = stmt.where(Lead.status.in_(self.status.split(",")))
        if self.size:
            stmt = stmt.where(Lead.size.in_(self.size.split(",")))
        if self.has_phone:
            stmt = stmt.where(Lead.phone.is_not(None))
        if self.never_called:
            stmt = stmt.where(Lead.call_count == 0)
        if self.follow_up == "due":
            stmt = stmt.where(Lead.follow_up_on.is_not(None), Lead.follow_up_on <= date.today())
        elif self.follow_up == "scheduled":
            stmt = stmt.where(Lead.follow_up_on.is_not(None))
        if self.q:
            like = f"%{self.q}%"
            stmt = stmt.where(or_(Lead.park_name.ilike(like), Lead.owner_name.ilike(like),
                                  Lead.company.ilike(like), Lead.city.ilike(like),
                                  Lead.street.ilike(like), Lead.phone.ilike(like),
                                  Lead.county.ilike(like), Lead.notes.ilike(like)))
        return stmt


class LeadPatch(BaseModel):
    status: Optional[str] = None
    notes: Optional[str] = None
    dnc: Optional[bool] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    follow_up_on: Optional[date] = None
    clear_follow_up: bool = False


class CallLog(BaseModel):
    outcome: str
    note: Optional[str] = None
    follow_up_on: Optional[date] = None


class BulkUpdate(BaseModel):
    ids: List[int]
    status: Optional[str] = None
    follow_up_on: Optional[date] = None


def lead_props(lead: Lead) -> dict:
    return {
        "id": lead.id, "park_name": lead.park_name, "owner_name": lead.owner_name,
        "company": lead.company, "phone": lead.phone,
        "phone_display": format_phone_display(lead.phone), "email": lead.email,
        "address": lead.one_line_address(), "state": lead.state, "city": lead.city,
        "county": lead.county, "size": lead.size,
        "status": lead.status, "dnc": lead.dnc, "notes": lead.notes or "",
        "source": lead.source, "geocode_status": lead.geocode_status,
        "matched_address": lead.matched_address, "extra": lead.extra or {},
        "lat": lead.lat, "lng": lead.lng, "call_count": lead.call_count or 0,
        "last_contacted_at": _iso_utc(lead.last_contacted_at),
        "follow_up_on": lead.follow_up_on.isoformat() if lead.follow_up_on else None,
    }


def _iso_utc(ts: Optional[datetime]) -> Optional[str]:
    return ts.isoformat() + "Z" if ts else None


def _set_status(s: Session, lead: Lead, new: str) -> None:
    if new not in LEAD_STATUSES:
        raise HTTPException(422, f"status must be one of {LEAD_STATUSES}")
    if new != lead.status:
        s.add(Activity(lead_id=lead.id, kind="status", from_status=lead.status, to_status=new))
        lead.status = new


def create_app(db_path: Optional[Path] = None) -> FastAPI:
    app = FastAPI(title="MHP Prospector")

    def session():
        with get_session(db_path) as s:
            yield s

    # ---------- pages ----------
    for route, page in (("/", "index.html"), ("/leads", "leads.html"), ("/analytics", "analytics.html")):
        def make(page=page):
            def handler():
                return HTMLResponse((STATIC / page).read_text())
            return handler
        app.get(route, response_class=HTMLResponse)(make())

    @app.get("/api/config")
    def get_config():
        return {"statuses": list(LEAD_STATUSES), "outcomes": list(CALL_OUTCOMES)}

    @app.get("/api/facets")
    def facets(state: Optional[str] = None, s: Session = Depends(session)):
        states = sorted({x for x in s.exec(select(Lead.state).distinct()).all() if x})
        cstmt = select(Lead.county).distinct()
        if state:
            cstmt = cstmt.where(Lead.state == state.upper())
        counties = sorted({c for c in s.exec(cstmt).all() if c})
        return {"states": states, "counties": counties}

    # ---------- map data ----------
    @app.get("/api/leads")
    def list_leads(f: Filters = Depends(), s: Session = Depends(session)):
        leads = s.exec(f.apply(select(Lead)).order_by(Lead.state, Lead.city, Lead.park_name)).all()
        features, unmapped = [], []
        for lead in leads:
            if lead.lat is not None and lead.lng is not None:
                features.append({"type": "Feature",
                                 "geometry": {"type": "Point", "coordinates": [lead.lng, lead.lat]},
                                 "properties": lead_props(lead)})
            else:
                unmapped.append(lead_props(lead))
        fc = facets(f.state, s)
        return {"type": "FeatureCollection", "features": features, "unmapped": unmapped, **fc}

    # ---------- table ----------
    @app.get("/api/leads/table")
    def table(f: Filters = Depends(), page: int = 1, page_size: int = 50, sort: str = "park_name",
              dir: str = "asc", s: Session = Depends(session)):
        page_size = max(1, min(page_size, 500))
        page = max(1, page)
        col = SORTABLE.get(sort, Lead.park_name)
        order = col.desc().nulls_last() if dir == "desc" else col.asc().nulls_last()
        total = s.exec(f.apply(select(func.count()).select_from(Lead))).one()
        rows = s.exec(f.apply(select(Lead)).order_by(order, Lead.id)
                      .offset((page - 1) * page_size).limit(page_size)).all()
        return {"rows": [lead_props(l) for l in rows], "total": total, "page": page,
                "page_size": page_size}

    @app.get("/api/leads/export.csv")
    def export_csv(f: Filters = Depends(), s: Session = Depends(session)):
        cols = ["id", "park_name", "owner_name", "company", "phone", "email", "street", "city",
                "state", "zip", "county", "size", "status", "dnc", "call_count",
                "last_contacted_at", "follow_up_on", "notes", "source"]
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(cols)
        for l in s.exec(f.apply(select(Lead)).order_by(Lead.state, Lead.park_name)).all():
            w.writerow([getattr(l, c) if getattr(l, c) is not None else "" for c in cols])
        buf.seek(0)
        name = f"mhp-leads-{date.today().isoformat()}.csv"
        return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                                 headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.post("/api/leads/bulk")
    def bulk(body: BulkUpdate, s: Session = Depends(session)):
        if not body.ids:
            return {"updated": 0}
        if len(body.ids) > 5000:
            raise HTTPException(422, "At most 5000 leads per bulk update")
        leads = s.exec(select(Lead).where(Lead.id.in_(body.ids))).all()
        for lead in leads:
            if body.status:
                _set_status(s, lead, body.status)
            if body.follow_up_on:
                lead.follow_up_on = body.follow_up_on
            lead.updated_at = datetime.utcnow()
            s.add(lead)
        s.commit()
        return {"updated": len(leads)}

    # ---------- single lead ----------
    def _get(s: Session, lead_id: int) -> Lead:
        lead = s.get(Lead, lead_id)
        if not lead:
            raise HTTPException(404, "Lead not found")
        return lead

    @app.get("/api/leads/{lead_id}")
    def get_lead(lead_id: int, s: Session = Depends(session)):
        return lead_props(_get(s, lead_id))

    @app.patch("/api/leads/{lead_id}")
    def patch_lead(lead_id: int, patch: LeadPatch, s: Session = Depends(session)):
        lead = _get(s, lead_id)
        if patch.status is not None:
            _set_status(s, lead, patch.status)
        if patch.notes is not None and patch.notes != (lead.notes or ""):
            s.add(Activity(lead_id=lead.id, kind="note", note=patch.notes[:500]))
            lead.notes = patch.notes
        if patch.dnc is not None:
            lead.dnc = patch.dnc
        if patch.clear_follow_up:
            lead.follow_up_on = None
        elif patch.follow_up_on is not None:
            lead.follow_up_on = patch.follow_up_on
        if (patch.lat is None) != (patch.lng is None):
            raise HTTPException(422, "lat and lng must be set together")
        if patch.lat is not None:
            if not (-90 <= patch.lat <= 90 and -180 <= patch.lng <= 180):
                raise HTTPException(422, "lat/lng out of range")
            lead.lat, lead.lng, lead.geocode_status = patch.lat, patch.lng, "manual"
        lead.updated_at = datetime.utcnow()
        s.add(lead)
        s.commit()
        s.refresh(lead)
        return lead_props(lead)

    @app.post("/api/leads/{lead_id}/calls")
    def log_call(lead_id: int, body: CallLog, s: Session = Depends(session)):
        if body.outcome not in CALL_OUTCOMES:
            raise HTTPException(422, f"outcome must be one of {CALL_OUTCOMES}")
        lead = _get(s, lead_id)
        now = datetime.utcnow()
        s.add(Activity(lead_id=lead.id, kind="call", outcome=body.outcome,
                       note=(body.note or None), created_at=now))
        lead.call_count = (lead.call_count or 0) + 1
        lead.last_contacted_at = now
        if lead.status == "new":
            _set_status(s, lead, "contacted")
        if body.outcome == "not_interested":
            _set_status(s, lead, "dead")
        if body.outcome == "wrong_number":
            lead.extra = {**(lead.extra or {}), "phone_flag": "wrong number reported"}
        if body.follow_up_on:
            lead.follow_up_on = body.follow_up_on
        lead.updated_at = now
        s.add(lead)
        s.commit()
        s.refresh(lead)
        return lead_props(lead)

    @app.get("/api/leads/{lead_id}/activity")
    def activity(lead_id: int, s: Session = Depends(session)):
        _get(s, lead_id)
        acts = s.exec(select(Activity).where(Activity.lead_id == lead_id)
                      .order_by(Activity.created_at.desc()).limit(100)).all()
        return [{"kind": a.kind, "outcome": a.outcome, "from_status": a.from_status,
                 "to_status": a.to_status, "note": a.note, "at": _iso_utc(a.created_at)} for a in acts]

    # ---------- analytics ----------
    @app.get("/api/analytics")
    def get_analytics(days: int = 30, state: Optional[str] = None, s: Session = Depends(session)):
        return analytics.build(s, days=max(1, min(days, 365)), state=state)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
