"""Tests for validate_csv, data_summary, clear_all_data and run_analysis."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import config
from db.models import Base
from db.importer import validate_csv, import_csv
from db.database import (
    data_summary, clear_all_data, run_analysis, get_setting, SAMPLE_AUTOLOAD_KEY,
)

TEMPLATES = os.path.join(os.path.dirname(__file__), "..", "data", "templates")
SAMPLES = ["sample_mens_5_records.csv", "sample_womens_5_records.csv"]


@pytest.fixture
def fresh_db():
    """Own database per test, because clearing data must not affect other tests."""
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    session = sessionmaker(bind=eng)()
    yield session
    session.close()


def _read(name):
    with open(os.path.join(TEMPLATES, name), "rb") as f:
        return f.read()


@pytest.mark.parametrize("name", SAMPLES)
def test_sample_files_are_valid(name):
    rep = validate_csv(_read(name), require_full_panel=True)
    assert rep.columns_ok and rep.ready_to_import
    assert rep.n_performances == 5
    assert rep.total_rows == 30 and not rep.rejected


def test_missing_columns_reported_with_suggestion():
    text = _read(SAMPLES[0]).decode().replace("gymnast_country", "gymnast_countr", 1)
    rep = validate_csv(text.encode(), require_full_panel=True)
    assert "gymnast_country" in rep.missing_columns
    assert rep.suggestions.get("gymnast_country") == "gymnast_countr"
    assert not rep.ready_to_import


def test_empty_and_unreadable_file():
    assert validate_csv(b"", require_full_panel=True).error
    validate_csv(b"\xff\xfe\x00\x00not csv", require_full_panel=True)  # must not raise


def test_bad_score_is_reported_row_by_row():
    lines = _read(SAMPLES[0]).decode().splitlines()
    header = lines[0].split(",")
    cells = lines[1].split(",")
    cells[header.index("e_score")] = "12.5"
    lines[1] = ",".join(cells)
    rep = validate_csv("\n".join(lines).encode(), require_full_panel=True)
    assert rep.rejected and all(r.reason for r in rep.rejected)


def test_validate_does_not_write(fresh_db):
    validate_csv(_read(SAMPLES[0]), require_full_panel=True, db=fresh_db)
    assert data_summary(fresh_db)["scores"] == 0


def test_validate_flags_already_imported(fresh_db):
    data = _read(SAMPLES[0])
    import_csv(data, "s.csv", fresh_db, require_full_panel=True)
    assert validate_csv(data, require_full_panel=True, db=fresh_db).already_imported


def test_import_summary_analysis_and_clear(fresh_db):
    import_csv(_read(SAMPLES[1]), "w.csv", fresh_db, require_full_panel=True)
    s = data_summary(fresh_db)
    assert s["scores"] == 30 and s["performances"] == 5 and s["analyzed"] == 0

    out = run_analysis(fresh_db)
    assert out["scores_analyzed"] == 30
    assert data_summary(fresh_db)["analyzed"] == 30

    clear_all_data(fresh_db, {"name": "t", "role": "admin", "id": None})
    s = data_summary(fresh_db)
    assert all(v == 0 for v in s.values())
    assert get_setting(fresh_db, SAMPLE_AUTOLOAD_KEY) == "off"


def _with_legacy_control_row(role: str) -> bytes:
    """The men's sample plus an E-control row in the older format, for its first performance."""
    lines = _read(SAMPLES[0]).decode().splitlines()
    header = lines[0].split(",")
    cells = lines[1].split(",")
    cells[header.index("judge_id")] = "CTL"
    cells[header.index("panel_position")] = role
    cells[header.index("score_role")] = role
    cells[header.index("e_score")] = "8.800"
    return "\n".join(lines + [",".join(cells)]).encode()


@pytest.mark.parametrize("role", ["E-CONTROL", "CONTROL"])
def test_legacy_control_row_is_accepted_and_stored_as_control_score(fresh_db, role, monkeypatch):
    monkeypatch.setattr(config, "CONTROL_ENABLED", True)
    data = _with_legacy_control_row(role)
    assert validate_csv(data, require_full_panel=True).ready_to_import

    import_csv(data, "legacy.csv", fresh_db, require_full_panel=True)
    s = data_summary(fresh_db)
    assert s["scores"] == 30 and s["control_scores"] == 1


def test_seven_e_scores_are_rejected():
    lines = _read(SAMPLES[0]).decode().splitlines()
    header = lines[0].split(",")
    first = lines[1].split(",")
    extra = list(first)
    extra[header.index("judge_id")] = "EXTRA"
    extra[header.index("panel_position")] = "E7"
    rep = validate_csv("\n".join(lines + [",".join(extra)]).encode(), require_full_panel=True)
    assert any("expected 6" in r.reason for r in rep.rejected)


SAMPLES_4 = ["sample_mens_5_records_4_escores.csv", "sample_womens_5_records_4_escores.csv"]


@pytest.mark.parametrize("name", SAMPLES_4)
def test_four_escore_samples_are_valid(name):
    rep = validate_csv(_read(name), require_full_panel=True, panel_size=4)
    assert rep.columns_ok and rep.ready_to_import
    assert rep.n_performances == 5
    assert rep.total_rows == 20 and not rep.rejected


def test_panel_size_mismatch_is_rejected():
    rep = validate_csv(_read(SAMPLES_4[0]), require_full_panel=True, panel_size=6)
    assert not rep.ready_to_import and "expected 6" in rep.rejected[0].reason
    rep = validate_csv(_read(SAMPLES[0]), require_full_panel=True, panel_size=4)
    assert not rep.ready_to_import and "expected 4" in rep.rejected[0].reason


def test_four_escore_import(fresh_db):
    result = import_csv(_read(SAMPLES_4[0]), "m4.csv", fresh_db, require_full_panel=True, panel_size=4)
    assert result.rows_ok == 20 and result.rows_rejected == 0
