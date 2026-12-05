"""Export leads to KML/KMZ for Google Earth Pro / Google Earth Web."""
from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Iterable

import simplekml

from mhp.models import Lead
from mhp.normalize import format_phone_display

# KML colors are aabbggrr
STATUS_COLORS = {
    "new": "ff00a5ff",        # orange
    "contacted": "ffff9900",  # blue
    "interested": "ff00c800",  # green
    "dead": "ff808080",       # gray
}
ICON = "http://maps.google.com/mapfiles/kml/shapes/placemark_circle.png"


def _description(lead: Lead) -> str:
    rows = [
        ("Owner", lead.owner_name), ("Company", lead.company),
        ("Phone", f'<a href="tel:{lead.phone}">{escape(format_phone_display(lead.phone))}</a>'
         if lead.phone else None),
        ("Email", f'<a href="mailto:{escape(lead.email)}">{escape(lead.email)}</a>' if lead.email else None),
        ("Address", lead.one_line_address()), ("Status", lead.status),
        ("Do not call", "YES" if lead.dnc else None), ("Notes", lead.notes),
        ("Source", lead.source),
    ]
    rows += [(k, v) for k, v in (lead.extra or {}).items()]
    html = []
    for k, v in rows:
        if not v:
            continue
        val = v if k in ("Phone", "Email") else escape(str(v))
        html.append(f"<tr><td><b>{escape(str(k))}</b></td><td>{val}</td></tr>")
    return "<table>" + "".join(html) + "</table>"


def export(leads: Iterable[Lead], out: Path) -> int:
    kml = simplekml.Kml(name="MHP Prospects")
    folders = {s: kml.newfolder(name=s.title()) for s in STATUS_COLORS}
    styles = {}
    for status, color in STATUS_COLORS.items():
        st = simplekml.Style()
        st.iconstyle.color = color
        st.iconstyle.icon.href = ICON
        st.iconstyle.scale = 1.1
        st.labelstyle.scale = 0.8
        styles[status] = st
    count = 0
    for lead in leads:
        if lead.lat is None or lead.lng is None:
            continue
        status = lead.status if lead.status in folders else "new"
        pt = folders[status].newpoint(
            name=lead.park_name or lead.company or lead.owner_name or f"Lead {lead.id}",
            coords=[(lead.lng, lead.lat)],
        )
        pt.description = _description(lead)
        pt.style = styles[status]
        count += 1
    out = Path(out)
    if out.suffix.lower() == ".kml":
        kml.save(str(out))
    else:
        kml.savekmz(str(out))
    return count
