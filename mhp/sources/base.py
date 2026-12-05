from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, Optional, Protocol


@dataclass
class RawLead:
    """A lead as a source hands it over, before normalization and dedupe."""
    source: str
    park_name: Optional[str] = None
    owner_name: Optional[str] = None
    company: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    street: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip: Optional[str] = None
    county: Optional[str] = None
    source_id: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    extra: Dict[str, Any] = field(default_factory=dict)


class Source(Protocol):
    name: str

    def fetch(self, **query: Any) -> Iterable[RawLead]:
        ...


class NotConfigured(RuntimeError):
    """Raised when a source is used without the credentials it needs."""
