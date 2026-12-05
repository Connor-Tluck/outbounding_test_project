import pytest
from sqlmodel import select

from mhp.dedupe import upsert_leads
from mhp.models import Lead
from mhp.sources.base import RawLead
from mhp.sources.spreadsheet import SpreadsheetSource, build_mapping


def test_import_sample(session, sample_xlsx):
    src = SpreadsheetSource(sample_xlsx)
    result = upsert_leads(session, src.fetch())
    assert result.inserted == 19
    assert result.merged == 1  # the reformatted Lone Star Pines row
    assert set(src.unmapped) == {"Units", "Lot Size (acres)"}

    lone_star = session.exec(select(Lead).where(Lead.park_name == "Lone Star Pines MHP")).one()
    assert lone_star.phone == "+15125550101"
    assert lone_star.email == "dale@example.com"
    assert lone_star.extra["Units"] == "84"

    boston = session.exec(select(Lead).where(Lead.city == "Boston")).one()
    assert boston.zip == "02133"
    phoenix = session.exec(select(Lead).where(Lead.city == "Phoenix")).one()
    assert phoenix.state == "AZ"


def test_reimport_is_idempotent(session, sample_xlsx):
    upsert_leads(session, SpreadsheetSource(sample_xlsx).fetch())
    again = upsert_leads(session, SpreadsheetSource(sample_xlsx).fetch())
    assert again.inserted == 0
    assert len(session.exec(select(Lead)).all()) == 19


def test_merge_fills_blanks_but_keeps_existing(session):
    upsert_leads(session, [RawLead(source="a", street="1 Main St", zip="12345",
                                   owner_name="Alice", phone="555-555-0100")])
    upsert_leads(session, [RawLead(source="b", street="1 Main Street", zip="12345",
                                   owner_name="Bob", phone="(555) 555-0100", email="x@y.com")])
    lead = session.exec(select(Lead)).one()
    assert lead.owner_name == "Alice"
    assert lead.email == "x@y.com"
    assert lead.source == "a+b"


def test_rows_with_nothing_identifying_are_skipped(session):
    assert upsert_leads(session, [RawLead(source="a")]).skipped == 1


def test_mapping_override():
    mapping, _ = build_mapping(["Principal", "Owner"], {"owner_name": "Principal"})
    assert mapping == {"Principal": "owner_name"}  # "Owner" can't claim it again


def test_mapping_override_bad_column():
    with pytest.raises(ValueError):
        build_mapping(["A"], {"owner_name": "Nope"})
