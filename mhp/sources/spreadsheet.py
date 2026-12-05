"""XLSX / XLS / CSV source with automatic header mapping."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import pandas as pd

from mhp.normalize import HEADER_ALIASES, map_header
from mhp.sources.base import RawLead

CANONICAL = set(HEADER_ALIASES)


def read_table(path: Path, sheet: Optional[str] = None) -> pd.DataFrame:
    suffix = path.suffix.lower()
    if suffix in (".csv", ".txt"):
        return pd.read_csv(path, dtype=str, keep_default_na=False)
    if suffix in (".xlsx", ".xlsm", ".xls"):
        return pd.read_excel(path, sheet_name=sheet or 0, dtype=str, keep_default_na=False)
    raise ValueError(f"Unsupported file type: {suffix} (use .xlsx, .xls or .csv)")


def build_mapping(columns: List[str], overrides: Optional[Dict[str, str]] = None
                  ) -> Tuple[Dict[str, str], List[str]]:
    """Return ({column: canonical_field}, unmapped_columns).

    overrides is {canonical_field: column}, e.g. {"owner_name": "Principal"}.
    The first column to claim a field wins; later ones go to `extra`.
    """
    overrides = overrides or {}
    mapping: Dict[str, str] = {}
    claimed = set()
    for field, col in overrides.items():
        if field not in CANONICAL:
            raise ValueError(f"Unknown field '{field}'. Valid: {', '.join(sorted(CANONICAL))}")
        if col not in columns:
            raise ValueError(f"Column '{col}' not found. Columns: {', '.join(columns)}")
        mapping[col] = field
        claimed.add(field)
    for col in columns:
        if col in mapping:
            continue
        field = map_header(col)
        if field and field not in claimed:
            mapping[col] = field
            claimed.add(field)
    unmapped = [c for c in columns if c not in mapping]
    return mapping, unmapped


class SpreadsheetSource:
    name = "spreadsheet"

    def __init__(self, path: Path, sheet: Optional[str] = None,
                 overrides: Optional[Dict[str, str]] = None):
        self.path = Path(path)
        self.sheet = sheet
        self.overrides = overrides
        self.mapping: Dict[str, str] = {}
        self.unmapped: List[str] = []

    def fetch(self, **_query) -> Iterable[RawLead]:
        df = read_table(self.path, self.sheet)
        df.columns = [str(c).strip() for c in df.columns]
        self.mapping, self.unmapped = build_mapping(list(df.columns), self.overrides)
        source = f"file:{self.path.name}"
        for _, row in df.iterrows():
            raw = RawLead(source=source)
            for col, value in row.items():
                field = self.mapping.get(col)
                if field:
                    setattr(raw, field, value)
                elif str(value).strip():
                    raw.extra[col] = str(value).strip()
            yield raw
