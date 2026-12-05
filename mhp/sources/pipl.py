"""Pipl Search API enrichment.

STATUS: written against Pipl's public Search API v5 docs, NOT yet tested with a live key.
Pipl charges per match, so `mhp enrich pipl` only sends leads that have an owner name and
are missing a phone or email, and it stops after --limit.

Pipl adds data to leads you already have: given an owner name and address, it returns
phones and emails.
"""
from __future__ import annotations

from typing import Optional

import httpx

from mhp import config
from mhp.models import Lead
from mhp.sources.base import NotConfigured, RawLead

API = "https://api.pipl.com/search/"


class PiplEnricher:
    name = "pipl"

    def __init__(self, client: Optional[httpx.Client] = None, min_match: float = 0.8):
        self.key = config.env("PIPL_API_KEY")
        if not self.key:
            raise NotConfigured("Pipl is not configured. Set PIPL_API_KEY in .env.")
        self.client = client or httpx.Client(timeout=30)
        self.min_match = min_match

    def enrich(self, lead: Lead) -> Optional[RawLead]:
        if not lead.owner_name:
            return None
        params = {"key": self.key, "raw_name": lead.owner_name,
                  "minimum_match": self.min_match, "country": "US"}
        addr = lead.one_line_address()
        if addr:
            params["raw_address"] = addr
        if lead.email:
            params["email"] = lead.email
        if lead.phone:
            params["phone"] = lead.phone
        r = self.client.get(API, params=params)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        person = r.json().get("person")
        if not person:  # ambiguous: only "possible_persons" came back
            return None
        phones = person.get("phones") or []
        emails = person.get("emails") or []
        return RawLead(
            source=self.name,
            phone=phones[0].get("display_international") if phones else None,
            email=emails[0].get("address") if emails else None,
            extra={"pipl_alt_phones": ", ".join(p.get("display_international", "") for p in phones[1:]) or None,
                   "pipl_alt_emails": ", ".join(e.get("address", "") for e in emails[1:]) or None},
        )
