from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Optional

from sqlalchemy import Column
from sqlalchemy.types import JSON
from sqlmodel import Field, Session, SQLModel, create_engine

from mhp import config

LEAD_STATUSES = ("new", "contacted", "interested", "dead")
CALL_OUTCOMES = ("no_answer", "voicemail", "spoke_manager", "spoke_owner", "wrong_number", "not_interested")
GEOCODE_STATUSES = ("pending", "matched", "tie", "no_match", "manual")


class Lead(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    park_name: Optional[str] = None
    owner_name: Optional[str] = None
    company: Optional[str] = None
    phone: Optional[str] = None  # E.164 when parseable
    email: Optional[str] = None
    street: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = Field(default=None, index=True)
    zip: Optional[str] = None
    county: Optional[str] = Field(default=None, index=True)
    size: Optional[str] = Field(default=None, index=True)  # small | medium | large
    lat: Optional[float] = None
    lng: Optional[float] = None
    geocode_status: str = Field(default="pending", index=True)
    matched_address: Optional[str] = None
    source: str = "unknown"
    source_id: Optional[str] = None
    status: str = Field(default="new", index=True)
    dnc: bool = False
    notes: Optional[str] = None
    call_count: int = Field(default=0)
    last_contacted_at: Optional[datetime] = Field(default=None, index=True)
    follow_up_on: Optional[date] = Field(default=None, index=True)
    dedupe_key: Optional[str] = Field(default=None, index=True, unique=True)
    extra: dict = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    def one_line_address(self) -> str:
        parts = [self.street, self.city, " ".join(p for p in (self.state, self.zip) if p)]
        return ", ".join(p for p in parts if p)


class Activity(SQLModel, table=True):
    """One engagement event: a logged call, a status change, or a note edit."""
    id: Optional[int] = Field(default=None, primary_key=True)
    lead_id: int = Field(foreign_key="lead.id", index=True)
    kind: str = Field(index=True)  # call | status | note
    outcome: Optional[str] = None  # for calls: one of CALL_OUTCOMES
    from_status: Optional[str] = None
    to_status: Optional[str] = None
    note: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)


_engines: dict = {}


def get_engine(path: Optional[Path] = None):
    path = Path(path or config.db_path())
    key = str(path.resolve()) if str(path) != ":memory:" else ":memory:"
    if key not in _engines:
        url = "sqlite://" if key == ":memory:" else f"sqlite:///{path}"
        engine = create_engine(url, connect_args={"check_same_thread": False})
        SQLModel.metadata.create_all(engine)
        _add_missing_columns(engine)
        _engines[key] = engine
    return _engines[key]


def _add_missing_columns(engine) -> None:
    """Tiny migration: add columns introduced after a database was created."""
    from sqlalchemy import inspect, text
    have = {c["name"] for c in inspect(engine).get_columns("lead")}
    with engine.begin() as conn:
        for col in Lead.__table__.columns:
            if col.name not in have:
                ddl = f"ALTER TABLE lead ADD COLUMN {col.name} {col.type.compile(engine.dialect)}"
                default = getattr(col.default, "arg", None)
                if isinstance(default, (int, float, str)) and not isinstance(default, bool):
                    ddl += f" DEFAULT {default!r}"
                elif isinstance(default, bool):
                    ddl += f" DEFAULT {int(default)}"
                conn.execute(text(ddl))


def get_session(path: Optional[Path] = None) -> Session:
    return Session(get_engine(path))
