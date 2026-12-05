"""Turn RawLeads into stored Leads, merging duplicates instead of inserting them twice."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Optional

from sqlmodel import Session, select

from mhp import normalize as n
from mhp.models import Lead
from mhp.sources.base import RawLead

MERGEABLE = ("park_name", "owner_name", "company", "phone", "email",
             "street", "city", "state", "zip", "county", "size", "source_id")


def to_lead_fields(raw: RawLead) -> dict:
    extra = dict(raw.extra or {})
    county = n.clean_str(raw.county) or n.clean_str(extra.pop("county", None))
    extra.pop("county", None)
    size = n.clean_str(extra.pop("size", None))
    return {
        "county": county.replace(" County", "") if county else None,
        "size": size.lower() if size else None,
        "park_name": n.clean_str(raw.park_name),
        "owner_name": n.clean_str(raw.owner_name),
        "company": n.clean_str(raw.company),
        "phone": n.normalize_phone(raw.phone),
        "email": n.normalize_email(raw.email),
        "street": n.clean_str(raw.street),
        "city": n.clean_str(raw.city),
        "state": n.normalize_state(raw.state),
        "zip": n.normalize_zip(raw.zip),
        "source_id": n.clean_str(raw.source_id),
        "source": raw.source,
        "extra": {k: v for k, v in extra.items() if n.clean_str(v) is not None},
    }


def dedupe_key(fields: dict) -> Optional[str]:
    """Address + phone when we have an address; otherwise fall back to phone/email/name."""
    phone = fields.get("phone") or ""
    if fields.get("street"):
        return f"a:{n.address_key(fields['street'], fields.get('city'), fields.get('state'), fields.get('zip'))}|{phone}"
    if fields.get("source_id") and not fields.get("source", "").startswith("file:"):
        return f"s:{fields['source']}:{fields['source_id']}"
    if phone:
        return f"p:{phone}"
    if fields.get("email"):
        return f"e:{fields['email']}"
    name = fields.get("park_name") or fields.get("owner_name") or fields.get("company")
    if name:
        return f"n:{name.lower()}|{(fields.get('city') or '').lower()}|{fields.get('state') or ''}"
    return None


@dataclass
class UpsertResult:
    inserted: int = 0
    merged: int = 0
    skipped: int = 0


def upsert_leads(session: Session, raws: Iterable[RawLead]) -> UpsertResult:
    result = UpsertResult()
    pending: dict = {}  # dedupe within the same batch before it hits the DB
    for raw in raws:
        fields = to_lead_fields(raw)
        key = dedupe_key(fields)
        if key is None:
            result.skipped += 1
            continue
        existing = pending.get(key) or session.exec(select(Lead).where(Lead.dedupe_key == key)).first()
        if existing:
            _merge(existing, fields)
            if existing.lat is None and raw.lat is not None and raw.lng is not None:
                existing.lat, existing.lng, existing.geocode_status = raw.lat, raw.lng, "matched"
            result.merged += 1
            session.add(existing)
            pending[key] = existing
            continue
        lead = Lead(**fields, dedupe_key=key)
        if raw.lat is not None and raw.lng is not None:
            lead.lat, lead.lng, lead.geocode_status = raw.lat, raw.lng, "matched"
        session.add(lead)
        pending[key] = lead
        result.inserted += 1
    session.commit()
    return result


def _merge(lead: Lead, fields: dict) -> None:
    """Fill blanks on the existing lead; never overwrite data the user already has."""
    address_changed = False
    for f in MERGEABLE:
        if not getattr(lead, f) and fields.get(f):
            setattr(lead, f, fields[f])
            address_changed |= f in ("street", "city", "state", "zip")
    if fields.get("extra"):
        lead.extra = {**fields["extra"], **(lead.extra or {})}
    if fields.get("source") and fields["source"] not in lead.source.split("+"):
        lead.source = f"{lead.source}+{fields['source']}"
    if address_changed and lead.geocode_status in ("no_match", "pending"):
        lead.geocode_status = "pending"
    lead.updated_at = datetime.utcnow()
