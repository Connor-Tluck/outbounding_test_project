"""ZoomInfo Enterprise API source.

STATUS: written against ZoomInfo's public Enterprise API docs, NOT yet tested with live
credentials. Expect to adjust field names once you can make a real call. ZoomInfo gates
endpoints and output fields per contract, so check what your plan includes.

Flow: authenticate -> search companies matching MHP keywords in a state ->
search contacts at those companies -> enrich contacts for phones/emails/addresses.
Enrich calls consume ZoomInfo credits; `limit` caps how many contacts are enriched.
"""
from __future__ import annotations

from typing import Iterable, List, Optional

import httpx

from mhp import config
from mhp.sources.base import NotConfigured, RawLead

API = "https://api.zoominfo.com"
DEFAULT_KEYWORDS = "mobile home park OR manufactured housing community OR RV park"
CONTACT_FIELDS = ["id", "firstName", "lastName", "jobTitle", "email", "phone", "mobilePhone",
                  "directPhoneDoNotCall", "mobilePhoneDoNotCall", "companyId", "companyName",
                  "street", "city", "state", "zipCode"]


class ZoomInfoSource:
    name = "zoominfo"

    def __init__(self, client: Optional[httpx.Client] = None):
        self.username = config.env("ZOOMINFO_USERNAME")
        self.password = config.env("ZOOMINFO_PASSWORD")
        if not (self.username and self.password):
            raise NotConfigured(
                "ZoomInfo is not configured. Set ZOOMINFO_USERNAME and ZOOMINFO_PASSWORD in .env "
                "(PKI auth via ZOOMINFO_CLIENT_ID + ZOOMINFO_PRIVATE_KEY_PATH is not wired up yet)."
            )
        self.client = client or httpx.Client(base_url=API, timeout=60)
        self._jwt: Optional[str] = None

    def _auth(self) -> dict:
        if not self._jwt:
            r = self.client.post("/authenticate", json={"username": self.username,
                                                       "password": self.password})
            r.raise_for_status()
            self._jwt = r.json()["jwt"]
        return {"Authorization": f"Bearer {self._jwt}"}

    def _post(self, path: str, body: dict) -> dict:
        r = self.client.post(path, json=body, headers=self._auth())
        r.raise_for_status()
        return r.json()

    def _company_ids(self, state: Optional[str], keywords: str, max_companies: int) -> List[str]:
        ids: List[str] = []
        page = 1
        while len(ids) < max_companies:
            body = {"industryKeywords": keywords, "rpp": 100, "page": page}
            if state:
                body["state"] = state
            data = self._post("/search/company", body)
            batch = [str(c["id"]) for c in data.get("data", [])]
            ids.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        return ids[:max_companies]

    def fetch(self, state: Optional[str] = None, keywords: str = DEFAULT_KEYWORDS,
              limit: int = 100, **_query) -> Iterable[RawLead]:
        company_ids = self._company_ids(state, keywords, max_companies=limit)
        if not company_ids:
            return
        contacts = self._post("/search/contact", {
            "companyId": ",".join(company_ids),
            "managementLevel": "C-Level,VP-Level,Director",
            "rpp": min(limit, 100),
        }).get("data", [])[:limit]
        if not contacts:
            return
        enriched = self._post("/enrich/contact", {
            "matchPersonInput": [{"personId": c["id"]} for c in contacts],
            "outputFields": CONTACT_FIELDS,
        })
        for item in enriched.get("data", {}).get("result", []):
            for p in item.get("data", []):
                dnc = bool(p.get("directPhoneDoNotCall") or p.get("mobilePhoneDoNotCall"))
                yield RawLead(
                    source=self.name,
                    source_id=str(p.get("id")),
                    owner_name=" ".join(x for x in (p.get("firstName"), p.get("lastName")) if x),
                    company=p.get("companyName"),
                    phone=p.get("phone") or p.get("mobilePhone"),
                    email=p.get("email"),
                    street=p.get("street"), city=p.get("city"),
                    state=p.get("state"), zip=p.get("zipCode"),
                    extra={"job_title": p.get("jobTitle"),
                           "zoominfo_company_id": p.get("companyId"),
                           "zoominfo_dnc_flag": "yes" if dnc else None},
                )
