"""Pytest fixtures for score_spotter tests."""
import sys
import os

# Ensure score_spotter root is on the path for all tests
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from db.models import Base


@pytest.fixture(scope="session")
def engine():
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    return eng


@pytest.fixture
def db(engine):
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.rollback()
    session.close()


@pytest.fixture
def sample_csv_bytes():
    """Return bytes of a minimal valid 6-judge CSV."""
    rows = [
        "competition_id,competition_date,round,apparatus,performance_id,gymnast_id,"
        "gymnast_name,gymnast_country,judge_id,judge_name,judge_country,"
        "panel_position,score_role,e_score,final_e_score",
    ]
    for i, (jid, pos) in enumerate(
        [("J1","E1"),("J2","E2"),("J3","E3"),("J4","E4"),("J5","E5"),("J6","E6")]
    ):
        score = 8.0 + i * 0.1
        rows.append(
            f"TEST,2025-01-01,Qualification,Floor,PERF001,G001,"
            f"Gymnast One,USA,{jid},Judge {i+1},GBR,"
            f"{pos},E,{score:.1f},8.300"
        )
    return "\n".join(rows).encode("utf-8")
