"""Tests for E-control: its own file, all-or-nothing coverage, and the on/off setting."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import config
from core.metrics import compute_all_metrics, load_scores_df
from db.control import (
    control_active, control_coverage, control_enabled, data_has_control, performances_without_control,
    set_control_enabled,
)
from db.database import clear_all_data, data_summary, run_analysis
from db.importer import import_control_csv, import_csv, validate_control_csv
from db.models import Base, ControlScore, ScoreMetric

TEMPLATES = os.path.join(os.path.dirname(__file__), "..", "data", "templates")
SCORES = "sample_mens_5_records.csv"
CONTROL = "sample_mens_5_control_scores.csv"


@pytest.fixture(autouse=True)
def control_allowed(monkeypatch):
    """E-control is switched off in config by default; these tests exercise it switched on."""
    monkeypatch.setattr(config, "CONTROL_ENABLED", True)


@pytest.fixture
def fresh_db():
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    session = sessionmaker(bind=eng)()
    yield session
    session.close()


def _read(name) -> bytes:
    with open(os.path.join(TEMPLATES, name), "rb") as f:
        return f.read()


def _control_csv(*rows) -> bytes:
    return ("performance_id,control_score\n" + "\n".join(f"{p},{s}" for p, s in rows) + "\n").encode()


@pytest.fixture
def loaded(fresh_db):
    """Five performances loaded, no E-control yet."""
    import_csv(_read(SCORES), "scores.csv", fresh_db, require_full_panel=True)
    return fresh_db


PERF_IDS = [f"MWCH2025-Q-FX-000{i}" for i in range(1, 6)]


# --- the control file ------------------------------------------------------

def test_sample_control_file_is_valid(loaded):
    rep = validate_control_csv(_read(CONTROL), db=loaded)
    assert rep.ready_to_import and rep.total_rows == 5 and not rep.rejected


def test_missing_column_is_reported():
    rep = validate_control_csv(b"performance_id,score\nA,8.0\n")
    assert rep.missing_columns == ["control_score"] and not rep.ready_to_import


def test_bad_rows_are_rejected_with_a_reason(loaded):
    data = _control_csv(
        (PERF_IDS[0], "8.5"),
        (PERF_IDS[1], "12"),            # out of range
        (PERF_IDS[2], "abc"),           # not a number
        (PERF_IDS[3], "8.1"),
        (PERF_IDS[3], "8.2"),           # duplicate id: both rows rejected
        ("NOT-LOADED", "8.0"),          # unknown performance
    )
    rep = validate_control_csv(data, db=loaded)
    assert rep.valid_rows == 1
    reasons = " | ".join(r.reason for r in rep.rejected)
    assert "between 0 and 10" in reasons
    assert "more than once" in reasons
    assert "not in the loaded data" in reasons
    assert len(rep.rejected) == 5


def test_validate_does_not_write(loaded):
    validate_control_csv(_read(CONTROL), db=loaded)
    assert data_summary(loaded)["control_scores"] == 0


def test_import_is_idempotent_and_upserts(loaded):
    data = _read(CONTROL)
    first = import_control_csv(data, "c.csv", loaded)
    assert first.rows_ok == 5
    assert import_control_csv(data, "c.csv", loaded).already_imported

    # A different file with a new value for one routine replaces the old value
    import_control_csv(_control_csv((PERF_IDS[0], "7.5")), "c2.csv", loaded)
    assert data_summary(loaded)["control_scores"] == 5
    assert loaded.get(ControlScore, PERF_IDS[0]).control_score == 7.5


def test_orphan_rows_are_not_imported(loaded):
    result = import_control_csv(_control_csv(("NOT-LOADED", "8.0")), "c.csv", loaded)
    assert result.rows_ok == 0 and result.rows_rejected == 1
    assert data_summary(loaded)["control_scores"] == 0


def test_clear_all_data_removes_control_scores(loaded):
    import_control_csv(_read(CONTROL), "c.csv", loaded)
    clear_all_data(loaded, {"name": "t", "role": "admin", "id": None})
    assert all(v == 0 for v in data_summary(loaded).values())


# --- coverage: all or nothing ----------------------------------------------

def test_no_control_scores_means_not_available(loaded):
    assert control_coverage(loaded) == (0, 5)
    assert not data_has_control(loaded) and not control_active(loaded)


def test_partial_coverage_is_not_available_and_lists_what_is_missing(loaded):
    import_control_csv(_control_csv((PERF_IDS[0], "8.5"), (PERF_IDS[1], "8.4")), "part.csv", loaded)
    assert control_coverage(loaded) == (2, 5)
    assert not data_has_control(loaded) and not control_active(loaded)
    assert [m["performance_id"] for m in performances_without_control(loaded)] == PERF_IDS[2:]


def test_full_coverage_is_available_even_when_loaded_in_parts(loaded):
    import_control_csv(_control_csv((PERF_IDS[0], "8.5"), (PERF_IDS[1], "8.4")), "a.csv", loaded)
    import_control_csv(_control_csv(*[(p, "8.3") for p in PERF_IDS[2:]]), "b.csv", loaded)
    assert data_has_control(loaded) and control_active(loaded)


def test_new_performances_without_control_switch_it_off_again(loaded):
    import_control_csv(_read(CONTROL), "c.csv", loaded)
    assert control_active(loaded)
    import_csv(_read("sample_womens_5_records.csv"), "w.csv", loaded, require_full_panel=True)
    assert control_coverage(loaded) == (5, 10) and not control_active(loaded)


def test_setting_defaults_to_on_and_is_stored(loaded):
    assert control_enabled(loaded)
    set_control_enabled(loaded, False)
    assert not control_enabled(loaded)
    set_control_enabled(loaded, True)
    assert control_enabled(loaded)


# --- effect on the analysis -------------------------------------------------

def _ctrl_deviations(db):
    return [m.ctrl_deviation for m in db.query(ScoreMetric).all()]


def test_analysis_uses_control_only_when_active(loaded):
    import_control_csv(_read(CONTROL), "c.csv", loaded)

    run_analysis(loaded)
    assert len(_ctrl_deviations(loaded)) == 30
    assert all(d is not None for d in _ctrl_deviations(loaded))
    df = load_scores_df(loaded)
    assert df["control_score"].notna().all() and df["ctrl_deviation"].notna().all()

    set_control_enabled(loaded, False)
    run_analysis(loaded)
    assert all(d is None for d in _ctrl_deviations(loaded))
    df = load_scores_df(loaded)
    assert df["control_score"].isna().all() and df["ctrl_deviation"].isna().all()

    set_control_enabled(loaded, True)
    run_analysis(loaded)
    assert all(d is not None for d in _ctrl_deviations(loaded))


def test_partial_coverage_is_never_used_in_the_analysis(loaded):
    import_control_csv(_control_csv((PERF_IDS[0], "8.5")), "part.csv", loaded)
    compute_all_metrics(loaded)
    assert all(d is None for d in _ctrl_deviations(loaded))
    assert load_scores_df(loaded)["control_score"].isna().all()


# --- E-control switched off in config (the default) -------------------------

def test_switched_off_in_config_nothing_is_imported_or_used(loaded, monkeypatch):
    import_control_csv(_read(CONTROL), "c.csv", loaded)   # stored while allowed
    assert control_active(loaded)

    monkeypatch.setattr(config, "CONTROL_ENABLED", False)
    assert not control_active(loaded)                      # stored scores are ignored
    compute_all_metrics(loaded)
    assert all(d is None for d in _ctrl_deviations(loaded))
    assert load_scores_df(loaded)["control_score"].isna().all()

    with pytest.raises(ValueError, match="switched off"):
        import_control_csv(_control_csv((PERF_IDS[0], "8.0")), "d.csv", loaded)


def test_switched_off_in_config_legacy_control_rows_are_left_out(fresh_db, monkeypatch):
    monkeypatch.setattr(config, "CONTROL_ENABLED", False)
    lines = _read(SCORES).decode().splitlines()
    header = lines[0].split(",")
    cells = lines[1].split(",")
    cells[header.index("judge_id")] = "CTL"
    cells[header.index("panel_position")] = "E-CONTROL"
    cells[header.index("score_role")] = "E-CONTROL"
    cells[header.index("e_score")] = "8.800"
    result = import_csv("\n".join(lines + [",".join(cells)]).encode(), "legacy.csv", fresh_db, require_full_panel=True)
    assert data_summary(fresh_db)["control_scores"] == 0
    assert any("switched off" in w for w in result.warnings)
