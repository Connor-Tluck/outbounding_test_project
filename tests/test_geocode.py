import httpx
import respx
from sqlmodel import select

from mhp.dedupe import upsert_leads
from mhp.geocode.census import BATCH_URL, geocode_pending, parse_batch_response
from mhp.models import Lead
from mhp.sources.base import RawLead

SAMPLE_RESPONSE = (
    '"2","9999 Nowhere Rd, Nowhereville, TN, ","No_Match"\n'
    '"1","1100 Congress Ave, Austin, TX, 78701","Match","Exact","1100 CONGRESS AVE, AUSTIN, TX, 78701",'
    '"-97.74037,30.27492","76656360","L"\n'
    '"3","1 Main St, Springfield, IL, ","Tie"\n'
)


def test_parse_batch_response():
    r = parse_batch_response(SAMPLE_RESPONSE)
    assert r["1"].status == "matched"
    assert (r["1"].lat, r["1"].lng) == (30.27492, -97.74037)
    assert r["2"].status == "no_match"
    assert r["3"].status == "tie"


@respx.mock
def test_geocode_pending_updates_leads(session):
    upsert_leads(session, [
        RawLead(source="t", street="1100 Congress Ave", city="Austin", state="TX", zip="78701"),
        RawLead(source="t", street="9999 Nowhere Rd", city="Nowhereville", state="TN", phone="865-555-0120"),
        RawLead(source="t", street="1 Main St", city="Springfield", state="IL", phone="217-555-0100"),
        RawLead(source="t", park_name="No Address Park", phone="555-555-0199"),
    ])
    route = respx.post(BATCH_URL).mock(return_value=httpx.Response(200, text=SAMPLE_RESPONSE))

    report = geocode_pending(session)
    assert route.call_count == 1
    sent = route.calls[0].request.content.decode()
    assert "Public_AR_Current" in sent and "1100 Congress Ave" in sent
    assert (report.matched, report.no_match, report.tie, report.skipped) == (1, 1, 1, 1)

    austin = session.exec(select(Lead).where(Lead.city == "Austin")).one()
    assert austin.geocode_status == "matched" and austin.lat == 30.27492

    # Cached: a second run sends nothing
    report2 = geocode_pending(session)
    assert route.call_count == 1 and report2.total == 0

    # --retry resends the misses and ties that have a street address
    geocode_pending(session, retry_misses=True)
    assert route.call_count == 2
