import pytest

from mhp import normalize as n


@pytest.mark.parametrize("header,field", [
    ("Park Name", "park_name"), ("Owner", "owner_name"), ("Owner Entity", "company"),
    ("Phone #", "phone"), ("E-mail", "email"), ("Property Address", "street"),
    ("ST", "state"), ("Zip Code", "zip"), ("Owner Phone", "phone"), ("Units", None),
    ("Lot Size (acres)", None), ("", None),
])
def test_map_header(header, field):
    assert n.map_header(header) == field


@pytest.mark.parametrize("raw,expected", [
    ("(512) 555-0101", "+15125550101"), ("512.555.0101", "+15125550101"),
    ("5125550101", "+15125550101"), ("5125550101.0", "+15125550101"),
    ("+1 512 555 0101", "+15125550101"), ("", None), (None, None), ("call office", "call office"),
])
def test_normalize_phone(raw, expected):
    assert n.normalize_phone(raw) == expected


def test_format_phone_display():
    assert n.format_phone_display("+15125550101") == "(512) 555-0101"


@pytest.mark.parametrize("raw,expected", [
    ("2133", "02133"), ("78701", "78701"), ("78701-1234", "78701"), ("78701.0", "78701"), ("", None),
])
def test_normalize_zip(raw, expected):
    assert n.normalize_zip(raw) == expected


def test_normalize_state():
    assert n.normalize_state("Texas") == "TX"
    assert n.normalize_state("tx") == "TX"
    assert n.normalize_state("nan") is None


def test_address_key_ignores_formatting():
    a = n.address_key("1100 Congress Avenue", "Austin", "TX", "78701")
    b = n.address_key("1100 congress ave.", "AUSTIN", "TX", "78701-0000")
    assert a == b
