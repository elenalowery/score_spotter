"""Tests for db/importer.py."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from db.importer import import_csv, ImportResult


def test_import_valid_csv(db, sample_csv_bytes):
    result = import_csv(sample_csv_bytes, "test.csv", db, require_full_panel=True)
    assert result.rows_ok == 6
    assert result.rows_rejected == 0
    assert not result.already_imported


def test_import_idempotent(db, sample_csv_bytes):
    import_csv(sample_csv_bytes, "test.csv", db, require_full_panel=True)
    result2 = import_csv(sample_csv_bytes, "test.csv", db, require_full_panel=True)
    assert result2.already_imported


def test_import_missing_column(db):
    bad_csv = b"competition_id,competition_date\nTEST,2025-01-01\n"
    with pytest.raises(ValueError, match="missing required columns"):
        import_csv(bad_csv, "bad.csv", db, require_full_panel=False)


def test_import_rejects_wrong_judge_count(db):
    # Only 5 judges → should reject when require_full_panel=True
    rows = [
        "competition_id,competition_date,round,apparatus,performance_id,gymnast_id,"
        "gymnast_name,gymnast_country,judge_id,judge_name,judge_country,"
        "panel_position,score_role,e_score,final_e_score",
    ]
    for i, pos in enumerate(["E1", "E2", "E3", "E4", "E5"]):
        rows.append(
            f"TEST2,2025-02-01,Qual,Floor,PERF999,G099,"
            f"Test Gymnast,GER,JX{i},Judge {i},FRA,"
            f"{pos},E,8.0,8.000"
        )
    csv_bytes = "\n".join(rows).encode("utf-8")
    result = import_csv(csv_bytes, "five_judges.csv", db, require_full_panel=True)
    assert result.rows_rejected == 5
    assert result.rows_ok == 0


def test_import_invalid_score_range(db):
    rows = [
        "competition_id,competition_date,round,apparatus,performance_id,gymnast_id,"
        "gymnast_name,gymnast_country,judge_id,judge_name,judge_country,"
        "panel_position,score_role,e_score,final_e_score",
        "TEST3,2025-03-01,Qual,Floor,PERF888,G088,Gym,USA,JY1,Judge Y,CAN,E1,E,11.0,8.000",
    ]
    csv_bytes = "\n".join(rows).encode("utf-8")
    result = import_csv(csv_bytes, "bad_score.csv", db, require_full_panel=False)
    assert result.rows_rejected >= 1
