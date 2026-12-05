# MHP Prospector

Outbound prospecting for mobile home parks. The tool:
1. Imports owner and park contacts from spreadsheets (and from ZoomInfo or Pipl once you have keys)
2. Cleans the data and removes duplicates
3. Geocodes addresses with the free US Census geocoder
4. Shows every park on a 3D satellite map, with no API key needed, where you can click a pin to see the owner, call them, and log notes

```
xlsx/csv ─┐
ZoomInfo ─┼─> normalize ─> dedupe ─> SQLite ─> Census geocode ─┬─> mhp serve  (3D web map)
Pipl ─────┘                                                    └─> mhp export (KMZ for Google Earth Pro)
```

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
source .venv/bin/activate
```

Create a `.env` file in the project root. Every setting is optional:

| Variable | Purpose |
|---|---|
| `MHP_DB_PATH` | SQLite file location (default `mhp.db`) |
| `ZOOMINFO_USERNAME`, `ZOOMINFO_PASSWORD` | ZoomInfo Enterprise API |
| `PIPL_API_KEY` | Pipl Search API |

## Getting real leads (free)

`mhp pull hifld` downloads the federal **HIFLD Mobile Home Parks** dataset (DHS / Oak Ridge National Lab):
- About 53,000 US mobile home parks, each with name, address, office phone (about a third), county, size class (under 50, 51–100, 100+ units) and coordinates. No geocoding is needed.
- **No owner names.** Use the "Find the owner" links on each lead (county property records, state business filings, Google) or a skip-tracing service.
- Records were mostly validated around 2013. Expect some stale phones, closed parks and changed owners.
- HIFLD Open shut down in August 2025. The tool reads public ArcGIS copies and falls back to a second copy if the first is down.

```bash
mhp pull hifld --state TX --dry-run                 # how many parks match
mhp pull hifld --state TX --state OK --min-size medium --with-phone
mhp pull hifld --state FL --county Polk
mhp remove --source file:old_list.xlsx              # delete one import's leads
```

## Usage

```bash
mhp import leads.xlsx                 # columns are matched automatically and the mapping is printed
mhp import leads.csv --map owner_name="Principal" --map street="Site Addr"   # override the matching
mhp geocode                           # free Census geocoder; prints the match rate and any misses
mhp geocode --retry                   # retry misses after you fix their addresses
mhp list --unmapped                   # leads that didn't geocode
mhp serve                             # http://localhost:8000
mhp export leads.kmz --state TX       # open in Google Earth Pro or Earth Web
```

To try it with the sample data, run `mhp import tests/fixtures/sample_leads.xlsx`. The names are fictional, the phone numbers use the reserved 555-01xx range, and the addresses are state capitols.

### The map
- The map is [MapLibre GL](https://maplibre.org) with Esri satellite imagery and open 3D terrain, so **no API key is needed**. Right-drag, or Ctrl+drag, to tilt and rotate.
- Esri's free imagery is meant for light, non-commercial use. For heavy commercial use, get an ArcGIS key or switch the tile URL in `app.js`.
- Pins are colored by status: **new** is orange, **contacted** is blue, **interested** is green, and **dead** is gray.
- Click a pin or a list row to fly to the park in 3D and open its details: owner, a click-to-call link, status, a Do Not Call flag, and notes. Changes save to SQLite.
- **Not on map** lists the addresses Census couldn't match. Select one, click **Place on map**, and then click its location.

### Importing spreadsheets
- Headers such as `Owner`, `Owner Name`, `Contact`, `Phone #`, `Property Address`, `ST`, and `Zip Code` are recognized automatically.
- Columns that aren't recognized (for example `Units` or `Lot Size`) are kept and shown on the lead as extra info.
- Duplicates are detected by normalized address plus phone. A duplicate fills in blank fields on the existing lead and never overwrites data that's already there.
- Phone numbers are stored in E.164 format. ZIP codes that Excel stripped of leading zeros are repaired.

### API sources
- `mhp pull zoominfo --state TX --limit 100` searches for MHP companies, then their decision-makers, then enriches those contacts. This uses ZoomInfo credits.
- `mhp enrich pipl --limit 25` fills in missing phones and emails for leads that have an owner name. Pipl bills per match.
- **Both connectors are written against the vendors' public docs but have not been tested with live credentials.** Expect small fixes to field names once you can make real calls. New sources go in `mhp/sources/` and implement `fetch(**query) -> Iterable[RawLead]`.

## Notes
- **Census geocoder:** it's free but misses some rural addresses and ties on others, both common with MHPs. If the miss rate gets too high, add Google Geocoding as a fallback in `mhp/geocode/`.
- **Compliance:** cold calls and texts fall under TCPA and federal and state Do Not Call rules. The DNC flag is manual; the tool does not scrub numbers against the registry.

## Tests
```bash
pytest   # covers normalization, header mapping, dedupe, the geocoder (HTTP mocked), the API, and KMZ export
```
