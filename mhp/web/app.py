from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlmodel import or_, select

from mhp import config
from mhp.models import LEAD_STATUSES, Lead, get_session
from mhp.normalize import format_phone_display

STATIC = Path(__file__).parent / "static"


class LeadPatch(BaseModel):
    status: Optional[str] = None
    notes: Optional[str] = None
    dnc: Optional[bool] = None
    lat: Optional[float] = None
    lng: Optional[float] = None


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
        "lat": lead.lat, "lng": lead.lng,
    }


def create_app(db_path: Optional[Path] = None) -> FastAPI:
    app = FastAPI(title="MHP Prospector")

    def session():
        return get_session(db_path)

    @app.get("/", response_class=HTMLResponse)
    def index():
        return (STATIC / "index.html").read_text()

    @app.get("/api/config")
    def get_config():
        return {"googleMapsApiKey": config.google_maps_key(), "statuses": list(LEAD_STATUSES)}

    @app.get("/api/leads")
    def list_leads(state: Optional[str] = None, status: Optional[str] = None,
                   q: Optional[str] = None, county: Optional[str] = None,
                   size: Optional[str] = None, has_phone: bool = False):
        with session() as s:
            stmt = select(Lead)
            if state:
                stmt = stmt.where(Lead.state == state.upper())
            if status:
                stmt = stmt.where(Lead.status.in_(status.split(",")))
            if county:
                stmt = stmt.where(Lead.county == county)
            if size:
                stmt = stmt.where(Lead.size.in_(size.split(",")))
            if has_phone:
                stmt = stmt.where(Lead.phone.is_not(None))
            if q:
                like = f"%{q}%"
                stmt = stmt.where(or_(Lead.park_name.ilike(like), Lead.owner_name.ilike(like),
                                      Lead.company.ilike(like), Lead.city.ilike(like),
                                      Lead.street.ilike(like), Lead.phone.ilike(like),
                                      Lead.county.ilike(like)))
            leads = s.exec(stmt.order_by(Lead.state, Lead.city, Lead.park_name)).all()
            features, unmapped = [], []
            for lead in leads:
                if lead.lat is not None and lead.lng is not None:
                    features.append({
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [lead.lng, lead.lat]},
                        "properties": lead_props(lead),
                    })
                else:
                    unmapped.append(lead_props(lead))
            states = sorted({st for st in s.exec(select(Lead.state).distinct()).all() if st})
            cstmt = select(Lead.county).distinct()
            if state:
                cstmt = cstmt.where(Lead.state == state.upper())
            counties = sorted({c for c in s.exec(cstmt).all() if c})
        return {"type": "FeatureCollection", "features": features,
                "unmapped": unmapped, "states": states, "counties": counties}

    @app.patch("/api/leads/{lead_id}")
    def patch_lead(lead_id: int, patch: LeadPatch):
        with session() as s:
            lead = s.get(Lead, lead_id)
            if not lead:
                raise HTTPException(404, "Lead not found")
            if patch.status is not None:
                if patch.status not in LEAD_STATUSES:
                    raise HTTPException(422, f"status must be one of {LEAD_STATUSES}")
                lead.status = patch.status
            if patch.notes is not None:
                lead.notes = patch.notes
            if patch.dnc is not None:
                lead.dnc = patch.dnc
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

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
