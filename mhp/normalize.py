"""Normalize raw lead fields: phones, addresses, emails, and spreadsheet headers."""
from __future__ import annotations

import re
from typing import Dict, Iterable, Optional

import phonenumbers

# Canonical field -> header aliases (compared after lowercasing and stripping non-alphanumerics).
HEADER_ALIASES: Dict[str, Iterable[str]] = {
    "park_name": ["park", "parkname", "park name", "community", "communityname", "property",
                  "propertyname", "mhp", "mhpname", "name of park"],
    "owner_name": ["owner", "ownername", "owner name", "contact", "contactname", "fullname",
                   "full name", "name", "person", "decisionmaker"],
    "company": ["company", "companyname", "owner entity", "ownerentity", "llc", "entity",
                "business", "organization", "org"],
    "phone": ["phone", "phonenumber", "phone number", "telephone", "tel", "mobile", "cell",
              "directphone", "direct phone", "contactphone", "ownerphone", "mobilephone"],
    "email": ["email", "emailaddress", "e-mail", "mail", "contactemail", "owneremail"],
    "street": ["street", "address", "address1", "streetaddress", "street address", "addr",
               "propertyaddress", "property address", "siteaddress", "location"],
    "city": ["city", "town", "municipality", "propertycity"],
    "state": ["state", "st", "province", "region", "propertystate"],
    "zip": ["zip", "zipcode", "zip code", "postal", "postalcode", "postcode", "propertyzip"],
    "county": ["county", "countyname", "parish"],
    "source_id": ["id", "recordid", "record id", "externalid", "leadid"],
}

US_STATES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "district of columbia": "DC",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID", "illinois": "IL",
    "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
    "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI", "minnesota": "MN",
    "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR",
    "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC", "south dakota": "SD",
    "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA",
    "washington": "WA", "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
    "puerto rico": "PR",
}

_STREET_ABBR = {
    "street": "st", "avenue": "ave", "road": "rd", "drive": "dr", "lane": "ln",
    "boulevard": "blvd", "highway": "hwy", "court": "ct", "circle": "cir", "place": "pl",
    "parkway": "pkwy", "terrace": "ter", "north": "n", "south": "s", "east": "e", "west": "w",
    "route": "rte", "trail": "trl",
}


def _squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


_ALIAS_LOOKUP = {_squash(a): field for field, aliases in HEADER_ALIASES.items() for a in aliases}
_ALIAS_LOOKUP.update({_squash(f): f for f in HEADER_ALIASES})


def map_header(header: str) -> Optional[str]:
    """Return the canonical field for a spreadsheet header, or None if unrecognized."""
    key = _squash(str(header))
    if not key:
        return None
    if key in _ALIAS_LOOKUP:
        return _ALIAS_LOOKUP[key]
    # Loose match: header contains a distinctive alias (e.g. "Owner Phone #" -> phone).
    for alias, field in sorted(_ALIAS_LOOKUP.items(), key=lambda kv: -len(kv[0])):
        if len(alias) >= 4 and alias in key:
            return field
    return None


def clean_str(value) -> Optional[str]:
    if value is None:
        return None
    s = str(value).strip()
    if not s or s.lower() in {"nan", "none", "null", "n/a", "na", "-"}:
        return None
    return re.sub(r"\s+", " ", s)


def normalize_phone(value, region: str = "US") -> Optional[str]:
    """Return E.164 (+15551234567) when parseable; otherwise the cleaned original."""
    s = clean_str(value)
    if not s:
        return None
    if re.fullmatch(r"\d+\.0", s):  # Excel numeric cells come through as floats
        s = s[:-2]
    try:
        num = phonenumbers.parse(s, region)
        if phonenumbers.is_possible_number(num):
            return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)
    except phonenumbers.NumberParseException:
        pass
    return s


def format_phone_display(e164: Optional[str]) -> str:
    if not e164:
        return ""
    try:
        return phonenumbers.format_number(phonenumbers.parse(e164, "US"),
                                          phonenumbers.PhoneNumberFormat.NATIONAL)
    except phonenumbers.NumberParseException:
        return e164


def normalize_state(value) -> Optional[str]:
    s = clean_str(value)
    if not s:
        return None
    if len(s) == 2:
        return s.upper()
    return US_STATES.get(s.lower(), s)


def normalize_zip(value) -> Optional[str]:
    s = clean_str(value)
    if not s:
        return None
    if re.fullmatch(r"\d+\.0", s):
        s = s[:-2]
    m = re.match(r"^(\d{1,5})(?:-?(\d{4}))?$", s)
    if m:
        return m.group(1).zfill(5)  # restore leading zeros Excel strips (e.g. 02134)
    return s


def normalize_email(value) -> Optional[str]:
    s = clean_str(value)
    return s.lower() if s and "@" in s else None


def address_key(street: Optional[str], city: Optional[str], state: Optional[str],
                zip_: Optional[str]) -> str:
    """Canonical form of an address for duplicate detection."""
    words = []
    for w in re.sub(r"[^a-z0-9 ]", " ", (street or "").lower()).split():
        words.append(_STREET_ABBR.get(w, w))
    locality = zip_[:5] if zip_ else f"{_squash(city or '')}{(state or '').lower()}"
    return f"{' '.join(words)}|{locality}"
