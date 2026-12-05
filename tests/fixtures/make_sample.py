"""Regenerate sample_leads.xlsx.

Park and owner names are fictional and phones use the reserved 555-01xx range.
Addresses are public state capitol buildings, so the Census geocoder can match them.
Headers are messy on purpose. The sheet has a duplicate row (dedupe), a bad
address (geocode miss), and a Massachusetts ZIP that has lost its leading zero.
"""
from pathlib import Path

from openpyxl import Workbook

HEADERS = ["Park Name", "Owner", "Owner Entity", "Phone #", "E-mail", "Property Address",
           "City", "ST", "Zip Code", "Units", "Lot Size (acres)"]

ROWS = [
    ("Lone Star Pines MHP", "Dale Hutchins", "Hutchins Holdings LLC", "(512) 555-0101", "dale@example.com", "1100 Congress Ave", "Austin", "TX", "78701", 84, 12.5),
    ("Mile High Meadows", "Rita Gomez", "RG Communities", "303-555-0102", "", "200 E Colfax Ave", "Denver", "CO", "80203", 120, 18),
    ("Desert Sun Estates", "Paul Whitaker", "", "602.555.0103", "pw@example.com", "1700 W Washington St", "Phoenix", "Arizona", "85007", 65, 9),
    ("Sunshine Palms", "Gloria Baines", "Baines Family Trust", "8505550104", "", "400 S Monroe St", "Tallahassee", "FL", "32399", 140, 22),
    ("Peach Grove Village", "Marcus Lee", "", "404-555-0105", "", "206 Washington St SW", "Atlanta", "GA", "30334", 58, 8),
    ("Great Lakes Haven", "Tom Kowalski", "TK Properties LLC", "517-555-0106", "tom@example.com", "100 N Capitol Ave", "Lansing", "MI", "48933", 96, 15),
    ("Beacon Hill Homes", "Susan Park", "", "617-555-0107", "", "24 Beacon St", "Boston", "MA", "2133", 40, 5),
    ("Prairie Wind MHC", "Earl Jensen", "Jensen Land Co", "701-555-0108", "", "600 E Boulevard Ave", "Bismarck", "ND", "58505", 72, 11),
    ("Golden Valley Park", "Linda Cho", "", "916-555-0109", "linda@example.com", "1315 10th St", "Sacramento", "CA", "95814", 210, 30),
    ("Sunflower Acres", "Bill Harmon", "Harmon MHP LLC", "785-555-0110", "", "300 SW 10th Ave", "Topeka", "KS", "66612", 48, 7),
    ("Buckeye Commons", "Janet Reese", "", "614-555-0111", "", "1 Capitol Sq", "Columbus", "OH", "43215", 110, 16),
    ("Magnolia Court", "Earl Davis", "Davis Holdings", "334-555-0112", "", "600 Dexter Ave", "Montgomery", "AL", "36130", 36, 4),
    ("Red Dirt Ranch MHP", "Cody Brooks", "", "405-555-0113", "", "2300 N Lincoln Blvd", "Oklahoma City", "OK", "73105", 88, 14),
    ("Cornhusker Courts", "Ann Fischer", "", "402-555-0114", "", "1445 K St", "Lincoln", "NE", "68508", 52, 6),
    ("Willamette Grove", "Greg Holt", "Holt Living LLC", "503-555-0115", "", "900 Court St NE", "Salem", "OR", "97301", 77, 10),
    ("Wasatch View Estates", "Karen Smith", "", "801-555-0116", "", "350 N State St", "Salt Lake City", "UT", "84103", 130, 20),
    ("Oak City Village", "Ray Patel", "Patel Communities", "919-555-0117", "", "1 E Edenton St", "Raleigh", "NC", "27601", 64, 9),
    ("Palmetto Pointe", "Deb Moore", "", "803-555-0118", "", "1100 Gervais St", "Columbia", "SC", "29201", 45, 6),
    # Duplicate of the first row with different formatting; gets merged and adds an email
    ("Lone Star Pines MHP", "Dale Hutchins", "", "512.555.0101", "", "1100 Congress Avenue", "Austin", "Texas", "78701", 84, ""),
    # Address that won't geocode; shows up in the miss report and the "Not on map" list
    ("Hidden Hollow MHP", "Frank Doyle", "", "865-555-0120", "", "9999 Nowhere Rd", "Nowhereville", "TN", "", 30, 4),
]


def main():
    wb = Workbook()
    ws = wb.active
    ws.title = "Leads"
    ws.append(HEADERS)
    for r in ROWS:
        ws.append(list(r))
    out = Path(__file__).with_name("sample_leads.xlsx")
    wb.save(out)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
