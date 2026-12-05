from pathlib import Path

import pytest
from sqlmodel import Session, SQLModel, create_engine

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


@pytest.fixture
def sample_xlsx():
    return FIXTURES / "sample_leads.xlsx"
