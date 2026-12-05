from __future__ import annotations

from pathlib import Path
from typing import List, Optional

import typer
from sqlmodel import select

from mhp import config
from mhp.dedupe import upsert_leads
from mhp.models import Lead, get_session
from mhp.normalize import format_phone_display
from mhp.sources.base import NotConfigured

app = typer.Typer(help="Mobile home park outbound prospecting: import, geocode, map.",
                  no_args_is_help=True, add_completion=False)


def _parse_map(pairs: List[str]) -> dict:
    out = {}
    for pair in pairs:
        if "=" not in pair:
            raise typer.BadParameter(f"--map expects field=Column, got '{pair}'")
        field, col = pair.split("=", 1)
        out[field.strip()] = col.strip()
    return out


@app.command("import")
def import_file(
    path: Path = typer.Argument(..., exists=True, dir_okay=False, help=".xlsx, .xls or .csv file"),
    sheet: Optional[str] = typer.Option(None, help="Sheet name (default: first sheet)"),
    map_: List[str] = typer.Option([], "--map", help="Override a column: --map owner_name='Principal'"),
):
    """Import leads from a spreadsheet. Columns are matched automatically."""
    from mhp.sources.spreadsheet import SpreadsheetSource

    src = SpreadsheetSource(path, sheet=sheet, overrides=_parse_map(map_))
    with get_session() as s:
        try:
            result = upsert_leads(s, src.fetch())
        except ValueError as e:
            raise typer.BadParameter(str(e))
    typer.echo("Column mapping:")
    for col, field in src.mapping.items():
        typer.echo(f"  {col!r:30} -> {field}")
    if src.unmapped:
        typer.echo(f"  Kept as extra info: {', '.join(src.unmapped)}")
    typer.secho(f"Imported {result.inserted} new, merged {result.merged} duplicates, "
                f"skipped {result.skipped} empty rows.", fg="green")
    typer.echo("Next: mhp geocode")


@app.command()
def pull(
    source: str = typer.Argument(..., help="zoominfo"),
    state: Optional[str] = typer.Option(None, help="Two-letter state filter"),
    limit: int = typer.Option(100, help="Max contacts to pull (each one uses vendor credits)"),
):
    """Pull new leads from an API source."""
    if source != "zoominfo":
        raise typer.BadParameter("Only 'zoominfo' is supported for pull. Use 'mhp enrich pipl' for Pipl.")
    from mhp.sources.zoominfo import ZoomInfoSource
    try:
        src = ZoomInfoSource()
    except NotConfigured as e:
        typer.secho(str(e), fg="red")
        raise typer.Exit(1)
    with get_session() as s:
        result = upsert_leads(s, src.fetch(state=state, limit=limit))
    typer.secho(f"ZoomInfo: {result.inserted} new, {result.merged} merged.", fg="green")


@app.command()
def enrich(
    source: str = typer.Argument(..., help="pipl"),
    limit: int = typer.Option(25, help="Max leads to send (Pipl bills per match)"),
):
    """Fill in missing phones and emails on existing leads."""
    if source != "pipl":
        raise typer.BadParameter("Only 'pipl' is supported for enrich.")
    from mhp.dedupe import _merge, to_lead_fields
    from mhp.sources.pipl import PiplEnricher
    try:
        enricher = PiplEnricher()
    except NotConfigured as e:
        typer.secho(str(e), fg="red")
        raise typer.Exit(1)
    with get_session() as s:
        leads = s.exec(select(Lead).where(Lead.owner_name.is_not(None))
                       .where((Lead.phone.is_(None)) | (Lead.email.is_(None)))
                       .limit(limit)).all()
        hits = 0
        for lead in leads:
            raw = enricher.enrich(lead)
            if raw:
                _merge(lead, to_lead_fields(raw))
                s.add(lead)
                hits += 1
        s.commit()
    typer.secho(f"Pipl: enriched {hits} of {len(leads)} leads.", fg="green")


@app.command()
def geocode(
    retry: bool = typer.Option(False, "--retry", help="Also retry previous misses and ties"),
    batch_size: int = typer.Option(1000, help="Rows per Census request (max 10000)"),
):
    """Geocode addresses with the free US Census geocoder."""
    from mhp.geocode.census import geocode_pending

    def progress(done, total):
        typer.echo(f"  {done}/{total} sent")

    with get_session() as s:
        report = geocode_pending(s, retry_misses=retry, batch_size=batch_size, progress=progress)
        if report.total == 0 and not report.skipped:
            typer.echo("Nothing to geocode. Use --retry to retry earlier misses.")
            return
        rate = f"{report.matched / report.total:.0%}" if report.total else "n/a"
        typer.secho(f"Matched {report.matched}/{report.total} ({rate}); ties {report.tie}; "
                    f"no match {report.no_match}; no street address {report.skipped}.", fg="green")
        if report.misses:
            typer.echo("\nMisses (fix the address and run `mhp geocode --retry`, or place them "
                       "by hand in `mhp serve`):")
            for lead in report.misses[:50]:
                name = lead.park_name or lead.owner_name or lead.company or f"#{lead.id}"
                typer.echo(f"  [{lead.id}] {name}: {lead.one_line_address() or '(no address)'}")
            if len(report.misses) > 50:
                typer.echo(f"  ...and {len(report.misses) - 50} more")


@app.command("list")
def list_leads(
    state: Optional[str] = typer.Option(None),
    status: Optional[str] = typer.Option(None),
    unmapped: bool = typer.Option(False, help="Only leads without coordinates"),
):
    """List leads in the database."""
    with get_session() as s:
        stmt = select(Lead)
        if state:
            stmt = stmt.where(Lead.state == state.upper())
        if status:
            stmt = stmt.where(Lead.status == status)
        if unmapped:
            stmt = stmt.where(Lead.lat.is_(None))
        leads = s.exec(stmt.order_by(Lead.state, Lead.city)).all()
    for l in leads:
        pin = "●" if l.lat is not None else "○"
        typer.echo(f"{pin} [{l.id:>4}] {(l.park_name or l.company or '-')[:32]:32} "
                   f"{(l.owner_name or '-')[:22]:22} {format_phone_display(l.phone):16} "
                   f"{l.status:10} {l.one_line_address()}")
    typer.echo(f"\n{len(leads)} leads (● on map, ○ not geocoded)")


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000):
    """Start the 3D map web app."""
    import uvicorn
    from mhp.web.app import create_app

    if not config.google_maps_key():
        typer.secho("GOOGLE_MAPS_API_KEY is not set, so the list view will work but the 3D map won't.",
                    fg="yellow")
    typer.echo(f"Open http://{host}:{port}")
    uvicorn.run(create_app(), host=host, port=port, log_level="warning")


@app.command()
def export(
    out: Path = typer.Argument(Path("leads.kmz"), help="Output .kmz or .kml"),
    state: Optional[str] = typer.Option(None),
    status: Optional[str] = typer.Option(None),
):
    """Export geocoded leads to KMZ for Google Earth Pro / Earth Web."""
    from mhp.export.kml import export as export_kml
    with get_session() as s:
        stmt = select(Lead).where(Lead.lat.is_not(None))
        if state:
            stmt = stmt.where(Lead.state == state.upper())
        if status:
            stmt = stmt.where(Lead.status == status)
        count = export_kml(s.exec(stmt).all(), out)
    typer.secho(f"Wrote {count} placemarks to {out}", fg="green")


if __name__ == "__main__":
    app()
