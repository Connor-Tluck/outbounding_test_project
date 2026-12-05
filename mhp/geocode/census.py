"""US Census Bureau batch geocoder (free, no API key).

Docs: https://geocoding.geo.census.gov/geocoder/Geocoding_Services_API.pdf
Results are stored on each Lead, so a lead is only sent once unless you retry misses.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import httpx
from sqlmodel import Session, select

from mhp.models import Lead

BATCH_URL = "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"
BENCHMARK = "Public_AR_Current"
MAX_BATCH = 10_000  # Census hard limit per request
DEFAULT_BATCH = 1_000  # smaller batches fail less often and report progress sooner


@dataclass
class GeoResult:
    status: str  # matched | tie | no_match
    lat: Optional[float] = None
    lng: Optional[float] = None
    matched_address: Optional[str] = None


@dataclass
class GeocodeReport:
    matched: int = 0
    tie: int = 0
    no_match: int = 0
    skipped: int = 0  # no street address to send
    misses: List[Lead] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.matched + self.tie + self.no_match


def build_batch_csv(rows: Sequence[Tuple[str, str, str, str, str]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    for row in rows:
        writer.writerow(row)
    return buf.getvalue()


def parse_batch_response(text: str) -> Dict[str, GeoResult]:
    """Parse Census batch output.

    Columns: id, input address, Match|No_Match|Tie, Exact|Non_Exact, matched address,
    "lon,lat", tigerline id, side. Rows come back in arbitrary order.
    """
    results: Dict[str, GeoResult] = {}
    for row in csv.reader(io.StringIO(text)):
        if not row or not row[0].strip():
            continue
        rid = row[0].strip()
        flag = row[2].strip().lower() if len(row) > 2 else ""
        if flag == "match" and len(row) > 5 and "," in row[5]:
            lon, lat = (float(x) for x in row[5].split(","))
            results[rid] = GeoResult("matched", lat=lat, lng=lon, matched_address=row[4].strip())
        elif flag == "tie":
            results[rid] = GeoResult("tie")
        else:
            results[rid] = GeoResult("no_match")
    return results


def geocode_rows(rows: Sequence[Tuple[str, str, str, str, str]],
                 client: Optional[httpx.Client] = None, timeout: float = 300.0
                 ) -> Dict[str, GeoResult]:
    """rows = [(id, street, city, state, zip), ...], at most MAX_BATCH."""
    if len(rows) > MAX_BATCH:
        raise ValueError(f"Census accepts at most {MAX_BATCH} rows per batch")
    own = client is None
    client = client or httpx.Client(timeout=timeout)
    try:
        resp = client.post(
            BATCH_URL,
            data={"benchmark": BENCHMARK},
            files={"addressFile": ("addresses.csv", build_batch_csv(rows), "text/csv")},
        )
        resp.raise_for_status()
        return parse_batch_response(resp.text)
    finally:
        if own:
            client.close()


def geocode_pending(session: Session, retry_misses: bool = False, batch_size: int = DEFAULT_BATCH,
                    client: Optional[httpx.Client] = None, progress=None) -> GeocodeReport:
    statuses = ["pending"] + (["no_match", "tie"] if retry_misses else [])
    leads = session.exec(select(Lead).where(Lead.geocode_status.in_(statuses))).all()
    report = GeocodeReport()
    sendable = []
    for lead in leads:
        if lead.street:
            sendable.append(lead)
        else:
            report.skipped += 1
            lead.geocode_status = "no_match"
            report.misses.append(lead)
            session.add(lead)

    batch_size = max(1, min(batch_size, MAX_BATCH))
    for i in range(0, len(sendable), batch_size):
        chunk = sendable[i:i + batch_size]
        rows = [(str(l.id), l.street or "", l.city or "", l.state or "", l.zip or "") for l in chunk]
        results = geocode_rows(rows, client=client)
        for lead in chunk:
            r = results.get(str(lead.id), GeoResult("no_match"))
            lead.geocode_status = r.status
            if r.status == "matched":
                lead.lat, lead.lng, lead.matched_address = r.lat, r.lng, r.matched_address
                report.matched += 1
            else:
                report.misses.append(lead)
                if r.status == "tie":
                    report.tie += 1
                else:
                    report.no_match += 1
            session.add(lead)
        session.commit()
        if progress:
            progress(min(i + batch_size, len(sendable)), len(sendable))
    session.commit()
    return report
