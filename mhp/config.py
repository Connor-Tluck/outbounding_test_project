from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def db_path() -> Path:
    return Path(env("MHP_DB_PATH", "mhp.db"))


def google_maps_key() -> str:
    return env("GOOGLE_MAPS_API_KEY")
